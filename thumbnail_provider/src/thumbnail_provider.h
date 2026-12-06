#pragma once

// Fournisseur de miniatures appelé par l'Explorateur (IThumbnailProvider).
// Windows le charge dans un processus à part (dllhost.exe) : un plantage n'y
// emporte jamais l'Explorateur.

#include <windows.h>
#include <propsys.h>
#include <thumbcache.h>
#include <wrl/client.h>

#include <atomic>

namespace mv {

// Identifiant du fournisseur, inscrit dans le registre pour chaque extension
// {8BD7A98C-D1BA-49F7-9978-6B5F7219554F}
inline constexpr CLSID kThumbnailProviderClsid = {
    0x8bd7a98c, 0xd1ba, 0x49f7, {0x99, 0x78, 0x6b, 0x5f, 0x72, 0x19, 0x55, 0x4f}};

// Objets vivants et verrous de la fabrique : la DLL n'est déchargée qu'à zéro
extern std::atomic<long> g_module_references;

class ThumbnailProvider final : public IInitializeWithStream, public IThumbnailProvider {
public:
    ThumbnailProvider();

    // IUnknown
    IFACEMETHODIMP QueryInterface(REFIID riid, void** object) override;
    IFACEMETHODIMP_(ULONG) AddRef() override;
    IFACEMETHODIMP_(ULONG) Release() override;

    // IInitializeWithStream : contenu du fichier, jamais son chemin
    IFACEMETHODIMP Initialize(IStream* stream, DWORD mode) override;

    // IThumbnailProvider
    IFACEMETHODIMP GetThumbnail(UINT size, HBITMAP* bitmap, WTS_ALPHATYPE* alpha) override;

private:
    ~ThumbnailProvider();

    std::atomic<ULONG> references_{1};
    Microsoft::WRL::ComPtr<IStream> stream_;
};

}  // namespace mv
