#pragma once

// Page de couverture d'une BD, quel que soit son format : le format réel est
// jugé sur les premiers octets du fichier, jamais sur son extension, comme
// archive_type_detector.detect_archive_type (un CBR qui est en fait un ZIP
// est lu comme un ZIP). Livres MOBI et AZW3 : mobi_reader.h. Documents DjVu :
// djvu_cover.h.

#include <windows.h>
#include <objidl.h>

#include <cstdint>
#include <vector>

namespace mv {

enum class Cover {
    Found,   // octets de la page de couverture
    Absent,  // pas une BD lisible, ou aucune image : l'Explorateur garde l'icône
    Pdf,     // pas une archive, mais un PDF (pdf_render.h)
    Djvu,    // document DjVu, page rendue par djvu-rs (djvu_cover.h)
};

// Page de couverture du fichier lu dans `stream`. Ordre de
// misnamed_archives.real_file_kind : les archives d'abord (TAR compris), puis
// le PDF si « %PDF- » figure dans le premier Ko.
Cover read_archive_cover(IStream* stream, std::vector<std::uint8_t>& cover);

}  // namespace mv
