#include "cbz_reader.h"

#include <algorithm>
#include <cstdlib>
#include <cstring>
#include <string>
#include <unordered_map>

#include "epub_order.h"
#include "miniz.h"
#include "mv_limits.h"
#include "page_order.h"
#include "sevenzip.h"
#include "zip_names.h"

namespace mv {

namespace {

// Drapeau « nom en UTF-8 » d'un membre ZIP (bit 11 des drapeaux généraux)
constexpr mz_uint16 kZipUtf8Flag = 0x800;

struct StreamSource {
    IStream* stream;
    std::uint64_t size;
};

// Lecture par miniz d'un morceau du fichier, à la demande : seuls le sommaire
// et la page choisie sont lus, jamais tout le fichier
size_t read_at(void* opaque, mz_uint64 offset, void* buffer, size_t count) {
    auto* source = static_cast<StreamSource*>(opaque);
    if (offset >= source->size) {
        return 0;
    }
    LARGE_INTEGER position;
    position.QuadPart = static_cast<LONGLONG>(offset);
    if (FAILED(source->stream->Seek(position, STREAM_SEEK_SET, nullptr))) {
        return 0;
    }
    auto* out = static_cast<unsigned char*>(buffer);
    size_t total = 0;
    while (total < count) {
        ULONG chunk = static_cast<ULONG>(std::min<size_t>(count - total, 1u << 30));
        ULONG received = 0;
        HRESULT hr = source->stream->Read(out + total, chunk, &received);
        if (FAILED(hr) || received == 0) {
            break;
        }
        total += received;
    }
    return total;
}

// Mémoire de miniz : un bloc plus grand que kMaxZipDirectory est refusé, et
// l'ouverture de l'archive échoue avant que miniz ne copie un sommaire
// démesuré
bool zip_block_allowed(size_t items, size_t size) {
    return size == 0 || items <= kMaxZipDirectory / size;
}

void* zip_alloc(void* /*opaque*/, size_t items, size_t size) {
    return zip_block_allowed(items, size) ? std::malloc(items * size) : nullptr;
}

void zip_free(void* /*opaque*/, void* address) {
    std::free(address);
}

void* zip_realloc(void* /*opaque*/, void* address, size_t items, size_t size) {
    return zip_block_allowed(items, size) ? std::realloc(address, items * size) : nullptr;
}

// Archive refermée quoi qu'il arrive
struct ZipArchive {
    mz_zip_archive zip{};
    bool opened = false;
    ~ZipArchive() {
        if (opened) {
            mz_zip_reader_end(&zip);
        }
    }
};

// archive_type_detector.detect_archive_type : un ZIP dont le premier membre
// « mimetype » contient « application/epub+zip » est un EPUB. Lecture bornée,
// comme MosaicView : un « mimetype » piégé ne se décompresse jamais en entier.
// Tout échec de lecture laisse l'archive traitée comme un CBZ.
bool is_epub(mz_zip_archive* zip, const std::vector<std::u32string>& names) {
    static const char kEpubMimetype[] = "application/epub+zip";
    const std::size_t mimetype_size = sizeof(kEpubMimetype) - 1;
    for (mz_uint i = 0; i < names.size(); ++i) {
        if (names[i] != U"mimetype") {
            continue;
        }
        mz_zip_reader_extract_iter_state* iter = mz_zip_reader_extract_iter_new(zip, i, 0);
        if (iter == nullptr) {
            return false;
        }
        char buffer[sizeof(kEpubMimetype) + 64];
        size_t length = mz_zip_reader_extract_iter_read(iter, buffer, mimetype_size + 64);
        // Membre lu jusqu'au bout (moins d'octets que demandé) : sa somme de
        // contrôle est vérifiée, comme par zipfile. Lu en partie, miniz le
        // déclare inachevé, ce qui n'est pas une erreur.
        bool failed = !mz_zip_reader_extract_iter_free(iter) && length < mimetype_size + 64;
        if (failed) {
            return false;
        }
        // bytes.strip() de Python : espaces ASCII aux deux bouts
        auto is_space = [](char c) {
            return c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\x0b' || c == '\x0c';
        };
        size_t start = 0;
        while (start < length && is_space(buffer[start])) ++start;
        while (length > start && is_space(buffer[length - 1])) --length;
        return length - start == mimetype_size &&
               std::memcmp(buffer + start, kEpubMimetype, mimetype_size) == 0;
    }
    return false;
}

// Membre compressé en bzip2 (12) ou LZMA (14), méthodes que zipfile lit et
// miniz non : données brutes lues après l'en-tête local, décompressées par
// 7z.dll, puis somme de contrôle vérifiée, comme zipfile
MemberRead read_packed_member(StreamSource* source, const mz_zip_archive_file_stat& member,
                              std::uint64_t data_offset, std::vector<std::uint8_t>& data) {
    // Données compressées plus grandes que la limite des données
    // décompressées : propre à la DLL, au-delà de tout fichier réel
    if (member.m_comp_size > 2 * kMaxMemberSize) {
        return MemberRead::Unsupported;
    }
    // Données annoncées au-delà de la fin du fichier : zipfile refuse un
    // membre qui déborde sur la suite de l'archive (« Overlapped entries »).
    // Refusé avant de réserver la taille annoncée, que miniz ne contrôle pas
    // pour un membre ZIP64 et qu'un fichier piégé de quelques Ko porte
    // jusqu'à 1 Go
    if (data_offset > source->size || member.m_comp_size > source->size - data_offset) {
        return MemberRead::Failed;
    }
    std::vector<std::uint8_t> packed(static_cast<std::size_t>(member.m_comp_size));
    packed.resize(read_at(source, data_offset, packed.data(), packed.size()));

    const std::uint8_t* props = nullptr;
    std::size_t props_size = 0;
    std::uint8_t lzma_props[5];
    std::size_t skip = 0;
    std::uint64_t method = sz::kMethodBZip2;
    if (member.m_method == 14) {
        // zipfile.LZMADecompressor : version (2 octets), taille des réglages
        // (2 octets), réglages LZMA1 lus par liblzma (5 octets exactement,
        // lc + lp <= 4). Sans réglages complets, rien n'est décompressé, et
        // zipfile juge ce rien sur la somme de contrôle.
        method = sz::kMethodLzma;
        std::size_t size = packed.size() >= 4 ? static_cast<std::size_t>(packed[2] | (packed[3] << 8)) : 0;
        if (packed.size() <= 4 || packed.size() <= 4 + size) {
            data.clear();
            return member.m_crc32 == 0 ? MemberRead::Ok : MemberRead::Failed;
        }
        std::uint8_t lclppb = packed[4];
        if (size != 5 || lclppb > 224 || (lclppb % 9) + (lclppb / 9) % 5 > 4) {
            return MemberRead::Failed;
        }
        std::memcpy(lzma_props, packed.data() + 4, 5);
        // Dictionnaire ramené à la taille du membre : mêmes octets produits
        // (aucune référence ne remonte avant le début), sans réserver jusqu'à
        // 4 Go pour un fichier piégé
        std::uint32_t dictionary = lzma_props[1] | (lzma_props[2] << 8) | (lzma_props[3] << 16) |
                                   (static_cast<std::uint32_t>(lzma_props[4]) << 24);
        std::uint64_t needed = std::max<std::uint64_t>(member.m_uncomp_size, 4096);
        if (dictionary > needed) {
            dictionary = static_cast<std::uint32_t>(needed);
            for (int k = 0; k < 4; ++k) {
                lzma_props[1 + k] = static_cast<std::uint8_t>(dictionary >> (8 * k));
            }
        }
        props = lzma_props;
        props_size = sizeof(lzma_props);
        skip = 9;
    }

    switch (sevenzip::decode(method, props, props_size, packed.data() + skip, packed.size() - skip,
                             member.m_uncomp_size, data)) {
    case sevenzip::DecodeResult::Ok:
        break;
    case sevenzip::DecodeResult::DataError:
        return MemberRead::Failed;
    case sevenzip::DecodeResult::Unavailable:
        return MemberRead::Unsupported;
    }
    if (mz_crc32(MZ_CRC32_INIT, data.data(), data.size()) != member.m_crc32) {
        data.clear();
        return MemberRead::Failed;
    }
    return MemberRead::Ok;
}

// Membre lu comme par zipfile (ZipFile.read : ZipFile.open puis ZipExtFile),
// après le contrôle de taille de MosaicView. Failed là où zipfile lève une
// erreur ; Unsupported pour ce que la DLL ne sait pas lire (7z.dll absente
// pour bzip2 ou LZMA), ou au-delà de `max_size`.
MemberRead read_member(mz_zip_archive* zip, StreamSource* source, mz_uint index, const std::string& raw_name,
                       bool utf8_flag, std::uint64_t max_size, std::vector<std::uint8_t>& data) {
    data.clear();
    mz_zip_archive_file_stat member{};
    if (!mz_zip_reader_file_stat(zip, index, &member)) {
        return MemberRead::Failed;
    }
    if (member.m_uncomp_size > kMaxMemberSize) {
        return MemberRead::Failed;
    }
    // En-tête local : signature, puis même nom que dans le sommaire
    // (ZipInfo.orig_filename), chacun décodé selon son propre drapeau UTF-8
    unsigned char header[30];
    if (read_at(source, member.m_local_header_ofs, header, sizeof(header)) != sizeof(header) ||
        std::memcmp(header, "PK\x03\x04", 4) != 0) {
        return MemberRead::Failed;
    }
    bool local_utf8 = ((header[6] | (header[7] << 8)) & kZipUtf8Flag) != 0;
    std::size_t name_length = static_cast<std::size_t>(header[26] | (header[27] << 8));
    std::string local_raw(name_length, '\0');
    local_raw.resize(read_at(source, member.m_local_header_ofs + sizeof(header), local_raw.data(), name_length));
    std::u32string central_name;
    std::u32string local_name;
    if (!zipfile_raw_name(raw_name, utf8_flag, central_name) ||
        !zipfile_raw_name(local_raw, local_utf8, local_name) || local_name != central_name) {
        return MemberRead::Failed;
    }
    // Chiffré, données « patchées », chiffrement fort : refusés par zipfile
    if ((member.m_bit_flag & (0x01 | 0x20 | 0x40)) != 0) {
        return MemberRead::Failed;
    }
    if (member.m_method != 0 && member.m_method != MZ_DEFLATED && member.m_method != 12 &&
        member.m_method != 14) {
        return MemberRead::Failed;
    }
    if (member.m_uncomp_size > max_size) {
        return MemberRead::Unsupported;
    }
    if (member.m_method == 12 || member.m_method == 14) {
        std::size_t extra_length = static_cast<std::size_t>(header[28] | (header[29] << 8));
        return read_packed_member(source, member,
                                  member.m_local_header_ofs + sizeof(header) + name_length + extra_length, data);
    }
    // miniz refuse toute donnée au-delà de la taille annoncée, et vérifie la
    // somme de contrôle
    data.resize(static_cast<std::size_t>(member.m_uncomp_size));
    if (!mz_zip_reader_extract_to_mem(zip, index, data.data(), data.size(), 0)) {
        data.clear();
        return MemberRead::Failed;
    }
    return MemberRead::Ok;
}

bool is_directory(const std::u32string& name) {
    return !name.empty() && name.back() == U'/';
}

}  // namespace

bool read_cbz_cover(IStream* stream, std::vector<std::uint8_t>& cover) {
    STATSTG stat{};
    if (FAILED(stream->Stat(&stat, STATFLAG_NONAME))) {
        return false;
    }
    StreamSource source{stream, stat.cbSize.QuadPart};

    // Format réel d'après le début du fichier, comme detect_archive_type :
    // en-tête de membre, ou fin de sommaire d'un ZIP vide
    unsigned char magic[4];
    if (read_at(&source, 0, magic, sizeof(magic)) != sizeof(magic)) {
        return false;
    }
    if (std::memcmp(magic, "PK\x03\x04", 4) != 0 && std::memcmp(magic, "PK\x05\x06", 4) != 0) {
        return false;
    }

    ZipArchive archive;
    archive.zip.m_pRead = read_at;
    archive.zip.m_pIO_opaque = &source;
    archive.zip.m_pAlloc = zip_alloc;
    archive.zip.m_pFree = zip_free;
    archive.zip.m_pRealloc = zip_realloc;
    if (!mz_zip_reader_init(&archive.zip, source.size, MZ_ZIP_FLAG_DO_NOT_SORT_CENTRAL_DIRECTORY)) {
        return false;
    }
    archive.opened = true;

    mz_uint count = mz_zip_reader_get_num_files(&archive.zip);
    if (count > kMaxArchiveMembers) {
        return false;
    }

    // Pour chaque membre : nom brut et drapeau UTF-8 (lecture comme zipfile),
    // nom corrigé de MosaicView (open_zip)
    std::vector<std::string> raw_names(count);
    std::vector<bool> utf8_flags(count);
    std::vector<std::u32string> names(count);
    std::uint64_t names_size = 0;
    for (mz_uint i = 0; i < count; ++i) {
        mz_zip_archive_file_stat member{};
        if (!mz_zip_reader_file_stat(&archive.zip, i, &member)) {
            return false;
        }
        // Nom complet : celui de mz_zip_archive_file_stat est tronqué à 511 octets
        mz_uint size_with_nul = mz_zip_reader_get_filename(&archive.zip, i, nullptr, 0);
        if (size_with_nul == 0) {
            return false;
        }
        names_size += size_with_nul - 1;
        if (names_size > kMaxNamesSize) {
            return false;
        }
        std::string& raw = raw_names[i];
        raw.assign(size_with_nul, '\0');
        mz_zip_reader_get_filename(&archive.zip, i, raw.data(), size_with_nul);
        raw.resize(size_with_nul - 1);
        utf8_flags[i] = (member.m_bit_flag & kZipUtf8Flag) != 0;
        if (!zip_member_name(raw, utf8_flags[i], names[i])) {
            return false;
        }
    }

    long long best = -1;
    if (is_epub(&archive.zip, names)) {
        // EPUB : première image dans l'ordre de lecture du livre
        // (ArchiveReader.epub_pages), puis premier membre de ce nom
        std::vector<std::u32string> images;
        std::unordered_map<std::u32string, mz_uint> first_index;
        for (mz_uint i = 0; i < count; ++i) {
            first_index.emplace(names[i], i);
            if (!is_directory(names[i]) && is_image_name(names[i])) {
                images.push_back(names[i]);
            }
        }
        // Membre désigné par son nom : le premier qui le porte, comme
        // epub_reading_order
        ReadMember read = [&](const std::u32string& name, std::vector<std::uint8_t>& data) {
            auto found = first_index.find(name);
            if (found == first_index.end()) {
                return MemberRead::Missing;
            }
            mz_uint i = found->second;
            return read_member(&archive.zip, &source, i, raw_names[i], utf8_flags[i], kMaxEpubText, data);
        };
        std::u32string first;
        if (!epub_first_page(images, read, first)) {
            return false;
        }
        for (mz_uint i = 0; i < count && best < 0; ++i) {
            if (!is_directory(names[i]) && names[i] == first) {
                best = i;
            }
        }
    } else {
        // Première image dans l'ordre de natural_key ; à clés égales, la
        // première de l'archive (tri stable de MosaicView)
        NaturalKey best_key;
        for (mz_uint i = 0; i < count; ++i) {
            const std::u32string& name = names[i];
            if (is_directory(name) || !is_image_name(name)) {
                continue;
            }
            NaturalKey key = natural_key(name);
            if (best < 0 || natural_less(key, best_key)) {
                best = i;
                best_key = std::move(key);
            }
        }
    }
    if (best < 0) {
        return false;
    }

    // Lue comme par archive_members._zip_info_read : toute erreur de lecture
    // (somme de contrôle comprise) laisse MosaicView sans couverture
    mz_uint index = static_cast<mz_uint>(best);
    MemberRead result = read_member(&archive.zip, &source, index, raw_names[index], utf8_flags[index],
                                    kMaxMemberSize, cover);
    return result == MemberRead::Ok && !cover.empty();
}

}  // namespace mv
