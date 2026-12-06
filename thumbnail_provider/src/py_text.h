#pragma once

// Petites règles de texte de Python reprises à l'identique : les noms et
// nombres lus dans une archive doivent donner les mêmes valeurs que dans
// MosaicView.

#include <cstdint>
#include <string>

namespace mv {

// str.isspace()
bool is_py_space(char32_t c);

// Caractère de mot de \w dans une expression régulière sur une str :
// str.isalnum() ou « _ »
bool is_py_word(char32_t c);

// str.rstrip() et str.strip() sans argument
std::u32string py_rstrip(const std::u32string& text);
std::u32string py_strip(const std::u32string& text);

// bytes.decode("utf-8", errors="replace") : chaque suite invalide devient
// U+FFFD, comme le décodeur de Python (plus longue suite valide commencée
// remplacée par un seul U+FFFD, puis lecture reprise à l'octet fautif)
std::u32string decode_utf8_replace(const std::uint8_t* data, std::size_t size);

// Texte UTF-16 de Windows en points de code ; un demi-caractère isolé garde
// sa valeur, comme dans une str de Python
std::u32string utf16_to_u32(const wchar_t* text, std::size_t length);

// Résultat de int() : la valeur, son signe, et le dépassement de 64 bits
struct PyInt {
    bool negative = false;
    bool overflow = false;
    std::uint64_t value = 0;
};

// int(text, base) pour base 8 ou 10 ; false là où Python lève ValueError
bool py_int(const std::u32string& text, int base, PyInt& result);

}  // namespace mv
