#pragma once

// Documents DjVu : première page rendue par djvu-rs, le décodeur de MosaicView
// (modules/qt/djvu_book.py), au travers de la bibliothèque Rust
// thumbnail_provider/djvu_cover, avec les mêmes refus que MosaicView. Seules
// les parties du fichier utiles à la première page sont lues.

#include <windows.h>
#include <objidl.h>
#include <thumbcache.h>

#include <cstddef>
#include <cstdint>
#include <vector>

namespace mv {

// Vrai si `head` (au moins 16 octets) est l'en-tête d'un document DjVu, comme
// djvu_book.is_djvu : « AT&TFORM » puis un bloc de type « DJVU » ou « DJVM ».
bool is_djvu_head(const std::uint8_t* head, std::size_t size);

// Miniature de la première page du document lu dans `stream`, côté le plus
// long ramené à `size` pixels (jamais agrandie). E_FAIL si MosaicView
// n'ouvrirait pas cette page : l'Explorateur garde l'icône.
HRESULT make_djvu_thumbnail(IStream* stream, UINT size, HBITMAP* bitmap, WTS_ALPHATYPE* alpha);

// Pixels BGRA (lignes de haut en bas) de la miniature, pour les essais
// (test_exports.cpp) ; faux si pas de vignette. `bytes_read` (facultatif) :
// nombre d'octets lus dans le fichier.
bool render_djvu_cover(IStream* stream, UINT size, std::uint32_t& width, std::uint32_t& height,
                       std::vector<std::uint8_t>& bgra, std::uint64_t* bytes_read = nullptr);

}  // namespace mv
