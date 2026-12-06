#pragma once

// Décodage de la page de couverture et réduction à la taille de la miniature,
// par WIC (le décodeur d'images de Windows).

#include <windows.h>
#include <thumbcache.h>

#include <cstdint>
#include <vector>

namespace mv {

// Miniature des octets d'image `data`, côté le plus long ramené à `size`
// pixels (jamais agrandie), tournée selon son orientation EXIF comme
// entries.oriented. Format jugé sur le contenu, jamais sur le nom, et limité
// aux formats que MosaicView lit (archive_names._FORMAT_EXTENSIONS).
HRESULT make_thumbnail(const std::vector<std::uint8_t>& data, UINT size,
                       HBITMAP* bitmap, WTS_ALPHATYPE* alpha);

}  // namespace mv
