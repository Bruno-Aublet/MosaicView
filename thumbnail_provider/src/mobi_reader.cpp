#include "mobi_reader.h"

#include <algorithm>
#include <array>
#include <cstring>
#include <map>
#include <optional>
#include <string>
#include <utility>

#include "epub_order.h"
#include "mv_limits.h"

namespace mv {

namespace {

using Bytes = std::vector<std::uint8_t>;

constexpr std::uint64_t kNoIndex = 0xFFFFFFFF;  // mobi_book._NO_INDEX
constexpr int kMaxHuffDepth = 32;               // mobi_book._MAX_HUFF_DEPTH
constexpr int kMaxVarintBytes = 5;              // mobi_book._MAX_VARINT_BYTES
// Nombre écrit dans le livre ramené à cette valeur : un livre a au plus
// 65 535 enregistrements, et un nombre plus grand les désigne hors du livre,
// comme le grand entier de Python
constexpr std::int64_t kHugeNumber = std::int64_t(1) << 50;

struct Broken {};   // mobi_book._BrokenStructure : l'ordre se replie sur la règle suivante
struct Refused {};  // livre refusé par MosaicView, ou illisible : pas de miniature
struct TooSlow {};  // recherche des images au-delà de kMaxMobiWork : pas de miniature

std::uint32_t be16(const Bytes& b, std::uint64_t at) {
    return (std::uint32_t(b[at]) << 8) | b[at + 1];
}

std::uint32_t be32(const Bytes& b, std::uint64_t at) {
    return (std::uint32_t(b[at]) << 24) | (std::uint32_t(b[at + 1]) << 16) | (std::uint32_t(b[at + 2]) << 8) |
           b[at + 3];
}

// MobiBook._u32 : _NO_INDEX au-delà de la fin
std::uint64_t u32_or_none(const Bytes& b, std::uint64_t at) {
    return at + 4 > b.size() ? kNoIndex : be32(b, at);
}

// b[at:at + length] == literal
bool bytes_at(const Bytes& b, std::uint64_t at, const char* literal, std::size_t length) {
    return at <= b.size() && b.size() - at >= length && std::memcmp(b.data() + at, literal, length) == 0;
}

bool ascii_digit(std::uint8_t c) {
    return c >= '0' && c <= '9';
}

// \w et \s d'une expression régulière sur des octets : ASCII seulement
bool ascii_word(std::uint8_t c) {
    return ascii_digit(c) || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || c == '_';
}

bool ascii_space(std::uint8_t c) {
    return c == ' ' || (c >= 0x09 && c <= 0x0D);
}

// int() de chiffres ASCII, ramené à kHugeNumber
std::int64_t parse_digits(const std::uint8_t* begin, const std::uint8_t* end) {
    std::int64_t value = 0;
    for (const std::uint8_t* p = begin; p < end; ++p) {
        value = std::min<std::int64_t>(value * 10 + (*p - '0'), kHugeNumber);
    }
    return value;
}

// mobi_book.image_extension : format d'image reconnu à ses premiers octets
bool is_image_head(const Bytes& head) {
    static const std::pair<const char*, std::size_t> kMagic[] = {
        {"\xff\xd8\xff", 3}, {"\x89PNG\r\n\x1a\n", 8}, {"GIF87a", 6}, {"GIF89a", 6}, {"BM", 2},
    };
    for (const auto& [magic, length] : kMagic) {
        if (bytes_at(head, 0, magic, length)) {
            return true;
        }
    }
    return false;
}

// ─── Fichier : table des enregistrements ────────────────────────────────────

class Book {
public:
    explicit Book(IStream* stream) : stream_(stream) { read_record_table(); }

    std::int64_t count() const { return static_cast<std::int64_t>(offsets_.size()) - 1; }
    std::uint64_t size(std::int64_t index) const { return offsets_[index + 1] - offsets_[index]; }

    // MobiBook._record
    Bytes record(std::int64_t index, std::uint64_t limit = kMaxMobiRecord) const {
        if (index < 0 || index >= count() || size(index) > limit) {
            throw Broken{};
        }
        return read_at(offsets_[index], size(index));
    }

    // MobiBook._head : premiers octets (type de contenu)
    Bytes head(std::int64_t index) const {
        return read_at(offsets_[index], std::min<std::uint64_t>(8, size(index)));
    }

    Bytes whole(std::int64_t index) const { return read_at(offsets_[index], size(index)); }

private:
    // MobiBook._read_record_table : refus si les positions ne se suivent pas
    // dans le fichier
    void read_record_table() {
        STATSTG stat{};
        if (FAILED(stream_->Stat(&stat, STATFLAG_NONAME))) {
            throw Refused{};
        }
        std::uint64_t file_size = stat.cbSize.QuadPart;
        if (file_size < 78) {
            throw Refused{};
        }
        Bytes head = read_at(0, 78);
        if (!is_mobi_head(head.data(), head.size())) {
            throw Refused{};
        }
        std::uint32_t count = be16(head, 76);
        std::uint64_t start = 78 + 8ull * count;
        if (count == 0 || start > file_size) {
            throw Refused{};
        }
        Bytes table = read_at(78, 8ull * count);
        offsets_.resize(count + 1);
        for (std::uint32_t i = 0; i < count; ++i) {
            offsets_[i] = be32(table, 8ull * i);
        }
        offsets_[count] = file_size;
        for (std::uint32_t i = 0; i < count; ++i) {
            if (offsets_[i] < start || offsets_[i] > offsets_[i + 1]) {
                throw Refused{};
            }
        }
    }

    // Exactement `length` octets à `position` ; une erreur de lecture rend le
    // livre illisible, comme une OSError dans MosaicView
    Bytes read_at(std::uint64_t position, std::uint64_t length) const {
        Bytes out(static_cast<std::size_t>(length));
        LARGE_INTEGER move;
        move.QuadPart = static_cast<LONGLONG>(position);
        if (FAILED(stream_->Seek(move, STREAM_SEEK_SET, nullptr))) {
            throw Refused{};
        }
        std::size_t total = 0;
        while (total < out.size()) {
            ULONG chunk = static_cast<ULONG>(std::min<std::size_t>(out.size() - total, 1u << 30));
            ULONG received = 0;
            if (FAILED(stream_->Read(out.data() + total, chunk, &received)) || received == 0) {
                throw Refused{};
            }
            total += received;
        }
        return out;
    }

    IStream* stream_;
    std::vector<std::uint64_t> offsets_;
};

// ─── En-têtes ────────────────────────────────────────────────────────────────

using Exth = std::map<std::uint32_t, Bytes>;  // première valeur de chaque type

// mobi_book._exth
Exth read_exth(const Bytes& rec) {
    Exth exth;
    std::uint64_t pos = 16ull + be32(rec, 20);
    std::uint32_t flags = be32(rec, 0x80);
    if ((flags & 0x40) != 0 && bytes_at(rec, pos, "EXTH", 4) && pos + 12 <= rec.size()) {
        std::uint64_t count = be32(rec, pos + 8);
        pos += 12;
        for (std::uint64_t i = 0; i < count; ++i) {
            if (pos + 8 > rec.size()) {
                break;
            }
            std::uint32_t kind = be32(rec, pos);
            std::uint64_t length = be32(rec, pos + 4);
            if (length < 8 || pos + length > rec.size()) {
                break;
            }
            exth.emplace(kind, Bytes(rec.begin() + static_cast<std::ptrdiff_t>(pos + 8),
                                     rec.begin() + static_cast<std::ptrdiff_t>(pos + length)));
            pos += length;
        }
    }
    return exth;
}

// MobiBook._exth_number
std::optional<std::int64_t> exth_number(const Exth& exth, std::uint32_t kind) {
    auto found = exth.find(kind);
    if (found == exth.end() || found->second.size() != 4) {
        return std::nullopt;
    }
    return static_cast<std::int64_t>(be32(found->second, 0));
}

// ─── Décompression ───────────────────────────────────────────────────────────

// mobi_book._strip_trailing_entries
Bytes strip_trailing_entries(Bytes data, std::uint32_t flags) {
    std::int64_t size = static_cast<std::int64_t>(data.size());
    for (std::uint32_t bits = flags >> 1; bits != 0; bits >>= 1) {
        if ((bits & 1) == 0) {
            continue;
        }
        std::uint64_t value = 0;
        int shift = 0;
        std::int64_t pos = size;
        while (pos > 0) {
            std::uint8_t byte = data[static_cast<std::size_t>(pos - 1)];
            value |= std::uint64_t(byte & 0x7F) << shift;
            shift += 7;
            pos -= 1;
            if ((byte & 0x80) != 0 || shift >= 28) {
                break;
            }
        }
        if (value > static_cast<std::uint64_t>(size)) {
            throw Broken{};
        }
        size -= static_cast<std::int64_t>(value);
    }
    if ((flags & 1) != 0 && size > 0) {
        size -= (data[static_cast<std::size_t>(size - 1)] & 0x3) + 1;
        if (size < 0) {
            throw Broken{};
        }
    }
    data.resize(static_cast<std::size_t>(size));
    return data;
}

// mobi_book._palmdoc
Bytes palmdoc(const Bytes& data) {
    Bytes out;
    std::size_t i = 0;
    std::size_t n = data.size();
    while (i < n) {
        std::uint8_t c = data[i++];
        if (c == 0 || (c >= 0x09 && c <= 0x7F)) {
            out.push_back(c);
        } else if (c <= 0x08) {
            if (i + c > n) {
                throw Broken{};
            }
            out.insert(out.end(), data.begin() + static_cast<std::ptrdiff_t>(i),
                       data.begin() + static_cast<std::ptrdiff_t>(i + c));
            i += c;
        } else if (c >= 0xC0) {
            out.push_back(0x20);
            out.push_back(static_cast<std::uint8_t>(c ^ 0x80));
        } else {
            if (i >= n) {
                throw Broken{};
            }
            std::uint32_t pair = (std::uint32_t(c) << 8) | data[i++];
            std::size_t distance = (pair >> 3) & 0x7FF;
            std::size_t length = (pair & 0x7) + 3;
            if (distance == 0 || distance > out.size()) {
                throw Broken{};
            }
            for (std::size_t k = 0; k < length; ++k) {
                std::uint8_t repeated = out[out.size() - distance];
                out.push_back(repeated);
            }
        }
    }
    return out;
}

// mobi_book._HuffCdic
class HuffCdic {
public:
    HuffCdic(const Bytes& huff, const std::vector<Bytes>& cdics) {
        if (!bytes_at(huff, 0, "HUFF\x00\x00\x00\x18", 8) || huff.size() < 24) {
            throw Broken{};
        }
        std::uint64_t off1 = be32(huff, 8);
        std::uint64_t off2 = be32(huff, 12);
        if (off1 + 1024 > huff.size() || off2 + 256 > huff.size()) {
            throw Broken{};
        }
        for (std::size_t k = 0; k < 256; ++k) {
            std::uint32_t value = be32(huff, off1 + 4 * k);
            Code& code = table1_[k];
            code.length = value & 0x1F;
            code.terminal = (value & 0x80) != 0;
            if (code.length == 0 || (code.length <= 8 && !code.terminal)) {
                throw Broken{};
            }
            code.max_code = ((std::uint64_t(value >> 8) + 1) << (32 - code.length)) - 1;
        }
        min_codes_[0] = 0;
        max_codes_[0] = 0;
        for (std::uint32_t k = 0; k < 32; ++k) {
            std::uint64_t low = be32(huff, off2 + 8ull * k);
            std::uint64_t high = be32(huff, off2 + 8ull * k + 4);
            min_codes_[k + 1] = low << (32 - (k + 1));
            max_codes_[k + 1] = ((high + 1) << (32 - (k + 1))) - 1;
        }
        for (const Bytes& cdic : cdics) {
            if (!bytes_at(cdic, 0, "CDIC\x00\x00\x00\x10", 8) || cdic.size() < 16) {
                throw Broken{};
            }
            std::int64_t phrases = be32(cdic, 8);
            std::uint32_t bits = be32(cdic, 12);
            if (bits > 31) {
                throw Broken{};
            }
            std::int64_t n =
                std::min<std::int64_t>(std::int64_t(1) << bits, phrases - static_cast<std::int64_t>(entries_.size()));
            if (n < 0 || 16 + 2 * n > static_cast<std::int64_t>(cdic.size())) {
                throw Broken{};
            }
            for (std::int64_t j = 0; j < n; ++j) {
                std::uint64_t start = 16ull + be16(cdic, 16 + 2 * static_cast<std::uint64_t>(j));
                if (start + 2 > cdic.size()) {
                    throw Broken{};
                }
                std::uint32_t length = be16(cdic, start);
                std::uint64_t data_len = length & 0x7FFF;
                if (start + 2 + data_len > cdic.size()) {
                    throw Broken{};
                }
                entries_.push_back({Bytes(cdic.begin() + static_cast<std::ptrdiff_t>(start + 2),
                                          cdic.begin() + static_cast<std::ptrdiff_t>(start + 2 + data_len)),
                                    (length & 0x8000) != 0 ? State::Ready : State::Packed});
            }
        }
    }

    Bytes unpack(const Bytes& data) {
        if (depth_ >= kMaxHuffDepth) {
            throw Broken{};
        }
        ++depth_;
        try {
            Bytes out = unpack_now(data);
            --depth_;
            return out;
        } catch (...) {
            --depth_;
            throw;
        }
    }

private:
    struct Code {
        std::uint32_t length = 0;
        bool terminal = false;
        std::uint64_t max_code = 0;
    };
    // Entrée du dictionnaire : texte, compressée, ou en cours de
    // décompression (un renvoi vers elle-même serait sans fin)
    enum class State { Ready, Packed, Unpacking };
    struct Entry {
        Bytes data;
        State state;
    };

    Bytes unpack_now(const Bytes& data) {
        std::int64_t bits_left = static_cast<std::int64_t>(data.size()) * 8;
        Bytes padded(data);
        padded.resize(data.size() + 8, 0);
        auto word_at = [&padded](std::size_t pos) {
            if (pos + 8 > padded.size()) {
                throw Broken{};
            }
            std::uint64_t word = 0;
            for (std::size_t k = 0; k < 8; ++k) {
                word = (word << 8) | padded[pos + k];
            }
            return word;
        };
        std::size_t pos = 0;
        std::uint64_t word = word_at(pos);
        int n = 32;
        Bytes out;
        while (true) {
            if (n <= 0) {
                pos += 4;
                word = word_at(pos);
                n += 32;
            }
            std::uint64_t code = (word >> n) & 0xFFFFFFFF;
            const Code& first = table1_[code >> 24];
            std::uint32_t code_len = first.length;
            std::uint64_t max_code = first.max_code;
            if (!first.terminal) {
                while (code_len < 32 && code < min_codes_[code_len]) {
                    ++code_len;
                }
                if (code < min_codes_[code_len]) {
                    throw Broken{};
                }
                max_code = max_codes_[code_len];
            }
            n -= static_cast<int>(code_len);
            bits_left -= code_len;
            if (bits_left < 0) {
                break;
            }
            // Différence négative : rang négatif pour MosaicView, refusé
            if (max_code < code) {
                throw Broken{};
            }
            std::uint64_t r = (max_code - code) >> (32 - code_len);
            if (r >= entries_.size()) {
                throw Broken{};
            }
            Entry& entry = entries_[static_cast<std::size_t>(r)];
            if (entry.state == State::Unpacking) {
                throw Broken{};
            }
            if (entry.state == State::Packed) {
                entry.state = State::Unpacking;
                Bytes unpacked = unpack(entry.data);
                entry.data = std::move(unpacked);
                entry.state = State::Ready;
            }
            out.insert(out.end(), entry.data.begin(), entry.data.end());
            if (out.size() > kMaxMobiRecord) {
                throw Broken{};
            }
        }
        return out;
    }

    Code table1_[256];
    std::uint64_t min_codes_[33] = {};
    std::uint64_t max_codes_[33] = {};
    std::vector<Entry> entries_;
    int depth_ = 0;
};

// ─── Index KF8 ───────────────────────────────────────────────────────────────

using TagDef = std::array<std::uint8_t, 4>;  // étiquette, valeurs par élément, masque, fin
using TagValues = std::map<std::uint32_t, std::vector<std::uint64_t>>;

struct IndexEntry {
    Bytes key;
    TagValues tags;
};

// mobi_book._varint : (octets lus, valeur)
std::pair<std::uint64_t, std::uint64_t> varint(const Bytes& data, std::uint64_t pos, std::uint64_t end) {
    std::uint64_t value = 0;
    for (int count = 1; count <= kMaxVarintBytes; ++count) {
        if (pos + count > end) {
            throw Broken{};
        }
        std::uint8_t byte = data[pos + count - 1];
        value = (value << 7) | (byte & 0x7F);
        if ((byte & 0x80) != 0) {
            return {static_cast<std::uint64_t>(count), value};
        }
    }
    throw Broken{};
}

int bit_count(std::uint32_t value) {
    int count = 0;
    for (; value != 0; value >>= 1) {
        count += static_cast<int>(value & 1);
    }
    return count;
}

// mobi_book._tag_values
TagValues tag_values(const Bytes& data, std::uint64_t start, std::uint64_t end, const std::vector<TagDef>& tags,
                     std::uint64_t control_bytes) {
    if (start + control_bytes > end) {
        throw Broken{};
    }
    struct Found {
        std::uint32_t tag;
        std::uint64_t value;
        std::uint32_t per_entry;
        bool by_bytes;
    };
    std::vector<Found> found;
    std::uint64_t control = 0;
    for (const TagDef& def : tags) {
        std::uint32_t mask = def[2];
        if ((def[3] & 0x01) != 0) {
            ++control;
            continue;
        }
        if (control >= control_bytes) {
            throw Broken{};
        }
        std::uint32_t value = data[start + control] & mask;
        if (value == 0) {
            continue;
        }
        if (value == mask && bit_count(mask) > 1) {
            found.push_back({def[0], 0, def[1], true});
        } else {
            while (mask != 0 && (mask & 1) == 0) {
                mask >>= 1;
                value >>= 1;
            }
            found.push_back({def[0], value, def[1], false});
        }
    }
    std::uint64_t pos = start + control_bytes;
    // Les longueurs en octets suivent les octets de contrôle, avant les valeurs
    for (Found& f : found) {
        if (f.by_bytes) {
            auto [used, value] = varint(data, pos, end);
            pos += used;
            f.value = value;
        }
    }
    TagValues result;
    for (const Found& f : found) {
        std::vector<std::uint64_t> values;
        if (f.by_bytes) {
            std::uint64_t consumed = 0;
            while (consumed < f.value) {
                auto [used, value] = varint(data, pos, end);
                pos += used;
                consumed += used;
                values.push_back(value);
            }
        } else {
            for (std::uint64_t k = 0; k < f.value * f.per_entry; ++k) {
                auto [used, value] = varint(data, pos, end);
                pos += used;
                values.push_back(value);
            }
        }
        result[f.tag] = std::move(values);
    }
    return result;
}

// tags[tag] avec au moins `needed` valeurs (KeyError, IndexError : abîmé)
const std::vector<std::uint64_t>& tag_of(const TagValues& tags, std::uint32_t tag, std::size_t needed) {
    auto found = tags.find(tag);
    if (found == tags.end() || found->second.size() < needed) {
        throw Broken{};
    }
    return found->second;
}

// mobi_book._fdst_flows : [(début, fin)] des flux du texte KF8
std::vector<std::pair<std::uint64_t, std::uint64_t>> fdst_flows(const Bytes& fdst, std::uint64_t text_len) {
    if (!bytes_at(fdst, 0, "FDST", 4) || fdst.size() < 12) {
        throw Broken{};
    }
    std::uint64_t offset = be32(fdst, 4);
    std::uint64_t count = be32(fdst, 8);
    if (count == 0 || offset + 8 * count > fdst.size()) {
        throw Broken{};
    }
    std::vector<std::pair<std::uint64_t, std::uint64_t>> flows;
    for (std::uint64_t i = 0; i < count; ++i) {
        std::uint64_t start = be32(fdst, offset + 8 * i);
        std::uint64_t end = be32(fdst, offset + 8 * i + 4);
        if (!(start <= end && end <= text_len)) {
            throw Broken{};
        }
        flows.emplace_back(start, end);
    }
    return flows;
}

// Octets vus comme le texte d'une expression régulière sur des octets : \w et
// \s n'y reconnaissent que l'ASCII. Tout autre octet (et 0x1C à 0x1F, espaces
// pour une str) devient U+0001, ni lettre ni espace ; il ne compte que dans
// les adresses, dont seul le début ASCII est lu (kindle:embed, kindle:flow).
std::u32string regex_text(const Bytes& data, std::uint64_t begin, std::uint64_t end) {
    std::u32string text;
    text.reserve(static_cast<std::size_t>(end - begin));
    for (std::uint64_t i = begin; i < end; ++i) {
        std::uint8_t c = data[i];
        text.push_back(c < 0x80 && !(c >= 0x1C && c <= 0x1F) ? static_cast<char32_t>(c) : U'\x01');
    }
    return text;
}

// url commence par `prefix` suivi de 4 chiffres de base 32 ([0-9A-V])
bool base32_after(const std::u32string& url, const char* prefix, std::int64_t& value) {
    std::size_t length = std::strlen(prefix);
    if (url.size() < length + 4) {
        return false;
    }
    for (std::size_t k = 0; k < length; ++k) {
        if (url[k] != static_cast<char32_t>(prefix[k])) {
            return false;
        }
    }
    value = 0;
    for (std::size_t k = length; k < length + 4; ++k) {
        char32_t c = url[k];
        int digit = (c >= U'0' && c <= U'9') ? static_cast<int>(c - U'0')
                    : (c >= U'A' && c <= U'V') ? static_cast<int>(c - U'A' + 10)
                                               : -1;
        if (digit < 0) {
            return false;
        }
        value = value * 32 + digit;
    }
    return true;
}

// ─── Livre : première page ───────────────────────────────────────────────────

class MobiReader {
public:
    explicit MobiReader(IStream* stream) : book_(stream) {}

    // mobi_book.MobiBook._load jusqu'à pages[0], puis sa lecture
    bool first_page(Bytes& cover_bytes) {
        Part first_part = header(0);
        std::uint64_t version = u32_or_none(first_part.rec, 36);
        std::optional<std::int64_t> boundary = exth_number(first_part.exth, 121);
        image_base_ = static_cast<std::int64_t>(u32_or_none(first_part.rec, 0x6C));
        resource_end_ = book_.count();
        std::int64_t part_index = 0;
        Part kf8_part;
        const Part* part = &first_part;
        bool is_kf8 = version == 8;
        bool combo = false;
        if (version != 8 && boundary && static_cast<std::uint64_t>(*boundary) != kNoIndex) {
            // Combo : partie KF8 après l'enregistrement BOUNDARY, images de
            // la partie MOBI6. Un enregistrement 0 en version 8 est toujours
            // un livre KF8 seul, même avec une entrée EXTH 121
            if (!(1 <= *boundary && *boundary < book_.count()) ||
                !bytes_at(book_.head(*boundary - 1), 0, "BOUNDARY", 8)) {
                throw Refused{};
            }
            part_index = *boundary;
            kf8_part = header(part_index);
            part = &kf8_part;
            resource_end_ = *boundary - 1;
            is_kf8 = true;
            combo = true;
        }
        std::optional<std::int64_t> cover = exth_number(part->exth, 201);
        std::optional<std::int64_t> thumb = exth_number(part->exth, 202);
        if (!cover && combo) {
            cover = exth_number(first_part.exth, 201);
        }
        if (!thumb && combo) {
            thumb = exth_number(first_part.exth, 202);
        }

        std::optional<Bytes> text;
        try {
            text = book_text(part_index, part->rec);
        } catch (const Broken&) {
            text.reset();
        }
        std::vector<std::int64_t> refs;
        if (text) {
            refs = is_kf8 ? kf8_references(part_index, part->rec, *text) : recindex_references(*text);
        }

        std::optional<std::int64_t> page = first_page_record(refs, cover, thumb);
        if (!page) {
            return false;
        }
        // MobiBook.read : taille limitée à MAX_MEMBER_SIZE
        if (book_.size(*page) > kMaxMemberSize) {
            return false;
        }
        cover_bytes = book_.whole(*page);
        return true;
    }

private:
    struct Part {
        Bytes rec;
        Exth exth;
    };
    enum class Kind { None, Missing, Image };

    // MobiBook._header : refus d'un en-tête abîmé ou d'un livre protégé
    Part header(std::int64_t index) {
        Part part;
        try {
            part.rec = book_.record(index);
        } catch (const Broken&) {
            throw Refused{};
        }
        if (part.rec.size() < 0x84 || !bytes_at(part.rec, 16, "MOBI", 4)) {
            throw Refused{};
        }
        if (be16(part.rec, 12) != 0) {
            throw Refused{};  // DRM : jamais de contournement
        }
        part.exth = read_exth(part.rec);
        return part;
    }

    void spend(std::uint64_t steps) {
        work_ += steps;
        if (work_ > kMaxMobiWork) {
            throw TooSlow{};
        }
    }

    // MobiBook._text
    Bytes book_text(std::int64_t part, const Bytes& rec) {
        std::uint32_t compression = be16(rec, 0);
        std::uint64_t text_len = u32_or_none(rec, 4);
        std::uint32_t count = be16(rec, 8);
        if (text_len > kMaxMobiText) {
            throw Broken{};
        }
        std::uint64_t header_len = u32_or_none(rec, 20);
        std::uint32_t extra_flags = header_len >= 0xE4 && rec.size() >= 0xF4 ? be16(rec, 0xF2) : 0;
        std::optional<HuffCdic> huff;
        if (compression == 17480) {
            huff.emplace(huffcdic(part, rec));
        } else if (compression != 1 && compression != 2) {
            throw Broken{};
        }
        Bytes out;
        for (std::uint32_t i = 0; i < count; ++i) {
            Bytes data = strip_trailing_entries(book_.record(part + 1 + i), extra_flags);
            Bytes decoded = compression == 1 ? std::move(data) : compression == 2 ? palmdoc(data) : huff->unpack(data);
            out.insert(out.end(), decoded.begin(), decoded.end());
            if (out.size() > text_len + kMaxMobiRecord) {
                throw Broken{};
            }
        }
        if (out.size() > text_len) {
            out.resize(static_cast<std::size_t>(text_len));
        }
        return out;
    }

    // MobiBook._huffcdic
    HuffCdic huffcdic(std::int64_t part, const Bytes& rec) {
        std::uint64_t first = u32_or_none(rec, 0x70);
        std::uint64_t count = u32_or_none(rec, 0x74);
        if (first == kNoIndex || count < 2 || count > static_cast<std::uint64_t>(book_.count())) {
            throw Broken{};
        }
        std::int64_t base = part + static_cast<std::int64_t>(first);
        Bytes huff = book_.record(base);
        std::vector<Bytes> cdics;
        for (std::uint64_t i = 1; i < count; ++i) {
            cdics.push_back(book_.record(base + static_cast<std::int64_t>(i)));
        }
        return HuffCdic(huff, cdics);
    }

    // MobiBook._index
    std::vector<IndexEntry> index(std::int64_t part, std::uint64_t first) {
        if (first == kNoIndex) {
            throw Broken{};
        }
        std::int64_t base = part + static_cast<std::int64_t>(first);
        Bytes header = book_.record(base);
        if (!bytes_at(header, 0, "INDX", 4)) {
            throw Broken{};
        }
        std::uint64_t header_len = u32_or_none(header, 4);
        std::uint64_t code = u32_or_none(header, 28);
        std::uint64_t records = u32_or_none(header, 24);
        std::uint64_t ordt_count = u32_or_none(header, 0xA4);
        std::uint64_t ordt_entries = u32_or_none(header, 0xA8);
        if (code == 0xFDEA || (ordt_count != 0 && ordt_count != kNoIndex) ||
            (ordt_entries != 0 && ordt_entries != kNoIndex)) {
            // Clés écrites dans une table de caractères à part (ORDT)
            throw Broken{};
        }
        Bytes tagx;
        if (header_len < header.size()) {
            tagx.assign(header.begin() + static_cast<std::ptrdiff_t>(header_len), header.end());
        }
        if (!bytes_at(tagx, 0, "TAGX", 4)) {
            throw Broken{};
        }
        std::uint64_t tagx_len = u32_or_none(tagx, 4);
        std::uint64_t control_bytes = u32_or_none(tagx, 8);
        if (tagx_len > tagx.size()) {
            throw Broken{};
        }
        std::vector<TagDef> tags;
        for (std::uint64_t i = 12; i + 4 <= tagx_len; i += 4) {
            tags.push_back({tagx[i], tagx[i + 1], tagx[i + 2], tagx[i + 3]});
        }
        std::vector<IndexEntry> entries;
        for (std::uint64_t r = 1; r <= records; ++r) {
            Bytes data = book_.record(base + static_cast<std::int64_t>(r));
            if (!bytes_at(data, 0, "INDX", 4)) {
                throw Broken{};
            }
            std::uint64_t idxt = u32_or_none(data, 20);
            std::uint64_t count = u32_or_none(data, 24);
            if (!bytes_at(data, idxt, "IDXT", 4) || idxt + 4 + 2 * count > data.size()) {
                throw Broken{};
            }
            std::vector<std::uint64_t> positions(static_cast<std::size_t>(count) + 1);
            for (std::uint64_t j = 0; j < count; ++j) {
                positions[j] = be16(data, idxt + 4 + 2 * j);
            }
            positions[count] = idxt;
            for (std::uint64_t j = 0; j < count; ++j) {
                std::uint64_t pos = positions[j];
                std::uint64_t end = positions[j + 1];
                if (!(pos < end && end <= idxt)) {
                    throw Broken{};
                }
                std::uint64_t key_len = data[pos];
                std::uint64_t key_end = std::min<std::uint64_t>(pos + 1 + key_len, data.size());
                spend(end - pos);
                entries.push_back({Bytes(data.begin() + static_cast<std::ptrdiff_t>(pos + 1),
                                         data.begin() + static_cast<std::ptrdiff_t>(key_end)),
                                   tag_values(data, pos + 1 + key_len, end, tags, control_bytes)});
            }
        }
        return entries;
    }

    // MobiBook._assemble : documents du livre KF8, dans l'ordre des squelettes
    std::vector<Bytes> assemble(std::int64_t part, const Bytes& rec, const Bytes& flow0) {
        std::vector<IndexEntry> skeletons = index(part, u32_or_none(rec, 0xFC));
        std::vector<IndexEntry> fragments = index(part, u32_or_none(rec, 0xF8));
        std::vector<Bytes> documents;
        std::size_t next_fragment = 0;
        std::uint64_t used = 0;
        for (const IndexEntry& skeleton : skeletons) {
            std::uint64_t frag_count = tag_of(skeleton.tags, 1, 1)[0];
            const std::vector<std::uint64_t>& place = tag_of(skeleton.tags, 6, 2);
            std::uint64_t start = place[0];
            std::uint64_t length = place[1];
            if (start + length > flow0.size()) {
                throw Broken{};
            }
            Bytes doc(flow0.begin() + static_cast<std::ptrdiff_t>(start),
                      flow0.begin() + static_cast<std::ptrdiff_t>(start + length));
            used += length;
            std::uint64_t base = start + length;
            for (std::uint64_t i = 0; i < frag_count; ++i) {
                if (next_fragment >= fragments.size()) {
                    throw Broken{};
                }
                const IndexEntry& fragment = fragments[next_fragment++];
                if (fragment.key.empty() ||
                    !std::all_of(fragment.key.begin(), fragment.key.end(), ascii_digit)) {
                    throw Broken{};
                }
                std::int64_t insert = parse_digits(fragment.key.data(), fragment.key.data() + fragment.key.size()) -
                                      static_cast<std::int64_t>(start);
                std::uint64_t flen = tag_of(fragment.tags, 6, 2)[1];
                if (insert < 0 || static_cast<std::uint64_t>(insert) > doc.size() || base + flen > flow0.size()) {
                    throw Broken{};
                }
                spend(doc.size() + flen);
                doc.insert(doc.begin() + insert, flow0.begin() + static_cast<std::ptrdiff_t>(base),
                           flow0.begin() + static_cast<std::ptrdiff_t>(base + flen));
                base += flen;
                used += flen;
            }
            // Squelettes et fragments se partagent le texte : jamais plus
            if (used > flow0.size()) {
                throw Broken{};
            }
            documents.push_back(std::move(doc));
        }
        return documents;
    }

    // Adresses des images de text[begin:end] (recherche _IMAGE_TAGS de mobi_book)
    std::vector<std::u32string> tag_sources(const Bytes& text, std::uint64_t begin, std::uint64_t end) {
        spend(end - begin);
        std::vector<std::u32string> found;
        if (!image_sources(regex_text(text, begin, end), work_, kMaxMobiWork, found)) {
            throw TooSlow{};
        }
        return found;
    }

    // MobiBook._kf8_references : enregistrements des images appelées par le
    // texte KF8, dans l'ordre
    std::vector<std::int64_t> kf8_references(std::int64_t part, const Bytes& rec, const Bytes& text) {
        flows_ = {{0, text.size()}};
        flow_sources_.clear();
        std::uint64_t fdst = u32_or_none(rec, 0xC0);
        if (fdst != kNoIndex) {
            try {
                flows_ = fdst_flows(book_.record(part + static_cast<std::int64_t>(fdst)), text.size());
            } catch (const Broken&) {
                // repli : texte entier comme seul flux, aucun dessin SVG à part
            }
        }
        Bytes flow0(text.begin() + static_cast<std::ptrdiff_t>(flows_[0].first),
                    text.begin() + static_cast<std::ptrdiff_t>(flows_[0].second));
        std::vector<Bytes> documents;
        try {
            documents = assemble(part, rec, flow0);
        } catch (const Broken&) {
            documents = {flow0};
        }
        std::vector<std::int64_t> refs;
        for (const Bytes& doc : documents) {
            for (const std::u32string& url : tag_sources(doc, 0, doc.size())) {
                url_references(url, text, true, refs);
            }
        }
        return refs;
    }

    // MobiBook._url_references
    void url_references(const std::u32string& url, const Bytes& text, bool follow_flow,
                        std::vector<std::int64_t>& refs) {
        std::int64_t number = 0;
        if (base32_after(url, "kindle:embed:", number)) {
            refs.push_back(image_base_ + number - 1);
            return;
        }
        if (follow_flow && base32_after(url, "kindle:flow:", number) && number > 0 &&
            static_cast<std::uint64_t>(number) < flows_.size()) {
            // Mêmes adresses à chaque appel du même flux : lues une fois
            auto cached = flow_sources_.find(number);
            if (cached == flow_sources_.end()) {
                const auto& [start, end] = flows_[static_cast<std::size_t>(number)];
                cached = flow_sources_.emplace(number, tag_sources(text, start, end)).first;
            }
            for (const std::u32string& inner : cached->second) {
                url_references(inner, text, false, refs);
            }
        }
    }

    // re.findall(rb'<img\b[^>]*?\brecindex\s*=\s*["\']?(\d+)', text) :
    // enregistrements des images appelées par le texte MOBI6
    std::vector<std::int64_t> recindex_references(const Bytes& text) {
        std::vector<std::int64_t> refs;
        const std::size_t n = text.size();
        // Premier « > » à partir d'une position, gardé tant qu'il reste devant
        bool gt_known = false;
        std::size_t gt = 0;
        std::size_t i = 0;
        while (i < n) {
            if (text[i] != '<') {
                ++i;
                continue;
            }
            spend(1);
            // « <img » suivi d'un caractère qui n'est pas de mot (\b)
            if (!bytes_at(text, i + 1, "img", 3) || (i + 4 < n && ascii_word(text[i + 4]))) {
                ++i;
                continue;
            }
            std::size_t j = i + 4;
            if (!gt_known || gt < j) {
                gt = j;
                while (gt < n && text[gt] != '>') ++gt;
                spend(gt - j + 1);
                gt_known = true;
            }
            // [^>]*? paresseux : la première position qui convient avant « > »
            bool matched = false;
            for (std::size_t c = j; c < gt && !matched; ++c) {
                spend(1);
                if (ascii_word(text[c - 1]) || !bytes_at(text, c, "recindex", 8)) {
                    continue;
                }
                std::size_t k = c + 8;
                while (k < n && ascii_space(text[k])) ++k;
                if (k >= n || text[k] != '=') {
                    continue;
                }
                ++k;
                while (k < n && ascii_space(text[k])) ++k;
                if (k < n && (text[k] == '"' || text[k] == '\'')) {
                    ++k;
                }
                std::size_t d = k;
                while (d < n && ascii_digit(text[d])) ++d;
                spend(d - c);
                if (d == k) {
                    continue;
                }
                refs.push_back(image_base_ + parse_digits(text.data() + k, text.data() + d) - 1);
                i = d;
                matched = true;
            }
            if (!matched) {
                ++i;
            }
        }
        return refs;
    }

    // MobiBook._pages, kind_of : image, image absente du livre, autre chose
    Kind kind_of(std::int64_t index) {
        auto known = kinds_.find(index);
        if (known != kinds_.end()) {
            return known->second;
        }
        Kind kind = Kind::None;
        if (image_base_ <= index && index < resource_end_) {
            Bytes head = book_.head(index);
            if (bytes_at(head, 0, "\xa0\xa0\xa0\xa0", 4)) {
                kind = Kind::Missing;
            } else if (is_image_head(head)) {
                kind = Kind::Image;
            }
        }
        kinds_.emplace(index, kind);
        return kind;
    }

    // Enregistrement de MobiBook.pages[0] ; aucun si le livre n'a pas de
    // page, ou si cette page est absente du livre (MissingImageError)
    std::optional<std::int64_t> first_page_record(const std::vector<std::int64_t>& refs,
                                                  std::optional<std::int64_t> cover,
                                                  std::optional<std::int64_t> thumb) {
        bool have_base = static_cast<std::uint64_t>(image_base_) != kNoIndex;
        std::optional<std::int64_t> cover_rec;
        std::optional<std::int64_t> thumb_rec;
        if (cover && have_base) {
            cover_rec = image_base_ + *cover;
        }
        if (thumb && have_base) {
            thumb_rec = image_base_ + *thumb;
        }
        // Images appelées par le texte : la première, et si la couverture
        // en fait partie
        std::optional<std::int64_t> first_called;
        Kind first_kind = Kind::None;
        bool cover_called = false;
        for (std::int64_t index : refs) {
            Kind kind = kind_of(index);
            if (kind == Kind::None) {
                continue;
            }
            if (!first_called) {
                first_called = index;
                first_kind = kind;
            }
            if (cover_rec && index == *cover_rec) {
                cover_called = true;
            }
        }
        // Couverture déclarée que le texte n'appelle pas : en tête
        if (cover_rec && !cover_called && kind_of(*cover_rec) == Kind::Image) {
            return cover_rec;
        }
        if (first_called) {
            if (first_kind == Kind::Missing) {
                return std::nullopt;
            }
            return first_called;
        }
        // Images que le texte n'appelle pas, dans l'ordre des
        // enregistrements ; la vignette (EXTH 202) écartée
        if (have_base) {
            for (std::int64_t index = image_base_; index < resource_end_; ++index) {
                if (thumb_rec && index == *thumb_rec && thumb_rec != cover_rec) {
                    continue;
                }
                if (kind_of(index) == Kind::Image) {
                    return index;
                }
            }
        }
        return std::nullopt;
    }

    Book book_;
    std::int64_t image_base_ = 0;
    std::int64_t resource_end_ = 0;
    std::uint64_t work_ = 0;
    std::vector<std::pair<std::uint64_t, std::uint64_t>> flows_;
    std::map<std::int64_t, std::vector<std::u32string>> flow_sources_;
    std::map<std::int64_t, Kind> kinds_;
};

}  // namespace

bool is_mobi_head(const std::uint8_t* head, std::size_t size) {
    return size >= 68 && std::memcmp(head + 60, "BOOKMOBI", 8) == 0;
}

bool read_mobi_cover(IStream* stream, std::vector<std::uint8_t>& cover) {
    try {
        MobiReader reader(stream);
        return reader.first_page(cover) && !cover.empty();
    } catch (const Refused&) {
        return false;
    } catch (const Broken&) {
        return false;
    } catch (const TooSlow&) {
        return false;
    }
}

}  // namespace mv
