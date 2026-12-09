#include "archive_cover.h"

#include <algorithm>
#include <cstring>
#include <string>

#include "cbz_reader.h"
#include "djvu_cover.h"
#include "mobi_reader.h"
#include "mv_limits.h"
#include "page_order.h"
#include "py_text.h"
#include "sevenzip.h"
#include "tar_reader.h"

namespace mv {

namespace {

constexpr std::uint32_t kAttributeDirectory = 0x10;  // FILE_ATTRIBUTE_DIRECTORY

// Nom de page d'un membre lu par 7-Zip, comme MosaicView le nomme ; vide si
// le membre n'est pas un fichier
std::u32string page_name(unsigned char format, const sevenzip::Item& item) {
    std::u32string path = utf16_to_u32(item.path.data(), item.path.size());
    if (format == sz::kFormat7z) {
        // archive_members._list_7z_members : ligne « Path = … » de
        // `7z l -slt`, espaces de fin retirés (strip de la ligne) ; dossier
        // si le chemin finit par une barre ou si les attributs contiennent D
        path = py_rstrip(path);
        if (path.empty() || path.back() == U'/' || path.back() == U'\\') {
            return {};
        }
        if (item.has_attrib && (item.attrib & kAttributeDirectory) != 0) {
            return {};
        }
        std::replace(path.begin(), path.end(), U'\\', U'/');
        return path;
    }
    // RAR, lu dans MosaicView par rarfile : « \ » devient « / », barres de
    // fin retirées ; un dossier n'est pas une page
    if (item.is_dir) {
        return {};
    }
    std::replace(path.begin(), path.end(), U'\\', U'/');
    while (!path.empty() && path.back() == U'/') {
        path.pop_back();
    }
    return path;
}

// CBR et CB7, lus par 7z.dll
bool read_7zip_cover(unsigned char format, IStream* stream, std::vector<std::uint8_t>& cover) {
    sevenzip::Archive archive;
    std::vector<sevenzip::Item> items;
    if (!archive.open(format, stream) || !archive.items(items)) {
        return false;
    }
    // Première image dans l'ordre de natural_key ; à clés égales, la
    // première de l'archive
    long long best = -1;
    NaturalKey best_key;
    for (std::size_t i = 0; i < items.size(); ++i) {
        std::u32string name = page_name(format, items[i]);
        if (name.empty() || !is_image_name(name)) {
            continue;
        }
        NaturalKey key = natural_key(name);
        if (best < 0 || natural_less(key, best_key)) {
            best = static_cast<long long>(i);
            best_key = std::move(key);
        }
    }
    if (best < 0) {
        return false;
    }
    const sevenzip::Item& page = items[static_cast<std::size_t>(best)];
    // Taille annoncée contrôlée avant la lecture, puis taille reçue pendant
    if (page.has_size && page.size > kMaxMemberSize) {
        return false;
    }
    return archive.extract(static_cast<std::uint32_t>(best), cover) && !cover.empty();
}

}  // namespace

Cover read_archive_cover(IStream* stream, std::vector<std::uint8_t>& cover) {
    // misnamed_archives._PDF_HEADER_SEARCH : un PDF peut commencer par
    // quelques octets avant son en-tête
    std::uint8_t head[1024] = {};
    LARGE_INTEGER start{};
    ULONG received = 0;
    if (FAILED(stream->Seek(start, STREAM_SEEK_SET, nullptr)) ||
        FAILED(stream->Read(head, sizeof(head), &received))) {
        return Cover::Absent;
    }
    auto found = [](bool ok) { return ok ? Cover::Found : Cover::Absent; };
    // Signatures de archive_type_detector, dans le même ordre
    if (received >= 4 && (std::memcmp(head, "PK\x03\x04", 4) == 0 ||
                          std::memcmp(head, "PK\x05\x06", 4) == 0)) {
        return found(read_cbz_cover(stream, cover));
    }
    if (received >= 7 && std::memcmp(head, "Rar!\x1A\x07\x00", 7) == 0) {
        return found(read_7zip_cover(sz::kFormatRar, stream, cover));
    }
    if (received >= 8 && std::memcmp(head, "Rar!\x1A\x07\x01\x00", 8) == 0) {
        return found(read_7zip_cover(sz::kFormatRar5, stream, cover));
    }
    if (received >= 6 && std::memcmp(head, "7z\xBC\xAF\x27\x1C", 6) == 0) {
        return found(read_7zip_cover(sz::kFormat7z, stream, cover));
    }
    if (is_mobi_head(head, received)) {
        return found(read_mobi_cover(stream, cover));
    }
    if (is_djvu_head(head, received)) {
        return Cover::Djvu;
    }
    // Sans signature fixe : TAR, essayé avant le PDF (un TAR qui contient un
    // PDF porte « %PDF- » dans son premier Ko)
    switch (read_tar_cover(stream, cover)) {
        case TarCover::Found:
            return Cover::Found;
        case TarCover::Absent:
            return Cover::Absent;
        case TarCover::NotTar:
            break;
    }
    static const std::uint8_t kPdfHeader[] = {'%', 'P', 'D', 'F', '-'};
    const std::uint8_t* begin = head;
    const std::uint8_t* end = head + received;
    return std::search(begin, end, std::begin(kPdfHeader), std::end(kPdfHeader)) != end ? Cover::Pdf
                                                                                        : Cover::Absent;
}

}  // namespace mv
