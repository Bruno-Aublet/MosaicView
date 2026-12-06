#pragma once

// Ordre des pages : copie fidèle de archive_names.natural_key et du choix des
// images de MosaicView (archive_members.ArchiveReader.images), pour que la
// vignette montre la page que MosaicView montre en premier.
//
// Les noms sont des std::u32string, un élément par caractère, comme une str
// de Python : les comparaisons suivent ainsi l'ordre des points de code.

#include <string>
#include <vector>

namespace mv {

// Morceau d'une clé : texte en minuscules, ou nombre écrit en chiffres 0-9
// sans zéros de tête (« 007 » et « 7 » sont le même nombre).
struct KeyPart {
    bool is_number = false;
    std::u32string text;
    std::string digits;
};

// Équivalent de natural_key(name) : ([texte, nombre, texte, …], extension)
struct NaturalKey {
    std::vector<KeyPart> parts;
    std::u32string ext;
};

// str.lower() de Python
std::u32string py_lower(const std::u32string& s);

// Valeur 0-9 du caractère c si \d le reconnaît (et int() aussi), -1 sinon
int py_digit_value(char32_t c);

// os.path.splitext de Python sous Windows (séparateurs « / » et « \ ») :
// rend l'extension, point compris, ou une chaîne vide
std::u32string py_splitext_ext(const std::u32string& name);

NaturalKey natural_key(const std::u32string& name);

// natural_key(a) < natural_key(b)
bool natural_less(const NaturalKey& a, const NaturalKey& b);

// Extension dans archive_names.IMAGE_EXTS
bool is_image_name(const std::u32string& name);

}  // namespace mv
