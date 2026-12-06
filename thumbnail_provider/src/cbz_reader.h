#pragma once

// Lecture de la page de couverture d'un ZIP, comme archive_members.first_page :
// pour un CBZ, première image dans l'ordre des noms de MosaicView
// (page_order.h) ; pour un EPUB (membre « mimetype »), première image dans
// l'ordre de lecture du livre (epub_order.h).

#include <windows.h>
#include <objidl.h>

#include <cstdint>
#include <vector>

namespace mv {

// Octets de la page de couverture du fichier lu dans `stream`. false si ce
// n'est pas un ZIP, si l'archive n'a aucune image, si elle
// dépasse une limite (mv_limits.h) ou si la page est illisible : l'Explorateur
// garde alors l'icône du type de fichier.
bool read_cbz_cover(IStream* stream, std::vector<std::uint8_t>& cover);

}  // namespace mv
