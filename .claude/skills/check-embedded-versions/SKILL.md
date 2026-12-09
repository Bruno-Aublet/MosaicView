---
name: check-embedded-versions
description: Vérifier les versions des logiciels embarqués dans MosaicView (7-Zip, UnRAR, PyMuPDF, Pillow, lxml, PySide6/Qt, djvu-rs) face aux dernières publiées (retard de sécurité). À invoquer sur demande explicite ou avant une compilation PyInstaller destinée à être distribuée.
---

# Vérification des versions des logiciels externes embarqués — MosaicView

## Pourquoi

Ces composants sont du code natif C/C++ qui parse des fichiers téléchargés non fiables (CBZ/CBR/CB7/PDF) : un bug mémoire dans l'un d'eux = exécution de code arbitraire potentielle au simple chargement d'un fichier. C'est la principale surface d'attaque de MosaicView, et **PyInstaller fige les versions au moment de la compilation** : un exe distribué embarque pour toujours les versions du jour du build. La seule façon de patcher les utilisateurs est de publier une nouvelle release. D'où cette vérification avant chaque compilation distribuée.

Historique de CVE réelles sur ces composants : UnRAR CVE-2022-30333 (RCE exploitée contre Zimbra), 7-Zip CVE-2024-11477 / CVE-2025-53816/53817 (corruption mémoire parsing RAR, corrigées en 25.00), libwebp CVE-2023-4863 (0-day exploité, touche Pillow via .webp), MuPDF (flux continu de bugs mémoire PDF).

## Les 7 composants et où ils vivent

| Composant | Emplacement | Utilisé pour |
|---|---|---|
| 7-Zip (`7z.exe` + `7z.dll`) | `7zip/` (racine du repo, embarqué tel quel dans l'exe) | ouverture des CB7 |
| UnRAR (`UnRAR.exe`) | `unrar/` (racine du repo, embarqué tel quel) | ouverture des CBR via `rarfile` |
| PyMuPDF | package pip dans `.venv` | ouverture des PDF (workers multiprocess) |
| Pillow | package pip dans `.venv` | décodage de chaque image de chaque page |
| lxml (libxml2) | package pip dans `.venv` | analyse du HTML des pages web lors de l'import web (`lxml.html.fromstring`, `web_import_qt.py`, import facultatif avec repli) |
| PySide6 (Qt) | package pip dans `.venv` | décodage des couvertures téléchargées depuis ComicVine (`QImage.fromData`, `comicvine_dialog_qt.py`) ; QtNetwork embarqué |
| djvu-rs | package pip dans `.venv` (module compilé en Rust), et dépendance Rust de la DLL des vignettes (`thumbnail_provider/djvu_cover/Cargo.toml`, même version) | décodage des documents DjVu (`djvu_book.py`), dans le process de l'application, et vignettes des DjVu dans l'Explorateur ; sa licence et celles des bibliothèques Rust qu'il contient sont recopiées dans `licenses/djvu-rs/LICENSE.txt` (skill `license-window`), à refaire à chaque mise à jour |

Écartés après examen : **tifffile** (lit, en repli, les pages de TIFF externes que Pillow ne sait pas décoder dans `entries.py`, mais Python pur, pas de code natif) et **opencv** (`deskew.py`, ne traite que des tableaux déjà décodés par Pillow, jamais des données externes).

## Procédure

### 0. Découverte : y a-t-il de nouveaux composants embarqués depuis le dernier audit ?

La liste des 6 composants ci-dessus est celle de l'audit de référence — elle peut être devenue incomplète. Avant de vérifier les versions, chercher les nouveaux venus :

```bash
# Binaires natifs à la racine du repo non couverts par la liste (aujourd'hui : 7zip/, unrar/)
ls */*.exe */*.dll 2>/dev/null

# Dépendances pip réellement installées dans l'environnement de build
.venv/Scripts/python.exe -m pip list
```

Croiser avec `requirements.txt` (liste de référence des dépendances du projet). Chercher parmi les résultats toute bibliothèque **avec du code natif qui décode des données externes** (archives, images, PDF, vidéo, audio, polices, XML...) absente du tableau ci-dessus. Si un nouveau composant est trouvé : l'auditer comme les autres **et proposer de l'ajouter au tableau** (le skill doit se maintenir lui-même, sinon il répondra "tout est à jour" en ignorant le nouveau venu).

### 1. Versions actuellement présentes

```bash
# Binaires embarqués (afficher la bannière de version)
./7zip/7z.exe i | head -3          # ex. "7-Zip 24.08 (x64) ... 2024-08-11"
./unrar/UnRAR.exe | head -2        # ex. "UNRAR 7.11 x64 freeware"

# Packages pip de l'environnement de build/exécution
.venv/Scripts/python.exe -m pip show PyMuPDF Pillow lxml PySide6 djvu-rs | grep -E "^(Name|Version)"
```

Lancer `7z.exe`/`UnRAR.exe` sans argument est sans danger (affichage d'aide/bannière uniquement).

**Piège** : si plusieurs environnements Python coexistent dans le repo (ex. un reliquat d'un ancien environnement), toujours vérifier les versions dans **`.venv`** (le vrai, celui qui compile) — et vérifier avec `where pyinstaller` que c'est bien lui qui gagne dans le PATH si un doute existe. Ne pas se fier à `requirements.txt` : il exprime des minima, pas ce qui est réellement installé.

### 2. Dernières versions publiées — recherche web OBLIGATOIRE à chaque invocation

**Règle absolue, sans exception : ne jamais répondre sur les dernières versions publiées sans avoir, PENDANT CETTE INVOCATION, effectivement appelé WebSearch/WebFetch.** Un audit précédent, même récent, n'est PAS une source de vérité sur l'état actuel — il se périme dès le lendemain (nouvelles versions, nouvelles CVE). S'en souvenir ne remplace jamais la recherche web. Répondre "tout est à jour" sans appeler WebSearch/WebFetch dans cette même conversation est une erreur, même si le dernier audit semble récent.

Chercher sur le web (WebSearch/WebFetch), à chaque fois, même si l'état de référence semble récent :
- 7-Zip : https://www.7-zip.org/ (page d'accueil affiche la dernière version stable)
- UnRAR : https://www.rarlab.com/rar_add.htm et https://www.win-rar.com/whatsnew.html?L=0 (le numéro UnRAR CLI suit celui de WinRAR/RAR — croiser les deux pages, la première ne donne pas toujours un numéro exploitable)
- PyMuPDF : https://pypi.org/project/PyMuPDF/
- Pillow : https://pypi.org/project/pillow/
- lxml : https://pypi.org/project/lxml/ (changelog : https://lxml.de/changes-<version>.html)
- PySide6 : https://pypi.org/project/PySide6/ (avis de sécurité Qt : https://www.qt.io/blog, recherche « security advisory »)
- djvu-rs : https://pypi.org/project/djvu-rs/ (changelog : https://github.com/matyushkin/djvu-rs/blob/main/CHANGELOG.md)

**Piège PyPI** : la page HTML d'un projet PyPI peut ne pas se charger via WebFetch (« A required part of this site couldn't load ») ; l'API JSON `https://pypi.org/pypi/<projet>/json` (champ `info.version`) répond dans ce cas.

Vérifier aussi systématiquement si des CVE sont corrigées entre la version embarquée et la dernière, via une recherche WebSearch dédiée (ex. "<composant> CVE <année>", "<composant> security fix changelog") — ne pas se contenter de la page de téléchargement, les CVE importantes (RCE, path traversal, exploitation active) sont souvent absentes du changelog court et nécessitent une recherche séparée.

### 3. Rapport

Présenter un tableau version embarquée / dernière version / état (✅ récent, ⚠️ en retard), et pour tout retard, dire si des correctifs de sécurité sont concernés (un retard avec CVE de parsing corrigée entre-temps = mise à jour à recommander fermement ; un retard purement fonctionnel = à signaler simplement).

### 4. Mise à jour (uniquement sur accord de l'utilisateur)

- **7-Zip** : remplacer `7zip/7z.exe` et `7zip/7z.dll` par ceux d'une installation standard (Program Files\7-Zip). Garder `7zip/license.txt`.
- **UnRAR** : remplacer `unrar/UnRAR.exe` par celui de rarlab (UnRAR for Windows, version ligne de commande). Garder `unrar/license.txt`.
- **PyMuPDF / Pillow / lxml / PySide6** : `.venv/Scripts/python.exe -m pip install -U pymupdf pillow lxml pyside6` (PySide6 met aussi à jour `PySide6_Essentials`, `PySide6_Addons` et `shiboken6`).
- **djvu-rs** : deux copies, toujours à la même version : le paquet Python (MosaicView) et la dépendance Rust de la DLL des vignettes (`thumbnail_provider/djvu_cover/Cargo.toml`, `djvu-rs = "=<version>"`). `.venv/Scripts/python.exe -m pip install -U djvu-rs`, puis la même version dans `requirements.txt` (`djvu-rs==<version>`, version exacte) et dans `Cargo.toml`, `cargo update -p djvu-rs --manifest-path thumbnail_provider/djvu_cover/Cargo.toml` (met à jour `Cargo.lock`), recompilation de la DLL et `thumbnail_provider/tests/cases_djvu.py` (pixels identiques des deux côtés), skill `explorer-thumbnails`. Puis refaire `licenses/djvu-rs/LICENSE.txt` : `LICENSE`, deux lignes vides, puis `THIRD_PARTY_NOTICES`, tous deux pris dans `djvu_rs-<version>.dist-info/licenses` du paquet installé (la liste des bibliothèques Rust qu'il contient change d'une version à l'autre). Relire le changelog : l'API utilisée par `djvu_book.py` (`Document.open`, `page_count`, `page`, `width`, `height`, `dpi`, `render().to_pil()`, `djvu_rs.Error`) ne doit pas avoir changé. Revérifier aussi dans les sources de la nouvelle version (archive source sur PyPI, `crates/djvu-jb2/src/image.rs`) que djvu-rs plafonne toujours lui-même la taille d'un masque JB2 (`MAX_PIXELS`, 64 millions de pixels dans la version 0.46.0) : `djvu_book.py` ne contrôle pas ce masque et compte sur ce plafond (skill `archive-image-loading`, section DjVu). Plafond retiré ou relevé : le signaler à l'utilisateur avant de livrer la mise à jour.
- **Dépendances arrivées avec la mise à jour** : lire la ligne « Successfully installed » de pip. Tout paquet qui n'y était pas avant doit être examiné : est-il embarqué par les deux `.spec` (`MosaicView_ONE_DIR.spec`, `MosaicView_ONE_FILE.spec`, via un `collect_all` ou un import suivi par PyInstaller), et est-il chargé au démarrage d'une bibliothèque que l'application importe ? Si MosaicView ne s'en sert pas, l'exclure des deux `.spec` (liste `excludes`, et filtre du `collect_all` concerné s'il se trouve à l'intérieur du paquet collecté). Mesurer au besoin le coût d'un import par `.venv/Scripts/python.exe -X importtime -c "import <module>"`.
- **Piège PyMuPDF — module d'IA `pymupdf.layout`** : depuis PyMuPDF 2.0, pip installe d'office `pymupdf4llm`, `pymupdf_layout`, `onnxruntime` et `networkx`, et `import pymupdf` charge `pymupdf.layout` (sous-paquet de `pymupdf`, avec ses modèles ONNX) dans un `try/except ImportError`. Inutile pour MosaicView, il ajouterait environ 100 Mo à l'exe et environ 2 s à chaque démarrage d'un process PDF (`_spawn_pdf_process`, `PdfProbe`). Les deux `.spec` l'écartent : `excludes` (`'pymupdf.layout', 'pymupdf4llm', 'pymupdf_layout', 'onnxruntime', 'networkx'`) et filtre `_not_layout` sur le résultat de `collect_all('pymupdf')`. PyMuPDF fonctionne normalement sans lui. Après une mise à jour de PyMuPDF, vérifier que ces noms sont toujours les bons (module renommé, nouvelle dépendance du même genre) : `collect_all('pymupdf')` ne doit plus rendre aucun fichier `.onnx`. En mode développement, le module reste chargé tant qu'il est installé dans `.venv`.
- **Cohérence `requirements.txt`** : si la mise à jour corrige une CVE (ou si une version minimale est requise pour être sûr), relever le minimum correspondant dans `requirements.txt` (ex. passer `Pillow>=10.0` à `Pillow>=X`) — sinon une installation depuis les sources sur une autre machine peut satisfaire `requirements.txt` tout en retombant sur une version vulnérable. Ne pas y toucher pour une mise à jour purement fonctionnelle.
- Après mise à jour : re-tester l'ouverture d'un CB7, d'un CBR, d'un PDF et d'un CBZ contenant du WebP (l'utilisateur exécute les tests, jamais lancer l'appli soi-même). Après une mise à jour de 7-Zip, `tests/test_7z_member_extraction.py` vérifie automatiquement que le listage et l'extraction d'un membre précis fonctionnent toujours avec le nouveau binaire.
- La mise à jour n'atteint les utilisateurs finaux qu'à la prochaine release compilée.

## Piège à ne pas reproduire

Répondre "tout est à jour" sans avoir réellement appelé WebSearch/WebFetch pendant l'invocation (voir règle "recherche web OBLIGATOIRE" ci-dessus). Ne jamais se fier à un état mémorisé : toujours revérifier sur le web à chaque invocation, même si le dernier audit date d'hier.
