#pragma once

// Nom d'un membre ZIP tel que MosaicView le lit (zipfile de Python, puis
// archive_names.zip_member_name) : le tri des pages se fait sur ce nom.

#include <string>

namespace mv {

// Nom du membre dont les octets bruts sont `raw` ; `utf8_flag` : bit 11 des
// drapeaux du membre. false si zipfile refuserait l'archive (nom marqué UTF-8
// mais invalide).
//
// Comme zipfile : nom décodé en UTF-8 (drapeau) ou en cp437, coupé au premier
// caractère nul, « \ » remplacé par « / ». Sans le drapeau, nom corrigé comme
// zip_member_name : UTF-8, cp850 ou cp1252 quand la lecture en cp437 n'est
// pas plausible.
bool zip_member_name(const std::string& raw, bool utf8_flag, std::u32string& name);

// Nom tel que zipfile le lit, avant toute correction (ZipInfo.orig_filename) :
// UTF-8 (drapeau) ou cp437, sans coupure au caractère nul. false si le nom
// est marqué UTF-8 mais invalide (zipfile lève alors une erreur).
bool zipfile_raw_name(const std::string& raw, bool utf8_flag, std::u32string& name);

// Décodage UTF-8 strict, comme bytes.decode("utf-8") : false sur toute suite
// invalide (trop longue, surrogat, au-delà de U+10FFFF, tronquée)
bool decode_utf8_strict(const std::string& raw, std::u32string& out);

// archive_names.windows_text : cp1252, sinon latin-1 si un octet n'existe
// pas en cp1252
std::u32string windows_text(const std::string& raw);

}  // namespace mv
