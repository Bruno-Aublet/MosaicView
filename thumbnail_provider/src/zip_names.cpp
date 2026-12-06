#include "zip_names.h"

#include <cstdint>
#include <vector>

namespace mv {

namespace {

// Propriétés d'un caractère, pour les tests de zip_member_name
constexpr std::uint8_t kPlausible = 1;  // ASCII, symbole toléré, ou lettre « LATIN »
constexpr std::uint8_t kUpper = 2;      // str.isupper()
constexpr std::uint8_t kLower = 4;      // str.islower()

struct CodeChar {
    std::uint16_t cp;
    std::uint8_t flags;
};

// Octets 0x80 à 0xFF de chaque codage, avec les propriétés de leur caractère
// (tirées de unicodedata et des codecs de Python). 0xFFFD : octet que cp1252
// ne définit pas, remplacé comme le fait errors="replace".
constexpr CodeChar kCp437[128] = {
    {0x00C7, 3}, {0x00FC, 5}, {0x00E9, 5}, {0x00E2, 5}, {0x00E4, 5}, {0x00E0, 5}, {0x00E5, 5}, {0x00E7, 5},
    {0x00EA, 5}, {0x00EB, 5}, {0x00E8, 5}, {0x00EF, 5}, {0x00EE, 5}, {0x00EC, 5}, {0x00C4, 3}, {0x00C5, 3},
    {0x00C9, 3}, {0x00E6, 5}, {0x00C6, 3}, {0x00F4, 5}, {0x00F6, 5}, {0x00F2, 5}, {0x00FB, 5}, {0x00F9, 5},
    {0x00FF, 5}, {0x00D6, 3}, {0x00DC, 3}, {0x00A2, 0}, {0x00A3, 0}, {0x00A5, 0}, {0x20A7, 0}, {0x0192, 5},
    {0x00E1, 5}, {0x00ED, 5}, {0x00F3, 5}, {0x00FA, 5}, {0x00F1, 5}, {0x00D1, 3}, {0x00AA, 4}, {0x00BA, 4},
    {0x00BF, 0}, {0x2310, 0}, {0x00AC, 0}, {0x00BD, 1}, {0x00BC, 1}, {0x00A1, 0}, {0x00AB, 1}, {0x00BB, 1},
    {0x2591, 0}, {0x2592, 0}, {0x2593, 0}, {0x2502, 0}, {0x2524, 0}, {0x2561, 0}, {0x2562, 0}, {0x2556, 0},
    {0x2555, 0}, {0x2563, 0}, {0x2551, 0}, {0x2557, 0}, {0x255D, 0}, {0x255C, 0}, {0x255B, 0}, {0x2510, 0},
    {0x2514, 0}, {0x2534, 0}, {0x252C, 0}, {0x251C, 0}, {0x2500, 0}, {0x253C, 0}, {0x255E, 0}, {0x255F, 0},
    {0x255A, 0}, {0x2554, 0}, {0x2569, 0}, {0x2566, 0}, {0x2560, 0}, {0x2550, 0}, {0x256C, 0}, {0x2567, 0},
    {0x2568, 0}, {0x2564, 0}, {0x2565, 0}, {0x2559, 0}, {0x2558, 0}, {0x2552, 0}, {0x2553, 0}, {0x256B, 0},
    {0x256A, 0}, {0x2518, 0}, {0x250C, 0}, {0x2588, 0}, {0x2584, 0}, {0x258C, 0}, {0x2590, 0}, {0x2580, 0},
    {0x03B1, 4}, {0x00DF, 5}, {0x0393, 2}, {0x03C0, 4}, {0x03A3, 2}, {0x03C3, 4}, {0x00B5, 4}, {0x03C4, 4},
    {0x03A6, 2}, {0x0398, 2}, {0x03A9, 2}, {0x03B4, 4}, {0x221E, 0}, {0x03C6, 4}, {0x03B5, 4}, {0x2229, 0},
    {0x2261, 0}, {0x00B1, 0}, {0x2265, 0}, {0x2264, 0}, {0x2320, 0}, {0x2321, 0}, {0x00F7, 0}, {0x2248, 0},
    {0x00B0, 1}, {0x2219, 0}, {0x00B7, 1}, {0x221A, 0}, {0x207F, 4}, {0x00B2, 0}, {0x25A0, 0}, {0x00A0, 0},
};

constexpr CodeChar kCp850[128] = {
    {0x00C7, 3}, {0x00FC, 5}, {0x00E9, 5}, {0x00E2, 5}, {0x00E4, 5}, {0x00E0, 5}, {0x00E5, 5}, {0x00E7, 5},
    {0x00EA, 5}, {0x00EB, 5}, {0x00E8, 5}, {0x00EF, 5}, {0x00EE, 5}, {0x00EC, 5}, {0x00C4, 3}, {0x00C5, 3},
    {0x00C9, 3}, {0x00E6, 5}, {0x00C6, 3}, {0x00F4, 5}, {0x00F6, 5}, {0x00F2, 5}, {0x00FB, 5}, {0x00F9, 5},
    {0x00FF, 5}, {0x00D6, 3}, {0x00DC, 3}, {0x00F8, 5}, {0x00A3, 0}, {0x00D8, 3}, {0x00D7, 0}, {0x0192, 5},
    {0x00E1, 5}, {0x00ED, 5}, {0x00F3, 5}, {0x00FA, 5}, {0x00F1, 5}, {0x00D1, 3}, {0x00AA, 4}, {0x00BA, 4},
    {0x00BF, 0}, {0x00AE, 0}, {0x00AC, 0}, {0x00BD, 1}, {0x00BC, 1}, {0x00A1, 0}, {0x00AB, 1}, {0x00BB, 1},
    {0x2591, 0}, {0x2592, 0}, {0x2593, 0}, {0x2502, 0}, {0x2524, 0}, {0x00C1, 3}, {0x00C2, 3}, {0x00C0, 3},
    {0x00A9, 0}, {0x2563, 0}, {0x2551, 0}, {0x2557, 0}, {0x255D, 0}, {0x00A2, 0}, {0x00A5, 0}, {0x2510, 0},
    {0x2514, 0}, {0x2534, 0}, {0x252C, 0}, {0x251C, 0}, {0x2500, 0}, {0x253C, 0}, {0x00E3, 5}, {0x00C3, 3},
    {0x255A, 0}, {0x2554, 0}, {0x2569, 0}, {0x2566, 0}, {0x2560, 0}, {0x2550, 0}, {0x256C, 0}, {0x00A4, 0},
    {0x00F0, 5}, {0x00D0, 3}, {0x00CA, 3}, {0x00CB, 3}, {0x00C8, 3}, {0x0131, 5}, {0x00CD, 3}, {0x00CE, 3},
    {0x00CF, 3}, {0x2518, 0}, {0x250C, 0}, {0x2588, 0}, {0x2584, 0}, {0x00A6, 0}, {0x00CC, 3}, {0x2580, 0},
    {0x00D3, 3}, {0x00DF, 5}, {0x00D4, 3}, {0x00D2, 3}, {0x00F5, 5}, {0x00D5, 3}, {0x00B5, 4}, {0x00FE, 5},
    {0x00DE, 3}, {0x00DA, 3}, {0x00DB, 3}, {0x00D9, 3}, {0x00FD, 5}, {0x00DD, 3}, {0x00AF, 0}, {0x00B4, 0},
    {0x00AD, 0}, {0x00B1, 0}, {0x2017, 0}, {0x00BE, 1}, {0x00B6, 0}, {0x00A7, 0}, {0x00F7, 0}, {0x00B8, 0},
    {0x00B0, 1}, {0x00A8, 0}, {0x00B7, 1}, {0x00B9, 0}, {0x00B3, 0}, {0x00B2, 0}, {0x25A0, 0}, {0x00A0, 0},
};

constexpr CodeChar kCp1252[128] = {
    {0x20AC, 1}, {0xFFFD, 0}, {0x201A, 0}, {0x0192, 5}, {0x201E, 0}, {0x2026, 0}, {0x2020, 0}, {0x2021, 0},
    {0x02C6, 0}, {0x2030, 0}, {0x0160, 3}, {0x2039, 0}, {0x0152, 3}, {0xFFFD, 0}, {0x017D, 3}, {0xFFFD, 0},
    {0xFFFD, 0}, {0x2018, 1}, {0x2019, 1}, {0x201C, 1}, {0x201D, 1}, {0x2022, 0}, {0x2013, 1}, {0x2014, 1},
    {0x02DC, 0}, {0x2122, 0}, {0x0161, 5}, {0x203A, 0}, {0x0153, 5}, {0xFFFD, 0}, {0x017E, 5}, {0x0178, 3},
    {0x00A0, 0}, {0x00A1, 0}, {0x00A2, 0}, {0x00A3, 0}, {0x00A4, 0}, {0x00A5, 0}, {0x00A6, 0}, {0x00A7, 0},
    {0x00A8, 0}, {0x00A9, 0}, {0x00AA, 4}, {0x00AB, 1}, {0x00AC, 0}, {0x00AD, 0}, {0x00AE, 0}, {0x00AF, 0},
    {0x00B0, 1}, {0x00B1, 0}, {0x00B2, 0}, {0x00B3, 0}, {0x00B4, 0}, {0x00B5, 4}, {0x00B6, 0}, {0x00B7, 1},
    {0x00B8, 0}, {0x00B9, 0}, {0x00BA, 4}, {0x00BB, 1}, {0x00BC, 1}, {0x00BD, 1}, {0x00BE, 1}, {0x00BF, 0},
    {0x00C0, 3}, {0x00C1, 3}, {0x00C2, 3}, {0x00C3, 3}, {0x00C4, 3}, {0x00C5, 3}, {0x00C6, 3}, {0x00C7, 3},
    {0x00C8, 3}, {0x00C9, 3}, {0x00CA, 3}, {0x00CB, 3}, {0x00CC, 3}, {0x00CD, 3}, {0x00CE, 3}, {0x00CF, 3},
    {0x00D0, 3}, {0x00D1, 3}, {0x00D2, 3}, {0x00D3, 3}, {0x00D4, 3}, {0x00D5, 3}, {0x00D6, 3}, {0x00D7, 0},
    {0x00D8, 3}, {0x00D9, 3}, {0x00DA, 3}, {0x00DB, 3}, {0x00DC, 3}, {0x00DD, 3}, {0x00DE, 3}, {0x00DF, 5},
    {0x00E0, 5}, {0x00E1, 5}, {0x00E2, 5}, {0x00E3, 5}, {0x00E4, 5}, {0x00E5, 5}, {0x00E6, 5}, {0x00E7, 5},
    {0x00E8, 5}, {0x00E9, 5}, {0x00EA, 5}, {0x00EB, 5}, {0x00EC, 5}, {0x00ED, 5}, {0x00EE, 5}, {0x00EF, 5},
    {0x00F0, 5}, {0x00F1, 5}, {0x00F2, 5}, {0x00F3, 5}, {0x00F4, 5}, {0x00F5, 5}, {0x00F6, 5}, {0x00F7, 0},
    {0x00F8, 5}, {0x00F9, 5}, {0x00FA, 5}, {0x00FB, 5}, {0x00FC, 5}, {0x00FD, 5}, {0x00FE, 5}, {0x00FF, 5},
};

struct Char {
    char32_t cp;
    std::uint8_t flags;
};

std::vector<Char> decode_code_page(const std::string& bytes, const CodeChar (&table)[128]) {
    std::vector<Char> out;
    out.reserve(bytes.size());
    for (unsigned char b : bytes) {
        if (b < 0x80) {
            std::uint8_t flags = kPlausible;
            if (b >= 'A' && b <= 'Z') flags |= kUpper;
            if (b >= 'a' && b <= 'z') flags |= kLower;
            out.push_back({b, flags});
        } else {
            out.push_back({table[b - 0x80].cp, table[b - 0x80].flags});
        }
    }
    return out;
}

// archive_names._looks_misread
bool looks_misread(const std::vector<Char>& name) {
    for (const Char& c : name) {
        if (!(c.flags & kPlausible)) {
            return true;
        }
    }
    return false;
}

// archive_names._mixed_case : majuscule non ASCII juste après une minuscule
bool mixed_case(const std::vector<Char>& name) {
    for (std::size_t i = 1; i < name.size(); ++i) {
        if ((name[i].flags & kUpper) && name[i].cp >= 0x80 && (name[i - 1].flags & kLower)) {
            return true;
        }
    }
    return false;
}

// archive_names._plausible_name
bool plausible_name(const std::vector<Char>& name) {
    for (const Char& c : name) {
        if (c.cp == 0xFFFD) {
            return false;
        }
    }
    return !looks_misread(name) && !mixed_case(name);
}

std::u32string to_u32(const std::vector<Char>& name) {
    std::u32string out;
    out.reserve(name.size());
    for (const Char& c : name) {
        out.push_back(c.cp);
    }
    return out;
}

}  // namespace

bool decode_utf8_strict(const std::string& raw, std::u32string& out) {
    out.clear();
    out.reserve(raw.size());
    std::size_t i = 0;
    const std::size_t n = raw.size();
    while (i < n) {
        unsigned char b0 = static_cast<unsigned char>(raw[i]);
        if (b0 < 0x80) {
            out.push_back(b0);
            ++i;
            continue;
        }
        int extra;
        char32_t cp;
        char32_t min;
        if (b0 >= 0xC2 && b0 <= 0xDF) {
            extra = 1; cp = b0 & 0x1F; min = 0x80;
        } else if (b0 >= 0xE0 && b0 <= 0xEF) {
            extra = 2; cp = b0 & 0x0F; min = 0x800;
        } else if (b0 >= 0xF0 && b0 <= 0xF4) {
            extra = 3; cp = b0 & 0x07; min = 0x10000;
        } else {
            return false;
        }
        if (i + extra >= n) {
            return false;
        }
        for (int k = 1; k <= extra; ++k) {
            unsigned char b = static_cast<unsigned char>(raw[i + k]);
            if ((b & 0xC0) != 0x80) {
                return false;
            }
            cp = (cp << 6) | (b & 0x3F);
        }
        if (cp < min || cp > 0x10FFFF || (cp >= 0xD800 && cp <= 0xDFFF)) {
            return false;
        }
        out.push_back(cp);
        i += extra + 1;
    }
    return true;
}

std::u32string windows_text(const std::string& raw) {
    std::u32string out;
    out.reserve(raw.size());
    for (unsigned char b : raw) {
        char32_t c = b < 0x80 ? b : kCp1252[b - 0x80].cp;
        if (c == 0xFFFD) {
            // Octet absent de cp1252 : tout le nom en latin-1
            out.clear();
            for (unsigned char latin : raw) {
                out.push_back(latin);
            }
            return out;
        }
        out.push_back(c);
    }
    return out;
}

bool zipfile_raw_name(const std::string& raw, bool utf8_flag, std::u32string& name) {
    if (utf8_flag) {
        return decode_utf8_strict(raw, name);
    }
    name = to_u32(decode_code_page(raw, kCp437));
    return true;
}

bool zip_member_name(const std::string& raw, bool utf8_flag, std::u32string& name) {
    if (utf8_flag) {
        // zipfile décode le nom entier avant de le couper : une suite
        // invalide après un caractère nul fait aussi refuser l'archive
        std::u32string full;
        if (!decode_utf8_strict(raw, full)) {
            return false;
        }
        std::size_t nul = full.find(U'\0');
        if (nul != std::u32string::npos) {
            full.resize(nul);
        }
        for (char32_t& c : full) {
            if (c == U'\\') c = U'/';
        }
        name = std::move(full);
        return true;
    }

    // Nom lu en cp437 puis réencodé par zip_member_name : les octets bruts,
    // coupés au premier octet nul, « \ » remplacé par « / »
    std::string bytes = raw.substr(0, raw.find('\0'));
    bool ascii = true;
    for (char& c : bytes) {
        if (c == '\\') c = '/';
        if (static_cast<unsigned char>(c) >= 0x80) ascii = false;
    }
    if (ascii) {
        name.assign(bytes.begin(), bytes.end());
        return true;
    }
    std::u32string utf8;
    if (decode_utf8_strict(bytes, utf8)) {
        name = std::move(utf8);
        return true;
    }
    std::vector<Char> cp437 = decode_code_page(bytes, kCp437);
    if (looks_misread(cp437) || mixed_case(cp437)) {
        std::vector<Char> cp850 = decode_code_page(bytes, kCp850);
        if (plausible_name(cp850)) {
            name = to_u32(cp850);
            return true;
        }
        std::vector<Char> cp1252 = decode_code_page(bytes, kCp1252);
        if (plausible_name(cp1252)) {
            name = to_u32(cp1252);
            return true;
        }
    }
    name = to_u32(cp437);
    return true;
}

}  // namespace mv
