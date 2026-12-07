// Exports d'essai, compilés seulement dans MosaicViewThumbnailsTest.dll
// (CMakeLists.txt), jamais dans la DLL livrée : les scripts de
// thumbnail_provider/tests/ comparent par eux la couverture choisie par la
// DLL à celle de MosaicView.

#include <windows.h>
#include <shlwapi.h>

#include <wrl/client.h>

#include <cstring>
#include <vector>

#include "archive_cover.h"
#include "pdf_render.h"

namespace {

// Résultat copié pour l'appelant (CoTaskMemFree)
HRESULT hand_over(const std::vector<std::uint8_t>& bytes, void** data, unsigned long long* size) {
    void* copy = CoTaskMemAlloc(bytes.size());
    if (copy == nullptr) {
        return E_OUTOFMEMORY;
    }
    std::memcpy(copy, bytes.data(), bytes.size());
    *data = copy;
    *size = bytes.size();
    return S_OK;
}

// Code de retour de MosaicViewTestCover pour un PDF
constexpr HRESULT kTestIsPdf = 2;

}  // namespace

// Octets de la page de couverture choisie pour le fichier `path`, à comparer
// à celle de MosaicView (archive_members.first_page). *data est à libérer par
// CoTaskMemFree. S_FALSE : pas de couverture ; 2 : le fichier est un PDF.
STDAPI MosaicViewTestCover(const wchar_t* path, void** data, unsigned long long* size) {
    if (path == nullptr || data == nullptr || size == nullptr) {
        return E_POINTER;
    }
    *data = nullptr;
    *size = 0;
    Microsoft::WRL::ComPtr<IStream> stream;
    HRESULT hr = SHCreateStreamOnFileEx(path, STGM_READ | STGM_SHARE_DENY_NONE, 0, FALSE, nullptr, &stream);
    if (FAILED(hr)) {
        return hr;
    }
    try {
        std::vector<std::uint8_t> cover;
        switch (mv::read_archive_cover(stream.Get(), cover)) {
            case mv::Cover::Found:
                return hand_over(cover, data, size);
            case mv::Cover::Pdf:
                return kTestIsPdf;
            case mv::Cover::Absent:
                break;
        }
        return S_FALSE;
    } catch (...) {
        return E_FAIL;
    }
}

// PNG de la première page du PDF `path`, rendue comme pour une miniature de
// `thumb_size` pixels. S_FALSE : pas un PDF, ou rendu impossible.
STDAPI MosaicViewTestPdf(const wchar_t* path, unsigned int thumb_size, void** data, unsigned long long* size) {
    if (path == nullptr || data == nullptr || size == nullptr) {
        return E_POINTER;
    }
    *data = nullptr;
    *size = 0;
    // Le fil de l'appelant (Python) n'a pas forcément COM
    HRESULT init = CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);
    HRESULT result = S_FALSE;
    {
        Microsoft::WRL::ComPtr<IStream> stream;
        result = SHCreateStreamOnFileEx(path, STGM_READ | STGM_SHARE_DENY_NONE, 0, FALSE, nullptr, &stream);
        if (SUCCEEDED(result)) {
            try {
                std::vector<std::uint8_t> png;
                result = S_FALSE;
                if (mv::read_archive_cover(stream.Get(), png) == mv::Cover::Pdf &&
                    mv::render_pdf_cover(stream.Get(), thumb_size, png)) {
                    result = hand_over(png, data, size);
                }
            } catch (...) {
                result = E_FAIL;
            }
        }
    }
    if (SUCCEEDED(init)) {
        CoUninitialize();
    }
    return result;
}
