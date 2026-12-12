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

// archive_names.MAX_TAR_HEADER_DATA et MAX_TAR_HEADER_CHAIN : données d'un
// en-tête TAR étendu (nom long GNU, en-tête PAX), et nombre d'en-têtes étendus
// à la suite devant un même membre (tar_reader.cpp ; total de l'archive :
// kMaxNamesSize, comme archive_names.open_tar)
constexpr std::uint64_t kMaxTarHeaderData = 16ull * 1024 * 1024;
constexpr int kMaxTarHeaderChain = 64;

// Propre à la DLL : quantité de données décompressées lues dans un TAR
// compressé (CBT .tar.gz, .tar.bz2, .tar.xz) avant d'abandonner. Une
// miniature ne doit jamais tenir l'Explorateur en décompressant sans fin.
constexpr std::uint64_t kMaxDecompressedTar = 8ull * 1024 * 1024 * 1024;

// Propre à la DLL : quantité de données traitées par 7z.dll pour extraire un
// membre (sevenzip.cpp). Un 7z ou un RAR solide décompresse tout ce qui
// précède la couverture dans son bloc : un petit fichier piégé en annonce des
// dizaines de Go. Au-delà, pas de miniature.
constexpr std::uint64_t kMaxDecompressedArchive = 8ull * 1024 * 1024 * 1024;

// Propres à la DLL : taille d'un document d'un EPUB analysé pour trouver sa
// couverture (OPF, page XHTML), et nombre d'étapes de l'analyse d'un EPUB.
// Au-delà, pas de miniature (jamais une autre page que celle de MosaicView).
constexpr std::uint64_t kMaxEpubText = 16ull * 1024 * 1024;
constexpr std::uint64_t kMaxEpubWork = 400ull * 1000 * 1000;

// mobi_book.MAX_BOOK_TEXT et MAX_STRUCTURE_RECORD : texte d'un livre MOBI ou
// AZW3 gardé pour en tirer l'ordre des pages (au-delà, ordre des
// enregistrements), et taille d'un enregistrement de structure (texte
// compressé, index, tables ; au-delà, il est jugé abîmé)
constexpr std::uint64_t kMaxMobiText = 64ull * 1024 * 1024;
constexpr std::uint64_t kMaxMobiRecord = 1024ull * 1024;

// Propre à la DLL : nombre d'étapes de la recherche des images appelées par
// le texte d'un livre MOBI ou AZW3. Au-delà, pas de miniature.
constexpr std::uint64_t kMaxMobiWork = 400ull * 1000 * 1000;

// archive_names.MAX_NAMES_SIZE : longueur totale des noms des membres
// (octets bruts du nom dans l'archive pour un ZIP ou un TAR, fichiers seuls
// pour un TAR ; chemins UTF-16 de 7z.dll pour un RAR ou un 7z), et total des
// en-têtes étendus d'un TAR (en-têtes PAX globaux compris). Les noms ne sont
// limités ni en nombre de caractères ni par le volume du fichier : un TAR
// compressé ou une liste compressée de 7z en annonce des gigaoctets pour
// quelques Mo, gardés en mémoire au simple affichage du dossier. Au-delà,
// pas de miniature, et MosaicView refuse l'archive.
constexpr std::uint64_t kMaxNamesSize = 32ull * 1024 * 1024;

// Propre à la DLL : plus grand bloc de mémoire accordé à miniz, qui y copie
// le sommaire entier d'un ZIP (noms, champs supplémentaires et commentaires)
constexpr std::uint64_t kMaxZipDirectory = 64ull * 1024 * 1024;

// = djvu_book.MAX_DOCUMENT_SIZE : taille d'un document DjVu. djvu-rs demande le
// document entier en mémoire : la DLL lui donne un tampon de cette taille, où
// seules les parties utiles à la première page sont lues (djvu_cover/src/lib.rs).
// Les tailles d'un DjVu tiennent sur 4 octets : au-delà de 4 Go, ni miniature,
// ni ouverture par MosaicView.
constexpr std::uint64_t kMaxDjvuFile = 4ull * 1024 * 1024 * 1024;

}  // namespace mv
