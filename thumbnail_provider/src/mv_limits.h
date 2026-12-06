#pragma once

// Limites de lecture, les mêmes que MosaicView : la DLL lit des fichiers
// téléchargés, sans que l'utilisateur les ouvre, dès que l'Explorateur
// affiche leur dossier.

#include <cstdint>

namespace mv {

// archive_names.MAX_MEMBER_SIZE : taille annoncée maximale d'un membre lu en
// mémoire (bombe de décompression)
constexpr std::uint64_t kMaxMemberSize = 500ull * 1024 * 1024;

// archive_names.MAX_ARCHIVE_MEMBERS : au-delà, l'archive entière est refusée
constexpr std::uint64_t kMaxArchiveMembers = 100000;

// Pillow refuse une image au-delà du double de Image.MAX_IMAGE_PIXELS, réglé
// à 500 millions dans MosaicView.py
constexpr std::uint64_t kMaxImagePixels = 1000000000ull;

// Propres à la DLL, au-delà de tout fichier réel : données d'un en-tête TAR
// étendu (nom long GNU, en-tête PAX), et quantité de données décompressées
// lues dans un TAR compressé (CBT .tar.gz, .tar.bz2, .tar.xz) avant d'abandonner.
// Une miniature ne doit jamais tenir l'Explorateur en décompressant sans fin.
constexpr std::uint64_t kMaxTarHeaderData = 16ull * 1024 * 1024;
constexpr std::uint64_t kMaxDecompressedTar = 8ull * 1024 * 1024 * 1024;

// Propres à la DLL : taille d'un document d'un EPUB analysé pour trouver sa
// couverture (OPF, page XHTML), et nombre d'étapes de l'analyse d'un EPUB.
// Au-delà, pas de miniature (jamais une autre page que celle de MosaicView).
constexpr std::uint64_t kMaxEpubText = 16ull * 1024 * 1024;
constexpr std::uint64_t kMaxEpubWork = 400ull * 1000 * 1000;

}  // namespace mv
