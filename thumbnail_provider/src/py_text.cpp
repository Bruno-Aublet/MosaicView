#include "py_text.h"

#include <algorithm>
#include <iterator>

#include "page_order.h"
#include "unicode_tables.h"

namespace mv {

bool is_py_space(char32_t c) {
    return (c >= 0x09 && c <= 0x0D) || (c >= 0x1C && c <= 0x20) || c == 0x85 || c == 0xA0 ||
           c == 0x1680 || (c >= 0x2000 && c <= 0x200A) || c == 0x2028 || c == 0x2029 ||
           c == 0x202F || c == 0x205F || c == 0x3000;
}

bool is_py_word(char32_t c) {
    if (c < 0x80) {
        return (c >= U'0' && c <= U'9') || (c >= U'A' && c <= U'Z') || (c >= U'a' && c <= U'z') || c == U'_';
    }
    const unicode::WordRun* begin = std::begin(unicode::kWordRuns);
    const unicode::WordRun* end = std::end(unicode::kWordRuns);
    const unicode::WordRun* run = std::upper_bound(
        begin, end, c, [](char32_t value, const unicode::WordRun& r) { return value < r.start; });
    return run != begin && c <= (run - 1)->end;
}

std::u32string py_rstrip(const std::u32string& text) {
    std::size_t end = text.size();
    while (end > 0 && is_py_space(text[end - 1])) {
        --end;
    }
    return text.substr(0, end);
}

std::u32string py_strip(const std::u32string& text) {
    std::size_t start = 0;
    std::size_t end = text.size();
    while (start < end && is_py_space(text[start])) ++start;
    while (end > start && is_py_space(text[end - 1])) --end;
    return text.substr(start, end - start);
}

std::u32string decode_utf8_replace(const std::uint8_t* data, std::size_t size) {
    std::u32string out;
    out.reserve(size);
    std::size_t i = 0;
    while (i < size) {
        std::uint8_t lead = data[i];
        if (lead < 0x80) {
            out.push_back(lead);
            ++i;
            continue;
        }
        // Longueur de la suite et bornes de son deuxième octet (les autres
        // sont toujours 80-BF) ; un octet de tête impossible est remplacé seul
        std::size_t length = 0;
        std::uint8_t low = 0x80;
        std::uint8_t high = 0xBF;
        if (lead >= 0xC2 && lead <= 0xDF) {
            length = 2;
        } else if (lead >= 0xE0 && lead <= 0xEF) {
            length = 3;
            if (lead == 0xE0) low = 0xA0;
            if (lead == 0xED) high = 0x9F;
        } else if (lead >= 0xF0 && lead <= 0xF4) {
            length = 4;
            if (lead == 0xF0) low = 0x90;
            if (lead == 0xF4) high = 0x8F;
        }
        if (length == 0) {
            out.push_back(0xFFFD);
            ++i;
            continue;
        }
        std::size_t valid = 1;
        while (valid < length && i + valid < size) {
            std::uint8_t b = data[i + valid];
            std::uint8_t lo = valid == 1 ? low : 0x80;
            std::uint8_t hi = valid == 1 ? high : 0xBF;
            if (b < lo || b > hi) {
                break;
            }
            ++valid;
        }
        if (valid < length) {
            out.push_back(0xFFFD);
            i += valid;
            continue;
        }
        char32_t c = lead & (0xFF >> (length + 1));
        for (std::size_t k = 1; k < length; ++k) {
            c = (c << 6) | (data[i + k] & 0x3F);
        }
        out.push_back(c);
        i += length;
    }
    return out;
}

std::u32string utf16_to_u32(const wchar_t* text, std::size_t length) {
    std::u32string out;
    out.reserve(length);
    for (std::size_t i = 0; i < length; ++i) {
        char32_t c = static_cast<char16_t>(text[i]);
        if (c >= 0xD800 && c <= 0xDBFF && i + 1 < length) {
            char32_t low = static_cast<char16_t>(text[i + 1]);
            if (low >= 0xDC00 && low <= 0xDFFF) {
                out.push_back(0x10000 + ((c - 0xD800) << 10) + (low - 0xDC00));
                ++i;
                continue;
            }
        }
        out.push_back(c);
    }
    return out;
}

bool py_int(const std::u32string& text, int base, PyInt& result) {
    result = PyInt{};
    // Espaces aux deux bouts ; chiffres de toute écriture (catégorie Nd)
    std::size_t start = 0;
    std::size_t end = text.size();
    while (start < end && is_py_space(text[start])) ++start;
    while (end > start && is_py_space(text[end - 1])) --end;
    std::size_t i = start;
    if (i < end && (text[i] == U'+' || text[i] == U'-')) {
        result.negative = text[i] == U'-';
        ++i;
    }
    // Préfixe « 0o » accepté en base 8, suivi ou non d'un « _ »
    bool underscore_allowed = false;
    if (base == 8 && i + 1 < end && text[i] == U'0' && (text[i + 1] == U'o' || text[i + 1] == U'O')) {
        i += 2;
        underscore_allowed = true;
    }
    std::size_t digits = 0;
    bool last_was_underscore = false;
    for (; i < end; ++i) {
        char32_t c = text[i];
        if (c == U'_') {
            if (!underscore_allowed || last_was_underscore) {
                return false;
            }
            last_was_underscore = true;
            continue;
        }
        int value = py_digit_value(c);
        if (value < 0 || value >= base) {
            return false;
        }
        ++digits;
        last_was_underscore = false;
        underscore_allowed = true;
        if (!result.overflow) {
            const std::uint64_t b = static_cast<std::uint64_t>(base);
            const std::uint64_t v = static_cast<std::uint64_t>(value);
            if (result.value > (UINT64_MAX - v) / b) {
                result.overflow = true;
            } else {
                result.value = result.value * b + v;
            }
        }
    }
    if (digits == 0 || last_was_underscore) {
        return false;
    }
    // Limite de Python 3.11 pour une base qui n'est pas une puissance de 2
    if (base == 10 && digits > 4300) {
        return false;
    }
    if (result.value == 0 && !result.overflow) {
        result.negative = false;
    }
    return true;
}

}  // namespace mv
