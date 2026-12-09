# Essais de la DLL des vignettes

Programmes d'essai de `MosaicViewThumbnails.dll`, hors de la suite pytest (aucun fichier `test_*.py`). Ils vérifient que la DLL choisit la même couverture que MosaicView (`archive_members.first_page`, `pdf_probe`). Les fichiers de test sont fabriqués par les scripts ; les vrais fichiers éventuellement passés en argument ne sont désignés dans les résultats que par un numéro.

## Comparer la couverture choisie (Python)

Tous prennent : racine de MosaicView, dossier de sortie (vidé), chemin de la DLL ; détail des arguments en tête de chaque script.

La DLL à leur donner est la DLL d'essai `build\Release\MosaicViewThumbnailsTest.dll`, compilée par `build.ps1` avec la DLL livrée : mêmes sources, plus les exports `MosaicViewTestCover`, `MosaicViewTestPdf` et `MosaicViewTestDjvu` (`src/test_exports.cpp`), absents de la DLL livrée (`bin\MosaicViewThumbnails.dll`).

| Script | Contenu |
|---|---|
| `cases_cbz.py` | CBZ (ordre des pages, noms, EXIF, archives abîmées ou piégées) ; miniatures obtenues par `harness.exe` |
| `cases_cbt_cb7.py` | CBT et CB7 (export `MosaicViewTestCover`) |
| `cases_cbr.py` | CBR RAR4 et RAR5 (`Rar.exe` requis), puis un dossier de vrais CBR (facultatif) |
| `cases_epub.py` | EPUB (ordre de lecture, attributs des images), puis des dossiers de vrais EPUB (facultatif) |
| `cases_mobi.py` | Livres MOBI et AZW3 fabriqués par `tests/mobi_builder.py` (ordre du texte MOBI6 et KF8, couverture et vignette déclarées, combo, image absente du livre, décompressions, DRM, livres abîmés), puis 2 500 livres abîmés au hasard (graine fixe ; seuls les écarts restent dans le dossier de sortie), puis 50 vrais livres tirés au hasard dans les dossiers donnés (facultatif) |
| `cases_djvu.py` | Documents DjVu fabriqués par `tests/djvu_builder.py` (pages blanches, en couleur, en noir et blanc pur, plusieurs pages, blocs plus grands que leur page, documents abîmés), puis 1 500 documents abîmés au hasard (graine fixe ; seuls les écarts restent dans le dossier de sortie), puis 50 vrais documents tirés au hasard dans les dossiers donnés (facultatif). Export `MosaicViewTestDjvu` : la DLL fait une miniature si et seulement si MosaicView ouvre la première page, et ses pixels sont comparés au rendu de djvu-rs (paquet Python) à la même taille |
| `cases_zip_bzip2_lzma.py` | CBZ et EPUB compressés en bzip2 ou LZMA |
| `cases_pdf.py` | PDF (export `MosaicViewTestPdf`, rendu comparé à PyMuPDF), puis des dossiers de vrais PDF (facultatif) |
| `cases_name_limits.py` | Archives aux noms démesurés (CBZ, CBT compressé ou non, en-têtes PAX globaux ou par membre, suites de noms longs, CB7) : juste en dessous des limites, la couverture de MosaicView ; au-dessus d'une limite commune (`kMaxNamesSize`, `kMaxTarHeaderData`, `kMaxTarHeaderChain` de `mv_limits.h` = `archive_names.MAX_NAMES_SIZE`, `MAX_TAR_HEADER_DATA`, `MAX_TAR_HEADER_CHAIN`), ni miniature ni ouverture par MosaicView ; au-dessus d'une limite propre à la DLL (`kMaxZipDirectory`, chemin que 7z.dll ne rend pas), pas de miniature. Environ 300 Mo de fichiers dans le dossier de sortie |
| `make_encrypted_pdfs.py` | PDF protégés par un mot de passe propriétaire, un par chiffrement |

Lancer avec le Python du projet, par exemple :
`python thumbnail_provider\tests\cases_cbt_cb7.py . %TEMP%\vignettes thumbnail_provider\build\Release\MosaicViewThumbnailsTest.dll`

## Programmes C++

À compiler dans une « Developer PowerShell for VS » :

- `harness.cpp` — charge la DLL sans l'inscrire, demande la miniature de chaque fichier et l'enregistre en PNG.
  `cl /EHsc /O2 harness.cpp ole32.lib shlwapi.lib windowscodecs.lib gdi32.lib`
  `harness.exe <dll> <taille> <dossier_sortie> <fichier>...`
- `probe.cpp` — interroge le Shell comme l'Explorateur (fournisseur trouvé pour `.cbz`, miniature par le cache de Windows), pour vérifier une DLL installée.
  `cl /EHsc /O2 probe.cpp ole32.lib shlwapi.lib shell32.lib gdi32.lib`
  `probe.exe <fichier>`

Les `.exe` et `.obj` produits ne se versionnent pas.

## Installation en administrateur

`elevated_command.py` lance l'activation (`install`) ou la désactivation (`uninstall`) comme MosaicView relancé en administrateur (`explorer_thumbnails.run_elevated_command`), depuis une console administrateur :
`python thumbnail_provider\tests\elevated_command.py <racine> <action> <fichier_résultat>`
