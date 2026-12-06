---
name: explorer-thumbnails
description: Localiser ou modifier les vignettes de BD dans l'Explorateur Windows (couverture affichée à la place de l'icône des CBZ, CBR, CB7, CBT, EPUB et PDF) — la DLL fournisseur de miniatures (thumbnail_provider/, MosaicViewThumbnails.dll, sources C++ dans thumbnail_provider/src, recompilation par build.ps1), son installation dans Program Files et sa déclaration dans HKLM (explorer_thumbnails.py : install, uninstall, status, run_elevated_command, COMMAND_ARG, _put_file, _discard, _set_aside), la relance de MosaicView en administrateur et les entrées du menu Système (explorer_thumbnails_qt.py : menu_entries, run_command, _ElevatedRun, offer_update_on_startup, clé de configuration explorer_thumbnails_offered). Utiliser aussi dès qu'une règle de lecture d'archive que la DLL reproduit change (archive_names.natural_key, IMAGE_EXTS, epub_reading_order, zip_member_name, tar_entry_name, MAX_MEMBER_SIZE, MAX_ARCHIVE_MEMBERS, _FORMAT_EXTENSIONS, archive_members.first_page, detect_archive_type).
---

# Vignettes de BD dans l'Explorateur — MosaicView

Sur demande de l'utilisateur (menu Système), MosaicView installe un **fournisseur de miniatures** : une DLL que Windows charge pour dessiner la vignette d'un fichier dans l'Explorateur. Pour les CBZ, CBR, CB7, CBT, EPUB et PDF, la vignette montre alors la couverture de la BD (la page que MosaicView montre en premier) au lieu de l'icône du type de fichier. L'installation vaut pour tout l'ordinateur et pour tous les comptes, même MosaicView fermé.

Trois parties :

| Partie | Fichiers | Rôle |
|---|---|---|
| DLL | `thumbnail_provider/` (sources C++ dans `src/`, DLL compilée dans `bin/MosaicViewThumbnails.dll`) | Lit la couverture et fabrique la vignette, dans un process de Windows |
| Installation | `modules/qt/explorer_thumbnails.py` (sans Qt) | Copie la DLL dans Program Files, la déclare dans HKLM, la retire, lit l'état |
| Interface | `modules/qt/explorer_thumbnails_qt.py` | Entrées du menu Système, relance en administrateur, fenêtres de résultat, proposition de mise à jour au démarrage |

## La DLL (`thumbnail_provider/`)

### Comment Windows l'utilise

- Windows la charge dans un process à part (`dllhost.exe`), jamais dans l'Explorateur : un plantage de la DLL n'emporte jamais l'Explorateur. Elle reçoit le **contenu** du fichier (`IInitializeWithStream`), jamais son chemin, et rend une image (`IThumbnailProvider::GetThumbnail`). Classe `mv::ThumbnailProvider` (`thumbnail_provider.h/.cpp`), fabrique et exports COM dans `dll_entry.cpp` et `MosaicViewThumbnails.def`.
- Identifiant du fournisseur (CLSID) : `{8BD7A98C-D1BA-49F7-9978-6B5F7219554F}`, écrit à la fois dans `thumbnail_provider.h` (`kThumbnailProviderClsid`) et dans `explorer_thumbnails.py` (`CLSID`). **Ne jamais le changer** : les ordinateurs où l'ancien est déclaré garderaient une déclaration orpheline.
- Bibliothèque C de Microsoft intégrée à la DLL (`CMAKE_MSVC_RUNTIME_LIBRARY` en `MultiThreaded`, `CMakeLists.txt`) : `dllhost.exe` la charge depuis le dossier de Windows, où rien ne garantit la présence des « Visual C++ Redistributable ».
- Protections du compilateur (`/sdl /guard:cf /DYNAMICBASE /NXCOMPAT /CETCOMPAT`, `/W4`) : la DLL lit des fichiers téléchargés dès que l'Explorateur affiche leur dossier, sans que l'utilisateur les ouvre.

### Ce qu'elle fait, fichier par fichier (`src/`)

| Fichier | Rôle |
|---|---|
| `archive_cover.cpp/.h` | Point d'entrée de la lecture : format réel jugé sur les premiers octets, jamais sur l'extension (comme `archive_type_detector.detect_archive_type` ; ordre de `misnamed_archives.real_file_kind` : archives d'abord, puis PDF si `%PDF-` est dans le premier Ko). Rend `Found`, `Absent` (l'Explorateur garde l'icône) ou `Pdf` |
| `cbz_reader.cpp/.h` | ZIP (CBZ, EPUB) par miniz ; membres compressés en bzip2 ou LZMA décompressés par 7z.dll (miniz ne lit que Deflate) |
| `zip_names.cpp/.h` | Nom d'un membre ZIP tel que MosaicView le lit (`zipfile` puis `archive_names.zip_member_name` : UTF-8 ou cp437, corrigé en UTF-8, cp850 ou cp1252) |
| `epub_order.cpp/.h` | Première page d'un EPUB : copie de `archive_names.epub_reading_order` (expressions régulières reproduites à la main, avec les règles de Python) |
| `page_order.cpp/.h` | Ordre des pages : copie de `archive_names.natural_key`, de `IMAGE_EXTS` et du choix des images d'`archive_members.ArchiveReader.images` |
| `py_text.cpp/.h` | Règles de texte de Python reprises à l'identique (`str.isspace`, `\w`, `strip`, décodage UTF-8 avec remplacement, `int()`) |
| `tar_reader.cpp/.h` | CBT : en-têtes ustar, GNU et PAX comme `tarfile` et `archive_names.tar_entry_name` ; TAR compressés (gzip, bzip2, xz) décompressés par 7z.dll |
| `sevenzip.cpp/.h`, `sevenzip_api.h` | 7z.dll : RAR, 7z, décompressions ci-dessus. Son chemin est lu **uniquement** dans HKLM (valeur `SevenZipDll` de la clé du fournisseur), qu'un administrateur seul peut écrire : jamais une 7z.dll trouvée ailleurs. Sans cette valeur, ces formats n'ont pas de vignette |
| `image_decode.cpp/.h` | Décodage par WIC (décodeur d'images de Windows), format jugé sur le contenu et limité aux formats de MosaicView (`archive_names._FORMAT_EXTENSIONS`), orientation EXIF appliquée comme `entries.oriented`, réduction (jamais d'agrandissement) |
| `pdf_render.cpp/.h` | PDF : rendu de la première page entière par le moteur PDF de Windows (`Windows.Data.Pdf`), sur fond blanc, avec un temps limite. Rien à embarquer, Windows Update le corrige. Il n'ouvre ni les PDF chiffrés en AES-256 ni les PDF trop abîmés : pas de vignette pour eux (limite annoncée dans le mode d'emploi) |
| `mv_limits.h` | Limites de lecture : `kMaxMemberSize` (= `archive_names.MAX_MEMBER_SIZE`), `kMaxArchiveMembers` (= `MAX_ARCHIVE_MEMBERS`), `kMaxImagePixels` (le double de `Image.MAX_IMAGE_PIXELS`, comme Pillow), plus des limites propres à la DLL (en-têtes TAR étendus, volume décompressé d'un CBT, analyse d'un EPUB) : une vignette ne tient jamais l'Explorateur en décompressant sans fin |
| `third_party/miniz/` | Lecteur ZIP (licence MIT, affichée dans le menu Licences : skill `license-window`). Compilé en lecture seule (`MINIZ_NO_STDIO`, `MINIZ_NO_DEFLATE_APIS`…) |

### Règle : la DLL montre la même page que MosaicView

La DLL reproduit à l'identique, en C++, des règles de lecture écrites en Python dans MosaicView (colonne « copie de » ci-dessus). **Toute modification de l'une de ces règles dans MosaicView se reporte dans la DLL, dans la même étape, puis la DLL est recompilée** : sinon la vignette de l'Explorateur et la première page de la mosaïque divergent sans que rien ne le signale (aucun test automatique ne compare les deux). Sont concernés : `archive_names.natural_key`, `IMAGE_EXTS`, `epub_reading_order`, `zip_member_name`, `tar_entry_name`, `windows_text`, `MAX_MEMBER_SIZE`, `MAX_ARCHIVE_MEMBERS`, `_FORMAT_EXTENSIONS`, la limite de pixels de `MosaicView.py`, `archive_members.first_page` / `ArchiveReader.images`, `archive_type_detector.detect_archive_type`, `misnamed_archives.real_file_kind`, `entries.oriented`. Dans le doute (la DLL ne peut pas trouver la même page), elle ne fabrique pas de vignette : jamais une autre page que celle de MosaicView.

## Recompiler la DLL — c'est toujours Claude qui le fait

**L'utilisateur ne recompile jamais la DLL et ne sait pas le faire.** Toute modification d'un fichier de `thumbnail_provider/src/`, de `third_party/` ou de `CMakeLists.txt` est suivie, **dans la même étape**, de la recompilation par Claude et du remplacement de `thumbnail_provider/bin/MosaicViewThumbnails.dll`. Ne jamais terminer une étape avec des sources modifiées et une DLL ancienne, ni ajouter de rappel de recompilation dans `RELEASE.txt` ou ailleurs à l'intention de l'utilisateur.

- **Commande** (depuis la racine du dépôt) : `powershell -ExecutionPolicy Bypass -File thumbnail_provider\build.ps1`. Le script trouve les Build Tools de Visual Studio (`vswhere.exe`, composant « Développement Desktop en C++ », installé sur la machine de l'utilisateur), utilise le CMake qu'ils fournissent, compile en 64 bits Release dans `thumbnail_provider/build/` (exclu de Git par `.gitignore`) et copie la DLL dans `thumbnail_provider/bin/`. Il n'instancie pas Qt et ne lance pas l'application : Claude le lance lui-même.
- **Contrôle** : la compilation doit se terminer sans erreur ni avertissement nouveau (`/W4`), et le script afficher « DLL compilee : … ». Vérifier que la date de `bin/MosaicViewThumbnails.dll` a changé.
- **La DLL compilée est versionnée** (`bin/` n'est pas exclu de Git), comme `7zip/7z.dll` et `unrar/UnRAR.exe` : compiler MosaicView ne demande aucun outil C++.
- **Essai par l'utilisateur ensuite** : la DLL livrée diffère de la copie installée, donc `status()` rend `OUTDATED` et le menu Système propose « Mettre à jour les vignettes dans l'Explorateur ». L'utilisateur l'applique, puis vérifie les vignettes dans un dossier de BD. Windows garde en cache les vignettes déjà fabriquées (`thumbcache_*.db` dans `%LOCALAPPDATA%\Microsoft\Windows\Explorer`) : pour voir la nouvelle version, essayer sur des fichiers dont la vignette n'a pas encore été affichée, ou vider les miniatures par le Nettoyage de disque de Windows.
- **Essais de Claude avant de rendre la main** : `thumbnail_provider/tests/` (hors de la suite pytest, mode d'emploi dans son `README.md`). Les scripts `cases_*.py` fabriquent des BD de test (ordre des pages, noms, archives abîmées ou piégées, compressions, PDF) et comparent la couverture choisie par la DLL à celle de MosaicView (`archive_members.first_page`, `pdf_probe`), par les exports de test `MosaicViewTestCover` et `MosaicViewTestPdf` (`MosaicViewThumbnails.def`) ou par `harness.cpp`, qui charge la DLL sans l'inscrire. Après une modification d'une règle reproduite, relancer le script du format concerné sur la DLL recompilée. `probe.cpp` interroge le Shell comme l'Explorateur, pour une DLL installée. Les vrais fichiers de l'utilisateur passés en argument ne sont désignés que par un numéro. Les `.exe`/`.obj` compilés sont exclus de Git.

## Livraison avec l'application

- Les deux specs PyInstaller (`MosaicView_ONE_DIR.spec`, `MosaicView_ONE_FILE.spec`) embarquent `thumbnail_provider/bin/MosaicViewThumbnails.dll` (et la licence de miniz) dans `datas`, au même chemin relatif ; `MosaicViewThumbnails.dll` figure dans tous les `upx_exclude` (une DLL compressée par UPX ne doit pas être chargée par Windows).
- `explorer_thumbnails._shipped_files()` les retrouve par `resource_path` (`SHIPPED_DLL`, `SHIPPED_SEVENZIP` = `7zip/7z.dll`, la même 7z.dll que le reste de l'application).

## Installation (`explorer_thumbnails.py`)

L'Explorateur ne charge **jamais** la DLL depuis le dossier de l'application (temporaire en onefile, déplaçable en onedir, modifiable par l'utilisateur, alors que la déclaration vaut pour toute la machine). `install()` copie la DLL et 7z.dll dans `install_dir()` = `<Program Files>\MosaicView\Thumbnails` (dossier Program Files 64 bits demandé à Windows par `SHGetKnownFolderPath`, jamais lu dans une variable d'environnement), que seul un administrateur peut modifier, et c'est cette copie qui est déclarée.

- **`install()`** : copie les deux fichiers (`_put_file`), puis écrit dans HKLM (vue 64 bits, `KEY_WOW64_64KEY`) :
  - `SOFTWARE\Classes\CLSID\{CLSID}` : nom du fournisseur et `SevenZipDll` (chemin de la 7z.dll installée) ;
  - `…\InprocServer32` : chemin de la DLL installée, `ThreadingModel = Apartment` ;
  - pour chaque extension de `EXTENSIONS` : `SOFTWARE\Classes\<ext>\ShellEx\{e357fccd-…}` = notre CLSID. Un autre fournisseur déjà déclaré pour l'extension est gardé dans `…\{CLSID}\PreviousHandlers` pour être rétabli à la désactivation.
  - puis `SHChangeNotify(SHCNE_ASSOCCHANGED)`, pour que l'Explorateur relise les déclarations sans redémarrage.
- **`uninstall()`** : rétablit le fournisseur remplacé s'il existe encore, sinon supprime la clé de l'extension (seulement si c'est la nôtre), supprime la clé du fournisseur, puis les fichiers et le dossier (et `Program Files\MosaicView` s'il est vide ; un dossier qui contient autre chose reste).
- **`status()`** : `OFF` (pas déclaré), `ON` (déclaré, complet, à `install_dir()`, fichiers identiques octet par octet à ceux livrés), `OUTDATED` (tout autre cas : une nouvelle version de MosaicView qui livre une autre DLL ou une autre 7z.dll rend l'état `OUTDATED`). Se lit sans droits particuliers.
- **Fichier encore chargé** : une DLL chargée par `dllhost.exe` ne peut être ni écrasée ni supprimée, mais peut être renommée. `_put_file` copie la nouvelle version en `.new`, renomme l'ancienne en `.old` (`_set_aside`), met la nouvelle en place puis supprime l'ancienne, ou la marque pour suppression au prochain redémarrage (`MoveFileExW` + `MOVEFILE_DELAY_UNTIL_REBOOT`). `_discard` (désactivation) fait de même. **Piège** : une suppression différée vise un nom ; posée sur le nom installé, elle supprimerait au redémarrage le fichier d'une réactivation faite entre-temps — d'où le renommage en `.old` avant. Les restes `.old`/`.new` sont nettoyés au passage suivant (`_remove_leftovers`). Ces fonctions rendent `False` quand un fichier ne disparaîtra qu'au redémarrage : le message de résultat le dit.

## Relance en administrateur

`install()` et `uninstall()` écrivent dans HKLM et Program Files : elles ne s'exécutent jamais dans l'application, mais dans **MosaicView relancé en administrateur**.

- `_ElevatedRun.start` (`explorer_thumbnails_qt.py`) : `ShellExecuteExW` avec le verbe `runas`, `SEE_MASK_NOCLOSEPROCESS | SEE_MASK_FLAG_NO_UI`, fenêtre cachée. Ligne de commande (`_command_line`) : `MosaicView.exe --explorer-thumbnails install|uninstall "<fichier de résultat>"` ; en mode développement, `python.exe "<MosaicView.py>" …`, lancé depuis le dossier du script. Fichier de résultat créé par `tempfile.mkstemp`.
- Refus de l'autorisation de Windows (`ERROR_CANCELLED`, 1223) : rien n'est modifié, rien n'est affiché. Autre échec du lancement : `ErrorDialog` (`dialogs.explorer_thumbnails.failed`).
- `MosaicView.py`, bloc `__main__`, juste après `freeze_support()` et avant `main()` : si `sys.argv[1] == COMMAND_ARG`, appelle `run_elevated_command(sys.argv[2:])` et quitte avec son code, sans aucune interface. En mode développement, `os.chdir` vers le dossier du script : Windows ne garde pas toujours le dossier courant d'un process administrateur, et `resource_path` y lit les fichiers livrés.
- `run_elevated_command` écrit dans le fichier de résultat un JSON : `ok`, `done` (`False` : redémarrage nécessaire pour finir), `error` (texte brut de l'exception), `unexpected` (défaut du programme, pas une `OSError`), `trace`.
- L'application attend la fin du process sans se bloquer : `QTimer` toutes les 250 ms (`_POLL_MS`), `WaitForSingleObject(h, 0)`, puis `GetExitCodeProcess`, lecture et suppression du fichier de résultat, fenêtre de résultat (`_show_result`).
- **Piège — journal des erreurs** : un utilisateur standard qui saisit le mot de passe d'un administrateur fait tourner le process administrateur **sous un autre compte**, qui ne peut pas écrire dans le journal des erreurs de l'utilisateur (`%APPDATA%` d'un autre profil). Le process ne journalise donc rien lui-même : il renvoie la pile dans `trace`, et l'application l'écrit par `error_log.log_handled_trace(trace, title, message)` quand `unexpected` est vrai (skill `config-storage`).

## Menu Système et proposition au démarrage (`explorer_thumbnails_qt.py`)

- **Entrées du menu** (`menu_entries`, selon `status()`) : `OFF` → « Activer les vignettes dans l'Explorateur » (`install`) ; `ON` → « Désactiver… » (`uninstall`) ; `OUTDATED` → « Mettre à jour… » (`install`) puis « Désactiver… ». Construites dans `menubar_qt._populate_system_menu` à partir des callbacks `get_explorer_thumbnail_entries`, `get_explorer_thumbnails_running`, `run_explorer_thumbnails` (`menubar_callbacks_qt.py`), grisées pendant une commande en cours, suivies d'un séparateur (skill `menu-bar`). **Piège** : PySide passe `checked` au slot de `triggered` ; la lambda de chaque entrée l'absorbe (`lambda checked=False, a=action: …`), sinon l'action reçue serait `False`.
- **Une seule commande à la fois pour toute l'application** (`_running`, `is_running()`) : les vignettes valent pour l'ordinateur, pas pour un panneau. Ces commandes ne touchent pas au document : `run_explorer_thumbnails` figure dans `FREE_WHILE_BUSY` (`tests/test_operation_running.py`) et `FREE_IN_SUBFOLDER` (`tests/test_subfolder_lock.py`), sous le motif « réglage de l'ordinateur, hors document » ; les deux `get_*` comme lectures d'état.
- **Fenêtres de résultat** sur le panneau d'origine, ou le panneau actif s'il a été fermé pendant l'attente (`_live_panel`, `shiboken6.isValid`). Succès : `InfoDialog` avec `installed` (état précédent `OFF`), `updated` ou `uninstalled`, suivi de `restart_update` ou `restart_uninstall` si un fichier ne disparaîtra qu'au redémarrage. Échec : `ErrorDialog` avec `failed` (texte brut de l'exception, ou `exit_code` si le résultat est illisible). Clés sous `dialogs.explorer_thumbnails` ; titre `dialogs.explorer_thumbnails.title`.
- **Proposition au démarrage** : `MosaicView.main()` appelle `offer_update_on_startup(win)` juste après `check_for_updates_on_startup(win)` (garde-fou `tests/test_thumbnails_startup_offer.py` : sans cet appel, rien n'est jamais proposé, sans aucun message). 3 s plus tard (`_OFFER_DELAY_MS`), si `status() == OUTDATED` et que la proposition n'a pas déjà été faite pour cette version (clé de configuration `explorer_thumbnails_offered` = `__version__`, skill `config-storage`), elle ouvre un `ConfirmDialog` (`update_offer`, boutons `buttons.install` / `buttons.not_now` : paramètres `ok_key` et `cancel_key` de `ConfirmDialog`) ; « Installer » lance `run_command(…, "install")`. Rien n'est proposé à qui n'a jamais activé les vignettes (`OFF`).

## Textes

Clés `menu.explorer_thumbnails_on` / `_off` / `_update`, `dialogs.explorer_thumbnails.*`, `buttons.install`, `buttons.not_now`, et la section du mode d'emploi `help.explorer_thumbnails` / `help.explorer_thumbnails_content` (après la section NFO, skill `user-guide`). Le mode d'emploi cite le dossier `C:\Program Files\MosaicView\Thumbnails`, `MosaicViewThumbnails.dll`, `7z.dll` et `AES-256` : ces termes sont dans `PRESERVE_RE` des scripts pIqaD et tengwar et dans `ALLOWED` des contrôleurs des langues fictives (skill `add-translation`), pour rester en latin. Si le texte cite un autre nom de fichier, l'y ajouter aussi.

## Comment modifier

- **Ajouter une extension** : `EXTENSIONS` (`explorer_thumbnails.py`), et la lecture du format dans la DLL (`archive_cover.cpp`) si elle est nouvelle, puis recompiler. Une extension ajoutée rend l'état `OUTDATED` chez ceux qui ont activé les vignettes (déclaration incomplète) : la mise à jour leur est proposée.
- **Changer ce que montre la vignette** : sources de `src/`, en gardant la règle « même page que MosaicView », puis recompiler (section « Recompiler »).
- **Changer le dossier d'installation ou les clés du registre** : `install_dir()`, `install()`, `uninstall()` et `status()` ensemble ; prévoir le retrait de l'ancien emplacement chez ceux qui l'ont déjà, et mettre à jour le mode d'emploi, qui cite le dossier.
- **Nouvelle action administrateur** : ajouter son nom dans `run_elevated_command` (seules `install` et `uninstall` sont acceptées, tout autre argument rend le code 2) et dans `menu_entries`.

## Références croisées

- `app-registration` — l'autre déclaration de MosaicView dans le registre (HKCU, « Ouvrir avec », sans droits administrateur).
- `archive-image-loading` — les règles de lecture que la DLL reproduit (`archive_names.py`, `archive_members.py`).
- `pdf-loading` — couverture d'un PDF dans MosaicView (`pdf_probe`), que la DLL imite avec le moteur PDF de Windows.
- `menu-bar` — entrées du menu Système.
- `config-storage` — journal des erreurs (`log_handled_trace`), clé `explorer_thumbnails_offered`.
- `window-title` — `ConfirmDialog`, `InfoDialog`, `ErrorDialog`.
- `user-guide` — section « Vignettes dans l'Explorateur ».
- `license-window` — licence de miniz.
- `check-embedded-versions` — version de 7-Zip, dont la 7z.dll est aussi copiée par l'installation des vignettes.
