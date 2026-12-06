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
#include <thread>
#include <utility>

#include "mv_limits.h"
#include "thumbnail_provider.h"

namespace mv {

namespace {

namespace pdf = winrt::Windows::Data::Pdf;
namespace streams = winrt::Windows::Storage::Streams;

// Au-delà, pas de miniature : l'Explorateur n'attend pas sans fin une page
// trop lourde à dessiner
constexpr DWORD kRenderTimeoutMs = 30000;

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

    ~Job() {
        if (done != nullptr) {
            CloseHandle(done);
        }
    }
};

bool render_first_page(IStream* stream, UINT size, std::vector<std::uint8_t>& png) {
    streams::IRandomAccessStream input{nullptr};
    winrt::check_hresult(CreateRandomAccessStreamOverStream(
        stream, BSOS_DEFAULT, reinterpret_cast<const GUID&>(winrt::guid_of<streams::IRandomAccessStream>()),
        winrt::put_abi(input)));
    pdf::PdfDocument document = pdf::PdfDocument::LoadFromStreamAsync(input).get();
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
    page.RenderToStreamAsync(output, options).get();
    std::uint64_t length = output.Size();
    if (length == 0 || length > kMaxMemberSize) {
        return false;
    }
    streams::DataReader reader(output.GetInputStreamAt(0));
    reader.LoadAsync(static_cast<std::uint32_t>(length)).get();
    png.resize(static_cast<std::size_t>(length));
    reader.ReadBytes(png);
    return true;
}

// Fil de rendu, en appartement multithread : les opérations asynchrones de
// Windows ne s'attendent pas dans le fil où l'Explorateur appelle la DLL
void run(std::shared_ptr<Job> job) {
    winrt::init_apartment(winrt::apartment_type::multi_threaded);
    try {
        Microsoft::WRL::ComPtr<IStream> stream;
        IStream* marshaled = std::exchange(job->marshaled, nullptr);
        if (SUCCEEDED(CoGetInterfaceAndReleaseStream(marshaled, IID_PPV_ARGS(&stream)))) {
            job->ok = render_first_page(stream.Get(), job->size, job->png);
        }
    } catch (...) {
        // PDF illisible, mot de passe, rendu refusé : pas de miniature
        job->ok = false;
    }
    winrt::uninit_apartment();
    SetEvent(job->done);
    --g_module_references;
}

}  // namespace

bool render_pdf_cover(IStream* stream, UINT size, std::vector<std::uint8_t>& png) {
    auto job = std::make_shared<Job>();
    job->size = size;
    job->done = CreateEventW(nullptr, TRUE, FALSE, nullptr);
    if (job->done == nullptr) {
        return false;
    }
    if (FAILED(CoMarshalInterThreadInterfaceInStream(IID_IStream, stream, &job->marshaled))) {
        return false;
    }
    // La DLL reste chargée tant que le fil de rendu travaille
    ++g_module_references;
    try {
        std::thread(run, job).detach();
    } catch (...) {
        --g_module_references;
        IStream* marshaled = std::exchange(job->marshaled, nullptr);
        LARGE_INTEGER start{};
        marshaled->Seek(start, STREAM_SEEK_SET, nullptr);
        CoReleaseMarshalData(marshaled);
        marshaled->Release();
        return false;
    }
    // Attente qui laisse passer les appels du fil de rendu vers le flux de
    // l'Explorateur, rattaché au fil appelant
    DWORD index = 0;
    if (CoWaitForMultipleHandles(0, kRenderTimeoutMs, 1, &job->done, &index) != S_OK || !job->ok) {
        return false;
    }
    png = std::move(job->png);
    return true;
}

}  // namespace mv
