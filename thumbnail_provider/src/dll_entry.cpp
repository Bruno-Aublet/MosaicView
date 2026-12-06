// Points d'entrée de la DLL appelés par Windows (COM) : création du
// fournisseur de miniatures et autorisation de décharger la DLL.
//
// L'inscription dans le registre n'est pas faite ici : la DLL n'exporte ni
// DllRegisterServer ni DllUnregisterServer.

#include <windows.h>
#include <shlwapi.h>

#include <wrl/client.h>

#include <cstring>
#include <new>
#include <vector>

#include "archive_cover.h"
#include "pdf_render.h"
#include "thumbnail_provider.h"

namespace {

class ClassFactory final : public IClassFactory {
public:
    IFACEMETHODIMP QueryInterface(REFIID riid, void** object) override {
        if (object == nullptr) {
            return E_POINTER;
        }
        if (riid == IID_IUnknown || riid == IID_IClassFactory) {
            *object = static_cast<IClassFactory*>(this);
            AddRef();
            return S_OK;
        }
        *object = nullptr;
        return E_NOINTERFACE;
    }

    // Fabrique statique : sa durée de vie est celle de la DLL, comptée par
    // LockServer
    IFACEMETHODIMP_(ULONG) AddRef() override { return 2; }
    IFACEMETHODIMP_(ULONG) Release() override { return 1; }

    IFACEMETHODIMP CreateInstance(IUnknown* outer, REFIID riid, void** object) override {
        if (object == nullptr) {
            return E_POINTER;
        }
        *object = nullptr;
        if (outer != nullptr) {
            return CLASS_E_NOAGGREGATION;
        }
        auto* provider = new (std::nothrow) mv::ThumbnailProvider();
        if (provider == nullptr) {
            return E_OUTOFMEMORY;
        }
        HRESULT hr = provider->QueryInterface(riid, object);
        provider->Release();
        return hr;
    }

    IFACEMETHODIMP LockServer(BOOL lock) override {
        if (lock) {
            ++mv::g_module_references;
        } else {
            --mv::g_module_references;
        }
        return S_OK;
    }
};

ClassFactory g_factory;

}  // namespace

BOOL APIENTRY DllMain(HMODULE module, DWORD reason, LPVOID /*reserved*/) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
    }
    return TRUE;
}

STDAPI DllGetClassObject(REFCLSID clsid, REFIID riid, void** object) {
    if (object == nullptr) {
        return E_POINTER;
    }
    *object = nullptr;
    if (clsid != mv::kThumbnailProviderClsid) {
        return CLASS_E_CLASSNOTAVAILABLE;
    }
    return g_factory.QueryInterface(riid, object);
}

STDAPI DllCanUnloadNow() {
    return mv::g_module_references == 0 ? S_OK : S_FALSE;
}

namespace {

// Résultat d'un export de test copié pour l'appelant (CoTaskMemFree)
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

// Réservée aux tests (jamais appelée par Windows) : octets de la page de
// couverture choisie pour le fichier `path`, à comparer à celle de
// MosaicView (archive_members.first_page). *data est à libérer par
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

// Réservée aux tests : PNG de la première page du PDF `path`, rendue comme
// pour une miniature de `thumb_size` pixels. S_FALSE : pas un PDF, ou rendu
// impossible.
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
