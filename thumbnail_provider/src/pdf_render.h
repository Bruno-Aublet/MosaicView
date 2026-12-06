#pragma once

// Miniature d'un PDF : rendu de sa première page entière, comme la
// couverture d'un PDF dans MosaicView (pdf_probe, commande « cover »), par le
// moteur PDF de Windows (Windows.Data.Pdf). Rien à embarquer : ce moteur fait
// partie de Windows 10 et 11, et Windows Update le corrige.

#include <windows.h>
#include <objidl.h>

#include <cstdint>
#include <vector>

namespace mv {

// Première page du PDF lu dans `stream`, rendue en PNG sur fond blanc, son
// plus grand côté ramené à environ `size` pixels. false si le PDF est
// illisible, protégé par un mot de passe d'ouverture, sans page, ou si le
// rendu dépasse le temps permis.
bool render_pdf_cover(IStream* stream, UINT size, std::vector<std::uint8_t>& png);

}  // namespace mv
