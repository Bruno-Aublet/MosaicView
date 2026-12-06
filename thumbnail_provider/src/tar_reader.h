#pragma once

// Lecture de la page de couverture d'un CBT (TAR), comme MosaicView la lit
// avec le module tarfile de Python (archive_members.ArchiveReader,
// archive_names.tar_entry_name) : mêmes en-têtes reconnus (ustar, GNU, PAX),
// mêmes noms, même fin de liste sur un en-tête abîmé, même refus de
// l'archive entière là où tarfile lève une erreur.

#include <windows.h>
#include <objidl.h>

#include <cstdint>
#include <vector>

namespace mv {

enum class TarCover {
    Found,   // octets de la couverture
    Absent,  // TAR sans image, au-delà d'une limite, ou illisible
    NotTar,  // tarfile.is_tarfile serait faux
};

// Octets de la page de couverture du TAR lu dans `stream`, nu ou compressé
// (gzip, bzip2, xz : décompression par 7z.dll)
TarCover read_tar_cover(IStream* stream, std::vector<std::uint8_t>& cover);

}  // namespace mv
