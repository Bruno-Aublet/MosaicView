#include "tar_reader.h"

#include <algorithm>
#include <condition_variable>
#include <cstring>
#include <deque>
#include <map>
#include <mutex>
#include <string>
#include <thread>

#include "mv_limits.h"
#include "page_order.h"
#include "py_text.h"
#include "sevenzip.h"
#include "zip_names.h"

namespace mv {

namespace {

constexpr std::uint64_t kBlock = 512;

// ─── Sources des octets du TAR ──────────────────────────────────────────────

class Source {
public:
    virtual ~Source() = default;
    // Jusqu'à `size` octets ; moins à la fin des données
    virtual std::size_t read(std::uint8_t* buffer, std::size_t size) = 0;
    // Avance jusqu'à `position` (jamais en arrière)
    virtual void seek_forward(std::uint64_t position) = 0;
    virtual std::uint64_t position() const = 0;
    // Erreur de lecture ou de décompression : tarfile lève alors une
    // exception, et l'archive entière est refusée
    virtual bool failed() const = 0;
};

// TAR non compressé : le fichier lui-même, sauts par déplacement
class StreamSource final : public Source {
public:
    explicit StreamSource(IStream* stream) : stream_(stream) {}

    std::size_t read(std::uint8_t* buffer, std::size_t size) override {
        if (failed_) {
            return 0;
        }
        LARGE_INTEGER move;
        move.QuadPart = static_cast<LONGLONG>(position_);
        if (position_ > static_cast<std::uint64_t>(INT64_MAX) ||
            FAILED(stream_->Seek(move, STREAM_SEEK_SET, nullptr))) {
            failed_ = true;
            return 0;
        }
        std::size_t total = 0;
        while (total < size) {
            ULONG chunk = static_cast<ULONG>(std::min<std::size_t>(size - total, 1u << 30));
            ULONG received = 0;
            HRESULT hr = stream_->Read(buffer + total, chunk, &received);
            if (FAILED(hr)) {
                failed_ = true;
                break;
            }
            if (received == 0) {
                break;
            }
            total += received;
        }
        position_ += total;
        return total;
    }
    void seek_forward(std::uint64_t position) override { position_ = position; }
    std::uint64_t position() const override { return position_; }
    bool failed() const override { return failed_; }

private:
    IStream* stream_;
    std::uint64_t position_ = 0;
    bool failed_ = false;
};

// Passage des données décompressées par 7z.dll (fil de l'appelant) au
// lecteur TAR (autre fil) : 7-Zip pousse les données, le lecteur les tire
class Pipe {
public:
    // false quand le lecteur a fini : 7-Zip arrête alors la décompression
    bool write(const std::uint8_t* data, std::size_t size) {
        std::unique_lock<std::mutex> lock(mutex_);
        changed_.wait(lock, [this] { return queued_ < kCapacity || reader_done_; });
        if (reader_done_) {
            return false;
        }
        chunks_.emplace_back(data, data + size);
        queued_ += size;
        changed_.notify_all();
        return true;
    }

    void close_writer(bool succeeded) {
        std::lock_guard<std::mutex> lock(mutex_);
        writer_done_ = true;
        writer_succeeded_ = succeeded;
        changed_.notify_all();
    }

    void close_reader() {
        std::lock_guard<std::mutex> lock(mutex_);
        reader_done_ = true;
        changed_.notify_all();
    }

    // Jusqu'à `size` octets ; `error` : les données se sont arrêtées sur une
    // erreur de décompression
    std::size_t read(std::uint8_t* buffer, std::size_t size, bool& error) {
        std::unique_lock<std::mutex> lock(mutex_);
        std::size_t total = 0;
        while (total < size) {
            changed_.wait(lock, [this] { return !chunks_.empty() || writer_done_; });
            if (chunks_.empty()) {
                error = !writer_succeeded_;
                break;
            }
            std::vector<std::uint8_t>& front = chunks_.front();
            std::size_t take = std::min(size - total, front.size() - front_offset_);
            std::memcpy(buffer + total, front.data() + front_offset_, take);
            total += take;
            front_offset_ += take;
            queued_ -= take;
            if (front_offset_ == front.size()) {
                chunks_.pop_front();
                front_offset_ = 0;
            }
            changed_.notify_all();
        }
        return total;
    }

private:
    static constexpr std::size_t kCapacity = 4 * 1024 * 1024;
    std::mutex mutex_;
    std::condition_variable changed_;
    std::deque<std::vector<std::uint8_t>> chunks_;
    std::size_t front_offset_ = 0;
    std::size_t queued_ = 0;
    bool writer_done_ = false;
    bool writer_succeeded_ = false;
    bool reader_done_ = false;
};

// TAR compressé : données décompressées lues dans l'ordre, sauts par lecture
class PipeSource final : public Source {
public:
    explicit PipeSource(Pipe& pipe) : pipe_(pipe) {}

    std::size_t read(std::uint8_t* buffer, std::size_t size) override {
        if (failed_) {
            return 0;
        }
        bool capped = false;
        if (position_ + size > kMaxDecompressedTar) {
            size = static_cast<std::size_t>(kMaxDecompressedTar - position_);
            capped = true;
        }
        bool error = false;
        std::size_t received = pipe_.read(buffer, size, error);
        position_ += received;
        if (error || capped) {
            failed_ = true;
        }
        return received;
    }
    void seek_forward(std::uint64_t position) override {
        std::uint8_t discard[65536];
        while (position_ < position && !failed_) {
            std::size_t want = static_cast<std::size_t>(std::min<std::uint64_t>(sizeof(discard), position - position_));
            if (read(discard, want) < want) {
                break;
            }
        }
    }
    std::uint64_t position() const override { return position_; }
    bool failed() const override { return failed_; }

private:
    Pipe& pipe_;
    std::uint64_t position_ = 0;
    bool failed_ = false;
};

// ─── En-têtes, comme tarfile.TarInfo ───────────────────────────────────────

struct Member {
    std::string name;  // octets bruts
    std::uint64_t data_offset = 0;
    PyInt size;
};

struct Info {
    std::string name;
    char type = '0';
    PyInt size;
    std::uint64_t offset = 0;
    std::uint64_t offset_data = 0;
    bool next_ok = false;
    std::uint64_t next_offset = 0;
};

enum class Result { Ok, Empty, Truncated, Eof, Invalid, Fatal };

// REGULAR_TYPES de tarfile
bool is_regular(char type) {
    return type == '0' || type == '\0' || type == '7' || type == 'S';
}

// SUPPORTED_TYPES de tarfile
bool is_supported(char type) {
    switch (type) {
        case '0': case '\0': case '1': case '2': case '3': case '4':
        case '5': case '6': case '7': case 'L': case 'K': case 'S':
            return true;
        default:
            return false;
    }
}

// nts : octets jusqu'au premier octet nul
std::string nts(const std::uint8_t* field, std::size_t length) {
    std::size_t end = 0;
    while (end < length && field[end] != 0) ++end;
    return std::string(reinterpret_cast<const char*>(field), end);
}

// nti : champ numérique, en octal ou en base 256 ; false là où tarfile lève
// InvalidHeaderError
bool nti(const std::uint8_t* field, std::size_t length, PyInt& value) {
    value = PyInt{};
    if (field[0] == 0x80 || field[0] == 0xFF) {
        std::uint64_t n = 0;
        bool overflow = false;
        for (std::size_t i = 1; i < length; ++i) {
            if (n >> 56) overflow = true;
            n = (n << 8) | field[i];
        }
        if (field[0] == 0x80) {
            value.value = n;
            value.overflow = overflow;
        } else {
            // -(256 ** (length - 1) - n) : toujours négatif
            value.negative = true;
            if (length - 1 <= 7 && !overflow) {
                value.value = (1ull << (8 * (length - 1))) - n;
            } else {
                value.overflow = true;
            }
        }
        return true;
    }
    std::string text = nts(field, length);
    std::u32string digits;
    for (unsigned char c : text) {
        if (c >= 0x80) {
            return false;  // nts(s, "ascii", "strict")
        }
        digits.push_back(c);
    }
    // int(s.strip() or "0", 8)
    std::size_t start = 0;
    while (start < digits.size() && is_py_space(digits[start])) ++start;
    if (start == digits.size()) {
        return true;
    }
    return py_int(digits, 8, value);
}

// _block : taille arrondie au bloc de 512 octets ; false pour une taille
// négative ou démesurée (tarfile échoue alors en avançant au membre suivant)
bool block_size(const PyInt& size, std::uint64_t& rounded) {
    if (size.negative || size.overflow || size.value > UINT64_MAX - (kBlock - 1)) {
        return false;
    }
    rounded = (size.value + kBlock - 1) / kBlock * kBlock;
    return true;
}

// Position de l'en-tête suivant (_proc_builtin)
void compute_next(Info& info) {
    info.next_ok = true;
    info.next_offset = info.offset_data;
    if (is_regular(info.type) || !is_supported(info.type)) {
        std::uint64_t rounded = 0;
        if (!block_size(info.size, rounded) || info.offset_data > UINT64_MAX - rounded) {
            info.next_ok = false;
            return;
        }
        info.next_offset = info.offset_data + rounded;
    }
}

void strip_trailing_slashes(std::string& name) {
    while (!name.empty() && name.back() == '/') {
        name.pop_back();
    }
}

using PaxHeaders = std::map<std::string, std::string>;

// _apply_pax_info : chemin et taille remplacés. false pour un fichier
// « creux » (GNU.sparse), que la DLL ne lit pas
bool apply_pax(Info& info, const PaxHeaders& headers) {
    for (const auto& entry : headers) {
        if (entry.first.rfind("GNU.sparse.", 0) == 0) {
            return false;
        }
    }
    auto path = headers.find("path");
    if (path != headers.end()) {
        info.name = path->second;
        strip_trailing_slashes(info.name);
    }
    auto size = headers.find("size");
    if (size != headers.end()) {
        // int(value), 0 si la valeur n'est pas un nombre
        std::u32string text;
        PyInt parsed;
        if (decode_utf8_strict(size->second, text) && py_int(text, 10, parsed)) {
            info.size = parsed;
        } else {
            info.size = PyInt{};
        }
    }
    return true;
}

class TarParser {
public:
    enum class Listing { Ok, NotTar, Failed };

    explicit TarParser(Source& source) : source_(source) {}

    // Membres de TarFile.next(), fichiers seuls gardés. NotTar : tarfile
    // refuse d'ouvrir le fichier (premier membre illisible) ; Failed : il
    // lève une erreur plus loin, et MosaicView refuse l'archive.
    Listing list(std::vector<Member>& members) {
        std::uint64_t offset = 0;
        std::uint64_t count = 0;
        std::uint64_t names_size = 0;
        for (;;) {
            const bool first = count == 0;
            std::uint64_t position = source_.position();
            if (offset != position) {
                if (offset == 0) {
                    break;
                }
                if (offset < position) {
                    return Listing::Failed;
                }
                // tarfile vérifie qu'il reste au moins un octet avant l'en-tête
                source_.seek_forward(offset - 1);
                std::uint8_t byte;
                if (source_.read(&byte, 1) != 1) {
                    return Listing::Failed;
                }
            }
            Info info;
            Result result = from_tarfile(info, 0);
            if (result == Result::Ok) {
                if (++count > kMaxArchiveMembers || !info.next_ok) {
                    return Listing::Failed;
                }
                if (is_regular(info.type)) {
                    names_size += info.name.size();
                    if (names_size > kMaxNamesSize) {
                        return Listing::Failed;
                    }
                    members.push_back(Member{info.name, info.offset_data, info.size});
                }
                offset = info.next_offset;
                continue;
            }
            if (result == Result::Eof) {
                break;
            }
            if (first) {
                return Listing::NotTar;
            }
            if (result == Result::Fatal) {
                return Listing::Failed;
            }
            break;  // en-tête abîmé ou fin des données : fin de la liste
        }
        return Listing::Ok;
    }

private:
    // TarInfo.fromtarfile
    Result from_tarfile(Info& info, int depth) {
        if (depth > kMaxTarHeaderChain) {
            return Result::Fatal;
        }
        std::uint8_t buffer[kBlock];
        std::uint64_t start = source_.position();
        std::size_t received = source_.read(buffer, kBlock);
        if (source_.failed()) {
            return Result::Fatal;
        }
        if (received == 0) {
            return Result::Empty;
        }
        if (received < kBlock) {
            return Result::Truncated;
        }
        if (std::all_of(buffer, buffer + kBlock, [](std::uint8_t b) { return b == 0; })) {
            return Result::Eof;
        }
        if (!from_buffer(buffer, info)) {
            return Result::Invalid;
        }
        info.offset = start;
        return proc_member(info, depth);
    }

    // TarInfo.frombuf
    static bool from_buffer(const std::uint8_t* buffer, Info& info) {
        PyInt checksum;
        if (!nti(buffer + 148, 8, checksum)) {
            return false;
        }
        long long unsigned_sum = 256;
        long long signed_sum = 256;
        for (std::size_t i = 0; i < kBlock; ++i) {
            if (i >= 148 && i < 156) continue;
            unsigned_sum += buffer[i];
            signed_sum += static_cast<signed char>(buffer[i]);
        }
        if (checksum.overflow || checksum.value > static_cast<std::uint64_t>(INT64_MAX)) {
            return false;
        }
        long long stored = checksum.negative ? -static_cast<long long>(checksum.value)
                                             : static_cast<long long>(checksum.value);
        if (stored != unsigned_sum && stored != signed_sum) {
            return false;
        }
        PyInt ignored;
        if (!nti(buffer + 100, 8, ignored) || !nti(buffer + 108, 8, ignored) ||
            !nti(buffer + 116, 8, ignored) || !nti(buffer + 124, 12, info.size) ||
            !nti(buffer + 136, 12, ignored) || !nti(buffer + 329, 8, ignored) ||
            !nti(buffer + 337, 8, ignored)) {
            return false;
        }
        info.name = nts(buffer, 100);
        info.type = static_cast<char>(buffer[156]);
        std::string prefix = nts(buffer + 345, 155);

        // Ancien format V7 : dossier écrit comme un fichier dont le nom finit
        // par « / »
        if (info.type == '\0' && !info.name.empty() && info.name.back() == '/') {
            info.type = '5';
        }
        if (info.type == '5') {
            strip_trailing_slashes(info.name);
        }
        if (!prefix.empty() && info.type != 'L' && info.type != 'K' && info.type != 'S') {
            info.name = prefix + "/" + info.name;
        }
        return true;
    }

    Result proc_member(Info& info, int depth) {
        switch (info.type) {
            case 'L':
            case 'K':
                return proc_gnulong(info, depth);
            case 'S':
                return Result::Fatal;  // fichier « creux » GNU : non lu par la DLL
            case 'x':
            case 'g':
            case 'X':
                return proc_pax(info, depth);
            default:
                return proc_builtin(info);
        }
    }

    Result proc_builtin(Info& info) {
        info.offset_data = source_.position();
        compute_next(info);
        if (!apply_pax(info, global_headers_)) {
            return Result::Fatal;
        }
        if (info.type == '5') {
            strip_trailing_slashes(info.name);
        }
        return Result::Ok;
    }

    // Données d'un en-tête étendu (nom long, en-tête PAX). Refus au-delà de
    // kMaxTarHeaderData, ou de kMaxNamesSize pour tous les en-têtes étendus de
    // l'archive (taille annoncée) : une suite d'en-têtes reste en mémoire
    // jusqu'au membre qui la suit (archive_names.open_tar)
    bool read_extension(const Info& info, std::string& data) {
        std::uint64_t rounded = 0;
        if (!block_size(info.size, rounded) || rounded > kMaxTarHeaderData) {
            return false;
        }
        extensions_size_ += info.size.value;
        if (extensions_size_ > kMaxNamesSize) {
            return false;
        }
        data.resize(static_cast<std::size_t>(rounded));
        std::size_t received = source_.read(reinterpret_cast<std::uint8_t*>(data.data()), data.size());
        return !source_.failed() && received == data.size();
    }

    Result proc_gnulong(Info& info, int depth) {
        std::string data;
        if (!read_extension(info, data)) {
            return Result::Fatal;
        }
        Info next;
        if (from_tarfile(next, depth + 1) != Result::Ok) {
            return Result::Fatal;  // SubsequentHeaderError
        }
        next.offset = info.offset;
        if (info.type == 'L') {
            next.name = nts(reinterpret_cast<const std::uint8_t*>(data.data()), data.size());
        }
        if (next.type == '5' && !next.name.empty() && next.name.back() == '/') {
            next.name.pop_back();
        }
        info = next;
        return Result::Ok;
    }

    Result proc_pax(Info& info, int depth) {
        std::string data;
        if (!read_extension(info, data)) {
            return Result::Fatal;
        }
        PaxHeaders local;
        PaxHeaders* headers = &global_headers_;
        if (info.type != 'g') {
            local = global_headers_;
            headers = &local;
        }

        // Enregistrements « longueur mot-clé=valeur\n » (regex
        // rb"(\d+) ([^=]+)=" de tarfile, appliquée à chaque position)
        std::size_t pos = 0;
        while (pos < data.size()) {
            std::size_t i = pos;
            while (i < data.size() && data[i] >= '0' && data[i] <= '9') ++i;
            if (i == pos || i >= data.size() || data[i] != ' ') break;
            std::size_t key_start = i + 1;
            std::size_t key_end = key_start;
            while (key_end < data.size() && data[key_end] != '=') ++key_end;
            if (key_end == key_start || key_end >= data.size()) break;

            std::u32string digits(data.begin() + static_cast<std::ptrdiff_t>(pos),
                                  data.begin() + static_cast<std::ptrdiff_t>(i));
            PyInt length;
            py_int(digits, 10, length);
            if (!length.overflow && length.value == 0) {
                return Result::Invalid;
            }
            std::uint64_t record_end = length.overflow || length.value > data.size() - pos
                                           ? data.size() + 1
                                           : pos + length.value;
            std::size_t value_start = key_end + 1;
            std::size_t value_end = static_cast<std::size_t>(
                std::min<std::uint64_t>(record_end - 1, data.size()));
            std::string value = value_end > value_start
                                    ? data.substr(value_start, value_end - value_start)
                                    : std::string();
            (*headers)[data.substr(key_start, key_end - key_start)] = value;
            if (record_end > data.size()) break;
            pos = static_cast<std::size_t>(record_end);
        }
        // En-têtes globaux : gardés pour tous les membres suivants, leur total
        // est borné comme celui des noms
        if (info.type == 'g') {
            std::uint64_t global_size = 0;
            for (const auto& entry : global_headers_) {
                global_size += entry.first.size() + entry.second.size();
            }
            if (global_size > kMaxNamesSize) {
                return Result::Fatal;
            }
        }

        Info next;
        if (from_tarfile(next, depth + 1) != Result::Ok) {
            return Result::Fatal;  // SubsequentHeaderError
        }
        for (const auto& entry : *headers) {
            if (entry.first.rfind("GNU.sparse.", 0) == 0) {
                return Result::Fatal;
            }
        }
        if (info.type == 'x' || info.type == 'X') {
            if (!apply_pax(next, *headers)) {
                return Result::Fatal;
            }
            next.offset = info.offset;
            if (headers->count("size") != 0) {
                compute_next(next);
            }
        }
        info = next;
        return Result::Ok;
    }

    Source& source_;
    PaxHeaders global_headers_;
    std::uint64_t extensions_size_ = 0;
};

// archive_names.tar_entry_name, appliqué au nom lu par tarfile
std::u32string tar_member_name(const std::string& raw) {
    std::u32string name;
    if (!decode_utf8_strict(raw, name)) {
        // Nom qui n'est pas en UTF-8 : relu en cp1252, sinon latin-1
        name = windows_text(raw);
    }
    std::replace(name.begin(), name.end(), U'\\', U'/');
    for (;;) {
        if (name.rfind(U"/", 0) == 0) {
            name.erase(0, 1);
        } else if (name.rfind(U"./", 0) == 0) {
            name.erase(0, 2);
        } else {
            break;
        }
    }
    return name;
}

// Liste d'un TAR compressé : 7-Zip décompresse dans ce fil, le lecteur TAR
// lit dans un autre
TarParser::Listing list_compressed(sevenzip::Archive& archive, std::vector<Member>& members) {
    Pipe pipe;
    TarParser::Listing result = TarParser::Listing::Failed;
    std::thread reader([&pipe, &members, &result] {
        try {
            PipeSource source(pipe);
            TarParser parser(source);
            result = parser.list(members);
        } catch (...) {
            result = TarParser::Listing::Failed;
        }
        pipe.close_reader();
    });
    bool complete = false;
    try {
        complete = archive.stream(0, [&pipe](const std::uint8_t* data, std::size_t size) {
            return pipe.write(data, size);
        });
    } catch (...) {
        complete = false;
    }
    pipe.close_writer(complete);
    reader.join();
    return result;
}

// Octets [offset, offset + size) des données décompressées
bool read_compressed(sevenzip::Archive& archive, std::uint64_t offset, std::size_t size,
                     std::vector<std::uint8_t>& data) {
    data.clear();
    data.reserve(size);
    std::uint64_t position = 0;
    bool complete = false;
    archive.stream(0, [&](const std::uint8_t* bytes, std::size_t count) {
        std::uint64_t begin = position;
        position += count;
        if (position <= offset) {
            return position <= kMaxDecompressedTar;
        }
        std::size_t skip = begin < offset ? static_cast<std::size_t>(offset - begin) : 0;
        std::size_t take = std::min(count - skip, size - data.size());
        data.insert(data.end(), bytes + skip, bytes + skip + take);
        if (data.size() == size) {
            complete = true;
            return false;
        }
        return true;
    });
    return complete;
}

}  // namespace

TarCover read_tar_cover(IStream* stream, std::vector<std::uint8_t>& cover) {
    std::uint8_t magic[6] = {};
    {
        StreamSource head(stream);
        head.read(magic, sizeof(magic));
    }
    // tarfile.open(mode="r:*") essaie gzip, bzip2 et xz avant le TAR nu
    unsigned char format = 0;
    if (magic[0] == 0x1F && magic[1] == 0x8B) {
        format = sz::kFormatGZip;
    } else if (std::memcmp(magic, "BZh", 3) == 0) {
        format = sz::kFormatBZip2;
    } else if (std::memcmp(magic, "\xFD" "7zXZ\0", 6) == 0) {
        format = sz::kFormatXz;
    }

    std::vector<Member> members;
    sevenzip::Archive archive;
    bool compressed = false;
    if (format != 0 && archive.open(format, stream)) {
        TarParser::Listing listing = list_compressed(archive, members);
        if (listing == TarParser::Listing::Failed) {
            return TarCover::Absent;
        }
        compressed = listing == TarParser::Listing::Ok;
    }
    if (!compressed) {
        members.clear();
        StreamSource source(stream);
        TarParser parser(source);
        TarParser::Listing listing = parser.list(members);
        if (listing != TarParser::Listing::Ok) {
            return listing == TarParser::Listing::NotTar ? TarCover::NotTar : TarCover::Absent;
        }
    }

    // Première image dans l'ordre de natural_key ; à clés égales, la première
    // de l'archive
    const Member* best = nullptr;
    NaturalKey best_key;
    for (const Member& member : members) {
        std::u32string name = tar_member_name(member.name);
        if (!is_image_name(name)) {
            continue;
        }
        NaturalKey key = natural_key(name);
        if (best == nullptr || natural_less(key, best_key)) {
            best = &member;
            best_key = std::move(key);
        }
    }
    if (best == nullptr) {
        return TarCover::Absent;
    }
    const PyInt& size = best->size;
    if (size.negative || size.overflow || size.value == 0 || size.value > kMaxMemberSize) {
        return TarCover::Absent;
    }
    const std::size_t length = static_cast<std::size_t>(size.value);
    if (compressed) {
        return read_compressed(archive, best->data_offset, length, cover) ? TarCover::Found : TarCover::Absent;
    }
    StreamSource source(stream);
    source.seek_forward(best->data_offset);
    cover.resize(length);
    if (source.read(cover.data(), length) != length) {
        cover.clear();
        return TarCover::Absent;
    }
    return TarCover::Found;
}

}  // namespace mv
