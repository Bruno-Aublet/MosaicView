#include "image_decode.h"

#include <propidl.h>
#include <wincodec.h>
#include <wrl/client.h>

#include <algorithm>
#include <cstring>

#include "mv_limits.h"

using Microsoft::WRL::ComPtr;

namespace mv {

namespace {

#define MV_RETURN_IF_FAILED(expr)        \
    do {                                 \
        HRESULT hr_ = (expr);            \
        if (FAILED(hr_)) return hr_;     \
    } while (0)

bool starts_with(const std::vector<std::uint8_t>& data, std::size_t offset,
                 const void* prefix, std::size_t length) {
    return data.size() >= offset + length &&
           std::memcmp(data.data() + offset, prefix, length) == 0;
}

// Format réel d'après les premiers octets, mêmes signatures que Pillow. Le
// décodeur est ensuite choisi d'après ce format : WIC n'essaie jamais les
// autres décodeurs installés sur la machine (RAW d'appareils photo, DDS,
// décodeurs d'autres logiciels), qui n'ont rien à faire dans une BD.
bool container_format(const std::vector<std::uint8_t>& data, GUID& container) {
    static const std::uint8_t kJpeg[] = {0xFF, 0xD8, 0xFF};
    static const std::uint8_t kPng[] = {0x89, 'P', 'N', 'G', 0x0D, 0x0A, 0x1A, 0x0A};
    static const std::uint8_t kTiffLe[] = {'I', 'I', 0x2A, 0x00};
    static const std::uint8_t kTiffBe[] = {'M', 'M', 0x00, 0x2A};
    static const std::uint8_t kIco[] = {0x00, 0x00, 0x01, 0x00};

    if (starts_with(data, 0, kJpeg, sizeof(kJpeg))) {
        container = GUID_ContainerFormatJpeg;
    } else if (starts_with(data, 0, kPng, sizeof(kPng))) {
        container = GUID_ContainerFormatPng;
    } else if (starts_with(data, 0, "GIF87a", 6) || starts_with(data, 0, "GIF89a", 6)) {
        container = GUID_ContainerFormatGif;
    } else if (starts_with(data, 0, "BM", 2)) {
        container = GUID_ContainerFormatBmp;
    } else if (starts_with(data, 0, kTiffLe, sizeof(kTiffLe)) ||
               starts_with(data, 0, kTiffBe, sizeof(kTiffBe))) {
        container = GUID_ContainerFormatTiff;
    } else if (starts_with(data, 0, kIco, sizeof(kIco))) {
        container = GUID_ContainerFormatIco;
    } else if (starts_with(data, 0, "RIFF", 4) && starts_with(data, 8, "WEBP", 4)) {
        // Décodeur fourni par l'extension « Images WebP » de Windows
        container = GUID_ContainerFormatWebp;
    } else if (starts_with(data, 4, "ftyp", 4) &&
               (starts_with(data, 8, "avif", 4) || starts_with(data, 8, "avis", 4))) {
        // AVIF : décodeur HEIF de Windows (extensions « HEIF » et « AV1 »)
        container = GUID_ContainerFormatHeif;
    } else {
        return false;
    }
    return true;
}

// Orientation EXIF (1 à 8) de l'image, 1 si absente ou illisible
// (entries.exif_orientation)
int exif_orientation(IWICBitmapFrameDecode* frame) {
    ComPtr<IWICMetadataQueryReader> reader;
    if (FAILED(frame->GetMetadataQueryReader(&reader))) {
        return 1;
    }
    PROPVARIANT value;
    PropVariantInit(&value);
    int orientation = 1;
    if (SUCCEEDED(reader->GetMetadataByName(L"System.Photo.Orientation", &value)) &&
        value.vt == VT_UI2) {
        orientation = value.uiVal;
    }
    PropVariantClear(&value);
    return orientation >= 1 && orientation <= 8 ? orientation : 1;
}

// Une transformation simple (rotation horaire ou retournement), résultat
// gardé en mémoire : l'image est déjà réduite à la taille de la miniature
HRESULT transform(IWICImagingFactory* factory, ComPtr<IWICBitmapSource>& source,
                  WICBitmapTransformOptions option) {
    ComPtr<IWICBitmapFlipRotator> rotator;
    MV_RETURN_IF_FAILED(factory->CreateBitmapFlipRotator(&rotator));
    MV_RETURN_IF_FAILED(rotator->Initialize(source.Get(), option));
    ComPtr<IWICBitmap> result;
    MV_RETURN_IF_FAILED(factory->CreateBitmapFromSource(rotator.Get(), WICBitmapCacheOnLoad, &result));
    source = result;
    return S_OK;
}

// Image dans le sens d'affichage, comme ImageOps.exif_transpose
HRESULT apply_orientation(IWICImagingFactory* factory, ComPtr<IWICBitmapSource>& source,
                          int orientation) {
    switch (orientation) {
        case 2:
            return transform(factory, source, WICBitmapTransformFlipHorizontal);
        case 3:
            return transform(factory, source, WICBitmapTransformRotate180);
        case 4:
            return transform(factory, source, WICBitmapTransformFlipVertical);
        case 5:  // transposition : quart de tour horaire, puis miroir
            MV_RETURN_IF_FAILED(transform(factory, source, WICBitmapTransformRotate90));
            return transform(factory, source, WICBitmapTransformFlipHorizontal);
        case 6:
            return transform(factory, source, WICBitmapTransformRotate90);
        case 7:  // transversale : trois quarts de tour horaires, puis miroir
            MV_RETURN_IF_FAILED(transform(factory, source, WICBitmapTransformRotate270));
            return transform(factory, source, WICBitmapTransformFlipHorizontal);
        case 8:
            return transform(factory, source, WICBitmapTransformRotate270);
        default:
            return S_OK;
    }
}

}  // namespace

HRESULT make_thumbnail(const std::vector<std::uint8_t>& data, UINT size,
                       HBITMAP* bitmap, WTS_ALPHATYPE* alpha) {
    GUID container;
    if (data.empty() || data.size() > kMaxMemberSize || !container_format(data, container)) {
        return E_FAIL;
    }

    ComPtr<IWICImagingFactory> factory;
    MV_RETURN_IF_FAILED(CoCreateInstance(CLSID_WICImagingFactory, nullptr, CLSCTX_INPROC_SERVER,
                                         IID_PPV_ARGS(&factory)));
    ComPtr<IWICStream> stream;
    MV_RETURN_IF_FAILED(factory->CreateStream(&stream));
    MV_RETURN_IF_FAILED(stream->InitializeFromMemory(const_cast<BYTE*>(data.data()),
                                                     static_cast<DWORD>(data.size())));
    ComPtr<IWICBitmapDecoder> decoder;
    MV_RETURN_IF_FAILED(factory->CreateDecoder(container, nullptr, &decoder));
    MV_RETURN_IF_FAILED(decoder->Initialize(stream.Get(), WICDecodeMetadataCacheOnDemand));

    UINT frame_count = 0;
    MV_RETURN_IF_FAILED(decoder->GetFrameCount(&frame_count));
    if (frame_count == 0) {
        return E_FAIL;
    }

    // Première image ; pour une icône, la plus grande, que Pillow ouvre
    UINT chosen = 0;
    if (container == GUID_ContainerFormatIco) {
        std::uint64_t largest = 0;
        for (UINT i = 0; i < frame_count; ++i) {
            ComPtr<IWICBitmapFrameDecode> candidate;
            UINT w = 0, h = 0;
            if (SUCCEEDED(decoder->GetFrame(i, &candidate)) && SUCCEEDED(candidate->GetSize(&w, &h)) &&
                static_cast<std::uint64_t>(w) * h > largest) {
                largest = static_cast<std::uint64_t>(w) * h;
                chosen = i;
            }
        }
    }
    ComPtr<IWICBitmapFrameDecode> frame;
    MV_RETURN_IF_FAILED(decoder->GetFrame(chosen, &frame));

    // Dimensions de l'en-tête, contrôlées avant tout décodage des pixels
    UINT width = 0, height = 0;
    MV_RETURN_IF_FAILED(frame->GetSize(&width, &height));
    if (width == 0 || height == 0 ||
        static_cast<std::uint64_t>(width) * height > kMaxImagePixels) {
        return E_FAIL;
    }
    // Animation ou TIFF de plusieurs pages : pas d'orientation, comme
    // entries._has_several_images
    int orientation = frame_count == 1 ? exif_orientation(frame.Get()) : 1;

    ComPtr<IWICFormatConverter> converter;
    MV_RETURN_IF_FAILED(factory->CreateFormatConverter(&converter));
    MV_RETURN_IF_FAILED(converter->Initialize(frame.Get(), GUID_WICPixelFormat32bppPBGRA,
                                              WICBitmapDitherTypeNone, nullptr, 0.0,
                                              WICBitmapPaletteTypeCustom));
    ComPtr<IWICBitmapSource> source = converter;

    UINT longest = std::max(width, height);
    if (longest > size) {
        auto scaled = [&](UINT side) {
            std::uint64_t value = (static_cast<std::uint64_t>(side) * size + longest / 2) / longest;
            return static_cast<UINT>(std::max<std::uint64_t>(value, 1));
        };
        ComPtr<IWICBitmapScaler> scaler;
        MV_RETURN_IF_FAILED(factory->CreateBitmapScaler(&scaler));
        MV_RETURN_IF_FAILED(scaler->Initialize(source.Get(), scaled(width), scaled(height),
                                               WICBitmapInterpolationModeFant));
        source = scaler;
    }
    // Image réduite décodée une fois pour toutes, avant de la tourner
    ComPtr<IWICBitmap> reduced;
    MV_RETURN_IF_FAILED(factory->CreateBitmapFromSource(source.Get(), WICBitmapCacheOnLoad, &reduced));
    source = reduced;
    MV_RETURN_IF_FAILED(apply_orientation(factory.Get(), source, orientation));

    UINT out_width = 0, out_height = 0;
    MV_RETURN_IF_FAILED(source->GetSize(&out_width, &out_height));
    BITMAPINFO info{};
    info.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
    info.bmiHeader.biWidth = static_cast<LONG>(out_width);
    info.bmiHeader.biHeight = -static_cast<LONG>(out_height);  // lignes de haut en bas
    info.bmiHeader.biPlanes = 1;
    info.bmiHeader.biBitCount = 32;
    info.bmiHeader.biCompression = BI_RGB;
    void* bits = nullptr;
    HBITMAP result = CreateDIBSection(nullptr, &info, DIB_RGB_COLORS, &bits, nullptr, 0);
    if (result == nullptr) {
        return E_OUTOFMEMORY;
    }
    const UINT stride = out_width * 4;
    HRESULT hr = source->CopyPixels(nullptr, stride, stride * out_height, static_cast<BYTE*>(bits));
    if (FAILED(hr)) {
        DeleteObject(result);
        return hr;
    }
    *bitmap = result;
    *alpha = WTSAT_ARGB;
    return S_OK;
}

}  // namespace mv
