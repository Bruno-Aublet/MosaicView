---
name: batch-processing
description: Traitements par lot, lots DjVu, vérification des extensions, conversion complète en CBZ, nettoyage, poids et dimensions des pages. Utiliser pour batch_dialogs_qt.py, batch_clean_qt.py, page_cleaning.py, batch_page_weight_qt.py, batch_page_size_qt.py, batch_claims.py, tout nouveau lot.
---

# Traitements par lot (batch) — MosaicView

Huit traitements qui parcourent un **dossier entier** (récursivement) et agissent sur chaque fichier trouvé, avec confirmation → progression → résumé, plus la **conversion complète en CBZ** (« Convertir les BD en CBZ »), qui enchaîne la vérification des extensions, les six conversions et la recompression (voir « Conversion complète en CBZ » dans « Spécificités par flux ») et les lots **« Redimensionner les pages des BD »** et **« Réduire le poids des pages des BD »**, qui n'en font pas partie (annexes `dimensions-pages.md` et `poids-pages.md`). Le lot **« Supprimer les tags dans toutes les BD d'un dossier »** n'en fait pas partie non plus : skill `page-tags`. Ces trois derniers lots forment un second groupe, **« Nettoyer et alléger les BD »** (annexe `nettoyage.md`). Deux points d'entrée : le menu **Fichier > Batch**, et le **drag & drop d'un dossier** sur l'application.

## Les fichiers

| Fichier | Rôle |
|---|---|
| `modules/qt/batch_clean_qt.py` | Lot « Nettoyer et alléger les BD » : réglages, boucle (héritée du lot des dimensions), journal, résumé. |
| `modules/qt/page_cleaning.py` | Sans Qt : tags, dimensions et poids d'une BD en une seule réécriture (`clean_cbz_pages`). |
| `modules/qt/batch_page_weight_qt.py` | Lot « Réduire le poids des pages des BD » : fenêtre de réglage, boucle, journal, résumé. |
| `modules/qt/page_weight.py` | Sans Qt : allège les pages d'une BD (`compress_cbz_pages`). |
| `modules/qt/batch_page_size_qt.py` | Lot « Redimensionner les pages des BD » : fenêtre de réglage, boucle, fenêtre de questions, journal, résumé. |
| `modules/qt/page_dimensions.py` | Sans Qt : réduit les dimensions des pages d'une BD (`resize_cbz_pages`). |
| `modules/qt/page_multiples.py`, `page_multiples_qt.py` | Pages multiples et questions sur les pages inhabituelles, communes à ce lot et à la fenêtre de redimensionnement (skill `page-resize`). |
| `modules/qt/batch_page_tags_qt.py` | Lot « Supprimer les tags dans toutes les BD d'un dossier » : confirmation, boucle, journal, résumé (skill `page-tags`). |
| `modules/qt/page_tag_removal.py` | Sans Qt : retire d'une BD les pages identiques à un tag enregistré (skill `page-tags`). |
| `modules/qt/batch_dialogs_qt.py` | Conversions CBR/CB7/CBT/DjVu/PDF/IMG → CBZ, et recompression ZIP en lot. Le plus gros fichier, très répétitif (flux de conversion de même structure). |
| `modules/qt/converted_cbz.py` | Sans Qt : « écrire, relire, supprimer » d'une conversion en CBZ, commun aux lots, à l'import de métadonnées, au panneau et à la Bibliothèque (voir « Écrire, relire, supprimer »). |
| `modules/qt/batch_metadata_dialog_qt.py` | Import de métadonnées ComicVine en lot (orchestre l'ouverture séquentielle de la fenêtre ComicVine pour chaque fichier). |
| `modules/qt/batch_drop_dialog_qt.py` | Fenêtre de choix du traitement (`BatchDropDialog`), affichée au dépôt de dossier(s) et par « Convertir les BD en CBZ » (menu ou icône) ou « Nettoyer et alléger les BD » (menu), après le choix du dossier ; les autres entrées du menu lancent directement leur traitement. |

Un huitième traitement (**Bibliothèque**) ne vit pas dans ces fichiers : il ouvre `LibraryWindow` avec un `NewDbDialog` pré-rempli — voir skill `library`.

## Où lire la suite

Le détail est dans des fichiers annexes de ce dossier. **Avant de modifier du code, lire en entier l'annexe du sujet concerné.**

| Annexe | À lire pour | Sections et passages cités ailleurs |
|---|---|---|
| `lancement.md` | Menu, dépôt d'un dossier, `BatchDropDialog`, `batch_callbacks` | « Les deux points d'entrée », « Le dict `batch_callbacks` » |
| `deroulement.md` | Déroulement d'un lot, annulation, fermeture, disque plein, textes du journal, deux lots à la fois | « Anatomie d'un flux de conversion », « Arrêt à la fermeture de l'application », « Textes du journal d'un lot », « Journal lisible dans le Bloc-notes », « Un seul lot à la fois sur les mêmes fichiers », « Registre anti-GC » |
| `ecriture-cbz.md` | Vrai format, écriture du CBZ, noms des pages, suppression de la source | « Détection du vrai format », « Écriture du CBZ de sortie », « Copie des pages CBR/CB7/CBT », « Écrire, relire, supprimer », « Suppression de la source — uniquement après une sortie complète », « Lignes des journaux », « Journal impossible à écrire », « Relecture du CBZ avant qu'il prenne son nom », « Noms uniques », « Collision de nom de sortie » |
| `flux.md` | Particularités de chaque lot (dont le lot DjVu, sans skill dédié) | « Spécificités par flux » |
| `chaines.md` | Vérification des extensions, conversion complète, lots lancés par la Bibliothèque, résumé unique | « Vérification des extensions », « Conversion complète en CBZ », « Convertir les BD en CBZ », « Lots lancés sur une liste de fichiers par la Bibliothèque » |
| `poids-pages.md` | Lot du poids maximum par page | « Réduire le poids des pages des BD » |
| `dimensions-pages.md` | Lot des dimensions des pages, questions à la fin du lot | « Redimensionner les pages des BD » |
| `nettoyage.md` | Groupe tags, dimensions et poids en une seule réécriture ; BD citées ou seulement comptées dans les journaux | « Nettoyer et alléger les BD » |

« Plus haut », « plus bas », « ci-dessus » ou « ci-dessous » peuvent désigner un passage d'un autre de ces fichiers : le retrouver par ce tableau. Une nouvelle information va dans l'annexe de son sujet, pas ici.

## Comment ajouter un nouveau flux de conversion batch (ex. XYZ→CBZ)

1. Dans `batch_dialogs_qt.py`, copier intégralement la structure du flux le plus proche (CBT est le plus simple, pas de dépendance externe) :
   - `_XyzSummaryDialog` (classe résumé — copier `_CbtSummaryDialog`, adapter les clés de traduction `dialogs.batch_xyz.*` et les compteurs de renommage pertinents).
   - `batch_convert_xyz_to_cbz(parent, callbacks, directory=None)` — scan + garde "aucun fichier".
   - `batch_convert_xyz_to_cbz_confirm(parent, files, directory, callbacks, directories=None)` — `_refuse_if_batch_running` + `_ConfirmDialog` + branchement vers `_run_xyz_conversion`.
   - `_run_xyz_conversion(...)` — `_start_batch_claims` (retour si `None`) + `_ProgressDialog` + `_ThreadSignals` + `_register_batch`/`_unregister_batch` + thread lancé par `_start_batch_thread(do_conversion, parent, claims, prog, signals)` (jamais `threading.Thread` directement — sinon ni confirmation ni arrêt propre à la fermeture de l'application, ni annulation, ni fin du lot) + dans la boucle, `signals.update_filename.emit(_name_and_size(chemin))`, `claims.release_all()` puis `_claim_file` pour chaque fichier et `claims.reserve(free_name_candidates(...))` pour chaque nom à créer + écriture CBZ via `_interruptible_zip_writer` (jamais `zipfile.ZipFile(..., 'w')` directement — voir « Arrêt à la fermeture de l'application »), `_IncompleteCbz` levée dans le `with` si des pages manquent + suppression de la source par `converted_cbz.delete_source(cbz, chemin, permanent=is_permanent)` après le `with` (jamais `os.remove`/`send_to_trash` directs : garde-fou `tests/test_check_atomic_file_writes.py`) + log + résumé.
2. Ajouter toutes les clés de traduction `dialogs.batch_xyz.*` dans **toutes** les langues (`locales/*.json`) — voir skill `add-translation`. Clés minimales à couvrir (calquer sur `batch_cbt`) : `select_directory_title`, `no_xyz_title`/`no_xyz_message`, `confirm_title`/`confirm_message`, `checkbox_permanent_delete`, `start_button`, `converting_title`, `converting_progress`, `page_progress` (si barre de pages), `complete_title`, `complete_message`/`complete_message_errors`, `errors_count`.
3. Dans `panel_widget.py` : ajouter `_get_batch_callbacks()`-compatible méthode `_batch_convert_xyz_to_cbz(self)` sur le modèle de `_batch_convert_cbt_to_cbz`.
4. Dans `menubar_callbacks_qt.py` : ajouter l'entrée dans le dict de callbacks (`"batch_convert_xyz_to_cbz": mw._batch_convert_xyz_to_cbz`).
5. Dans `menubar_qt.py` : ajouter `_add_action(batch_menu, _("menu.batch_xyz_to_cbz"), callbacks.get("batch_convert_xyz_to_cbz"))` près des 5 autres (sous-menu `batch_menu` de `_populate_file_menu`).
6. Dans `batch_drop_dialog_qt.py` (`BatchDropDialog`) : une conversion vers CBZ que la conversion complète doit enchaîner s'ajoute à `STEPS` (type, clé `buttons.*` de son libellé : la case à cocher est créée et retraduite d'après cette liste), et à la chaîne : `_CONVERT_ALL_EXTENSIONS`/`CONVERT_ALL_KINDS`, `_convert_all_steps`, `_start_convert_all_step`, `_CONVERT_ALL_LABELS`, `_convert_all_details` (clé `dialogs.batch_all.detail_*`), avec le paramètre `own_log` et `_chained_lot_data` dans son `_run_*`. Un traitement des pages s'ajoute plutôt au groupe « Nettoyer et alléger les BD » (`nettoyage.md`, « Ajouter une étape »). Un traitement hors des groupes (comme l'import de métadonnées) est un bouton radio de plus, ajouté à `_btn_group`, à `_choices` et à `_retranslate()`.
7. Dans `drop_handler_qt.py` (`show_batch_choice`) : ajouter une fonction `_make_batch_xyz()` sur le modèle de `_make_batch_cbt` (scan récursif sur `dirs`, garde "aucun fichier", appel à `batch_convert_xyz_to_cbz_confirm(parent, files, dirs[0], batch_callbacks, directories=dirs)`), puis l'ajouter au dict `single` (traitement du groupe, clé = son type de `STEPS`) ou au dict `callbacks` (choix exclusif, clé `'batch_' + choix`).
8. Respecter les 9 règles UI Qt obligatoires du CLAUDE.md pour toute nouvelle fenêtre (`_XyzSummaryDialog` notamment) : non-modale, thème, langue à la volée, barre de titre dessinée par Qt (`FramedWindowMixin`, titre posé une fois par sa clé avec `set_window_title`, skill `window-title` — toutes les fenêtres des lots l'ont : confirmations, progression, résumés, choix du mode des images, dépôt d'un dossier, import des métadonnées en lot), centrage sur le panneau source.

## Ce qui est mis en commun, ce qui ne l'est pas

Les flux de conversion (CBR/CB7/CBT/DjVu/PDF/IMG) partagent une grande part de leur structure (confirm/progress/summary/thread/registre anti-GC), restée dupliquée : c'est un choix assumé du projet existant, pas un oubli. Deux parties sont mises en commun pour qu'elles ne puissent pas diverger : la boucle de copie des pages CBR/CB7/CBT/DjVu (`_copy_pages_to_cbz`, section "Écriture du CBZ de sortie"), qui détecte les pages en échec, et la séquence qui protège l'original (`converted_cbz.py`, section « Écrire, relire, supprimer »), commune aussi à l'import de métadonnées, au panneau et à la Bibliothèque. Ne pas lancer d'autre refactoring de factorisation sans demande explicite de l'utilisateur (règle CLAUDE.md : ne jamais modifier hors du périmètre demandé). Si une demande porte sur "corriger un bug dans le flux CBR", corriger uniquement CBR sauf instruction contraire, même si le même bug existe ailleurs — le signaler et attendre l'accord.

## Pièges connus

- **Boucles de lot testées par `tests/test_batch_loops.py`** : les fonctions `_run_*` des six lots et de la recompression (le lot PDF avec un moteur PDF scripté ; le cas d'un process PDF mort est en plus exécuté par `tests/test_error_reporting.py`) et leurs aides sont extraites par `tests/ast_loader.py`, qui refuse toute dépendance absente de l'espace de noms (le test échoue en la nommant). Une nouvelle dépendance d'une boucle (fonction importée en tête de `batch_dialogs_qt.py`, nouvelle aide du module) s'ajoute à `LOOPS`/`HELPERS` ou à l'espace de noms de la fixture `batch`. Les fenêtres, signaux et lecteurs RAR/7z y sont remplacés ; `modules.qt.archive_loader` est remplacé par un module contenant ses vraies fonctions de lecture et de taille (tout nom importé localement d'`archive_loader` par une boucle doit y figurer).
- **Test extrait par AST : déclarer chaque nouvelle dépendance** : `tests/test_batch_copy_pages.py` n'importe pas `batch_dialogs_qt.py` (qui importe Qt) ; il en extrait par `tests/ast_loader.load` une liste nommée de définitions (`_copy_pages_to_cbz`, `_normalized_page_bytes`, `_log_incomplete_cbz`…), exécutées avec les dépendances qu'il fournit (`os`, `io`, `gc`, `Image`, la fausse traduction `_fake_translate` pour `_`, `exception_text`). Une nouvelle dépendance de ces fonctions fait échouer le test en la nommant, avant toute exécution : l'ajouter à la liste extraite (fonction ou constante du module) ou aux dépendances fournies.
- **Supprimer la source alors que le CBZ est incomplet** : une page ignorée par un `except Exception: continue`, un `break` sur timeout, ou une source supprimée avant la fermeture du ZIP laissent un CBZ incomplet (voire vide) à la place de l'original, parfois supprimé définitivement. Voir "Suppression de la source — uniquement après une sortie complète". Garde : `tests/test_check_no_swallowed_loop_errors.py` (scan AST de `modules/qt/` et `MosaicView.py`) échoue sur tout nouvel `except Exception: continue` dans une boucle ; un cas réellement sans conséquence se déclare dans sa liste `ALLOWED`, avec la raison.
- **Callback manquant dans `_get_batch_callbacks()`** : un nouveau flux qui a besoin d'une info non présente dans le dict actuel doit l'y ajouter en un seul endroit (`PanelWidget._get_batch_callbacks`) — ne jamais créer un chemin d'appel parallèle qui contourne cette fonction, sinon le menu et le drop divergent silencieusement.
- **Oublier `_register_batch`/`_unregister_batch`** : crash aléatoire et difficile à reproduire (le thread accède à un `QObject` déjà détruit par le GC). Toujours les deux, jamais l'un sans l'autre.
- **Écrire dans l'UI depuis le thread `do_conversion`** : toute mise à jour visuelle doit passer par `signals.update_*.emit(...)`, jamais un appel direct à une méthode de `_ProgressDialog` depuis le thread — violerait le threading Qt (widgets non thread-safe).
- **`directory` (singulier) vs `directories` (liste)** : le menu passe toujours `directories=None` (un seul dossier choisi par dialogue) ; le drop passe `directories=dirs` (plusieurs dossiers déposés). `_add_dir_links` dans les fenêtres de résumé gère les deux cas — ne pas supposer qu'un seul dossier est toujours affiché.
- **Le décodage PDF ne se fait pas dans le thread du lot** — le thread délègue à un process séparé avec un protocole de messages et n'écrit que le CBZ résultant. Chaque appelant (panneau, batch, import métadonnées) doit créer et détruire son propre process via `_spawn_pdf_process`/`_kill_pdf_process` — ne jamais réutiliser le process d'un autre appelant, sous peine de "pipe broken" si deux chargements PDF tournent en même temps (voir skill `pdf-loading`). Ne pas copier le pattern PDF pour un nouveau flux simple ; copier plutôt CBT.
- **`_BatchMetadataOrchestrator` garde une référence module-level** (`_active_orchestrators`) le temps du batch — même piège anti-GC que `_register_batch`, mécanisme séparé car ce flux n'utilise pas `_ThreadSignals`/`_ProgressDialog`.

## Références croisées

Les 8 traitements ont chacun leur skill dédié (la conversion complète, qui les enchaîne, est décrite ici, « Spécificités par flux »), à consulter pour le détail exact (lignes de code, pièges propres, sections "comment étendre") plutôt que de dupliquer ici :

- `batch-cbr-convert` / `batch-cb7-convert` / `batch-cbt-convert` — les 3 flux "archive classique" quasi identiques en structure (résumé/log à 5 compteurs de renommage : les trois autres formats d'archive, l'EPUB et le livre MOBI), qui ne diffèrent que par leur bibliothèque de lecture (`rarfile`/binaire `7z.exe`/`tarfile` stdlib). CBT est le modèle recommandé pour un nouveau flux simple.
- `batch-pdf-convert` — le flux le plus complexe, process séparé dédié au batch (voir skill `pdf-loading`), détection DPI intelligente, renumérotation auto, déverrouillage owner-password.
- `batch-img-convert` — seul flux avec un choix de mode préalable et une validation stricte par image (rejet ICO/multi-frame).
- `batch-recompress` — seul flux sans conversion de format ni suppression, fenêtre de confirmation dédiée (pas `_ConfirmDialog`).
- `batch-metadata-import` — seul flux interactif (pas de traitement silencieux), orchestrateur piloté par événements plutôt qu'une boucle synchrone, state allégé par fichier.
- `page-tags` — lot « Supprimer les tags dans toutes les BD d'un dossier », hors de ces 8 traitements et de la conversion complète : tags enregistrés, comparaison, règles propres au lot.
- `batch-library-create` — le plus atypique des 8, aucune des briques communes (scan/confirm/progress/résumé), accessible uniquement par drop.
- `pdf-loading` — architecture des process PDF dédiés (un par chargement, jamais partagé), utilisée par le flux PDF→CBZ ci-dessus et par `batch-metadata-import` pour écrire un CBZ à partir d'un PDF.
- `zip-compression` — réglage de compression utilisé par 6 des 8 flux (tous sauf IMG et Bibliothèque).
- `temp-files` — emplacement des logs d'erreurs/renommages écrits par la plupart des flux.
- `library` — `LibraryWindow`/`NewDbDialog`, réutilisées telles quelles par `batch-library-create`.
