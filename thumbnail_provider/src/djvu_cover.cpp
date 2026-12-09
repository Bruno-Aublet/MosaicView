#include "djvu_cover.h"

#include <algorithm>
#include <cstring>

#include "mv_limits.h"

// Bibliothèque Rust thumbnail_provider/djvu_cover (src/lib.rs)
extern "C" {
struct MvDjvuCover {
    std::uint32_t width;
    std::uint32_t height;
    std::uint8_t* bgra;
    std::size_t len;
};
struct MvDjvuLimits {
    std::uint64_t max_pages;
    std::uint64_t max_pixels;
    std::uint64_t max_member_size;
};
typedef std::size_t (*MvReadAt)(void* context, std::uint64_t offset, std::uint8_t* buffer,
                                 std::size_t len);
int mv_djvu_cover(MvReadAt read_at, void* context, std::uint64_t file_size, std::uint32_t max_side,
                  const MvDjvuLimits* limits, MvDjvuCover* out);
void mv_djvu_cover_free(MvDjvuCover* out);
}

namespace mv {

namespace {

// Lecture demandée par la bibliothèque Rust : `len` octets du flux à la
// position `offset` ; rend le nombre d'octets lus (0 en cas d'erreur). Elle
// ne lit que les parties du document dont djvu-rs a besoin pour la première
// page (djvu_cover/src/lib.rs, load_for_first_page).
struct StreamReader {
    IStream* stream;
    std::uint64_t bytes_read;  // total lu, pour les essais
};

std::size_t read_stream_at(void* context, std::uint64_t offset, std::uint8_t* buffer, std::size_t len) {
    auto* reader = static_cast<StreamReader*>(context);
    IStream* stream = reader->stream;
    LARGE_INTEGER position{};
    position.QuadPart = static_cast<LONGLONG>(offset);
    if (FAILED(stream->Seek(position, STREAM_SEEK_SET, nullptr))) {
        return 0;
    }
    std::size_t done = 0;
    while (done < len) {
        ULONG chunk = static_cast<ULONG>(std::min<std::size_t>(len - done, 16u * 1024 * 1024));
        ULONG received = 0;
        HRESULT hr = stream->Read(buffer + done, chunk, &received);
        if (FAILED(hr) || received == 0) {
            break;
        }
        done += received;
    }
    reader->bytes_read += done;
    return done;
}

}  // namespace

bool is_djvu_head(const std::uint8_t* head, std::size_t size) {
    return size >= 16 && std::memcmp(head, "AT&TFORM", 8) == 0 &&
           (std::memcmp(head + 12, "DJVU", 4) == 0 || std::memcmp(head + 12, "DJVM", 4) == 0);
}

bool render_djvu_cover(IStream* stream, UINT size, std::uint32_t& width, std::uint32_t& height,
                       std::vector<std::uint8_t>& bgra, std::uint64_t* bytes_read) {
    STATSTG stat{};
    if (FAILED(stream->Stat(&stat, STATFLAG_NONAME)) || stat.cbSize.QuadPart == 0 ||
        stat.cbSize.QuadPart > kMaxDjvuFile) {
        return false;
    }
    const MvDjvuLimits limits{kMaxArchiveMembers, kMaxImagePixels, kMaxMemberSize};
    MvDjvuCover cover{};
    StreamReader reader{stream, 0};
    int found = mv_djvu_cover(read_stream_at, &reader, stat.cbSize.QuadPart, size, &limits, &cover);
    if (bytes_read != nullptr) {
        *bytes_read = reader.bytes_read;
    }
    if (found != 1) {
        return false;
    }
    bool ok = cover.bgra != nullptr &&
              cover.len == static_cast<std::size_t>(cover.width) * cover.height * 4;
    if (ok) {
        width = cover.width;
        height = cover.height;
        bgra.assign(cover.bgra, cover.bgra + cover.len);
    }
    mv_djvu_cover_free(&cover);
    return ok;
}

HRESULT make_djvu_thumbnail(IStream* stream, UINT size, HBITMAP* bitmap, WTS_ALPHATYPE* alpha) {
    std::uint32_t width = 0;
    std::uint32_t height = 0;
    std::vector<std::uint8_t> bgra;
    if (!render_djvu_cover(stream, size, width, height, bgra)) {
        return E_FAIL;
    }
    BITMAPINFO info{};
    info.bmiHeader.biSize = sizeof(info.bmiHeader);
    info.bmiHeader.biWidth = static_cast<LONG>(width);
    info.bmiHeader.biHeight = -static_cast<LONG>(height);  // lignes de haut en bas
    info.bmiHeader.biPlanes = 1;
    info.bmiHeader.biBitCount = 32;
    info.bmiHeader.biCompression = BI_RGB;
    void* bits = nullptr;
    HBITMAP result = CreateDIBSection(nullptr, &info, DIB_RGB_COLORS, &bits, nullptr, 0);
    if (result == nullptr) {
        return E_OUTOFMEMORY;
    }
    std::memcpy(bits, bgra.data(), bgra.size());
    *bitmap = result;
    // Page opaque : un DjVu n'a pas de transparence
    *alpha = WTSAT_RGB;
    return S_OK;
}

}  // namespace mv
