// Points d'entrée de la DLL appelés par Windows (COM) : création du
// fournisseur de miniatures et autorisation de décharger la DLL.
//
// L'inscription dans le registre n'est pas faite ici : la DLL n'exporte ni
// DllRegisterServer ni DllUnregisterServer.

#include <windows.h>

#include <new>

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
