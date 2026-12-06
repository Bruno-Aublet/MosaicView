#include "page_order.h"

#include <algorithm>
#include <iterator>

#include "unicode_tables.h"

namespace mv {

namespace {

char32_t lower_char(char32_t c) {
    using unicode::kLowerRuns;
    // Dernière suite qui commence à c ou avant
    auto it = std::upper_bound(std::begin(kLowerRuns), std::end(kLowerRuns), c,
                               [](char32_t value, const unicode::LowerRun& run) {
                                   return value < run.start;
                               });
    if (it == std::begin(kLowerRuns)) {
        return c;
    }
    const auto& run = *std::prev(it);
    if (c > run.end || (c - run.start) % run.step != 0) {
        return c;
    }
    return static_cast<char32_t>(static_cast<std::int64_t>(c) + run.delta);
}

int digit_value(char32_t c) {
    return py_digit_value(c);
}

int compare_parts(const KeyPart& a, const KeyPart& b) {
    if (a.is_number) {
        // Nombres de taille quelconque, comme les int de Python : le plus
        // long (sans zéros de tête) est le plus grand
        if (a.digits.size() != b.digits.size()) {
            return a.digits.size() < b.digits.size() ? -1 : 1;
        }
        return a.digits.compare(b.digits);
    }
    return a.text.compare(b.text);
}

}  // namespace

int py_digit_value(char32_t c) {
    using unicode::kDigitZeros;
    auto it = std::upper_bound(std::begin(kDigitZeros), std::end(kDigitZeros), c);
    if (it == std::begin(kDigitZeros)) {
        return -1;
    }
    char32_t zero = *std::prev(it);
    return c - zero < 10 ? static_cast<int>(c - zero) : -1;
}

std::u32string py_lower(const std::u32string& s) {
    std::u32string out;
    out.reserve(s.size());
    for (char32_t c : s) {
        if (c == 0x130) {
            out.push_back(U'i');
            out.push_back(0x307);
        } else {
            out.push_back(lower_char(c));
        }
    }
    return out;
}

std::u32string py_splitext_ext(const std::u32string& name) {
    // genericpath._splitext(p, "\\", "/", ".")
    std::size_t slash = name.rfind(U'/');
    std::size_t backslash = name.rfind(U'\\');
    long long sep_index = -1;
    if (slash != std::u32string::npos) {
        sep_index = static_cast<long long>(slash);
    }
    if (backslash != std::u32string::npos) {
        sep_index = std::max(sep_index, static_cast<long long>(backslash));
    }
    std::size_t dot = name.rfind(U'.');
    if (dot == std::u32string::npos) {
        return {};
    }
    long long dot_index = static_cast<long long>(dot);
    if (dot_index > sep_index) {
        // Les points qui commencent le nom ne font pas une extension
        // (« .jpg » n'en a pas)
        for (long long i = sep_index + 1; i < dot_index; ++i) {
            if (name[static_cast<std::size_t>(i)] != U'.') {
                return name.substr(dot);
            }
        }
    }
    return {};
}

NaturalKey natural_key(const std::u32string& name) {
    std::u32string ext = py_splitext_ext(name);
    std::u32string stem = name.substr(0, name.size() - ext.size());

    // re.split(r'(\d+)', stem) : texte, nombre, texte… ; commence et finit
    // toujours par un texte, vide au besoin
    NaturalKey key;
    std::u32string text;
    std::size_t i = 0;
    while (i < stem.size()) {
        if (digit_value(stem[i]) < 0) {
            text.push_back(stem[i]);
            ++i;
            continue;
        }
        KeyPart text_part;
        text_part.text = py_lower(text);
        key.parts.push_back(std::move(text_part));
        text.clear();

        KeyPart number;
        number.is_number = true;
        bool leading = true;
        while (i < stem.size()) {
            int value = digit_value(stem[i]);
            if (value < 0) {
                break;
            }
            if (!(leading && value == 0)) {
                leading = false;
                number.digits.push_back(static_cast<char>('0' + value));
            }
            ++i;
        }
        key.parts.push_back(std::move(number));
    }
    KeyPart last;
    last.text = py_lower(text);
    key.parts.push_back(std::move(last));

    key.ext = py_lower(ext);
    return key;
}

bool natural_less(const NaturalKey& a, const NaturalKey& b) {
    // Comparaison de listes de Python : premier élément différent, sinon la
    // plus courte d'abord ; l'extension ne départage que deux noms égaux.
    // Les deux listes alternent texte et nombre dans le même ordre.
    std::size_t n = std::min(a.parts.size(), b.parts.size());
    for (std::size_t i = 0; i < n; ++i) {
        int c = compare_parts(a.parts[i], b.parts[i]);
        if (c != 0) {
            return c < 0;
        }
    }
    if (a.parts.size() != b.parts.size()) {
        return a.parts.size() < b.parts.size();
    }
    return a.ext < b.ext;
}

bool is_image_name(const std::u32string& name) {
    // archive_names.IMAGE_EXTS
    static const std::u32string kImageExts[] = {
        U".png", U".jpg", U".jpeg", U".gif", U".webp", U".bmp", U".tiff",
        U".tif", U".ico", U".jfif", U".pjpeg", U".pjp", U".avif",
    };
    std::u32string ext = py_lower(py_splitext_ext(name));
    return std::find(std::begin(kImageExts), std::end(kImageExts), ext) != std::end(kImageExts);
}

}  // namespace mv
