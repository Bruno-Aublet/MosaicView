#include "pdf_render.h"

#include <unknwn.h>
#include <shcore.h>
#include <wrl/client.h>

#include <winrt/Windows.Data.Pdf.h>
#include <winrt/Windows.Foundation.h>
#include <winrt/Windows.Graphics.Imaging.h>
#include <winrt/Windows.Storage.Streams.h>

#include <algorithm>
#include <cmath>
#include <memory>
#include <mutex>
#include <thread>
#include <utility>

#include "mv_limits.h"
#include "thumbnail_provider.h"

namespace mv {

namespace {

namespace pdf = winrt::Windows::Data::Pdf;
namespace streams = winrt::Windows::Storage::Streams;

// Au-delà, pas de miniature : l'Explorateur n'attend pas sans fin une page
// trop lourde à dessiner. Même délai pour obtenir une place de rendu
constexpr DWORD kRenderTimeoutMs = 30000;

// Rendus en cours en même temps. Un rendu qui dépasse le délai ne peut pas
// être arrêté (son annulation n'est qu'une demande au moteur PDF de
// Windows) : il garde sa place jusqu'à sa vraie fin, et un PDF suivant
// attend qu'une place se libère. Des PDF qui bloqueraient le moteur
// n'occupent ainsi jamais plus de quatre rendus.
constexpr LONG kMaxPdfRenders = 4;

// Places de rendu (sémaphore), libérées par le fil de rendu à sa fin
HANDLE render_slots() {
    struct Slots {
        HANDLE handle = CreateSemaphoreW(nullptr, kMaxPdfRenders, kMaxPdfRenders, nullptr);
        ~Slots() {
            if (handle != nullptr) {
                CloseHandle(handle);
            }
        }
    };
    static Slots slots;
    return slots.handle;
}

// Plus grand côté d'une page rendue avant réduction : au-delà, une très
// grande page coûterait du temps et de la mémoire sans changer la miniature
constexpr double kMaxPdfRenderSide = 2048;

// Travail partagé avec le fil de rendu, qui lui survit si le temps permis
// est dépassé
struct Job {
    IStream* marshaled = nullptr;  // flux de l'Explorateur, transmis au fil de rendu
    UINT size = 0;
    std::vector<std::uint8_t> png;
    bool ok = false;
    HANDLE done = nullptr;
    // Opération du moteur PDF en cours, annulée si le délai est dépassé
    std::mutex lock;
    winrt::Windows::Foundation::IAsyncInfo current{nullptr};
    bool cancelled = false;

    ~Job() {
        if (done != nullptr) {
            CloseHandle(done);
        }
    }
};

// Attend la fin d'une opération du moteur PDF, annulable par cancel_job ;
// une opération annulée lève une exception (pas de miniature)
template <typename Operation>
auto await_operation(Job& job, Operation operation) {
    {
        std::lock_guard<std::mutex> guard(job.lock);
        if (job.cancelled) {
            operation.Cancel();
            throw winrt::hresult_canceled();
        }
        job.current = operation;
    }
    struct Forget {
        Job& job;
        ~Forget() {
            std::lock_guard<std::mutex> guard(job.lock);
            job.current = nullptr;
        }
    } forget{job};
    return operation.get();
}

// Délai dépassé : le rendu en cours est prié de s'arrêter, et le suivant
// n'est pas lancé
void cancel_job(Job& job) {
    std::lock_guard<std::mutex> guard(job.lock);
    job.cancelled = true;
    if (job.current) {
        try {
            job.current.Cancel();
        } catch (...) {
            // sans conséquence : opération déjà finie, le fil de rendu s'arrête de lui-même
        }
    }
}

bool render_first_page(Job& job, IStream* stream, UINT size, std::vector<std::uint8_t>& png) {
    streams::IRandomAccessStream input{nullptr};
    winrt::check_hresult(CreateRandomAccessStreamOverStream(
        stream, BSOS_DEFAULT, reinterpret_cast<const GUID&>(winrt::guid_of<streams::IRandomAccessStream>()),
        winrt::put_abi(input)));
    pdf::PdfDocument document = await_operation(job, pdf::PdfDocument::LoadFromStreamAsync(input));
    if (document.PageCount() == 0) {
        return false;
    }
    pdf::PdfPage page = document.GetPage(0);
    // Page rendue comme la couverture de MosaicView (pdf_probe : 72 points
    // par pouce ; Size() est en pixels à 96 par pouce), puis réduite par
    // make_thumbnail comme une image d'archive. Rendue directement à la
    // taille de la miniature, elle aurait des traits fins et un texte
    // épaissis, Windows dessinant tout trait sur au moins un pixel. Un seul
    // côté imposé : l'autre suit les proportions de la page
    winrt::Windows::Foundation::Size page_size = page.Size();
    const bool landscape = page_size.Width >= page_size.Height;
    const double natural = (landscape ? page_size.Width : page_size.Height) * 72.0 / 96.0;
    if (!(natural >= 1.0)) {
        return false;
    }
    const double limit = std::max<double>(size, kMaxPdfRenderSide);
    const UINT side = static_cast<UINT>(std::lround(std::min(natural, limit)));
    pdf::PdfPageRenderOptions options;
    if (landscape) {
        options.DestinationWidth(side);
    } else {
        options.DestinationHeight(side);
    }
    options.BitmapEncoderId(winrt::Windows::Graphics::Imaging::BitmapEncoder::PngEncoderId());
    streams::InMemoryRandomAccessStream output;
    await_operation(job, page.RenderToStreamAsync(output, options));
    std::uint64_t length = output.Size();
    if (length == 0 || length > kMaxMemberSize) {
        return false;
    }
    streams::DataReader reader(output.GetInputStreamAt(0));
    await_operation(job, reader.LoadAsync(static_cast<std::uint32_t>(length)));
    png.resize(static_cast<std::size_t>(length));
    reader.ReadBytes(png);
    return true;
}

// Fil de rendu, en appartement multithread : les opérations asynchrones de
// Windows ne s'attendent pas dans le fil où l'Explorateur appelle la DLL.
// Libère sa place de rendu à sa vraie fin, délai dépassé ou non.
void run(std::shared_ptr<Job> job) {
    bool apartment = false;
    try {
        // Dans le try : un échec (mémoire insuffisante) fermerait sinon le
        // process de Windows qui fabrique les miniatures
        winrt::init_apartment(winrt::apartment_type::multi_threaded);
        apartment = true;
        Microsoft::WRL::ComPtr<IStream> stream;
        IStream* marshaled = std::exchange(job->marshaled, nullptr);
        if (SUCCEEDED(CoGetInterfaceAndReleaseStream(marshaled, IID_PPV_ARGS(&stream)))) {
            job->ok = render_first_page(*job, stream.Get(), job->size, job->png);
        }
    } catch (...) {
        // PDF illisible, mot de passe, rendu refusé ou annulé : pas de miniature
        job->ok = false;
    }
    if (apartment) {
        winrt::uninit_apartment();
    }
    SetEvent(job->done);
    ReleaseSemaphore(render_slots(), 1, nullptr);
    --g_module_references;
}

}  // namespace

bool render_pdf_cover(IStream* stream, UINT size, std::vector<std::uint8_t>& png) {
    // Place de rendu : attendue (au plus kRenderTimeoutMs) quand
    // kMaxPdfRenders rendus sont en cours. Les attentes laissent passer les
    // appels des fils de rendu vers les flux de l'Explorateur, rattachés aux
    // fils appelants
    HANDLE slots = render_slots();
    DWORD index = 0;
    if (slots == nullptr || CoWaitForMultipleHandles(0, kRenderTimeoutMs, 1, &slots, &index) != S_OK) {
        return false;
    }
    // Place prise : rendue par le fil de rendu, ou ici s'il n'est pas lancé
    auto job = std::make_shared<Job>();
    job->size = size;
    job->done = CreateEventW(nullptr, TRUE, FALSE, nullptr);
    if (job->done == nullptr ||
        FAILED(CoMarshalInterThreadInterfaceInStream(IID_IStream, stream, &job->marshaled))) {
        ReleaseSemaphore(slots, 1, nullptr);
        return false;
    }
    // La DLL reste chargée tant que le fil de rendu travaille
    ++g_module_references;
    try {
        std::thread(run, job).detach();
    } catch (...) {
        --g_module_references;
        ReleaseSemaphore(slots, 1, nullptr);
        IStream* marshaled = std::exchange(job->marshaled, nullptr);
        LARGE_INTEGER start{};
        marshaled->Seek(start, STREAM_SEEK_SET, nullptr);
        CoReleaseMarshalData(marshaled);
        marshaled->Release();
        return false;
    }
    if (CoWaitForMultipleHandles(0, kRenderTimeoutMs, 1, &job->done, &index) != S_OK) {
        // Délai dépassé : le rendu est prié de s'arrêter ; le fil garde sa
        // place jusqu'à sa vraie fin
        cancel_job(*job);
        return false;
    }
    if (!job->ok) {
        return false;
    }
    png = std::move(job->png);
    return true;
}

}  // namespace mv
