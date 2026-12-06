// Charge MosaicViewThumbnails.dll sans inscription, demande la miniature de
// chaque fichier et l'enregistre en PNG. Usage :
// harness.exe <dll> <taille> <dossier_sortie> <fichier>...
#include <windows.h>
#include <shlwapi.h>
#include <thumbcache.h>
#include <wincodec.h>
#include <wrl/client.h>
#include <cstdio>
#include <string>

using Microsoft::WRL::ComPtr;
typedef HRESULT(STDAPICALLTYPE* GetClassObjectFn)(REFCLSID, REFIID, void**);
static const CLSID kClsid = {0x8bd7a98c, 0xd1ba, 0x49f7, {0x99, 0x78, 0x6b, 0x5f, 0x72, 0x19, 0x55, 0x4f}};

static void pixel(const BITMAP& bm, int x, int y, int out[4]) {
    const BYTE* p = static_cast<const BYTE*>(bm.bmBits) + y * bm.bmWidthBytes + x * 4;
    out[0] = p[2]; out[1] = p[1]; out[2] = p[0]; out[3] = p[3];
}

static void save_png(IWICImagingFactory* f, HBITMAP bmp, const std::wstring& path) {
    ComPtr<IWICBitmap> wb;
    if (FAILED(f->CreateBitmapFromHBITMAP(bmp, nullptr, WICBitmapUsePremultipliedAlpha, &wb))) return;
    ComPtr<IWICStream> s; f->CreateStream(&s);
    if (FAILED(s->InitializeFromFilename(path.c_str(), GENERIC_WRITE))) return;
    ComPtr<IWICBitmapEncoder> enc; f->CreateEncoder(GUID_ContainerFormatPng, nullptr, &enc);
    enc->Initialize(s.Get(), WICBitmapEncoderNoCache);
    ComPtr<IWICBitmapFrameEncode> fr; enc->CreateNewFrame(&fr, nullptr);
    fr->Initialize(nullptr);
    fr->WriteSource(wb.Get(), nullptr);
    fr->Commit(); enc->Commit();
}

int wmain(int argc, wchar_t** argv) {
    if (argc < 5) return 2;
    CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);
    HMODULE dll = LoadLibraryW(argv[1]);
    if (!dll) { wprintf(L"DLL introuvable\n"); return 1; }
    auto get = reinterpret_cast<GetClassObjectFn>(GetProcAddress(dll, "DllGetClassObject"));
    ComPtr<IClassFactory> factory;
    HRESULT hr = get(kClsid, IID_PPV_ARGS(&factory));
    if (FAILED(hr)) { wprintf(L"DllGetClassObject %08lx\n", hr); return 1; }
    ComPtr<IWICImagingFactory> wic;
    CoCreateInstance(CLSID_WICImagingFactory, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&wic));
    UINT size = static_cast<UINT>(_wtoi(argv[2]));
    std::wstring out_dir = argv[3];
    for (int i = 4; i < argc; ++i) {
        std::wstring file = argv[i];
        std::wstring base = PathFindFileNameW(file.c_str());
        ComPtr<IStream> stream;
        hr = SHCreateStreamOnFileEx(file.c_str(), STGM_READ | STGM_SHARE_DENY_NONE, 0, FALSE, nullptr, &stream);
        if (FAILED(hr)) { wprintf(L"%s\tERREUR_OUVERTURE\n", base.c_str()); continue; }
        ComPtr<IInitializeWithStream> init;
        factory->CreateInstance(nullptr, IID_PPV_ARGS(&init));
        init->Initialize(stream.Get(), STGM_READ);
        ComPtr<IThumbnailProvider> provider;
        init.As(&provider);
        HBITMAP bmp = nullptr;
        WTS_ALPHATYPE alpha;
        ULONGLONG t0 = GetTickCount64();
        hr = provider->GetThumbnail(size, &bmp, &alpha);
        ULONGLONG ms = GetTickCount64() - t0;
        if (FAILED(hr)) { wprintf(L"%s\tAUCUNE\t%llums\n", base.c_str(), ms); continue; }
        BITMAP bm{};
        GetObjectW(bmp, sizeof(bm), &bm);
        int top[4], mid[4], bottom[4];
        pixel(bm, bm.bmWidth / 2, 2, top);
        pixel(bm, bm.bmWidth / 2, bm.bmHeight / 2, mid);
        pixel(bm, bm.bmWidth / 2, bm.bmHeight - 3, bottom);
        wprintf(L"%s\t%ldx%ld\tcentre=%d,%d,%d,%d\thaut=%d,%d,%d\tbas=%d,%d,%d\tcoin_alpha=%d\t%llums\n",
                base.c_str(), bm.bmWidth, bm.bmHeight, mid[0], mid[1], mid[2], mid[3],
                top[0], top[1], top[2], bottom[0], bottom[1], bottom[2],
                static_cast<const BYTE*>(bm.bmBits)[3], ms);
        save_png(wic.Get(), bmp, out_dir + L"\\" + base + L".png");
        DeleteObject(bmp);
    }
    return 0;
}
