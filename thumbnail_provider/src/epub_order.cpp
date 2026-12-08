#include "epub_order.h"

#include <initializer_list>
#include <iterator>
#include <unordered_map>
#include <unordered_set>
#include <utility>

#include "mv_limits.h"
#include "page_order.h"
#include "py_text.h"

namespace mv {

namespace {

using Text = std::u32string;

// Analyse abandonnée au-delà de kMaxEpubWork étapes : un fichier piégé peut
// rendre les recherches très longues (balises ouvertes sans fin)
struct TooSlow {};

struct Budget {
    std::uint64_t used = 0;
    std::uint64_t limit = kMaxEpubWork;
    void spend(std::uint64_t steps) {
        used += steps;
        if (used > limit) {
            throw TooSlow{};
        }
    }
};

bool is_quote(char32_t c) {
    return c == U'"' || c == U'\'';
}

// Texte analysé, comme la str sur laquelle travaille l'expression régulière :
// \b et les recherches s'arrêtent à ses bords
struct Span {
    const char32_t* s;
    std::size_t n;
    Budget* budget;

    bool word_at(std::size_t i) const { return i < n && is_py_word(s[i]); }

    // \b à la position i
    bool boundary(std::size_t i) const {
        bool left = i > 0 && is_py_word(s[i - 1]);
        return left != word_at(i);
    }

    bool at(std::size_t i, const char* literal) const {
        for (std::size_t k = 0; literal[k] != '\0'; ++k) {
            if (i + k >= n || s[i + k] != static_cast<char32_t>(static_cast<unsigned char>(literal[k]))) {
                return false;
            }
        }
        return true;
    }

    // \s*=\s*["']([^"']+)["'] à la position i : [value_begin, value_end)
    bool quoted_value(std::size_t i, std::size_t& value_begin, std::size_t& value_end) const {
        std::size_t start = i;
        while (i < n && is_py_space(s[i])) ++i;
        if (i >= n || s[i] != U'=') {
            budget->spend(i - start + 1);
            return false;
        }
        ++i;
        while (i < n && is_py_space(s[i])) ++i;
        if (i >= n || !is_quote(s[i])) {
            budget->spend(i - start + 1);
            return false;
        }
        std::size_t j = ++i;
        while (j < n && !is_quote(s[j])) ++j;
        budget->spend(j - start + 1);
        if (j == i || j >= n) {
            return false;
        }
        value_begin = i;
        value_end = j;
        return true;
    }

    Text text(std::size_t begin, std::size_t end) const { return Text(s + begin, s + end); }
};

// Premier « > » à partir d'une position. Le dernier résultat sert tant qu'il
// reste devant : une position demandée plus tôt que la précédente n'en est
// séparée que par le nom de la balise, sans « > »
class NextGreater {
public:
    explicit NextGreater(const Span& t) : t_(t) {}
    std::size_t from(std::size_t i) {
        if (known_ && found_ >= i) {
            return found_;
        }
        std::size_t j = i;
        while (j < t_.n && t_.s[j] != U'>') ++j;
        t_.budget->spend(j - i + 1);
        known_ = true;
        found_ = j;
        return j;
    }

private:
    const Span& t_;
    bool known_ = false;
    std::size_t found_ = 0;
};

// Positions juste après « <(?:\w+:)?nom\b » pour la balise ouvrante en i, dans
// l'ordre où l'expression les essaie : avec préfixe, puis sans ; pour chaque
// forme, les noms dans l'ordre de l'alternative
std::size_t tag_ends(const Span& t, std::size_t i, std::initializer_list<const char*> names,
                     std::size_t (&out)[4]) {
    std::size_t count = 0;
    std::size_t j = i + 1;
    while (t.word_at(j)) ++j;
    t.budget->spend(j - i);
    auto try_name = [&](std::size_t at_pos) {
        for (const char* name : names) {
            std::size_t length = std::char_traits<char>::length(name);
            if (t.at(at_pos, name) && !t.word_at(at_pos + length)) {
                out[count++] = at_pos + length;
            }
        }
    };
    if (j > i + 1 && j < t.n && t.s[j] == U':') {
        try_name(j + 1);
    }
    try_name(i + 1);
    return count;
}

// re.findall(r'<(?:\w+:)?item\b[^>]*>', t) : [début, fin) de chaque balise
std::vector<std::pair<std::size_t, std::size_t>> find_items(const Span& t) {
    std::vector<std::pair<std::size_t, std::size_t>> found;
    NextGreater next_gt(t);
    std::size_t i = 0;
    while (i < t.n) {
        if (t.s[i] != U'<') {
            ++i;
            continue;
        }
        t.budget->spend(1);
        std::size_t ends[4];
        std::size_t count = tag_ends(t, i, {"item"}, ends);
        bool matched = false;
        for (std::size_t k = 0; k < count && !matched; ++k) {
            std::size_t gt = next_gt.from(ends[k]);
            if (gt < t.n) {
                found.emplace_back(i, gt + 1);
                i = gt + 1;
                matched = true;
            }
        }
        if (!matched) {
            ++i;
        }
    }
    return found;
}

// re.findall(r'<(?:\w+:)?itemref\b[^>]*\bidref\s*=\s*["\']([^"\']+)["\']', t)
// [^>]* est glouton : l'attribut retenu est le dernier qui convient avant le
// premier « > » ; sa valeur, elle, peut dépasser ce « > »
std::vector<Text> find_itemrefs(const Span& t) {
    std::vector<Text> found;
    NextGreater next_gt(t);
    std::size_t i = 0;
    while (i < t.n) {
        if (t.s[i] != U'<') {
            ++i;
            continue;
        }
        t.budget->spend(1);
        std::size_t ends[4];
        std::size_t count = tag_ends(t, i, {"itemref"}, ends);
        bool matched = false;
        for (std::size_t k = 0; k < count && !matched; ++k) {
            std::size_t limit = next_gt.from(ends[k]);
            for (std::size_t c = limit + 1; c-- > ends[k];) {
                t.budget->spend(1);
                std::size_t value_begin = 0;
                std::size_t value_end = 0;
                if (c < t.n && t.s[c] == U'i' && t.boundary(c) && t.at(c, "idref") &&
                    t.quoted_value(c + 5, value_begin, value_end)) {
                    found.push_back(t.text(value_begin, value_end));
                    i = value_end + 1;
                    matched = true;
                    break;
                }
            }
        }
        if (!matched) {
            ++i;
        }
    }
    return found;
}

// re.findall(r'<(?:\w+:)?(?:img|image)\b[^>]*?\b(?:src|xlink:href|href)\s*=\s*["\']([^"\']+)["\']', t)
// [^>]*? est paresseux : le premier attribut qui convient
std::vector<Text> find_image_sources(const Span& t) {
    std::vector<Text> found;
    NextGreater next_gt(t);
    static const char* const kAttributes[] = {"src", "xlink:href", "href"};
    std::size_t i = 0;
    while (i < t.n) {
        if (t.s[i] != U'<') {
            ++i;
            continue;
        }
        t.budget->spend(1);
        std::size_t ends[4];
        std::size_t count = tag_ends(t, i, {"img", "image"}, ends);
        bool matched = false;
        for (std::size_t k = 0; k < count && !matched; ++k) {
            std::size_t limit = next_gt.from(ends[k]);
            for (std::size_t c = ends[k]; c <= limit && !matched; ++c) {
                t.budget->spend(1);
                if (!t.boundary(c)) {
                    continue;
                }
                for (const char* attribute : kAttributes) {
                    std::size_t value_begin = 0;
                    std::size_t value_end = 0;
                    if (t.at(c, attribute) &&
                        t.quoted_value(c + std::char_traits<char>::length(attribute), value_begin, value_end)) {
                        found.push_back(t.text(value_begin, value_end));
                        i = value_end + 1;
                        matched = true;
                        break;
                    }
                }
            }
        }
        if (!matched) {
            ++i;
        }
    }
    return found;
}

// re.search(r'full-path\s*=\s*["\']([^"\']+)["\']', t)
bool find_full_path(const Span& t, Text& value) {
    for (std::size_t i = 0; i < t.n; ++i) {
        std::size_t value_begin = 0;
        std::size_t value_end = 0;
        if (t.s[i] == U'f' && t.at(i, "full-path") && t.quoted_value(i + 9, value_begin, value_end)) {
            value = t.text(value_begin, value_end);
            return true;
        }
    }
    t.budget->spend(t.n);
    return false;
}

// re.search(r'\bnom\s*=\s*["\']([^"\']+)["\']', balise)
bool find_attribute(const Span& t, const char* name, Text& value) {
    std::size_t length = std::char_traits<char>::length(name);
    t.budget->spend(t.n);
    for (std::size_t i = 0; i < t.n; ++i) {
        std::size_t value_begin = 0;
        std::size_t value_end = 0;
        if (t.at(i, name) && t.boundary(i) && t.quoted_value(i + length, value_begin, value_end)) {
            value = t.text(value_begin, value_end);
            return true;
        }
    }
    return false;
}

// re.search(r'properties\s*=\s*["\'][^"\']*cover-image', balise)
bool has_cover_image_property(const Span& t) {
    t.budget->spend(t.n);
    for (std::size_t i = 0; i < t.n; ++i) {
        if (!t.at(i, "properties")) {
            continue;
        }
        std::size_t j = i + 10;
        while (j < t.n && is_py_space(t.s[j])) ++j;
        if (j >= t.n || t.s[j] != U'=') continue;
        ++j;
        while (j < t.n && is_py_space(t.s[j])) ++j;
        if (j >= t.n || !is_quote(t.s[j])) continue;
        for (std::size_t k = j + 1; k <= t.n; ++k) {
            t.budget->spend(1);
            if (t.at(k, "cover-image")) {
                return true;
            }
            if (k >= t.n || is_quote(t.s[k])) {
                break;
            }
        }
    }
    return false;
}

// posixpath.dirname
Text py_dirname(const Text& path) {
    std::size_t slash = path.rfind(U'/');
    Text head = path.substr(0, slash == Text::npos ? 0 : slash + 1);
    if (!head.empty() && head.find_first_not_of(U'/') != Text::npos) {
        while (!head.empty() && head.back() == U'/') head.pop_back();
    }
    return head;
}

// posixpath.join(a, b)
Text py_join(const Text& a, const Text& b) {
    if (!b.empty() && b[0] == U'/') {
        return b;
    }
    if (a.empty() || a.back() == U'/') {
        return a + b;
    }
    return a + U"/" + b;
}

// posixpath.normpath
Text py_normpath(const Text& path) {
    if (path.empty()) {
        return U".";
    }
    std::size_t initial_slashes = 0;
    if (path[0] == U'/') {
        initial_slashes = 1;
        if (path.size() >= 2 && path[1] == U'/' && !(path.size() >= 3 && path[2] == U'/')) {
            initial_slashes = 2;
        }
    }
    std::vector<Text> parts;
    std::size_t start = 0;
    while (true) {
        std::size_t slash = path.find(U'/', start);
        Text part = path.substr(start, slash == Text::npos ? Text::npos : slash - start);
        if (!part.empty() && part != U".") {
            if (part != U".." || (initial_slashes == 0 && parts.empty()) ||
                (!parts.empty() && parts.back() == U"..")) {
                parts.push_back(std::move(part));
            } else if (!parts.empty()) {
                parts.pop_back();
            }
        }
        if (slash == Text::npos) {
            break;
        }
        start = slash + 1;
    }
    Text out(initial_slashes, U'/');
    for (std::size_t k = 0; k < parts.size(); ++k) {
        if (k > 0) out.push_back(U'/');
        out += parts[k];
    }
    return out.empty() ? Text(U".") : out;
}

int hex_value(char32_t c) {
    if (c >= U'0' && c <= U'9') return static_cast<int>(c - U'0');
    if (c >= U'A' && c <= U'F') return static_cast<int>(c - U'A' + 10);
    if (c >= U'a' && c <= U'f') return static_cast<int>(c - U'a' + 10);
    return -1;
}

// urllib.parse.unquote : suites %XX des morceaux ASCII décodées en UTF-8
// (suites invalides remplacées), caractères non ASCII gardés tels quels
Text py_unquote(const Text& text) {
    if (text.find(U'%') == Text::npos) {
        return text;
    }
    Text out;
    std::size_t i = 0;
    while (i < text.size()) {
        if (text[i] >= 0x80) {
            out.push_back(text[i++]);
            continue;
        }
        std::size_t j = i;
        while (j < text.size() && text[j] < 0x80) ++j;
        std::vector<std::uint8_t> bytes;
        bytes.reserve(j - i);
        for (std::size_t k = i; k < j;) {
            if (text[k] == U'%' && k + 2 < j && hex_value(text[k + 1]) >= 0 && hex_value(text[k + 2]) >= 0) {
                bytes.push_back(static_cast<std::uint8_t>(hex_value(text[k + 1]) * 16 + hex_value(text[k + 2])));
                k += 3;
            } else {
                bytes.push_back(static_cast<std::uint8_t>(text[k]));
                ++k;
            }
        }
        out += decode_utf8_replace(bytes.data(), bytes.size());
        i = j;
    }
    return out;
}

// _resolve de epub_reading_order
Text resolve(const Text& base_dir, const Text& href) {
    Text path = py_unquote(py_strip(href.substr(0, href.find(U'#'))));
    if (path.empty()) {
        return {};
    }
    return py_normpath(py_join(base_dir, path));
}

enum class Outcome { Found, ByName, Unsupported };

// Lecture d'un membre en texte (UTF-8, suites invalides remplacées) ; un
// membre absent donne un texte vide
MemberRead read_text(const ReadMember& read, Budget& budget, const Text& name, Text& text) {
    text.clear();
    std::vector<std::uint8_t> data;
    MemberRead result = read(name, data);
    if (result == MemberRead::Ok) {
        budget.spend(data.size());
        text = decode_utf8_replace(data.data(), data.size());
    }
    return result == MemberRead::Missing ? MemberRead::Ok : result;
}

// epub_reading_order jusqu'au choix de sa première image
Outcome first_in_reading_order(const std::unordered_set<Text>& images, const ReadMember& read, Text& first) {
    Budget budget;
    Text container;
    MemberRead status = read_text(read, budget, U"META-INF/container.xml", container);
    if (status != MemberRead::Ok) {
        return status == MemberRead::Failed ? Outcome::ByName : Outcome::Unsupported;
    }
    Text opf_path;
    if (!find_full_path(Span{container.data(), container.size(), &budget}, opf_path)) {
        return Outcome::ByName;
    }
    container.clear();
    container.shrink_to_fit();

    Text opf;
    status = read_text(read, budget, opf_path, opf);
    if (status != MemberRead::Ok) {
        return status == MemberRead::Failed ? Outcome::ByName : Outcome::Unsupported;
    }
    Text opf_dir = py_dirname(opf_path);
    Span opf_span{opf.data(), opf.size(), &budget};

    // Manifeste : identifiant → chemin ; dernière image déclarée couverture
    std::unordered_map<Text, Text> manifest;
    bool has_cover = false;
    Text cover;
    for (const auto& [begin, end] : find_items(opf_span)) {
        Span item{opf.data() + begin, end - begin, &budget};
        Text ident;
        Text href;
        if (find_attribute(item, "id", ident) && find_attribute(item, "href", href)) {
            Text& path = manifest[ident];
            path = resolve(opf_dir, href);
            if (has_cover_image_property(item)) {
                has_cover = true;
                cover = path;
            }
        }
    }
    std::vector<Text> spine = find_itemrefs(opf_span);
    opf.clear();
    opf.shrink_to_fit();

    // Images de chaque document de l'ordre de lecture ; un document cité
    // plusieurs fois n'est lu qu'une fois
    std::unordered_map<Text, std::vector<Text>> document_images;
    std::unordered_set<Text> in_order;
    bool have_first = false;
    Text order_first;
    for (const Text& idref : spine) {
        auto entry = manifest.find(idref);
        if (entry == manifest.end() || entry->second.empty()) {
            continue;
        }
        const Text& doc_path = entry->second;
        std::vector<Text> found_here;
        const std::vector<Text>* found = &found_here;
        if (images.count(doc_path) != 0) {
            found_here.push_back(doc_path);
        } else {
            auto cached = document_images.find(doc_path);
            if (cached == document_images.end()) {
                Text doc;
                status = read_text(read, budget, doc_path, doc);
                if (status != MemberRead::Ok) {
                    return status == MemberRead::Failed ? Outcome::ByName : Outcome::Unsupported;
                }
                Text doc_dir = py_dirname(doc_path);
                std::vector<Text> paths;
                for (const Text& src : find_image_sources(Span{doc.data(), doc.size(), &budget})) {
                    paths.push_back(resolve(doc_dir, src));
                }
                cached = document_images.emplace(doc_path, std::move(paths)).first;
            }
            found = &cached->second;
        }
        for (const Text& path : *found) {
            if (images.count(path) != 0 && in_order.insert(path).second && !have_first) {
                have_first = true;
                order_first = path;
            }
        }
    }

    // Image de couverture qu'aucun document n'affiche : en tête
    if (has_cover && images.count(cover) != 0 && in_order.count(cover) == 0) {
        first = cover;
        return Outcome::Found;
    }
    if (have_first) {
        first = order_first;
        return Outcome::Found;
    }
    return Outcome::ByName;
}

}  // namespace

bool epub_first_page(const std::vector<std::u32string>& images, const ReadMember& read,
                     std::u32string& first) {
    if (images.empty()) {
        return false;
    }
    Outcome outcome = Outcome::Unsupported;
    try {
        std::unordered_set<Text> image_set(images.begin(), images.end());
        outcome = first_in_reading_order(image_set, read, first);
    } catch (const TooSlow&) {
        return false;
    }
    if (outcome == Outcome::Unsupported) {
        return false;
    }
    if (outcome == Outcome::ByName) {
        // Ordre des noms : plus petite clé naturelle, la première à clés égales
        std::size_t best = 0;
        NaturalKey best_key = natural_key(images[0]);
        for (std::size_t i = 1; i < images.size(); ++i) {
            NaturalKey key = natural_key(images[i]);
            if (natural_less(key, best_key)) {
                best = i;
                best_key = std::move(key);
            }
        }
        first = images[best];
    }
    return true;
}

bool image_sources(const std::u32string& text, std::uint64_t& work, std::uint64_t max_work,
                   std::vector<std::u32string>& found) {
    Budget budget{work, max_work};
    try {
        std::vector<Text> here = find_image_sources(Span{text.data(), text.size(), &budget});
        found.insert(found.end(), std::make_move_iterator(here.begin()), std::make_move_iterator(here.end()));
    } catch (const TooSlow&) {
        work = budget.used;
        return false;
    }
    work = budget.used;
    return true;
}

}  // namespace mv
