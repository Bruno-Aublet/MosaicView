// Interroge le Shell comme l'Explorateur : fournisseur trouvé pour .cbz, puis
// demande de miniature par IThumbnailCache (cache, dllhost) et par
// IShellItemImageFactory. Usage : probe.exe <fichier>
#include <windows.h>
#include <shlobj.h>
#include <shlwapi.h>
#include <thumbcache.h>
#include <cstdio>

int wmain(int argc, wchar_t** argv) {
    CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);
    wchar_t buf[512]; DWORD n = 512;
    HRESULT hr = AssocQueryStringW(0, ASSOCSTR_SHELLEXTENSION, L".cbz",
                                   L"{e357fccd-a995-4576-b01f-234630154e96}", buf, &n);
    wprintf(L"Fournisseur trouve pour .cbz : hr=%08lx %s\n", hr, SUCCEEDED(hr) ? buf : L"");
    if (argc < 2) return 0;

    IShellItem* item = nullptr;
    hr = SHCreateItemFromParsingName(argv[1], nullptr, IID_PPV_ARGS(&item));
    wprintf(L"ShellItem : hr=%08lx\n", hr);
    if (FAILED(hr)) return 1;

    IThumbnailCache* cache = nullptr;
    hr = CoCreateInstance(CLSID_LocalThumbnailCache, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&cache));
    if (SUCCEEDED(hr)) {
        ISharedBitmap* shared = nullptr;
        WTS_CACHEFLAGS flags{};
        WTS_THUMBNAILID id{};
        hr = cache->GetThumbnail(item, 256, WTS_EXTRACT | WTS_FORCEEXTRACTION, &shared, &flags, &id);
        wprintf(L"IThumbnailCache (extraction forcee) : hr=%08lx flags=%x\n", hr, flags);
        if (shared) {
            SIZE s{}; shared->GetSize(&s); wprintf(L"  taille %ldx%ld\n", s.cx, s.cy); shared->Release();
        }
        cache->Release();
    }

    IShellItemImageFactory* factory = nullptr;
    hr = item->QueryInterface(IID_PPV_ARGS(&factory));
    if (SUCCEEDED(hr)) {
        HBITMAP bmp = nullptr;
        hr = factory->GetImage({256, 256}, SIIGBF_THUMBNAILONLY, &bmp);
        wprintf(L"IShellItemImageFactory (miniature seule) : hr=%08lx\n", hr);
        if (bmp) {
            BITMAP bm{}; GetObjectW(bmp, sizeof(bm), &bm); wprintf(L"  taille %ldx%ld\n", bm.bmWidth, bm.bmHeight);
            DeleteObject(bmp);
        }
        factory->Release();
    }
    item->Release();
    return 0;
}
