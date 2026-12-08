#pragma once

// Page de couverture d'un livre MOBI ou AZW3 : copie fidèle de
// modules/qt/mobi_book.py, dont la DLL ne garde que la première page
// (MobiBook.pages[0]) : couverture déclarée (EXTH 201) si le texte ne
// l'appelle pas, sinon première image appelée par le texte, sinon première
// image des enregistrements. Mêmes refus que MosaicView : livre abîmé,
// protégé par DRM, première page absente du livre (rangée dans le fichier
// .azw.res voisin).

#include <windows.h>
#include <objidl.h>

#include <cstddef>
#include <cstdint>
#include <vector>

namespace mv {

// mobi_book.is_mobi : « BOOKMOBI » aux octets 60 à 67 de `head`
bool is_mobi_head(const std::uint8_t* head, std::size_t size);

// Octets de la première page du livre lu dans `stream` ; false si MosaicView
// n'en montre aucune (livre refusé, sans image, page illisible)
bool read_mobi_cover(IStream* stream, std::vector<std::uint8_t>& cover);

}  // namespace mv
