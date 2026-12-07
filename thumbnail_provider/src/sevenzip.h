#pragma once

// Lecture d'archives par 7z.dll, le moteur de 7-Zip qu'embarque MosaicView
// (dossier 7zip) : RAR, 7z, décompression des TAR compressés, et des membres
// d'un ZIP compressés en bzip2 ou LZMA (miniz ne lit que Deflate).
//
// Le chemin de 7z.dll est lu dans la clé du fournisseur sous HKLM
// (valeur « SevenZipDll »), que seul un administrateur peut écrire : la DLL
// ne charge jamais une 7z.dll trouvée ailleurs. Sans cette valeur, ces
// formats n'ont pas de miniature.

#include <windows.h>
#include <objidl.h>
#include <wrl/client.h>

#include <cstdint>
#include <functional>
#include <string>
#include <vector>

#include "sevenzip_api.h"

namespace mv::sevenzip {

struct Item {
    std::wstring path;
    bool is_dir = false;
    bool has_attrib = false;
    std::uint32_t attrib = 0;
    bool has_size = false;
    std::uint64_t size = 0;
};

// Données d'un membre transmises au fur et à mesure ; rendre false arrête
// la lecture
using Sink = std::function<bool(const std::uint8_t* data, std::size_t size)>;

class Archive {
public:
    // Archive lue par le lecteur `format` de 7-Zip (sz::kFormat…) dans
    // `stream`, depuis son premier octet. false si 7z.dll manque, si ce
    // n'est pas une archive de ce format, ou si 7-Zip signale une erreur à
    // l'ouverture (en-têtes abîmés, fin inattendue, chiffrement).
    bool open(unsigned char format, IStream* stream);

    // Membres dans l'ordre de l'archive ; false au-delà de
    // MAX_ARCHIVE_MEMBERS ou de kMaxNamesSize, ou si 7z.dll ne donne pas le
    // chemin d'un membre (elle n'en rend aucun au-delà d'environ 16 000
    // caractères, alors que MosaicView les lit par 7z.exe : sans ce refus, la
    // miniature pourrait montrer une autre page)
    bool items(std::vector<Item>& items);

    // Octets du membre `index`, refusés au-delà de MAX_MEMBER_SIZE ; false
    // si 7-Zip signale une erreur (données abîmées, somme de contrôle,
    // mot de passe)
    bool extract(std::uint32_t index, std::vector<std::uint8_t>& data);

    // Membre `index` passé à `sink` au fur et à mesure. true seulement s'il
    // a été lu jusqu'au bout sans erreur.
    bool stream(std::uint32_t index, const Sink& sink);

private:
    Microsoft::WRL::ComPtr<sz::IInArchive> archive_;
};

enum class DecodeResult {
    Ok,           // flux décompressé ; moins de `out_size` octets s'il finit avant
    DataError,    // données refusées par le décodeur
    Unavailable,  // 7z.dll absente, décodeur introuvable, mémoire insuffisante
};

// Décompression de `input` par le décodeur de la méthode `method`
// (sz::kMethod…), réglé par `props` s'il y en a. Au plus `out_size` octets
// gardés, comme zipfile, qui s'arrête à la taille annoncée du membre et
// juge ensuite les octets obtenus sur leur somme de contrôle.
DecodeResult decode(std::uint64_t method, const std::uint8_t* props, std::size_t props_size,
                    const std::uint8_t* input, std::size_t input_size, std::uint64_t out_size,
                    std::vector<std::uint8_t>& out);

}  // namespace mv::sevenzip
