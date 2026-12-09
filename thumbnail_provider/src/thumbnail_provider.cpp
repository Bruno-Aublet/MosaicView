#include "thumbnail_provider.h"

#include <shlwapi.h>

#include <vector>

#include "archive_cover.h"
#include "djvu_cover.h"
#include "image_decode.h"
#include "pdf_render.h"

namespace mv {

std::atomic<long> g_module_references{0};

ThumbnailProvider::ThumbnailProvider() {
    ++g_module_references;
}

ThumbnailProvider::~ThumbnailProvider() {
    --g_module_references;
}

IFACEMETHODIMP ThumbnailProvider::QueryInterface(REFIID riid, void** object) {
    static const QITAB interfaces[] = {
        QITABENT(ThumbnailProvider, IInitializeWithStream),
        QITABENT(ThumbnailProvider, IThumbnailProvider),
        {nullptr, 0},
    };
    return QISearch(this, interfaces, riid, object);
}

IFACEMETHODIMP_(ULONG) ThumbnailProvider::AddRef() {
    return ++references_;
}

IFACEMETHODIMP_(ULONG) ThumbnailProvider::Release() {
    ULONG remaining = --references_;
    if (remaining == 0) {
        delete this;
    }
    return remaining;
}

IFACEMETHODIMP ThumbnailProvider::Initialize(IStream* stream, DWORD /*mode*/) {
    if (stream == nullptr) {
        return E_INVALIDARG;
    }
    if (stream_) {
        return HRESULT_FROM_WIN32(ERROR_ALREADY_INITIALIZED);
    }
    return stream->QueryInterface(IID_PPV_ARGS(&stream_));
}

IFACEMETHODIMP ThumbnailProvider::GetThumbnail(UINT size, HBITMAP* bitmap, WTS_ALPHATYPE* alpha) {
    if (bitmap == nullptr || alpha == nullptr) {
        return E_POINTER;
    }
    *bitmap = nullptr;
    *alpha = WTSAT_UNKNOWN;
    if (!stream_ || size == 0) {
        return E_UNEXPECTED;
    }
    // Aucune exception ne sort vers Windows : un fichier illisible donne
    // seulement « pas de miniature », et l'Explorateur garde l'icône
    try {
        std::vector<std::uint8_t> cover;
        switch (read_archive_cover(stream_.Get(), cover)) {
            case Cover::Found:
                break;
            case Cover::Pdf:
                if (!render_pdf_cover(stream_.Get(), size, cover)) {
                    return E_FAIL;
                }
                break;
            case Cover::Djvu:
                return make_djvu_thumbnail(stream_.Get(), size, bitmap, alpha);
            case Cover::Absent:
                return E_FAIL;
        }
        return make_thumbnail(cover, size, bitmap, alpha);
    } catch (...) {
        return E_FAIL;
    }
}

}  // namespace mv
