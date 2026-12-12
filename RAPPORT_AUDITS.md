# Rapports d'audit — MosaicView

Ce fichier regroupe les rapports des audits de code successifs de MosaicView. Chaque audit a sa propre section, ajoutée à la suite des précédentes ; les constatations d'un audit ne sont jamais réécrites après coup — un problème corrigé reste décrit tel qu'il avait été constaté, suivi de sa correction.

Il est conçu pour être lu sans accès aux conversations dans lesquelles les audits ont été menés, notamment pour établir une synthèse de plusieurs audits.

**Conventions communes à tous les audits**

- **Priorités** : P0 perte ou corruption de données · P1 état interne incohérent ou mauvais contexte · P2 comportement incorrect sans perte de données · P3 robustesse, ressources, nettoyage · P4 maintenabilité.
- **Certitude** : *Confirmed* (démontré par le code, et le plus souvent reproduit) · *Very likely* (mécanisme établi, reproduction non tentée) · *Possible* (scénario plausible, conditions rares ou non vérifiées).
- **Emplacements** : fichier + symbole (`module.py` → `Classe.méthode`, fonction). Pas de numéros de ligne : ils se décalent à chaque modification.
- **Statut** : *Corrigé* (correction appliquée, testée par l'utilisateur dans l'application, et couverte par un test automatique quand le code peut s'exécuter sans Qt) · *Non corrigé* (avec la raison).

## Sommaire

1. [Audit 1 — Interactions entre systèmes (version 1.8.7)](#audit-1--interactions-entre-systèmes-version-187)
2. [Audit 2 — Opérations destructives et conservation des données (version 1.8.8)](#audit-2--opérations-destructives-et-conservation-des-données-version-188)
3. [Audit 3 — Machines à états et transitions impossibles (version 1.8.8)](#audit-3--machines-à-états-et-transitions-impossibles-version-188)
4. [Audit 4 — Asynchronisme, concurrence et opérations en arrière-plan (version 1.8.8)](#audit-4--asynchronisme-concurrence-et-opérations-en-arrière-plan-version-188)
5. [Audit 5 — Préservation des formats et des données lors des conversions (version 1.8.8)](#audit-5--préservation-des-formats-et-des-données-lors-des-conversions-version-188)
6. [Audit 6 — Sécurité, fichiers malformés et entrées hostiles (version 1.8.9)](#audit-6--sécurité-fichiers-malformés-et-entrées-hostiles-version-189)
7. [Audit 7 — Gestion des erreurs, des annulations et des retours utilisateur (version 1.8.11)](#audit-7--gestion-des-erreurs-des-annulations-et-des-retours-utilisateur-version-1811)
8. [Audit 8 — Fuites mémoire et cycle de vie des fenêtres (version 1.9.0)](#audit-8--fuites-mémoire-et-cycle-de-vie-des-fenêtres-version-190)
9. [Audit 9 — Journal des erreurs : couverture, robustesse, confidentialité et exploitabilité (version 1.9.1)](#audit-9--journal-des-erreurs--couverture-robustesse-confidentialité-et-exploitabilité-version-191)
10. [Audit 10 — Qualité, pertinence et couverture réelle de la suite de tests (version 1.9.1)](#audit-10--qualité-pertinence-et-couverture-réelle-de-la-suite-de-tests-version-191)
11. [Audit 11 — Sécurité globale : dépendances, processus externes, réseau, secrets, distribution (version 1.10.0)](#audit-11--sécurité-globale--dépendances-processus-externes-réseau-secrets-distribution-version-1100)
12. [Consolidation des tests — lacunes restantes des audits 4 à 11 (version 1.10.0)](#consolidation-des-tests--lacunes-restantes-des-audits-4-à-11-version-1100)
13. [Audit 12 — Fuzzing ciblé : noms, fichiers malformés, PDF, ComicInfo.xml, enchaînements (version 1.10.0)](#audit-12--fuzzing-ciblé--noms-fichiers-malformés-pdf-comicinfoxml-enchaînements-version-1100)
14. [Audit 13 — Invariants fonctionnels (version 1.10.1)](#audit-13--invariants-fonctionnels-version-1101)
15. [Audit 14 — Fonctionnalités non examinées (version 1.10.1)](#audit-14--fonctionnalités-non-examinées-version-1101)
16. [Audit 14 (suite) — Fonctionnalité 11 : chargement PDF (version 1.10.1)](#audit-14-suite--fonctionnalité-11--chargement-pdf-version-1101)
17. [Audit 14 (suite) — Fonctionnalité 12 : GIF animé (version 1.10.1)](#audit-14-suite--fonctionnalité-12--gif-animé-version-1101)
18. [Audit 14 (suite) — Fonctionnalité 13 : créateur d'icône (version 1.10.1)](#audit-14-suite--fonctionnalité-13--créateur-dicône-version-1101)
19. [Audit 14 (suite) — Fonctionnalité 14 : export vers un dossier et vignettes (version 1.10.1)](#audit-14-suite--fonctionnalité-14--export-vers-un-dossier-et-vignettes-version-1101)
20. [Audit 14 (suite) — Fonctionnalité 15 : éditeur de fichier NFO (version 1.10.1)](#audit-14-suite--fonctionnalité-15--éditeur-de-fichier-nfo-version-1101)
21. [Audit 14 (suite) — Fonctionnalité 16 : ajout d'un PDF à un comic ouvert (version 1.10.2)](#audit-14-suite--fonctionnalité-16--ajout-dun-pdf-à-un-comic-ouvert-version-1102)
22. [Audit 15 — Vignettes de BD dans l'Explorateur : DLL et installation (version 1.11.4)](#audit-15--vignettes-de-bd-dans-lexplorateur--dll-et-installation-version-1114)
23. [Audit 16 — Documents DjVu (version 1.11.4)](#audit-16--documents-djvu-version-1114)
24. [Audit 17 — Livres MOBI et AZW3 (version 1.11.4)](#audit-17--livres-mobi-et-azw3-version-1114)

---

# Audit 1 — Interactions entre systèmes (version 1.8.7)

- **Période** : octobre 2026 (audit, puis corrections publiées dans la version 1.8.8).
- **Objet** : rechercher les bugs qui apparaissent quand plusieurs systèmes, fiables pris isolément, sont utilisés ensemble — sauvegarde, conversions, traitements par lot, fermeture, annulation, opérations en arrière-plan, double panneau (split view), Bibliothèque, macros, PDF, images animées, modes d'image.
- **Méthode** : lecture du code réel (`MosaicView.py`, `modules/qt/`), des skills de `.claude/skills/` et de `CLAUDE.md` (pour distinguer un comportement voulu d'un bug), des tests de `tests/` ; suivi des flux d'exécution aux points de jonction entre systèmes ; reproduction des échecs suspects avec Pillow quand c'était possible ; élimination des fausses pistes. Aucune modification de code avant présentation du rapport initial ; corrections ensuite, une par une, validées par l'utilisateur dans l'application.
- **Code de référence** : MosaicView 1.8.7, PySide6 (Qt), Pillow, PyMuPDF (process séparé pour le PDF), SQLite (Bibliothèque).

## Executive summary

| Priorité | Constats | Certitude | Statut |
|---|---|---|---|
| **P0** — perte ou corruption de données | 7 | 7 Confirmed | 7 corrigés |
| **P1** — état ou contexte incohérent | 8 | 5 Confirmed, 2 Very likely, 1 Possible | 8 corrigés |
| **P2** — comportement incorrect | 8 | 3 Confirmed, 1 Very likely, 4 Possible | 8 corrigés (dont un par la correction d'un P1) |
| **P3** — robustesse et ressources | 4 | 1 Confirmed, 3 Possible | 4 corrigés |
| **P4** — maintenabilité | 4 | — | 2 traités, 2 ouverts |
| **Constats ajoutés pendant les corrections** | 6 | Confirmed | 6 corrigés |

Une douzaine de fausses pistes ont été examinées et écartées (voir [Fausses pistes écartées](#fausses-pistes-écartées)).

**Principales zones à risque identifiées**

1. **Les sauvegardes dont la fin est différée** (`apply_new_names`, `create_cbz_from_images`) : le document était déclaré sauvegardé à la fermeture de la fenêtre de confirmation, pas au moment de l'écriture — des modifications faites entre-temps étaient marquées sauvegardées, puis perdues.
2. **Le PDF** : une page qui ne se rendait pas était ignorée en silence, partout (ouverture, fusion, lot PDF→CBZ, import de métadonnées en lot) — avec suppression du PDF source dans les lots.
3. **L'import de métadonnées en lot** sur des fichiers non-CBZ : écrasement d'un CBZ existant, perte de pages TIFF/JFIF et de fichiers annexes avant suppression de l'original, échecs d'écriture comptés comme réussis.
4. **Les listes et index figés** : `state.all_entries` (copie prise au chargement), indices de page capturés à l'ouverture d'une fenêtre non modale puis réutilisés à sa validation.
5. **L'absence de coordination entre écrivains d'un même fichier** : deux panneaux ouverts sur le même fichier, Bibliothèque, lots.
6. **L'absence d'exclusion** entre une opération en arrière-plan et Annuler/Refaire dans le même document.

**Cause commune la plus fréquente** : une erreur avalée en silence dans une boucle (`except Exception: continue` / `pass`), qui fait disparaître une page sans que personne le sache. Elle est à l'origine de P0-2, P0-5, P1-7 et des deux constats C-5 et C-6 ajoutés en cours de correction. Un test de garde l'interdit désormais (voir [P4-4](#p4-4--des-except-exception-continue-dans-des-boucles)).

**Solidité constatée** : l'isolation des deux panneaux (state explicite par panneau, test AST anti-singleton), le remplacement atomique des CBZ (`replace_file_atomically`), la gestion des macros et les lots CBR/CB7/CBT étaient déjà robustes (voir [Zones sans problème trouvé](#interaction-areas-with-no-issues-found)).

### Causes communes

| Cause | Constats concernés |
|---|---|
| Erreur avalée en silence dans une boucle de pages ou de fichiers | P0-2, P0-5, P1-7, C-5, C-6 |
| Index, sélection ou image capturés à l'ouverture d'une fenêtre non modale, relus à sa validation | P1-3, P1-4, P2-1, P2-3 |
| Plusieurs implémentations de « réécrire un CBZ » aux garanties divergentes | P0-3, P0-6, P2-2 (→ P4-1) |
| Convention « sauvegarder l'état avant **et** après » non imposée | P1-2 (→ P4-2) |
| Liste figée `all_entries` sans règle de mise à jour | P0-4 (→ P4-3) |
| Aucune notion d'« opération en cours sur ce document » | P1-1, P2-3 |
| Fin d'opération différée qui ne vérifie pas que le contexte n'a pas changé | P0-1, P1-5, P1-6, P2-7 |
| `id()` Python utilisé comme identité durable | P2-5 |

---

## P0 — Data loss / corruption

### P0-1 · Des modifications faites pendant la confirmation « Enregistré » sont marquées sauvegardées, puis détruites par « Enregistrer et fermer »

- **Certitude** : Confirmed · **Gravité** : haute · **Statut** : Corrigé
- **Code** : `file_operations_qt.py` → `apply_new_names` (branches CBZ, CBR, PDF), `_finish_apply_new_names`, `create_cbz_from_images` ; `file_close_qt.py` → `close_file` (`_apply_and_close`, `_yes`).
- **Constat** : après l'écriture du CBZ, une fenêtre de confirmation **non modale** (`InfoDialogClickablePath`) s'affiche ; la fin de la sauvegarde n'est exécutée qu'à sa fermeture. Pendant ce temps, l'utilisateur peut continuer à modifier le document. À la fermeture de la confirmation, `_finish_apply_new_names` force `state.modified = False` et appelle `mark_history_saved`, sans vérifier que le document est encore celui qui a été écrit.
- **Scénario** : CBZ modifié → croix de l'onglet → « Enregistrer et fermer » → le CBZ est écrit, la confirmation s'affiche → sans la fermer, l'utilisateur supprime une page, pivote une image → il clique OK.
- **Comportement constaté** : le document est marqué non modifié, puis `_on_complete` appelle `_force` : il est fermé **sans confirmation** ; les modifications de l'étape 3 sont perdues. Sans fermeture, même effet différé : `modified = False` alors que le disque ne contient pas ces modifications, et la fermeture suivante ne demande rien. Le chemin `create_cbz_from_images` ne vérifiait que `doc_generation` (document remplacé), pas une modification du même document.
- **Attendu** : ne déclarer sauvegardé (et ne fermer) que si le document est resté identique à ce qui a été écrit. `save_as_cbz` le faisait déjà, en comparant le sommet de l'historique (`history_top`) avant et après l'écriture.
- **Correction** : `undo_redo.py` → `content_snapshot(state)` capture le contenu au moment de l'écriture (références, sans copie des bytes) ; `content_unchanged(state, snapshot)` le compare au contenu courant (mêmes entrées, mêmes noms, mêmes bytes). `_finish_apply_new_names` et la fin de `create_cbz_from_images` ne marquent le document sauvegardé, et ne rendent `True` à la fermeture, que si `doc_generation` est inchangé **et** `content_unchanged`. Sinon `on_complete(False)` : le document reste ouvert et modifié.
- **Tests** : `tests/test_undo_redo_keys.py` (`content_snapshot`/`content_unchanged` : suppression, remplacement de bytes, renommage, page remplacée par une copie identique). Le flux complet (fenêtre de confirmation) dépend de Qt : test manuel.
- **Interactions** : sauvegarde × fenêtres non modales (règle UI n° 4 de `CLAUDE.md`) × fermeture × historique.

### P0-2 · Une page PDF qui ne se rend pas est ignorée en silence, puis le PDF source est supprimé

- **Certitude** : Confirmed · **Gravité** : haute · **Statut** : Corrigé
- **Code** : `pdf_loading_qt.py` → process PDF `_pdf_persistent_process` (fonctions `_convert`, `_convert_merge`, branche `batch_convert`), `PdfLoadWorker`, `PdfMergeWorker`, `PdfLoader._on_finished`, `import_and_merge_pdf` ; `batch_dialogs_qt.py` → `_run_pdf_conversion` ; `batch_metadata_dialog_qt.py` → `_save_state_for_file` (manifeste PDF).
- **Constat** : dans le process PDF, chaque boucle de rendu de page était protégée par `except Exception: continue`. Une page corrompue, ou qui provoquait une `MemoryError` au rendu (jusqu'à 2400 dpi), était sautée sans aucun message, puis `'done'` était envoyé comme si tout s'était bien passé.
- **Scénario** : un PDF partiellement corrompu passe dans la conversion PDF→CBZ par lot.
- **Comportement constaté** : le CBZ produit a N−1 pages, il est compté comme converti, et **le PDF source est supprimé**. Même cause ailleurs : import de métadonnées en lot sur un PDF (même suppression de la source) ; ouverture d'un PDF dans un panneau (document incomplet sans avertissement, et « Appliquer et créer un CBZ » propose ensuite de supprimer le PDF).
- **Contraste** : les lots CBR/CB7/CBT géraient déjà ce cas (`_copy_pages_to_cbz` renvoie les pages en échec, `_discard_incomplete_cbz` conserve la source).
- **Correction** :
  - le process envoie `('page_error', page_num, message)` (`_send_page_error`) pour chaque page non rendue, puis continue ;
  - `PdfLoadWorker`/`PdfMergeWorker` accumulent ces messages bruts dans `page_errors` ; `PdfLoader._on_finished` et `import_and_merge_pdf` les affichent dans la fenêtre « Fichiers ignorés » (`_warn_pdf_pages_ignored`, texte recalculé à chaque changement de langue) ;
  - le lot PDF compte les pages écrites (`pages_written`) et les échecs (`page_failures`) : si `pages_written != total_pages` ou s'il y a un échec, le CBZ est supprimé, le PDF conservé, et l'erreur consignée au journal ;
  - l'import de métadonnées en lot lève une exception sur `page_error` (CBZ abandonné, PDF conservé).
- **Tests** : non automatisables en l'état (la boucle du lot PDF est une fonction imbriquée de `_run_pdf_conversion`, le process est un sous-processus PyMuPDF) ; test manuel. **Test manquant** : un faux process qui saute une page, pour vérifier que le PDF est conservé (nécessite d'extraire la boucle de `_run_pdf_conversion`).
- **Interactions** : PDF × lot × suppression de la source × import de métadonnées × ouverture/fusion.

### P0-3 · L'import de métadonnées en lot (fichiers non-CBZ) écrase un CBZ existant et perd des pages

- **Certitude** : Confirmed · **Gravité** : haute · **Statut** : Corrigé
- **Code** : `batch_metadata_dialog_qt.py` → `_BatchMetadataOrchestrator._load_state_for_file`, `_save_state_for_file`.
- **Constat** : trois défauts indépendants.
  - **a. Écrasement** : la cible d'un CBR/CB7/CBT/PDF converti était `X.cbz`, sans test d'existence, puis `os.replace`. Dans un dossier contenant `X.cbr` **et** `X.cbz`, `X.cbr` est traité en premier (tri naturel) : le `X.cbz` existant est écrasé définitivement (sans corbeille), puis `X.cbr` est supprimé. Les autres chemins de conversion évitaient ce cas (suffixe « (1) » dans les lots, refus dans la Bibliothèque).
  - **b. Liste blanche d'extensions** : les branches CBR/CBT/CB7 ne recopiaient que `.jpg .jpeg .png .gif .webp .bmp .avif`. Les pages `.tif/.tiff/.jfif` et les fichiers annexes (`.nfo`, `.txt`) étaient perdus — puis l'original était supprimé.
  - **c. PDF** : même problème que P0-2.
  - Défaut associé : le manifeste CB7 n'était posé qu'à l'intérieur d'un `if`, ce qui pouvait laisser un CB7 sans manifeste.
- **Correction** : cible libre `X (n).cbz` si `X.cbz` existe ; recopie de **tous** les fichiers de l'archive source (aucune liste blanche), sauf l'ancien `ComicInfo.xml` (`_is_comicinfo_name`, à la racine ou dans un dossier), remplacé par le nouveau ; manifeste CB7 posé hors du `if` ; `page_error` du PDF → exception.
- **Tests** : `tests/test_batch_metadata_save.py` (CBZ : tous les fichiers recopiés, ComicInfo remplacé, pas de doublon ; CBT : pages TIFF/JFIF et `.nfo` conservées, ancien ComicInfo de sous-dossier exclu, original supprimé seulement après succès ; échec de lecture : original intact).
- **Interactions** : lot de métadonnées × conversion de format × suppression de la source × fichiers existants.

### P0-4 · « Aplatir les répertoires » reconstruit le document depuis une liste figée au chargement

- **Certitude** : Confirmed · **Gravité** : haute · **Statut** : Corrigé
- **Code** : `flatten_directories_qt.py` → `flatten_directories` ; `state.py` → `AppState.all_entries`.
- **Constat** : l'aplatissement partait de `state.all_entries` quand elle était non vide. Cette liste n'était réaffectée qu'au chargement, à la fusion, à l'aplatissement et à l'undo — ni la suppression de pages, ni la découpe, la conversion, le collage, le dépôt entre panneaux ou la création GIF/ICO ne la mettaient à jour.
- **Scénario** : CBZ avec sous-dossiers → supprimer 3 pages, découper une page, convertir une page en WebP avec « supprimer les originaux » → Aplatir.
- **Comportement constaté** : les 3 pages supprimées et l'original converti **réapparaissent** ; les morceaux de découpe et la page convertie **disparaissent**. Récupérable par Annuler, mais invisible sur 200 pages ; perte réelle si l'utilisateur sauvegarde.
- **Correction** : aplatissement à partir de `state.images_data`, qui est toujours la liste complète du document (la navigation dans les sous-dossiers ne filtre que l'affichage). La liste `all_entries` a ensuite été supprimée entièrement (voir P4-3).
- **Tests** : test manuel (le module dépend de Qt). Garde indirecte : `all_entries` n'existe plus.
- **Interactions** : aplatissement × suppression × découpe × conversion × collage × double panneau × historique.

### P0-5 · Conversion de format : « Supprimer les originaux » retire aussi les pages qui n'ont pas pu être converties

- **Certitude** : Confirmed (échecs reproduits avec Pillow) · **Gravité** : haute · **Statut** : Corrigé
- **Code** : `conversion_dialogs_qt.py` → `_ConversionWorker.run`, `show_conversion_complete_dialog` (`_handle_action`), `perform_conversion` ; `image_ops.py` → `convert_image_data`.
- **Constat** : le worker ignorait l'erreur renvoyée par `convert_image_data` ; la fenêtre de fin retirait **tous** les `selected_entries`, convertis ou non.
- **Échecs réels vérifiés** : page de webtoon 800×17000 → WebP (`Image size exceeds WebP limit of 16383 pixels`) ; PNG gris 16 bits → JPEG (`cannot write mode I;16 as JPEG`).
- **Comportement constaté** : aucune erreur affichée, et « Supprimer les originaux » efface une page qui n'existe sous aucune autre forme.
- **Correction** :
  - le worker tient la liste des sources réellement converties (`converted_sources`) et des échecs (`failures`) ; « Supprimer les originaux » ne retire que les sources converties ;
  - une fenêtre « Conversion impossible » explique chaque échec, page par page : image trop grande pour le format (`FORMAT_MAX_SIZE` : WebP 16383, AVIF 32768, JPEG 65500, GIF 65535 pixels de largeur ou de hauteur), image illisible ou endommagée, mémoire insuffisante, erreur inattendue (`convert_image_data` renvoie `(None, {"kind": ...})`) ;
  - les vrais échecs de conversion ont été supprimés : `_to_writable_mode` ramène 16 bits (`I;16*`) → L, entiers 32 bits/flottants (`I`, `F`) → L par mise à l'échelle (et non écrêtage), CMYK/YCbCr/LAB/HSV → RGB, mode 1 → L avant GIF ; les très grandes pages en AVIF ne deviennent plus illisibles.
- **Tests** : `tests/test_image_frames_and_modes.py` (page trop haute pour WebP → `too_large` avec dimensions et limite ; image illisible → `unreadable` ; PNG 16 bits → JPEG converti ; modes 32 bits mis à l'échelle). La sélection des originaux à supprimer est dans une fenêtre Qt : test manuel.
- **Interactions** : conversion × suppression × modes d'image × formats.

### P0-6 · Aucune coordination entre écrivains d'un même fichier

- **Certitude** : Confirmed (absence de garde vérifiée dans le code) · **Gravité** : moyenne à haute · **Statut** : Corrigé (selon la décision de l'utilisateur)
- **Code** : `panel_widget.py` → `_load_files` ; `file_operations_qt.py` → `_write_apply_new_names`, `save_as_cbz` ; `library_window.py` → `_rewrite_comicinfo_in_cbz` ; `batch_metadata_dialog_qt.py` → `_save_state_for_file`.
- **Constat** : rien ne vérifiait qu'un fichier ouvert n'avait pas été réécrit ailleurs depuis son ouverture.
- **Scénarios** :
  - **a.** `X.cbz` ouvert dans les deux panneaux (cas prévu par le code des marque-pages). On sauvegarde A, puis B : les modifications de A sont écrasées sans avertissement.
  - **b.** `X.cbz` ouvert dans un panneau ; ses métadonnées sont éditées depuis la Bibliothèque (ou par un import ComicVine en lot sur le dossier) ; on sauvegarde le panneau : il réécrit son ancien `ComicInfo.xml`, et la base affiche des métadonnées qui ne sont plus dans le fichier.
- **Décision de l'utilisateur** : ouvrir un même fichier dans les deux panneaux est légitime ; **aucun avertissement à l'ouverture**. Protection retenue : vérifier au moment de l'écriture.
- **Correction** : `utils.py` → `file_signature(path)` = `(st_mtime_ns, st_size)` ; `state.disk_signature` est mémorisée au chargement (`ArchiveLoader._on_finished`, remise à `None` par `load()` et par `force_close_file`) et après chaque écriture de l'application (CBZ, conversions, Enregistrer sous, création de CBZ). Avant de réécrire le fichier du document, `_confirm_if_changed_on_disk` compare la signature : si le fichier a changé ailleurs, un `ConfirmYNDialog` non modal demande confirmation, réponse **Non** par défaut, avec garde `doc_generation` pour la réponse différée.
- **Tests** : test manuel (dialogue Qt). **Test manquant** : `_confirm_if_changed_on_disk` avec signature modifiée (nécessite d'extraire la décision du dialogue).
- **Interactions** : double panneau × sauvegarde × Bibliothèque × lots × programmes externes.

### P0-7 · L'export de plusieurs pages vers un dossier écrase les fichiers existants sans confirmation, et pas de façon atomique

- **Certitude** : Confirmed · **Gravité** : moyenne · **Statut** : Corrigé
- **Code** : `file_operations_qt.py` → `save_selection_to_folder` (branche multi-sélection).
- **Constat** : `open(file_path, "wb")` direct pour chaque page. Exporter `01.jpg … 20.jpg` vers un dossier qui contient déjà `01.jpg` (cas très courant) remplaçait les fichiers sans question ; un échec en cours d'écriture (disque plein) tronquait le fichier existant. En sélection simple, le dialogue natif demandait confirmation : comportement incohérent.
- **Correction** : liste des cibles figée à l'ouverture ; si des fichiers existent, une seule question pour tous (`ExistingFilesDialog`, deux boutons Remplacer/Annuler, **tout ou rien** — l'utilisateur a refusé un export partiel) ; écriture par `_write_file_safely` (temporaire du même dossier, `replace_file_atomically`). Ajout demandé par l'utilisateur : la fenêtre d'export s'ouvre dans le dernier dossier d'export utilisé (`last_export_dir`).
- **Tests** : `replace_file_atomically` est couvert par `tests/test_utils_atomic_write.py` et `tests/test_utils_replace_retry.py` ; la question à l'utilisateur est en Qt : test manuel.
- **Interactions** : export × fichiers existants × disque plein.

---

## P1 — State / context integrity

### P1-1 · Aucune exclusion entre une opération en arrière-plan et Annuler/Refaire dans le même document

- **Certitude** : Very likely · **Statut** : Corrigé
- **Code** : `image_transforms_qt.py` (rotation/miroir), `deskew_qt.py` (redressage automatique), `resize_dialog_qt.py` (redimensionnement), `conversion_dialogs_qt.py` (conversion) ; `undo_redo_qt.py` → `undo_action_qt`, `redo_action_qt` ; `state.py`.
- **Constat** : ces opérations protégeaient contre un **changement de document** (`doc_generation`), pas contre un Annuler ou une modification du **même** document. Le drapeau `state.converting` (« pour bloquer les événements pendant la conversion ») n'était lu nulle part.
- **Scénario** : rotation de 50 pages, Ctrl+Z pendant le traitement (réflexe naturel pour l'annuler).
- **Comportement possible** : l'Annuler défait l'action **précédente** ; le worker continue d'écrire dans des entrées restaurées ; son `save_state()` final tronque la branche Refaire. Résultat : action précédente perdue, pages à moitié pivotées.
- **Correction** : `AppState.running_operations` (`begin_operation(token)`, `end_operation(token)`, `operation_running()`), inscrite par les quatre opérations au démarrage et retirée sur tous leurs chemins de fin ; vidée par `force_close_file`. Tant qu'une opération tourne : `undo_action_qt`/`redo_action_qt` sont sans effet (Ctrl+Z/Ctrl+Y, menu Édition, colonne d'icônes, visionneuse passent tous par elles) et les icônes Annuler/Refaire sont grisées (`icon_toolbar_qt.py`, state_getters `has_undo`/`has_redo`).
- **Tests** : `tests/test_operation_running.py`.
- **Interactions** : opérations en arrière-plan × historique × visionneuse × colonne d'icônes.

### P1-2 · Découpe de page et Couper (Ctrl+X) sans `save_state()` après l'opération

- **Certitude** : Confirmed · **Statut** : Corrigé
- **Code** : `split_dialog_qt.py` → `split_page` (`_on_confirmed`) ; `clipboard_qt.py` → `cut_selected`.
- **Constat** : la règle du skill undo-redo (« `save_state()` avant **et** après une modification ») n'était pas appliquée : un Annuler juste après défaisait la découpe **et** l'action précédente ; Refaire ne restaurait pas la découpe. Aggravant pour Couper : un échec de copie vers le presse-papiers (exception avalée) supprimait quand même les pages.
- **Correction** : `save_state()` après la découpe et après la coupe ; `_copy_entries_to_system_clipboard`/`copy_to_system_clipboard` renvoient un booléen, et `cut_selected` ne retire les pages que si la copie a réussi.
- **Tests** : test manuel (Qt). Cause de fond non résolue : voir P4-2.
- **Interactions** : découpe/coupe × historique × presse-papiers.

### P1-3 · Indices et images capturés à l'ouverture d'un dialogue non modal

- **Certitude** : Confirmed · **Statut** : Corrigé
- **Code** : `split_dialog_qt.py` → `split_page` (capturait `idx`, `entry` et `img`) ; `ico_creator_qt.py` → `IcoCreatorDialog._on_validate_final` (insérait à `self._idx + 1`).
- **Constat** : si l'utilisateur supprime ou réordonne des pages pendant que la fenêtre est ouverte, les morceaux sont insérés au mauvais endroit ; si la page a été pivotée entre-temps, la découpe se fait sur l'image d'avant la rotation.
- **Correction** : à la validation, la page est retrouvée **par identité** (`e is entry`) dans `images_data` et son image relue (`free_image_memory` puis `ensure_image_loaded`) ; page disparue → rien n'est fait. Même principe pour le `.ico`.
- **Tests** : test manuel (Qt).

### P1-4 · La suppression efface la sélection présente au moment de « Oui », pas celle annoncée

- **Certitude** : Confirmed · **Statut** : Corrigé
- **Code** : `panel_widget.py` → `_delete_selected_qt` (`_do_delete`).
- **Constat** : le dialogue annonce « 3 pages (x Mo) », mais `_do_delete` relisait `selected_indices` à la validation. L'utilisateur change de sélection, valide, et d'autres pages sont supprimées.
- **Correction** : les pages à supprimer sont capturées à l'ouverture de la question et supprimées par identité.
- **Tests** : test manuel (Qt).

### P1-5 · Fermer un fichier pendant qu'une visionneuse a du travail non validé la laisse ouverte

- **Certitude** : Very likely · **Statut** : Corrigé
- **Code** : `file_close_qt.py` → `close_file`, `force_close_file` ; `image_viewer_qt.py` → `ImageViewer._has_unvalidated_work`, `closeEvent` ; `MosaicView.py` → `MainWindow.closeEvent`.
- **Constat** : seule la fermeture de l'application traitait la visionneuse avant le fichier. Fermer un onglet (ou ouvrir un fichier depuis la Bibliothèque) vidait le document, puis la visionneuse refusait de se fermer (travail non validé). Elle restait ouverte sur un document vidé ; si l'utilisateur répondait « Non » puis chargeait un autre fichier, valider le recadrage l'appliquait à la page de même index du **nouveau** comic.
- **Correction** : `close_file` traite d'abord toute visionneuse de ce panneau qui a du travail non validé (sa propre question `viewer.unvalidated_work_*`) et renvoie `False` sans fermer le fichier ; l'utilisateur relance la fermeture.
- **Tests** : test manuel (Qt).
- **Interactions** : fermeture × visionneuse × Bibliothèque × double panneau.

### P1-6 · La Bibliothèque est réindexée dans la mauvaise base, ou pas du tout

- **Certitude** : Confirmed · **Statut** : Corrigé
- **Code** : `panel_widget.py` → `_on_file_saved`, `_load_files` ; `library_db.py` → `LibraryDB.reindex_files` ; `library_window.py` → `_open_in_mosaicview`, `_write_comicinfo_and_reindex`, `_convert_file_to_cbz`, `_open_comicinfo_editor`, `_action_fetch_metadata`.
- **Constat** :
  - `_on_file_saved` utilisait la base ouverte *au moment de la sauvegarde* (`lib._db`), et `reindex_files` indexait n'importe quel chemin, y compris hors des dossiers de la base. Comic ouvert depuis la base A, ouverture de la base B, sauvegarde : une ligne étrangère (`../../…`) était insérée dans B. `_write_comicinfo_and_reindex` avait le même problème.
  - `panel._library_window` était remis à `None` par **tout** `_load_files`, fusion comprise : après avoir fusionné une image, la sauvegarde ne rafraîchissait plus la Bibliothèque.
- **Correction** : `reindex_files` ignore tout fichier hors des répertoires de la base (`_is_in_library_dirs` : maître et additionnels, extension indexée) ; le panneau mémorise la base d'origine (`panel._library_db`) et ne réindexe que si c'est encore la base ouverte ; le lien suit le document (conservé par une fusion, coupé par un nouveau document) ; chaque fin d'action différée de la Bibliothèque vérifie `db is self._db` (couvre aussi P2-7).
- **Tests** : `tests/test_library_reindex.py`.
- **Interactions** : Bibliothèque × sauvegarde × fusion × changement de base.

### P1-7 · Import de métadonnées en lot : un échec d'écriture est compté comme réussi

- **Certitude** : Confirmed · **Statut** : Corrigé
- **Code** : `batch_metadata_dialog_qt.py` → `_save_state_for_file`, `_SaveWorker`, `_on_file_done` (`_on_save_error`).
- **Constat** : `_save_state_for_file` attrapait toute exception (`except Exception: return`), donc `_SaveWorker` émettait `done` ; de plus `_on_save_error` incrémentait aussi `_done_count`. Le résumé annonçait des fichiers traités qui ne l'avaient pas été (l'original n'était pas supprimé : pas de perte, mais un résumé faux).
- **Correction** : les exceptions remontent (`_SaveWorker.error` → `_errors`, résumé et journal) ; `_on_save_error` n'incrémente plus `_done_count`.
- **Tests** : `tests/test_batch_metadata_save.py` (`test_write_failure_is_raised_and_original_kept`, `test_cbt_failure_keeps_original`).

### P1-8 · Protocole du lot PDF désynchronisé après un timeout

- **Certitude** : Possible · **Statut** : Corrigé
- **Code** : `batch_dialogs_qt.py` → `_run_pdf_conversion` (`do_conversion`, `_convert_all`).
- **Constat** : l'ouverture d'un PDF B dépasse 30 s (calcul des ratios sur un très gros PDF) ; B est marqué en échec ; son `batch_ready` tardif est ensuite pris pour celui du PDF C. Nombre de pages et noms de B appliqués à C ; le drapeau « protégé par mot de passe propriétaire » de B (False) pouvait entraîner la **suppression d'un C protégé**, qui aurait dû être conservé.
- **Correction** : après toute fin anormale d'un document (timeout à l'ouverture ou pendant les pages, `('error', …)`, exception d'écriture), le process est détruit et remplacé (`_restart_process`) ; il est détruit dans un `finally` en toutes circonstances (y compris interruption à la fermeture de l'application).
- **Tests** : non automatisable (process PyMuPDF, boucle imbriquée) ; test manuel limité (cas rare).

---

## P2 — Functional correctness

| # | Constat initial | Certitude | Correction | Tests |
|---|---|---|---|---|
| **P2-1** | `image_transforms_qt.py` → `rotate_selected_qt`/`flip_selected_qt` : `_real_idx` était faux si la sélection contenait une entrée non image (les entrées filtrées étaient associées à la liste non filtrée des indices) ; la mauvaise vignette était rafraîchie après rotation ou miroir. | Confirmed | Position retrouvée par identité dans `images_data` à la fin du traitement ; même principe dans `deskew_qt.py` et `resize_dialog_qt.py`. | Manuel |
| **P2-2** | `file_operations_qt.py` → `_write_zip_with_progress` (« Enregistrer sous ») : les pages issues d'un PDF portent `entry["dpi"]` = résolution de rendu, absente de leurs bytes ; l'écart provoquait un **ré-encodage JPEG avec perte** à chaque sauvegarde, et `entry["bytes"]` était modifié hors historique. « Appliquer et créer un CBZ » (`_write_cbz_entries`) ne le faisait pas : comportement incohérent. | Very likely | `_bytes_with_entry_dpi` : JPEG → densité écrite dans l'en-tête JFIF sans ré-encodage (`jpeg_bytes_with_dpi`) ; PNG/TIFF → ré-encodage sans perte ; jamais pour une image à plusieurs frames ; page en mémoire jamais modifiée. Utilisé par tous les enregistrements. | `test_save_dpi_bytes.py` |
| **P2-3** | `conversion_dialogs_qt.py` → `perform_conversion` : la position d'insertion des pages converties (index calculé au lancement puis incrémenté) dérivait si la mosaïque changeait pendant la conversion. | Possible | Insertion après la dernière page convertie, sinon après la page d'ancrage, retrouvées par identité (`_insert_position`). | Manuel |
| **P2-4** | Lots (`batch_dialogs_qt.py`, CBR/CB7/CBT et IMG) et `image_ops.py` : les modes `I`/`F` convertis en RGB étaient écrêtés à 255 (page blanche pour les entiers 32 bits) ; CMYK réencodé sans son profil ICC. | Possible (rare) | `_normalized_page_bytes` commun aux lots, via `_to_writable_mode` (mise à l'échelle depuis 0 pour les valeurs positives, étirement si valeurs négatives) ; `cmyk_to_rgb` convertit par le profil ICC (LittleCMS) avec repli naïf. | `test_image_frames_and_modes.py`, `test_batch_zip_writer.py` |
| **P2-5** | `undo_redo.py` : l'historique identifiait les pages par `id()`. Après ramasse-miettes, un `id` réattribué à une autre entrée lui faisait recevoir les bytes et le nom du snapshot en gardant ses autres champs (DPI, source, dimensions…). | Possible | Jeton unique par page (`entry_key`, compteur jamais réutilisé, lié à l'`id` de l'objet qui l'a reçu : une copie `dict(entry)` reçoit son propre jeton) ; une entrée recréée par la restauration reprend le jeton (`adopt_entry_key`). | `test_undo_redo_keys.py` |
| **P2-6** | `MosaicView.py` → `MainWindow.closeEvent` : en double panneau, `_panel2._loader.cancel()` était appelé **avant** toute confirmation ; si l'utilisateur annulait la fermeture, le chargement du panneau 2 était perdu. | Confirmed | Arrêt seulement une fois la fermeture acquise (`can_close`). | Manuel |
| **P2-7** | `library_window.py` → `_convert_file_to_cbz`, `_open_comicinfo_editor` : les fins différées capturaient `db` ; base fermée entre-temps → exception et aucun rafraîchissement (le fichier, lui, était bien écrit). | Confirmed | Couvert par la correction de P1-6 (`db is self._db`). | `test_library_reindex.py` (partiel) |
| **P2-8** | `entries.py`/`image_ops.py` : un TIFF de plusieurs pages **contenu dans une archive** est une seule page de la mosaïque ; rotation, miroir, redimensionnement, redressage, découpe et outils de la visionneuse n'en gardaient que la première page. (Ouvert seul, un TIFF multipage est découpé en pages indépendantes : non concerné.) | Possible | `is_multipage_tiff` posé au chargement ; `has_several_frames` → traitement page par page (`transform_multipage_tiff`, compression et DPI conservés) ; outils de la visionneuse grisés avec leur propre explication (`viewer.toolbar_disabled_multipage_tiff`) ; jointure refusée. | `test_image_frames_and_modes.py` |

---

## P3 — Robustness / resource lifecycle

### P3-1 · Journaux de lot effacés à la fermeture, ou écrasés

- **Certitude** : Confirmed · **Statut** : Corrigé
- **Code** : `temp_files.py` → `cleanup_all_temp_files(keep_logs=True)` ; noms de journaux dans `batch_dialogs_qt.py` et `batch_metadata_dialog_qt.py`.
- **Constat** : à la fermeture, seuls les journaux `Log_pdftocbz_*`, `Log_cbrtocbz_*`, `Log_imgtocbz_*` et `Log_scan.txt` étaient conservés ; ceux des lots CB7, CBT, recompression et métadonnées étaient effacés alors que leur résumé indique le chemin du journal. Noms datés à la minute : deux lots du même type terminés dans la même minute écrivaient dans le même journal.
- **Décision de l'utilisateur** : conserver tous les journaux, et suffixer les noms.
- **Correction** : tout fichier `Log_*.txt` est épargné à la fermeture (préfixe commun, pas de liste de types) ; `unique_log_path` ajoute `_2`, `_3`… si le nom existe déjà.
- **Tests** : `tests/test_temp_files_logs.py`.

### P3-2 · Les lots écrivent directement sous le nom final

- **Certitude** : Possible · **Statut** : Corrigé
- **Code** : `batch_dialogs_qt.py` → `_interruptible_zip_writer`.
- **Constat** : un `close()` en échec (disque plein) ou un crash du process laissait un CBZ tronqué portant un nom valide (la source était conservée).
- **Correction** : écriture dans un temporaire `.~mosaicview_*.tmp` du même dossier, renommé au nom final seulement après fermeture réussie du ZIP ; sur toute exception, temporaire supprimé et nom final jamais créé.
- **Tests** : `tests/test_batch_zip_writer.py`.

### P3-3 · Écriture du lot de métadonnées non annulable ; pas de `fsync` avant remplacement

- **Certitude** : Possible · **Statut** : Corrigé
- **Code** : `batch_metadata_dialog_qt.py` → `_SaveWorker`, `_save_state_for_file`, `cancel` ; `utils.py` → `replace_file_atomically`.
- **Constat** : `_SaveWorker` n'avait pas de drapeau d'annulation : à la sortie, `stop_running_qthreads` attendait 3 s puis le thread était détruit en pleine écriture, avec un `.~tmp` orphelin. `replace_file_atomically` ne forçait pas l'écriture sur disque avant `os.replace` : une coupure de courant pouvait laisser un fichier vide sous le nom final.
- **Correction** : `_SaveWorker._cancelled` (`threading.Event`, convention reconnue par `stop_running_qthreads`), testé avant chaque fichier écrit (`_CancellableZip`) et pendant l'attente du process PDF ; annulation → temporaire supprimé, original intact. `fsync_file` avant chaque remplacement atomique (CBZ, lots, métadonnées).
- **Tests** : `tests/test_batch_metadata_save.py` (`test_cancel_keeps_original_untouched`), `tests/test_utils_replace_retry.py` (`fsync_file`).

### P3-4 · Remplacement impossible d'un fichier ouvert par un autre programme, sans raison claire

- **Certitude** : Possible · **Statut** : Corrigé
- **Code** : `utils.py` → `replace_file_atomically`.
- **Constat** : sous Windows, `os.replace` échoue si la destination est ouverte par un autre programme (lecteur de BD, antivirus, scan ou aperçu de la Bibliothèque). La sauvegarde échouait proprement, mais avec un message système brut.
- **Correction** : `replace_file_retrying` retente quelques fois (≈ 1 s au total) ; s'il reste bloqué, `FileInUseError` donne la cause (texte traduit à chaque affichage, clé `messages.errors.file_in_use`) ; une vraie interdiction (lecture seule) reste une `PermissionError` ordinaire. Utilisé par tous les remplacements atomiques.
- **Tests** : `tests/test_utils_replace_retry.py` (fichier verrouillé, verrou levé pendant les tentatives, lecture seule, original intact).

---

## P4 — Maintainability

### P4-1 · Trois implémentations de « réécrire un CBZ »

- **Statut** : **Traité** (version 1.10.3, voir la dernière mise à jour).
- **Code** : `file_operations_qt.py` (sauvegarde et conversions des panneaux), `library_window.py` (`_rewrite_comicinfo_in_cbz`, conversion vers CBZ), `batch_metadata_dialog_qt.py` (`_save_state_for_file`).
- **Constat** : garanties divergentes (test d'existence de la cible, liste d'extensions recopiées, DPI, vérification d'espace disque) — cause commune de P0-3, P0-6 et P2-2.
- **État après corrections** : les trois chemins ont été rapprochés (temporaire du même dossier, `fsync`, nouvelles tentatives sur fichier verrouillé, recopie de tous les fichiers) mais restent distincts ; seule la vérification d'espace disque reste propre aux panneaux.
- **Piste** : une fonction commune « écrire un CBZ à partir de pages et d'une archive source », utilisée par les trois. Coût et risque élevés (trois chemins d'écriture à retester).
- **Mise à jour (version 1.10.0)** : **partiellement traité**. La séquence « écrire, relire, supprimer l'original » est écrite une seule fois, dans `converted_cbz.py`, et tous les chemins l'appellent (Audit 10, P4-4) ; le contrôle avant remplacement (`check_written_cbz_structure`) et l'écriture des membres (`cbz_members`) sont communs. Reste propre aux panneaux la vérification d'espace disque. Une fonction d'écriture unique reste possible, pour un gain désormais faible : reportée.
- **Mise à jour (version 1.10.3)** : **traité**. `converted_cbz.write_cbz` est le seul écrivain de CBZ : enregistrements des panneaux (`_write_document_unlocked`, `_write_zip_with_progress` écrit dans le ZIP qu'il reçoit), conversion et réécriture du ComicInfo.xml de la Bibliothèque, lots, import de métadonnées. La vérification d'espace disque y est déplacée (`needed`, `utils.check_free_space` → `DiskSpaceError`) et s'applique donc à tous ; un lot ou l'import de métadonnées s'arrête entièrement faute de place (disque rempli pendant l'écriture compris), résumé et journal donnant les fichiers non traités et le dernier traité. Le lien symbolique est suivi par `write_cbz` comme il l'était par `replace_file_atomically`. Garde-fou `tests/test_check_atomic_file_writes.py` : aucun autre `zipfile.ZipFile` en écriture, `_write_zip_with_progress` appelé seulement dans un `with write_cbz(...)`, `needed` donné à chaque appel (le lot PDF, dont les pages rendues ont une taille inconnue d'avance, n'a que l'arrêt sur disque plein).

### P4-2 · La convention « sauvegarder l'état avant et après » n'est imposée par rien

- **Statut** : **Corrigé par un garde-fou** (l'enveloppe commune a été écartée par l'utilisateur : coût élevé pour aucun gain visible).
- **Constat** : cause de P1-2 ; les deux oublis connus sont corrigés, rien n'empêche le suivant.
- **Correction** : `tests/test_check_undo_points.py` (scan AST de `modules/qt/`) : toute fonction qui modifie `<objet>.images_data` appelle un point d'historique avant la première modification et après la dernière (un point posé dans une fonction imbriquée, suite de l'action, compte comme « après »), ou chacun de ses appels dans le même module est encadré par son appelant, de proche en proche ; exceptions justifiées dans `ALLOWED` (chargement, fermeture, Annuler lui-même, états temporaires, aides appelées depuis d'autres modules). Aucun oubli du point « après » trouvé ; le point « avant » manquait au tri (`sorting.sort_images`), au déplacement par glisser-déposer dans un panneau (`MosaicCanvas.dropEvent`), au déplacement entre panneaux (`PanelWidget._on_inter_panel_drop`) et à l'ajout d'images isolées (`_append_loaded` de `PanelWidget._start_image_load`) — sans conséquence tant que l'action précédente avait posé son point « après », ajouté depuis. Pas de point « avant » pour un panneau vide qui reçoit des images ou des pages : Annuler le viderait.

### P4-3 · `all_entries` sans règle définie ; `state.converting` mort

- **Statut** : Corrigé.
- **Constat** : `all_entries` (cause de P0-4) était maintenue à 8 endroits sans invariant ; après correction de P0-4 elle ne servait plus qu'à proposer la commande « Aplatir les répertoires » (`context_menus_qt.py`, `menubar_qt.py`), qui pouvait rester proposée à tort. `state.converting` était posé et retiré mais lu nulle part.
- **Correction** : « Aplatir » calculé sur `images_data` ; `all_entries` supprimée partout (état, chargements, fusion, aplatissement, fermeture, historique) ; `converting` supprimé (le blocage est assuré par `running_operations`, P1-1).
- **Tests** : couverts indirectement par la suite existante (`test_undo_redo.py`, `test_undo_redo_keys.py`).

### P4-4 · Des `except Exception: continue` dans des boucles

- **Statut** : Corrigé (garde ajoutée).
- **Constat** : cause commune de P0-2, P0-5, P1-7.
- **Correction** : `tests/test_check_no_swallowed_loop_errors.py` (scan AST de `modules/qt/` et `MosaicView.py`) échoue sur tout nouvel `except` large dont le seul contenu est `continue` dans une boucle ; les cas réellement sans conséquence sont déclarés dans sa liste `ALLOWED` avec leur justification (7 cas : détection de la résolution des pages PDF ×3, dimensions des métadonnées `<Pages>`, recherche du plateau du scanner, fenêtre des dimensions aberrantes, export caché des vignettes) ; un second test vérifie que cette liste reste à jour. Le recensement a fait apparaître C-5 et C-6.

---

## Constats ajoutés pendant les corrections

Ces problèmes ne figuraient pas dans le rapport initial ; ils sont apparus en corrigeant les constats ci-dessus.

| # | Priorité | Constat | Correction | Tests |
|---|---|---|---|---|
| **C-1** | P2 | Messages d'erreur des lots écrits en dur, en français ou en anglais, dans les journaux et la liste « Fichiers ignorés » du PDF (`« PDF vide »`, `« PDF protégé par mot de passe »`, `page N: …`, `… page(s) could not be converted …`, `timeout`). Règle `CLAUDE.md` : aucun texte en dur. | Clés `messages.errors.pdf_failure.*` et `messages.errors.batch_incomplete_kept` dans toutes les langues ; erreurs de page stockées brutes et traduites à l'affichage. | `test_batch_copy_pages.py` (adapté) |
| **C-2** | P1 (évité) | En introduisant ces clés : `_save_state_for_file` utilisait `_` comme variable de déballage (`_, filename, … = msg`), ce qui aurait rendu chaque appel `_("…")` de la fonction invalide (piège `_` écrasé de `CLAUDE.md`). | Variables renommées `_kind`. | `test_batch_metadata_save.py` |
| **C-3** | P2 | Le changement de taille de police ne mettait à jour que la fenêtre principale, pas les fenêtres déjà ouvertes (constaté en vérifiant les règles UI des nouvelles fenêtres). | `MosaicView.py` → `_notify_font_size_changed` émet `language_signal` ; règle n° 3 de `CLAUDE.md` mise à jour. | Manuel |
| **C-4** | P2 | Fenêtre de confirmation d'export (`FileSavedDialog`) : textes non centrés (règle de style de `CLAUDE.md`). | Libellés centrés. | Manuel |
| **C-5** | P0 | `panel_widget.py` → `_ImageLoadWorker.run` et `entries.py` → `create_entries_from_tiff` (ouverture d'images isolées) : la liste `errors` du worker (images > 500 Mo) n'était **jamais transmise** ; un fichier illisible ou inaccessible était ignoré (`except: pass`, ou `create_entry_from_file` renvoyant `None`) ; une page de TIFF illisible était sautée (tifffile) ou **interrompait la lecture des pages suivantes** (PIL), sans aucun avertissement. Le CBZ créé ensuite avait des pages en moins. | Erreurs transmises (`_ImageLoadWorker.errors`) et listées dans la fenêtre « Fichiers ignorés » (`_image_load_error_text`, clés `messages.warnings.files_ignored.unreadable`/`.tiff_page`) ; `create_entries_from_tiff(…, failures=…)` rend chaque page illisible. | `test_tiff_pages.py` |
| **C-6** | P2 | `printing_qt.py` → `_PrintWorker.run` : une page illisible n'était pas imprimée, sans avertissement. | Pages listées dans la fenêtre « Fichiers ignorés » après le lancement de l'impression (`messages.warnings.files_ignored.not_printed`). | Manuel |

---

## Interaction areas with no issues found

*No issue found after code and test analysis* pour :

- **Macros × erreurs × undo × fermeture × double panneau** : garde `doc_generation`, comparaison `history_top`, rollback complet d'une lecture interrompue, refus des outils inapplicables sur image animée, travail en attente purgé.
- **« Enregistrer sous » / création pendant la fermeture du document** : `_DocumentChangedDuringSave`, itération sur une copie de la liste des pages.
- **`replace_file_atomically`** et le test AST des écritures ZIP (`test_check_atomic_file_writes.py`).
- **Lots CBR/CB7/CBT** : page en échec signalée, source conservée, arrêt propre à la fermeture.
- **Double panneau × opérations de fichier différées** : state explicite par panneau, test AST `test_check_no_deferred_singleton.py`.
- **Images animées × rotation/miroir/redimensionnement/redressage/découpe** : toutes les frames conservées ; outils de la visionneuse grisés sur image animée.
- **Annulation de rotation/redressage** : restauration seulement après l'arrêt réel du worker.
- **Recompression par lot** et **conversion en lot d'images en un seul CBZ** : suppression des sources seulement après fermeture réussie du ZIP.

## Fausses pistes écartées

- Lecture du singleton d'état par le presse-papiers : appel synchrone, l'invariant « singleton = panneau actif » tient.
- « Enregistrer sous » pendant une fermeture : protégé (`_DocumentChangedDuringSave`).
- Recompression par lot, lots CBR/CB7/CBT : déjà robustes (voir ci-dessus).
- Macros sur image animée : refusées proprement.
- Ouvrir un même fichier dans les deux panneaux : comportement voulu (décision de l'utilisateur, P0-6).

---

## Missing tests

**Recommandés par l'audit et ajoutés** (suite passée de 410 à 490 tests) :

| Fichier | Couvre |
|---|---|
| `test_undo_redo_keys.py` | P0-1 (contenu inchangé depuis l'écriture), P2-5 (jeton des pages) |
| `test_operation_running.py` | P1-1 |
| `test_library_reindex.py` | P1-6 |
| `test_image_frames_and_modes.py` | P0-5 (cause des échecs), P2-4, P2-8 |
| `test_save_dpi_bytes.py` | P2-2 |
| `test_batch_zip_writer.py` | P3-2, P2-4 (lots) |
| `test_batch_metadata_save.py` | P0-3, P1-7, P3-3 |
| `test_temp_files_logs.py` | P3-1 |
| `test_utils_replace_retry.py` | P3-3 (`fsync`), P3-4 |
| `test_tiff_pages.py` | C-5 |
| `test_check_no_swallowed_loop_errors.py` | P4-4 (garde) |

Les tests de `batch_dialogs_qt.py`, `file_operations_qt.py` et `batch_metadata_dialog_qt.py` extraient les fonctions par AST (ces modules importent des widgets Qt) : toute nouvelle dépendance d'une fonction extraite doit être ajoutée à l'espace de noms du test, sinon le test plante — ou, si l'appel est dans un `try/except`, passe sans rien vérifier.

**Toujours manquants** (code non exécutable hors de l'application en l'état) :

- protocole du lot PDF avec un faux process qui saute une page ou ne répond plus (P0-2, P1-8) — nécessite d'extraire la boucle de `_run_pdf_conversion` ;
- sélection des originaux à supprimer après une conversion partielle (P0-5) — logique dans une fenêtre Qt ;
- confirmation avant réécriture d'un fichier modifié ailleurs (P0-6) ;
- découpe, coupe, suppression et fermeture avec visionneuse (P1-2 à P1-5) ;
- tests d'interaction de bout en bout suggérés par la demande d'audit (GIF animé + redimensionnement + annuler + enregistrer ; macro + double panneau ; Bibliothèque + comic ouvert + sauvegarde…) : ils exigent une application Qt instanciée, ce que la suite de tests s'interdit.

## Recommended fixes

Tous les correctifs recommandés par le rapport initial ont été appliqués, dans l'ordre P0 → P1 → P2 → P3, puis P4-3 et P4-4. Restent ouverts (P4-1, P4-2) ou traités après coup (point 3) :

1. **P4-1** — fonction commune d'écriture de CBZ : traité en 1.10.3 (`converted_cbz.write_cbz`, seul écrivain, espace disque vérifié partout).
2. **P4-2** — sauvegarde de l'état avant et après chaque action : traité en 1.10.3 par un garde-fou (`tests/test_check_undo_points.py`), sans enveloppe commune.
3. **Hors périmètre, relevé en route** : les fenêtres d'erreur de l'impression (`printing_qt.py`) étaient affichées par `.show()` au lieu de `show_nonmodal()` et n'étaient donc pas centrées sur le panneau (règle UI n° 5 de `CLAUDE.md`). **Statut** : Corrigé après la clôture de l'audit (les 9 appels passent par `show_nonmodal()`).

---

# Audit 2 — Opérations destructives et conservation des données (version 1.8.8)

- **Période** : octobre 2026 (audit, puis corrections intégrées à la version 1.8.8, pas encore publiée au moment des corrections).
- **Objet** : vérifier que chaque opération qui supprime, remplace, convertit ou réécrit des données de l'utilisateur ne peut pas en perdre : sauvegardes, conversions avec suppression de l'original, traitements par lot, Bibliothèque, opérations sur les pages, Annuler/Refaire, « Restaurer l'original », fermeture et interruption, écrits secondaires (configuration, macros, fichiers temporaires).
- **Méthode** : lecture du code réel et des skills ; suivi de chaque opération jusqu'à l'écriture sur disque et à la suppression de la source ; reproductions sans Qt (fonctions extraites par AST, Pillow, `zipfile`, `tarfile`, le `7z.exe` embarqué) dans un dossier temporaire. Aucune modification de code avant présentation du rapport initial ; corrections ensuite, validées par l'utilisateur dans l'application avec des fichiers de test fournis.
- **Code de référence** : MosaicView 1.8.8 (état du dépôt, qui contient déjà les corrections de l'Audit 1 — la demande d'audit parlait de 1.8.7).

## Executive summary

| Priorité | Constats | Certitude | Statut |
|---|---|---|---|
| **P0** — perte ou corruption de données | 5 | 5 Confirmed (4 reproduits) | 5 corrigés |
| **P1** — risque sérieux de perte | 4 | 4 Confirmed | 4 corrigés |
| **P2** — comportement destructif incorrect mais récupérable | 10 | 4 Confirmed, 6 Possible | 7 corrigés (P2-6 ensuite, en 1.10.0), 3 non corrigés (décision de l'utilisateur ou comportement de Windows) |
| **P3** — robustesse | 5 | 2 Confirmed, 3 Possible | 5 corrigés |
| **P4** — maintenabilité | 5 | — | 3 corrigés, 2 partiellement traités (reste reporté) |
| **Constats ajoutés pendant les corrections** | 8 | Confirmed | 8 corrigés (plus 1 message non reproduit) |

**Principales zones à risque identifiées**

1. **La lecture des archives** : six lecteurs différents (ouverture, ajout, lots, import de métadonnées, Bibliothèque, ComicInfo), chacun avec ses propres filtres. Cause de P0-1, P0-3, P1-3, P1-4 et P2-1.
2. **Les pages « sans données »** : une page illisible au chargement disparaissait à l'écriture sans avertissement (P0-5).
3. **Les erreurs avalées** dans l'import de métadonnées en lot (P0-2), même famille que l'Audit 1, P4-4.
4. **Les états mémorisés par position de page** : « Restaurer l'original » (P1-1), travail non validé de la visionneuse (P4-3).
5. **Les snapshots d'Annuler**, qui ne gardaient que 7 champs par page (P1-2).

**Solidité constatée** : le remplacement atomique (temporaire du même dossier, `fsync`, nouvelles tentatives sur fichier verrouillé) était déjà utilisé par **tous** les chemins d'écriture de CBZ suivis, et aucune source n'était supprimée avant que sa destination soit fermée et renommée. Le problème n'était pas l'écriture, mais **ce qu'on donnait à écrire** — et l'absence de relecture avant suppression (P3-5).

**Décision de conception prise pendant l'audit** : un TIFF de plusieurs pages contenu dans une archive est découpé en pages à l'ouverture (C-3). Elle remplace l'approche de l'Audit 1, P2-8 (TIFF multipage gardé en une seule page de la mosaïque, traité page par page), dont le constat reste décrit tel quel ci-dessus.

### Causes communes

| Cause | Constats concernés |
|---|---|
| Lecteurs d'archives aux règles divergentes (attribut 7z, filtre d'extensions, nom de base, lecture ZIP par nom, tri) | P0-1, P0-3, P1-3, P1-4, P2-1, C-8 (→ P4-1) |
| Page sans données traitée comme absente (`bytes is None` → sautée) | P0-5 (→ P4-4) |
| Erreur avalée (`except Exception: pass`) avant une suppression de source | P0-2 (→ P4-4) |
| Donnée rattachée à la position d'une page | P1-1, P4-3 |
| Liste blanche de champs dans les snapshots d'historique | P1-2 (→ P4-2) |
| Document modifiable pendant une opération qui traite les événements | P2-5, P3-4, C-5 |
| Aucune vérification du fichier produit avant suppression de la source | P3-5 |

---

## P0 — Perte ou corruption de données

### P0-1 · CB7 : les membres dont l'attribut n'est pas exactement « A » sont ignorés en silence

- **Certitude** : Confirmed (reproduit) · **Statut** : Corrigé
- **Code** : `archive_loader.py` → `_list_7z_files`. Appelants : `batch_dialogs_qt.py` → `_run_cb7_conversion` ; `batch_metadata_dialog_qt.py` → `_extract_non_cbz` ; `ArchiveLoader._get_namelist` (ouverture dans un panneau, conversion de la Bibliothèque) ; `import_merge_qt.py`.
- **Constat** : un membre n'était gardé que si son attribut valait exactement `A`.
- **Reproduction** : archive de 4 pages créée avec le 7z.exe embarqué, attributs `A`, `RA` (lecture seule), `HA` (caché), `N` (sans bit archive) : `_list_7z_files` renvoyait `['a.jpg']`.
- **Scénario** : lot CB7 → CBZ sur des scans copiés depuis un CD (lecture seule) ou un NAS (bit archive absent).
- **Comportement constaté** : CBZ incomplet, aucun échec signalé (les pages absentes de la liste n'étaient même pas tentées), CB7 supprimé. Même effet dans l'import de métadonnées en lot ; dans un panneau, pages manquantes puis « Supprimer l'original ? ».
- **Correction** : `_is_7z_file_block(path, attributes)` — un membre est un fichier sauf si `D` figure dans le premier mot de ses attributs (jamais une égalité avec `A` : `RA`, `HA`, `N`, attributs Unix `A_ -rw-r--r--`).
- **Tests** : `tests/test_7z_member_extraction.py` (vraie archive avec fichiers en lecture seule, cachés, sans bit archive ; dossiers exclus).

### P0-2 · Import de métadonnées en lot : un échec d'extraction remplace l'original par un CBZ ne contenant que ComicInfo.xml

- **Certitude** : Confirmed (écriture reproduite, chargement établi par le code) · **Statut** : Corrigé
- **Code** : `batch_metadata_dialog_qt.py` → `_BatchMetadataOrchestrator._load_state_for_file`, `_save_state_for_file`.
- **Constat** : `try: images_data = self._extract_non_cbz(...) except Exception: pass`. Pour un CBR illisible (en-tête endommagé, en-têtes chiffrés), un CB7 refusé par 7z ou un PDF en échec, `images_data` restait vide et sans manifeste ; après le choix ComicVine, la branche `else` écrivait un CBZ ne contenant que `ComicInfo.xml`, puis supprimait l'original.
- **Reproduction** : `X.cbr` supprimé, `X.cbz` = `['ComicInfo.xml']`.
- **Correction** : l'exception de chargement n'est plus avalée (fichier compté en erreur) ; garde dans `_save_state_for_file` : un fichier converti sans manifeste CBR/CBT/CB7/PDF lève `ValueError(messages.errors.batch_no_source_pages)` avant toute écriture.
- **Tests** : `tests/test_batch_metadata_save.py` (`test_conversion_without_manifest_writes_nothing_and_keeps_original`).

### P0-3 · « Images → un seul CBZ » : homonymes de sous-dossiers écrits sous le même nom, puis sources supprimées

- **Certitude** : Confirmed (comportement de `zipfile` reproduit) · **Statut** : Corrigé
- **Code** : `batch_dialogs_qt.py` → `batch_convert_img_to_cbz` (parcours récursif `os.walk`), `_run_imgs_to_single_cbz` ; aussi le dépôt de plusieurs dossiers (`drop_handler_qt.py`).
- **Constat** : `cbz.writestr(basename, …)` sans nom unique. `Ch1/001.jpg` et `Ch2/001.jpg` donnaient deux entrées `001.jpg` ; `zipfile.read(nom)` rend le contenu du **second** pour les deux (reproduit : `[b'BBB', b'BBB']`). Toutes les sources étaient ensuite supprimées.
- **Correction** : tri par chemin relatif au dossier commun des images, noms à plat qui gardent le dossier (`_flat_names` : `Ch1/001.jpg` → `Ch1_001.jpg`) puis `_unique_flat_name` (suffixe `_2`, `_3`…), comme les lots CBR/CB7/CBT.
- **Tests** : `tests/test_batch_unique_flat_name.py`.

### P0-4 · Lots CBR/CB7/CBT : un TIFF multipage en CMJN, YCbCr, I ou F est réduit à sa première page, puis la source est supprimée

- **Certitude** : Confirmed (reproduit), cas rare · **Statut** : Corrigé
- **Code** : `batch_dialogs_qt.py` → `_normalized_page_bytes`, appelée par `_copy_pages_to_cbz`.
- **Constat** : la normalisation du mode couleur réencodait l'image, ce qui ne gardait que la première page d'un TIFF multipage. Reproduction : TIFF CMJN de 3 pages → 1 page RGB, sans échec remonté.
- **Correction** : un fichier à plusieurs images (`n_frames > 1`) est écrit tel quel.
- **Tests** : `tests/test_batch_zip_writer.py` (`test_multipage_cmyk_tiff_keeps_every_page`).
- **Lien** : chemin (re)défini par la correction de l'Audit 1, P2-4.

### P0-5 · Une page illisible au chargement est retirée sans avertissement à l'écriture

- **Certitude** : Confirmed (mécanisme établi par le code, échecs de lecture reproduits) · **Statut** : Corrigé
- **Code** : `archive_loader.py` → `ArchiveLoader.load_archive` ; `entries.py` → `create_entry` ; `file_operations_qt.py` → `_write_cbz_entries`, `_write_zip_with_progress` ; `library_window.py` → `_convert_file_to_cbz`.
- **Constat** : sur erreur de lecture (CRC faux `BadZipFile: Bad CRC-32`, Deflate64 `NotImplementedError`, membre RAR chiffré), la page restait dans la mosaïque avec `bytes = None`, non marquée corrompue. Les écrivains sautaient toute entrée `bytes is None`, et la conversion de la Bibliothèque ignorait la liste `errors` du chargeur.
- **Scénarios** : CBZ avec un membre endommagé → petite modification → Appliquer : le fichier est réécrit sans ce membre, alors qu'il restait récupérable par un outil ZIP. Un CBZ en Deflate64 (aucune page lisible) était remplacé par un ZIP vide. Conversion puis « Supprimer l'original ? ».
- **Correction** :
  - `create_entry` marque corrompue une image sans données ; `_attach_read_errors` rattache l'erreur de lecture à la page comme `corruption_reason` (affichée dans son info-bulle) au lieu d'une seconde fenêtre (C-2) ;
  - `utils.cbz_members(entries)`, point de passage de toute écriture de CBZ, lève `MissingPageDataError` (texte traduit `messages.errors.pages_without_data`, liste des fichiers) ; `_check_pages_have_data` refuse l'enregistrement avant toute question (Enregistrer sous, sélection, création, Appliquer) ;
  - la conversion de la Bibliothèque refuse d'écrire si le chargement a signalé une erreur.
- **Tests** : `tests/test_utils_atomic_write.py` (`cbz_members`), `tests/test_archive_member_reading.py` (`_attach_read_errors`).
- **Lien** : complément de l'Audit 1, C-5 (erreurs de chargement corrigées pour l'affichage, pas pour l'écriture).

## P1 — Risque sérieux de perte

### P1-1 · « Restaurer l'original » s'applique à la mauvaise page dès que l'ordre des pages change

- **Certitude** : Confirmed (code) · **Statut** : Corrigé
- **Code** : `state.py` → `color_depth_original_bytes_by_page`, `effect_original_bytes_by_page`, `effect_key_by_page`, `image_mode_original_bytes_by_page` ; `color_depth_tool_qt.py`, `effects_tool_qt.py`, `image_mode_tool_qt.py` → `perform_restore_*`.
- **Constat** : dictionnaires indexés par **position** de page, purgés seulement à la fermeture du fichier. Page 5 → 8 bits, suppression de la page 3, puis « Restaurer l'original » sur la nouvelle page 5 : l'image de l'ancienne page 5 remplaçait celle de l'ancienne page 6.
- **Correction** : `AppState.page_key(idx)` = jeton durable de la page (`undo_redo.entry_key`, repris par une restauration d'Annuler) ; les trois dictionnaires sont indexés par cette clé.
- **Tests** : `tests/test_undo_redo_keys.py` (`page_key`).

### P1-2 · Annuler recrée les pages supprimées sans leurs propriétés : un GIF animé restauré devient une image fixe

- **Certitude** : Confirmed (code) · **Statut** : Corrigé
- **Code** : `undo_redo.py` → snapshot des entrées ; `undo_redo_qt.py` → `_build_new_entry_qt`.
- **Constat** : le snapshot ne gardait que 7 champs. GIF animé → Supprimer → Annuler → rotation : `has_several_frames` faux, seule la première frame gardée, outils de la visionneuse plus grisés. Autres champs perdus : `dpi` (pages de PDF), `gif_*`, `source_archive`, `is_too_large`.
- **Correction** : liste d'exclusions au lieu d'une liste blanche — `_entry_metadata(entry)` copie tous les champs sauf ceux de `_NOT_IN_META` (bytes, image en mémoire, widgets, champs recalculés) dans `meta` ; `_build_new_entry_qt` repart de `meta`.
- **Tests** : `tests/test_undo_redo_keys.py` (`meta`).
- **Lien** : Audit 1, P2-5.

### P1-3 · ZIP avec des noms en double : MosaicView peut en créer, puis perd le contenu du premier homonyme

- **Certitude** : Confirmed (comportement de `zipfile` reproduit) · **Statut** : Corrigé
- **Constat** : partout, lecture par nom (`archive.read(nom)`), qui rend le dernier homonyme pour chacun. MosaicView créait des doublons (« Ignorer et sauvegarder » de `DuplicateFilenameDialog` ; conversion CBT/EPUB de la Bibliothèque qui aplatissait en nom de base) ; la recompression, `_rewrite_comicinfo_in_cbz`, la branche CBZ de l'import de métadonnées et toute sauvegarde après réouverture remplaçaient ensuite le premier par une copie du second.
- **Correction** :
  - lecture par `ZipInfo` : `_zip_member_reader(archive)` à l'ouverture et à l'ajout (rend chaque homonyme à son tour) ; `zf.read(info)` dans la recompression, la Bibliothèque et l'import de métadonnées (seul le premier membre d'un nom réécrit est remplacé, un homonyme est recopié) ;
  - `cbz_members` donne des noms uniques à l'écriture (`_2`, `_3`…, jamais un nom déjà porté) ; le texte de `DuplicateFilenameDialog` l'annonce (C-1).
- **Tests** : `tests/test_archive_member_reading.py`, `tests/test_utils_atomic_write.py`, `tests/test_batch_metadata_save.py` (`test_cbz_homonym_members_are_both_kept`).

### P1-4 · CBT ouvert dans un panneau ou converti par la Bibliothèque : ComicInfo.xml et les fichiers annexes sont perdus, puis la suppression du CBT est proposée

- **Certitude** : Confirmed (code) · **Statut** : Corrigé
- **Code** : `archive_loader.py` → `ArchiveLoader._get_namelist` (branche CBT) ; `import_merge_qt.py`.
- **Constat** : seules les images (`IMAGE_EXTS`) étaient gardées, et les chemins aplatis en nom de base ; la conversion produisait un CBZ sans ComicInfo.xml, `.nfo` ni dossiers, avant « Supprimer l'original ? ».
- **Correction** : tous les fichiers du TAR, sous leur chemin complet normalisé (`_tar_entry_name` : sans `./` ni `/` initial).
- **Tests** : `tests/test_archive_member_reading.py`.

## P2 — Comportement destructif incorrect mais récupérable

| # | Constat initial | Certitude | Statut et correction | Tests |
|---|---|---|---|---|
| **P2-1** | Lots CBR/CB7/CBT et « un seul CBZ » : tri par **nom de base** ; les chapitres de sous-dossiers étaient entrelacés (Ch1 p1, Ch2 p1, Ch1 p2…), puis la source supprimée. | Confirmed | **Corrigé** : tri par chemin complet ; noms à plat qui gardent le dossier devant le nom (`_flat_names`, dossier commun retiré). | `test_batch_copy_pages.py`, `test_batch_unique_flat_name.py` |
| **P2-2** | Le **commentaire d'archive ZIP** (métadonnées ComicBookInfo de ComicRack/ComicTagger) n'était conservé par aucune réécriture. | Confirmed | **Corrigé** : `file_operations_qt._zip_comment` lu avant l'écriture et recopié (sauvegarde, Appliquer) ; recompression (`zout.comment = zin.comment`, setter de `_InterruptibleZip`), Bibliothèque, import de métadonnées. | `test_batch_zip_writer.py`, `test_batch_metadata_save.py` |
| **P2-3** | « Restaurer l'original » revient à l'état d'avant le premier clic de l'outil et efface aussi les retouches d'autres outils faites ensuite. | Confirmed | **Non corrigé** : comportement voulu (décision de l'utilisateur). | — |
| **P2-4** | Annuler/Refaire ne vidait pas l'image PIL en mémoire (`entry["img"]`) des pages non affichées ; une retouche suivante pouvait repartir d'une image périmée. | Possible (confirmé réel par l'utilisateur) | **Corrigé** : `undo_redo_qt._reload_thumb_qt` appelle `free_image_memory(entry)`. | Manuel |
| **P2-5** | Pendant une opération en arrière-plan, seuls Annuler/Refaire étaient bloqués ; suppression, réordonnancement, déplacement et sauvegarde restaient possibles. | Possible | **Corrigé** : `panel_widget.BUSY_BLOCKED_COMMANDS` (commandes sans effet et grisées dans la barre de menus et les menus contextuels), `icon_toolbar_qt._BUSY_BLOCKED_ICONS`, gardes directes (Ctrl+O, dépôt, Suppr, Ctrl+X/V, glisser-déposer interne et entre panneaux, outils de la visionneuse, macros). | `test_operation_running.py` (clés existantes) |
| **P2-6** | Fin de conversion de format : le choix « supprimer les originaux / les converties » est appliqué sans vérifier que les pages converties sont toujours là. | Possible | **Corrigé** (version 1.10.0). Le scénario n'était déjà plus possible depuis l'Audit 3, P1-2 : le document reste verrouillé tant que la question est affichée (suppression, couper, Annuler, déplacement vers l'autre panneau, glisser dans la mosaïque bloqués). Défense ajoutée contre une future commande qui oublierait ce verrou : `show_conversion_complete_dialog._handle_action` (« Supprimer les originaux ») ne retire que les originaux dont la page convertie est encore dans le document (`_originals_with_their_conversion`, originaux et pages converties associés deux à deux). Le cas protégé ne peut pas être provoqué dans l'application ; l'usage normal (supprimer les originaux, échec partiel, annuler la conversion, garder les deux, Annuler/Refaire, verrou pendant la question) a été vérifié manuellement, sans changement. | `test_format_conversion_flow.py` (2 tests). Manuel, validé |
| **P2-7** | Jointure avec la renumérotation désactivée : « Oui, supprimer les sources » ignoré. | Confirmed | **Corrigé** : les sources sont retirées avant l'insertion de la planche. | Manuel |
| **P2-8** | Déplacement entre panneaux : deux historiques indépendants ; Annuler dans la destination ne rend pas les pages à la source. | Possible | **Non corrigé** (décision de l'utilisateur). | — |
| **P2-9** | Conversions de `_write_apply_new_names` : rien n'empêchait de choisir l'original lui-même comme destination ; il était écrasé, puis proposé à la suppression. | Possible | **Corrigé** : `_is_conversion_source` (`is_same_path`, message `messages.errors.convert_target_is_source`) dans les branches CBR/CB7/CBT/EPUB et PDF. Les tests de l'utilisateur ont montré que le cas réel passait par `save_as_cbz` (icône Enregistrer sur un CBR non modifié, nom du CBR saisi dans la fenêtre Windows) : même refus ajouté dans `save_as_cbz` quand le fichier ouvert n'est pas un CBZ. | Manuel |
| **P2-10** | Suppression « vers la Corbeille » sur une clé USB ou un partage réseau : définitive (pas de Corbeille côté Windows). | Confirmed (Windows recycle sans confirmation, donc supprime définitivement sans rien dire ce qu'il ne peut pas recycler) | **Corrigé (avertissement, choix de l'utilisateur)** : `recycle_bin.trash_problem` détecte les trois cas — lecteur sans Corbeille (amovible, réseau, CD, `SHQueryRecycleBinW` en échec), Corbeille désactivée (volume ou stratégie), fichier plus gros que la taille maximale de la Corbeille du volume — et chaque fenêtre qui propose la Corbeille l'annonce : question « Supprimer le fichier d'origine ? » (`SaveSuccessDialog`, `trash_path`), confirmation des lots et de l'import de métadonnées, Supprimer de la fenêtre de choix de fichier, suppression d'une base de la Bibliothèque. La décision reste à l'utilisateur. | `tests/test_recycle_bin.py` ; manuel (clé USB) |

## P3 — Robustesse

### P3-1 · Après un plantage, des temporaires restent dans le dossier de l'utilisateur

- **Certitude** : Confirmed · **Statut** : Corrigé
- **Constat** : trois formats jamais nettoyés : `.~mosaicview_*.tmp`, `X.cbz.~tmp` (import de métadonnées), `X.cbz.~recompress.tmp` (un ZIP complet).
- **Correction** : `utils.make_temp_path(dossier)` crée le temporaire (nom unique `.~mosaicview_*.tmp`), l'inscrit parmi les écritures en cours (`release_temp_path`) et appelle d'abord `remove_stale_temp_files(dossier)`, qui supprime les temporaires de ce dossier qu'aucune écriture en cours ne détient et non modifiés depuis 10 minutes (`STALE_TEMP_AGE`). Utilisé par `replace_file_atomically`, `_interruptible_zip_writer`, la recompression et l'import de métadonnées. Le ménage a lieu à la prochaine écriture dans le même dossier.
- **Tests** : `tests/test_utils_atomic_write.py` (orphelin ancien supprimé, récent gardé, écriture en cours jamais touchée, fichiers de l'utilisateur jamais visés, dossier absent).

### P3-2 · Configuration et macros écrites par `open('w')`

- **Certitude** : Confirmed · **Statut** : Corrigé
- **Constat** : un disque plein ou un plantage pendant l'écriture tronquait le fichier : marque-pages, récents, clé API, disposition de la colonne d'icônes ou macro perdus (un JSON illisible fait repartir des valeurs par défaut).
- **Correction** : `config_manager.write_json_atomically(path, data)` (bibliothèque standard seule) — temporaire du même dossier, `fsync`, `os.replace` ; utilisé par `save_config`, `_write_icon_toolbar_config`, `macro_engine.save_macro`. Coût mesuré : quelques millisecondes.
- **Tests** : `tests/test_config_manager.py`.

### P3-3 · `os.replace` remplace l'objet fichier : identité perdue

- **Certitude** : Possible · **Statut** : Corrigé
- **Constat** : date de création, attributs, droits d'accès et flux annexes perdus ; un CBZ atteint par un lien symbolique devenait un fichier ordinaire.
- **Correction** : `utils._replace_keeping_identity` passe par `ReplaceFileW` quand la destination existe (repli sur `os.replace` si le volume ne le permet pas ; si `ReplaceFileW` a déjà retiré la destination de son nom, le temporaire, seul contenu complet, prend sa place) ; `replace_file_atomically` écrit dans la cible d'un lien symbolique. Les liens durs restent rompus (inévitable sans écriture en place).
- **Tests** : `tests/test_utils_atomic_write.py` (date de création et attribut caché conservés, lien symbolique — sauté si Windows n'autorise pas leur création).

### P3-4 · Aucune protection contre la réentrance pendant l'écriture d'un enregistrement

- **Certitude** : Possible · **Statut** : Corrigé
- **Constat** : `_write_document_with_progress` traite les événements (`processEvents`) pour garder l'application utilisable ; un second Enregistrer lançait une écriture imbriquée du même fichier, et une suppression changeait la liste en cours d'écriture.
- **Correction** : l'écriture s'inscrit comme opération en cours du document (`begin_operation`/`end_operation` dans un `finally`) : les commandes de P2-5 sont bloquées pendant l'écriture ; la navigation reste libre.
- **Tests** : `tests/test_operation_running.py` (verrou actif pendant l'écriture, libéré après un échec).

### P3-5 · Aucune relecture du CBZ produit avant de supprimer la source

- **Certitude** : Possible · **Statut** : Corrigé
- **Constat** : seule l'absence d'exception comptait ; un CBZ abîmé à l'écriture (disque défaillant, support amovible retiré) passait pour réussi, et l'original, seule copie intacte, partait à la Corbeille.
- **Correction** : `utils.verify_written_cbz(path, expected_count)` — `ZipFile.testzip` (CRC de chaque fichier) et nombre de fichiers ; échec → `WrittenFileCheckError` (texte traduit `messages.errors.written_file_check_failed`, détail `written_file_count`), original gardé. Appelée avant chaque suppression de source : Enregistrer sous, Appliquer (CBR/CB7/CBT/EPUB et PDF), les cinq lots de conversion (`_cbz_verified`, qui supprime le CBZ défectueux), l'import de métadonnées, la Bibliothèque. Les fenêtres d'erreur jouent le cri de Wilhelm (accord de l'utilisateur).
- **Tests** : `tests/test_utils_atomic_write.py` (CBZ sain, nombre faux, membre corrompu, CBZ tronqué, dossiers non comptés). Le cas ne se provoque pas dans l'application : vérification manuelle du chemin normal seulement.

## P4 — Maintenabilité

### P4-1 · Six lecteurs d'archives aux règles divergentes

- **Statut** : **Traité** (version 1.10.3).
- **Constat** : attribut 7z, filtre d'extensions du CBT, aplatissement en nom de base, lecture ZIP par nom, tri — cause de P0-1, P0-3, P1-3, P1-4, P2-1. Pendant de l'Audit 1, P4-1 (trois écrivains).
- **Fait** : chaque divergence qui perdait des pages a été corrigée (voir ces constats) ; nouveau module sans Qt `archive_names.py` (`tar_entry_name`), utilisé par l'ouverture, l'ajout, le lot CBT et l'import de métadonnées (voir C-8).
- **Fait ensuite (version 1.8.11)** : la Bibliothèque (`library_db.py` → `_comicinfo_lookup`, appelée par `_has_comicinfo_in_archive` et `_read_comicinfo_from_archive` ; `_count_pages`) suit les règles de l'ouverture : ZIP ouvert par `open_zip`, premier `ComicInfo.xml` de la racine (`comic_info.is_comic_info_name`, nom TAR passé par `tar_entry_name`), membres lus par leur objet d'archive et non par nom, dossiers et liens TAR non comptés comme pages. Avant, un CBZ à deux `ComicInfo.xml` homonymes faisait cataloguer le second (l'ouverture retient le premier) et le `./ComicInfo.xml` d'un CBT n'était pas reconnu. Vérifié sans Qt sur des archives construites pour l'occasion.
- **Constaté ensuite, corrigé (version 1.8.11)** :
  - la Bibliothèque lisait le `ComicInfo.xml` sans la limite `MAX_MEMBER_SIZE`, définie dans `archive_loader.py`, qui importe Qt, alors que `library_db` est testé sans Qt : une archive piégée avec un `ComicInfo.xml` énorme épuisait la mémoire pendant le scan. La constante est déplacée dans `archive_names.py` (sans Qt, source unique, importée par `archive_loader.py` et par `entries.py`, dont les deux copies en dur de la même valeur sont supprimées) ; `library_db._comicinfo_lookup` contrôle la taille annoncée avant la lecture (`_check_comicinfo_size`), et le comic est catalogué sans métadonnées. Les trois tests qui extrayaient la constante par AST depuis `archive_loader.py` (`test_archive_member_reading`, `test_7z_member_extraction`, `test_batch_metadata_save`) la reçoivent d'`archive_names`. Test : `tests/test_library_db.py` (`test_comicinfo_beyond_the_size_limit_is_not_read`).
  - `comic_info.read_comic_info` ouvrait le ZIP par `zipfile.ZipFile` direct et ne reconnaissait pas le `./ComicInfo.xml` d'un CBT : il passe maintenant par `open_zip` et `tar_entry_name`, comme l'ouverture du comic. Sans effet visible aujourd'hui (son seul appelant, `virtual_library_panel`, n'ouvre que des CBZ, et le nom `ComicInfo.xml` est en ASCII) : règles alignées pour un appelant futur. Test : `tests/test_comic_info.py` (`test_read_comic_info_follows_the_rules_of_opening`).
- **Fait ensuite (version 1.10.3)** : les lecteurs de membres (`_zip_member_reader`, `_tar_member_reader`, `_tar_info_read`, `_rar_read`, `_read_7z_file`, `_list_7z_files`, `_check_member_size`, `AlteredMemberError`…) quittent `archive_loader.py` pour un module sans Qt, `archive_members.py`, à l'identique (définitions comparées une à une) ; `archive_loader.py` les réimporte sous les mêmes noms. Les tests les extraient de ce module (`ast_loader.load`, ou `load_from` avec `create_page_entry`). 2688 tests.
- **Fait ensuite (version 1.10.3)** : une seule clé de tri naturel, `archive_names.natural_key` : celle de l'ouverture (nom sans extension), avec l'extension en départage (`01.jpg` avant `01.png`, décision de l'utilisateur, alors que deux tests protégeaient l'ordre écrit pour ces noms : ils suivent la nouvelle règle, et des pages placées `02.png` puis `02.jpg` font poser la question de l'ordre à l'enregistrement). Elle ne prend plus `²` pour un chiffre : une page nommée `p1².jpg` faisait refuser toute l'archive (`isdigit` l'accepte, `int` le refuse). `archive_loader._natural_sort_key` et `non_image_sorting._natural_key` sont cette fonction, sous leur ancien nom ; `archive_names._natural_key` (EPUB, noms aplatis des lots) est supprimée. Garde-fou contre une copie locale : `test_no_other_natural_sort_key_for_file_names`. Même défaut corrigé dans le tri des colonnes des tableaux ComicVine (`_NaturalSortItem`, `isdecimal` au lieu d'`isdigit`, `tests/test_comicvine_table_sort.py`). 2698 tests.
- **Fait ensuite (version 1.10.3) — dossiers de l'archive** : les dossiers qui contiennent des pages étaient déjà visibles et aplatissables pour les quatre formats (la mosaïque les déduit du chemin des pages) ; les entrées « dossier » de l'archive, elles, étaient jetées à l'ouverture pour tous les formats (gardées seulement à l'ajout d'un CBZ ou d'un CBR) et jamais écrites à l'enregistrement : un dossier vide disparaissait sans avertissement. Décision de l'utilisateur, « un dossier vide est un dossier » : il reste jusqu'à l'aplatissement. Gardé à l'ouverture et à l'ajout pour les quatre formats (`archive_loader.folder_entry`, jamais lu, nom piégé avec « . » ou « .. » refusé ; `archive_members._list_7z_members`, `_tar_dir_names`), affiché (`get_visible_entries_qt`), écrit à l'enregistrement et par la conversion de la Bibliothèque (`utils.cbz_folders`, hors du compte des fichiers contrôlés), compté pour les blocages (`PanelWidget._has_subdirectory_structure`), jamais sélectionné (Inverser la sélection le sélectionnait), recopié par l'import de métadonnées en lot qui convertit un CBR, CB7 ou CBT puis le supprime (`_write_folder`, nom contenu comme les fichiers). Les lots de conversion continuent d'aplatir tout, dossiers vides compris (décision de l'utilisateur). Tests : `tests/test_archive_folders.py` et ajouts à `test_7z_member_extraction`, `test_import_merge_worker`, `test_error_reporting`, `test_panel_save_write`, `test_library_file_writes`, `test_batch_metadata_save`. 2729 tests.
- **Fait ensuite (version 1.10.3) — couvertures et vignettes** : la couverture de la Bibliothèque, celle de l'import de métadonnées (CBR/CB7/CBT) et la vignette de la recompression étaient choisies par un tri simple ou sur le seul nom de fichier, et pouvaient désigner une autre page que la première ; la Bibliothèque lisait la sienne par nom (dernier homonyme), sans limite de taille pour CBZ/CBR/CBT, liens TAR compris. Une seule fonction, `archive_members.first_page` : la première page de l'ouverture, format d'après le contenu, lue par les lecteurs communs. EPUB de la Bibliothèque : couverture déclarée gardée, repli sur `first_page`, lecture par `ZipInfo` après contrôle de la taille. Tests : `tests/test_first_page.py` ; fuzzing : cibles zip et tar (`_check_first_page`). 2739 tests.
- **Fait ensuite (version 1.10.3) — lecteur d'archive commun** : `archive_members.open_archive` (`ArchiveReader`, `ArchiveMember`), sans Qt, seul endroit où la liste et la lecture des membres d'une archive sont écrites : fichiers et dossiers dans l'ordre de l'ouverture (nom TAR sans « ./ » rangé sans lui, décision de l'utilisateur), lecture par l'objet d'archive, liens TAR écartés, limite de taille. Il remplace les branches par format de l'ouverture (`LoadWorker._read_members`, commune à l'ouverture d'une ou de plusieurs archives, sur autorisation de l'utilisateur : le skill les disait dupliquées volontairement), de l'ajout (`ImportMergeWorker`), des trois lots de conversion et de leurs vignettes, de l'import de métadonnées (chargement et une seule branche de recopie CBR/CB7/CBT), de la Bibliothèque (ComicInfo.xml, compte des pages, éditeur de ComicInfo.xml, panneau virtuel, qui suit désormais l'ordre de l'ouverture) et de `comic_info.read_comic_info`. Restent hors du lecteur, voulu : la recompression et la réécriture du ComicInfo.xml par la Bibliothèque, qui recopient chaque membre ZIP avec son `ZipInfo`. `_zip_member_reader`, `_tar_member_reader`, `_tar_dir_names` et `_list_7z_files` supprimés. **Trouvé par le fuzzing pendant ce travail, corrigé** : deux fichiers de même nom dans un RAR recevaient le contenu du second (rarfile, et UnRAR, désignent un membre par son nom, même quand on lui passe son `RarInfo`) — le premier était perdu à l'enregistrement, et un lot de conversion supprimait ensuite le CBR. `_rar_read` refuse un tel nom ; le lecteur commun lit ces fichiers, et seulement eux, en extrayant le CBR dans un dossier temporaire (`UnRAR x -or`) et en retrouvant chacun par son contenu (taille et CRC32), jamais par le nom produit, qu'UnRAR choisit selon les collisions (`_RarExtraction` ; noms qui sortiraient du dossier et fichiers trop grands refusés avant toute écriture). Tests : `tests/test_archive_reader.py`, adaptations des tests de l'ouverture, de l'ajout, des lots, de l'import de métadonnées et de la Bibliothèque ; fuzzing : `fuzz/fuzz_files.py` lit les archives comme `LoadWorker._read_members` (`_read_like_the_loader`). 2752 tests. **Constaté, non corrigé** (hors du sujet) : une image piégée de 24 × 2 097 168 pixels (sous la limite de 500 millions) fait réserver environ 800 Mo à Pillow pour son décodage (cible chaîne du fuzzing).

### P4-2 · Snapshot d'historique en liste blanche de 7 champs

- **Statut** : Corrigé (par la correction de P1-2 : liste d'exclusions `_NOT_IN_META`, tout nouveau champ est conservé par défaut).

### P4-3 · États mémorisés par position de page

- **Statut** : Corrigé.
- **Constat** : originaux des trois outils (P1-1), et aussi le travail non validé de la visionneuse (`_crop_by_page`, `_straighten_by_page`, `_text_blocks_by_page`, `_shapes_by_page`, `_pasted_images_by_page`, `_transp_work_img_by_page`) et `current_idx`. Vérifié : la visionneuse est non modale, la mosaïque du même panneau reste modifiable pendant qu'elle est ouverte.
- **Correction** : `image_viewer_qt.py` → `_PageWorkStore` (accès par position, rangement par clé de page, oubli du travail d'une page retirée) pour les six magasins ; `ImageViewer.current_idx` devient une propriété qui suit la page par sa clé ; `sync_image_viewers_with_document(state)`, appelée par `MosaicCanvas.render_mosaic`, ferme sans confirmation une visionneuse dont la page a été retirée du document (son travail visait une page qui n'existe plus).
- **Tests** : `tests/test_viewer_page_work.py` ; parcours complet testé manuellement (recadrage en attente sur la page 4, suppression de la page 1, validation sur la bonne page ; fermeture à la suppression de la page affichée).

### P4-4 · Les écrivains n'avaient aucune notion de « page obligatoire » ; la garde ne couvre pas `except: pass` hors boucle

- **Statut** : **Corrigé** (garde des `except: pass` ajoutée en version 1.8.11, voir « Avancement » et « Garde ajoutée » ci-dessous).
- **Fait** : `cbz_members` refuse toute page sans données (P0-5).
- **Reste** : étendre la garde de l'Audit 1, P4-4 aux `except Exception: pass` (plusieurs centaines dans `modules/qt/`, dont certains légitimes). Reporté à la même session que P4-1.
- **Avancement (version 1.8.11)** : recensement des `except` larges (`Exception`, `BaseException`, `except:` nu) dont le seul contenu est `pass`, dans `modules/qt/` et `MosaicView.py` : 441 `except` larges, dont 149 de ce type. Chacun a été relu dans sa fonction et classé :
  - **sans conséquence** (fermeture d'un objet détruit juste après, déconnexion d'un signal, nettoyage de temporaires, ouverture de l'Explorateur, son, barre de titre Windows, liste des récents…) — marqué par un commentaire `# sans conséquence : <raison>` sur la ligne du `pass` ;
  - **repli** (une valeur de repli prend le relais sans perte : vignette ou icône par défaut, dimensions ou type inconnus, page écrite telle quelle, configuration par défaut, police précédente…) — marqué `# repli : <raison>`, préfixe qui désigne aussi les endroits où un futur journal des erreurs aurait un intérêt ;
  - **à corriger** (l'utilisateur devrait être prévenu) — 14 sites, laissés sans marque : suppression de l'original échouée dans l'import de métadonnées en lot (`batch_metadata_dialog_qt._save_state_for_file`), images non téléchargées dans l'import web (`web_import_qt`, worker de téléchargement, 2 sites), GIF animé tronqué à sa modification (`AnimatedGifDialog.__init__`), `<Pages>` et `MosaicViewTrace` perdus à l'édition d'un ComicInfo.xml illisible (`comicinfo_dialog_qt._build_xml_bytes`), message de succès malgré des copies échouées (`user_guide_qt`, 3 exports) ou un effacement échoué (`panel_widget._clear_config_file`, `_clear_clipboard_files`, 3 sites), ComicInfo.xml illisible sans explication (`archive_loader` → `_on_finished`, `panel_widget._reload_comicinfo_metadata`), conversion de mode d'image refusée sans message (`image_processing_qt.apply_adjustments`).
  135 sites sont marqués (aucun changement de comportement).
- **Reste ensuite** : corriger les 14 sites, un par un après validation de l'utilisateur ; puis un test de garde qui refuse tout `except` large réduit à `pass` sans l'un des deux marqueurs.
- **Corrigés (version 1.8.11)** :
  - `batch_metadata_dialog_qt._save_state_for_file` — original d'une conversion impossible à supprimer : la raison est rendue par la fonction, transmise par `_SaveWorker.done(str)`, et `_on_save_done` (thread de l'interface) compte le fichier comme traité et l'ajoute aux erreurs du lot (nouvelle clé `messages.errors.batch_source_not_deleted`, traduite dans toutes les langues et vérifiée en mode « par clés » du skill `verify-translation`), comme les conversions par lot. Tests : `tests/test_batch_metadata_save.py` (`test_conversion_reports_original_that_could_not_be_deleted`, `test_conversion_with_original_deleted_reports_nothing`).
  - `web_import_qt._DownloadWorker.run` (2 sites) — images manquées de l'import web : chaque échec est rangé (`not_downloaded` avec le message réseau, `too_large`, `not_image`) et émis avec les entrées (`finished(new_entries, failures)`) ; `WebDownloadController._on_finished` ouvre la fenêtre « Fichiers ignorés » quand des images ont été ajoutées et d'autres manquées (rien après une annulation ou si le document a changé ; le cas « aucune image » garde son message). Nom affiché par `_url_display_name` : jamais l'adresse entière, qui peut porter un identifiant et un mot de passe. Trois clés `messages.warnings.files_ignored.web_*`, traduites et vérifiées (mode « par clés »). Test : `tests/test_web_import_limits.py` (`test_missed_image_name_never_contains_credentials`).
  - `animated_gif_dialog_qt` — extraction des images d'un GIF animé à modifier : déplacée dans `_extract_gif_frames`, qui rend les images lues et l'arrêt de la lecture ; `show_animated_gif_dialog` l'appelle avant d'ouvrir la fenêtre : aucune image lue → la fenêtre ne s'ouvre pas (message) ; lecture arrêtée → message « {read} images sur {total} » par-dessus la fenêtre. Sauter l'image fautive a été écarté après essai sur des GIF abîmés : Pillow ne peut pas atteindre les images suivantes, qui ne contiennent de toute façon souvent que les différences avec la précédente. Le cas se produit surtout par manque de mémoire, un GIF tronqué étant déjà refusé au chargement. Trois clés `dialogs.gif_animated.read_error_*`, traduites et vérifiées. Test : `tests/test_gif_frame_extraction.py`.
  - `comicinfo_dialog_qt._build_xml_bytes` — le `pass` n'était que le dernier maillon : le formulaire de modification s'ouvrait vide, sans explication, quand le ComicInfo.xml existant était illisible, et l'enregistrer remplaçait tout son ancien contenu. `_populate_from_entry` repère maintenant ce cas (`_existing_xml_unreadable`) et `show_comicinfo_edit_dialog` affiche un message par-dessus le formulaire (enregistrer remplace tout, fermer sans enregistrer garde l'ancien contenu ; pas de mention d'Annuler, absent quand la Bibliothèque réécrit directement le CBZ). Le `pass` de `_build_xml_bytes` devient un repli marqué. Deux clés `comicinfo.unreadable_*`, traduites et vérifiées. Test manuel seulement (fenêtre Qt).
    Constaté au passage et corrigé avec l'accord de l'utilisateur : même lisible, le ComicInfo.xml perdait à l'enregistrement du formulaire les balises que celui-ci ne gère pas (ajoutées par d'autres logiciels), et toute réécriture (`_serialize_comic_xml`) aplatissait en texte seul celles qui ont des attributs ou des sous-balises. Le formulaire les recopie désormais (`comic_info.unmanaged_elements`), et l'écriture les reproduit fidèlement (`_element_lines`). Tests : `tests/test_comic_info.py` (3 tests).
  - `user_guide_qt` (3 sites : `export_tengwar_fonts`, `export_wilhelm_scream`, `save_all_icons`) — copies échouées avalées : succès annoncé sans mentionner les fichiers manquants, échec complet présenté comme « aucun fichier trouvé ». Les trois boucles identiques sont remplacées par `_copy_resource_files` (copiés + échecs avec leur raison) et `_report_export` (succès, plus fenêtre « Fichiers ignorés » si une partie a échoué ; erreur avec la vraie raison si tout a échoué). L'écrasement sans question d'un fichier de même nom dans le dossier choisi est gardé, par décision de l'utilisateur. Une clé `messages.warnings.files_ignored.not_copied`, traduite et vérifiée. Test : `tests/test_resource_export_copy.py`.
  - `panel_widget._clear_config_file`, `_clear_clipboard_files` (3 sites) — « effacé avec succès » affiché malgré un échec. Chaque échec est relevé, et `_show_clear_result` affiche soit le succès, soit le nombre d'éléments restants avec la première raison. Même défaut, ajouté à la demande de l'utilisateur, sur « Effacer les fichiers temporaires » : `temp_files.cleanup_all_temp_files` rend maintenant ses éléments non effacés (ses deux `pass` marqués « sans conséquence » à l'étape de marquage le restent pour le nettoyage automatique de la fermeture, qui ignore ce retour, mais pas pour le bouton). Quatre clés `help.config_*`, traduites et vérifiées. Test : `tests/test_temp_files_logs.py` (`test_cleanup_reports_what_could_not_be_deleted`).
  - `archive_loader` → `_on_finished`, `panel_widget._reload_comicinfo_metadata` (2 sites) — à la relecture, ces `pass` n'attrapent qu'une erreur inattendue : un ComicInfo.xml illisible ne lève rien, sa lecture rend « pas de métadonnées », et l'onglet Métadonnées disparaissait sans explication. Correction : `comic_info.comic_info_unreadable` (déduit de l'état : ComicInfo.xml présent, aucune métadonnée lue) et `shows_metadata_tab`, utilisée par `TabBar.update` et `PanelWidget._sync_tabs_with_document` ; l'onglet reste affiché et `MetadataTab.refresh` y place un message et le bouton Modifier. Les deux `pass` deviennent des replis marqués. Une clé `tabs.comicinfo_unreadable`, traduite et vérifiée. Test : `tests/test_comic_info.py` (`test_unreadable_comicinfo_still_shows_the_metadata_tab`).
  - `image_processing_qt.apply_adjustments` — conversion de mode d'image refusée sans message. Toutes les conversions possibles vers les modes de l'outil ont été essayées avec Pillow : seul un mode réellement rencontré échoue, `LAB` (TIFF CIELab) vers L, LA, CMYK, P et 1 bit. `_convert_mode` passe alors d'abord par RGB (`image_ops._to_writable_mode`) ; un refus restant n'est plus avalé et s'affiche par le message existant de l'outil (`messages.errors.image_mode_failed`). Aucune nouvelle clé. Test : `tests/test_image_formats.py` (`test_cielab_image_converts_to_every_image_mode`, 7 cas).
  Les 14 sites à corriger le sont tous : il ne reste dans `modules/qt/` et `MosaicView.py` aucun `except` large réduit à `pass` sans l'un des deux marqueurs (136 sites marqués).
- **Garde ajoutée (version 1.8.11)** : `tests/test_check_no_silent_pass.py` échoue sur tout `except` large (`Exception`, `BaseException`, `except:` nu, tuple qui en contient un) réduit à `pass` dont la ligne ne porte pas `# sans conséquence : <raison>` ou `# repli : <raison>` ; un second test vérifie le détecteur sur des cas construits (marqué, non marqué, commentaire libre, marqueur sans raison, exception étroite). Règle inscrite dans `CLAUDE.md`. **P4-4 : Corrigé.**
- **Complément (version 1.8.11) — journal des erreurs inattendues** : les erreurs que rien ne rattrape (exception non interceptée, y compris dans un slot Qt ou un thread, et plantage natif) ne laissaient aucune trace dans l'exécutable, qui n'a pas de console (`sys.stderr` vaut `None`), et se perdaient dans le terminal en mode développement. `modules/qt/error_log.py` (sans Qt), lancé par `MosaicView.main` (`start`), installe `sys.excepthook`, `threading.excepthook` et `faulthandler` vers un fichier par session dans `%APPDATA%\MosaicView\errors` (rien n'est écrit sans erreur ; 10 jours, 20 fichiers, 1 Mo par session au plus ; écriture forcée sur le disque à chaque trace), dans les deux modes, le terminal recevant toujours la trace. Consultation : fenêtre `error_log_dialog_qt` (menu « À propos » de la barre de menus et du menu contextuel du canvas vide, section Configuration du mode d'emploi), qui affiche tous les journaux du plus récent au plus ancien, les copie ou les envoie par mail (presse-papiers puis `mailto:`). Les sites marqués `# repli :` restent sans trace : ils ne cachent qu'une valeur par défaut, et le journal ne garde que les erreurs inattendues. Tests : `tests/test_error_log.py` (7). Détail : skill `config-storage`.

### P4-5 · Trois implémentations de « mettre à la Corbeille »

- **Statut** : Corrigé.
- **Constat** : `file_operations_qt._safe_delete` et `PanelWidget._safe_delete_file` se repliaient sur une **suppression définitive** si send2trash manquait ; l'import de métadonnées avait son propre repli `SHFileOperationW` ; la Bibliothèque appelait send2trash directement.
- **Correction** : `utils.send_to_trash(path)`, seule implémentation (send2trash, repli `SHFileOperationW` avec `FOF_ALLOWUNDO`, `OSError` si le fichier n'a pas été déplacé, jamais de suppression définitive à la place).
- **Tests** : `tests/test_check_single_trash.py` (garde AST : aucun import de send2trash ni appel `SHFileOperationW` hors `utils.py`).

---

## Constats ajoutés pendant les corrections

| # | Priorité | Constat | Correction | Tests |
|---|---|---|---|---|
| **C-1** | P2 | `DuplicateFilenameDialog` ne suivait ni le thème ni `get_current_font()` (un `font-size` de stylesheet écrasait la police) ; son texte parlait de « doublons » et de « problèmes dans certains lecteurs », alors que trois fichiers ou plus peuvent porter le même nom et que la vraie conséquence était une perte de page. | `_retranslate` réapplique thème, police et hauteur du message ; texte réécrit dans toutes les langues (« tous ces fichiers sauf le premier recevront un suffixe (_2, _3…) »). | Manuel |
| **C-2** | P2 | En corrigeant P0-5 : une page illisible apparaissait à la fois dans « Images corrompues » et « Fichiers ignorés », deux fenêtres superposées. | `_attach_read_errors` rattache l'erreur à la page (raison technique dans l'info-bulle) ; seule « Images corrompues » s'affiche. | `test_archive_member_reading.py` |
| **C-3** | P0 | Un TIFF multipage **contenu dans une archive** n'apparaissait que comme une seule page : ses autres pages n'étaient ni visibles, ni copiables, ni déplaçables une à une, et les lecteurs de BD n'en montrent que la première. | **Décision définitive de l'utilisateur, inscrite dans `CLAUDE.md`** : à l'ouverture ou à l'ajout d'une archive, chaque page devient une page du comic, en restant un TIFF (`entries.expand_multipage_tiffs`, `split_multipage_tiff_pages` : compression, DPI et profil ICC conservés ; un TIFF non découpable reste entier). Les conversions par lot ne découpent pas (décision de l'utilisateur). | `test_tiff_pages.py` |
| **C-4** | P0 | Enregistrer sous sur un fichier ouvert non-CBZ (CBR…) avec son propre nom : le CBR était remplacé par un CBZ gardant l'extension `.cbr`, l'original perdu (cas réel de P2-9, trouvé par les messages de diagnostic). | Refus dans `save_as_cbz` (voir P2-9). | Manuel |
| **C-5** | P2 | Entrer dans un sous-dossier pendant « Enregistrer sous » faisait échouer l'enregistrement (« Internal C++ object (QGraphicsTextItem) already deleted ») : la reconstruction de la mosaïque détruisait le texte rouge « Sauvegarde X% ». Défaut antérieur à l'audit, révélé par le test de P3-4. | `_SavingOverlay` vérifie que son texte existe encore et le recrée sinon. | Manuel (confirmé par messages de diagnostic) |
| **C-6** | P2 | Enregistrer par-dessus un fichier en lecture seule affichait le message brut de Windows (« [WinError 5] Accès refusé »), dans la langue de Windows et non celle de l'application. | `ReadOnlyFileError` (sous-classe de `PermissionError`, texte `messages.errors.file_read_only` traduit à chaque affichage, dans toutes les langues). | `test_utils_replace_retry.py` |
| **C-7** | P3 | Le changement de thème ralentissait au fil de la session (jusqu'à 4,9 s mesurées) : `QMenu.clear()` et `QMenuBar.clear()` ne détruisent pas les sous-menus, qui s'accumulaient (18 → 45 menus cachés) et que Qt restylait à chaque changement. Mesures : le reste du coût vient de la Bibliothèque cachée (~770 widgets), gardée vivante volontairement — non modifiée (décision de l'utilisateur). | `menubar_qt._delete_submenus` avant chaque repeuplement d'un menu et chaque reconstruction de la barre ; nombre de menus stable (17 à 20) après correction. | Manuel (mesures avant/après) |
| **C-8** | P2 | Lot CBT → CBZ et import de métadonnées en lot : membres TAR enregistrés sous `./page.jpg` écrits tels quels ; le CBZ produit avait un faux sous-dossier « . » à aplatir avant tout enregistrement (divergence avec l'ouverture, qui normalisait déjà). | `archive_names.tar_entry_name`, partagé par tous les lecteurs. | `test_batch_metadata_save.py` |

**Non reproduit** : un message Qt « Ambiguous shortcut overload: Ctrl+Z » vu une fois par l'utilisateur ; un diagnostic a été installé, le message n'est jamais réapparu, et le diagnostic a été retiré.

---

## Opérations sans problème trouvé

*No issue found after code analysis and reproduction* pour :

- **Remplacement atomique** : Appliquer `.cbz`, Enregistrer sous, création de CBZ, sélection, export vers un dossier, recompression, Bibliothèque et lots passaient tous par `replace_file_atomically` ou `_interruptible_zip_writer` ; `_check_disk_space` présent dans les panneaux ; ailleurs, un disque plein laisse l'original intact.
- **Fermeture au pire moment** : soit l'ancien fichier, soit le nouveau, jamais un fichier partiel ; un plantage entre le renommage et la suppression de la source laisse les deux (seul résidu : un temporaire, P3-1).
- **Lots CBR/CB7/CBT/PDF** : page en échec → CBZ jeté et source gardée ; nom de destination libre ; mélange de réussites, d'échecs et d'une interruption : chaque source n'est supprimée qu'après sa propre réussite (hors P0-1 et P0-4).
- **Suppression, découpe, jointure, conversion, aplatissement** : pages désignées par identité, état sauvegardé avant et après.

## Fausses pistes écartées

- Le trio d'outils (profondeur de couleur, effets, mode d'image) ne peut pas changer une page JPEG de format : les choix incompatibles sont grisés.
- Les noms générés par la renumérotation automatique du lot PDF sont toujours uniques (3000 cas aléatoires testés).
- L'annulation d'une rotation fait bien son retour arrière (`_finish_cancel`).
- Les fichiers du presse-papiers sont conservés 12 h à la fermeture.
- La lenteur du changement de thème ne venait pas de l'écriture atomique de la configuration (P3-2) : 3 à 15 ms mesurées par enregistrement.

---

## Missing tests

**Recommandés par l'audit et ajoutés** (suite passée de 490 à 558 tests) :

| Fichier | Couvre |
|---|---|
| `test_7z_member_extraction.py` | P0-1 |
| `test_batch_metadata_save.py` | P0-2, P1-3, P2-2, C-8 |
| `test_batch_unique_flat_name.py`, `test_batch_copy_pages.py` | P0-3, P2-1 |
| `test_batch_zip_writer.py` | P0-4, P2-2 |
| `test_utils_atomic_write.py` | P0-5 (`cbz_members`), P1-3, P3-1, P3-3, P3-5 |
| `test_archive_member_reading.py` (nouveau) | P0-5, P1-3, P1-4, C-2 |
| `test_undo_redo_keys.py` | P1-1, P1-2 |
| `test_tiff_pages.py` | C-3 |
| `test_operation_running.py` | P2-5, P3-4 |
| `test_config_manager.py` | P3-2 |
| `test_utils_replace_retry.py` | C-6 |
| `test_viewer_page_work.py` (nouveau) | P4-3 |
| `test_check_single_trash.py` (nouveau) | P4-5 (garde) |

**Toujours manquants** (code non exécutable sans Qt en l'état) :

- refus d'enregistrer une page sans données dans les fenêtres d'enregistrement (`_check_pages_have_data`) ;
- refus d'une destination égale à l'original (P2-9, C-4) ;
- relecture avant suppression dans les fins différées (`_after_save_as`, `_after_cbz_converted`, Bibliothèque) ;
- recréation du texte « Sauvegarde X% » (C-5) et destruction des sous-menus (C-7) ;
- fermeture de la visionneuse quand sa page est retirée (`_sync_with_document`) ;
- commandes grisées pendant une opération (seule l'existence des clés est vérifiée).

## Recommended fixes

Tous les correctifs P0 et P1 recommandés ont été appliqués, puis les P2 retenus par l'utilisateur, tous les P3, et P4-2, P4-3 et P4-5. Restent ouverts :

1. **P4-1** — une seule source de règles pour lire les archives : traité en 1.10.3 (lecteur commun `archive_members.open_archive`).
2. **P4-4** — garde contre les `except Exception: pass` hors boucle : corrigé en 1.8.11 (sites relus et marqués, 14 sites corrigés, test de garde `test_check_no_silent_pass.py`).
3. **P2-3, P2-8** — non corrigés par décision de l'utilisateur ; **P2-10** — comportement de Windows, annoncé d'avance depuis la version 1.10.3 (avertissement dans les fenêtres qui proposent la Corbeille). P2-6 corrigé ensuite (version 1.10.0).
4. **Coût de la Bibliothèque cachée au changement de thème** (C-7) — laissé tel quel : la fenêtre est gardée vivante volontairement.

---

# Audit 3 — Machines à états et transitions impossibles (version 1.8.8)

- **Période** : octobre 2026 (audit, puis corrections intégrées à la version 1.8.8, pas encore publiée au moment des corrections).
- **Objet** : reconstruire les machines à états implicites de l'application (document d'un panneau, chargement, opération en arrière-plan, producteurs de pages asynchrones, historique et indicateur « modifié », sauvegarde, fermeture, visionneuse, macro, double panneau, Bibliothèque, lots) et rechercher les états incohérents ou impossibles : document fermé mais encore utilisé, opération annulée dont le résultat s'applique quand même, historique qui ne correspond plus au contenu, action appliquée au mauvais objet ou au mauvais panneau.
- **Méthode** : lecture du code réel (`MosaicView.py`, `modules/qt/`), de ce fichier (audits 1 et 2) et des tests ; reconstitution des états à partir des drapeaux, références `None`, workers, compteurs (`doc_generation`) et fermetures de dialogues ; recherche des transitions qui contournent les gardes existantes. Aucune reproduction dans l'application pendant l'audit (Qt non lancé) ; corrections ensuite, testées par l'utilisateur dans l'application.
- **Code de référence** : MosaicView 1.8.8 (état du dépôt, qui contient les corrections des audits 1 et 2 — la demande d'audit parlait de 1.8.7).

## Executive summary

| Priorité | Constats | Certitude | Statut |
|---|---|---|---|
| **P0** — intégrité des données | 2 | 1 Confirmed, 1 Very likely | 2 corrigés |
| **P1** — intégrité de l'état ou du contexte | 6 | 4 Confirmed, 2 Very likely | 6 corrigés |
| **P2** — état fonctionnel incorrect | 7 | 4 Confirmed, 1 Very likely, 2 Possible | 7 corrigés (P2-1 avec P0-1, les six autres dans un second temps) |
| **P3** — robustesse | 4 | 3 Confirmed, 1 Possible | 4 corrigés (dans un troisième temps) |
| **P4** — maintenabilité | 3 | — | Non traités |
| **Constats ajoutés pendant les corrections** | 9 | Confirmed | 9 corrigés |

**Machines à états identifiées** : document d'un panneau (`AppState` : `current_file`, `images_data`, `modified`, `doc_generation`, `disk_signature`, `history`/`history_index`, `running_operations`), chargement (`ArchiveLoader._worker`, `PdfLoader._worker`/`_process`, `_pending_load_paths`, `_image_worker`, `canvas._loading`), opération en arrière-plan (rotation, miroir, redressage automatique, redimensionnement, conversion, écriture d'un enregistrement), producteurs de pages asynchrones (numérisation, import web, fusion d'archive ou de PDF, ajout d'images, ComicVine, fichier modifié par un programme externe), sauvegarde et sa confirmation non modale, fermeture et ses fenêtres, visionneuse (`_PageWorkStore`), macro (enregistrement, lecture), double panneau, Bibliothèque (base, chargement de la liste, scan), import de métadonnées en lot, lots.

**Transitions les plus sensibles**

1. Une opération en cours pendant qu'autre chose modifie le document : fin d'un producteur asynchrone, ou validation d'une fenêtre non modale ouverte avant l'opération. Le verrou des audits précédents (Audit 1, P1-1 ; Audit 2, P2-5) n'était vérifié qu'à l'entrée des commandes.
2. L'annulation de cette opération, qui restaurait le sommet de l'historique (ou `modified` d'avant) en effaçant ce qui s'était passé entre-temps.
3. Une confirmation destructive appliquée à l'objet courant au moment du clic, et non à l'objet annoncé.
4. Un chargement remplaçant (archive, PDF) pendant lequel d'autres sources écrivaient dans la liste de pages qu'il allait remplacer.

**Causes communes** : il n'existait pas de notion unique d'« activité en cours sur ce document » (neuf drapeaux distincts, chacun connu d'une partie du code), et les fins différées ne refaisaient pas toutes les mêmes contrôles. C'est le prolongement de la cause « fin d'opération différée qui ne vérifie pas que le contexte n'a pas changé » de l'Audit 1, et de son P4-2 (convention « état avant et après » non imposée), qui reste ouvert.

**Solidité constatée** : `doc_generation` capturé par toutes les opérations asynchrones ; à la fermeture d'un document, `_close_comic_child_dialogs` ferme toutes les fenêtres dont le panneau est le parent, et toutes traitent leur fermeture comme une annulation, ce qui coupe la quasi-totalité des rappels périmés ; chargement d'archive, macro, fin de sauvegarde (`content_unchanged`) et indicateur « modifié » dans les séquences Ouvrir → Modifier → Enregistrer → Annuler/Refaire.

### Causes communes

| Cause | Constats concernés |
|---|---|
| Verrou d'opération vérifié à l'entrée des commandes seulement | P0-2, P1-1, P1-2 (→ P4-1) |
| Ajout sans état d'historique « après » | P1-3 (→ Audit 1, P4-2) |
| Fin différée qui relit l'objet courant au lieu de l'objet capturé | P0-1, P2-1, P1-5, C-3 (→ P4-2) |
| Donnée rattachée à une position (page ou point d'historique) ou à un nom | P2-3, P2-6 (→ P4-3 ; Audit 2, P1-1) |
| Action concurrente non exclue, ou exclue trop tard | P2-2, P2-7, C-7 |
| Chargement remplaçant sans exclusion des autres producteurs | P1-4, C-1, P3-2 |
| Indicateur unique partagé par des opérations concurrentes (booléen, position d'affichage) | P3-1, C-8 |
| Panneau masqué considéré comme vide | P1-6, C-6 |

---

## P0 — Data integrity

### P0-1 · Bibliothèque : « Supprimer la base » met à la Corbeille la base ouverte au moment de la confirmation, pas celle annoncée

- **Certitude** : Confirmed (code) · **Gravité** : moyenne à haute (Corbeille ; suppression définitive sur un partage réseau ou une clé USB, Audit 2, P2-10) · **Statut** : Corrigé
- **Code** : `library_window.py` → `LibraryWindow._action_delete_db`, `_on_delete_accepted`, `_action_open_db` ; `library_dialogs.py` → `ConfirmDeleteDialog`.
- **Constat** : le dialogue de confirmation (non modal) gardait le chemin de la base uniquement pour l'afficher ; `_on_delete_accepted` relisait `self._db.db_path` à la validation. Rien ne fermait le dialogue quand une autre base était ouverte.
- **Scénario** : base A ouverte → Supprimer la base → sans répondre, ouvrir la base B (bases récentes, ou dépôt d'un `.mvdb`) → Confirmer.
- **Comportement constaté** : `B.mvdb` et `B.mvdb.old` partaient à la Corbeille ; A restait intacte.
- **Attendu** : supprimer A, ou rien si A n'est plus la base ouverte.
- **Correction** : la base visée est capturée au lancement (`db = self._db`) et transmise à la suite ; `_same_db(current, expected)` (même objet, ou même fichier `.mvdb` rouvert, comparé par `is_same_path`) conditionne la suppression. Le test de l'utilisateur a montré qu'un refus silencieux laissait croire la base A supprimée (C-2) : les confirmations liées à la base (`self._db_dialogs`) sont désormais fermées par `_close_db_dialogs()` dès que la base change (création, ouverture, fermeture, suppression).
- **Tests** : `tests/test_library_deferred_db_actions.py` (`_same_db` extraite par AST : même objet, autre base, même fichier rouvert, aucune base). Fermeture de la confirmation : test manuel, validé.
- **Interactions** : Bibliothèque × fenêtres non modales × bases récentes × dépôt de `.mvdb`. Même famille que l'Audit 1, P1-4 (suppression de la sélection présente au clic).

### P0-2 · Annuler une rotation, un miroir, un redressage ou un redimensionnement efface les pages ajoutées pendant le traitement, ou rend « non modifié » un document qui ne l'est plus

- **Certitude** : Very likely (mécanisme établi par le code) · **Gravité** : haute pour une page numérisée (irrécupérable sans renumériser), moyenne sinon · **Statut** : Corrigé
- **Code** : `image_transforms_qt.py` → `_run_transform._finish_cancel` (rollback) ; même schéma dans `deskew_qt.py` ; `resize_dialog_qt.py` → `_start_resize_worker._restore_after_cancel` (`state.modified = modified_before`, `pop_last_state`). Producteurs qui écrivaient sans tenir compte d'une opération : `scan_dialog_qt.py` → `ScanController._on_finished`, `_add_entry_to_mosaic` ; `web_import_qt.py` → `_add_entries_to_mosaic` ; `import_merge_qt.py` → `on_finished` ; `pdf_loading_qt.py` → `import_and_merge_pdf.on_finished` ; `panel_widget.py` → `_start_image_load.on_finished` ; fenêtres ComicVine ; `PanelWidget._on_non_image_file_modified`.
- **Constat** : un producteur n'est pas une opération (`running_operations`) ; sa fin modifiait le document pendant une rotation, et l'annulation de celle-ci supposait que rien d'autre n'avait changé.
- **Scénarios** : (a) numérisation lancée → rotation de 30 pages → la page arrive pendant la rotation → Annuler : le rollback remet `images_data` au sommet de l'historique, pris avant la rotation, sans la page numérisée, qui n'existe dans aucun état. (b) Comic non modifié → fusion d'archive lancée → redimensionnement → la fusion arrive (`modified=True`) → Annuler le redimensionnement : `modified = modified_before = False` ; la fermeture ne demande rien et la fusion est perdue. `pop_last_state` dépilait aussi le sommet courant, éventuellement l'état poussé par une autre action.
- **Attendu** : aucun ajout dans le document tant qu'une opération tourne ; une annulation ne défait que ce que l'opération a fait.
- **Correction** :
  - `AppState.run_when_idle(fn)` (`state.py`) : exécute `fn` tout de suite si aucune opération ne tourne, sinon le range dans `pending_when_idle` avec le `doc_generation` du moment ; `end_operation` les exécute quand la dernière opération se termine, en abandonnant ceux d'un document fermé ou remplacé. `force_close_file` vide la file.
  - Branché sur la numérisation (`_add_scanned_page`), l'import web (`_append_entries`), les fusions d'archive et de PDF (`_append_merged`), l'ajout d'images, les trois écritures ComicVine, le fichier non-image modifié à l'extérieur (`_apply_non_image_modification`), la planche d'une jointure, la renumérotation après la question de la première page, les éditeurs ComicInfo.xml et NFO.
  - `_write_document_with_progress` : un ajout appliqué par l'`end_operation` de son verrou interdit de marquer le document enregistré (C-4).
  - `_restore_after_cancel` ne remet `modified` et ne dépile l'historique que si son sommet est encore celui du lancement (`top_at_start`).
- **Tests** : `tests/test_operation_running.py` (ajout immédiat sans opération, mis en attente jusqu'à la fin de la dernière opération, abandonné si le document a changé, ajout pendant une écriture non marqué enregistré). Scénario (b) validé par l'utilisateur ; scénario (a) non testé dans l'application (aucun scanner pendant le test).
- **Interactions** : opérations en arrière-plan × numérisation × import web × fusion × ComicVine × historique × enregistrement.

---

## P1 — State/context integrity

### P1-1 · Le verrou d'opération n'était pas revérifié à la validation des fenêtres non modales

- **Certitude** : Confirmed (code : aucune de ces validations ne relisait `operation_running`) · **Statut** : Corrigé
- **Code** : `ResizeDialog._on_ok`/`_finish_resize` ; `PanelWidget._delete_selected_qt._do_delete` ; `split_dialog_qt.split_page` (`_on_confirmed`) ; `IcoCreatorDialog._on_validate_final` ; `MergeDialog._finish_join` ; `AnimatedGifDialog._create_animated_gif` ; `conversion_dialogs_qt.perform_conversion` ; `duplicate_detection_qt.delete_entries_by_index` ; chaîne de validation de l'enregistrement (`_run_validation_chain` → `_on_validated`, `_confirm_if_changed_on_disk`) ; `file_close_qt.close_file._apply_and_close` (« Enregistrer et fermer » appelle `apply_new_names_cb` sans passer par le blocage des commandes) ; éditeurs NFO et ComicInfo ; `NameEdit` (champ de nom de la mosaïque).
- **Constat** : la fenêtre ouverte avant le lancement d'une opération restait validable pendant celle-ci.
- **Scénarios et comportements constatés** : OK dans Redimensionner pendant une rotation → deux workers écrivent les mêmes entrées (`img`, `bytes`) ; « Oui » à la suppression ou validation d'une découpe → état intermédiaire poussé dans l'historique, que l'annulation de la rotation prenait pour l'état d'avant (annulation partielle) ; « Enregistrer et fermer » pendant la rotation → CBZ écrit avec des pages à moitié traitées, confirmation « Enregistré », puis comic laissé ouvert sans explication.
- **Attendu** : la suite différée refait le contrôle, comme le faisait déjà `_macro_run`.
- **Correction** : chacune de ces suites relit `state.operation_running()` et reste sans effet (la fenêtre reste ouverte quand c'est possible) ; `_document_still_writable(state)` pour toutes les suites d'enregistrement ; `apply_new_names` et `create_cbz_from_images` refusent d'entrée (`_done(False)`) ; `ThumbnailItem._activate_name_edit` n'ouvre pas le champ de nom. La planche d'une jointure et la renumérotation après question sont différées (`run_when_idle`) plutôt que refusées. Choix validé : refus silencieux, comme les commandes grisées (aucun message générique « opération en cours » n'existe ; en créer un demanderait une nouvelle clé de traduction dans toutes les langues).
- **Tests** : test manuel, validé (redimensionnement et suppression confirmés pendant une rotation). **Test manquant** : un garde AST qui imposerait la relecture du verrou dans toute suite différée (nécessite d'abord un contrôle commun, voir P4-2).
- **Interactions** : fenêtres non modales × opérations × historique × enregistrement × fermeture.

### P1-2 · Fin de conversion : verrou levé et état « après » différé jusqu'à la réponse à « Supprimer les originaux ? »

- **Certitude** : Confirmed (code) · **Statut** : Corrigé
- **Code** : `conversion_dialogs_qt.py` → `perform_conversion` (`on_finished`, `_cleanup`, `_after_complete`), `show_conversion_complete_dialog._handle_action`.
- **Constat** : `_cleanup`, connecté à la fin du worker, appelait `end_operation` alors que la question restait affichée ; l'état « après conversion » n'était poussé qu'à la réponse.
- **Scénario** : action X (recadrage) → conversion → la question s'affiche → Ctrl+Z → réponse.
- **Comportement constaté** : Ctrl+Z défaisait la conversion **et** X ; la réponse appelait `save_state()`, qui coupait la branche Refaire : X était irrécupérable.
- **Correction** : la conversion reste inscrite jusqu'à la réponse (`awaiting_choice`) ; `_after_complete` pousse l'état puis appelle `end_operation`. Fermer la fenêtre vaut « Garder les deux » (son `closeEvent` rappelle l'action), le verrou est donc toujours libéré. `_after_complete` est sans effet si le document a changé (C-5).
- **Tests** : test manuel, validé. **Lien** : Audit 2, P2-6 (même fenêtre, autre défaut : choix appliqué sans vérifier que les pages converties existent encore — rendu impossible par cette correction, puis corrigé en défense en version 1.10.0).

### P1-3 · Six ajouts sans état d'historique « après » eux

- **Certitude** : Confirmed (code) · **Statut** : Corrigé · **Lien** : Audit 1, P1-2 (même cause) et P4-2 (convention imposée depuis par `tests/test_check_undo_points.py`)
- **Code** : `scan_dialog_qt._add_entry_to_mosaic` ; `web_import_qt._add_entries_to_mosaic` ; `clipboard_qt.paste_from_system_clipboard` (branche CF_DIB) ; `import_merge_qt.on_finished` ; `pdf_loading_qt.import_and_merge_pdf.on_finished` ; `mosaic_canvas.NameEdit` (état « avant » à la première frappe, rien après).
- **Scénario** : supprimer une page → numériser une page → Ctrl+Z → Ctrl+Y.
- **Comportement constaté** : Ctrl+Z défaisait la suppression et la numérisation ensemble ; Ctrl+Y rétablissait la suppression, mais la page numérisée ne revenait jamais (absente de tout état).
- **Correction** : `save_state` avant et après chacun de ces ajouts ; pour le champ de nom, `NameEdit._save_state_after_rename` à la validation (Entrée ou perte du focus) si le nom a changé (`_renamed`).
- **Tests** : `tests/test_additions_undo_point.py` (numérisation et import web extraits par AST : sommet de l'historique = contenu après l'ajout, Refaire rend la page numérisée). Collage, fusions et renommage : test manuel, validé.

### P1-4 · Pendant le chargement d'une archive ou d'un PDF, des pages venues d'ailleurs étaient écrites dans la liste que la fin du chargement remplace, et l'historique gardait un état étranger au document

- **Certitude** : Very likely · **Statut** : Corrigé
- **Code** : `panel_widget.py` → `_on_inter_panel_drop`, `_on_loading_finished` ; `archive_loader.py` → `ArchiveLoader.load`, `_on_finished` ; `pdf_loading_qt.py` → `PdfLoader._start_pdf_loading`, `_on_finished`. Seule l'ouverture de fichiers était mise en attente (`_pending_load_paths`).
- **Scénario** : le panneau 2 charge un gros CBZ X → trois pages sont glissées depuis le panneau 1 → fin du chargement → Ctrl+Z → Appliquer.
- **Comportement constaté** : les pages quittaient le panneau 1 puis étaient écrasées par les pages chargées ; l'historique du panneau 2 valait `[pages déposées, X]`, Annuler était disponible dès l'ouverture et restaurait les seules pages déposées avec `current_file = X` ; « Appliquer » aurait remplacé le contenu de X par elles. Même perte pour une image collée, importée du web ou numérisée pendant le chargement.
- **Correction** : `archive_loader._install_loaded_pages(state, pages)`, appelée par les deux fins de chargement : pages lues suivies des pages ajoutées pendant le chargement (document alors modifié), puis `reset_history`. Le dépôt depuis l'autre panneau est refusé pendant un chargement (`_replacing_load_in_progress`), les pages restent dans le panneau source. Voir aussi C-1.
- **Tests** : `tests/test_loaded_pages_install.py` (pages lues, ajouts conservés à la suite, historique pris pendant le chargement abandonné). Glisser-déposer et import web pendant un chargement : test manuel, validé.

### P1-5 · Éditeurs ComicInfo.xml et NFO : la validation écrivait dans l'entrée capturée à l'ouverture, même si elle n'était plus dans le document

- **Certitude** : Confirmed (code) · **Statut** : Corrigé
- **Code** : `panel_widget.py` → `_open_comicinfo_for_edit`, `_open_nfo_for_edit`, `_edit_comicinfo`, `_show_nfo_dialog`, `_reload_comicinfo_metadata`. Par contraste, la modification par un programme externe vérifiait déjà la présence de l'entrée.
- **Scénario** : éditeur ComicInfo.xml ouvert → ComicInfo.xml supprimé dans la mosaïque puis rétabli par Ctrl+Z (nouvel objet) → modification d'un champ → OK → Enregistrer.
- **Comportement constaté** : les modifications allaient dans l'objet orphelin ; l'onglet Métadonnées (rechargé depuis les bytes validés) les affichait, mais le fichier enregistré gardait l'ancien XML.
- **Correction** : `_commit_comicinfo(key, …)` et `_commit_annex_text(key, …)`, communs à la création et à l'édition : entrée retrouvée par son jeton (`_entry_by_key`, `undo_redo.entry_key`) au moment de la validation ; à défaut, le `ComicInfo.xml` du document ; à défaut, le fichier est ajouté (`_append_annex_entry`). Validation pendant une opération : différée (`run_when_idle`). `save_state` avant et après sans `force` (une validation sans changement ne crée plus de point d'historique vide).
- **Tests** : la reconnaissance du jeton après recréation est couverte par `tests/test_undo_redo_keys.py` (`test_adopted_key_is_recognised`) ; flux complet : test manuel, validé après la correction de C-3.

### P1-6 · Fermer le double panneau pendant un ajout en cours dans le panneau 2 vide

- **Certitude** : Very likely · **Statut** : Corrigé
- **Code** : `MosaicView.py` → `MainWindow._close_split` (aucune question si le panneau 2 est vide et non modifié), `_finish_close_split` (seul le chargeur d'archive était annulé), `closeEvent` (ne consulte le panneau 2 que si le double panneau est affiché).
- **Scénario** : panneau 2 vide → numérisation, import web, ouverture d'un PDF ou d'images → fermeture du double panneau avant la fin → l'ajout arrive dans le panneau caché → fermeture de l'application.
- **Comportement constaté** : aucune confirmation ; une page numérisée était perdue.
- **Correction** : `MainWindow._stop_panel2_activities()` — fenêtres du document (`_close_comic_child_dialogs`), chargements (`_shutdown_loading_on_close`), opérations inscrites (`cancel_operations_on_close`), process PDF, `doc_generation += 1` (résultat d'un appel non interruptible abandonné), file `pending_when_idle` vidée. Voir C-6.
- **Tests** : test manuel, validé (import web et PDF au choix de la résolution).

---

## P2 — Functional state errors

| # | Constat initial | Certitude | Statut | Tests |
|---|---|---|---|---|
| **P2-1** | `library_window.py` → `_on_rename_accepted` : renommer la base renommait celle ouverte au moment de la validation (même mécanisme que P0-1). | Confirmed | **Corrigé** avec P0-1 (`_same_db`, fermeture de la confirmation). | `test_library_deferred_db_actions.py` |
| **P2-2** | `_on_new_db_accepted` ne vérifie pas qu'une base est en cours de chargement : la boucle `_load_batch` continue sur la base fermée (erreur SQLite dans un `QTimer`), `_load_worker` reste vrai, la Bibliothèque reste « en chargement » et la nouvelle base n'est jamais scannée. | Very likely | **Corrigé** : `_on_new_db_accepted` arrête d'abord un chargement en cours (`_cancel_db_load`, qui lève `_load_cancelled`). | Manuel (non réalisé, scénario rare) |
| **P2-3** | `undo_redo_qt.restore_state_qt` restaure la sélection par **noms** : deux pages homonymes, une seule sélectionnée → après Annuler, les deux sont sélectionnées, et une suppression suivante vise les deux. | Confirmed (mécanisme), Possible (cas) | **Corrigé** : les états de l'historique gardent les jetons des pages sélectionnées (`selected_keys`, `entry_key`), restaurés par jeton. | `test_undo_redo_keys.py` (`test_restored_selection_ignores_homonyms`) ; manuel, validé |
| **P2-4** | `PdfLoader._on_empty_pdf` ne remet pas `current_file` à `None` (contrairement à `_on_error`) : un PDF vide détecté par le worker laisse un document fantôme, et le fichier ouvert ensuite y est fusionné. | Confirmed (code), Possible (cas : pré-ouverture de plus de 5 s) | **Corrigé** : `current_file` remis à `None`, mosaïque redessinée. | Manuel (non réalisé, aucun PDF vide disponible) |
| **P2-5** | `image_transforms_qt._TransformWorker.run` avale toute exception (`except Exception: pass`) : une page qui ne pivote pas est ignorée sans message. Hors de portée du garde de l'Audit 1, P4-4 (pas de `continue`). | Confirmed | **Corrigé** : le worker range dans `failures` chaque page dont l'opération renvoie `False` ou lève une exception ; elles sont listées en fin de traitement dans la fenêtre « Fichiers ignorés » (nouvelle clé `messages.warnings.files_ignored.not_transformed`, traduite dans toutes les langues). | Manuel (non réalisé, échec difficile à provoquer) |
| **P2-6** | Valeurs des réglettes de la visionneuse (`state.*_value_by_history_index`) indexées par (position de page, `history_index`) : décalées après une suppression ou un déplacement, après saturation de l'historique ou sur une nouvelle branche. Affichage seulement. | Confirmed | **Corrigé** : clé `AppState.tool_value_key(idx)` = (jeton de la page, `undo_redo.history_point_key`, numéro unique `serial` de chaque état de l'historique), dans les 7 outils. Une autre action sur le document crée un nouveau point d'historique et remet la réglette à 0, par conception (premier scénario de test, mal posé, corrigé avant validation). | `test_undo_redo_keys.py` (`test_tool_value_key_follows_the_page`, `test_history_point_key_survives_saturated_history`) ; manuel, validé |
| **P2-7** | Import de métadonnées en lot lancé deux fois sur le même dossier : aucun garde, deux orchestrateurs traitent les mêmes fichiers (conversions en double). | Possible | **Corrigé** : `_files_in_running_batch` refuse un import dont un fichier est traité par un orchestrateur non terminé ou réservé par une confirmation encore affichée (voir C-7), contrôle refait au démarrage ; message `dialogs.batch_metadata.already_running_*`, traduit dans toutes les langues. | `test_batch_metadata_running.py` (nouveau) ; manuel, validé |

## P3 — Robustness

| # | Constat initial | Certitude | Statut et correction | Tests |
|---|---|---|---|---|
| **P3-1** | `canvas._loading` est un booléen partagé par des producteurs concurrents : le premier terminé le remet à faux, le texte d'accueil peut réapparaître sous un import encore en cours. | Possible | **Corrigé** : `MosaicCanvas.hold_empty_hint(token)`/`release_empty_hint(token)`, un jeton par chargement (`"image_load"`, le `ScanController`, `("web", numéro du dépôt)`) ; `_loading` devient une propriété en lecture seule, vraie tant qu'un jeton est tenu (une affectation oubliée échouerait au lieu de passer inaperçue). Le test a révélé C-8. | Manuel, validé |
| **P3-2** | Fichiers déposés pendant un chargement PDF qui échoue (erreur, mot de passe, PDF vide, choix de résolution annulé) : laissés dans `_pending_load_paths` sans être traités ni signalés. | Confirmed (code) | **Corrigé** : `PdfLoader._after_failed_load` fait traiter la file par `PanelWidget._run_pending_loads` sur chaque sortie en échec. Celle-ci abandonnait volontairement, et sans message, les fichiers d'un chargement échoué ou annulé (ils visaient une fusion dans ce document) : ils sont désormais **ouverts** dans le panneau resté vide, choix validé par l'utilisateur (aucune perte, aucun nouveau texte à traduire). Seuls ceux d'un document fermé entre-temps restent abandonnés. Lots triés avant la boucle (le premier lot rouvert change `doc_generation`) ; file vidée avant de fermer les fenêtres du panneau 2 masqué. | Manuel, validé |
| **P3-3** | `force_close_file` ne remet pas à zéro `first_image_dir`, `original_page_count`, `current_sort_method`/`order`, `focused_index`, `selected_dir_visual_idx` : état résiduel du document précédent (tri affiché, dossier proposé). | Confirmed | **Corrigé** : remis aux valeurs d'`AppState.__init__`, ainsi que `real_to_visual`/`visual_to_real`. | Manuel, validé |
| **P3-4** | Rotation : la mise à jour de `ComicInfo.xml` (`image_ops._update_page_xml`) s'exécute dans le thread du worker (parcours de `images_data`, réécriture de l'entrée XML, émission de `metadata_pages_signal`). Le verrou d'opération limite le risque. | Confirmed | **Corrigé** : les opérations du worker reçoivent `state=None` ; `_run_transform.on_finished` met à jour `<Pages>` une seule fois, sur le thread Qt, pour les pages réellement traitées (`failed_entries`, par identité), avant le `save_state` de fin. Règle générale ajoutée à `CLAUDE.md` (« Workers asynchrones »). | Manuel, validé |

## P4 — Maintainability

- **P4-1 · Pas de registre unique des activités d'un document** (**Abandonné** par l'utilisateur : refonte longue et risquée, touchant toutes les commandes et toutes les fins d'opération, sans gain visible ; la protection reste assurée au cas par cas). `running_operations` ne connaît que cinq opérations ; chargements, producteurs, numérisation, lecture de macro, chargement de la Bibliothèque ont chacun leur drapeau. Cause commune de P0-2, P1-1, P1-2, P1-4, P1-6. `run_when_idle` couvre les producteurs, mais pas les chargements. Piste : un registre par document distinguant chargement remplaçant, opération exclusive et producteur, consulté à l'entrée des commandes et par les fins différées.
- **P4-2 · Les fins différées ne refont pas toutes les mêmes contrôles** (**Abandonné** par l'utilisateur, pour la même raison que P4-1 ; partiellement réduit par les corrections au cas par cas). Chaque suite (réponse de dialogue, fin de worker) choisit parmi `doc_generation`, présence par identité ou par jeton, `operation_running`, base courante. Les corrections de cet audit ajoutent les contrôles manquants au cas par cas. Piste : un contexte capturé au lancement (génération, jetons des pages visées, objet visé) avec une méthode `still_valid()`.
- **P4-3 · Sélection positionnelle** (`selected_indices`), convertie en noms dans l'historique (**Corrigé**) : cause de P2-3 ; une insertion pendant une conversion décale aussi la sélection.
  - **Correction** : `state.PageSelection`, ensemble mutable qui retient les jetons des pages sélectionnées (`entry_key`) et les présente comme des positions dans `images_data`, recalculées à chaque lecture ; `AppState.selected_indices` devient une propriété dont l'affectation remplace le contenu. Une page insérée ou supprimée avant la sélection ne la décale plus, une page supprimée en sort, une position hors liste est ignorée. Les usages existants (test, taille, parcours, appartenance, ajout, retrait, affectation, différence d'ensembles) sont inchangés.
  - **Tests** : `test_page_selection.py` (nouveau).

---

## Constats ajoutés pendant les corrections

| # | Priorité | Constat | Correction | Tests |
|---|---|---|---|---|
| **C-1** | P1 | En corrigeant P1-4 : `PdfLoader._start_pdf_loading` vidait `images_data` au clic sur OK du choix de résolution ; une page ajoutée pendant ce choix (import web, numérisation) était effacée. | La liste n'est plus vidée (le panneau était vide à l'ouverture du PDF) ; les ajouts sont gardés par `_install_loaded_pages`. | Manuel |
| **C-2** | P2 | Test de P0-1 par l'utilisateur : le refus silencieux de la confirmation de suppression laissait croire que la base A avait été supprimée. | Confirmations liées à la base fermées dès que la base change (`_close_db_dialogs`). | Manuel, validé |
| **C-3** | P1 | Test de P1-5 par l'utilisateur : l'éditeur NFO excluait de sa détection de doublon le fichier édité **par identité d'objet** ; recréé par Annuler, il était pris pour un doublon de lui-même et l'enregistrement était refusé (« Un fichier nommé test.nfo existe déjà dans la mosaïque »). | `nfo_dialog_qt._NfoDialog._on_create` : exclusion par jeton (`undo_redo.entry_key`). | Manuel, validé |
| **C-4** | P0 (évité) | En introduisant `run_when_idle` : l'écriture d'un enregistrement étant une opération, un ajout en attente appliqué par son `end_operation` aurait été marqué enregistré alors qu'il n'était pas dans le fichier. | `_write_document_with_progress` renvoie `False` si un ajout a été appliqué en fin d'écriture. | `test_operation_running.py` (`test_addition_during_write_is_not_marked_saved`) |
| **C-5** | P3 | En corrigeant P1-2 : la fenêtre de fin de conversion, fermée avec le document, rappelait son action ; `_after_complete` poussait alors un état dans l'historique du document suivant. | Garde `doc_generation` dans `_after_complete`. | Manuel |
| **C-6** | P2 | En corrigeant P1-6 : le choix de résolution d'un PDF en attente dans le panneau 2 restait ouvert sur un process arrêté. | `_stop_panel2_activities` ferme d'abord les fenêtres du document (leur fermeture vaut annulation et fait son propre nettoyage). | Manuel, validé |
| **C-7** | P2 | Test de P2-7 par l'utilisateur : la première correction ne regardait que les imports démarrés ; deux fenêtres de confirmation pouvaient être ouvertes en même temps sur le même dossier. | Fichiers réservés tant que leur confirmation est affichée (`_pending_confirmations`, libérés à sa fermeture avant le démarrage de l'import). | `test_batch_metadata_running.py` (`test_confirmation_still_displayed_blocks_a_second_one`) ; manuel, validé |
| **C-8** | P3 | Test de P3-1 par l'utilisateur : les textes rouges de progression de deux opérations simultanées (deux imports web, numérisation et chargement…) s'écrivaient l'un sur l'autre. `canvas_overlay_qt.show_canvas_text` centrait chaque texte seul, et le lien Annuler (`web_import_qt._show_cancel_item`) se plaçait sous son texte au seul moment de son affichage. Défaut antérieur à l'audit, commun aux 27 appels du mécanisme. | Chaque widget tient la liste de ses textes (`_mv_overlay_labels`) ; `_layout_overlays` les empile, chacun suivi de son lien Annuler (rattaché par `attach_overlay_label`), l'ensemble restant centré ; réempilement à chaque affichage, mise à jour ou retrait. Aucun des 27 appels modifié. | Manuel, validé |
| **C-9** | P4 | En corrigeant C-8 : le texte « Sauvegarde X % » (`file_operations_qt._SavingOverlay`) n'utilisait pas ce mécanisme mais un texte dessiné dans la scène de la mosaïque (`QGraphicsTextItem`). L'historique du dépôt montre que les deux mécanismes étaient identiques à la version 1.0.0 : le mécanisme commun est passé ensuite à un label posé sur le canvas (fixe au défilement), la sauvegarde n'a pas suivi. Ce reliquat est la cause de l'Audit 2, C-5 (texte détruit par une reconstruction de la mosaïque pendant l'écriture, contourné en le recréant), et il échappait à l'empilement de C-8. | `_SavingOverlay` enveloppe `show_canvas_text`/`hide_canvas_text` (mêmes méthodes `update`/`remove`) ; le contournement de l'Audit 2, C-5 n'a plus lieu d'être et a été retiré. | Manuel, validé (sauvegarde pendant un import web, entrée dans un sous-dossier pendant l'enregistrement) |

En corrigeant P1-5, les éditeurs ComicInfo.xml en création réutilisent un `ComicInfo.xml` apparu entre-temps (par exemple par ComicVine) au lieu d'en ajouter un second du même nom, qui aurait bloqué l'enregistrement.

---

## State machines audited with no issue found

*No issue found after code analysis* pour :

- **Historique et indicateur « modifié »** dans les séquences Ouvrir → Modifier → Enregistrer → Annuler ; Modifier A, B → Enregistrer → Annuler B, Annuler A ; Enregistrer → Annuler → Refaire ; Annuler après saturation de l'historique (`mark_history_saved`, couverts par `tests/test_undo_redo.py`). « Modifier pendant l'enregistrement » est bloqué pendant `_write_document_with_progress` et couvert par `content_unchanged` pendant la confirmation (Audit 1, P0-1).
- **Fermeture** : `_close_comic_child_dialogs` ferme toutes les fenêtres du panneau, et leur fermeture vaut annulation (`ConfirmDialog`, `QuestionYNCDialog`, `ConfirmYNDialog`, `SaveSuccessDialog`, `DuplicateFilenameDialog`, fenêtre de fin de conversion).
- **Chargement d'archive** : `_detach_worker`, question de correction d'extension, fichiers mis en attente avec leur génération, réouverture rapide.
- **Macro** : contrôles à l'ouverture et au lancement (`_macro_run`, modèle repris par P1-1), `reading_context_changed`, rollback qui ne dépile que ce qu'il a poussé.
- **Visionneuse** : travail rangé par jeton de page (`_PageWorkStore`), fermeture si la page affichée disparaît.
- **Import web** : file `_WebDropQueue` libérée sur tous les chemins, génération, arrêt à la fermeture.
- **Bibliothèque** : arrêt du scan avant tout changement de base, `db is self._db` dans les fins d'action (Audit 1).
- **Double panneau** : invariant « singleton = panneau actif » et state explicite (`test_split_view_state.py`, `test_check_no_deferred_singleton.py`).
- **Lots** : arrêt coopératif à la sortie, écrivain interruptible, confirmation à la fermeture.

## Fausses pistes écartées

- Un dialogue de fermeture resté ouvert qui fermerait le document suivant : il est fermé avec le document par `_close_comic_child_dialogs`.
- Annuler pendant une lecture de macro : détecté par `reading_context_changed`.
- Visionneuse avec travail non validé lors d'une fermeture déclenchée par une ancienne confirmation : elle se ferme sans confirmation parce que sa page n'existe plus (comportement voulu).

## Broken or missing invariants

| Invariant | Garanti par | Violé par (avant correction) |
|---|---|---|
| Pendant une opération, rien d'autre ne modifie le document ni l'historique | entrées des commandes ; désormais aussi `run_when_idle` et les suites différées | P0-2, P1-1, P1-2 |
| Annuler une opération ramène exactement l'état d'avant | rollback / restauration | P0-2, P1-1 |
| `modified` ⇔ contenu différent du fichier | `mark_history_saved`, `content_unchanged` | P0-2 |
| Toute modification a un état avant et après | convention, imposée par `tests/test_check_undo_points.py` (Audit 1, P4-2) | P1-3 |
| L'historique ne contient que des états du document courant | `reset_history` à l'ouverture et désormais en fin de chargement | P1-4 |
| Une modification différée vise un objet encore présent | identité (découpe, ICO, suppression), désormais jeton (éditeurs) | P1-5, C-3 |
| Une confirmation destructive s'applique à l'objet annoncé | pages (Audit 1, P1-4) ; désormais base de la Bibliothèque | P0-1, P2-1 |
| Un panneau qui contient du travail est consulté à la fermeture de l'application | `closeEvent` ; désormais arrêt des activités du panneau masqué | P1-6 |
| Un document ouvert a des pages ou un chargement en cours | chargeurs, désormais aussi la fin d'un PDF vide | P2-4 |
| Une donnée rattachée à une page ou à un point d'historique suit cette page ou cet état | jetons de page (`page_key`), désormais aussi numéro unique de l'état (`history_point_key`) | P2-3, P2-6 |
| Deux traitements ne visent jamais les mêmes fichiers en même temps | lots (Audit 1) ; désormais aussi l'import de métadonnées en lot | P2-7, C-7 |

## Missing transition tests

**Recommandés par l'audit et ajoutés** (suite passée de 558 à 573 tests avec les corrections P0/P1, puis à 582 avec les corrections P2, et à 589 avec P4-3) :

| Fichier | Couvre |
|---|---|
| `test_library_deferred_db_actions.py` (nouveau) | P0-1, P2-1 |
| `test_operation_running.py` | P0-2 (`run_when_idle`), C-4 |
| `test_additions_undo_point.py` (nouveau) | P1-3 |
| `test_loaded_pages_install.py` (nouveau) | P1-4 |
| `test_undo_redo_keys.py` | P2-3 (sélection par jeton), P2-6 (`tool_value_key`, `history_point_key`) |
| `test_batch_metadata_running.py` (nouveau) | P2-7, C-7 |
| `test_page_selection.py` (nouveau) | P4-3 |

Les corrections P3, C-8 et C-9 n'ajoutent aucun test automatique : tout leur code est dans des modules Qt (canvas, chargeurs, fenêtres), que la suite n'exécute pas.

**Toujours manquants** (code non exécutable sans Qt en l'état) :

- validations différées refusées pendant une opération (P1-1) — nécessite un contrôle commun testable (P4-2) ou un garde AST ;
- verrou de conversion maintenu jusqu'à la réponse (P1-2) ;
- refus du dépôt entre panneaux pendant un chargement (P1-4) ;
- éditeurs retrouvant leur entrée par jeton (P1-5, C-3) — `_entry_by_key` est une méthode de `PanelWidget` ;
- arrêt des activités du panneau 2 masqué (P1-6, C-6) ;
- fermeture des confirmations de la Bibliothèque au changement de base (C-2) ;
- arrêt du chargement de la liste à la création d'une base (P2-2), document fantôme après un PDF vide (P2-4), échec de rotation listé (P2-5) — logique dans des fenêtres ou des workers Qt ; aucun des trois n'a pu être reproduit dans l'application (scénario rare, aucun PDF vide disponible, échec difficile à provoquer) ;
- empilement des textes de progression (C-8) : `_layout_overlays` ne dépend que des hauteurs des labels et pourrait être extrait en fonction pure de calcul des positions, testable sans Qt.

## Recommended fixes

Tous les P0 et P1 ont été corrigés, ainsi que P2-1, dans l'ordre demandé par l'utilisateur (P0-1/P2-1, P0-2 + P1-1 + P1-2, P1-3, P1-4, P1-5, P1-6), puis les constats C-1 à C-6. Les P2-2 à P2-7 ont été corrigés dans un second temps, à la demande de l'utilisateur, avec C-7 ; leurs trois nouveaux messages ont été traduits dans toutes les langues puis vérifiés (mode « par clés » du skill `verify-translation`). Les P3-1 à P3-4 ont été corrigés dans un troisième temps, avec C-8 et C-9 (empilement des textes de progression, sauvegarde rattachée au mécanisme commun, à la demande de l'utilisateur). P4-3 a été corrigé ensuite (sélection par jeton de page). Restent ouverts, reportés par l'utilisateur à une session dédiée commune à tous les P4 encore ouverts des trois audits (Audit 1, P4-1 et P4-2 ; Audit 2, P4-1 et P4-4), notée dans son fichier d'idées :

1. **P4-1** — registre unique des activités d'un document : abandonné par l'utilisateur.
2. **P4-2** — contexte capturé au lancement avec `still_valid()` : abandonné par l'utilisateur. L'Audit 1, P4-2 (avant/après) a été traité par un garde-fou, sans enveloppe commune.

## Complément — événements de l'interface et focus des fenêtres

Examen ciblé, demandé après un défaut découvert par hasard et corrigé avant cet examen : une molette dans l'Explorateur Windows posé devant MosaicView changeait la langue par le combo des langues de la colonne d'icônes, recouvert.

**Périmètre vérifié** : hook souris global (`wheel_hook.py`, `WheelHook`, seul mécanisme de l'application qui reçoit des événements destinés à d'autres programmes) ; `_LangCombo.wheelEvent` / `wheel_from_hook` ; filtre d'événements installé sur l'application (`MainWindow.eventFilter` : changement de panneau actif au clic en double panneau, `ZoneTabNavigator.key_filter` limité à la barre de menus) ; raccourcis globaux (`QShortcut` de `MainWindow`, contexte fenêtre, sauf F5 en contexte application, qui ne fait que redessiner la mosaïque) ; `focusWindowChanged` (couleur de la barre de titre seulement) ; gestionnaires de molette des widgets ; survols et glisser-déposer.

**Le correctif de la molette** (`_foreign_window_at` : processus de la fenêtre racine sous le curseur comparé à celui de l'application)
- **Cause** : le hook relaie la molette au combo quand la fenêtre de l'application est inactive ; le seul contrôle de recouvrement (`QApplication.widgetAt`) ne connaît que les fenêtres Qt de l'application, et une fenêtre d'un autre programme posée dessus lui échappait.
- **Verdict** : correction à la source pour les fenêtres des autres programmes, sans régression trouvée.
- **Reste ouvert, corrigé ensuite (E-2)** : une fenêtre native Windows ouverte par l'application elle-même (Ouvrir / Enregistrer sous de `QFileDialog`, impression, pilote de scanner) n'est ni une fenêtre Qt ni d'un autre processus ; posée sur le combo, elle n'arrêtait pas la molette. Les deux contrôles (processus, `widgetAt`) sont remplacés par un seul : `_root_window_at` (fenêtre racine sous le curseur, `GetAncestor(WindowFromPoint(...), GA_ROOT)`) doit être celle du combo (`target.window().winId()`). Les tooltips (`OverlayTooltip`, enfants sans fenêtre Windows propre) ne changent pas cette fenêtre racine.

**Constats**

| # | Certitude | Constat | Statut |
|---|---|---|---|
| **E-1** | Confirmé (code) | Défilement du hook arrondi par `delta // 120 * 120`, qui arrondit vers −∞ : un petit delta de pavé tactile ne faisait rien vers le haut et un cran entier vers le bas (combo des langues, fenêtre inactive). | **Corrigé** : deltas cumulés dans `WheelHook._wheel_accum` jusqu'à un cran entier, tronqués vers zéro (`int(... / 120)`). Manuel. |
| **E-2** | Confirmé (code) | Fenêtres natives Windows de l'application posées sur le combo (voir ci-dessus). | **Corrigé** : fenêtre racine sous le curseur comparée à celle du combo (`_root_window_at`). Manuel, validé. |
| **E-3** | Hypothèse | Le hook voit passer toutes les molettes du système et a besoin du verrou de l'interpréteur Python : une application très occupée pourrait ralentir la molette dans les autres programmes, ou Windows retirer le hook (`LowLevelHooksTimeout`). Aucun symptôme observé. | Non traité. |

**Sans problème trouvé** : raccourcis clavier (actifs seulement dans la fenêtre principale ; après correction du conflit de la barre de menus, voir ci-dessous), changement de panneau actif, navigation Tab, tooltips et survols (Windows n'envoie pas de survol à une fenêtre recouverte), glisser-déposer.

**Constat lié, corrigé pendant les tests de P4-3** : `QAction::event: Ambiguous shortcut overload: Ctrl+Z` dans la console. Les entrées de la barre de menus portaient un raccourci actif (Ctrl+Z, Ctrl+Y, Ctrl+C…) en concurrence avec le raccourci global de la fenêtre dès que le menu avait été ouvert une fois ; Qt n'en déclenchait alors aucun (Annuler sans effet, historique intact — confirmé par des prints). Correction : `menubar_qt._add_action` pose `Qt.WidgetShortcut`, le raccourci n'est plus qu'affiché dans le menu. Manuel, validé.

**Tests** : aucun test automatique. Le hook dépend de vraies fenêtres Windows et d'événements système ; un test fiable n'est pas possible sans extraire la règle de décision en fonction pure. Vérifications manuelles : molette dans l'Explorateur, dans la boîte Ouvrir de l'application et dans une fenêtre de l'application posés sur le combo ; molette sur le combo avec son tooltip affiché ; molette au pavé tactile sur le combo pendant qu'une autre fenêtre est active.

---

# Audit 4 — Asynchronisme, concurrence et opérations en arrière-plan (version 1.8.8)

- **Période** : octobre 2026 (audit, puis corrections intégrées à la version 1.8.8, pas encore publiée au moment des corrections).
- **Objet** : rechercher les bugs dus à des opérations qui ne s'exécutent pas au même moment — workers (`QThread`), threads Python, process PDF et sous-processus 7z/unrar, timers, fins différées (fenêtres non modales, `run_when_idle`), boucles d'événements imbriquées (`processEvents`, fenêtres natives) — : résultats obsolètes appliqués au mauvais document, annulations sans effet, accès à l'interface ou à l'état du document depuis un autre thread, écrivains concurrents d'un même fichier, blocages, workers non libérés. Distinct des audits 1 (interactions), 2 (opérations destructives) et 3 (machines à états), dont il reprend les constats encore ouverts quand ils relèvent de la concurrence.
- **Méthode** : lecture du code des 29 classes `QThread`, des 10 points de création de `threading.Thread`, du process PDF, des 26 appels `processEvents` et des fins différées ; lecture de ce fichier (audits 1 à 3) et des tests. Pour chaque résultat asynchrone : identification de la garde qui l'empêche de s'appliquer au mauvais contexte (génération du document, identité du worker, numéro de séquence, contenu). Distinction systématique entre « code théoriquement concurrent » et « séquence d'exécution concrète qui produit un défaut ». Aucune reproduction dans l'application pendant l'audit (Qt non lancé) ; corrections ensuite, testées par l'utilisateur dans l'application.
- **Code de référence** : MosaicView 1.8.8 (état du dépôt, qui contient les corrections des audits 1 à 3 — la demande d'audit parlait de 1.8.7).

## Executive summary

| Priorité | Constats | Certitude | Statut |
|---|---|---|---|
| **P0** — intégrité des données | 1 | Very likely | Corrigé |
| **P1** — race condition / intégrité du contexte | 6 | 3 Confirmed, 3 Possible | 6 corrigés (P1-1, P1-2, P1-3 validés dans l'application ; P1-4 non reproductible à la main ; P1-5, P1-6 non testés dans l'application) |
| **P2** — erreurs fonctionnelles asynchrones | 7 | 4 Confirmed, 1 Very likely, 2 Possible | 7 corrigés (P2-3 par la correction de P1-4) |
| **P3** — robustesse et ressources | 7 | 5 Confirmed, 2 Possible | 7 corrigés (P3-1 à P3-5 validés dans l'application ; P3-6 et P3-7 non testés dans l'application) |
| **P4** — maintenabilité | 4 | — | P4-3 corrigé ; P4-1, P4-2, P4-4 non traités (décision définitive) |
| **Constats ajoutés pendant les corrections** | 6 | Confirmed | 6 corrigés |

**Mécanismes asynchrones identifiés : une cinquantaine** — 29 classes `QThread` ; 10 points de création de `threading.Thread` (les 7 types de lots via `_start_batch_thread`, surveillance d'un fichier ouvert dans une application externe, vérification de mise à jour, préchargement des langues, recentrage de la fenêtre native d'enregistrement, ouverture de l'Explorateur, crochet de molette) ; un process PDF par chargement, fusion ou lot, et un sous-processus 7z ou unrar par membre d'archive lu ; 26 appels `processEvents` (écriture d'un enregistrement, lecture de macro, lots, GIF animé, fusion PDF) ; les boucles imbriquées des fenêtres natives `QFileDialog` ; la file `AppState.run_when_idle` ; environ 140 `QTimer.singleShot`.

**Principaux risques**
1. **Aucune exclusion entre traitements par lot de conversion** sur les mêmes fichiers (P0-1) : le seul chemin trouvé qui pouvait détruire une BD.
2. **Des workers écrivent encore dans l'état du document depuis leur thread** (redimensionnement, redressage automatique, P1-1) : Audit 3, P3-4 n'avait corrigé que la rotation.
3. **Des fins asynchrones sans identité d'opération** : vérification de mise à jour ComicVine (P1-2), chaîne de validation des enregistrements (P1-3), annulations qui se contentent de débrancher les slots (P1-4).
4. **PyMuPDF appelé dans le process principal depuis plusieurs threads** (P1-5), alors que les panneaux ont été isolés dans des process précisément pour l'éviter.

**Opérations les plus sensibles** : lots de conversion CBR/CB7 (source rouverte à chaque page), redimensionnement avec annulation, chargements qui remplacent le document (archive, PDF), « Appliquer », Bibliothèque (scan, aperçu).

**Thread de l'interface / thread de fond** : modification de ComicInfo.xml, `comic_metadata`, `_page_attrs_by_entry_id` et `state.modified` depuis un worker (P1-1) ; création de `QPixmap` hors du thread de l'interface (P3-1) ; attentes bloquantes sur le thread de l'interface (P2-4, P3-2).

**Solidité constatée** : `doc_generation` capturé par presque toutes les fins asynchrones ; verrou `running_operations` et `run_when_idle` (audits 1 et 3) ; identité du worker vérifiée par la rotation, la conversion de format, la jointure animée et le chargement d'images ; numéro de séquence de l'import de métadonnées en lot ; fermeture des fenêtres filles avec le document ; ordre d'arrêt à la sortie (lots, puis `QThread`, puis process). La visionneuse charge ses pages de façon synchrone : le scénario « l'image A arrive après la B » n'y existe pas.

### Causes communes

| Cause | Constats concernés |
|---|---|
| Aucune coordination entre écrivains d'un même fichier (contrôle par simple test d'existence ou de signature avant l'écriture) | P0-1, P1-6 (→ Audit 1, P0-6) |
| Un CBZ incomplet renommé sous le nom final, puis supprimé par ce nom | P0-1 |
| Worker qui modifie l'état du document au lieu de rendre son résultat au thread de l'interface | P1-1 (→ Audit 3, P3-4) |
| Fin asynchrone sans génération du document ni identité de l'opération | P1-2, P1-3, P1-4, P2-2 (→ Audit 3, P4-2) |
| Activité non inscrite comme opération du document | P2-1, P2-5 (→ Audit 3, P4-1) |
| Bibliothèque non thread-safe utilisée depuis plusieurs threads | P1-5, P3-1 |
| Attente synchrone sur le thread de l'interface | P2-4, P3-2 |

---

## P0 — Data integrity

### P0-1 · Deux lots de conversion sur les mêmes fichiers : le lot en retard remplace le CBZ du premier par un CBZ incomplet, puis le supprime, alors que la source est déjà supprimée

- **Certitude** : Very likely (mécanisme établi par le code ; correction validée par l'utilisateur dans l'application) · **Gravité** : haute — perte définitive avec « Supprimer définitivement », sinon seule copie dans la Corbeille (définitive sur une clé USB ou un partage réseau, Audit 2, P2-10) · **Statut** : Corrigé
- **Code** : `batch_dialogs_qt.py` → `_run_cbr_conversion` et `_run_cb7_conversion` (`do_conversion`), `_interruptible_zip_writer`, `_copy_pages_to_cbz`, `_discard_incomplete_cbz` (supprimé par la correction), `_start_batch_thread` ; `batch_metadata_dialog_qt.py` → `_BatchMetadataOrchestrator._load_state_for_file`.
- **Constat** : deux défauts se combinaient.
  - Rien n'empêchait deux lots de traiter les mêmes fichiers : la fenêtre de progression est non modale, le même dossier pouvait être relancé depuis le menu, par un nouveau dépôt ou depuis l'autre panneau. `_files_in_running_batch` (Audit 3, P2-7) ne protégeait que l'import de métadonnées contre lui-même. Le nom du CBZ cible n'était choisi que par `os.path.exists`, qui ne voit pas un CBZ encore en cours d'écriture dans un temporaire.
  - Une page en échec ne levait pas d'exception : le bloc `with _interruptible_zip_writer` se terminait normalement, **renommait le CBZ incomplet sous le nom final** (`replace_file_retrying`), puis `_discard_incomplete_cbz` le supprimait par ce nom — même logique dans le lot PDF (`os.remove(cbz_path)` après le `with`).
- **Scénario de déclenchement** (état initial : `X.cbr` présent, `X.cbz` absent) :
  1. Le lot A commence `X.cbr` ; `X.cbz` n'existe pas, A vise `X.cbz` et écrit dans un temporaire.
  2. Le lot B, lancé sur le même dossier, arrive à `X.cbr` pendant que A l'écrit encore ; `X.cbz` n'existe toujours pas, B vise aussi `X.cbz`.
  3. A termine : `X.cbz` complet, relu sans erreur, `X.cbr` supprimé — possible parce que rarfile et 7z rouvrent l'archive à chaque page, sans la garder verrouillée.
  4. B lit la page suivante de `X.cbr` disparu : les pages suivantes échouent.
  5. Le bloc d'écriture de B se termine normalement : le CBZ incomplet de B **remplace** le `X.cbz` complet de A.
  6. B supprime `X.cbz` (CBZ incomplet).
- **Comportement constaté** : ni `X.cbr` ni `X.cbz`. Les lots CBT et PDF n'étaient pas exposés à l'étape 3 (`tarfile` et MuPDF gardent la source ouverte, sa suppression échoue sous Windows). Variante : l'import de métadonnées en lot choisissait sa cible `X (n).cbz` au chargement, plusieurs minutes avant l'écriture ; un lot de conversion pouvait créer ce nom entre-temps, et `replace_file_retrying` l'écrasait.
- **Attendu** : un second lot ne traite jamais les fichiers d'un lot en cours ; un CBZ incomplet ne prend jamais le nom final.
- **Correction appliquée** :
  - **CBZ incomplet jamais renommé** : l'incomplétude est constatée **dans** le bloc `with _interruptible_zip_writer`, qui lève `_IncompleteCbz(failures)` ; le temporaire est supprimé par l'écrivain, aucun fichier ne porte le nom du CBZ. `_discard_incomplete_cbz` devient `_log_incomplete_cbz`, qui ne fait que consigner l'erreur. Lots CBR, CB7, CBT et PDF ; dans le lot PDF, la suppression du CBZ par son nom après une exception est retirée, et le process n'est remplacé qu'après un timeout ou une erreur du process (`process_failed`), comme avant.
  - **Registre commun des lots** : nouveau module sans Qt `batch_claims.py` (`BatchClaims`, verrou unique). `BatchClaims.start(fichiers)` inscrit un lot, ou rend `None` si l'un de ses fichiers appartient à un lot en cours (test et inscription sous le même verrou) ; `finish()` le termine ; `claim(chemin)` réserve le fichier traité ; `reserve(free_name_candidates(base, ext))` rend le premier nom qui n'existe ni sur le disque ni dans les réservations d'un autre lot, et le réserve.
  - **Refus du second lot** (choix de l'utilisateur, plutôt que le partage des fichiers entre les deux lots proposé d'abord, dont le résumé annonçait des « erreurs » pour les fichiers laissés à l'autre lot) : `_refuse_if_batch_running` avant chaque fenêtre de confirmation, `_start_batch_claims` au début de chaque `_run_*` (la confirmation étant non modale). Fenêtre « Traitement par lot déjà en cours » (`dialogs.batch_running.title`/`.message`, `MsgDialog` non modal). Les 7 traitements de `batch_dialogs_qt.py` sont couverts et se bloquent entre eux ; `_start_batch_thread(target, parent, claims)` termine le lot dans son `finally`, quelle que soit la fin du thread.
  - **Import de métadonnées en lot** : refusé si un lot de conversion traite ses fichiers (et inversement), lot inscrit par `BatchClaims.start` dans `_start_batch` et terminé dans `_show_summary` ; fichier courant réservé dans `_load_and_open`, CBZ cible réservé dans `_load_state_for_file` jusqu'au fichier suivant. Un fichier réservé par un autre lot est laissé de côté avec le message de journal `messages.errors.batch_file_in_other_batch` (filet de sécurité).
  - Trois nouvelles clés traduites dans toutes les langues, puis vérifiées (mode « par clés » du skill `verify-translation`) : quatre langues (estonien, indonésien, japonais, maltais) alignées sur le terme déjà employé pour « traitement par lot ».
- **Tests** : `tests/test_batch_claims.py` (nouveau, 12 tests : fichier refusé à un autre lot, nom non attribué deux fois même s'il n'existe pas encore sur le disque, second lot refusé, lot terminé qui ne bloque plus, deux lancements simultanés synchronisés par `threading.Barrier` dont un seul démarre) ; `tests/test_batch_zip_writer.py` (`test_incomplete_cbz_never_replaces_an_existing_file` : le scénario exact, un `X.cbz` complet n'est ni remplacé ni supprimé) ; `tests/test_batch_copy_pages.py` (`_log_incomplete_cbz` consigne sans toucher à aucun fichier). Suite passée de 589 à 602 tests. Test manuel validé par l'utilisateur : même dossier lancé depuis les deux panneaux (refus du second, conversion complète par le premier), relance après la fin du premier.
- **Interactions** : lots × double panneau × import de métadonnées × Corbeille. Même famille que l'Audit 1, P0-6 (aucune coordination entre écrivains d'un même fichier), qui reste partiellement ouverte pour les écritures hors lots (P1-6).

---

## P1 — Race conditions / context integrity

### P1-1 · Redimensionnement et redressage automatique modifient ComicInfo.xml depuis leur thread ; annuler un redimensionnement laisse des `<Pages>` fausses

- **Certitude** : Confirmed (code) · **Statut** : Corrigé · **Lien** : Audit 3, P3-4 (corrigé pour la rotation seulement) ; règle « Workers asynchrones » de `CLAUDE.md`.
- **Code** : `resize_dialog_qt.py` → `_ResizeWorker.run` (`update_page_entries_in_xml_data(state, …, emit_signal=False)`), `_start_resize_worker._restore_after_cancel` ; `deskew.py` → `deskew_entry_data(entry, state)`, appelée par `deskew_qt._DeskewWorker.run` avec le `state` du panneau (`emit_signal=True` : émission de `metadata_pages_signal` depuis le worker) ; `comic_info.py` → `update_page_entries_in_xml_data`.
- **Thread** : le worker, au lieu du thread de l'interface. Il parcourt `images_data`, réécrit les bytes de l'entrée ComicInfo.xml, `comic_metadata['pages']` et `state._page_attrs_by_entry_id`, et pose `state.modified = True`.
- **Scénario A** (redimensionnement) : CBZ avec un ComicInfo.xml contenant `<Pages>`, non modifié → redimensionner 50 pages → Annuler à 50 %. **Constaté** : `_restore_after_cancel` remet les bytes des pages mais pas l'entrée ComicInfo.xml ; les 25 premières `<Page>` gardent les dimensions et tailles redimensionnées, et `state.modified` est remis à `False`, ce qui masque l'écart. Le prochain enregistrement du document écrit des `ImageWidth`/`ImageHeight`/`ImageSize` faux. **Attendu** : annuler rend aussi le ComicInfo.xml d'avant. (L'annulation du redressage passe par le retour au sommet de l'historique, qui restaure aussi ComicInfo.xml.)
- **Scénario B** (fermeture pendant le traitement, Possible) : le worker finit sa page en cours après la fermeture du document et réaffecte l'ancien `_page_attrs_by_entry_id` au `state` du panneau, et pose `state.modified = True` — sur le document suivant s'il a été ouvert et chargé dans cette fenêtre de temps.
- **Correction appliquée** : même modèle que la rotation. `_ResizeWorker.run` ne touche plus à ComicInfo.xml et range les pages réellement redimensionnées dans `resized` ; `_start_resize_worker.on_finished` met à jour leurs `<Pages>` en une fois, sur le thread de l'interface, avant le `save_state` de fin (une annulation ne passe plus par cette mise à jour, `<Pages>` reste celui d'avant). `_DeskewWorker.run` appelle `deskew_entry_data(entry, None)` et range les pages redressées dans `straightened` ; `_run_deskew.on_finished` met à jour leurs `<Pages>`. Le redressage depuis la visionneuse (thread de l'interface) garde son `state`.
- **Tests** : test manuel validé par l'utilisateur (redimensionnement annulé à mi-parcours sur un CBZ dont le ComicInfo.xml contient `<Pages>` : dimensions inchangées dans l'onglet Métadonnées ; redimensionnement et redressage complets : dimensions mises à jour). Toujours manquant : garde AST interdisant `update_page_entries_in_xml_data`, `state.modified` et `metadata_*signal.emit` dans le `run()` d'une sous-classe de `QThread` (P4-3).

### P1-2 · « Vérifier les mises à jour ComicVine » : la réponse d'un document est appliquée au document ouvert entre-temps

- **Certitude** : Confirmed (code) · **Statut** : Corrigé
- **Code** : `comicvine_update_check_qt.py` → `show_comicvine_update_check` (`_on_finished`), `_UpdateDiffDialog._on_update_clicked`. Appelants concernés : `PanelWidget._check_comicvine_updates` (onglet Métadonnées) et l'éditeur ComicInfo.xml (`comicinfo_dialog_qt.py`). Le chemin de la Bibliothèque (`LibraryWindow._action_check_updates_library`) a son propre `state` par fichier : sain.
- **Scénario** : comic A → « Vérifier les mises à jour » → la requête réseau part (1 à 10 s) → fermeture de A, ouverture de B → la réponse arrive.
- **Comportement constaté** : `_on_finished` compare les métadonnées de B à celles de l'épisode de A et affiche les différences ; « Tout mettre à jour » écrit les métadonnées de A dans le ComicInfo.xml de B (`run_when_idle` capture la génération de B, il n'y a donc aucune garde). Effets secondaires : depuis l'éditeur fermé, `on_done` repeuple un éditeur dont l'entrée appartient à A ; si le bouton déclencheur a été détruit, `_restore_busy_widget` lève `RuntimeError`. Le worker n'est jamais libéré (P3-5).
- **Attendu** : la réponse est ignorée si le document a changé.
- **Correction appliquée** : `show_comicvine_update_check` capture `state.doc_generation` au lancement ; `_on_finished` et `_on_error` ignorent la réponse si le document a changé (pas de fenêtre de différences ni d'erreur pour un document fermé) ; la génération est transmise à `_UpdateDiffDialog` (`generation=`), dont `_on_update_clicked` se ferme sans rien écrire dans le même cas. `_restore_busy_widget` ignore un bouton détruit entre-temps. L'inscription par `register_cancel_on_close` n'a pas été ajoutée : la génération suffit, et la requête réseau ne peut pas être interrompue.
- **Tests** : test manuel validé par l'utilisateur (vérification lancée, fermeture du comic et ouverture d'un autre avant la réponse : aucune fenêtre). Test automatique manquant : la décision est dans des fermetures de fonctions Qt (voir « Missing concurrency tests »).

### P1-3 · La chaîne de validation d'un enregistrement reprend après la fermeture du document

- **Certitude** : Confirmed (code) · **Statut** : Corrigé
- **Code** : `file_operations_qt.py` → `_validate_filenames_qt` (branche « Oui » : `info_dlg.finished` → `on_done(True)`), `_run_validation_chain`, `_on_validated` de `save_as_cbz`, `apply_new_names` et `create_cbz_from_images` (aucun ne capture la génération du document).
- **Scénario** : un nom de page contient un caractère refusé (par exemple `..` dans `Fin...jpg`) → Appliquer → « Oui, corriger » → la fenêtre « Correction effectuée » s'affiche → sans la fermer, fermeture de l'onglet et « Fermer sans enregistrer ». `force_close_file` vide l'état, puis `_close_comic_child_dialogs` ferme cette fenêtre : `finished` est émis, la chaîne continue sur l'état vidé.
- **Comportement constaté** : `apply_new_names` et `save_as_cbz` lèvent `TypeError` (`os.path.splitext(None)`), sans écriture ; `create_cbz_from_images` ouvre la fenêtre « Créer un CBZ » pour un panneau vide et peut écrire un CBZ vide, puis poser `current_file` sur un panneau sans page.
- **Attendu** : fermer le document abandonne la chaîne.
- **Correction appliquée** : `_run_validation_chain(steps, on_all_passed, state=None)` capture `state.doc_generation` et s'arrête en silence avant chaque étape et avant `on_all_passed` si le document a été fermé ou remplacé ; `save_as_cbz`, `create_cbz_from_images` et `apply_new_names` lui passent leur `state`. La fenêtre « Correction effectuée » continue de valoir « continuer » à sa fermeture : c'est la garde de génération qui arrête la chaîne.
- **Tests** : test manuel validé par l'utilisateur (le scénario ci-dessus : rien ne se passe après « Fermer sans enregistrer »). Test automatique possible en extrayant `_run_validation_chain` par AST, non ajouté.
- **Remarque, relevée pendant le test (voir C-4)** : `_validate_filenames_qt` refusait tout nom contenant `..` à n'importe quelle position, y compris des noms légitimes.

### P1-4 · Annulations par simple débranchement des slots : un résultat déjà en file d'attente est appliqué quand même

- **Certitude** : Possible (Qt vérifie la connexion au moment où l'appel différé est posté, pas à sa livraison : un résultat émis juste avant l'annulation est livré à un récepteur encore vivant) · **Statut** : Corrigé (non reproductible à la main : course de quelques millisecondes)
- **Code** : slots sans contrôle d'identité — `archive_loader.py` → `ArchiveLoader._on_finished`, `_on_error`, `_on_cancelled` (méthodes du chargeur, qui reste vivant) ; `pdf_loading_qt.py` → `PdfLoader._on_finished` (appellerait `_cleanup_worker()` sur le **nouveau** worker : `wait()` sur le thread de l'interface jusqu'à la fin du nouveau chargement, puis `deleteLater`) ; `import_merge_qt.py` → `import_and_merge_archive._cancel` ; `pdf_loading_qt.py` → `import_and_merge_pdf._cancel` ; `comicvine_dialog_qt.py` → `_park_running_worker` (résultat de recherche périmé affiché après un résultat tiré du cache).
- **Scénario** (chargement d'archive) : le worker émet `load_finished` ; dans la même itération de la boucle d'événements, un clic sur Annuler (ou la fermeture de l'onglet) est traité d'abord → `_detach_worker` ; `_on_finished` est livré ensuite.
- **Comportement possible** : le fichier annulé est installé quand même (`current_file` remis, pages installées) ; si un autre chargement a commencé, ses pages et celles de l'ancien se mélangent.
- **Attendu** : résultat ignoré, comme le font déjà la rotation, la conversion de format, le chargement d'images et la jointure animée (`worker_ref[0] is worker`).
- **Correction appliquée** :
  - `ArchiveLoader._from_current_worker()` (`self.sender() is self._worker`), testé en tête des six slots du chargeur (`_on_progress`, `_on_finished`, `_on_error`, `_on_cancelled`, `_on_file_renamed`, `_on_need_ext_dialog`) ;
  - `PdfLoader._start_pdf_loading` connecte chaque signal par une fonction qui teste `self._worker is worker` ;
  - `import_and_merge_archive` et `import_and_merge_pdf` : `_cancel` pose `cancelled_flag`, testé en premier par les slots de fin (la référence du worker ne peut pas servir : `_cleanup`, connecté avant eux, la remet à `None`) ;
  - fenêtre ComicVine : les slots de `_do_search`, `_go_to_issues`, `_apply_metadata`, `_load_issue_image` et `_load_first_issue_image` vérifient que leur worker est encore le courant.
- **Constat lié, corrigé avec** : `PdfLoader._start_pdf_loading` traite les événements (`processEvents`) avant de brancher les signaux du worker ; un Annuler (ou une fermeture du fichier) traité à ce moment détachait le worker avant son démarrage, puis la suite levait une exception sur `self._worker` devenu `None` et le process PDF confié au worker n'était jamais arrêté (jusqu'à la sortie de l'application). La suite vérifie désormais que le worker est toujours le courant, et sinon tue elle-même son process.
- **Tests** : pas de test automatique (slots Qt) ; la course n'est pas reproductible à la main. Règle ajoutée à `CLAUDE.md` (« Workers asynchrones ») et aux skills `archive-image-loading`, `pdf-loading`, `comicvine-metadata-fetch`.

### P1-5 · PyMuPDF appelé depuis plusieurs threads du process principal

- **Certitude** : Possible (PyMuPDF n'est pas utilisable depuis plusieurs threads ; c'est la raison de l'isolement des panneaux dans un process PDF, voir `tests/test_check_no_shared_pdf_process.py`) · **Statut** : Corrigé (non testé dans l'application : les aperçus de la Bibliothèque ne s'affichent pas sur la machine de l'utilisateur ; garde automatique en place)
- **Code** : `library_db.py` → `_count_pages` (appelée par `_ScanWorker`) ; `library_window.py` → `_PreviewWorker.run` ; `batch_metadata_dialog_qt.py` → `_extract_non_cbz` (couverture PDF, dans `_LoadWorker`) ; `pdf_unlock_qt.py` → `_save_unlocked` (thread de l'interface).
- **Scénario** : scan de la Bibliothèque sur un dossier de PDF pendant que l'utilisateur sélectionne un PDF dans la liste (aperçu) ou qu'un import de métadonnées en lot charge un PDF : deux threads dans MuPDF en même temps.
- **Conséquence possible** : plantage natif de l'application, avec perte du travail non enregistré des deux panneaux.
- **Correction appliquée** : nouveau module sans Qt `pymupdf_lock.py` (`PYMUPDF_LOCK`, `threading.RLock`) ; les quatre accès ouvrent, lisent et ferment leur document dans un bloc `with PYMUPDF_LOCK:`. Un process par accès a été écarté : ces lectures sont courtes et fréquentes (une par fichier PDF au scan), le coût de démarrage d'un process par appel serait disproportionné. Ce verrou empêche deux appels simultanés, pas le plantage dû à un PDF malformé, qui reste le risque connu de ces quatre accès (skill `pdf-loading`).
- **Tests** : `tests/test_check_pymupdf_lock.py` (nouveau, 2 tests : tout `fitz.open` de `modules/qt/` est dans un bloc `with PYMUPDF_LOCK:` ou dans le process dédié ; le scan trouve bien les appels existants). Test dans l'application non réalisé (aperçus indisponibles sur la machine de l'utilisateur) : scan d'un dossier de PDF en parcourant les aperçus.

### P1-6 · Le contrôle « fichier modifié ailleurs » ne couvre pas deux écritures qui se chevauchent

- **Certitude** : Possible · **Statut** : Corrigé (non testé dans l'application, choix de l'utilisateur) · **Lien** : Audit 1, P0-6 (contrôle fait avant l'écriture seulement).
- **Code** : `file_operations_qt.py` → `_write_document_with_progress` (qui traite les événements pendant l'écriture) ; `batch_metadata_dialog_qt.py` → `_save_state_for_file` ; `library_window.py` → `_rewrite_comicinfo_in_cbz`.
- **Scénario** : un panneau enregistre `X.cbz` (plusieurs secondes) ; pendant ce temps, l'import de métadonnées en lot relit l'ancien `X.cbz` et le remplace après le panneau, qui a mémorisé `disk_signature` juste après sa propre écriture.
- **Comportement possible** : le fichier contient les anciennes pages et le nouveau ComicInfo.xml ; si l'utilisateur ferme le panneau (marqué enregistré), ses modifications sont perdues.
- **Correction appliquée** : le registre `batch_claims.py` de P0-1 est étendu aux écritures hors lots. `file_operations_qt._claim_files_for_write(parent, paths)` réserve les fichiers lus, remplacés ou créés le temps de l'écriture, et les libère dans un `finally` : `save_as_cbz` (destination et fichier ouvert), `create_cbz_from_images`, les trois branches de `_write_apply_new_names`, et dans la Bibliothèque `_rewrite_comicinfo_in_cbz` et `_convert_file_to_cbz` (source et CBZ cible). Un fichier détenu par un lot (l'import de métadonnées en lot réserve son fichier courant du chargement à l'enregistrement) est refusé avec une fenêtre d'erreur (nouvelle clé `messages.errors.file_in_batch`, traduite dans toutes les langues et vérifiée) ; un lot qui atteint un fichier pendant l'écriture d'un panneau le laisse de côté (`_claim_file`). Deux panneaux sur le même fichier restent couverts par le contrôle de signature (Audit 1, P0-6) : leurs écritures sont synchrones ou verrouillées, elles ne se chevauchent pas.
- **Tests** : couverts par `tests/test_batch_claims.py` pour le registre ; le refus dans les fenêtres d'enregistrement est en Qt : test dans l'application non réalisé (scénario proposé : import de métadonnées en lot sur un dossier, puis enregistrement depuis un panneau du fichier affiché dans la fenêtre ComicVine : refus avec message).

---

## P2 — Functional async errors

| # | Constat | Certitude | Code | Séquence → effet | Statut et correction recommandée |
|---|---|---|---|---|---|
| **P2-1** | Images en cours de chargement perdues, et texte « Chargement X % » figé, si une archive est ouverte avant leur fin | Confirmed | `PanelWidget._start_image_load.on_finished` | Panneau vide → dépôt d'images → Ctrl+O sur un CBZ avant la fin. Le chargement d'images n'est pas un « chargement remplaçant » (`_replacing_load_in_progress`), donc `ArchiveLoader.load` fait `doc_generation += 1` ; `on_finished` sort sans `_hide()`, sans libérer `_image_worker` ni le jeton `_IMAGE_LOAD_HINT` : images déposées ignorées sans message, texte figé (le lien Annuler l'efface). | **Corrigé** : `PanelWidget._start_replacing_load` arrête le chargement d'images en cours (`_stop_image_load` : texte masqué, jeton libéré) avant d'ouvrir l'archive ou le PDF, et remet ses fichiers en attente avec la génération du nouveau document : ils sont ajoutés au comic une fois chargé (ou ouverts si le chargement échoue). `on_finished` masque aussi son texte avant de sortir sur une génération changée. Manuel, validé. |
| **P2-2** | Aperçu de la Bibliothèque : la couverture du comic précédent s'affiche pour le comic sélectionné | Confirmed (code) | `LibraryWindow._cancel_preview`, `_on_preview_ready` | Le worker A émet `ready` → sélection de B → `wait()` → B démarre ; le `ready` de A est livré ensuite. Si le fichier de B est absent, la couverture de A remplace « aperçu indisponible » et y reste. | **Corrigé** : `_on_preview_ready` ignore un résultat dont l'émetteur (`self.sender()`) n'est plus `self._preview_worker`. Le test de l'utilisateur a révélé un défaut voisin, l'aperçu non vidé au changement de base (C-5). Manuel, validé avec C-5. |
| **P2-3** | Double fin de chargement | Confirmed (code), rare | `LoadWorker._resolve_filepath` → `load_archive` | Un échec du renommage d'extension émet `error` **puis** `cancelled` : `loading_finished` émis deux fois, `_on_loading_finished` exécuté deux fois (historique, fichiers récents, `_run_pending_loads`). | **Corrigé par P1-4**, sans code propre : `_on_error` libère le worker (`self._worker = None`), et le `cancelled` qui suit est ignoré par `_from_current_worker`, son émetteur n'étant plus le worker courant. |
| **P2-4** | Le scan de la Bibliothèque garde le verrou d'écriture SQLite jusqu'à sa fin | Very likely | `LibraryDB.scan` (un seul `commit()` final), connexions séparées, délai SQLite par défaut de 5 s | Pendant un scan long : « Marquer comme lu », réindexation après l'enregistrement d'un panneau (`_on_file_saved`), édition de ComicInfo.xml → thread de l'interface figé 5 s, puis `database is locked` (erreur affichée, ou réindexation perdue sans message). | **Corrigé** : écritures du scan validées au plus toutes les `_SCAN_COMMIT_INTERVAL` secondes (0,2 s, `_commit_if_due` après chaque fichier indexé ou retiré) plutôt qu'à chaque fichier (coût d'une validation par fichier sur un gros dossier) ou une seule fois à la fin. Le mode WAL a été écarté : il ne lève pas le verrou d'écriture entre deux écrivains. Test : `test_library_db.py` (`test_window_can_write_while_a_scan_is_running`, délai mis à 0, écriture d'une seconde connexion pendant le scan). Pas de test dans l'application : la situation demande un scan long et une écriture pendant celui-ci, que l'utilisateur n'a jamais rencontrée. |
| **P2-5** | La lecture d'une macro n'est pas une opération du document | Possible | `macro_engine._read_pages` (`processEvents`) | Un clic sur Rotation dans la mosaïque traité avant la première étape : le `save_state` « avant » de la rotation ne pousse rien, `reading_context_changed` ne voit rien ; le worker de rotation et la macro écrivent la même entrée, une des deux modifications est perdue. Lien : Audit 3, P4-1. | **Corrigé** : `run_macro_on_entries` inscrit la lecture comme opération du document (`begin_operation` avant la lecture, `end_operation` dans un `finally`). Les étapes de la macro passent par les `perform_*` de la visionneuse, qui ne testent pas `operation_running` ; l'annulation à la fermeture de la visionneuse (`rollback_macro_reading`) ne passe pas par Annuler. Le test de l'utilisateur a révélé une régression de cette correction, corrigée (C-6). Manuel, validé avec C-6. |
| **P2-6** | Un ajout en attente qui lève une exception casse `end_operation` | Possible | `AppState.end_operation` | La file est vidée avant l'exécution : les ajouts suivants sont perdus (une page numérisée par exemple). Dans le `finally` de `_write_document_with_progress`, une écriture réussie est présentée comme un échec (`current_file`, `disk_signature`, `modified` non mis à jour). | **Corrigé** : chaque ajout est exécuté dans un `try` (trace dans la console), les suivants sont toujours appliqués. Test : `test_operation_running.py` (`test_failed_addition_does_not_drop_the_next_ones`). |
| **P2-7** | Redimensionnement : une page en échec est ignorée sans message | Confirmed | `_ResizeWorker.run` (`except Exception: pass`) | Même défaut que l'Audit 3, P2-5, corrigé pour la rotation seulement : la page est comptée comme traitée sans l'être. | **Corrigé** : le worker range les pages sans données ou en exception dans `failures` ; `on_finished` les liste dans la fenêtre « Fichiers ignorés » de la rotation (clé existante `messages.warnings.files_ignored.not_transformed`, aucune nouvelle traduction). Échec difficile à provoquer : pas de test dans l'application. |

## P3 — Robustness / resources

| # | Constat | Certitude | Code | Statut |
|---|---|---|---|---|
| **P3-1** | `QPixmap` créé hors du thread de l'interface. Toléré par Qt sous Windows, mais même famille que le plantage de liaisons Python/Qt déjà rencontré (commentaire de `tabs_qt._PagesModelBuilder`). | Possible | `batch_dialogs_qt._pil_to_qpixmap` (7 appels depuis les threads de lot), `library_window._PreviewWorker.run` | **Corrigé** : les threads émettent une `QImage` (`.copy()`, détachée du tampon PIL), convertie en `QPixmap` par le slot sur le thread de l'interface (`_pil_to_qimage` et `_ProgressDialog.set_thumbnail` ; `_PreviewWorker.ready` et `_on_preview_ready`). Règle ajoutée à `CLAUDE.md`. Manuel, validé. |
| **P3-2** | Thread de l'interface bloqué (les deux panneaux figés) | Confirmed | `LibraryWindow._cancel_preview` (`wait()` à chaque changement de sélection) ; `PdfLoader.load._on_dpi_chosen` (`join` jusqu'à environ 5 s) ; « Appliquer » d'un `.cbz` et « Enregistrer la sélection » écrits de façon synchrone, sans progression ; `pdf_unlock_qt._save_unlocked` ; verrou SQLite (P2-4) | **Corrigé** : `_cancel_preview` débranche le worker et le confie à `park_qthread` sans l'attendre ; la fin de la pré-ouverture PDF est attendue par un `QTimer` (`_when_preopen_done`, abandon si `doc_generation` change) ; « Enregistrer la sélection » et les trois branches d'« Appliquer » passent par `_write_document_with_progress` (nouveau paramètre `entries`, enveloppe `_write_cbz_with_overlay`) : progression, verrou du document, abandon si le document change — `_write_cbz_entries`, devenue sans appelant, est supprimée (garde-fou `test_check_atomic_file_writes.py` adapté) ; la copie déverrouillée d'un PDF est écrite par un `QThread` (`_UnlockWorker`). Verrou SQLite : P2-4. Manuel, validé. |
| **P3-3** | Annulation sans effet sur la lecture | Confirmed | `LoadWorker.load_multiple_archives`, phase 2 : `_cancelled` n'y est pas testé ; toutes les archives sont lues après Annuler ou la fermeture du fichier, fichiers gardés ouverts | **Corrigé** : `_cancelled` testé avant chaque archive (phase 1) et chaque page de chaque format (phase 2), sortie sans signal comme `load_archive`. Manuel, validé. |
| **P3-4** | Un lot de conversion ne peut pas être annulé par l'utilisateur, seulement à la fermeture de l'application | Confirmed | `_ProgressDialog.closeEvent` refuse la fermeture ; aucun bouton | **Corrigé** : bouton Annuler (la croix fait de même) → `cancel_event` du lot, rangé par `_start_batch_thread` dans un `threading.local` ; `_raise_if_batch_stopped` (avant chaque écriture du CBZ et au début de chaque fichier, jamais entre l'écriture et la suppression de la source) lève `_BatchCancelled`, sous-classe de `_BatchInterrupted` : CBZ en cours jeté, source gardée, puis `conversion_done` et résumé des fichiers déjà traités. Libellé du bouton : clé existante `buttons.cancel`, aucune nouvelle traduction. Test : `test_batch_zip_writer.py` (`test_cancel_button_leaves_nothing_and_keeps_existing_file`). Manuel, validé. |
| **P3-5** | Workers et fenêtres jamais libérés | Confirmed | `show_comicvine_update_check` (`_running_workers` vidé dans le slot du `finished` personnalisé, sans `dispose_qthread`) ; `_ComicVineUrlDialog` (fenêtre gardée cachée comme enfant du panneau, worker jamais parqué) ; `tabs_qt._PagesModelBuilder` (le `done` périmé d'un ancien builder fait `wait()` puis `deleteLater` sur le builder courant) | **Corrigé** : `_cleanup` appelle `dispose_qthread` ; `_ComicVineUrlDialog` en `WA_DeleteOnClose`, worker libéré dans ses slots de fin (`_release_worker`) ou parqué à la fermeture ; `_on_pages_model_ready` ignore un émetteur qui n'est plus le builder courant, `_drop_pages_builder` commun à `refresh` et `update_pages`. Manuel, validé. |
| **P3-6** | À la sortie, un worker non interruptible qui dépasse 3 s (réseau avec délai de 10 s, WIA, aperçu PyMuPDF) est détruit en cours d'exécution | Possible | `utils.stop_running_qthreads` (délai global) | **Corrigé** : les workers encore actifs après le délai restent référencés (`_qthreads_left_running`) ; à la fin de `main()`, si `qthreads_still_running()`, le process se termine par `os._exit` (flux de sortie vidés) au lieu de la destruction des objets restants. Sortie normale inchangée. Règle ajoutée à `CLAUDE.md`. Situation difficile à provoquer : pas de test dans l'application. |
| **P3-7** | Un thread de surveillance par fichier non-image ouvert dans une application externe, qui interroge le disque jusqu'à 1 h, même après la fermeture du document | Confirmed (mineur) | `open_with_default_app_qt._start_watch_thread` | **Corrigé** : arrêt au changement de `doc_generation` et à la réouverture du même fichier temporaire (`_watch_stops`, un `threading.Event` par fichier). Pas de test dans l'application. |

## P4 — Maintainability

Décision de l'utilisateur : seul P4-3 est corrigé (facile, sans risque pour l'application) ; P4-1, P4-2 et P4-4 ne seront pas traités, ni maintenant ni plus tard — réécrire du code qui fonctionne, dans des zones où une erreur est difficile à détecter (plantages différés, suppression des sources des lots), pour aucun gain visible.

- **P4-1 · Cinq conventions contre les résultats périmés** (**Non traité, définitivement**) : `doc_generation`, identité du worker, numéro de séquence, contenu (`content_snapshot`/`history_top`), simple débranchement des slots ; aucune n'est imposée. Cause de P1-2, P1-3, P1-4, P2-2. Prolonge l'Audit 3, P4-2 (contexte capturé avec `still_valid()`).
- **P4-2 · Six manières de garder un worker en vie** (**Non traité, définitivement**) : `dispose_qthread`, `park_qthread`, `_orphan_workers`, `_dying_workers`, `_active_workers`, `_running_workers`. Dix workers redéfinissent `finished` et masquent le signal natif de `QThread` ; le redimensionnement doit s'en protéger par trois drapeaux (`settled`, `cleaned`, `cancel_requested`).
- **P4-3 · La règle « un worker ne touche pas l'état du document » n'est contrôlée par aucun test** (**Corrigé**) : cause de P1-1. Garde-fou `tests/test_check_worker_document_state.py` (nouveau, 4 tests) : scan AST du code exécuté par le `run()` de chaque `QThread` de `modules/qt/` (ses méthodes et les fonctions du module qu'il appelle, de proche en proche) ; échoue sur toute écriture ou modification d'un attribut d'état du document d'un autre objet que le worker (`images_data`, `comic_metadata`, `modified`, historique, sélection…), tout appel à une fonction qui modifie le document (`update_page_entries_in_xml_data`, `save_state`, `run_when_idle`…) et toute émission de `metadata_signal`/`metadata_pages_signal`. Les entrées traitées (`entry["bytes"]`) et les attributs du worker restent permis. Aucune violation dans les 30 workers actuels ; un auto-contrôle vérifie la détection sur un worker fictif fautif (dont le schéma de P1-1). Liste d'exceptions justifiées `ALLOWED`, vide. Référencé dans `CLAUDE.md`.
- **P4-4 · Sept boucles de lot presque identiques** (**Partiellement traité ; le reste ne sera pas traité**) : la correction de P0-1 a dû être recopiée dans chacune ; `batch_claims.py` met en commun la réservation des fichiers et des noms, mais la boucle reste dupliquée (choix assumé, skill `batch-processing`, « Pourquoi pas de factorisation »).

---

## Constats ajoutés pendant les corrections

| # | Priorité | Constat | Correction | Tests |
|---|---|---|---|---|
| **C-1** | P2 | En corrigeant P0-1 : l'import de métadonnées en lot dont aucun fichier n'ouvrait la fenêtre ComicVine (tous ignorés par « ignorer ceux qui ont déjà un ComicInfo.xml », tous illisibles, ou réservés par un autre lot) ne se terminait jamais : aucun résumé, et l'import restait inscrit, bloquant tout nouvel import sur ces fichiers. | `_load_and_open` en fin de liste appelle `_show_summary` quand aucune fenêtre n'est ouverte. | Manuel |
| **C-3** | P2 | En corrigeant P1-4 : `PdfLoader._start_pdf_loading` traite les événements avant de brancher les signaux du worker ; un Annuler ou une fermeture du fichier traités à ce moment détachaient le worker avant son démarrage, la suite levait une exception sur `self._worker` devenu `None`, et le process PDF confié au worker restait actif jusqu'à la sortie de l'application. | La suite vérifie que le worker est encore le courant, sinon tue son process et s'arrête (détail dans P1-4). | Manuel (course étroite) |
| **C-4** | P2 | Relevé pendant le test de P1-3 : `_validate_filenames_qt` signalait comme invalide (« sortie du dossier ») tout nom contenant `..` à n'importe quelle position — `Fin...jpg`, `Chapitre 1..2.jpg` — et « Oui, corriger » y retirait les doubles points. Seul un segment de chemin égal à `..` fait sortir un fichier du dossier d'extraction. | Contrôle et correction limités au segment entier (`_has_parent_dir_segment`, `_without_parent_dir_segments`, fonctions pures) ; un nom réduit à rien par la correction devient `fichier` + extension, comme avant. | `test_parent_dir_segment.py` (nouveau, 3 tests) ; manuel, validé (`Fin...jpg` enregistré sans signalement) |
| **C-5** | P2 | Test de P2-2 par l'utilisateur : aperçu d'un comic affiché dans la Bibliothèque, puis ouverture d'une autre base par « Bases de données récentes » → l'aperçu du comic de l'ancienne base restait affiché. `_action_open_db` remplace la base ouverte sans passer par `_action_close_db`, seul chemin qui vidait l'aperçu ; `_on_new_db_accepted` (création d'une base) avait le même défaut. Diagnostic confirmé par des prints (`db_ouverte=True apercu_affiche=True` à la seconde ouverture). | `LibraryWindow._clear_preview()` (couverture, chemin et taille, métadonnées, aperçu en cours arrêté), commun à `_on_selection_changed`, `_action_close_db`, `_action_open_db` et `_on_new_db_accepted`. | Manuel, validé |
| **C-6** | P2 (régression de P2-5) | Test de P2-5 par l'utilisateur : après une macro lancée depuis la colonne d'icônes, les icônes de rotation restaient grisées et sans effet jusqu'au changement de sélection. La colonne était rafraîchie pendant la lecture avec le verrou posé (`busy=True`), puis jamais après sa levée. Diagnostic confirmé par des prints (`active=False busy=False has_selected_images=True` après la lecture). | `ImageViewer._macro_run` appelle `callbacks["update_button_text"]` (`PanelWidget._refresh_toolbar_states`) au retour de `run_macro_on_entries`, avant toute autre branche, comme les autres opérations après `end_operation`. Régression jamais publiée : absente du CHANGELOG. | Manuel, validé |
| **C-2** | P4 | Le skill `batch-cb7-convert` affirmait que le lot CBR n'ouvre son archive qu'une fois ; rarfile la rouvre à chaque page lue, ce qui rendait P0-1 possible. | Skill corrigé ; la règle générale (réservations, CBZ incomplet jamais renommé) est inscrite dans `CLAUDE.md` et le skill `batch-processing`. | — |

---

## Async mechanisms audited with no issue found

*No issue found after code analysis* pour :

- **Rotation et miroir** (`image_transforms_qt._run_transform`) : identité du worker, retour arrière seulement après l'arrêt réel du worker (y compris « annulé pendant la dernière page »), `<Pages>` mis à jour sur le thread de l'interface.
- **Conversion de format** (`conversion_dialogs_qt.perform_conversion`) : pages insérées sur le thread de l'interface, identité du worker dans `on_entry_ready`/`on_finished`, verrou tenu jusqu'à la réponse.
- **Jointure animée** (`merge_dialog_qt._start_animated_join`) : données d'entrée copiées, annulation par identité, génération vérifiée.
- **Numérisation, import web, fusions d'archive et de PDF** : génération du document et `run_when_idle` ; un seul scan à la fois entre les deux panneaux.
- **Import de métadonnées en lot** : numéro de séquence des chargements, annulation coopérative de l'écriture, relecture de la source au moment d'enregistrer.
- **Écriture d'un enregistrement** (`_write_document_with_progress`) : verrou d'opération, `_DocumentChangedDuringSave`, ajout pendant l'écriture non marqué enregistré.
- **Visionneuse** : pages chargées de façon synchrone (le scénario « l'image A remplace la B » est impossible) ; timer des GIF arrêté au changement de page et à la fermeture.
- **Vérification de mise à jour de l'application, préchargement des langues** : résultats renvoyés au thread de l'interface par signal.
- **Sortie de l'application** : confirmation si un lot tourne, puis arrêt des lots, des `QThread` et des process, dans cet ordre.
- **Panneau 2 masqué** : `_stop_panel2_activities` (Audit 3, P1-6).

## Fausses pistes écartées

- **Deux lecteurs sur le canal du process PDF** (`PdfLoader.load`, thread `_drain_preopen` et worker) : le thread de vidage s'arrête au plus 5 s après sa dernière attente, et `join(timeout=10)` attend sa fin avant de démarrer le worker. Seul reste un blocage du thread de l'interface (P3-2).
- **Destruction d'un worker dans le slot du `finished` natif de `QThread`** (`_BatchMetadataOrchestrator._retire_save_worker`, `ScanController._cleanup`) : le destructeur de `QThread` attend la fin d'un thread qui est en train de terminer ; seul le signal personnalisé émis à la dernière ligne de `run()` est dangereux (règle de `CLAUDE.md`).
- **Signal de métadonnées émis depuis le worker de redressage** : ses récepteurs sont des méthodes de `MetadataTab`, le signal leur est livré sur le thread de l'interface ; le défaut réel est l'écriture de l'état (P1-1).
- **Annuler pendant une lecture de macro** : détecté par `reading_context_changed` (Audit 3).

## Shared state and synchronization map

| Donnée | Écrivains (thread) | Protection | Suffisante ? |
|---|---|---|---|
| Bytes et image des pages traitées | workers d'opération ; macro (interface) | `running_operations` à l'entrée des commandes | Non pendant une macro (P2-5) |
| `images_data` (liste) | interface seulement, ajouts par `run_when_idle` | verrou + génération | Oui |
| Entrée ComicInfo.xml, `comic_metadata`, `_page_attrs_by_entry_id`, `modified` | interface ; workers de redimensionnement et de redressage (avant correction) | thread de l'interface seulement, depuis P1-1 | Oui depuis P1-1 |
| Historique | interface | verrou (Annuler/Refaire bloqués) | Oui, sauf macro |
| Fichiers sur disque | panneaux, lots, import de métadonnées, Bibliothèque | `batch_claims` (lots, depuis P0-1 ; panneaux et Bibliothèque pendant leurs écritures, depuis P1-6) ; signature lue avant l'écriture (entre panneaux) | Oui |
| Base `.mvdb` | interface et `_ScanWorker` (connexions séparées) | délai SQLite de 5 s ; validations du scan au plus toutes les 0,2 s depuis P2-4 | Oui depuis P2-4 |
| Contexte MuPDF du process principal | scan, aperçu, import de métadonnées, déverrouillage | `PYMUPDF_LOCK`, depuis P1-5 | Oui |
| Listes de workers au niveau du module | interface | — | Oui |

## Stale callback risks

| Résultat asynchrone | Garde |
|---|---|
| Rotation, redressage, redimensionnement, conversion, jointure, chargement d'images, numérisation, import web, fusions | génération (+ identité du worker) — OK |
| Chargement d'archive ou de PDF, fusion d'archive ou de PDF, recherche ComicVine | débranchement seul avant P1-4 ; identité du worker ou drapeau d'annulation depuis — OK |
| Vérification de mise à jour ComicVine | aucune avant P1-2 ; génération du document depuis — OK |
| Chaîne de validation d'un enregistrement | aucune avant P1-3 ; génération du document depuis — OK |
| Aperçu de la Bibliothèque, tableau des pages de l'onglet Métadonnées | aucune avant P2-2 et P3-5 ; émetteur (`self.sender()`) comparé au worker courant depuis — OK |
| Surveillance d'un fichier ouvert dans une application externe | appartenance de la page au document ; arrêt au changement de `doc_generation` depuis P3-7 — OK |
| Import de métadonnées en lot | numéro de séquence — OK |
| Lots de conversion | `batch_claims` — OK depuis P0-1 |

## Missing concurrency tests

**Ajoutés** (suite passée de 589 à 602 tests avec P0-1, à 604 avec P1-5, à 607 avec C-4, à 609 avec les P2, à 610 avec P3-4, puis à 614 avec P4-3) :

| Fichier | Couvre |
|---|---|
| `test_batch_claims.py` (nouveau) | P0-1 : réservations, refus du second lot, deux lancements simultanés (`threading.Barrier`) ; registre utilisé aussi par P1-6 |
| `test_check_worker_document_state.py` (nouveau) | P4-3 (cause de P1-1) : aucun worker ne modifie l'état du document depuis son thread (garde AST, auto-contrôle sur un worker fictif fautif) |
| `test_check_pymupdf_lock.py` (nouveau) | P1-5 : tout appel PyMuPDF du process de l'application sous `PYMUPDF_LOCK` (garde AST) |
| `test_parent_dir_segment.py` (nouveau) | C-4 : seul un segment `..` est refusé, les points dans un nom sont acceptés |
| `test_library_db.py` | P2-4 : écriture d'une seconde connexion pendant un scan (course rendue déterministe par un délai de validation nul et une écriture dans le rappel de progression) |
| `test_operation_running.py` | P2-6 : un ajout en attente en échec n'empêche pas les suivants |
| `test_batch_zip_writer.py` | P0-1 : CBZ incomplet qui ne remplace ni ne supprime un fichier existant ; P3-4 : annulation par le bouton, CBZ en cours jeté sans toucher au fichier de même nom |
| `test_check_atomic_file_writes.py` | P3-2 : adapté à la suppression de `_write_cbz_entries` (`_write_zip_with_progress`, seul écrivain ZIP de `file_operations_qt.py`) |
| `test_batch_copy_pages.py` | P0-1 : `_log_incomplete_cbz` ne touche à aucun fichier |

**Toujours manquants** — les tests existants vérifient des séquences jouées dans l'ordre ; aucun ne reproduit une course entre threads en dehors de `test_batch_claims.py`. À rendre déterministes (événements, barrières, appels déclenchés à la main) plutôt que fondés sur `sleep()` :

- P1-2, P1-3, P1-4, P2-2 : extraire la décision « résultat encore valide ? » (génération et identité capturées) en fonction pure, testée avec des appels dans un ordre inattendu (A après B, après fermeture, après annulation, double appel) ;
- P2-1 : une fonction pure « chargements en cours » couvrant aussi le chargement d'images ;
- P2-4 : deux connexions SQLite sur une base temporaire, la première gardant une transaction ouverte, la seconde devant pouvoir écrire ;
- P2-6 : `end_operation` avec un ajout qui lève une exception, suivi d'un second qui doit s'exécuter ;
- P0-1, lot entier : une boucle de lot extraite, avec une source supprimée entre deux pages (le registre et l'écrivain sont testés, pas la boucle elle-même, imbriquée dans `_run_*`).

## Recommended fixes

P0-1 a été corrigé en premier, à la demande de l'utilisateur, puis les six P1 d'une traite (avec C-3), à sa demande. Suite complète passée (604 tests ; 607 avec C-4). P1-1, P1-2 et P1-3 validés dans l'application ; P1-4 n'est pas reproductible à la main ; P1-5 et P1-6 n'ont pas été testés dans l'application (aperçus indisponibles, choix de l'utilisateur). Restent :

1. **P2** — tous corrigés, d'une traite, à la demande de l'utilisateur (P2-3 par la correction de P1-4) ; suite complète passée (609 tests). P2-1, P2-2 et P2-5 validés dans l'application, avec les constats C-5 et C-6 révélés par ces tests ; P2-4 couvert par un test automatique ; P2-6 et P2-7 non testés dans l'application (test automatique pour P2-6, échec difficile à provoquer pour P2-7).
2. **P3** — tous corrigés, d'une traite, à la demande de l'utilisateur ; suite complète passée (610 tests). P3-1 à P3-5 validés dans l'application ; P3-6 et P3-7 non testés dans l'application (situations difficiles à provoquer).
3. **P4** — P4-3 corrigé (garde-fou `test_check_worker_document_state.py`, suite à 614 tests) ; P4-1, P4-2 et P4-4 ne seront pas traités (décision de l'utilisateur).

---

# Audit 5 — Préservation des formats et des données lors des conversions (version 1.8.8)

- **Période** : octobre 2026 (audit, puis premières corrections intégrées à la version 1.8.8, pas encore publiée au moment des corrections).
- **Objet** : vérifier que les opérations de lecture, conversion, transformation, enregistrement et réencodage préservent ce qui doit l'être — pas seulement que le fichier produit se rouvre : transparence, animation, métadonnées (EXIF, XMP, ComicInfo.xml), profil ICC, profondeur de couleur, qualité, DPI, dimensions, ordre et noms des pages, contenu des pages PDF. Distinguer la perte inhérente à un format cible (alpha d'un JPEG, animation d'un JPEG, passage d'un PDF au matriciel) de la perte causée par MosaicView. Distinct des audits 1 (interactions), 2 (opérations destructives), 3 (machines à états) et 4 (asynchronisme).
- **Méthode** : lecture du code réel de tous les encodeurs et décodeurs (`entries.py`, `image_ops.py`, `image_processing_qt.py`, `file_operations_qt.py`, `batch_dialogs_qt.py`, `pdf_loading_qt.py`, `split_dialog_qt.py`, `merge_dialog_qt.py`, `animated_gif_dialog_qt.py`, outils de dessin de la visionneuse, `comic_info.py`, chargeurs d'archives) ; suivi de chaque propriété depuis le décodage jusqu'à l'encodage final ; reproductions sans Qt avec Pillow 12.3.0, tifffile 2025.10.4, PyMuPDF 1.28.2 et `zipfile` (scripts hors du dépôt, fonctions extraites par AST quand le module importe Qt). Aucune modification de code avant présentation du rapport initial ; corrections ensuite, validées par l'utilisateur dans l'application avec des fichiers de test fournis (CBZ avec ComicInfo.xml piégé, TIFF palette/CMJN/RGBA/1 bit/plusieurs pages, PDF avec lettrage vectoriel, page tournée, image transparente).
- **Code de référence** : MosaicView 1.8.8 (état du dépôt, qui contient les corrections des audits 1 à 4 — la demande d'audit parlait de 1.8.7).

## Executive summary

| Priorité | Constats | Certitude | Statut |
|---|---|---|---|
| **P0** — perte ou corruption de données | 3 | 3 Confirmed (reproduits) | 3 corrigés, validés dans l'application |
| **P1** — altération significative non intentionnelle | 9 | 9 Confirmed (6 reproduits) | 9 corrigés, validés dans l'application (P1-2 par tests automatiques seulement) |
| **P2** — erreurs fonctionnelles de conversion | 13 | 10 Confirmed, 2 Very likely, 1 Possible | 11 corrigés et validés dans l'application ; P2-3 corrigé avec P1-2 ; P2-13 accepté (choix de l'utilisateur) |
| **P3** — robustesse | 8 | 5 Confirmed, 3 Possible | 6 corrigés et validés dans l'application (P3-6 et P3-7 par tests automatiques seulement) ; P3-4 en partie corrigé (noms sans drapeau UTF-8), le reste accepté ; P3-8 accepté (choix de l'utilisateur) |
| **P4** — maintenabilité | 5 | — | P4-2, P4-3, P4-5 corrigés ; P4-4 réglé par P0-2 ; P4-1 traité en 1.10.3 (encodeur commun) |
| **Constats ajoutés pendant les corrections** | 14 | 13 Confirmed, 1 Very likely | C-1, C-3 à C-13 corrigés et validés ; C-2 (documentation) corrigé ; C-14 corrigé (tests automatiques seulement) |

**Formats réellement pris en charge** (d'après le code, `IMAGE_EXTS`) : images JPEG (et ses synonymes JFIF, PJPEG, PJP), PNG et APNG, WebP fixe et animé, GIF fixe et animé, BMP, TIFF (une ou plusieurs pages), AVIF fixe et animé, ICO ; archives CBZ, CBR, CB7, CBT, EPUB (images seulement) ; documents PDF. **MosaicView n'écrit que du CBZ** : aucun chemin CBZ → CB7 ou CBZ → CBR, les allers-retours correspondants sont sans objet. Le JPEG multi-images (MPO, photos de téléphone) n'est pas pris en charge (P2-7).

**Propriétés les plus fragiles** : profil ICC, EXIF (orientation comprise), transparence hors PNG/WebP, 16 bits, contenu des pages PDF, ComicInfo.xml.

**Conversions présentant les principaux risques** : PDF → CBZ en mode « original » (mode par défaut de l'ouverture, seul mode du lot) ; ouverture d'un TIFF isolé ; outil Compression sur JPEG ; édition d'un GIF animé ; jointure de pages transparentes ; réécriture de ComicInfo.xml.

**Solidité constatée** : l'enregistrement d'un CBZ **recopie les octets d'origine sans réencodage** (seule exception : l'écriture du DPI — en-tête JFIF réécrit sans réencodage pour un JPEG, réencodage sans perte pour PNG et TIFF) ; commentaire d'archive conservé ; noms de membres uniques ; tri naturel (1, 2, 10) commun aux chargeurs et aux lots ; rotations et miroirs à 90° sans perte pour les formats sans perte ; animations et TIFF de plusieurs pages traités image par image ; TIFF de plusieurs pages d'une archive découpés en gardant compression, DPI et ICC ; JPEG réencodé avec son sous-échantillonnage et son ICC (contrôlé par mode) ; WebP sans perte qui reste sans perte ; CMJN converti par son profil ICC ; valeurs 32 bits remises à l'échelle au lieu d'être écrêtées.

### Causes communes

| Cause | Constats concernés |
|---|---|
| **Huit encodeurs aux règles divergentes** (ICC, DPI, EXIF, qualité, alpha) : `save_image_to_bytes`, `convert_image_data`, `split._encode_part`, jointure (`_finish_join`), `_normalized_page_bytes`, `create_entries_from_tiff`, fenêtre GIF animé, `transform_*` | P0-2, P1-2, P1-5, P1-6, P1-9, P2-1, P2-3 (→ P4-1 ; même famille que l'Audit 2, P4-1, six lecteurs d'archives aux règles divergentes) |
| **Information perdue dès le décodage** : EXIF jamais lu, `img.info` (ICC, compression TIFF) perdu par toute recomposition, `tifffile.asarray()` qui rend des données brutes sans leur sens (palette, CMJN, 16 bits) | P0-2, P1-2, P1-3, P1-7, P3-1 |
| **Contenu d'une page supposé réduit à son image intégrée** (PDF) | P0-1, P1-4, P3-7 (même famille que l'Audit 1, P0-2 : page PDF perdue en silence avant suppression de la source) |
| **Valeurs écrites sans échappement ni contrôle** dans un format texte | P0-3 |
| **Option de l'utilisateur remplacée par une valeur déduite** (qualité JPEG estimée, boucle, durées) | P1-1, P1-6, P2-4 |
| **Valeurs par défaut de Pillow prises pour des données** (`dpi = (1, 1)` d'un TIFF sans résolution) | C-1 |

---

## P0 — Data loss / corruption

### P0-1 · PDF en mode « original » : seule l'image intégrée est gardée, le texte et les tracés de la page disparaissent ; le lot PDF → CBZ supprime ensuite le PDF

- **Certitude** : Confirmed (reproduit avec PyMuPDF 1.28.2) · **Gravité** : haute — perte définitive du lettrage dans le lot · **Statut** : Corrigé · **Lien** : Audit 1, P0-2 (page PDF perdue en silence)
- **Format source → cible** : PDF → pages de la mosaïque, CBZ (ouverture, fusion dans un comic ouvert, lot PDF → CBZ).
- **Code** : `pdf_loading_qt.py` → `_pdf_persistent_process` (branches `_convert`, `_convert_merge`, `batch_convert`) ; `batch_dialogs_qt.py` → `_run_pdf_conversion._convert_all`.
- **Propriété** : contenu de la page (texte, tracés vectoriels, annotations).
- **Chemin** : `page.get_images()` ; si `len(image_list) == 1 and (not has_text or max_dpi >= 300)`, la page était remplacée par `doc.extract_image(xref)["image"]`.
- **Point de perte** : la condition d'extraction. Une page portant du **texte visible** par-dessus une image d'au moins 300 dpi (lettrage vectoriel des BD numériques) donnait l'image seule ; les tracés vectoriels (cases, bordures) et les annotations n'étaient même pas examinés (`has_text` ne regarde que le texte). Le seuil de 300 dpi supposait une couche OCR invisible, sans pouvoir la distinguer d'un texte visible.
- **Reproduction** : page de 595×842 pt, image de 2480×3508, texte « BULLE DE TEXTE VISIBLE » → `has_text=True`, `max_dpi=300`, `use_raw=True`, image extraite sans le texte.
- **Comportement constaté** : choix « original » coché par défaut dans `DpiDialog` ; le lot n'a pas d'autre mode ; la relecture du CBZ (bon nombre de pages) réussit, puis le PDF est supprimé ou mis à la Corbeille. Lettrage perdu sans aucun signalement.
- **Attendu** : extraire l'image telle quelle seulement si elle est le seul contenu de la page, sinon rendre la page.
- **Correction appliquée** (option A choisie par l'utilisateur : tout texte, même invisible, fait rendre la page ; la détection fine des couches OCR invisibles, option C, a été écartée) : nouveau module sans Qt `pdf_page_images.py`. `raw_page_image(doc, page, image_list, xref)` rend les bytes de l'image seulement si : une seule image, dessinée une seule fois (`page.get_image_info`), droite (transformation sans rotation ni miroir) et couvrant la page (tolérance `_PAGE_COVER_TOLERANCE`) ; aucun texte (`get_text`) ; aucun tracé (`get_drawings`) ; aucune annotation ni champ de formulaire ; page sans `/Rotate` ; image sans `SMask`, `Mask`, `ImageMask` ni `Decode` ; format JPEG, PNG ou WebP. Sinon `None` et la page est rendue. Les trois branches de `_pdf_persistent_process` appellent cette fonction (la décision n'est plus écrite en trois exemplaires).
- **Tests** : `tests/test_pdf_page_images.py` (nouveau, 10 tests, PDF de synthèse construits avec PyMuPDF : page image seule extraite telle quelle ; texte, tracé, annotation, page tournée, image retournée, image avec marges, image avec masque → rendue). Manuel, validé : PDF à lettrage vectoriel ouvert et converti en lot (bulle et texte présents), PDF de scans toujours extrait sans perte.
- **Interactions** : lots × Corbeille × fusion PDF dans un comic ouvert.

### P0-2 · Ouvrir un TIFF isolé convertit chaque page en JPEG et détruit les modes palette, 16 bits, CMJN et alpha

- **Certitude** : Confirmed (reproduit avec tifffile 2025.10.4) · **Gravité** : haute — pages corrompues dans le CBZ produit, source gardée sur le disque · **Statut** : Corrigé · **Lien** : contredit la décision de l'Audit 2, C-3 (TIFF de plusieurs pages d'une archive gardés en TIFF, page par page)
- **Format source → cible** : TIFF ouvert seul (double-clic, dépôt, ajout) → pages de la mosaïque, CBZ.
- **Code** : `entries.py` → `create_entries_from_tiff` ; appelant : `panel_widget.py` → `_ImageLoadWorker.run` (branche `.tiff`/`.tif`).
- **Propriétés** : mode de couleur, alpha, profondeur, format, extension, nombre de pages.
- **Chemin** : `tifffile` en priorité : `page.asarray()` → `Image.fromarray()` → `convert('RGB')` si le mode n'est ni RGB ni L → JPEG qualité 100 → nom renommé en `.jpg` ; repli PIL identique (JPEG). Même pour un TIFF d'une seule page.
- **Point de perte** : le décodage par `tifffile.asarray()`, qui rend des données brutes sans leur sens, puis l'encodage JPEG.

| Source TIFF | Résultat reproduit |
|---|---|
| Palette (index 1 = rouge) | index lus comme niveaux de gris : page **quasi noire** (`L`, valeur 1) |
| Gris 16 bits (30000) | **page blanche** (255, 255, 255) |
| CMJN cyan pur | tableau à 4 canaux lu comme RGBA, K perdu : **rouge** (254, 0, 0) |
| RGBA transparent | alpha supprimé, couleurs cachées visibles |
| Group4 1 bit | tifffile échoue, repli PIL en JPEG |

  Les SubIFD (vignettes, pyramides) étaient en plus **ajoutés comme pages**.
- **Attendu** : la règle des TIFF d'archive — chaque page reste un TIFF, mode, compression, DPI et ICC conservés.
- **Correction appliquée** : `create_entries_from_tiff` réécrite. TIFF d'une seule page (ou que PIL n'ouvre pas) : une entrée avec les bytes d'origine et le nom du fichier. TIFF de plusieurs pages : une entrée par page, `<nom>_page_0001<ext>`, chaque page enregistrée par `_single_page_tiff_bytes` (fonction extraite de `split_multipage_tiff_pages`, désormais commune) ; une page illisible n'arrête plus la lecture des suivantes. Repli `_tifffile_page_bytes` pour une page que PIL ne sait pas décoder, limité aux données sans ambiguïté (gris 8/16 bits, RGB/RGBA 8 bits, réécrites en TIFF sans perte) ; toute autre page est signalée comme illisible. SubIFD ignorés. Règle étendue dans `CLAUDE.md` (« TIFF de plusieurs pages… même règle pour un fichier TIFF ouvert seul »).
- **Tests** : `tests/test_tiff_pages.py` (noms attendus en `.tif` ; nouveaux : TIFF d'une seule page repris octet pour octet, mode et pixels conservés page par page pour palette, CMJN, RGBA, 16 bits et 1 bit, préfixe `NEW-`). Manuel, validé avec des TIFF palette, CMJN, RGBA, 1 bit group4 et palette de trois pages.
- **Interactions** : « Créer un CBZ » à partir d'images isolées ; coller depuis le presse-papiers (même worker).

### P0-3 · ComicInfo.xml réécrit en XML invalide (attributs `<Page>` non échappés, namespace par défaut)

- **Certitude** : Confirmed (reproduit sur `_serialize_comic_xml` extraite par AST) · **Gravité** : haute — métadonnées illisibles par tous les lecteurs, puis effacées · **Statut** : Corrigé
- **Code** : `comic_info.py` → `_serialize_comic_xml`, appelée indirectement par 34 sites (`sync_pages_in_xml_data`, `update_page_entries_in_xml_data`, `update_page_count_in_xml_data`, `write_comic_metadata_from_scraper`, éditeur ComicInfo) — presque toute opération sur les pages réécrit le fichier.
- **Propriété** : métadonnées ComicInfo.xml.
- **Constat** : les valeurs d'attributs de `<Page>` et `<MosaicViewTrace>` étaient concaténées sans échappement : `Bookmark="Tom &amp; Jerry"` relu puis écrit `Bookmark="Tom & Jerry"` → document mal formé. Avec un `xmlns` par défaut, ElementTree nomme les balises `{uri}Title` : la sérialisation écrivait `<{http://…}Title>`, et la lecture (`findtext('Title')`) rendait toutes les métadonnées vides.
- **Conséquence** : ComicInfo.xml illisible pour tous les lecteurs ; au prochain import ComicVine, l'échec d'analyse fait repartir de `ET.Element("ComicInfo")` (`write_comic_metadata_from_scraper`) : toutes les métadonnées existantes remplacées.
- **Correction appliquée** : `_xml_attr` (échappement de `&`, `<`, `>`, `"`, sauts de ligne et tabulations en références de caractère) et `_attrs_xml` (ordre canonique conservé) pour tous les attributs ; `_xml_text` pour le texte ; nom de balise écrit sans namespace ; nouvelle fonction `_comic_fromstring` (parseur durci `_safe_fromstring`, puis namespace retiré des balises et attributs) utilisée par toutes les lectures de ComicInfo.xml de `comic_info.py` et par `comicinfo_dialog_qt._build_xml_bytes`. La balise `<ComicInfo xmlns=…>` reprise des bytes d'origine garde le namespace : les balises sans préfixe restent dans le même namespace. Les autres XML (conteneur EPUB lu par la Bibliothèque) gardent `_safe_fromstring`, qui conserve les namespaces.
- **Tests** : `tests/test_comic_info.py` (5 nouveaux : attributs avec `&`, `"`, `<` relus à l'identique, sauts de ligne dans un attribut, URL avec `&` dans `<MosaicViewTrace>`, namespace par défaut conservé sans balises préfixées, métadonnées d'un ComicInfo à namespace lues). Manuel, validé : marque-page `Tom & "Jerry"` après une rotation et un enregistrement, ComicInfo à namespace lu puis réenregistré.

---

## P1 — Significant unintended alteration

### P1-1 · Outil Compression sur JPEG : la qualité choisie n'est pas celle du fichier écrit

- **Certitude** : Confirmed (reproduit) · **Statut** : Corrigé
- **Code** : `image_processing_qt.py` → `apply_adjustments` (simulation JPEG) puis `apply_image_adjustments` → `entries.save_image_to_bytes`.
- **Chemin** : image encodée à la qualité choisie (q30) puis rouverte ; `save_image_to_bytes` la **réencode** à `detect_jpeg_quality(octets d'origine)` (≈ 95). Le raccourci `ENCODED_BYTES_KEY` n'existe que pour WebP et AVIF.
- **Reproduction** : original q95 de 316 Ko ; q30 directe : 24,9 Ko ; résultat MosaicView : **51,6 Ko** — deux pertes successives, fichier deux fois plus lourd que demandé.
- **Attendu** : reprendre les octets encodés à la qualité choisie, comme pour WebP et AVIF.
- **Correction appliquée** : pour une page JPEG (`_JPEG_EXTS`), les bytes de la simulation sont posés dans `img.info[ENCODED_BYTES_KEY]` (hors aperçu) et repris tels quels par `apply_image_adjustments`. Les deux encodages de la compression (natif WebP/AVIF, simulation JPEG) reportent profil ICC, DPI, EXIF, XMP et commentaire de l'image d'origine (`_kept_metadata`, sur le `img.info` relevé au début d'`apply_adjustments`). Mesuré après correction : 24,9 Ko pour 24,7 Ko en encodage direct.
- **Tests** : `tests/test_page_preservation.py` (`test_jpeg_compression_writes_the_chosen_quality`). Manuel, validé (poids nettement plus faible).

### P1-2 · Profil ICC perdu selon le chemin suivi

- **Certitude** : Confirmed (comportement de Pillow 12.3.0 reproduit) · **Statut** : Corrigé (corrige aussi P2-3)
- **Code** : `entries.save_image_to_bytes`, `image_ops.convert_image_data`, `split_dialog_qt` → `_encode_part`, `merge_dialog_qt` → `_finish_join`.
- **Constat** : `save_image_to_bytes` ne reprend l'ICC des octets d'origine (`_source_encoding_info`) que pour JPEG et WebP ; pour PNG, TIFF et AVIF, il dépend de `img.info`, perdu par `ImageEnhance` (luminosité, contraste, saturation : `blend`) et par toute recomposition `Image.new` (reproduit : `brightness keeps icc: False`). `convert_image_data` ne passe jamais `icc_profile` : cibles JPEG, WebP et GIF sans profil (PNG, TIFF et AVIF le gardent par le repli de Pillow sur `info`). Découpe (JPEG, WebP) et jointure : toujours perdu.
- **Conséquence** : une page Adobe RGB ou Display P3 change de couleurs après une simple luminosité (PNG) ou une conversion JPEG → WebP.
- **Attendu** : une règle ICC unique (profil des octets d'origine, filtré par `_icc_for_mode`) pour tous les formats et encodeurs.
- **Correction appliquée** : `entries.page_icc_profile(img, data, mode=None)` — profil de `img.info`, sinon des bytes d'origine, retenu seulement s'il correspond au mode écrit (`_ICC_SPACE_BY_MODE` complété : `PA`, gris 16 et 32 bits). Utilisée par `save_image_to_bytes` (PNG, TIFF, AVIF en plus de JPEG et WebP), `convert_image_data` (toutes les cibles qui stockent un profil), la découpe, la jointure (profil repris seulement s'il est le même pour toutes les pages) et la normalisation des pages des lots. Pour PNG, TIFF et AVIF, `icc_profile=` est toujours passé à `save()`, même `None` : sans lui, Pillow reprend celui de `img.info`, même s'il ne correspond plus au mode — ce qui corrige aussi P2-3.
- **Tests** : `tests/test_page_preservation.py` (`test_png_keeps_its_profile_after_brightness`, `test_rgb_profile_is_not_written_into_a_grayscale_png`, `test_conversion_keeps_icc_and_exif_without_orientation`). Pas de test manuel (le profil n'est pas visible dans l'application).

### P1-3 · EXIF (orientation comprise), XMP et commentaires supprimés à chaque réencodage ; l'orientation n'est jamais appliquée à l'affichage

- **Certitude** : Confirmed (aucune occurrence de `exif` dans `modules/` ; perte reproduite pour JPEG, PNG et WebP) · **Statut** : Corrigé
- **Code** : tous les encodeurs ; affichage par `mosaic_canvas._pil_to_qimage`, sans `exif_transpose`.
- **Scénario** : photo JPEG `Orientation=6`, affichée droite par les lecteurs qui respectent l'EXIF, couchée dans MosaicView → modification qui n'est pas une rotation (luminosité, recadrage, macro) → tag supprimé → page couchée dans tous les lecteurs.
- **Attendu** : appliquer l'orientation au décodage et réécrire l'EXIF avec `Orientation=1`, ou au minimum conserver l'EXIF (choix à faire avec l'utilisateur).
- **Correction appliquée** (choix de l'utilisateur : afficher droit comme les autres lecteurs, réenregistrer tourné sans orientation, garder le reste de l'EXIF) :
  - Décodage dans le sens d'affichage : `entries.oriented(img)` (`ImageOps.exif_transpose`, sauf images à plusieurs images ; un JPEG MPO est traité comme une photo), `open_page_image(data)`, `ensure_image_loaded` ; dimensions sans décodage `oriented_size`/`page_size`. Appliqué aux vignettes (`create_centered_thumbnail`), à `create_entry` et `get_image_metadata` (dimensions), à `apply_image_adjustments` et aux aperçus des outils de réglage, aux outils de dessin, à la transparence, au redimensionnement, à la renumérotation, à `<Pages>` de ComicInfo.xml, aux macros (taille de page), à l'impression et à l'écriture du DPI d'un PNG/TIFF à l'enregistrement (`_bytes_with_entry_dpi`).
  - Réécriture des métadonnées : `page_metadata`/`metadata_save_kwargs` — EXIF pour JPEG, WebP, AVIF et PNG, XMP pour JPEG, WebP et AVIF, commentaire JPEG ; orientation retirée de l'EXIF **et** du XMP (Pillow la relit dans le XMP), sauf `keep_orientation=True` pour la normalisation des pages des lots (pixels non tournés). Utilisée par `save_image_to_bytes`, la conversion, la découpe, la compression et les lots.
  - Une page jamais modifiée garde ses octets d'origine (orientation comprise), cohérente avec ce qu'affiche MosaicView.
  - Règle ajoutée à `CLAUDE.md` : toute page affichée, mesurée ou modifiée se décode par `ensure_image_loaded`/`open_page_image`, jamais par un `Image.open` direct.
- **Tests** : `tests/test_page_preservation.py` (`test_page_is_shown_upright`, `test_edited_page_stays_upright_and_keeps_its_exif`, `test_conversion_keeps_icc_and_exif_without_orientation`). Manuel, validé (photo affichée droite, toujours droite après luminosité et enregistrement en CBZ).
- **Lien** : la correction a révélé C-4 (EXIF d'un TIFF).

### P1-4 · PDF « original » : rotation de la page ignorée et masque de transparence (SMask) perdu

- **Certitude** : Confirmed (reproduit) · **Statut** : Corrigé (avec P0-1, même mécanisme)
- **Constat** : une page `/Rotate 90` était extraite non tournée (paysage affiché, portrait produit), et `max_dpi` calculé sur le rectangle tourné (424 au lieu de 300). Une image avec `SMask` (`smask=17`) était extraite en RGB sans son masque : une zone transparente posée sur le fond blanc de la page devenait une zone de couleur pleine.
- **Correction appliquée** : `raw_page_image` refuse l'extraction pour une page tournée ou une image masquée (P0-1) ; `best_page_image` (`pdf_page_images.py`), commune aux trois branches, calcule la résolution sur `page.cropbox` (page non tournée).
- **Tests** : `tests/test_pdf_page_images.py` (`test_rotated_page_forces_rendering`, `test_image_with_transparency_mask_forces_rendering`, `test_resolution_ignores_page_rotation`). Manuel, validé (page tournée en paysage, image transparente sur fond blanc).

### P1-5 · Jointure fixe : zones transparentes qui montrent leurs couleurs cachées, pages 16 bits blanches, puis suppression des sources proposée

- **Certitude** : Confirmed (reproduit : collage RGBA sans masque → (255, 0, 0) visible ; `I;16` → blanc) · **Statut** : Corrigé
- **Code** : `image_ops.merge_images_2d`, `merge_images_horizontally`, `merge_images_vertically` (`Image.new('RGB')` + `paste` sans masque). La jointure animée aplatit correctement (`_flatten_on_white`).
- **Attendu** : même composition que la jointure animée, ou résultat RGBA si toutes les sources sont dans un format qui garde l'alpha.
- **Correction appliquée** (choix de l'utilisateur : garder la transparence quand le format de sortie la stocke, zones couvertes par aucune page en blanc) : `merge_images_2d`/`merge_images_horizontally`/`merge_images_vertically` reçoivent `keep_alpha`. `_merge_source` prépare chaque image (16 bits ramenés à 256 nuances par `to_display_mode` ; RGBA avec `keep_alpha`, sinon aplatie sur blanc si elle a de la transparence), `_merge_canvas` crée une planche blanche opaque (RGB ou RGBA), où chaque image est collée sans masque. `MergeDialog._finish_join` choisit le format de sortie **avant** la fusion et pose `keep_alpha` si ce format stocke la transparence (PNG, WebP, AVIF, TIFF, GIF) et qu'une source en a (`_has_alpha`) ; profil ICC repris s'il est commun à toutes les pages. Effet visible : les zones d'une ligne non couvertes par une image plus petite, noires dans `merge_images_vertically`/`merge_images_horizontally`, sont désormais blanches comme le reste de la planche.
- **Tests** : `tests/test_page_preservation.py` (`test_join_keeps_transparency_and_fills_uncovered_areas_in_white`, `test_flattened_join_never_shows_hidden_colors`, `test_16bit_page_joined_is_not_white`). Manuel, validé (damier autour des formes, aucune couleur cachée, blanc hors des pages).

### P1-6 · « Modifier le GIF animé » : durées, transparence, palette et boucle altérées

- **Certitude** : Confirmed (code) · **Statut** : Corrigé
- **Code** : `animated_gif_dialog_qt.py` (valeurs initiales de la fenêtre, création du GIF) ; `entries.create_entry` (`gif_loop`).
- **Constat** : une durée unique (`delay_ms` = **moyenne** des durées) remplace celle de chaque image ; toutes les images sont composées sur fond **blanc** RGB (transparence perdue) et quantifiées avec la **palette de la première** ; `gif_loop = info.get('loop', 0)` : un GIF joué une fois devient une boucle infinie. Le résultat est ajouté comme nouvelle entrée (original gardé) : altération involontaire, pas de perte.
- **Correction appliquée** (choix de l'utilisateur : délai propre à chaque image gardé tant que le réglage n'est pas modifié, sans réglage par image dans la fenêtre — idée notée pour plus tard) :
  - chaque image extraite porte sa durée (`gif_duration`), qui la suit si la liste est réordonnée ; si le réglage « Délai » n'a pas changé, ces durées sont écrites ;
  - transparence gardée : planche RGBA si une image en a, images collées sans masque, fond non couvert blanc ;
  - une palette par image (Pillow quantifie chaque image à l'enregistrement) ;
  - `gif_loop` vaut `None` pour un GIF sans bloc de répétition ; la fenêtre affiche alors 1 répétition et, tant que le réglage n'est pas modifié (`_loop_unset`), le GIF créé reste sans bloc de répétition ;
  - **constaté pendant la correction** : avec `optimize=True`, Pillow rend opaques (blanches) les zones transparentes des images qui suivent la première (reproduit) ; l'option est ignorée quand des images sont transparentes.
- **Tests** : `tests/test_page_preservation.py` (`test_gif_played_once_has_no_loop`) ; le reste dépend de la fenêtre Qt. Manuel, validé après la correction de C-3 (pause sur la 3e image, fond transparent, une seule lecture).

### P1-7 · Pages en gris 16 bits : affichées blanches, et les outils de dessin écrivent une page blanche

- **Certitude** : Confirmed (Pillow : `I;16` → RGBA = (255, 255, 255, 255)) · **Statut** : Corrigé
- **Code** : `mosaic_canvas._pil_to_qimage`, `entries.create_centered_thumbnail` ; outils texte, formes, collage d'image, clonage, flou (`base_img_raw.convert('RGBA')`).
- **Conséquence** : vignette et visionneuse blanches (l'utilisateur peut croire la page vide et la supprimer) ; ajouter un texte remplace les données par du blanc.
- **Correction appliquée** (choix de l'utilisateur : la page reste en gris 16 bits, seuls les pixels dessinés passent à 256 nuances, un dessin en couleur devient gris ; passer la page en couleur reste possible avec l'outil Mode d'image) :
  - affichage : `entries.to_display_mode` (256 nuances, `image_ops._to_writable_mode`) dans `create_centered_thumbnail`, `mosaic_canvas._pil_to_qimage`, `image_viewer_qt._pil_to_qpixmap`/`_compose_on_checkerboard`, la fenêtre GIF animé, la renumérotation et l'impression ;
  - réglages : `apply_adjustments` ramène une page `I;16*`, `I` ou `F` à 256 nuances avant tout réglage — « Mode d'image → RGB » et « Profondeur → 24 bits » la rendaient blanche aussi ;
  - outils de dessin (texte, formes, collage, clonage, flou) : image de travail `drawing_base_image(data)`, résultat passé par `drawn_page_image(data, drawn)`, qui garde la page en 16 bits et n'y écrit que les pixels changés (valeur grise × 257) ; image de travail de la transparence par `drawing_base_image`.
- **Tests** : `tests/test_page_preservation.py` (`test_16bit_page_is_not_shown_white`, `test_16bit_page_converted_to_color_is_not_white`, `test_drawing_keeps_16bit_precision_outside_the_drawing`, `test_drawing_on_an_8bit_page_is_returned_unchanged`). Manuel, validé (dégradé affiché, texte ajouté en gris, passage en couleur sans page blanche).

### P1-8 · Conversion vers TIFF : transparence de palette perdue

- **Certitude** : Confirmed (reproduit : P avec transparence → TIFF → alpha 255) · **Statut** : Corrigé
- **Code** : `image_ops.convert_image_data`, branche TIFF : image P transparente (GIF, PNG à palette) enregistrée en P sans transparence, alors que TIFF sait écrire du RGBA.
- **Correction appliquée** : une image `P` avec `transparency` passe en RGBA avant l'écriture TIFF, dans `convert_image_data` et dans la branche TIFF de `save_image_to_bytes`.
- **Tests** : `tests/test_page_preservation.py` (`test_transparent_palette_converted_to_tiff_stays_transparent`). Manuel, validé.

### P1-9 · Découpe : un WebP sans perte devient avec perte ; les morceaux JPEG perdent leur DPI et leur ICC

- **Certitude** : Confirmed (code) · **Statut** : Corrigé
- **Code** : `split_dialog_qt` → `_encode_part`, qui contourne `save_image_to_bytes` pour JPEG (q100, `subsampling=0`, sans `dpi` ni `icc_profile`) et WebP (`quality=100`, jamais `lossless`).
- **Correction appliquée** : `_encode_part` garde sa qualité maximale propre, et ajoute le DPI (`image_dpi`, sinon `entry["dpi"]`), le profil ICC (`page_icc_profile`) et les métadonnées (`metadata_save_kwargs`) ; un WebP sans perte (`_webp_is_lossless`) donne des morceaux sans perte. Les autres formats passaient déjà par `save_image_to_bytes`, qui applique désormais les mêmes règles.
- **Tests** : aucun automatique (fonction imbriquée dans la fenêtre Qt). Manuel, validé (morceaux WebP sans perte).

---

## P2 — Functional conversion errors

Constats d'origine ci-dessous ; corrections dans le tableau qui suit. P2-3 a été **corrigé par la correction de P1-2** (`icc_profile` toujours passé à `save()` pour PNG, TIFF et AVIF, filtré par `page_icc_profile` ; test `test_rgb_profile_is_not_written_into_a_grayscale_png`). Les onze autres P2 corrigés l'ont été d'une traite, après les choix de l'utilisateur, et validés dans l'application ; P2-13 est **accepté**.

| # | Constat | Certitude | Code |
|---|---|---|---|
| **P2-1** | Conversion vers PNG : DPI non écrit (la branche PNG ne le passe pas à `save()`, alors que Pillow sait l'écrire) ; DPI tronqué par `int()` (299,9994 → 299) | Confirmed | `convert_image_data` |
| **P2-2** | Conversion vers WebP jamais sans perte, même depuis PNG ou WebP sans perte au réglage « Maximum » ; aucune option | Confirmed | `convert_image_data`, `_QualityDialog` |
| **P2-3** | PNG et TIFF écrivent un profil ICC qui ne correspond pas au mode (profil RGB dans une image L après un changement de mode, reproduit), contrairement à la règle `_icc_for_mode` appliquée à JPEG et WebP | Confirmed | `save_image_to_bytes` |
| **P2-4** | Conversion animée : sans `loop` source (GIF joué une fois), WebP, APNG et AVIF bouclent à l'infini ; animé → JPEG, BMP, TIFF ou GIF fixe garde la première image sans avertir, puis « Supprimer les originaux » retire l'animation | Confirmed / Possible | `convert_image_data`, `show_conversion_complete_dialog` |
| **P2-5** | Conversion 16 bits → PNG ou TIFF réduite à 8 bits alors que ces cibles gardent les 16 bits (`_to_writable_mode` appliquée à toutes les cibles) | Confirmed | `convert_image_data` |
| **P2-6** | EPUB : pages triées par nom de fichier et non par ordre de lecture (spine) ; dossiers réduits au nom de base | Very likely | `ArchiveLoader._get_namelist`, `load_archive` |
| **P2-7** | JPEG MPO (photos de téléphone, Pillow : format `MPO`, `n_frames=2`) : refusé par le lot images → CBZ comme « multi-frame » ; renommé `.mpo` par l'import web, donc plus reconnu comme image | Confirmed | `_run_img_conversion`, `web_import_qt` |
| **P2-8** | Format de réencodage choisi d'après l'extension, jamais d'après le contenu : un PNG nommé `.jpg` devient JPEG (alpha aplati, avec perte) à la première modification. L'import web corrige l'extension, le chargement d'archive non | Possible | `save_image_to_bytes` |
| **P2-9** | Restaurer l'original (profondeur, mode, effets) ne met pas à jour `ImageSize` de `<Pages>` | Confirmed | `perform_restore_*` (`color_depth_tool_qt.py`, `image_mode_tool_qt.py`, `effects_tool_qt.py`) |
| **P2-10** | Export d'une page : la boîte native permet de changer l'extension, les octets sont écrits tels quels (contenu ≠ extension) ; l'export n'ajoute pas le DPI que l'enregistrement CBZ ajoute (pages PDF) | Confirmed | `save_selection_to_folder` |
| **P2-11** | Lots d'images → CBZ : `ZIP_STORED` imposé, préférence de compression ZIP ignorée | Confirmed | `_run_img_conversion`, `_run_imgs_to_single_cbz` |
| **P2-12** | Outils de dessin : tout passe en RGBA ; un JPEG en niveaux de gris devient un JPEG RGB, un PNG 1 bit, L ou P devient RGBA (`_orig_mode` mémorisé mais utilisé seulement pour aplatir) | Confirmed | texte, formes, collage, clonage, flou |
| **P2-13** | Réencodage d'un WebP ou AVIF avec perte toujours à qualité 95 (`detect_jpeg_quality` rend 95 hors JPEG) ; rotation à 90° d'un JPEG réencodée avec perte au lieu d'une transposition sans perte | Confirmed | `save_image_to_bytes` |

**Corrections appliquées :**

| # | Statut | Correction | Tests |
|---|---|---|---|
| **P2-1** | Corrigé | `convert_image_data` écrit le DPI dans la cible PNG, et l'arrondit (`round()`) au lieu de le tronquer : un PNG stocke sa résolution en points par mètre, relue 299,9994 pour 300. | `test_png_conversion_writes_the_resolution_rounded` |
| **P2-2** | Corrigé (choix A : case dans la fenêtre) | Case « Sans perte » (`_QualityDialog._lossless_cb`, clé `dialogs.convert.lossless`) pour le WebP seulement : elle désactive presets et curseur, et `perform_conversion` → `_ConversionWorker` → `convert_image_data(..., lossless=True)` écrit un WebP sans perte (images fixes et animées). Vérifié avec la version de Pillow embarquée : JPEG et AVIF ne savent pas être sans perte (même à qualité 100, l'image n'est pas identique) ; PNG, TIFF, BMP et GIF le sont toujours. | `test_lossless_webp_conversion_is_pixel_identical` |
| **P2-4** | Corrigé (choix A : avertissement) | Nombre de lectures traduit d'un format à l'autre par `image_ops._animation_loop_for` : GIF sans valeur `loop` → 1, `0` → 0, `N` → N+1 en WebP et PNG animé (l'AVIF n'enregistre pas cette valeur). Fenêtre de fin de conversion : `on_finished` compte les originaux animés convertis vers un format sans animation et `_ConversionCompleteDialog` affiche `messages.questions.conversion_complete.animation_lost` au-dessus des boutons (avertissement non bloquant, couleur de texte du thème). | `test_gif_played_once_stays_played_once_in_webp_and_png` |
| **P2-5** | Corrigé | Le gris 16 bits (`I;16*`) converti en PNG ou TIFF est écrit tel quel au lieu de passer par `_to_writable_mode`. | `test_16bit_page_converted_to_png_or_tiff_stays_16bit` |
| **P2-6** | Corrigé | `archive_names.epub_reading_order` (spine de l'OPF, puis images de chaque document dans leur ordre d'apparition, couverture déclarée en tête, ordre des noms si l'EPUB est incomplet ; expressions régulières, aucun parseur XML) et `epub_page_name` (rang de lecture devant le nom de base, `0001_…`, pour que l'ordre survive aux tris et aux autres lecteurs), appliqués par les trois branches ZIP d'`ArchiveLoader` et par `import_merge_qt.py` ; `without_epub_rank` retrouve le nom de base pour rattacher les erreurs de lecture (`_attach_read_errors`). | `tests/test_image_names_and_order.py` (3 tests EPUB) ; `test_archive_member_reading.py` adapté |
| **P2-7** | Corrigé | Un JPEG MPO compte pour une seule image dans les deux fonctions du lot images → CBZ (`_run_img_conversion`, `_run_imgs_to_single_cbz`) et dans `_normalized_page_bytes` ; l'import web associe `MPO` à `jpg`. | Manuel (lot sur un dossier contenant une photo MPO) |
| **P2-8** | Corrigé (choix 3A-1 : correction dès l'ouverture) | `archive_names.name_for_real_format` : à l'ouverture et à l'ajout (`entries.create_entry`), une page dont l'extension annonce un autre format que le sien prend l'extension de son vrai format, `extension_corrected_from` garde l'ancienne (info-bulle `tooltip.extension_corrected`) et `_install_loaded_pages` marque le comic modifié. Même règle dans les lots CBR/CB7/CBT (`_copy_pages_to_cbz`) et images → CBZ. Seuls les formats gérés sont concernés ; une extension synonyme (`.jpeg`, `.tiff`) est gardée. | `tests/test_image_names_and_order.py` (5 tests) |
| **P2-9** | Corrigé | `perform_restore_color_depth`, `perform_restore_image_mode`, `perform_restore_effect` mettent à jour la ligne de la page dans `<Pages>` (`update_page_entries_in_xml_data`) et effacent `_hash`. | Manuel |
| **P2-10** | Corrigé (choix A, avec la précision de l'utilisateur : extension ajoutée, rien retiré) | Export d'une seule page : si l'extension tapée ne désigne pas le format de la page (`archive_names.same_image_format`), l'extension de la page est ajoutée (`xxx.png` pour un JPEG → `xxx.png.jpg`) ; ce nom complété n'ayant pas été vu par la boîte native, `ExistingFilesDialog` demande avant de le remplacer. Toutes les pages exportées passent par `_bytes_with_entry_dpi`, comme dans un CBZ. | Manuel |
| **P2-11** | Corrigé (confirmé par l'utilisateur) | Les deux fonctions du lot images → CBZ écrivent avec `zip_compression_kwargs(get_zip_compression_level())`, comme les autres lots. La documentation présentait l'absence de compression comme un choix voulu ; le niveau par défaut (0) reste sans compression. | — |
| **P2-12** | Corrigé (choix A : mode d'origine rendu) | `entries.drawn_page_image` rend la page dans son mode d'origine après un outil de dessin : niveaux de gris (dessin aplati sur blanc puis en gris), 1 bit (seuil à 128), `LA`, palette hors GIF (palette de 256 couleurs recalculée, transparence comprise), en plus du gris 16 bits (P1-7). Un dessin en couleur devient gris ; passer la page en couleur reste le rôle de l'outil Mode d'image. | `test_drawing_on_a_grayscale_jpeg_page_stays_grayscale`, `test_drawing_on_a_1bit_page_stays_1bit`, `test_drawing_on_a_palette_png_keeps_a_palette_and_its_transparency` |
| **P2-13** | Accepté (choix de l'utilisateur) | Aucune modification. La qualité d'un WebP ou d'un AVIF avec perte n'est pas inscrite dans le fichier : aucun outil ne peut la retrouver, seulement l'estimer grossièrement ; 95 ne dégrade pas l'image. Une rotation JPEG sans perte demanderait d'embarquer un outil externe (`jpegtran`), jugé disproportionné ; un tel outil ne mesure pas la qualité. | — |

## P3 — Robustness

Constats d'origine ci-dessous ; corrections dans le tableau qui suit. Six P3 corrigés d'une traite après les choix de l'utilisateur, P3-4 et P3-8 acceptés ; la partie « noms sans drapeau UTF-8 » de P3-4 a ensuite été corrigée, à la demande de l'utilisateur.

| # | Constat | Certitude |
|---|---|---|
| **P3-1** | Compression TIFF perdue après un outil qui recompose l'image (fichier non compressé, taille multipliée) ; cible TIFF de la conversion non compressée | Confirmed |
| **P3-2** | `transform_animated_gif` : images pleines avec `disposal=2` et requantification à chaque image (fichier plus lourd, couleurs requantifiées) ; commentaire du GIF perdu | Confirmed |
| **P3-3** | PNG RGB 48 bits ouvert en 8 bits par Pillow (toute modification réduit la profondeur) ; gris 16 bits réduit par `_to_filterable` — réduction nécessaire, jamais signalée | Confirmed |
| **P3-4** | ZIP : dates et attributs des membres non conservés ; noms anciens sans drapeau UTF-8 décodés en cp437 (caractères faux si la source était en cp1252) ; fichiers `__MACOSX/._*` chargés comme pages corrompues et recopiés par les lots | Confirmed / Possible |
| **P3-5** | DPI non isotrope réduit à sa valeur x (`entry["dpi"] = dpi[0]`) | Confirmed |
| **P3-6** | `entries.detect_jpeg_quality` encode environ 51 JPEG à chaque appel (à chaque enregistrement d'une modification JPEG) | Confirmed |
| **P3-7** | PDF : un JPEG extrait brut ne porte ni le profil ICCBased ni, avant P0-1, le tableau `/Decode` (CMJN Adobe inversé) — `/Decode` est désormais refusé par `raw_page_image`, l'ICC reste perdu | Possible |
| **P3-8** | Redressage automatique : coins remplis de blanc opaque (`fillcolor="white"`) sur une page RGBA | Possible |

**Corrections appliquées :**

| # | Statut | Correction | Tests |
|---|---|---|---|
| **P3-1** | Corrigé | `entries.tiff_save_compression(img, data, default="raw")` : compression de l'image, sinon des bytes d'origine, **toujours passée** à Pillow (sans valeur, Pillow reprend celle de `img.info`, même incompatible) ; LZW à la place d'une compression qui ne convient pas au mode écrit (CCITT hors 1 bit, JPEG hors RGB/L/CMJN), d'un TIFF JPEG (Pillow le réencoderait à qualité 75) et de toute compression exotique. Utilisée par `save_image_to_bytes`, `convert_image_data` (LZW par défaut : conversion vers TIFF compressée) et `transform_multipage_tiff`. A corrigé au passage C-8. | `test_tiff_page_keeps_its_compression_after_an_edit`, `test_group4_page_turned_gray_is_written_with_a_compatible_compression`, `test_multipage_group4_tiff_can_be_rotated`, `test_conversion_to_tiff_is_compressed_without_loss`. Manuel, validé (2,2 Mo au lieu d'environ 6 Mo ; le poids baisse quand la page s'éclaircit, signe que la compression agit) |
| **P3-2** | Corrigé | `transform_animated_gif` : frames réécrites avec leurs couleurs exactes quand elles tiennent dans une palette (`_exact_palette_frame`, comptage rapide `getcolors(257)` d'abord) ; `disposal=1` sans transparence (Pillow n'écrit que ce qui change), `disposal=2` avec (vérifié : `disposal=1` laisse alors voir la frame précédente) ; commentaire passé explicitement. Mesuré : écart de couleur 15 → 0, fichier plus léger que l'original. Le commentaire n'était en fait pas perdu dans le cas reproduit (Pillow le gardait par `img.info`), mais l'aurait été après les nouvelles frames à palette. | `test_rotated_gif_keeps_exact_colors_comment_and_durations` (avec et sans transparence). Manuel, validé |
| **P3-3** | Corrigé (choix A : avertir sans bloquer) | Garder le 16 bits partout est impossible avec Pillow (aucun mode couleur 16 bits par canal, filtres en 8 bits). Bandeau non bloquant en bas de la visionneuse (`bit_depth_warning_qt._BitDepthWarning`, clé `viewer.bit_depth_warning`) quand l'outil choisi réduirait la page : `entries.page_high_depth` → `"color16"` (PNG ou TIFF 16 bits par couleur : tout outil) ou `"gray16"` (réglages et transparence). | `test_pages_above_8_bits_per_color_are_detected`. Manuel, validé (thème, langue, police, clic absorbé) |
| **P3-4** | En partie corrigé (choix de l'utilisateur) | Fichiers `__MACOSX` et dates : acceptés — les fichiers `__MACOSX` restent visibles (ils sont dans l'archive, l'utilisateur décide), les pages réécrites prennent la date du jour (elles ont été modifiées ce jour). **Noms sans drapeau UTF-8 : corrigés dans un second temps, à la demande de l'utilisateur.** La mesure a montré que le constat d'origine était incomplet : sont aussi mal lus les noms UTF-8 sans le drapeau (outils Mac et Linux) et les majuscules accentuées des noms cp850 (dossier compressé de Windows en français : `L'Île` lu `L'╫le`). Première règle envisagée (UTF-8, puis cp850 si la lecture cp437 contient des caractères non latins) écartée après mesure : 7 noms cp1252 sur 22 y devenaient des noms faux d'apparence normale (`café` lu `cafÚ`). Règle retenue (`archive_names.zip_member_name`) : UTF-8 valide avec des caractères non ASCII → UTF-8 ; nom cp437 peu plausible (caractères non latins, ou majuscule accentuée collée après une minuscule) → cp850 s'il est plausible, sinon cp1252 ; sinon inchangé. Sur 22 noms × 4 codages : tout juste en UTF-8, cp437 et cp850, 19 sur 22 en cp1252 (limite : accent sur la première lettre d'un mot cp1252, `épisode` lu `Úpisode`). Appliquée à l'ouverture (`open_zip`, `fix_zip_names` : `ZipInfo.filename` et `NameToInfo` corrigés, jamais `orig_filename` que zipfile compare à l'en-tête local) dans le chargeur, l'ajout d'archive, la recompression en lot, l'import de métadonnées en lot et la Bibliothèque. | `tests/test_image_names_and_order.py` (3 nouveaux : quatre codages, lecture par nom, noms marqués UTF-8 intacts) ; `test_batch_metadata_save.py` adapté (`open_zip` dans l'espace de noms de la fonction extraite). Manuel, validé (CBZ UTF-8, cp850 et cp1252 ; enregistrement ; recompression) |
| **P3-5** | Corrigé | `entries.page_dpi(entry, img)` : couple `(x, y)` de l'image repris tant que sa valeur horizontale est celle d'`entry["dpi"]`, sinon la nouvelle valeur dans les deux sens. Utilisée par `save_image_to_bytes` et `convert_image_data`. | `test_different_horizontal_and_vertical_resolutions_are_kept`. Manuel, validé (fichier exporté relu : 300 × 600) |
| **P3-6** | Corrigé | Tables de référence de `detect_jpeg_quality` calculées une seule fois par session (`_jpeg_quality_tables`), même estimation. | `test_jpeg_quality_estimate` |
| **P3-7** | Corrigé | `pdf_page_images` : profil `/ICCBased` de l'image ajouté aux bytes extraits sans réencodage avec perte (APP2 d'un JPEG, PNG réécrit sans perte), sauf un profil sRGB (`_is_srgb`). **Constaté pendant la correction** : PyMuPDF déclare un profil sRGB pour toute image qu'il insère ; l'ajouter changeait les bytes d'une image extraite telle quelle, ce qui faisait échouer `test_page_made_of_one_image_is_extracted_as_is` (et pytest, en calculant la différence de deux images de plusieurs centaines de Ko, semblait bloqué). | `test_extracted_image_gets_the_color_profile_stored_apart` (JPEG et PNG) |
| **P3-8** | Accepté (choix de l'utilisateur) | Coins blancs gardés ; l'utilisateur recadre ensuite. Le redressage manuel remplit désormais lui aussi de blanc (C-7). | — |

## P4 — Maintainability

Constats d'origine ci-dessous ; corrections dans le tableau qui suit.

| # | Constat |
|---|---|
| **P4-1** | Huit encodeurs aux règles divergentes (ICC, DPI, EXIF, qualité, alpha) — cause de P1-2, P1-5, P1-9, P2-1, P2-3 ; même famille que l'Audit 2, P4-1. **Partiellement traité** par les corrections des P1 : profil ICC (`page_icc_profile`), métadonnées (`metadata_save_kwargs`), résolution (`image_dpi`) et décodage (`open_page_image`, `drawing_base_image`) ont désormais une règle commune utilisée par tous les encodeurs ; les encodeurs eux-mêmes restent distincts (qualité, choix du format) |
| **P4-2** | `IMAGE_EXTS` défini 9 fois ; correspondances extension → format dupliquées (`ext_map`, `_PAGE_FORMATS`, `ext_to_format`, `_ANIMATED_EXT_TO_FORMAT`, `_DPI_WRITABLE_EXTS`, `_JPEG_EXTS`) |
| **P4-3** | Deux fonctions `detect_jpeg_quality` aux algorithmes différents (`entries.py`, `image_processing_qt.py`) |
| **P4-4** | TIFF isolé et TIFF d'archive suivaient des règles opposées (cause de P0-2) — **réglé par la correction de P0-2** (`_single_page_tiff_bytes` commune) |
| **P4-5** | CMJN : les lots convertissent en RGB par le profil ICC, l'enregistrement depuis un panneau garde le CMJN, l'affichage convertit sans profil |

**Corrections appliquées :**

| # | Statut | Correction | Tests |
|---|---|---|---|
| **P4-1** | Traité (version 1.10.3) | Encodeur commun : `entries.encode_page` (mode, transparence, profil ICC, résolution, métadonnées, qualité, sous-échantillonnage JPEG, WebP sans perte, compression TIFF — LZW par défaut —, tailles d'icône) et `entries.encode_frames` pour une animation ou un TIFF de plusieurs pages (mêmes règles), chaque appelant ne fixant que format et qualité. Y passent : l'enregistrement d'une page (`save_image_to_bytes`), la conversion (image fixe et animée), la découpe, la jointure (fixe et animée), la normalisation des lots, les pages d'un TIFF multipage, les transformations des images à plusieurs images (`transform_*`, qui perdaient profil, métadonnées et résolution d'une animation) et la simulation de compression de la visionneuse. Un BMP transparent est écrit avec un en-tête qui déclare la transparence, et les outils l'autorisent. Restent à part, justifiés : vignettes, aperçus, fichiers hors du comic, pages neuves (presse-papiers, PDF, numérisation, création d'icône ou de GIF animé). | `tests/test_encode_page.py`, `tests/test_join_encoding.py`, garde-fou `tests/test_check_page_encoding.py` |
| **P4-2** | Corrigé | `IMAGE_EXTS` et `JPEG_EXTS` définies une seule fois dans `archive_names.py` (module sans Qt) et importées partout : les 9 copies identiques de la liste des images et les 3 copies des extensions JPEG remplacées par un import, sans changement de comportement. Les 4 listes plus courtes (vignettes des lots CB7 et CBT, nombre de pages et couverture de la Bibliothèque, sans `.ico`/`.jfif`/`.pjpeg`/`.pjp`) remplacées aussi, à la demande de l'utilisateur : la Bibliothèque compte désormais les pages comme la mosaïque. `IMAGE_EXTS` appelée par son nom partout, sans alias (`image_exts` de `batch_dialogs_qt.py` supprimé). Les tables extension → format restent distinctes : chacune a un rôle propre (formats que la jointure sait écrire, extension cible d'une conversion, formats animés), ce ne sont pas des copies d'une même donnée. | `test_page_count_uses_the_same_image_list_as_the_mosaic` ; `test_save_dpi_bytes.py` adapté (`JPEG_EXTS` dans l'espace de noms de la fonction extraite). Manuel, validé (CBZ à pages `.jfif` : 4 pages et bonne couverture dans la Bibliothèque) |
| **P4-3** | Corrigé | `image_processing_qt.detect_jpeg_quality` (curseur de départ de l'outil Compression, 5 paliers) délègue à `entries.detect_jpeg_quality` (moindres carrés), en gardant `None` pour une image qui n'est pas un JPEG (le curseur part alors de 100 pour un WebP ou un AVIF, comme avant). Commentaires de `compression_tool_qt.py` qui citaient les 5 paliers mis à jour. | `test_compression_tool_uses_the_same_jpeg_quality_estimate` |
| **P4-5** | Corrigé (choix de l'utilisateur : affichage seulement, enregistrement inchangé) | `entries.to_screen_mode` : une page CMJN convertie en RVB par son profil ICC (`cmyk_to_rgb`), réservée à l'écran et à l'impression (vignettes, visionneuse, aperçu de la renumérotation, impression). Outils de dessin, jointure et GIF animé gardent `to_display_mode` ; l'enregistrement depuis la mosaïque recopie la page, toujours en CMJN. Mesuré sur une page CMJN FOGRA39 : vert (30, 160, 60) affiché (50, 220, 6) avant, (40, 152, 60) après. Les lots gardent leur conversion en RVB. | `test_cmyk_page_is_shown_through_its_profile`. Manuel, validé |

---

## Constats ajoutés pendant les corrections

| # | Priorité | Constat | Correction | Tests |
|---|---|---|---|---|
| **C-1** | P3 | Relevé pendant le test manuel de P0-2 : l'info-bulle d'un TIFF sans résolution affichait « DPI : 1 ». Pillow annonce `dpi = (1, 1)` pour un TIFF sans balise de résolution, et cette valeur suit l'image dans ses copies (`img.info`) : elle était affichée, mémorisée comme résolution de la page et **écrite** dans les fichiers produits (découpage d'un TIFF de plusieurs pages, conversion, modification, normalisation des lots, jointure). Défaut antérieur à l'audit, élargi par P0-2 au TIFF isolé. | `entries.image_dpi(img)` : résolution `(x, y)` ou `None`, une résolution d'1 dpi ou moins valant absence de résolution (la balise TIFF ne suffit pas : elle disparaît dans les copies, le `(1, 1)` reste). Utilisée à la place de `img.info.get("dpi")` par `create_entry`, `get_image_metadata`, `save_image_to_bytes`, `split_multipage_tiff_pages`, `create_entries_from_tiff`, `image_ops` (`transform_multipage_tiff`, `convert_image_data`), `merge_dialog_qt._finish_join`, `batch_dialogs_qt._normalized_page_bytes`. | `test_tiff_pages.py` (3 nouveaux : TIFF sans résolution → `None`, y compris après copie ; 300 dpi conservés ; découpage sans résolution écrite). Manuel, validé (« DPI : non défini » au lieu de 1, 300 dpi pour le TIFF qui en porte) |
| **C-2** | P4 | Documentation : le skill `archive-image-loading` présentait la conversion en JPEG des TIFF isolés comme le comportement voulu ; le skill `image-format-conversion` affirmait que le DPI source est préservé, alors que la branche PNG ne l'écrit pas (P2-1). | Skills `archive-image-loading`, `image-format-conversion`, `pdf-loading`, `batch-pdf-convert`, `comicinfo-metadata-editor` et `check-embedded-versions` mis à jour. | — |
| **C-3** | P0 (antérieur à l'audit) | Relevé pendant le test manuel de P1-6 : « Modifier le GIF animé » perdait **toujours la première image** du GIF. Diagnostic confirmé par des prints : 3 images reçues à l'ouverture de la fenêtre, 2 à la création. `_update_metadata` (texte d'informations de la fenêtre) lisait la première image puis libérait sa mémoire (`free_image_memory`) ; une page normale est relue depuis ses bytes, mais les images extraites d'un GIF n'existent qu'en mémoire : la première était perdue avant même le clic sur Créer. Le GIF d'origine restait dans la mosaïque (le résultat est une nouvelle entrée). | Mémoire libérée seulement si l'image peut être relue (`first.get("bytes")`). | Manuel, validé (3 images, rond rouge présent) |
| **C-4** | P0 (régression de la correction de P1-3, jamais publiée) | Relevé par la suite de tests (`test_image_formats.py`, rotations d'un TIFF RGBA) : pour un TIFF, `getexif()` de Pillow rend les balises de structure du fichier lui-même (largeur, hauteur, emplacement des données…), pas un bloc EXIF. `page_metadata` les relisait comme métadonnées, et `save_image_to_bytes` les réécrivait dans le TIFF tourné, avec les anciennes dimensions : image abîmée. | `page_metadata` ne lit plus d'EXIF dans un TIFF ; `metadata_save_kwargs` n'en écrit jamais dans un TIFF (Pillow les fusionne avec les balises qui décrivent l'image). Une conversion vers TIFF ne garde donc pas les métadonnées d'appareil photo. | `test_image_formats.py` (rotations TIFF, existant) ; `test_page_preservation.py` (`test_tiff_page_rotation_keeps_its_size_and_pixels`) |
| **C-5** | P3 (antérieur à l'audit) | Relevé pendant le test manuel de P1-1 : après Ctrl+Z / Ctrl+Y, l'info-bulle d'une vignette gardait le poids d'avant jusqu'au prochain mouvement de souris. Diagnostic par prints : la page était bien restaurée (2 082 535 → 211 318 octets), seul le texte affiché n'était pas recalculé (calculé aux seuls événements de survol). Correction hors du périmètre de l'audit, faite à la demande de l'utilisateur. | `MosaicCanvas.refresh_item_tooltip()` recalcule l'info-bulle affichée pour l'item sous le curseur ; `OverlayTooltip.is_visible()` ; appelé par `undo_redo_qt.restore_state_qt`. | Manuel, validé |
| **C-6** | P3 (antérieur à l'audit) | Relevé pendant le test manuel de P2-4 : un GIF joué une fois, converti en WebP, se jouait en boucle dans la visionneuse. Le fichier produit était correct (`loop=1`, relu avec Pillow) : la lecture animée de la visionneuse rejouait toujours une animation en boucle, quel que soit le nombre de lectures du fichier. Correction hors du périmètre de l'audit, faite à la demande de l'utilisateur. | `entries.animation_play_count(entry)` : nombre de lectures d'après l'en-tête du fichier (règles de `_animation_loop_for` : GIF sans valeur = 1, `N` = N+1 ; WebP et PNG animé : `N` ; `0` et AVIF : en boucle). `ImageViewer._animate_gif_frame` compte les lectures et s'arrête sur la dernière image, ▶ relançant depuis la première. | `test_viewer_plays_animation_as_many_times_as_the_file_says`. Manuel, validé (GIF et WebP joués une fois, GIF en boucle inchangé) |
| **C-7** | P0 (antérieur à l'audit) | Relevé en vérifiant les opérations sur le gris 16 bits pour P3-3 : `Image.rotate` avec interpolation (bilinéaire, bicubique) d'un angle quelconque écrase une image `I;16` (valeurs plafonnées à 255, page presque noire) — redressage manuel et automatique. Reproduit avec Pillow seul. | `entries.rotate_page_image(img, angle, fillcolor)` : image `I;16*` tournée en entiers 32 bits puis ramenée en 16 bits (bornée à 0-65535) ; utilisée par `straighten_tool_qt.perform_straighten` et `deskew.deskew_entry_data`. À la demande de l'utilisateur, le redressage manuel remplit aussi les coins de blanc, comme l'automatique. | `test_straightened_16bit_page_keeps_its_values`. Manuel, validé |
| **C-8** | P0 (antérieur à l'audit) | Relevé pendant la correction de P3-1 : une page TIFF 1 bit compressée en CCITT Group 4 (scans noir et blanc) passée en niveaux de gris ou retouchée gardait `compression="group4"` dans `img.info`, que Pillow réutilisait : erreur d'écriture puis plantage du programme (reproduit, code de sortie 139) ; un TIFF de plusieurs pages Group 4 ne pouvait jamais être tourné (le repli « sans compression » échouait aussi, Pillow reprenant `img.info`). | Corrigé par `tiff_save_compression` (P3-1), compression toujours passée explicitement. | Tests de P3-1. Manuel, validé |
| **C-9** | P2 (antérieur à l'audit) | Relevé par l'utilisateur pendant les tests de P3 : une visionneuse ouverte n'était pas rafraîchie après une rotation ou un miroir faits depuis la mosaïque ; même défaut, vérifié dans le code, pour le redimensionnement, le redressage automatique et la lecture d'une macro par une autre visionneuse. `render_mosaic` ne prévient la visionneuse que des pages déplacées ou retirées, pas d'un contenu modifié. Correction faite à la demande de l'utilisateur. | `refresh_image_viewers_after_external_undo_redo(state, except_viewer=None)` appelée en fin de `image_transforms_qt._run_transform`, `resize_dialog_qt._start_resize_worker`, `deskew_qt._run_deskew` et `MacroViewerMixin._macro_run` (autres visionneuses). | Manuel, validé |
| **C-10** | P3 (antérieur à l'audit) | Même vérification : le texte « nom (position/total) » en bas de la visionneuse n'était calculé qu'à l'affichage d'une page — un renommage, une renumérotation ou des pages ajoutées ou retirées ailleurs le laissaient faux. | `ImageViewer._set_name_label_pages` / `_update_name_label` (pages retrouvées par identité), appelée par `_sync_with_document` et par `NameEdit._save_state_after_rename`. | Manuel, validé |
| **C-11** | P2 (régression de la correction de P4-2, publiée en 1.8.8) | Signalé par l'utilisateur après la publication : déposer un ou plusieurs dossiers sur MosaicView ne faisait plus rien (ni fenêtre de choix du traitement par lot, ni message). La correction de P4-2 a supprimé l'alias `image_exts` de `batch_dialogs_qt.py`, mais `drop_handler_qt._show_batch_drop_dialog` l'importait encore, dans un import local à la fonction : `ImportError` à chaque drop de dossier, avalée par Qt dans le gestionnaire du drop (trace console seulement). Le drop de fichiers, qui ne passe pas par cette fonction, n'était pas touché. Cause établie par lecture du code (nom absent du module), sans prints. La recherche des imports restants lors de P4-2 n'a pas couvert les imports locaux sous alias (`image_exts as _image_exts`). | `_show_batch_drop_dialog` importe `IMAGE_EXTS` depuis `archive_names` (même liste qu'avant). Piège documenté dans `CLAUDE.md` (supprimer ou renommer un nom : chercher aussi les imports locaux) et dans les skills `drag-and-drop` et `batch-processing`. Entrée [1.8.9] du CHANGELOG. | Manuel, validé |
| **C-12** | P2 (antérieur à l'audit) | Relevé en vérifiant, après C-11, que chaque nom importé d'un module du projet y existe (scan AST de `MosaicView.py` et `modules/`) : `PanelWidget._batch_metadata` (import de métadonnées en lot lancé depuis le menu) importait `drop_handler_qt._show_centered_msgbox`, qui n'existe plus. Un dossier choisi sans CBZ/CBR/CB7/CBT/PDF levait une `ImportError` avalée par Qt : aucun message. | `ErrorDialog` non modale, mêmes clés que la branche équivalente du drop (`dialogs.batch_metadata.no_files_title`/`_message`), titre en `_wt()`, textes en lambdas. Entrée [1.8.9] du CHANGELOG. Skill `batch-processing` mis à jour. | Manuel, validé |
| **C-13** | P4 (antérieur à l'audit) | Même scan : `_PdfSummaryDialog._on_ok` (fin d'un lot PDF → CBZ) importait `pdf_unlock_qt.show_batch_pdf_unlock_dialog`, une fonction qui n'a jamais existé dans aucune version ; l'erreur était masquée par un `except Exception: pass`. Aucun déverrouillage en lot n'était donc jamais proposé ; les PDF protégés par mot de passe propriétaire restent convertis, et leur source conservée. | Appel mort retiré (choix de l'utilisateur, plutôt que de créer la fonctionnalité), avec les trois clés du bilan qui ne servaient qu'à lui (`owner_protected_pdfs`, `is_permanent`, `safe_delete_file`) ; aucun changement visible. Skills `batch-pdf-convert` et `batch-processing` corrigés (ils décrivaient ce déverrouillage comme existant). | Manuel, validé |
| **C-14** | P0 (antérieur à l'audit ; Very likely, conditions rares : support retiré, disque plein ou défaillant pendant l'écriture) | Signalé par une revue de code externe, puis vérifié dans le code et élargi. Dans `save_as_cbz`, le CBZ écrit n'était relu (`verify_written_cbz`) que si l'utilisateur demandait la suppression de l'original, **après** que `current_file`, `modified = False` et `mark_history_saved` avaient été appliqués ; en cas d'échec, l'original était gardé mais rien n'était défait : le document passait pour enregistré dans un fichier abîmé, et sa fermeture ne demandait plus confirmation — modifications perdues (l'original ne les contient pas). Constats ajoutés à la vérification : sans demande de suppression, aucune relecture ; l'enregistrement par-dessus le fichier ouvert (« Enregistrer sous » sur lui-même, « Appliquer » sur un CBZ) remplaçait l'original sans aucun contrôle ; les conversions de `_write_apply_new_names` (`_after_cbz_converted`, `_after_pdf_converted`) appelaient `_finish_apply_new_names` même après l'échec, qui marquait le document enregistré. | Une relecture complète à chaque enregistrement a été écartée par l'utilisateur (plusieurs secondes sur un gros comic). `utils.check_written_cbz_structure` : contrôle de structure sans décompression (répertoire central, nombre de fichiers, en-têtes locaux, débordement des données), appelé dans `_write_document_unlocked` sur le temporaire avant `os.replace` — échec = erreur d'enregistrement ordinaire, destination intacte, document resté « modifié » ; couvre tous les enregistrements depuis un panneau. `_write_zip_with_progress` retourne le nombre de fichiers écrits. Relecture complète inchangée avant suppression ; en cas d'échec, `_mark_save_unverified` repasse le document à « modifié » (`undo_redo.mark_history_unsaved`), et `_done(False)` remplace `_finish_apply_new_names` dans les conversions. Skills `save-export` (dont une description périmée de `_SavingOverlay`, qui passe par `canvas_overlay_qt`) et `undo-redo`, `CLAUDE.md` mis à jour. Entrée [1.8.9] du CHANGELOG. | `test_utils_atomic_write.py` (6 nouveaux : CBZ correct avec dossier, mauvais nombre de fichiers, fichier tronqué, en-tête local abîmé, message nommant le fichier final, original gardé quand le contrôle échoue dans `replace_file_atomically`). Pas de test manuel (échec d'écriture difficile à provoquer) |

---

## Formats and conversions audited with no issue found

- **CBZ / CBR / CB7 / CBT → CBZ** (panneau et lots) : octets recopiés, ordre naturel, commentaire ZIP, homonymes renommés, dossiers aplatis dans l'ordre de lecture, relecture avant suppression de la source.
- **Rotations et miroirs** : sans perte pour PNG, TIFF, BMP, GIF ; mode, palette, alpha conservés ; animations et TIFF de plusieurs pages traités page par page.
- **JPEG → JPEG** (modification) : sous-échantillonnage, ICC (contrôlé par mode) et DPI conservés.
- **WebP sans perte** : reste sans perte, y compris animé.
- **Conversions vers JPEG et BMP** : alpha aplati sur blanc (perte inhérente au format, documentée) ; **vers GIF** : transparence gardée.
- **Animations converties vers WebP, APNG, AVIF** : nombre d'images, ordre et durées conservés (hors boucle, P2-4).
- **CMJN → RGB** par le profil ICC (`cmyk_to_rgb`) ; valeurs `I`/`F` remises à l'échelle ; limites `FORMAT_MAX_SIZE`.
- **PDF rendu** (DPI choisi, ou page non extractible) : fond blanc (`alpha=False`, perte normale du passage en matriciel), JPEG q100, extension corrigée par `pdf_image_ext`, DPI écrit à l'enregistrement sans réencodage.
- **Restaurer l'original** : la page restaurée est l'octet pour octet d'avant le premier changement de l'outil sur cette page (rattachée à la page, Audit 2, P1-1) ; seul `ImageSize` de `<Pages>` n'est pas resynchronisé (P2-9).
- **Fausses pistes écartées** : `zipfile` décode les anciens noms en cp437, qui partage avec cp850 les accents usuels (é = 0x82) — seul un nom écrit en cp1252 est mal relu (P3-4) ; les rotations à 90° des formats sans perte passent par `transpose` (aucune interpolation) ; la compression TIFF est conservée par Pillow à travers les copies (`info`), elle n'est perdue qu'après une recomposition (P3-1).

## Data properties preservation matrix

| Propriété | Lecture | Représentation interne | Conversion | Save | Batch | Préservée ? |
|---|---|---|---|---|---|---|
| Alpha | OK (TIFF isolé : P0-2, corrigé) | octets d'origine | JPEG, BMP aplatis (inhérent) ; TIFF palette gardée depuis P1-8 | octets bruts | bruts | Oui hors formats sans alpha (jointure : P1-5 corrigé) |
| Animation | OK (drapeaux, durées) | octets + images à la demande | images et durées OK ; boucle (P2-4) | brute | refusée (images) / brute | Partielle (P2-4) ; édition GIF corrigée (P1-6, C-3) ; boucle et avertissement corrigés (P2-4), lecture dans la visionneuse (C-6) |
| ICC | OK | `img.info`, repris des bytes d'origine (`page_icc_profile`) | gardé si le format le stocke (P1-2) | brut ou `page_icc_profile` | converti en sRGB (CMJN) | Oui depuis P1-2 |
| EXIF / XMP | orientation appliquée (`oriented`) | dans les bytes d'origine | gardé sans orientation (sauf TIFF) | gardé sans orientation | gardé, orientation comprise | Oui depuis P1-3 (pas en TIFF, C-4) |
| Profondeur | gris 16 bits OK, affiché en 256 nuances ; 48 bits → 8 | — | 16 → 8 inutile (P2-5) | brute ; dessin : 16 bits gardés (P1-7) | I/F normalisés | Partielle (P2-5, P3-3) ; P2-5 et modes gris, 1 bit, palette après un dessin (P2-12) corrigés, reste P3-3 |
| Dimensions | sens d'affichage (`oriented_size`) | `img_width`/`img_height` | OK | OK | OK | Oui (PDF tourné : P1-4, corrigé) |
| Ordre des pages | tri naturel | liste | — | ordre de la liste | tri naturel | Oui (EPUB : P2-6, corrigé) |
| Qualité | — | — | réglage respecté | qualité estimée ; Compression : qualité choisie | q100 si normalisé | Oui depuis P1-1 (WebP/AVIF à 95, P2-13, accepté) ; WebP sans perte possible (P2-2) |
| DPI | `image_dpi` (C-1) | `entry["dpi"]` (valeur x) | PNG perdu, troncature (P2-1) | écrit | conservé | Partielle ; oui depuis P2-1 (export d'une page : P2-10) |
| Contenu des pages PDF | rendu ou image intégrée | octets | — | brut | idem | Oui depuis P0-1 |
| ComicInfo.xml | `_comic_fromstring` | octets XML | — | réécrit | — | Oui depuis P0-3 |

**Allers-retours** (état au moment de l'audit) : PNG → WebP → PNG avec perte, sans option sans perte (P2-2) ; JPEG → PNG → JPEG : ICC perdu à l'étape JPEG (P1-2), EXIF perdu (P1-3), DPI perdu à l'étape PNG (P2-1) ; CBZ → CBZ identique (seules les dates des membres changent, P3-4). Après les corrections des P1, seuls la perte de l'option sans perte (P2-2) et le DPI d'un PNG converti (P2-1) restent. Après les corrections des P2 : PNG → WebP sans perte → PNG identique pixel pour pixel ; JPEG → PNG → JPEG garde ICC, EXIF et DPI (perte JPEG inhérente seulement).

## Missing format/conversion tests

**Ajoutés** (suite passée de 614 à 636 tests avec les P0 et P1-4, à 639 avec C-1, à 655 avec les P1 et C-4, à 670 avec les P2, à 671 avec C-6, puis à 683 avec les P3 et C-7, à 686 avec les noms ZIP de P3-4, puis à 689 avec les P4, puis à 690 avec C-11 à C-13, puis à 696 avec C-14) :

| Fichier | Couvre |
|---|---|
| `test_pdf_page_images.py` (nouveau, 10 tests) | P0-1, P1-4 : extraction brute seulement pour une page réduite à son image ; résolution calculée sur la page non tournée |
| `test_tiff_pages.py` (10 nouveaux, noms attendus modifiés) | P0-2 : TIFF isolé gardé en TIFF, mode et pixels conservés par type ; C-1 : TIFF sans résolution |
| `test_comic_info.py` (5 nouveaux) | P0-3 : attributs échappés, namespace par défaut |
| `test_check_no_swallowed_loop_errors.py` | liste `ALLOWED` adaptée : la boucle de résolution des images d'une page PDF n'existe plus qu'une fois (`pdf_page_images.best_page_image`) |
| `test_page_preservation.py` (nouveau, 16 tests) | P1-1 (qualité de la compression JPEG), P1-2 (profil après luminosité, profil RGB refusé en niveaux de gris), P1-3 (page affichée droite, EXIF gardé sans orientation après modification et conversion), P1-5 (transparence gardée, fond blanc, aucune couleur cachée, 16 bits), P1-7 (affichage, passage en couleur, dessin gardant les 16 bits), P1-8 (palette transparente vers TIFF), P1-6 (GIF joué une fois), C-4 (rotation d'un TIFF) |
| `test_save_dpi_bytes.py` | adapté : `_bytes_with_entry_dpi`, extraite par AST, utilise `open_page_image` |
| `test_page_preservation.py` (8 nouveaux) | P2-1 (DPI d'un PNG converti, arrondi), P2-2 (WebP sans perte identique), P2-4 (GIF joué une fois en WebP et PNG), P2-5 (16 bits gardés en PNG et TIFF), P2-12 (dessin sur une page en gris, 1 bit, palette), C-6 (nombre de lectures d'une animation) |
| `test_image_names_and_order.py` (nouveau, 8 tests) | P2-8 (extension d'après le vrai format, page renommée et signalée), P2-6 (ordre de lecture EPUB, repli sur l'ordre des noms, rang dans le nom), `same_image_format` (P2-10) |
| `test_archive_member_reading.py` | adapté : erreurs de lecture rattachées aux pages d'EPUB nommées par leur rang |
| `test_page_preservation.py` (10 nouveaux) | P3-1 et C-8 (compression TIFF gardée, Group 4 passé en gris, TIFF Group 4 de plusieurs pages tourné, conversion vers TIFF compressée), P3-2 (couleurs exactes d'un GIF tourné, avec et sans transparence), P3-5, P3-6, P3-3 (détection des pages 16 bits), C-7 (rotation d'une page 16 bits) |
| `test_pdf_page_images.py` (2 nouveaux) | P3-7 : profil ICC rangé à part ajouté aux images extraites (JPEG, PNG) |
| `test_image_names_and_order.py` (3 nouveaux) | P3-4 : noms ZIP sans drapeau UTF-8 relus dans leur vrai codage (UTF-8, cp437, cp850, cp1252), lecture par nom, noms marqués UTF-8 intacts |
| `test_batch_metadata_save.py` | adapté : `open_zip` ajouté à l'espace de noms de `_save_state_for_file`, extraite par AST |
| `test_page_preservation.py` (2 nouveaux) | P4-3 (même estimation de qualité JPEG pour l'outil Compression), P4-5 (page CMJN affichée par son profil) |
| `test_library_db.py` (1 nouveau) | P4-2 : nombre de pages compté avec la liste unique des extensions d'image |
| `test_save_dpi_bytes.py` | adapté : `JPEG_EXTS` ajouté à l'espace de noms des fonctions extraites |
| `test_utils_atomic_write.py` (6 nouveaux) | C-14 : contrôle rapide de la structure d'un CBZ écrit, original gardé si ce contrôle échoue |
| `test_check_internal_imports.py` (nouveau, 1 test) | C-11 à C-13 : scan AST statique, sans Qt, de `MosaicView.py` et `modules/` — chaque nom importé d'un module `modules.…`, imports locaux compris, doit y être défini au niveau module ou désigner un sous-module |

**Toujours manquants** (critères : propriétés comparées à une référence calculée directement avec Pillow ; égalité des pixels pour les formats sans perte, PSNR au-dessus d'un seuil et taille comparée à un encodage direct pour les formats avec perte — jamais la seule réouverture du fichier) :

- P1-6 (durées et transparence) et C-3 : création d'un GIF par la fenêtre — la logique est dans la fenêtre Qt, à extraire en fonction pure pour la tester ;
- P1-9 : découpe d'un WebP sans perte — `_encode_part` est imbriquée dans la fenêtre Qt ;
- C-5 : rafraîchissement de l'info-bulle — dépend de Qt ;
- P2-4 : avertissement de la fenêtre de fin de conversion — dépend de Qt ;
- P2-7 : lot images → CBZ sur une photo MPO — la boucle est imbriquée dans le lot (fonction extraite par AST à prévoir) ;
- P2-9, P2-10 : `<Pages>` après « Restaurer l'original », nom complété à l'export d'une page — dépendent de la visionneuse et de la boîte native ;
- C-6 : arrêt de la lecture dans la visionneuse — dépend de Qt (seul le nombre de lectures est testé) ;
- C-14 : document repassé à « modifié » après l'échec de la relecture complète (`_mark_save_unverified`) — dépend des fenêtres de confirmation Qt.

## Recommended fixes

Les trois P0 et P1-4 ont été corrigés d'une traite, à la demande de l'utilisateur, puis C-1 ; suite complète passée (639 tests) ; tous validés dans l'application. Les huit autres P1 ont ensuite été corrigés d'une traite, après les choix de l'utilisateur (P1-3 : afficher droit et réenregistrer tourné ; P1-5 : transparence gardée si le format la stocke, fond non couvert blanc ; P1-6 : délai propre à chaque image tant que le réglage n'est pas modifié ; P1-7 : page gardée en 16 bits, seuls les pixels dessinés à 256 nuances), avec P2-3 et les constats C-3, C-4 et C-5 ; suite complète passée (655 tests) ; tous validés dans l'application, sauf P1-2 (tests automatiques seulement, le profil n'étant pas visible dans l'application). Restent :

1. ~~**Les P2**~~ — faits : onze P2 corrigés d'une traite après les choix de l'utilisateur (P2-2 : case « Sans perte » pour le WebP ; P2-4 : avertissement dans la fenêtre de fin ; P2-8 : extension corrigée dès l'ouverture ; P2-10 : extension ajoutée au nom tapé ; P2-12 : mode d'origine rendu après un dessin), P2-13 accepté, avec le constat C-6 ; suite complète passée (671 tests) ; tous validés dans l'application. Trois nouvelles clés de traduction (`dialogs.convert.lossless`, `messages.questions.conversion_complete.animation_lost`, `tooltip.extension_corrected`), traduites dans toutes les langues et vérifiées (skill `verify-translation`, mode par clés : 9 corrections de vocabulaire et de ponctuation).
2. ~~**Les P3**~~ — faits : six P3 corrigés d'une traite après les choix de l'utilisateur (P3-3 : avertissement sans blocage ; P3-4 et P3-8 acceptés, puis la partie « noms sans drapeau UTF-8 » de P3-4 corrigée, suite passée à 686 tests), avec les constats C-7 à C-10 ; suite complète passée (683 tests) ; validés dans l'application. Nouvelle clé `viewer.bit_depth_warning`, traduite dans toutes les langues et vérifiée (3 reformulations : lituanien, letton, estonien). Constat annexe, non corrigé : les garde-fous `test_check_*` relisent chacun tout le code de `modules/qt/`, environ 23 s sur les 50 s de la suite ; une lecture unique partagée est proposée.
3. ~~**P4-2, P4-3, P4-5**~~ — faits (P4-5 : affichage seulement, à la demande de l'utilisateur) ; suite passée à 689 tests ; validés dans l'application.
4. **P4-1** : traité en 1.10.3 — encodeur commun `entries.encode_page` / `encode_frames`, garde-fou `tests/test_check_page_encoding.py`.
La clé de traduction `dialogs.gif_animated.creating_quantizing`, devenue inutilisée par la correction de P1-6 (plus de quantification faite par MosaicView), a été retirée des 46 fichiers de langue, après vérification qu'aucun code, test, page web ni outil ne l'utilisait.

---

# Audit 6 — Sécurité, fichiers malformés et entrées hostiles (version 1.8.9)

- **Période** : octobre 2026 (audit, puis corrections intégrées à la version 1.8.9, pas encore publiée au moment des corrections).
- **Objet** : déterminer si un fichier, une archive, une image, un PDF, une réponse réseau ou une autre donnée externe spécialement conçue peut provoquer un plantage, une corruption ou une perte de données, un blocage, une consommation excessive de ressources, l'écrasement d'un fichier inattendu, l'accès à un emplacement inattendu, l'exécution d'un code ou d'une commande, ou le contournement d'une validation. Distinguer une entrée inhabituelle mais légitime d'une entrée réellement dangereuse : un fichier malformé qui produit une simple erreur n'est pas une vulnérabilité. Distinct des audits 1 (interactions), 2 (opérations destructives), 3 (machines à états), 4 (asynchronisme) et 5 (préservation des formats).
- **Méthode** : cartographie de toutes les frontières entre données externes et internes (archives, images, PDF, ComicInfo.xml, ComicVine, import Web, `.url`/`.webloc`, base `.mvdb`, macros, glisser-déposer, canal d'instance unique) ; lecture du code de chaque point d'entrée jusqu'à l'usage final (chemin, sous-processus, affichage, écriture) ; reproductions sans Qt dans un dossier de travail hors du dépôt : `7z.exe` embarqué (noms de membres à jokers), création de fichiers piégés sur NTFS (point final, `:`, `::$DATA`), `os.walk` sur une jonction NTFS, temps d'exécution des expressions régulières de l'import Web, registre de formats de Pillow 12.3.0, code de `rarfile` 4.3. Deux points dépendant de Qt ou de Windows ont été confirmés par l'utilisateur dans l'application avec des CBZ de test inoffensifs (P0-2, P1-1). Aucune modification de code avant présentation du rapport initial ; corrections ensuite, à la demande de l'utilisateur.
- **Code de référence** : MosaicView 1.8.9 en cours (dépôt au commit `0ac1d05`, qui contient les corrections des audits 1 à 5 ; la demande d'audit parlait de 1.8.7). Python 3.11.9, Pillow 12.3.0, PyMuPDF 1.28.2, rarfile 4.3.

## Executive summary

| Priorité | Constats | Certitude | Statut |
|---|---|---|---|
| **P0** — sécurité critique / intégrité des données | 2 | 2 Confirmed (reproduits ; P0-2 confirmé dans l'application) | 2 corrigés, validés dans l'application |
| **P1** — vulnérabilité significative | 2 | 1 Confirmed (confirmé dans l'application), 1 Possible | 2 corrigés ; P1-1 validé dans l'application, P1-2 par tests automatiques seulement |
| **P2** — fichiers malformés | 7 | 5 Confirmed, 2 Possible | 7 corrigés (P2-3 autrement que recommandé, après vérification) ; validés dans l'application ou par tests automatiques |
| **P3** — ressources / robustesse | 7 | 2 Confirmed, 3 Very likely, 2 Possible | P3-1 (CB7 dans un second temps, version 1.8.10), P3-4, P3-7 corrigés ; P3-5 et P3-6 corrigés (1.8.10) ; P3-2, P3-3 non corrigés (raisons dans les fiches) |
| **P4** — maintenabilité / défense en profondeur | 6 | — | P4-2 et P4-4 réglés par P1-2 et P0-2 ; P4-1 en partie (garde-fou AST ajouté en 1.8.10, fonction commune écartée) ; P4-3 et P4-6 corrigés (1.8.10) ; P4-5 corrigé en 1.10.3 |
| **Constats ajoutés pendant les corrections** | 16 | — | C-1 et C-2 sans correction nécessaire ; C-3 à C-16 corrigés (version 1.8.10), validés dans l'application sauf C-7 (traduction, vérifiée par les contrôles lexicaux), C-11 et C-12 (tests automatiques) ; C-10 et C-13 à C-16 antérieurs à l'audit et sans rapport avec la sécurité |

**Frontières d'entrée identifiées** : 18 (détail dans « Input validation map »).

**Principales surfaces d'attaque** : noms et contenu des membres d'archives ; métadonnées (ComicInfo.xml, ComicVine) affichées dans des `QLabel` ; fichiers non-image ouverts avec l'application par défaut ; décodeurs d'images (Pillow) et de PDF (PyMuPDF) ; pages Web de l'import ; base `.mvdb`.

**Protections existantes qui ont fait leurs preuves** : aucune archive n'est extraite sur le disque (tout est lu en mémoire : pas de Zip Slip classique) ; `utils.safe_join` pour toute écriture d'un nom venu d'une archive (vérifiée avec `..`, chemins absolus, autre lecteur, UNC, `C:x`) ; sous-processus en liste d'arguments, jamais `shell=True`, avec `--` avant les noms (7z, rarfile) ; `defusedxml` embarqué pour ComicInfo.xml, OPF des EPUB lu par expressions régulières ; `utils.open_url` qui n'ouvre que http/https ; rendu PDF dans un processus séparé dont la mort est détectée ; validation des noms de pages à l'enregistrement (`_validate_filenames_qt`) ; clé API ComicVine masquée dans les erreurs (`_redact_api_key`).

### Causes communes

| Cause | Constats concernés |
|---|---|
| **Un nom venu de l'extérieur passé tel quel à un outil qui l'interprète** : jokers de 7z, `getmember` de tarfile, normalisation des noms par Windows (point final, `:`, noms réservés) | P0-1, P0-2, P2-2, P2-6 (même famille que l'Audit 2, P1-3 : homonymes ZIP lus par nom) |
| **Texte externe affiché dans des `QLabel` en détection automatique** : aucun `QLabel` du projet n'imposait `Qt.PlainText` | P1-1 |
| **Aucune limite avant de consommer une donnée non contrôlée** (taille d'un membre, nombre d'adresses ou de tours de boucle, durée d'un téléchargement, pixels, frames) | P3-1 à P3-4 |
| **Liste noire là où il faut une liste blanche** (extensions ouvertes, formats reconnus par Pillow) | P0-2, P1-2 |
| **Relecture qui contrôle la structure, pas le contenu** : un CBZ produit avec de mauvaises pages passe la vérification avant suppression de la source | P0-1 (même angle mort que l'Audit 2, P3-5) |

---

## P0 — Critical security / data integrity

### P0-1 · CB7 : un nom de membre contenant `*` ou `?` est pris pour un joker par 7z, et la page reçoit le contenu d'autres membres

- **Certitude** : Confirmed (reproduit avec le `7z.exe` embarqué) · **Gravité** : haute — page remplacée par une autre dans le CBZ produit, puis CB7 supprimé · **Statut** : Corrigé · **Lien** : même famille que l'Audit 2, P0-1 (membres CB7 ignorés) et P1-3 (homonymes ZIP)
- **Point d'entrée** : ouverture et ajout d'un CB7, lot CB7 → CBZ, vignette de la Bibliothèque, import de métadonnées en lot.
- **Donnée contrôlée** : nom de membre d'un `.cb7`. Il ne peut pas exister sur un disque Windows, mais une archive créée ailleurs peut le contenir, et des `?` apparaissent aussi naturellement après une erreur de jeu de caractères.
- **Validation d'origine** : `--` empêche bien qu'un nom soit lu comme une option ou une liste `@fichier` (vérifié) ; rien n'empêchait l'interprétation des jokers.
- **Code** : `archive_loader.py` → `_read_7z_file` (`7z e -so <archive> -- <nom>`), appelée par `LoadWorker.load_archive`, `load_multiple_archives`, `_read_entries`, `batch_dialogs_qt.py` (lot CB7 par `_copy_pages_to_cbz`), `import_merge_qt.py`, `batch_metadata_dialog_qt.py`, `library_window.py`.
- **Reproduction** : archive contenant `page1.jpg` (`AAAA`) puis `page*.jpg` (`BBBB`) ; la lecture de `page*.jpg` rendait `AAAABBBB`.
- **Comportement constaté** : à l'ouverture, Pillow décode la première image du flux : la page montre l'image de `page1.jpg`. Dans le lot, ces octets sont écrits bruts ; `_cbz_verified` relit le CBZ (structure, nombre de pages) sans le comparer à la source, puis le CB7 est supprimé (Corbeille par défaut). Les octets d'origine restent à la fin du fichier, invisibles pour tout lecteur.
- **Attendu** : chaque nom désigne ce seul membre.
- **Correction appliquée** : option `-spd` (« pas de jokers dans les noms ») ajoutée à `_read_7z_file` ; vérifié qu'elle rend exactement le membre demandé.
- **Tests** : `tests/test_7z_member_extraction.py` → `test_wildcard_characters_in_member_name_are_literal` (archive avec `page1.jpg`, `page*.jpg`, `page?.jpg` créés par `-si<nom>`). Manuel, validé (CB7 habituels ouverts, lot CB7 → CBZ sur une copie).
- **Interactions** : lots × Corbeille ; toute nouvelle lecture CB7 doit passer par `_read_7z_file`.

### P0-2 · « Lire avec l'application par défaut » : liste noire d'extensions contournable par un point final, et incomplète (numéroté P1-2 dans le rapport initial)

- **Certitude** : Confirmed (contournement reproduit sur NTFS, lancement confirmé dans l'application) · **Gravité** : critique — exécution d'un programme contenu dans une archive téléchargée, au double-clic sur sa vignette · **Statut** : Corrigé
- **Reclassement** : le rapport initial classait ce constat en P1 (certitude « Possible » pour le lancement). Le test manuel de l'utilisateur (CBZ contenant `note.txt.`, double-clic → Bloc-notes ouvert) a montré que Windows ouvre bien le fichier malgré le point final : avec `evil.exe.`, c'est le programme qui serait lancé. Reclassé P0 (exécution de code contrôlée par un fichier).
- **Point d'entrée** : double-clic sur une entrée non-image de la mosaïque → `panel_widget.PanelWidget._open_non_image_entry` → `open_with_default_app_qt.open_file_with_default_app` → `os.startfile`.
- **Donnée contrôlée** : `orig_name` du membre d'archive.
- **Validation d'origine** : `os.path.splitext(orig_name)[1].lower() in _EXECUTABLE_EXTS` (liste noire d'une centaine d'extensions), puis `safe_join`.
- **Constat** : pour `evil.exe.`, `splitext` rend l'extension `.` : le filtre laisse passer ; `open()` crée `evil.exe` (Windows retire le point et l'espace finaux, vérifié), puis `os.startfile` le lance. Même chose pour `evil.exe ` et `evil.bat::$DATA` (flux par défaut). La liste noire était en outre incomplète : `.pyc`/`.pyo` (exécutés là où le lanceur Python est associé), `.rtf` (vecteur d'attaque d'Office, alors que `.docx` était bloqué « par principe »), `.one`, `.msu`, `.mht`, `.html` et `.svg` (script dans le navigateur).
- **Attendu** : n'ouvrir que des types sans danger, jugés sur le nom réellement écrit.
- **Correction appliquée** : liste blanche `_OPENABLE_EXTS` (texte, PDF, EPUB, sons, vidéos, images que MosaicView n'affiche pas) à la place de `_EXECUTABLE_EXTS`. Nouvelle fonction `openable_temp_name(orig_name)` : nom rendu valide sous Windows par `utils.windows_safe_relpath` (point et espace finaux retirés, `:` remplacé, `..` retirés), puis extension contrôlée sur ce nom-là. Tout autre type est refusé avec le message existant `messages.warnings.executable_file_open` (« Ouverture bloquée »), sans nouvelle clé de traduction. **Limite connue** : ce message dit que le type « peut exécuter du code », ce qui est trop fort pour un type simplement inconnu ; changer la formulation demanderait de retraduire la clé dans toutes les langues (non fait). **Complété ensuite (1.8.10)** : message remplacé par une nouvelle clé, voir C-6.
- **Tests** : `tests/test_untrusted_names.py` (12 noms refusés, dont `evil.exe.`, `evil.exe `, `evil.bat::$DATA`, `sub/evil.cmd.`, `x.pyc`, `x.rtf`, `x.html`, `x.svg` ; 5 noms acceptés sous leur nom écrit, dont `note.txt.` → `note.txt`). Manuel, validé (`.txt` et `.pdf` ouverts, `.html` et `.docx` refusés).
- **Interactions** : surveillance du fichier temporaire (`_start_watch_thread`), qui suit désormais le nom nettoyé.

---

## P1 — Significant security issues

### P1-1 · Du HTML venu d'un comic ou de ComicVine est interprété par des `QLabel` : une balise `<img>` fait charger un chemin local ou réseau dès l'affichage

- **Certitude** : Confirmed (injection établie par le code ; chargement confirmé dans l'application par l'utilisateur) · **Gravité** : haute — avec un chemin `\\serveur\partage\…`, Windows contacte ce serveur et lui envoie l'empreinte (hash NTLM) du mot de passe de session, sans aucun clic · **Statut** : Corrigé · **Lien** : règle de sécurité n° 1 de `CLAUDE.md` (même vecteur, jusque-là traité pour les clics seulement)
- **Points d'entrée** :
  - onglet Métadonnées (`tabs_qt.py` → `MetadataTab.refresh`) : le champ `web` était inséré dans `<a href="{value}">` sans échapper `"`, `<` ni `>` dans l'attribut ; tous les autres champs passaient par `_SelectableLabel(str(value))`, en détection automatique ;
  - aperçu de la Bibliothèque (`library_window.py`, construction des lignes de `_META_FIELDS` : `QLabel(str(val))`), affiché au simple clic sur une ligne, pour des fichiers indexés automatiquement ;
  - fenêtres « Fichiers ignorés » et « Images corrompues » (`archive_loader.py` → `_MessageDialog`, `_CorruptedImagesDialog`), dont les lignes commencent par des noms de membres d'archive ;
  - `comicvine_scraper._strip_html` : balises retirées **puis** `&lt;`/`&gt;` décodés — une description ComicVine (wiki modifiable par tous) contenant `&lt;img src=…&gt;` devenait une vraie balise dans le `Summary` écrit dans ComicInfo.xml.
- **Mécanisme** : `Qt::mightBeRichText` examine la première ligne du texte ; un texte qui commence par une balise connue passe le `QLabel` en texte riche, et `QTextDocument::loadResource` charge alors la source de l'image comme fichier local (chemin UNC compris).
- **Test de confirmation** (avant correction) : CBZ dont le `Summary` vaut `<img src="C:/Windows/Web/Screen/img100.jpg"> TEXTE NORMAL SI TOUT VA BIEN` → l'utilisateur a vu le fond d'écran Windows au-dessus du texte dans l'onglet Métadonnées.
- **Correction appliquée** : `setTextFormat(Qt.PlainText)` **avant** `setText` (sinon le texte riche serait analysé une première fois) dans `_SelectableLabel`, l'aperçu de la Bibliothèque, `_MessageDialog` et `_CorruptedImagesDialog` (traductions et appelants vérifiés : tout est du texte brut) ; `html.escape(value, quote=True)` pour le texte et l'attribut `href` du champ Web (le lien reste cliquable, ouvert par `open_url`) ; `_strip_html` retire, après le décodage des entités, ce qui a la forme d'une balise (`</?lettre…>`) — « a < b » reste intact.
- **Tests** : `tests/test_comicvine_strip_html.py` (nouveau, 5 tests). Manuel, validé : même CBZ → texte brut affiché, sans image ; lien Web cliquable avec son menu contextuel ; aperçu de la Bibliothèque ; fenêtre « Images corrompues ».
- **Interactions** : tout autre affichage de texte externe dans un `QLabel` (voir P4-1).

### P1-2 · Pillow choisit le décodeur d'après le contenu parmi tous ses formats, y compris EPS, rendu par Ghostscript (numéroté P1-3 dans le rapport initial)

- **Certitude** : Possible (exige Ghostscript installé ; absent de la machine de l'utilisateur) · **Statut** : Corrigé (tests automatiques seulement)
- **Point d'entrée** : toute page lue (`entries.create_entry` : `Image.open` → `verify()` → `load()` ; vignettes, lots, `ensure_image_loaded`).
- **Donnée contrôlée** : contenu d'un membre nommé `.jpg`.
- **Constat** : l'extension sert seulement à décider qu'il s'agit d'une image ; `Image.open` essaie ensuite plus de 40 formats. `collect_all('PIL')` embarque `EpsImagePlugin`, qui lance `gswin64c` pour décoder un EPS. Ghostscript a connu des failles de contournement de `-dSAFER` (2023-2024) : comportement lié à la version installée, non vérifié. Les décodeurs de formats rares élargissent aussi la surface d'attaque.
- **Correction appliquée** : `archive_names.restrict_pillow_formats()`, appelée au démarrage dans `MosaicView.py` : `Image.ID` réduit sur place aux formats de `_FORMAT_EXTENSIONS` (AVIF, BMP, DIB, GIF, PNG, ICO, JPEG, TIFF, WebP ; MPO passe par le décodeur JPEG). Vérifié : `Image.open` compare `ID` par identité et `Image.init()` ne la remplit plus ensuite ; `ImageGrab.grabclipboard` (presse-papiers) construit ses images sans passer par ce registre ; les images extraites des PDF sont limitées à JPEG, PNG et WebP ; aucune fenêtre d'ouverture ne propose d'autre format. L'enregistrement n'est pas concerné. Une page dans un autre format devient une page illisible (cadre rouge).
- **Tests** : `tests/test_pillow_formats.py` (nouveau, 11 tests : formats gérés toujours ouverts, EPS non reconnu et Ghostscript jamais appelé, PPM refusé, page `.jpg` contenant un EPS marquée corrompue ; registre restauré après chaque test).
- **Interactions** : processus PDF (`spawn`), qui réexécute le haut de `MosaicView.py` et reçoit donc la même restriction.

---

## P2 — Malformed input handling

| # | Constat | Certitude | Code |
|---|---|---|---|
| **P2-1** | Attribut `<Page Image="abc">` (ou `ImageWidth`/`ImageHeight` non entier) : `int()` sans protection dans le thread du tableau Pages ; l'exception arrête le thread, `done` n'est jamais émis, le tableau reste vide | Confirmed | `tabs_qt.py` → `_PagesModelBuilder.run` |
| **P2-2** | Noms non valides sous Windows dans les écritures sur disque : `ab:c.jpg` écrit un flux caché du fichier `ab` (vide à l'écran, vérifié) ; `CON.jpg` désigne la console ; deux pages homonymes de dossiers différents écrasent le même fichier du glisser-déposer (`basename`) ; le glisser-déposer abandonnait toutes les pages suivantes dès une erreur ; l'export vers un dossier s'arrêtait au milieu (erreur Windows), pages déjà écrites laissées | Confirmed | `mosaic_canvas.py` → `MosaicCanvas._start_drag` (bloc CF_HDROP), `clipboard_qt._copy_entries_to_system_clipboard`, `file_operations_qt.save_selection_to_folder`, `open_with_default_app_qt` |
| **P2-3** | Bibliothèque : `LibraryDB.get_absolute_path` retombait sur `normpath(join(master, rel))` quand `safe_join` refusait le chemin — validation jugée sans effet ; une ligne d'une base abîmée ou reçue d'un tiers pouvait désigner un fichier quelconque, livré à la conversion (qui supprime la source) ou à `os.startfile` | Confirmed (code) / Possible (scénario) | `library_db.py` → `LibraryDB.get_absolute_path` |
| **P2-4** | `os.walk` (Python 3.11) traverse les jonctions NTFS (vérifié) : un lot lancé sur un dossier traite, puis supprime après conversion, des fichiers situés ailleurs ; une jonction vers un dossier parent fait traiter les fichiers plusieurs fois | Confirmed | `batch_dialogs_qt.py` (collectes des lots), `drop_handler_qt.py`, `library_db.LibraryDB.scan`, `panel_widget.py` (import de métadonnées en lot) |
| **P2-5** | Macros : le champ `name` lu **dans le JSON** servait à la suppression et au renommage (`_macro_file_path`) sans repasser par `validate_macro_name` ; un nom `..\..\x` désigne un `.json` hors du dossier, un nom différent du nom de fichier fait supprimer une autre macro | Confirmed (code) / Possible (macro copiée d'un tiers ou fichier renommé à la main) | `macro_engine.py` → `load_macro` |
| **P2-6** | CBT avec deux membres de même nom : `archive.getmember(nom)` rend le **dernier** pour les deux — deux pages identiques, la première jamais montrée ; un lien symbolique homonyme placé après une page était lu à sa place (puis ignoré : page manquante) | Confirmed (documentation de `tarfile`) | `archive_loader.LoadWorker` (branches CBT), `import_merge_qt.py` → `_load_tar` |
| **P2-7** | Export d'une seule page : boîte native préremplie avec `orig_name`, qui peut être un chemin absolu (`C:/…`) ou contenir `..` — proposition d'écrire hors du dossier d'export (confirmation de l'utilisateur et de Windows nécessaires) | Possible | `file_operations_qt.save_selection_to_folder` (branche d'une seule page) |

**Corrections appliquées :**

| # | Statut | Correction | Tests |
|---|---|---|---|
| **P2-1** | Corrigé | `tabs_qt._page_attr_int(value)` : entier, 0 si la valeur n'en est pas un ; utilisée pour les trois colonnes. | `test_untrusted_names.py` (6 cas, fonction extraite par AST) |
| **P2-2** | Corrigé | Nouvelles fonctions de `utils.py` : `windows_safe_component` (caractères interdits et de contrôle → `_`, points et espaces finaux retirés, nom réservé préfixé de `_`), `windows_safe_relpath` (même règle par segment, `.`, `..` et segments vides retirés : jamais de dossier parent ni de chemin absolu), `unique_names` (« (2) », « (3) »… avant l'extension, sans tenir compte de la casse). Appliquées à l'export vers un dossier, au presse-papiers et au glisser-déposer (qui continue après une page en erreur). L'enregistrement dans un CBZ n'est pas concerné (noms du ZIP inchangés). | `test_untrusted_names.py` (11 + 8 + 1 cas). Manuel, validé (pages homonymes exportées en `p.jpg` et `p (2).jpg`, copier-coller et glisser vers l'Explorateur) |
| **P2-3** | Corrigé, **autrement que recommandé** | Vérification faite pendant la correction : le repli est **nécessaire** — un fichier d'un répertoire additionnel a un chemin relatif au maître en `../…`, ou absolu sur un autre lecteur (`LibraryDB.scan`, `os.path.relpath`). Le supprimer aurait rendu ces fichiers inaccessibles. Le chemin reconstruit n'est désormais accepté que s'il est dans l'un des répertoires de la base (`_is_in_library_dirs`, déjà utilisée par `reindex_files`), sinon `None` (les appelants ignorent alors l'action). Limite : les répertoires sont eux-mêmes lus dans la base ; une base hostile qui déclare un répertoire quelconque n'est pas arrêtée (une `.mvdb` reste un fichier de l'utilisateur, de confiance). | `test_library_db.py` (2 nouveaux : fichier d'un répertoire additionnel accessible ; chemins `../secret.pdf` et absolu refusés). Manuel, validé |
| **P2-4** | Corrigé | `utils.walk_without_links(top)` : `os.walk` qui retire de la descente les liens symboliques et les jonctions (`st_reparse_tag` = `IO_REPARSE_TAG_MOUNT_POINT` ou `IO_REPARSE_TAG_SYMLINK`) ; les autres points d'analyse (dossiers OneDrive à la demande, déduplication) restent de vrais dossiers. Utilisée aux 14 parcours de dossiers de l'utilisateur. | `test_untrusted_names.py` (jonction créée par `mklink /J` dans le dossier temporaire du test, puis retirée seule) |
| **P2-5** | Corrigé | `load_macro` donne à la macro le nom de son fichier ; celui du JSON est ignoré. | `test_macro_engine.py` (2 nouveaux). Manuel, validé (suppression et renommage) |
| **P2-6** | Corrigé | `archive_loader._tar_member_reader(archive)` : comme `_zip_member_reader`, rend chaque homonyme à son tour (tri stable : ordre de l'archive), fichiers ordinaires seulement ; utilisée par les deux branches CBT de `LoadWorker` et par `import_merge_qt._load_tar`. Le lot CBT itérait déjà sur les `TarInfo`. | `test_archive_member_reading.py` (homonymes, lien homonyme jamais lu à la place de la page). Manuel, validé (CBT habituels) |
| **P2-7** | Corrigé | Nom proposé réduit au nom de base, rendu valide (`windows_safe_component`). | — (pas de test manuel dédié) |

## P3 — Resource exhaustion / robustness

| # | Constat | Certitude | Code |
|---|---|---|---|
| **P3-1** | Aucune limite de taille avant de lire un membre en mémoire : `zf.read` (bombe de décompression ZIP), `rarfile.read`, sortie standard de 7z capturée entière, membre TAR « creux » de taille annoncée énorme rempli de zéros par `extractfile().read()` | Very likely | `archive_loader.py`, `import_merge_qt.py`, lots CBR/CB7/CBT |
| **P3-2** | `Image.MAX_IMAGE_PIXELS = 500_000_000` : l'erreur de Pillow ne tombe qu'à 1 milliard de pixels ; chaque page est décodée entièrement deux fois au chargement (`create_entry` → `load()`, puis `build_qimage_for_entry`) : pics de 3 à 4 Go pour une page « bombe » de quelques Ko | Very likely | `MosaicView.py`, `entries.create_entry`, `mosaic_canvas.build_qimage_for_entry` |
| **P3-3** | Nombres non plafonnés : toutes les images d'un WebP/AVIF/APNG animé décodées au chargement (`set_animated_image_info`), TIFF éclaté en autant d'entrées que de pages (`expand_multipage_tiffs`), pages d'un PDF, entrées d'un ZIP — chacune avec sa vignette en mémoire | Very likely | `entries.py`, `pdf_loading_qt.py` |
| **P3-4** | Import Web : `response.read()` sans limite (le délai de `urlopen` vaut pour chaque lecture, pas pour le téléchargement : une réponse lente et sans fin ne s'arrête jamais) ; `range(start, end+1)` des boucles JS sans limite (`i < 1e12`) ; expression régulière de concaténation **quadratique, mesurée** (8 000 caractères : 2,4 s ; 1 Mo : plusieurs heures) ; `_ResolveWorker` non annulable | Confirmed | `web_import_qt.py` → `extract_images_from_js_loops`, `_JS_CONCAT_TERM_RE`, `_ResolveWorker.run`, `_DownloadWorker.run` |
| **P3-5** | PyMuPDF dans le processus de l'application (nombre de pages du scan de la Bibliothèque, vignette, import de métadonnées en lot, déverrouillage) : un PDF qui fait planter MuPDF ferme l'application, hors de l'isolation du chargement PDF | Possible | `library_db.py`, `library_window.py`, `batch_metadata_dialog_qt.py`, `pdf_unlock_qt.py` (lien : Audit 4, P1-5) |
| **P3-6** | `Image.MAX_IMAGE_PIXELS = None` posé globalement depuis le thread de chargement, le temps de relire les dimensions d'une page trop grande : un autre thread qui ouvre une image pendant cette fenêtre échappe à la limite | Possible | `entries.create_entry` (branche `DecompressionBombError`) |
| **P3-7** | `cleanup_legacy_root_clipboard_dirs` supprimait au démarrage tout dossier `%TEMP%\clipboard_*`, quel que soit le logiciel qui l'avait créé | Possible | `temp_files.py` |

**Corrections appliquées :**

| # | Statut | Correction | Tests |
|---|---|---|---|
| **P3-1** | Corrigé (CB7 dans un second temps) | `archive_loader.MAX_MEMBER_SIZE` (500 Mo, la limite déjà appliquée à une image ouverte seule) et `_check_member_size(size)` : taille **annoncée** contrôlée avant toute lecture (`zipfile` ne rend jamais plus que la taille annoncée). Lecteurs `_zip_member_reader`, `_rar_read`, `_tar_member_reader`, `_tar_info_read`, utilisés à l'ouverture, à l'ajout et dans les lots CBR et CBT. Un membre trop grand devient une page illisible, avec pour raison « 4.20 Go > 500.0 Mo » (sans mots : rien à traduire), que l'enregistrement refuse d'omettre ; dans un lot, le CBZ est déclaré incomplet et la source gardée. **CB7 non couvert** : 7z ne donne la taille d'un membre qu'en modifiant `_list_7z_files` et ses appelants. **Complété ensuite (1.8.10)** : plutôt que la taille annoncée par la liste de 7z, `_read_7z_file` limite la taille **reçue**, ce qui protège tous les appelants sans modifier leur code : sortie de 7z lue par blocs de 1 Mo (`subprocess.Popen`), extraction arrêtée (`proc.kill()`) dès que le total dépasse `MAX_MEMBER_SIZE` (`_check_member_size` lève `ValueError`), sortie d'erreur lue par un thread (un tube plein bloquerait 7z, donc la lecture). Vérifié avec le `7z.exe` embarqué : page de 3 Mo refusée en 0,4 s avec une limite abaissée à 1 Mo pour l'essai. **Modifié ensuite (1.8.11)** : `MAX_MEMBER_SIZE` n'est plus définie dans `archive_loader.py` mais dans `archive_names.py` (sans Qt), source unique importée par `archive_loader.py`, par `entries.py` (qui avait deux copies en dur de la même valeur pour une image ouverte seule) et par la Bibliothèque (`library_db`, qui lisait le `ComicInfo.xml` sans limite — Audit 2, P4-1) ; `_check_member_size` reste dans `archive_loader.py`. | `test_archive_member_reading.py` (membre trop grand refusé avant lecture, ZIP et TAR) ; `test_7z_member_extraction.py` (2 nouveaux : membre au-delà de la limite refusé, erreur de lecture signalée) |
| **P3-2** | Limite gardée (choix assumé) ; double décodage corrigé (1.10.3) | Limite de 500 millions de pixels gardée pour les grands scans. Le second décodage est supprimé : `create_entry` tire la vignette de la mosaïque de l'image qu'il vient de décoder pour la vérifier (`entries.page_thumbnail`, réduite sur place), gardée avec les octets qu'elle décrit (`entry["_checked_thumb"]`) ; `build_qimage_for_entry` et le repli de `_get_pixmap_for_size` la reprennent (`take_checked_thumbnail`) et ne décodent plus la page, sauf si elle manque ou ne décrit plus les octets (page retouchée), et alors sans la copie en pleine taille (`create_centered_thumbnail(…, in_place=True)`). Mesuré sur une page de 54 Mpx : JPEG ≈ 1240 → 825 ms, PNG ≈ 1450 → 1040 ms, pic de mémoire 418 → 210 Mo. La page piégée (taille annoncée impossible) est refusée avant tout décodage depuis l'idée correspondante (`entries.check_announced_size`). | `tests/test_checked_thumbnail.py` (vignette identique pixel pour pixel à celle faite depuis les octets : EXIF, transparence, GIF animé ; page retouchée, page illisible) |
| **P3-3** | Non retenu (choix assumé de l'utilisateur, confirmé en 1.10.3) | Un plafond risquerait de refuser des comics légitimes (intégrales de milliers de pages, gros PDF, longues animations), et un refus empêcherait d'ouvrir le fichier. Le risque restant ne vient que d'un fichier piégé (des centaines de milliers de minuscules pages, chacune avec sa vignette en mémoire) ; le chargement reste annulable et l'indicateur de mémoire le signale. Une question au-delà d'un seuil très haut a été envisagée et écartée. | — |
| **P3-4** | Corrigé | `_read_limited(response, max_bytes, cancel_flag)` : lecture par blocs, taille annoncée et reçue contrôlées, durée totale limitée (`_DOWNLOAD_DEADLINE_S` = 120 s), annulation prise en compte. Page HTML : 20 Mo ; image : 200 Mo (pas de nouvelle tentative si trop grande). Au plus 2 000 adresses par page (HTML et JS) ; boucle JS de plus de 5 000 tours ignorée ; au plus 200 boucles examinées ; expression `.src = …` de plus de 1 000 caractères ignorée avant la regex. Une image servie directement n'est plus lue par `_ResolveWorker` (elle était téléchargée deux fois). | `tests/test_web_import_limits.py` (nouveau, 8 tests : boucle normale résolue, boucle de 10¹² tours ignorée en moins de 2 s, expression de 1 Mo ignorée, nombre d'adresses plafonné, lecture limitée, réponse sans fin arrêtée, annulation). Manuel, validé (site de MosaicView, image directe) |
| **P3-5** | Non corrigé, puis corrigé (1.8.10, en deux temps) | Exige de déplacer ces appels dans un processus séparé, au-delà d'une correction ponctuelle. **Corrigé ensuite (1.8.10), pour les deux accès automatiques** (choix de l'utilisateur sur recommandation) : nouveau module sans Qt `pdf_probe.py` — `PdfProbe`, un processus `spawn` propre à chaque appelant (jamais partagé, comme le chargement PDF), lancé au premier PDF et gardé pour les suivants ; un processus mort ou sans réponse en 30 s est tué, la demande rend `None` et le suivant est relancé à la demande d'après. Le scan (`library_db._count_pages`, processus propre à chaque `LibraryDB`, arrêté par `close()`) et l'aperçu (`_PreviewWorker`, processus propre à la fenêtre, remplacé quand une lecture de couverture en cours est abandonnée, arrêté quand la fenêtre est cachée) n'appellent plus PyMuPDF dans l'application. `shutdown_pdf_probes` est branché sur `aboutToQuit` avant `stop_running_qthreads`, pour libérer aussitôt un scan ou un aperçu en attente. **Laissés dans l'application**, sous `PYMUPDF_LOCK` : couverture PDF de l'import de métadonnées en lot et déverrouillage (lancés par l'utilisateur, sur un fichier qu'il a choisi). Défaut trouvé par les tests : sous Windows, un processus arrêté paraît encore vivant un instant, et la demande suivante lui était envoyée ; `close()` marque désormais le processus à remplacer. **Complété ensuite (1.8.10), à la demande de l'utilisateur** : les deux accès laissés dans l'application passent aussi par `PdfProbe`. `PdfProbe.call` rend l'issue de la demande (réponse, erreur PyMuPDF avec son message, processus mort, délai dépassé, `PdfProbe` arrêté) et accepte une demande sans délai. Couverture de l'import de métadonnées en lot : commande `cover_jpeg`, processus propre au lot (`_BatchMetadataOrchestrator._pdf_probe`, arrêté à la fin du lot et remplacé quand un chargement de PDF est abandonné), mêmes messages d'erreur qu'avant (PDF vide, processus arrêté, sans réponse). Déverrouillage : commande `unlock`, sans délai (un gros PDF peut être long à réécrire), écrite dans un temporaire par `utils.replace_file_atomically` — un processus mort en pleine écriture ne laisse pas de copie tronquée ; l'erreur « processus arrêté » est traduite à l'affichage ; arrêté à la fermeture de l'application par `shutdown_pdf_probes`, il n'est plus un worker impossible à interrompre. Plus aucun appel PyMuPDF dans le processus de l'application : `pymupdf_lock.py` (P1-5 de l'Audit 4), devenu inutile après une recherche exhaustive dans le dépôt, est supprimé, et le garde-fou durci — `tests/test_check_pymupdf_separate_process.py` refuse toute utilisation d'un attribut de PyMuPDF (`fitz.open`, `fitz.Matrix`…) hors des fonctions exécutées dans un processus séparé (`_pdf_persistent_process`, `pdf_probe._probe_process`), au lieu d'exiger le verrou. | `test_pdf_probe.py` (nouveau, 8 tests : nombre de pages et couverture, PDF illisible, processus relancé, aucune lecture après l'arrêt, `_count_pages` sans processus, couverture JPEG, message d'erreur rendu, copie déverrouillée non chiffrée) ; `test_check_pymupdf_separate_process.py` (remplace `test_check_pymupdf_lock.py`, 2 tests). Manuel, validé (scan, aperçu, changement rapide de sélection, fermeture pendant un scan ; import en lot avec PDF, PDF passé pendant son chargement, faux PDF ; déverrouillage). |
| **P3-6** | Non corrigé, puis corrigé (1.8.10) | Fenêtre très courte (lecture d'un en-tête), risque faible. **Corrigé ensuite (1.8.10), à la demande de l'utilisateur** : `entries._header_size(data)` lit les dimensions dans l'en-tête en appelant directement le lecteur du format (`Image.OPEN`, formats de `Image.ID`, comme le fait `Image.open`), sans décoder l'image ni appliquer le contrôle de taille ; `Image.MAX_IMAGE_PIXELS` n'est plus jamais modifié à l'exécution. Raison affichée inchangée ; en-tête illisible : raison sans dimensions, comme avant. Le garde-fou des erreurs avalées dans une boucle déclare cette fonction (un format qui ne reconnaît pas les données laisse la place au suivant). Précision apportée en même temps sur P3-2 : commentaires de `MosaicView.py` et `create_entry` corrigés (refus par `Image.open`, au-delà du double de la valeur réglée, soit 1 milliard de pixels ; ils attribuaient l'erreur à `load()`). | `test_too_large_page_size.py` (nouveau, 3 tests : dimensions d'une image refusée, page marquée trop grande sans que la limite soit levée, données illisibles). Manuel, validé (CBZ de test : page de 40000×30000 avec cadre rouge et dimensions dans l'info-bulle). |
| **P3-7** | Corrigé | Seuls les dossiers nommés exactement comme MosaicView les nommait (`clipboard_<nombre>_<nombre>`) sont supprimés. | `test_temp_files_logs.py` (1 nouveau) |

## P4 — Maintainability / defense in depth

| # | Constat | Statut |
|---|---|---|
| **P4-1** | Aucune règle centrale pour afficher un texte externe ; aucun `Qt.PlainText` dans le projet avant P1-1 ; échappements au cas par cas | En partie : les affichages identifiés sont corrigés (P1-1). Reste à faire : une fonction commune et un garde-fou AST (texte externe dans un `QLabel` sans `PlainText`). **Complété ensuite (1.8.10)** : garde-fou AST `tests/test_check_plain_text_labels.py` (aucun `QLabel(str(...))` dans `modules/qt/` ; `Qt.PlainText` posé avant le premier `setText` dans les affichages connus de texte externe ; lien Web échappé avec `quote=True`). La fonction commune reste à faire. **Écartée ensuite (choix de l'utilisateur)** : une fonction `plain_label` ne ferait que remplacer une règle à retenir par une autre — un test ne peut pas savoir qu'un nouveau label affiche un texte externe ; la règle n° 3 de la section Sécurité de `CLAUDE.md` et le garde-fou suffisent. Seule alternative réellement plus sûre, jugée disproportionnée : imposer un format déclaré à tous les `QLabel` de l'application. |
| **P4-2** | `Image.open` appelé dans de nombreux modules, sans `formats=` | Réglé par P1-2 (restriction centrale au démarrage) |
| **P4-3** | La validation des noms de pages (`..`, absolus, caractères de contrôle) n'existe que dans la chaîne d'enregistrement du panneau | En partie sans objet (C-1) ; reste l'import de métadonnées en lot, qui recopie les noms tels quels dans le CBZ produit. **Corrigé ensuite (1.8.10)** : dans `_save_state_for_file`, branches de conversion CBR/CBT/CB7 seulement (la réécriture d'un CBZ existant garde les noms de l'archive de l'utilisateur), chaque nom passe par `archive_names.contained_member_name` (segments `..` et `.`, barre initiale, lettre de lecteur — `C:/x` comme `C:x` — et chemin réseau retirés, sous-dossiers conservés, nom ordinaire inchangé) puis `_converted_name`, qui le rend unique (C-9). Testé (`test_untrusted_names.py`, 11 cas ; `test_batch_metadata_save.py`). Manuel, validé (import en lot sur un CBR et un CBT habituels : mêmes pages, mêmes noms). |
| **P4-4** | Liste noire pour `os.startfile` | Réglé par P0-2 (liste blanche) |
| **P4-5** | Nom du canal d'instance unique prévisible (`MosaicView-SingleInstance-<USERNAME>`) : sur une machine partagée, un autre compte peut l'occuper en premier (déni de service, chemins ouverts divulgués) | Non corrigé (risque faible). **Examiné ensuite (1.8.10)** : correction jugée moyenne pour un gain très faible (suppose un autre compte malveillant connecté au même PC), sur un code exécuté à chaque démarrage. Solution retenue pour plus tard : avant d'envoyer le chemin, vérifier que le process serveur du canal (PID déjà obtenu par `GetNamedPipeServerProcessId`) appartient au compte courant (SID du jeton, par ctypes), sinon démarrer normalement. Écartée : nom de canal secret rangé dans le profil (plusieurs lancements simultanés depuis l'Explorateur créeraient chacun un code différent). Reporté par l'utilisateur. **Corrigé en 1.10.3** avec la solution retenue : `modules/qt/process_owner.py` (sans Qt, ctypes), `process_belongs_to_current_user(pid)` compare le SID du jeton du process serveur à celui du process courant ; `single_instance_qt.try_forward_to_running_instance` l'appelle après la bannière et avant tout envoi — autre compte, introuvable ou inaccessible : raccroche et démarre normalement ; PID inconnu : comportement d'avant. Vérifié sur le poste de l'utilisateur sans lancer l'application : process courant et enfants reconnus, 112 process d'autres comptes lisibles tous refusés. Tests : `tests/test_process_owner.py`. |
| **P4-6** | Noms de membres écrits tels quels dans les journaux de lot (un retour à la ligne crée de fausses lignes) ; le `netloc` d'une URL importée (`user:mdp@hôte:port`) peut devenir un nom de page enregistré dans le CBZ | Non corrigé (risque faible). **Corrigé ensuite (1.8.10), à la demande de l'utilisateur.** Constat précisé : un nom de page piégé est déjà signalé à l'enregistrement depuis un panneau (`_validate_filenames_qt` refuse les caractères de contrôle) et nettoyé à toute écriture sur le disque (`windows_safe_component`) ; restaient les CBZ produits par conversion et les journaux. Nettoyer les noms à l'ouverture a été écarté (renommage silencieux de toutes les pages, alors que l'enregistrement le signale déjà). Corrections : `archive_names.without_control_chars` (caractère de contrôle → `_`), appliquée par `batch_dialogs_qt._flat_names` (lots CBR, CB7, CBT) et `archive_names.contained_member_name` (import de métadonnées en lot) ; `temp_files.log_text` (caractère de contrôle écrit sous forme échappée, `\n`) pour chaque ligne variable des journaux des lots et de l'import de métadonnées. Adresse importée : `web_import_qt.page_title_from_url` ne garde que le nom d'hôte (sans identifiant, mot de passe ni port ; effet visible : nom du site en minuscules). Testé (`test_untrusted_names.py`, 2 cas ; `test_batch_unique_flat_name.py`, 1 ; `test_temp_files_logs.py`, 1 ; `test_web_import_limits.py`, 1). |

---

## Constats ajoutés pendant les corrections

| # | Constat | Suite |
|---|---|---|
| **C-1** | Les lots CBR, CB7 et CBT aplatissent déjà les noms (`batch_dialogs_qt._flat_names` : segments joints par `_`, donc `../x.jpg` → `.._x.jpg`, sans séparateur). P4-3 ne concerne donc que l'import de métadonnées en lot. | Aucune correction nécessaire |
| **C-2** | P2-3 : le repli de `get_absolute_path`, présenté dans le rapport initial comme une validation sans effet, sert aux répertoires additionnels (voir la fiche). Le test existant `test_library_reindex.py` documentait ce cas (chemins en `../…`). | Correction ajustée (P2-3) |
| **C-3** | `import_merge_qt.py` (ajout d'une archive à un comic ouvert) : dans `_load_zip` et `_load_rar`, une erreur de lecture d'un membre n'est pas rattrapée, alors que le chargeur principal en fait une page illisible ; l'effet exact sur l'ajout (abandon complet ou partiel) n'a pas été vérifié. Seule l'erreur de taille de P3-1 y est rattrapée. | **Examiné puis corrigé (1.8.10)**. Effet constaté à la lecture du code : une erreur CRC d'un membre ZIP lève `zipfile.BadZipFile`, rattrapée par `ImportMergeWorker.run` comme « le CBZ est en fait un RAR » — MosaicView proposait alors de **renommer l'archive** de l'utilisateur en `.cbr` (puis, la lecture RAR échouant, en `.cbz`) ; même chose dans l'autre sens pour un CBR (`BadRarFile`) ; toute autre erreur (compression non prise en charge, membre chiffré) abandonnait tout l'ajout (« échec de l'import ») ; CB7 et CBT ajoutaient bien une page illisible, mais sans raison, et un fichier non-image illisible n'était signalé nulle part. Aucune perte (comic inchangé, enregistrement refusant une entrée sans données). Correction : `_read(reader, file)` (lecture d'un membre, erreur rendue au lieu d'être levée) et `_note_read_error` pour les quatre formats : page illisible avec sa raison (`corruption_reason`), autre fichier listé ; le signal `finished` transporte la liste des erreurs, affichée dans « Fichiers ignorés ». Le dialogue de correction d'extension ne reste que pour une archive entière d'un autre format. Validé dans l'application (CBZ de test : une page saine, une page au CRC faux, un `.txt` au CRC faux, ajoutés à un comic ouvert). |
| **C-4** | Relevé par l'utilisateur à l'ouverture du même CBZ de test : deux fenêtres superposées à la fin du chargement, « Images corrompues » (pages illisibles) et « Fichiers ignorés » (autres fichiers illisibles), centrées toutes deux sur le panneau (`ArchiveLoader._on_finished`). | Corrigé (1.8.10), choix de l'utilisateur : fenêtre « Images corrompues » supprimée (`_CorruptedImagesDialog`, `_detect_corrupted_qt`), une page illisible étant déjà signalée par son cadre rouge, son icône et son info-bulle ; ses 4 clés de traduction (`messages.warnings.corrupted_images.*`) retirées des 46 langues. Validé dans l'application. |
| **C-5** | Relevé par l'utilisateur : la raison affichée d'une page ou d'un fichier illisible est le message brut de l'exception, en anglais (« Bad CRC-32 for file 'notes.txt' »), ou un texte français codé en dur dans `entries.create_entry` (« Fichier image vide », « Dimensions invalides »). | Corrigé (1.8.10) : nouveau module `read_errors.py` — `read_error_text(raw)` reconnaît les causes courantes (données abîmées, mot de passe, compression non prise en charge, taille au-delà de la limite, fichier incomplet, format non reconnu, fichier vide, dimensions invalides ; sinon « illisible (message technique) ») ; `files_ignored_line` reformule les lignes de « Fichiers ignorés » qui désignent un membre illisible (`unreadable_member_names`), sans toucher aux messages déjà traduits. Message brut stocké, traduit à l'affichage (info-bulle, fenêtre) : il suit un changement de langue. 10 clés `messages.read_errors.*` dans les 46 langues, vérifiées (skill `verify-translation`, mode par clés : 23 corrections de cohérence terminologique dans 17 langues). Validé dans l'application. |
| **C-6** | Suite de la limite connue de P0-2 : le message « les fichiers de type {ext} peuvent exécuter du code » est faux pour un type simplement inconnu, et donne « type README » pour un fichier sans extension. | Corrigé (1.8.10) : nouvelle clé `messages.warnings.file_open_blocked` (titre repris tel qu'il était traduit, message « Ce fichier n'a pas été ouvert : par sécurité, MosaicView n'ouvre que certains types de fichiers. », choisi par l'utilisateur), à la place de `executable_file_open` ; `_warn_blocked_file(parent)` ne cite plus le type. Traduite et vérifiée dans les 46 langues (1 correction : vietnamien). Validé dans l'application (CBZ de test : `.txt` ouvert, `.html` et `test.bat.` refusés). |
| **C-7** | Relevé en vérifiant les traductions de C-5 : en sindarin, « protégé » était traduit par `garthannen`, absent d'Eldamo ; le contrôle lexical l'acceptait comme forme mutée de `carthannen`, « fait, fabriqué » (« PDF fabriqué avec un mot secret »). | Corrigé : `barn` (« sûr, protégé », néologisme recensé, Fiona Jallings) dans les 12 valeurs concernées de `sjn.json` (messages de PDF protégé, déverrouillage de PDF, aide), pluriel `bern` ; `garthannen` noté « à ne pas employer » dans le lexique. Mots employés pour C-5, C-6 et C-7 ajoutés aux trois lexiques (et formes construites du quenya à `vocab_qya.tsv`). |
| **C-8** | Relevé en examinant P4-3 : les branches de conversion CBR et CBT de l'import de métadonnées en lot (`_BatchMetadataOrchestrator._save_state_for_file`) lisent les membres directement (`rf.read(info)`, `tf.extractfile(m).read()`), sans la limite de taille de P3-1 : un membre de plusieurs Go y serait lu en entier en mémoire (même cause que P3-1 : un chemin de lecture qui ne passe pas par les lecteurs communs). La branche CB7 était déjà couverte par `_read_7z_file`. | Corrigé (1.8.10) : `_check_member_size(info.file_size)` avant `rf.read(info)` (CBR) et `_tar_info_read` (CBT). Un membre trop grand fait échouer l'écriture de ce fichier : compté en erreur dans le résumé du lot, original gardé, temporaire supprimé. Testé (`test_cbt_member_too_large_fails_and_keeps_original`). |
| **C-9** | Relevé en examinant P4-3 : dans les mêmes branches, deux membres de même nom dans la source (ou devenus identiques après nettoyage) produisaient deux entrées ZIP de même nom ; seule la dernière est lisible par nom, et la source est supprimée ensuite — même famille que l'Audit 2, P1-3 (homonymes ZIP). | Corrigé (1.8.10) : `_converted_name` rend chaque nom unique (casse ignorée, suffixe `_2`, `_3`… avant l'extension, comme `utils.cbz_members`), y compris par rapport aux fichiers écrits par `_write_xml_only`. Testé (`test_cbt_homonyms_get_distinct_names`). |
| **C-10** | Antérieur à l'audit, sans rapport avec la sécurité. Relevé par l'utilisateur pendant le test manuel de P3-5 : dans la colonne d'aperçu de la Bibliothèque, l'espacement entre les métadonnées (série, titre, dessinateur…) changeait d'un comic à l'autre. Diagnostic par prints : le contenu de la zone défilante est étiré à toute la hauteur visible (`widgetResizable`), et les valeurs, en politique verticale `MinimumExpanding`, se partageaient la place libre — lignes de 91 pixels au lieu de 22 pour un comic à 12 champs, 44 pour un comic à 17 champs. Un comic n'influençait pas l'affichage d'un autre : l'espacement dépendait du nombre de champs du comic affiché. | Corrigé (1.8.10), à la demande de l'utilisateur : dans `LibraryWindow._populate_meta`, valeurs en politique verticale `Preferred` (hauteur donnée par `heightForWidth`) et ressort final (`addStretch(1)`) qui prend la place restante. Relevés après correction : chaque ligne a la hauteur de son texte, valeurs sur plusieurs lignes et long résumé affichés en entier. Validé dans l'application. |
| **C-11** | Relevé en déplaçant la couverture PDF de l'import de métadonnées en lot (P3-5) : dans `_load_state_for_file` et `_extract_non_cbz`, la couverture d'un CBR est lue par son nom (`rf.read(nom)`) sans contrôle de taille, celle d'un CBT sans contrôle de taille, et les quatre formats choisissent la couverture dans une liste d'extensions écrite sur place, plus courte que `IMAGE_EXTS` ; dans la branche CBZ, ComicInfo.xml est lu par son nom (dernier homonyme) et sans contrôle de taille. Même famille que P3-1 et l'Audit 2, P1-3 : un chemin de lecture qui ne passe pas par les lecteurs communs. | Corrigé (1.8.10) : couverture CBR par `_rar_read`, CBT par `_tar_info_read` ; couverture et ComicInfo.xml d'un CBZ par `_read_first` (premier membre de ce nom par son `ZipInfo`, celui que l'enregistrement remplace, taille contrôlée) ; couverture choisie dans `IMAGE_EXTS`, comme dans la mosaïque (effet visible : une première page `.jfif` ou `.ico` devient la couverture). Sans test dédié (code de chargement d'un worker Qt) ; pas encore testé dans l'application. |
| **C-12** | Relevé en corrigeant C-11 : à la réécriture d'un CBZ par l'import de métadonnées en lot (`_save_state_for_file`), chaque autre fichier de l'original est recopié par `src.read(info)` sans contrôle de taille : un membre de plusieurs Go serait lu entièrement en mémoire. | Corrigé (1.8.10) : `_check_member_size(info.file_size)` avant chaque recopie ; un membre trop grand fait échouer l'écriture de ce comic (compté en erreur, original intact, temporaire supprimé). Testé (`test_cbz_member_too_large_fails_and_keeps_original`). |
| **C-13** | Antérieur à l'audit, sans rapport avec la sécurité. Relevé par l'utilisateur : après un glisser-déposer de toutes les pages d'un comic vers l'autre panneau (ou leur suppression, ou l'ouverture d'un CBZ vide), le panneau affiche le texte d'accueil de `MosaicCanvas.render_mosaic`, identique à celui d'un panneau sans document, alors que le comic reste ouvert (onglet présent, enregistrement possible d'un CBZ vide). En outre, « Enregistrer sous » était sans effet sur un tel comic (`save_as_cbz` s'arrêtait sur `not state.images_data`, sans message), alors qu'« Enregistrer » écrivait le CBZ vide sans prévenir. | Corrigé (1.8.10), conception choisie par l'utilisateur : critère unique `AppState.document_is_empty()` (fichier ouvert, `images_data` vide — ComicInfo.xml y est rangé comme les autres fichiers) ; texte rouge du mécanisme commun (`canvas_overlay_qt`) à la place du texte d'accueil, mis à jour par `MosaicCanvas._update_empty_comic_label` à chaque reconstruction de la mosaïque, masqué pendant un chargement (`hold_empty_hint`, posé aussi par les fusions d'archive et de PDF) et pendant l'ouverture d'une archive ou d'un PDF (`_replacing_load_check`). Question non modale avant d'écrire un CBZ vide (`_confirm_empty_document_qt`, première étape de la validation de `save_as_cbz` et `apply_new_names`), qui ne bloque plus « Enregistrer sous ». 4 clés traduites dans les 46 langues et vérifiées (skill `verify-translation`, mode par clés : 3 corrections de cohérence terminologique). Validé dans l'application. |
| **C-14** | Relevé par l'utilisateur en testant C-13, antérieur à l'audit : dans `PanelWidget._on_inter_panel_drop`, le panneau qui perd son ComicInfo.xml garde ses métadonnées analysées (`comic_metadata`) et son onglet Métadonnées, qui ne disparaissait qu'après Annuler puis Refaire ; le panneau qui reçoit un ComicInfo.xml sans avoir de métadonnées ne les lisait pas. Confirmé par prints (source : ComicInfo.xml absent, `comic_metadata` présent ; cible : l'inverse). | Corrigé (1.8.10) : métadonnées retirées et onglets rafraîchis dans la source ; métadonnées lues dans la cible (`_reload_comicinfo_metadata`) avant la synchronisation des `<Pages>`. Validé dans l'application. |
| **C-15** | Relevé par l'utilisateur en testant C-14 : un panneau d'images sans fichier ouvert qui reçoit un ComicInfo.xml affiche l'onglet Métadonnées sans onglet mosaïque (`TabBar._rebuild` ne crée l'onglet mosaïque que si `current_file` est défini) : une fois l'onglet Métadonnées affiché, impossible de revenir à la mosaïque. Cas voisin documenté par le skill `tabs` : métadonnées disparues pendant que leur onglet est affiché, bouton retiré mais contenu resté sur l'onglet. | Corrigé (1.8.10), choix de l'utilisateur : onglet mosaïque présent dès qu'il y a un document, intitulé « BD sans titre » sans fichier ouvert (clé `tabs.untitled_comic`), avec sa croix de fermeture ; retour automatique à la mosaïque quand l'onglet Métadonnées affiché n'a plus de métadonnées ; présence des onglets resynchronisée après chaque reconstruction de la mosaïque (`PanelWidget._sync_tabs_with_document`). Validé dans l'application. |
| **C-16** | Relevé en corrigeant C-14 : glisser vers un comic qui a déjà son ComicInfo.xml les pages d'un comic qui a le sien (ComicInfo.xml compris) donne un comic contenant deux ComicInfo.xml. Antérieur à l'audit. Examen : même résultat par l'ajout d'une archive (`NEW01-ComicInfo.xml`), le dépôt ou le collage d'un fichier ComicInfo.xml, et l'aplatissement des répertoires (`Bonus/ComicInfo.xml` ramené à la racine, qui prenait la place du vrai s'il le précédait dans la liste, ses métadonnées remplaçant alors celles du comic). Cause commune : un ComicInfo.xml était reconnu par `endswith("comicinfo.xml")`, et le premier de la liste comptait ; les lecteurs de BD ne lisent que `ComicInfo.xml` à la racine. Constaté aussi : l'import de métadonnées en lot écartait, en convertissant un CBR/CB7/CBT supprimé ensuite, tout membre nommé ComicInfo.xml, dossiers compris (fichier perdu). | Corrigé (1.8.10), règle choisie par l'utilisateur : le ComicInfo.xml d'un comic est le fichier nommé exactement `ComicInfo.xml` à sa racine, casse ignorée (`comic_info.is_comic_info_name`/`comic_info_entry`, partout dans le document, la Bibliothèque, l'import en lot et `read_comic_info`) ; un ComicInfo.xml qui arrive dans un comic qui en a déjà un est renommé `ComicInfo_0002.xml`, `_0003`… (`name_incoming_comic_infos` : ouverture, ajout d'archive, dépôt et collage, glisser-déposer entre panneaux, aplatissement — `flatten_entries`) ; métadonnées alignées sur ce fichier, y compris après un renommage (`sync_comic_metadata`) ; renommage d'un fichier en `ComicInfo.xml` refusé quand le comic a déjà le sien (`NameEdit._refuse_second_comic_info` : ancien nom remis, message `comicinfo.error_duplicate`, clé existante) ; `ComicInfo_0002.xml` ouvert dans l'application par défaut ; import en lot : seul l'ancien ComicInfo.xml de la racine est remplacé, un second à la racine recopié en `ComicInfo_0002.xml`, celui d'un dossier recopié tel quel. 28 tests ajoutés (`test_comic_info.py`, `test_batch_metadata_save.py`, `test_flatten_entries.py`). Validé dans l'application (CBZ et CBT de test : ComicInfo.xml à la racine et dans `Bonus/`). |

## Attack surfaces audited with no issue found

- **Zip Slip et chemins de traversée** : aucune archive n'est extraite sur le disque ; tous les noms venus d'une archive passent par `safe_join` avant toute écriture (export, presse-papiers, ouverture avec l'application par défaut), ou par `basename` (glisser-déposer).
- **Liens symboliques et physiques d'archive** : TAR ignorés (`isfile()`) ; une entrée ZIP « lien Unix » n'est jamais matérialisée.
- **Sous-processus** : 7z en liste d'arguments, `--` avant les noms, et un nom `@fichier` n'est pas lu comme une liste après `--` (vérifié) ; `rarfile` place `--` et contrôle le CRC du membre lu, ce qui transforme une éventuelle concaténation par joker (archives solides seulement) en erreur de lecture plutôt qu'en mauvaise page ; `explorer` et `notepad` reçoivent des chemins internes ou de la base.
- **XML** : `defusedxml` embarqué (vérifié dans les deux `.spec`) ; OPF des EPUB analysé par expressions régulières linéaires.
- **URLs** : `open_url` refuse tout schéma autre que http/https (y compris après les espaces de tête que `urlsplit` retire) ; drop, `.url`, `.webloc` et `<img>` filtrés en http(s) ; redirection vers `file://` refusée par `urllib` ; URL d'images ComicVine filtrées (`_parse_image_url`) ; identifiants ComicVine extraits par expressions régulières numériques ; clé API masquée.
- **PDF** : processus `spawn` isolé, mort détectée (`is_alive`, `poll`), DPI limité à 2 400, mots de passe gérés.
- **ZIP** : entrées qui se chevauchent rejetées par Python 3.11.9 ; homonymes lus par `ZipInfo` ; type d'archive détecté par signature ; extension d'image corrigée d'après le vrai format.
- **Canal d'instance unique** : message limité à 128 Ko, bannière d'échange.
- **Temporaires d'enregistrement** : `mkstemp` dans le dossier de destination (nom imprévisible), nettoyage des orphelins (`make_temp_path`).
- **Info-bulles et barre de statut** : texte échappé (`html.escape`).

**Fausses pistes écartées** : requêtes vers l'intranet par les `<img>` d'une page importée (ce que fait aussi un navigateur) ; `explorer /select,` avec des virgules dans un chemin (scénario irréaliste) ; liens vers les journaux de lot (chemins internes) ; ralentissement de l'analyse de l'OPF (motifs linéaires) ; repli de `get_absolute_path` (C-2).

## Input validation map

| Source | Point d'entrée | Validation (après corrections) | Usage final |
|---|---|---|---|
| Noms de membres ZIP/RAR/7z/TAR | `LoadWorker`, `import_merge_qt`, lots | Codage (`open_zip`), extension réelle, unicité à l'écriture, `-spd` (7z), homonymes TAR, noms Windows (`windows_safe_relpath`) avant écriture sur disque, caractères de contrôle remplacés dans les CBZ de conversion (`without_control_chars`) et échappés dans les journaux (`log_text`) | Nom de page ; fichiers temporaires et exports (`safe_join`) ; argument de 7z ; affichage en texte brut |
| Contenu des membres | `create_entry`, lots | Taille annoncée ≤ 500 Mo (CB7 : taille reçue), formats Pillow restreints, `verify`/`load`, limite de pixels | Décodeurs Pillow, CBZ |
| ComicInfo.xml | `comic_info.read_comic_info` | `defusedxml`, attributs `<Page>` convertis sans exception | Onglet Métadonnées et Bibliothèque (texte brut), `open_url` |
| PDF | processus isolé pour tous les usages (chargement, lots, Bibliothèque, import de métadonnées en lot, déverrouillage) | Mot de passe, DPI ≤ 2 400 | Pages (nombre non limité) |
| Page Web, `.url`, `.webloc`, drop de lien | `web_import_qt` | Schéma http(s), tailles, durée, nombre d'adresses, boucles JS ; nom de site sans identifiant ni mot de passe (`page_title_from_url`) | `urlopen`, noms de pages |
| API ComicVine | `comicvine_scraper` | Schéma des images, `_strip_html` (balises retirées après décodage), identifiants numériques | ComicInfo.xml, affichage |
| Fichiers non-image d'une archive | `open_file_with_default_app` | Liste blanche sur le nom écrit | `os.startfile` |
| Base `.mvdb` | `library_db` | Chemin dans un répertoire de la base | Ouverture, conversion, `os.startfile` |
| JSON des macros | `macro_engine.load_macro` | Structure ; nom pris dans le nom de fichier | Chemin de fichier (suppression, renommage) |
| Dossiers choisis ou déposés | `drop_handler_qt`, lots, Bibliothèque | `walk_without_links` | Traitements, suppression des sources |
| Canal local | `single_instance_qt` | Client du même compte Windows ; taille ≤ 128 Ko | Ouverture d'un fichier |

**Dépendances tierces** : Pillow 12.3.0 (décodeurs restreints à 9 formats ; EPS → Ghostscript écarté) ; PyMuPDF 1.28.2 (isolé pour le chargement principal, puis pour tous ses usages en 1.8.10) ; `zipfile` et `tarfile` (bibliothèque standard de Python 3.11.9) ; rarfile 4.3 et `unrar.exe` ; `7z.exe` ; `urllib` et `requests` (délais présents ; tailles limitées pour l'import Web, pas pour ComicVine) ; `defusedxml` ; `lxml.html` (pages Web seulement) ; Qt `QLabel` (`AutoText` et `loadResource`, comportement confirmé dans l'application).

## Missing security tests

**Ajoutés** (suite passée de 696 à 773 tests, puis à 833 avec les compléments de la version 1.8.10) :

| Fichier | Couvre |
|---|---|
| `test_7z_member_extraction.py` (1 nouveau) | P0-1 : noms à jokers lus littéralement |
| `test_comicvine_strip_html.py` (nouveau, 5 tests) | P1-1 : balises écrites en entités jamais recréées, comparaisons gardées |
| `test_untrusted_names.py` (nouveau, 44 tests) | P0-2 (liste blanche jugée sur le nom écrit), P2-2 (noms Windows, unicité), P2-1 (attributs `<Page>`), P2-4 (jonction NTFS) |
| `test_pillow_formats.py` (nouveau, 11 tests) | P1-2 : formats gérés ouverts, EPS et PPM refusés, Ghostscript jamais appelé |
| `test_library_db.py` (2 nouveaux) | P2-3 : répertoire additionnel accessible, chemins hors des répertoires refusés |
| `test_macro_engine.py` (2 nouveaux) | P2-5 : nom pris dans le fichier, suppression du seul bon fichier |
| `test_archive_member_reading.py` (3 nouveaux, chargement AST adapté) | P2-6 (homonymes TAR, lien homonyme), P3-1 (membre trop grand refusé avant lecture) |
| `test_web_import_limits.py` (nouveau, 8 tests) | P3-4 |
| `test_temp_files_logs.py` (1 nouveau) | P3-7 |
| `test_7z_member_extraction.py` (2 nouveaux, 1.8.10) | P3-1 pour le CB7 : membre au-delà de la limite refusé, erreur de lecture signalée |
| `test_check_plain_text_labels.py` (nouveau, 5 tests, 1.8.10) | P1-1 et P4-1 : garde-fou AST (aucun `QLabel(str(...))`, `PlainText` avant `setText` dans les affichages connus de texte externe, lien Web échappé) |
| `test_read_errors.py` (nouveau, 22 tests, 1.8.10) | C-5 : raison choisie pour 13 messages courants, message inconnu gardé et raccourci, noms des membres illisibles (pages d'EPUB comprises), seules les erreurs de membre reformulées dans « Fichiers ignorés » (fonction de traduction remplacée : clés vérifiées, indépendamment de la langue) |
| `test_untrusted_names.py` (11 nouveaux, 1.8.10) | P4-3 : `contained_member_name` |
| `test_batch_metadata_save.py` (3 nouveaux, 1.8.10) | P4-3, C-8, C-9 : noms piégés ramenés dans le dossier, homonymes distincts, membre trop grand refusé et original gardé ; module de remplacement d'`archive_loader` (vraies fonctions de taille extraites par AST) pour rester sans Qt |
| `test_pdf_probe.py` (nouveau, 8 tests, 1.8.10) | P3-5 : lectures dans un processus séparé, PDF illisible, processus relancé après sa mort, arrêt définitif, couverture JPEG de l'import en lot, message d'erreur rendu, copie déverrouillée non chiffrée |
| `test_check_pymupdf_separate_process.py` (nouveau, 2 tests, 1.8.10, remplace `test_check_pymupdf_lock.py`) | P3-5 : aucune utilisation de PyMuPDF hors des fonctions exécutées dans un processus séparé |
| `test_untrusted_names.py`, `test_batch_unique_flat_name.py`, `test_temp_files_logs.py`, `test_web_import_limits.py` (5 nouveaux, 1.8.10) | P4-6 : caractères de contrôle remplacés dans les noms des conversions, une ligne de journal par erreur, nom de site sans identifiant ni mot de passe |
| `test_batch_metadata_save.py` (1 nouveau, 1.8.10) | C-12 : membre recopié trop grand refusé, CBZ d'origine intact |
| `test_too_large_page_size.py` (nouveau, 3 tests, 1.8.10) | P3-6 : dimensions d'une page trop grande lues sans lever la limite de pixels |

**Toujours manquants** :

- P1-1 : l'affichage lui-même dépend de Qt (seul le code est contrôlé, par le garde-fou AST) ;
- P2-2 : glisser-déposer et presse-papiers (dépendent de Qt et de l'API du presse-papiers ; seules les fonctions de noms sont testées) ;
- C-3 : erreur de lecture d'un membre pendant l'ajout d'une archive — la logique est dans le thread du worker Qt (`ImportMergeWorker.run`) ; validé dans l'application seulement ;
- C-8, C-9 pour le CBR : `rarfile` ne sait pas écrire d'archive RAR de test (seule la branche CBT est testée, même code de nommage et de contrôle) ;
- noms invalides venus d'une archive écrits par l'export vers un dossier (fonction imbriquée dans une fenêtre Qt) ;
- C-11 : choix et lecture de la couverture dans l'import de métadonnées en lot (code de chargement d'un worker Qt).

L'utilisateur a choisi de ne pas ajouter ces tests : ils demanderaient Qt, une archive RAR de test, ou de sortir du code des fenêtres pour un gain faible, alors que ces cas sont validés dans l'application.

**Fuzzing utile** (sans charge dangereuse) :

| Cible | Invariant |
|---|---|
| `safe_join`, `windows_safe_relpath` sur des noms générés | résultat sous le dossier de base, segments valides sous Windows |
| `create_entry` sur des octets mutés | jamais d'exception ; `is_corrupted` cohérent |
| `parse_comic_info_xml` et `_page_attr_int` | jamais d'exception |
| `extract_images_from_js_loops` | durée bornée, nombre d'adresses ≤ limite |
| `_strip_html` | jamais de balise en sortie |
| `_read_7z_file` sur des noms générés | octets exacts du membre demandé |
| `openable_temp_name` | aucune extension exécutable acceptée |
| `epub_reading_order`, `tar_entry_name`, `zip_member_name` | jamais d'exception ; ordre ⊆ images |

Non fait : retenu par l'utilisateur pour une session dédiée (bibliothèque Hypothesis à ajouter aux dépendances de test).

## Recommended fixes

Les deux P0, les deux P1, les sept P2, P3-1 (sauf CB7), P3-4 et P3-7 ont été corrigés à la demande de l'utilisateur, P0-1 et P1-1 étape par étape, le reste d'une traite ; suite complète passée (773 tests) ; validés dans l'application (sauf P1-2, P2-1, P2-4 et P3-7 : tests automatiques seulement ; P2-7 : ni test automatique ni test manuel dédié). Entrées ajoutées à la section [1.8.9] du CHANGELOG. Restent :

1. ~~**Skills à mettre à jour**~~ — faits : 18 skills et `CLAUDE.md` mis à jour (entrée [1.8.10] du CHANGELOG), puis de nouveau après les compléments de la version 1.8.10.
2. ~~**Message de refus de « Lire avec l'application par défaut »**~~ — fait (C-6).
3. ~~**P3-1 pour le CB7**~~ — fait, par une limite sur la taille reçue plutôt que sur la taille annoncée (voir la fiche).
4. ~~**C-3**~~ — examiné et corrigé, avec C-4 et C-5 relevés pendant son test.
5. ~~**P3-5**~~ — fait, en deux temps : scan et aperçu de la Bibliothèque, puis import de métadonnées en lot et déverrouillage ; verrou `PYMUPDF_LOCK` supprimé (voir la fiche).
6. ~~**P4-1**~~ — garde-fou AST fait ; fonction commune écartée (choix de l'utilisateur, voir la fiche).
7. ~~**Test de C-5**~~ — fait (`test_read_errors.py`).
8. ~~**P4-3**~~ — fait, avec C-8 et C-9 relevés en l'examinant.
9. ~~**P4-6**~~ — fait (noms des conversions, journaux, nom de site de l'import Web), avec C-11 et C-12 relevés au passage.
10. ~~**P3-6**~~ — fait (dimensions lues dans l'en-tête, limite jamais levée).
11. **Non corrigés, par choix** : P3-2 (limite de pixels ; le double décodage a été corrigé ensuite, en 1.10.3), P3-3 (raisons dans les fiches). **Reporté** : P4-5 (solution retenue décrite dans la fiche). **Tests automatiques manquants** : non ajoutés, choix de l'utilisateur. **Fuzzing** : reporté à une session dédiée.

Compléments de la version 1.8.10 : suite complète passée (833 tests) ; validés dans l'application (CB7 : tests automatiques seulement). Entrées ajoutées à la section [1.8.10] du CHANGELOG.

---

# Audit 7 — Gestion des erreurs, des annulations et des retours utilisateur (version 1.8.11)

- **Période** : octobre 2026 (audit, puis premières corrections intégrées à la version 1.8.12, pas encore publiée au moment des corrections).
- **Objet** : suivre le cycle complet erreur → détection → propagation → récupération → état final → information de l'utilisateur, et annulation → arrêt → nettoyage → état final → information ; rechercher les erreurs avalées, les erreurs présentées comme des succès (et l'inverse), les messages faux ou incomplets, les opérations partielles, les états « occupé » qui restent posés, les annulations qui n'annulent pas, les temporaires laissés, les reprises impossibles. Distinct des audits 1 (interactions), 2 (opérations destructives), 3 (machines à états), 4 (asynchronisme), 5 (préservation des formats) et 6 (sécurité).
- **Méthode** : lecture du code des chemins d'erreur et d'annulation (enregistrement depuis un panneau et remplacement atomique, traitements par lot, import de métadonnées en lot, opérations en arrière-plan, chargeurs d'archives et de PDF, Bibliothèque, presse-papiers, macros, configuration, journal des erreurs) ; lecture de ce fichier (audits 1 à 6) et des tests. Rapport initial présenté avant toute modification ; puis, à la demande de l'utilisateur, **vérification de la réalité de chaque P0 et P1** par des essais sans Qt : appels réels de `ReplaceFileW` sur des fichiers jetables (disque local NTFS et partage SMB `\\localhost\C$`, 6 000 courses de verrous), comportement du canal `multiprocessing` à la mort du process enfant, et fonctions réelles du dépôt extraites par AST (`cut_selected`, `_save_state_for_file`, méthodes de `_BatchMetadataOrchestrator`, `load_multiple_archives`) avec de faux presse-papiers, workers et fenêtres. Ces vérifications ont fait reclasser quatre des six constats P0/P1 (voir les fiches).
- **Code de référence** : MosaicView 1.8.11 (dépôt au commit `88f3db2`, qui contient les corrections des audits 1 à 6 ; la demande d'audit parlait de 1.8.7). Python 3.11.9, Pillow 12.3.0, PySide6.

## Executive summary

| Priorité | Constats initiaux | Après vérification | Certitude | Statut |
|---|---|---|---|---|
| **P0** — intégrité des données après erreur | 2 | 0 (les deux reclassés en P3) | — | — |
| **P1** — état incorrect après erreur | 4 | 2 (P1-3 → P4, P1-4 → P2) | 2 Confirmed (reproduits) | 2 corrigés et validés (tests automatiques et tests dans l'application) |
| **P2** — erreurs visibles par l'utilisateur | 8 | 9 | 9 Confirmed (P2-1, P2-2, P2-3, P2-5, P2-7, P2-9 reproduits ; P2-4, P2-6, P2-8 par le code) | 9 corrigés d'une traite (tests automatiques pour P2-1, P2-3, P2-5, P2-7, P2-9). Validés dans l'application ceux qui se provoquent à la main : P2-3 (test 5), P2-7 (test 6), P2-8 (tests 9 et 17). Les autres ne se provoquent pas à la main : couverts par les tests automatiques ou vérifiés à la lecture du code |
| **P3** — récupération, robustesse | 6 | 8 | 6 Confirmed (P3-3 à P3-7 reproduits, P3-8 par le code), 2 défenses (P3-1 non reproduit, P3-2 manque de contrôle) | 8 corrigés d'une traite (tests automatiques pour P3-1, P3-3 à P3-6, P3-8 et en partie P3-2 ; aucun pour P3-7). Validés dans l'application : P3-6 (tests 7 et 8), P3-7 (test 9), P3-8 (test 16) ; les autres ne se provoquent pas à la main |
| **P4** — maintenabilité | 4 | 5 | 3 réels vérifiés (P4-1, P4-4 ; P4-3 réduit à un garde-fou manquant) | P4-5, P4-2, P4-4 et P4-3 corrigés (tests automatiques ; P4-5 et P4-2 sans régression dans l'application, test manuel 11 ; P4-4 validé, test manuel 12) ; P4-1 non traité |
| **Constats ajoutés pendant les corrections** | 16 | — | — | Tous traités ; ceux qui se provoquent à la main validés dans l'application (dont C-13, C-15 et C-16) |

**Catégories d'erreurs analysées** : I/O, permissions et lecture seule, fichier verrouillé, disque plein, fichier disparu, archive ou membre corrompu, PDF (mort du process), réseau et ComicVine, presse-papiers Windows, écriture de la configuration, exception d'un worker, annulation, fermeture, validation.

**Opérations les plus sensibles** : Couper (Ctrl+X) avec une page illisible dans la sélection ; annulation de l'import de métadonnées en lot ; lot PDF → CBZ quand le process MuPDF plante ; réécritures sur place d'un CBZ existant.

**Résultats trompeurs pour l'utilisateur** : un CBZ correct annoncé abîmé (P2-2) ; un fichier annoncé non traité alors que son original avait été supprimé (P1-2) ; des échecs sans aucun message (P2-3, P2-4, P2-5, P2-7) ; un export partiel présenté comme un simple échec (P2-6).

**Solidité constatée** : chaîne d'enregistrement depuis un panneau (temporaire, contrôle de structure, verrou d'opération, `_DocumentChangedDuringSave`, `content_unchanged`) ; lots CBR/CB7/CBT/images (source supprimée seulement après relecture, annulation jamais entre l'écriture et la suppression, résumé seulement après l'arrêt réel du thread) ; annulation de la rotation, du redimensionnement et de la conversion (retour arrière après l'arrêt réel du worker) ; macros (`finally`, rollback) ; remplacement atomique face aux verrous (voir l'ancien P0-1).

### Causes communes

| Cause | Constats concernés |
|---|---|
| **Réussite partielle annoncée comme réussite** : une fonction saute un élément sans le dire et rend `True` | P1-1 (même famille que l'Audit 1, P4-4, et l'Audit 2, P0-5 : page sans données traitée comme absente) |
| **Demande d'annulation prise pour l'arrêt réel** | P1-2 |
| **Échec rendu par `False` ou `None` sans message** | P2-3, P2-4, P2-5, P2-7, P3-4 |
| **Contrôle avant remplacement intégré à un seul écrivain** | P3-2 (ancien P0-2 ; même famille que l'Audit 1, P4-1, et l'Audit 5, C-14) |
| **Lecteurs du canal PDF qui ne gèrent pas tous la mort du process** | P2-1 (→ P4-2) |
| **Libération du verrou d'opération dépendante d'une fin sans exception** | P4-5 (ancien P1-3 ; prolonge l'Audit 3, P4-1) |
| **Nombre attendu recalculé après un ajout différé** | P2-2 (interaction avec `run_when_idle`, Audit 3, P0-2) |

---

## P0 — Data integrity after errors

Aucun P0 après vérification. Les deux constats initiaux sont conservés ci-dessous tels qu'ils avaient été formulés, suivis du résultat de leur vérification.

### P0-1 (reclassé P3-1) · Remplacement d'un fichier : si `ReplaceFileW` échoue après avoir retiré la destination, le temporaire, seule copie restante, est supprimé

- **Certitude initiale** : Possible · **Après vérification** : non reproduit · **Statut** : Corrigé en défense (voir P3-1)
- **Code** : `utils.py` → `_replace_keeping_identity`, `replace_file_retrying`, `replace_file_atomically` ; `batch_dialogs_qt._interruptible_zip_writer` ; `remove_stale_temp_files`.
- **Constat initial** : d'après la documentation de Microsoft, l'erreur 1176 de `ReplaceFileW` signifie que le fichier remplacé n'existe plus sous son nom (1177 : il existe sous un nom inconnu). Le code retente `os.replace` 50 × 0,1 s ; si le temporaire reste verrouillé (antivirus analysant un gros CBZ), l'exception remonte et le `except BaseException` de `replace_file_atomically` (et de `_interruptible_zip_writer`) **supprime le temporaire** ; à défaut, `remove_stale_temp_files` le supprime 10 minutes plus tard. Ni l'ancien fichier ni le nouveau ne resteraient.
- **Vérification** : appels réels de `ReplaceFileW`, sur disque local NTFS puis sur le partage SMB `\\localhost\C$` — temporaire ou destination ouverts par un autre programme avec cinq modes de partage, attributs lecture seule, et 3 000 courses où un second thread ouvre le temporaire en boucle pendant l'appel (puis 3 000 sur la destination). Résultat : **jamais 1176 ni 1177, jamais de destination disparue**. Chaque échec est une erreur 32 renvoyée avant toute modification : `ReplaceFileW` ouvre les deux fichiers dès le départ. Un verrou d'antivirus ou d'indexeur produit donc l'erreur 32, que `replace_file_retrying` traite correctement (nouvelles tentatives, puis `FileInUseError`, original intact). Seuls des volumes non testés (FAT/exFAT, NAS non Windows) restent à envisager ; l'utilisateur n'a pas été sollicité pour écrire sur ses autres lecteurs.
- **Reclassement** : P3, défense théorique : la branche fautive suppose 1176 **et** un échec de `os.replace` pendant 5 s, double condition qu'aucun essai n'a produite.

### P0-2 (reclassé P3-2) · Trois réécritures sur place remplacent le CBZ d'origine sans contrôler le fichier produit

- **Certitude initiale** : Possible · **Après vérification** : manque de défense, aucune perte démontrable · **Statut** : Corrigé (voir P3-2)
- **Code** : `batch_dialogs_qt._run_recompress` (`do_recompress`) ; `batch_metadata_dialog_qt._BatchMetadataOrchestrator._save_state_for_file` (branche CBZ : `replace_file_retrying(tmp_path, filepath)` sans contrôle ; seules les conversions sont relues) ; `library_window.LibraryWindow._rewrite_comicinfo_in_cbz`.
- **Constat initial** : contrairement aux enregistrements depuis un panneau (`_write_document_unlocked` → `check_written_cbz_structure`, Audit 5, C-14), ces trois chemins remplacent le CBZ de l'utilisateur sans contrôle du fichier produit ; une écriture abîmée sans exception remplacerait l'original.
- **Vérification** : à la relecture, toutes les causes d'échec examinées y sont signalées et laissent l'original intact — disque plein ou erreur d'écriture et de fermeture : exception, temporaire supprimé ; membre source abîmé : contrôle du CRC par `zipfile` à la lecture ; coupure de courant : `fsync` avant le remplacement dans les trois chemins. Reste une écriture abîmée **sans aucune erreur** (défaillance du disque, du support ou du pilote), le même cas que l'Audit 5, C-14, qui n'avait pas pu être provoqué non plus. La règle de `CLAUDE.md` ne vise que les CBZ écrits depuis un panneau : pas d'infraction.
- **Reclassement** : P3, incohérence avec la protection choisie par l'utilisateur pour les panneaux.

---

## P1 — Incorrect state after errors

### P1-1 · Couper retire de la B.D. une page illisible qu'il n'a pas copiée

- **Certitude** : Confirmed (reproduit sur les fonctions réelles) · **Gravité** : haute — la page disparaît au prochain enregistrement · **Statut** : Corrigé et validé (tests automatiques ; dans l'application, page réellement abîmée : Couper, Copier, collage dans l'autre panneau et dans l'Explorateur, Annuler ; archive modifiée sur le disque depuis l'ouverture : rien coupé ni copié, message). Les fichiers de test d'origine (image saine, somme de contrôle fausse) ont été refaits avec une page réellement abîmée : depuis C-15, une telle page s'ouvre en orange avec son image, et ne passe plus par la relecture dans l'archive
- **Opération** : Couper (Ctrl+X, menus, colonne d'icônes) ; aussi Copier (Ctrl+C), sans perte.
- **Type d'erreur** : page illisible à l'ouverture (membre au CRC faux, chiffré, à compression non prise en charge, au-delà de `MAX_MEMBER_SIZE`) : cadre rouge, `entry["bytes"] is None`.
- **Code** : `clipboard_qt.py` → `cut_selected`, `copy_to_system_clipboard`, `_copy_entries_to_system_clipboard`.
- **Séquence** : sélection de p1, p2 (cadre rouge) et p3 → Ctrl+X. `_copy_entries_to_system_clipboard` ne garde que les entrées à données (`to_write`), écrit p1 et p3, pose le presse-papiers et rend `True` ; `cut_selected` retire **toute** la sélection.
- **État obtenu** (reproduit sur un vrai `AppState`, faux presse-papiers) : presse-papiers = p1, p3 ; document = vide. p2 n'est ni dans la B.D. ni dans le presse-papiers ; Annuler la rend, si l'utilisateur s'en aperçoit ; enregistrer ensuite efface de l'archive son membre, encore récupérable par un outil ZIP — alors que `_check_pages_have_data` refuse justement d'omettre une telle page (Audit 2, P0-5). Avec Ctrl+C, le même saut silencieux ne détruit rien, mais la page manque au collage.
- **Attendu, précisé par l'utilisateur** : la page fautive est copiée avec les autres, **toujours avec sa page réelle** (décision non négociable) ; si sa page réelle ne peut pas être obtenue, rien n'est copié ni coupé, et un message le dit, en nommant les pages fautives ; deux messages distincts pour Copier et Couper ; « B.D. » en français.
- **Première correction, annulée** : la première version ne retirait que les pages copiées et laissait la page rouge dans le document, sélectionnée, avec la fenêtre « Fichiers ignorés ». L'utilisateur l'a refusée — l'utilisateur serait perdu si une partie de sa sélection restait en place — et le fichier a été remis à l'état du dernier commit avant la correction définitive (voir C-1).
- **Correction appliquée** :
  - **Page réelle relisible** : pour un ZIP (CBZ, EPUB), le lecteur `_zip_member_reader` expose `read.last_info` (`ZipInfo` de la dernière lecture tentée, `None` si le nom n'a pas été trouvé) ; une page restée sans données reçoit `entry["unread_member"]` = chemin absolu de l'archive, `header_offset` du membre (unique, même entre homonymes) et `utils.file_signature` de l'archive (`archive_loader._remember_unread_zip_member`, appelée par `LoadWorker.load_archive`, `load_multiple_archives` et `import_merge_qt._load_zip`). À la copie, `clipboard_qt._copy_unread_member` vérifie la signature puis recopie le membre tel qu'il est dans l'archive : `archive_names.copy_zip_member_as_stored` (nouvelle fonction sans Qt : CRC non contrôlé, `ZipExtFile._expected_crc = None`, copie par blocs sans limite de taille). Vérifié : un membre au CRC faux est relu octet pour octet, en mode stocké comme compressé. Collée, la page reprend son cadre rouge.
  - **Page réelle impossible à relire** (page d'un CBR, CB7 ou CBT, sans référence ; archive déplacée ou modifiée depuis l'ouverture ; membre chiffré, Deflate64, tronqué) : `_copy_entries_to_system_clipboard` ne pose rien dans le presse-papiers (dossier temporaire supprimé), rend `False`, et `_warn_unreadable_not_copied(parent, pages, cutting)` affiche « Fichiers ignorés » : `messages.warnings.clipboard_unreadable.copy` (« Rien n'a été copié : ces pages ne peuvent pas être relues dans le fichier d'origine. ») ou `.cut` (« Rien n'a été coupé : … Toutes les pages restent dans la B.D. »), puis une ligne par page (clé existante `messages.read_errors.line`, nom et raison traduite ; `.source_changed` pour une archive changée). `copy_to_system_clipboard` reçoit `cutting` ; `cut_selected` passe `cutting=True`. Couper garde son fonctionnement : il retire toute la sélection, seulement si la copie a réussi.
  - Aucun message quand la copie est complète. Trois nouvelles clés traduites dans les 46 fichiers de langue (langues fictives par `run_block.sh`, variantes pIqaD et tengwar régénérées), vérifiées en mode « par clés » du skill `verify-translation` : une correction (lituanien : génitif de négation, « Nieko nenukopijuota »).
  - Le principe avait d'abord été exposé à l'utilisateur, qui demandait si Couper pouvait réussir là où Copier échoue : non, Couper est Copier puis retirer, et il ne retire rien si la copie échoue.
- **Tests** : `tests/test_clipboard_unreadable_pages.py` (nouveau, 9 tests, 10 cas, fonctions réelles extraites par AST, faux presse-papiers et fausse fenêtre) : membre au CRC faux relu à l'identique (stocké et compressé), homonymes relus chacun depuis son membre, compression non prise en charge refusée, référence posée sur une page illisible, aucune référence périmée après une recherche de nom en échec, Couper de p1 + p2 (rouge) + p3 (trois pages copiées, p2 réelle, sélection retirée, aucun message), archive modifiée depuis l'ouverture (rien copié ni retiré, message de Couper nommant p2), page d'un CBR (Copier refusé, message de Copier). **Test dans l'application à faire** : CBZ avec une page au CRC faux, Ctrl+X sur trois pages dont la rouge puis Ctrl+V dans l'autre panneau ; même essai après modification de l'archive sur le disque.
- **Interactions** : historique (le champ `unread_member` suit la page, non exclu par `_NOT_IN_META`) ; déplacement entre panneaux ; visionneuse (`copy_single_entry_to_system_clipboard` passe par le même cœur, avec le texte de Copier).

### P1-2 · Import de métadonnées en lot annulé pendant la fin d'une écriture : fichier annoncé non traité alors que son original a été supprimé, réservations libérées trop tôt

- **Certitude** : Very likely dans le rapport initial · Confirmed après vérification (reproduit) · **Statut** : Corrigé et validé (tests automatiques pour le cas exact, une annulation pendant les dernières millisecondes d'une écriture, impossible à viser à la main ; annulation ordinaire et fermeture de la fenêtre ComicVine vérifiées dans l'application)
- **Opération** : import de métadonnées en lot, bouton Annuler confirmé ou fermeture de la fenêtre ComicVine pendant l'écriture d'un fichier.
- **Code** : `batch_metadata_dialog_qt.py` → `_BatchMetadataOrchestrator.cancel`, `_retire_save_worker`, `_show_summary` (`self._claims.finish()`), `_save_state_for_file` (`_check_cancel` testé seulement avant chaque `writestr` et pendant l'attente du process PDF).
- **Séquence** : le dernier membre est écrit ; pendant la fermeture du ZIP, le `fsync`, `replace_file_retrying`, `verify_written_cbz` (relecture complète) et `send_to_trash`, l'utilisateur confirme Annuler. `cancel()` débranche `done` et `error`, affiche le résumé et libère les fichiers ; le worker orphelin termine pourtant.
- **Vérification** : (1) `_save_state_for_file` réelle, conversion d'un CBT de 150 pages de 1,5 Mo, annulation posée au début de la relecture : écriture terminée normalement, CBT mis à la Corbeille ; sur un SSD, 64 % de la durée se passe après le dernier contrôle d'annulation. (2) Méthodes réelles de l'orchestrateur avec un faux worker encore en cours : résumé affiché aussitôt (0 traité), **second lot démarrable sur le même fichier** pendant l'écriture, fin réelle de l'écriture jamais comptée.
- **Attendu** : le résumé et la libération des réservations attendent la fin réelle de l'écriture, et le fichier est compté s'il a été écrit.
- **Correction appliquée** : nouvel indicateur `_cancelling`. `cancel()`, si une écriture tourne, demande son arrêt, se branche sur le `finished` **natif** du `_SaveWorker` (émis après son `done` ou son `error`, `_SaveWorker` ne le masquant pas) et rend la main ; `_finish_cancel` affiche ensuite le résumé, `_show_summary` terminant le lot. Écriture finie entre le test `isRunning()` et le branchement : `QTimer.singleShot(0, _finish_cancel)` (le résumé n'est affiché qu'une fois, `_ended`). Pendant l'attente, `cancel()` rappelé (fermeture de la fenêtre ComicVine) et `_on_next` sont sans effet. Le texte de la confirmation d'annulation (« Le fichier affiché … ne recevra pas de métadonnées ») n'a pas été modifié : il reste juste dans le cas courant, et le résumé dit désormais la vérité dans l'autre (le modifier demanderait de le retraduire).
- **Tests** : `tests/test_batch_metadata_cancel.py` (nouveau, 4 tests, méthodes extraites par AST, faux worker) : écriture menée au bout après Annuler (pas de résumé ni de libération avant la fin, puis 1 traité, aucun fichier suivant chargé, lot terminé), écriture réellement arrêtée (0 traité), écriture terminée pendant le branchement (un seul résumé), annulation sans écriture (résumé immédiat). **Test dans l'application à faire** : import en lot sur un gros CBR, Annuler pendant « Conversion en cours ».
- **Interactions** : traitements par lot (`batch_claims`, même famille que l'Audit 4, P0-1) ; Corbeille.

### P1-3 (reclassé P4-5) · Une exception dans la fin de certaines opérations laisserait le document verrouillé, impossible à enregistrer

- **Certitude initiale** : Possible (aucun déclencheur trouvé, conséquence grave) · **Après vérification** : non reproduit · **Statut** : Non traité (voir P4-5)
- **Code** : `image_transforms_qt._run_transform.on_finished`, `deskew_qt._run_deskew.on_finished` (`_release_worker()`, donc `end_operation`, appelé en fin de slot) ; `conversion_dialogs_qt.perform_conversion` (si `_ConversionWorker.run` levait, ni `finished` ni `cancelled` ne seraient émis et `_cleanup` jamais appelé).
- **Constat initial** : `operation_running()` resterait vrai ; Enregistrer, Annuler, Refaire et toutes les commandes de `BUSY_BLOCKED_COMMANDS` sans effet ; « Enregistrer et fermer » refusé en silence ; seule sortie, « Fermer sans enregistrer ». Le redimensionnement (slot `_cleanup` séparé), l'écriture et la macro (`finally`) sont sains.
- **Vérification** : chaque appel de ces fins et du `run()` de la conversion a son propre repli ou ne peut pas lever : `update_page_entries_in_xml_data` (`try` global), `get_page_image_index`, `refresh_thumbnail` → `_get_pixmap_for_size` (repli icône puis carré gris), `recompute_duplicate_groups`, `build_qimage_for_entry`, `convert_image_data` (rend un échec au lieu de lever). Aucune séquence trouvée.
- **Reclassement** : P4 — convention fragile.

### P1-4 (reclassé P2-9) · Ouverture de plusieurs archives : la première, illisible à la relecture, laisse un document qui porte son nom sans ses pages

- **Certitude initiale** : Possible · **Après vérification** : mécanisme confirmé, déclencheur rare · **Statut** : Non corrigé
- **Code** : `archive_loader.LoadWorker.load_multiple_archives` (phase 2, `except Exception as e: errors.append(str(e)[:100])` ; `actual_first_fp[0] = archive_namelists[0][0]`) ; `ArchiveLoader._on_finished`.
- **Vérification** (méthode réelle extraite par AST, deux vrais CBZ, A rendu illisible entre la liste de ses noms et la lecture de ses pages) : fichier du document `A.cbz`, pages chargées `NEW-B0.jpg`, `NEW-B1.jpg`, `NEW-B2.jpg`, aucune de A ; « Fichiers ignorés » : `[Errno 22] Argument non valide`, sans le nom de l'archive. Enregistrer remplacerait A par les pages de B. Seul déclencheur trouvé : un fichier devenu illisible dans l'intervalle (quelques millisecondes, sauf quand la question de correction d'extension l'allonge) — partage réseau coupé, clé retirée ; aucune cause interne ; une erreur s'affiche, et la perte suppose ensuite une modification et un enregistrement.
- **Reclassement** : P2.
- **Correction recommandée** : préfixer l'erreur du nom de l'archive ; prendre comme fichier du document la première archive réellement lue, ou abandonner le chargement.

---

## P2 — User-visible functional errors

Constats du rapport initial (P2-1 à P2-8) et constat reclassé (P2-9), décrits tels qu'ils ont été établis ; leurs corrections figurent dans le tableau qui suit.

**Vérification avant correction** (à la demande de l'utilisateur, comme pour les P0 et P1 ; vraies fonctions extraites par AST, sans Qt, petits fichiers jetables) :
- **P2-1** : vrai `_run_pdf_conversion` et vrai thread de lot sur deux PDF, avec un vrai process `multiprocessing` qui meurt brutalement à l'ouverture du premier → `EOFError` non rattrapée dans le thread du lot, aucun `conversion_done`, fenêtre de progression jamais fermée, second PDF jamais tenté ; seules les réservations sont libérées.
- **P2-2** : vraie chaîne d'écriture d'un enregistrement ; une image de l'import web arrive pendant l'écriture → CBZ correct de 5 fichiers (CRC bons), document à 6 pages, `verify_written_cbz(…, 6)` lève `WrittenFileCheckError` (5 écrits, 6 attendus). Pas de perte : document non marqué enregistré, original gardé.
- **P2-3** : vraie `load_multiple_archives` sur deux `.cbz` invalides → deux erreurs relevées, puis seulement `cancelled`, sans argument ; `_on_cancelled` n'affiche rien.
- **P2-5** : vrai cœur de la copie, presse-papiers qui refuse l'ouverture → Copier rend `False` sans message, Couper ne retire rien sans message.
- **P2-7** : vrai `save_macro` sur une macro existante en lecture seule → `PermissionError` ; aucun `try` dans `_on_save_clicked`.
- P2-4 et P2-6 : confirmés par la lecture du code, sans essai (décision de l'utilisateur) ; P2-8 : textes en dur visibles dans le code ; P2-9 : déjà reproduit (fiche de l'ancien P1-4).

| # | Constat | Certitude | Code | Séquence → effet | Attendu |
|---|---|---|---|---|---|
| **P2-1** | Lot PDF → CBZ : si le process PDF meurt pendant l'ouverture d'un PDF, le thread du lot meurt et la fenêtre de progression ne peut plus être fermée | Confirmed (testé : `poll()` rend `True` puis `recv()` lève `EOFError` ; `poll()` sur un canal déjà rompu lève `BrokenPipeError`) | `batch_dialogs_qt._run_pdf_conversion` (`_recv` et première attente de `batch_ready` hors `try`) ; `_start_batch_thread._run` (n'attrape que `_BatchInterrupted`) ; `_ProgressDialog.closeEvent` | Plantage natif de MuPDF sur un PDF malformé (les erreurs Python du process sont, elles, renvoyées en `('error', …)`) → exception non rattrapée, `conversion_done` jamais émis ; croix ignorée, Annuler grisé après un clic ; PDF suivants non traités, aucun résumé. Aucune perte | `_recv` rend `None` (ou l'erreur) sur `EOFError`/`OSError` et redémarre le process ; `_run` émet toujours la fin du lot |
| **P2-2** | Faux échec de relecture : un CBZ correct annoncé abîmé (cri de Wilhelm) | Confirmed (code) | `file_operations_qt.save_as_cbz._write_and_finish`, `_write_apply_new_names` (CBR/CB7/CBT/EPUB et PDF) : `written_count = len(cbz_members(state.images_data))` calculé **après** `end_operation`, qui a appliqué les ajouts en attente | Import web, numérisation, fusion ou ComicVine terminé pendant l'écriture → N+k attendus, N écrits → `written_file_check_failed`, original gardé, document repassé à « modifié » | Nombre de fichiers réellement écrits (`_write_zip_with_progress` le rend déjà, à remonter) |
| **P2-3** | Ouverture de plusieurs archives toutes illisibles : aucun message | Confirmed | `load_multiple_archives` (`if not archive_namelists: self.cancelled.emit()`, liste `errors` perdue) | Erreur présentée comme une annulation, panneau vide | Émettre `error` avec la liste |
| **P2-4** | Bibliothèque : échecs silencieux | Confirmed | `LibraryWindow._convert_file_to_cbz._on_error` (message ignoré) ; `_open_comicinfo_editor` (`except Exception: return`, `xml_bytes is None: return`) ; second lancement pendant une conversion (`return _finish(None)`) | « Convertir en CBZ », « Modifier ComicInfo » ou « Vérifier les mises à jour » sur une archive illisible : rien ne se passe | Afficher l'erreur de chargement ou de lecture |
| **P2-5** | Copier/Couper : échec sans message | Confirmed | `_copy_entries_to_system_clipboard` (`except Exception: return False` : `OpenClipboard` tenu par un autre programme, `%TEMP%` plein) ; `PanelWidget._copy_selected` ignore le retour | Ctrl+C / Ctrl+X sans effet visible. La correction de P1-1 n'a pas changé ce cas | Message (presse-papiers occupé, réessayer) |
| **P2-6** | Export vers un dossier : un échec au milieu laisse un export partiel non signalé comme tel | Confirmed | `file_operations_qt.save_selection_to_folder._write_all` | Disque plein à la page 7 sur 20 : pages 1 à 6 écrites (fichiers existants déjà remplacés après confirmation), message « Impossible d'enregistrer les fichiers : … » seul ; contredit le commentaire « tout ou rien » | Dire combien ont été écrites et lequel a échoué |
| **P2-7** | Enregistrement d'une macro : erreur d'écriture non rattrapée | Confirmed | `macro_tool_qt._MacroNameDialog._on_save_clicked` → `save_macro`/`rename_macro` sans `try` | Exception avalée par Qt (journal d'erreurs seulement), fenêtre ouverte, chaque clic échoue sans message ; `rename_macro` : nouvelle macro écrite puis `os.remove` de l'ancienne en échec → macro sous deux noms | Message par `_set_status`, avec la raison |
| **P2-8** | Messages bruts, non traduits ou faux | Confirmed | `PdfLoadWorker`/`PdfMergeWorker` : « PDF process terminated unexpectedly », « PDF pipe broken », « PDF merge process terminated unexpectedly » affichés ; `LoadWorker` : `self.error.emit(str(e)[:200])` (message brut d'une archive illisible, `read_errors.read_error_text` non utilisé) et textes `_()` résolus dans le worker puis passés en `str` à `_MessageDialog` (non retraduits, règle UI n° 2) ; lots : « format inconnu » aussi pour un fichier disparu ou verrouillé (`detect_archive_type` rend `None` sur `OSError`), « archive vide », « (suppression) » en dur dans les journaux | Diagnostic trompeur, langue figée | Clés existantes (`pdf_failure.process_stopped`), `read_error_text`, callables, clés pour les journaux |
| **P2-9** | Ancien P1-4 (voir sa fiche) | Confirmed (mécanisme), rare | `load_multiple_archives` | — | — |

**Corrections appliquées** (d'une traite, à la demande de l'utilisateur ; seule pause : validation des nouveaux textes français) :

| # | Statut | Correction | Tests |
|---|---|---|---|
| **P2-1** | Corrigé (test dans l'application impossible sans PDF faisant planter MuPDF) | `_recv` intercepte `EOFError`/`OSError` et rend `('process_stopped',)`, traité à l'ouverture comme pendant les pages : erreur du fichier (clé existante `messages.errors.pdf_failure.process_stopped`) puis `_restart_process()`. En défense, `_start_batch_thread._run` émet `conversion_done` sur toute exception imprévue, puis la relance pour le journal des erreurs (fenêtre fermée, résumé des fichiers déjà traités). Rejoué sur la reproduction : les deux PDF tentés, un process neuf pour chacun, résumé « 0 sur 2, 2 erreurs ». | `test_error_reporting.py` (`test_dead_pdf_process_is_reported_and_the_batch_finishes`, faux canal qui lève `EOFError`) |
| **P2-2** | Corrigé | `written_count` compté juste avant l'écriture (même liste que `_write_zip_with_progress`) dans `save_as_cbz._write_and_finish` et les deux conversions de `_write_apply_new_names`. | Aucun automatique (fonctions imbriquées dans les fenêtres Qt) ; manuel |
| **P2-3** | Corrigé, validé dans l'application (test manuel 5, avec C-16) | Aucune archive lisible : `error` avec les messages de chaque archive ; `cancelled` seulement si toutes les questions de correction d'extension ont été refusées sans erreur. Rejoué : les deux erreurs « archive invalide » envoyées à la fenêtre d'erreur. | `test_error_reporting.py` (`test_all_invalid_archives_are_reported_not_cancelled`) |
| **P2-4** | Corrigé | `_convert_file_to_cbz._on_error` affiche `library.convert_to_cbz_error_message` avec le texte du chargeur ; seconde conversion pendant une première : `library.convert_already_running` ; `_open_comicinfo_editor` : `library.comicinfo_read_failed` (raison traduite par `read_error_text`) et `library.comicinfo_missing`. Sans cri de Wilhelm (règle du projet : jamais sans accord). | Manuel |
| **P2-5** | Corrigé | `_copy_entries_to_system_clipboard` : sur exception, dossier temporaire supprimé et `ErrorDialog` `messages.errors.clipboard_failed` (« rien n'a été copié ni coupé », raison `strerror`). | `test_clipboard_unreadable_pages.py` (`test_clipboard_in_use_is_reported_and_nothing_is_cut`) |
| **P2-6** | Corrigé | `_write_all` : si au moins un fichier a été écrit, `messages.errors.save_files_partial` (nombre écrits sur total, dossier, fichier en échec, raison), avec le cri de Wilhelm comme le message d'échec d'export existant ; sinon message d'origine. | Manuel |
| **P2-7** | Corrigé, message validé dans l'application (test manuel 6 ; la raison citée est le texte de Windows, dans la langue du système, et ne suit pas la langue de l'application : comportement accepté par l'utilisateur). Relevé pendant ce test : un renommage refusé laissait une copie sous le nouveau nom à côté de l'ancienne (défaut antérieur, seulement rendu visible) ; corrigé dans `macro_engine.rename_macro`, qui retire le fichier écrit si l'ancien ne peut pas être retiré, puis relance l'erreur (`test_refused_rename_leaves_only_the_old_macro`), validé dans l'application | `_on_save_clicked` : `OSError` de `save_macro`/`rename_macro` affiché par `_set_status` (`dialogs.macro_name_error.save_failed`), fenêtre ouverte, étapes gardées. | `test_error_reporting.py` (`test_macro_save_failure_is_shown_and_the_window_stays_open`) |
| **P2-8** | Corrigé en partie | PDF : marqueur `PDF_PROCESS_STOPPED` émis par `PdfLoadWorker`/`PdfMergeWorker`, traduit à l'affichage par `pdf_error_text` dans des `ErrorDialog` à textes callables (`PdfLoader._on_error`, `import_and_merge_pdf.on_error`). Chargement d'archive : `LoadWorker._emit_error`/`_emit_read_error` gardent le texte en callable (`error_text_fn`), relu par `ArchiveLoader._on_error` et la Bibliothèque ; archive illisible décrite par nom et raison traduite (`read_error_text`, `messages.read_errors.line`). Journaux de lot : `messages.errors.batch_unknown_format`, `batch_empty_archive`, `batch_source_delete_failed` à la place des textes français en dur. **Reste** : les lignes de « Fichiers ignorés » de l'ouverture groupée et les en-têtes anglais des journaux (« Error details: ») restent résolus à l'écriture. | Indirects (`test_error_reporting.py`) ; manuel |
| **P2-9** | Corrigé | Archive en échec en phase 2 : pages déjà lues retirées (`del all_data[first_entry:]`), erreur préfixée de son nom, document nommé d'après la première archive lue entièrement (`read_archives`), préfixe `NEW-` seulement après elle ; aucune lue → `error`. Rejoué : document `B.cbz`, pages de B sans préfixe, erreur nommant `A.cbz`. | `test_error_reporting.py` (`test_first_archive_unreadable_when_read_gives_no_partial_pages`) |

Dix nouvelles clés (`messages.errors.clipboard_failed.title`/`.message`, `save_files_partial`, `batch_unknown_format`, `batch_empty_archive`, `batch_source_delete_failed` ; `dialogs.macro_name_error.save_failed` ; `library.convert_already_running`, `comicinfo_read_failed`, `comicinfo_missing`), texte français validé par l'utilisateur, traduites dans les 46 fichiers de langue (langues fictives par `run_block.sh`, variantes pIqaD et tengwar régénérées) et vérifiées en mode « par clés » : aucune anomalie. En sindarin, `nó` (qui n'y veut pas dire « avant ») et `sí` (« ici », « maintenant » se disant `hí`) ont été écartés avant application.

## P3 — Recovery / robustness

| # | Constat | Certitude | Code |
|---|---|---|---|
| **P3-1** | Ancien P0-1 : branche 1176/1177 de `ReplaceFileW` où le temporaire, seule copie, serait supprimé — non reproduite sur NTFS ni SMB (voir la fiche) | Possible (volumes non testés) | `utils._replace_keeping_identity`, `replace_file_atomically`, `_interruptible_zip_writer`, `remove_stale_temp_files` |
| **P3-2** | Ancien P0-2 : recompression en lot, import de métadonnées (CBZ réécrit sur place) et réécriture du ComicInfo.xml par la Bibliothèque remplacent l'original sans `check_written_cbz_structure` (voir la fiche) | Possible (écriture abîmée sans erreur) | `_run_recompress`, `_save_state_for_file`, `_rewrite_comicinfo_in_cbz` |
| **P3-3** | Collage : `OpenClipboard` sans `CloseClipboard` si `IsClipboardFormatAvailable` ou `GetClipboardData(CF_HDROP)` lève → presse-papiers de **tout Windows** bloqué jusqu'à la fermeture de MosaicView | Possible | `clipboard_qt.paste_from_system_clipboard` (fermeture hors `finally`) |
| **P3-4** | Messages vides : `str(e)` d'`EOFError` ou de `MemoryError` vaut `""` → « X.cbr: » dans les journaux, erreur vide dans le résumé de l'import de métadonnées | Confirmed | `_SaveWorker.run`, `conversion_errors.append(f"{basename}: {e}")` (lots) |
| **P3-5** | Journal de lot non écrit : erreur avalée (`except Exception: pass` suivi de `log_path = None`, deux instructions, hors de portée de `test_check_no_silent_pass`) ; résumé « renommages seulement » avec un lien `file:///None` | Confirmed | `on_done` des 7 lots ; `_CbrSummaryDialog._retranslate` et équivalents |
| **P3-6** | `save_config()` rend `False` et aucun appelant ne le lit : clé API, marque-pages, récents perdus au démarrage suivant sans avertissement (disque plein, `%APPDATA%` protégé) | Possible | `config_manager.ConfigManager.save_config` |
| **P3-7** | « Images → un seul CBZ » : si toutes les images échouent, un CBZ vide est créé | Confirmed | `_run_imgs_to_single_cbz.do_conversion` |
| **P3-8** | Diagnostic. **Erreur bien gérée mais difficile à diagnostiquer** : les erreurs affichées (`ErrorDialog` avec `str(e)`) ne laissent aucune trace dans le journal des erreurs, la pile est perdue. **Erreur mal gérée et peu visible** : le plantage natif d'un process PDF n'est journalisé nulle part (`faulthandler` seulement dans le process principal), seul « process terminated » remonte | Confirmed | `error_log.py`, `pdf_loading_qt._pdf_persistent_process` |

**Vérification avant correction** (vraies fonctions extraites par AST, sans Qt) :
- **P3-3** : vrai `paste_from_system_clipboard`, faux `win32clipboard` dont `IsClipboardFormatAvailable` lève → `OpenClipboard` appelé, `CloseClipboard` jamais.
- **P3-4** : `str(EOFError())` et `str(MemoryError())` valent `""` → ligne « X.cbr: » dans le journal, erreur vide dans le résumé de l'import de métadonnées.
- **P3-5** : écriture du journal en échec → `log_path = None` sans trace ; le résumé ne dit rien de l'échec.
- **P3-6** : `ConfigManager.set` rend `False` après un échec d'écriture ; la fenêtre de la clé API se ferme quand même et la clé est perdue au démarrage suivant. Un échec du chiffrement DPAPI enregistrait en plus une clé vide.
- **P3-7** : toutes les images refusées → CBZ vide créé sous le nom réservé.
- P3-8 : par le code ; P3-1 et P3-2 : voir les fiches des anciens P0-1 et P0-2.

**Corrections appliquées** (d'une traite, à la demande de l'utilisateur ; seule pause : validation des nouveaux textes français) :

| # | Statut | Correction | Tests |
|---|---|---|---|
| **P3-1** | Corrigé en défense | Dans la branche 1176/1177 de `_replace_keeping_identity`, si `os.replace` échoue encore et que la destination est absente : `ReplacementPendingError` (message `messages.errors.replace_pending`, qui nomme le temporaire et dit de le renommer). Le temporaire est inscrit dans `utils._kept_temp_files` : `is_kept_temp` le fait garder par `replace_file_atomically`, `_interruptible_zip_writer`, la recompression et l'import de métadonnées, et `remove_stale_temp_files` ne le supprime plus. | `test_audit7_p3.py` (`ReplaceFileW` simulé qui retire la destination, `os.replace` verrouillé ; temporaire ordinaire toujours supprimé) |
| **P3-2** | Corrigé | `check_written_cbz_structure` avant le remplacement dans `_run_recompress` (nombre de fichiers de la source), `_save_state_for_file` (toutes les branches ; `_CancellableZip.written_files` compte les fichiers écrits, dossiers exclus) et `_rewrite_comicinfo_in_cbz` (fichiers du ZIP produit). Un contrôle en échec lève `WrittenFileCheckError`, compté en erreur, original intact. | En partie : `test_audit7_p3.py` (`_CancellableZip`) et `test_batch_metadata_save.py`, qui exécute désormais le contrôle ; recompression et Bibliothèque par le code |
| **P3-3** | Corrigé | `paste_from_system_clipboard` : lecture des formats entre `OpenClipboard` et un `finally` qui referme ; le chargement des fichiers et la capture de l'image se font après la fermeture. | `test_audit7_p3.py` (lecture qui lève ; fichiers chargés après la fermeture) |
| **P3-4** | Corrigé | `temp_files.exception_text(e)` (`str(e)` ou le nom du type) dans les journaux de lot, les workers de l'import de métadonnées et le message d'échec du collage. | `test_audit7_p3.py` |
| **P3-5** | Corrigé | Les 7 `on_done` des lots et `_show_summary` de l'import de métadonnées gardent la raison (`log_error`) ; `_log_label_text` (lien seulement si le journal existe, sinon nombre d'erreurs et `dialogs.batch_log_failed`, raison échappée) remplace les liens `file:///{log_path}` des six résumés. Le libellé est créé aussi quand seul `log_error` est connu. Résumé de recompression avec erreurs mais sans journal : il montrait un libellé vide, il donne maintenant le nombre (`dialogs.batch_recompress.errors_count`). | `test_audit7_p3.py` (`_log_label_text`) |
| **P3-6** | Corrigé et validé dans l'application (tests manuels 7 et 8 : message « clé vide » qui suit la langue, clé et réglages impossibles à enregistrer, un seul avertissement par session, clé d'origine conservée) | Fenêtre de la clé API : `_on_validate`/`_on_clear` lisent le retour de `set_comicvine_api_key` et affichent `comicvine.api_key_dialog.error_save`, fenêtre ouverte ; `set_comicvine_api_key` rend `False` sans rien modifier si DPAPI échoue. Ailleurs (marque-pages, récents, réglages) : `ConfigManager.save_failed_handler`, posé par `MainWindow`, relaie l'échec par un signal (appel possible depuis un thread) vers un seul `ErrorDialog` par session (`messages.errors.config_save_failed`). | `test_audit7_p3.py` (handler appelé, clé non chiffrée non enregistrée, fenêtre de la clé, un seul avertissement) |
| **P3-7** | Corrigé et validé dans l'application (test manuel 9, avec C-11 : aucun CBZ vide, refus traduits dans le journal) | `_run_imgs_to_single_cbz` : aucune image écrite → `_IncompleteCbz` dans le bloc d'écriture, temporaire jeté, aucun CBZ créé ; chaque image en échec reste au journal. | Aucun automatique (fonction imbriquée, fenêtre de progression Qt) ; manuel |
| **P3-8** | Corrigé et validé dans l'application (test manuel 16, avec C-12) | `error_log.log_handled_error(exc)`, appelée par `ErrorDialog.__init__` avec l'exception en cours de traitement (`sys.exc_info()`), écrit sa pile (« erreur signalée à l'utilisateur ») ; sans exception en cours (message reçu d'un worker), rien. `error_log.start_child_crash_log()` au début de `_pdf_persistent_process` et `pdf_probe._probe_process` : `faulthandler` vers un journal au nom du process enfant, vide (et supprimé au démarrage suivant) s'il ne plante pas. | `test_audit7_p3.py` (trace écrite, sans session rien, journal enfant, appels présents) |

Six nouvelles clés (`comicvine.api_key_dialog.error_save` ; `messages.errors.config_save_failed.title`/`.message`, `replace_pending` ; `dialogs.batch_log_failed`, `dialogs.batch_recompress.errors_count`), texte français validé par l'utilisateur, traduites dans les 45 autres fichiers de langue (langues fictives par `run_block.sh`, variantes pIqaD et tengwar régénérées) ; contrôle final : clés présentes partout, placeholders conformes, aucune valeur restée en français, variantes CSUR transcrites.

**Vérification « par clés »** (skill `verify-translation`), faite ensuite sur ces six clés et les quatre de C-9 et C-11, avec les termes déjà employés par chaque langue : 32 écarts corrigés dans 22 langues (21 langues naturelles et le quenya). Ce sont surtout des termes différents de ceux du reste du fichier (fichier de configuration, fichiers récents, marque-pages, image illisible, icône), un accord de nombre en tchèque, et en maltais trois mots anglais (`settings`, `bookmarks`, `frames`). En quenya, `lá hentima` est remplacé par `lá cendima`, le terme du fichier. Défaut trouvé dans les trois variantes transcrites : le chemin `%APPDATA%\MosaicView` était transcrit comme du texte (pIqaD : « %APPATA% » ; tengwar : APPDATA effacé). `%APPDATA%` a été ajouté aux noms préservés de `convert_piqad_csur.py` et `convert_tengwar_csur.py`, puis les variantes ont été régénérées ; la comparaison avec leur sauvegarde ne montre que les valeurs concernées.

## P4 — Maintainability

| # | Constat |
|---|---|
| **P4-1** | Trois conventions de libération du verrou d'opération : fin du slot (rotation, redressage), slot séparé (redimensionnement, conversion), `finally` (écriture, macro). |
| **P4-2** | Quatre lecteurs du canal PDF, chacun avec sa gestion de la mort du process (`poll` protégé par `is_alive` dans `PdfLoadWorker`/`PdfMergeWorker`, rien dans le lot) ; `PdfProbe.call` est le bon modèle (issue explicite). Cause de P2-1. |
| **P4-3** | Contrôle avant remplacement non centralisé, intégré au seul écrivain des panneaux. Cause de P3-2 ; prolonge l'Audit 1, P4-1. |
| **P4-4** | 24 `ErrorDialog(...).show()` au lieu de `show_nonmodal()` (dont 14 dans `file_operations_qt.py`, surtout sur les chemins d'erreur d'enregistrement) : flash de recentrage (règle UI n° 5). **Vérification** : 38 appels en réalité (25 `ErrorDialog`, 13 `InfoDialog`, `.show()` direct ou par variable, sans `position_dialog_on_parent` avant) dans 6 fichiers ; `InfoDialog` a le même `showEvent` différé, et le premier comptage ne prenait que les `ErrorDialog` directs. |
| **P4-5** | Ancien P1-3 : la libération du verrou d'opération (`end_operation`) des fins de rotation, de redressage et de conversion dépend d'une fin sans exception ; aucun déclencheur trouvé, mais une exception imprévue rendrait le document impossible à enregistrer. Piste : `try/finally` autour des fins, et `run()` qui émet toujours un signal de fin ; garde AST d'appariement `begin_operation`/`end_operation`. Prolonge l'Audit 3, P4-1. |

**Vérification des P4 restants** (à la demande de l'utilisateur, par lecture du code et scan AST) : P4-4 réel et plus étendu (voir sa ligne) ; P4-1 réel, sans effet pour l'utilisateur, chaque convention étant sûre depuis P4-5 ; P4-3 réduit à un garde-fou manquant — toutes les écritures qui remplacent un CBZ le contrôlent depuis P3-2, les autres créent un fichier neuf relu avant suppression de la source, mais rien n'oblige une future écriture à faire ce contrôle.

**Corrections appliquées** (P4-5, P4-2, P4-4 et P4-3, à la demande de l'utilisateur ; P4-1 non traité) :

| # | Statut | Correction | Tests |
|---|---|---|---|
| **P4-5** | Corrigé | Relecture : en plus des fins, les quatre `run()` (`_TransformWorker`, `_DeskewWorker`, `_ResizeWorker`, `_ConversionWorker`) n'émettaient aucun signal sur une exception hors de leur boucle protégée — `_ConversionWorker` n'a aucune protection par page — et le `finished` natif du redimensionnement aurait alors été pris pour une réussite. Désormais `run()` → `try: self._run()` / `except Exception: self.cancelled.emit(); raise` (annulation : pages restaurées, pages converties retirées par `on_cancelled`, texte de progression masqué ; relancée pour le journal des erreurs). Fins : `on_finished` et `_finish_cancel` de la rotation et du redressage libèrent dans un `finally` (`_release_worker` une seule fois, `released`) ; conversion : `_after_complete` termine l'opération dans un `finally`, et une question de fin qui ne peut pas s'afficher (`_ask_after_conversion`) remet `awaiting_choice` à faux pour que `_cleanup` termine l'opération. Le redimensionnement, dont `_cleanup` est un slot séparé, ne demandait que le masquage du texte. Retours anticipés sur document fermé : sans risque, `force_close_file` vide les opérations. | `test_check_operation_end.py` (nouveau, 14 tests : appariement `begin`/`end_operation`, forme de `run()` pour tout `QThread` d'un module à opérations, chaque `run()` exécuté avec un `_run` qui lève, `finally` des fins, libération unique) |
| **P4-2** | Corrigé | `pdf_loading_qt.read_pdf_message(conn, process, timeout)` : message, `None` (rien, process vivant) ou `PDF_STOPPED_MESSAGE` (canal fermé ou rompu, message illisible, process mort) ; messages envoyés avant la mort lus d'abord (`poll(0)` final). Seul lecteur pour `PdfLoadWorker`, `PdfMergeWorker` (dont le `poll()` n'était pas protégé contre `BrokenPipeError`), le lot PDF (`_recv`) et l'import des métadonnées (`poll()` et `recv()` non protégés : process mort affiché « EOFError »). `PdfProbe.call` garde son modèle à statuts. | `test_pdf_channel_reader.py` (nouveau, 9 tests, dont un vrai canal `multiprocessing` d'un process qui se termine, et un garde AST : aucun `poll()`/`recv()` direct hors de la fonction commune) ; `test_error_reporting.py` utilise désormais la vraie fonction |
| **P4-4** | Corrigé et validé dans l'application (test manuel 12) | Les 38 `.show()` deviennent `.show_nonmodal()` (et les `raise_()`/`activateWindow()` qui suivaient sont retirés, la méthode les fait) dans `batch_dialogs_qt.py` (7), `clipboard_qt.py` (4), `file_operations_qt.py` (17), `library_window.py` (4), `nfo_dialog_qt.py` (4), `open_with_default_app_qt.py` (2). Changement mécanique appliqué par script (exception n° 2 de `CLAUDE.md` : fichiers sauvegardés, comparaison contrôlée : 38 lignes modifiées, 14 retirées, fins de ligne conservées). | `test_check_dialog_show_nonmodal.py` (nouveau, 2 tests : aucun `.show()` nu sur ces trois fenêtres, sauf précédé de `position_dialog_on_parent` ; le scan détecte les deux formes) |
| **P4-3** | Corrigé (garde-fou ; le code de l'application ne change pas) | `tests/test_check_atomic_file_writes.py`, règle 3 : chaque écrivain de `ALLOWED_ZIP_WRITERS` déclare dans `WRITER_CHECKS` sa nature — « remplace » (`check_written_cbz_structure` dans la fonction qui remplace, avant `replace_file_atomically`/`replace_file_retrying`) ou « neuf » (relecture `verify_written_cbz`/`_cbz_verified`) ; les 7 appelants de `_interruptible_zip_writer` (6 conversions relues, la recompression contrôlée) font l'un ou l'autre. Un écrivain ajouté sans contrôle déclaré, ou dont le contrôle disparaît ou passe après le remplacement, fait échouer la suite. Limite : contrôle statique (présence et ordre dans la fonction), il attrape l'oubli qui a produit P3-2, pas un appel placé sur un autre chemin. | 4 nouveaux tests dans ce fichier (déclaration de chaque écrivain, contrôle des écrivains, appelants des lots, détection d'un contrôle absent ou mal placé) |

---

## Constats ajoutés pendant les corrections

| # | Constat | Suite |
|---|---|---|
| **C-1** | Première correction de P1-1 faite à l'envers : elle laissait la page illisible dans le document (non coupée, sélectionnée, signalée), alors que l'utilisateur exige que Couper prenne toute la sélection et que la page copiée soit la page réelle. | Annulée (fichier remis à l'état du dernier commit), puis correction définitive après échange avec l'utilisateur (voir la fiche). |
| **C-2** | En traduisant les messages de P1-1 : l'outil `apply_block.py` des langues fictives refuse une clé absente du fichier (par conception), ce qui empêche d'ajouter un bloc neuf directement. | Bloc ajouté d'abord avec les valeurs françaises, au même format que l'outil (CRLF, indentation 2), puis remplacé par `run_block.sh`, qui a fait ses contrôles et régénéré les variantes CSUR. |
| **C-3** | En traduisant : le sindarin `gwista-`, employé pour « modifié », est donné par Eldamo comme « ignorer, ne pas savoir » (forme ancienne, déconseillée). | Vérifié : c'est le terme retenu par le lexique pour « changer » (néologisme de Paul Strack), déjà employé dans `sjn.json`. Gardé. |
| **C-4** | Hors périmètre (sécurité), relevé en lisant `deskew_qt` : `_DeskewSummaryDialog` affiche les noms de pages dans des `QLabel(f"• {name}")` sans `Qt.PlainText`. `Qt::mightBeRichText` cherche une balise **n'importe où sur la première ligne**, pas seulement au début : un nom de membre contenant `<img src="\\serveur\…">` serait interprété. La description de l'Audit 6, P1-1 (« un texte qui commence par une balise ») est inexacte sur ce point, et `test_check_plain_text_labels` ne détecte pas ce motif. | Corrigé à la demande de l'utilisateur. La recherche du même motif a trouvé deux autres cas : `resize_dialog_qt.OutlierDialog._build_page_widgets` (`QLabel(f"• {entry['orig_name']}")`) et surtout la visionneuse (`ImageViewer._name_label`, nom de la page courante sans `PlainText`, à chaque affichage d'une page). Les trois passent en `Qt.PlainText` avant `setText`. Les autres `QLabel` à f-string affichent un numéro, un libellé traduit, une valeur échappée ou un chemin de dossier du disque (Windows interdit `<` et `>` dans les noms). Garde-fou étendu (3 tests) : aucun `QLabel(f"…{valeur}…")` hors de `ALLOWED_FSTRING_LABELS` (5 cas justifiés), et `PlainText` posé avant `setText` pour les trois affichages de noms de pages. Formule de `CLAUDE.md` (Sécurité n° 3) et du skill `tabs` corrigée : une balise est reconnue n'importe où sur la première ligne. Validé dans l'application (test manuel 13 : nom de page affiché balises comprises dans la visionneuse). |
| **C-5** | Hors périmètre, relevé en lisant `_BatchMetadataOrchestrator._load_state_for_file` (branche CBZ) : le ComicInfo.xml y est cherché par `n.lower().endswith('.xml') and 'comicinfo' in n.lower()`, alors que `CLAUDE.md` impose `comic_info.is_comic_info_entry`/`comic_info_entry` (un `ComicInfo_0002.xml` ou un `Bonus/ComicInfo.xml` peut être pris pour les métadonnées de la B.D.). | Corrigé à la demande de l'utilisateur : `comic_info.is_comic_info_name`, la règle déjà employée par l'option « ignorer les fichiers ayant déjà un ComicInfo.xml » du même import. Effet sûr de l'erreur : fenêtre ComicVine pré-remplie avec les métadonnées d'un fichier annexe ; effet à l'enregistrement (remplacement du vrai ComicInfo.xml par des métadonnées bâties sur l'annexe) non vérifié, la correction le supprime de toute façon. Test : `test_batch_metadata_comicinfo.py` (nouveau, 3 tests : annexes placées avant le vrai fichier ignorées, CBZ qui n'a que des annexes sans métadonnées, casse ignorée) ; suite : 967 tests. Validé dans l'application (test manuel 14 : recherche de la série du ComicInfo.xml racine, pas de celle d'un ComicInfo.xml annexe). |
| **C-6** | Hors périmètre : `LoadWorker._read_entries` n'a aucun appelant (code mort). Il n'a pas reçu la référence de membre de P1-1. | Supprimé à la demande de l'utilisateur, après vérification : aucun appel direct, par attribut (`._read_entries`) ou par nom construit (`getattr`) dans tout le dépôt, aucun dans l'historique git, et les sept fonctions qu'il utilisait (`open_zip`, `_zip_member_reader`, `epub_page_name`, `create_entry`, `build_qimage_for_entry`, `_rar_read`, `_read_7z_file`) servent aussi ailleurs. Skill `archive-image-loading` corrigé (il le citait parmi les endroits à modifier pour un nouveau format). Test de non-régression dans l'application : ouverture et ajout de chaque format. Validé (test manuel 15 : CBZ, CBT, CB7 et CBR, seuls, ensemble et en ajout). |
| **C-7** | Relevé pendant l'audit, hors périmètre : dans la fenêtre de la clé API, « Veuillez saisir une clé API » (`comicvine.api_key_dialog.error_empty`) était écrit par `setText` hors de `_retranslate` et restait dans l'ancienne langue (règle UI n° 2). | Corrigé à la demande de l'utilisateur avec P3-6 (`_set_error`, texte rejoué par `_retranslate`) ; la clé était déjà traduite dans toutes les langues. |
| **C-8** | En traduisant P3-6 : le contrôle lexical klingon (`check_tlh.py`) refusait `APPDATA`, nom de dossier Windows. | Ajouté à sa liste des noms admis, comme `Windows` et `Explorer`. |
| **C-9** | Hors périmètre, relevé en corrigeant P3-7 : le journal de « Images → un seul CBZ » écrit « CBZ creation failed: … » en dur (même famille que le reste de P2-8). | Corrigé à la demande de l'utilisateur : `messages.errors.batch_cbz_creation_failed` (validée, traduite dans les 45 autres langues), ligne précédée du nom du CBZ comme les autres lignes du journal. |
| **C-10** | Relevé en corrigeant C-7 : la fenêtre de la clé API se centrait dans `showEvent` (`adjustSize` puis `QTimer.singleShot`) : affichée d'abord à sa position par défaut, puis déplacée (règle UI n° 5). | Corrigé à la demande de l'utilisateur : `_ApiKeyDialog.show_nonmodal()` fixe la taille d'après le contenu (la fenêtre n'a qu'une largeur minimale ; `adjustSize` n'écrase donc aucune taille imposée), la place par `position_dialog_on_parent`, puis l'affiche ; `show_apikey_dialog`, seul point d'entrée de ses six appelants, l'utilise. Validé dans l'application (test manuel 10 : centrée sur chaque panneau sans saut, langue et thème suivis). |
| **C-12** | Relevé par l'utilisateur en relisant le mode d'emploi : un journal des erreurs par démarrage, créé vide puis supprimé au démarrage suivant s'il l'était resté, aggravé par P3-8 (un fichier vide de plus par process PDF) ; en-têtes des entrées en français en dur ; message d'exception traduit écrit en pIqaD ou tengwar, illisible dans le Bloc-notes ou un mail. | Corrigé à la demande de l'utilisateur : un seul `errors.log`, écrit seulement en cas d'erreur (15 jours, 5 Mo), sous verrou entre process ; plantages natifs par fichiers de secours cachés, versés dans le journal (`collect_crash_buffers`) ; en-têtes traduits (`error_log.entry.*`, par `_wt()`), trace sous `localization.latin_texts()` ; envoi par mail limité aux 7 derniers jours ; anciens fichiers supprimés. Dix clés validées et traduites ; tests réécrits (`test_error_log.py`, dont deux vrais process et l'absence de caractère pIqaD). Validé dans l'application (test manuel 16 : fichier de secours nettoyé à la fermeture, entrées en français puis en klingon latin, fenêtre du journal, envoi par mail, mode d'emploi). |
| **C-14** | Relevé en vérifiant le dossier de l'utilisateur après C-12 : les tests démarrant de vrais process PDF (`test_pdf_probe.py`) écrivaient dans le vrai `%APPDATA%\MosaicView\errors` — fichiers `errors_*.log` vides avec P3-8, puis fichiers de secours `.crash_pdf_*.tmp`, jamais supprimés (process arrêtés de force par les tests). | Corrigé : `tests/conftest.py` redirige `APPDATA` vers un dossier temporaire pour toute la suite, hérité par les process démarrés par les tests (qui reprennent ce même dossier) et supprimé à la fin ; garde-fou `tests/test_check_tests_isolated.py` (2 tests, dont un vrai process) ; suite contrôlée : dossier réel identique avant et après. Fichiers déjà créés laissés en place à la demande de l'utilisateur (supprimés par la nouvelle version à son démarrage). |
| **C-15** | Relevé par l'utilisateur pendant le test de P1-1. Le fichier de test d'alors avait une image saine avec une somme de contrôle fausse : la page, rouge à l'ouverture, revenait normale au collage, une fois sortie de l'archive. L'utilisateur demande alors pourquoi une page lisible n'est pas affichée. Une page dont seule la somme de contrôle est fausse était toujours refusée sans tenter de décoder ses octets, et le comic ne pouvait être enregistré qu'après l'avoir supprimée ou remplacée. Mesures sur de vraies archives abîmées : octets récupérables et image lisible pour un CBZ, un CBR ou un CB7 stockés ; les mêmes archives compressées sont détruites au-delà de l'endroit abîmé. Le fichier de test de P1-1 est refait avec une page réellement abîmée. | Corrigé (1.8.12), conception choisie par l'utilisateur. Les lecteurs ZIP, RAR (UnRAR `-kb`) et 7z rendent les octets dans `AlteredMemberError`. À l'ouverture et à l'ajout seulement (`create_page_entry`), une image qui se décode est affichée avec un cadre orange et l'info-bulle `tooltip.altered`. La marque suit les octets lus (`mark_altered`/`is_altered`) : une retouche l'efface, Annuler la ramène. Les conversions par lot sont inchangées : chaque page se regarde une par une. Une question non modale « Pages peut-être abîmées » est posée avant tout enregistrement qui en écrirait (Enregistrer, Enregistrer sous, Créer un CBZ, Sélection en CBZ si elle en contient), et les marques sont retirées après l'écriture du document entier. Le premier texte de cette fenêtre (« a été modifiée ») a été jugé trompeur à l'essai et reformulé. 6 clés traduites dans les 46 langues et vérifiées. Tests : `tests/test_altered_pages.py` (17 tests, vraies archives). Le glisser-déposer vers l'autre panneau ne gardait la marque que parce que `bytes()` d'un objet `bytes` rend le même objet : la marque y est maintenant reportée explicitement (`_copy_entry`). Validé dans l'application (test manuel 18). |
| **C-16** | Relevé par l'utilisateur pendant le test de P2-3 : à l'ouverture de plusieurs archives illisibles, le titre de la fenêtre « Impossible d'ouvrir le fichier » suit un changement de langue, mais pas son contenu. `LoadWorker.load_multiple_archives` traduisait chaque message (archive refusée, renommage impossible) au moment de l'erreur, et la fenêtre ne recollait que ces phrases figées. Même défaut, en plus visible, pour une archive devenue illisible pendant la lecture (message technique brut, en anglais) et pour la conversion en CBZ de la Bibliothèque (pages illisibles en message brut). Les autres fenêtres « Fichiers ignorés » (presse-papiers, PDF, images, impression, export, import web) traduisaient déjà à l'affichage. | Corrigé : `read_errors.TranslatedLine` (clé, paramètres, raison brute éventuelle), rangée dans la liste des erreurs à la place de la phrase traduite et traduite par `files_ignored_line` à chaque affichage ; `_attach_read_errors` la laisse aux erreurs restantes. Les deux fenêtres d'erreur de l'ouverture groupée et celle de la Bibliothèque passent par `files_ignored_line`. Tests : `tests/test_error_reporting.py` (changement de langue pendant l'affichage, raison d'une archive illisible), `tests/test_read_errors.py` (1 nouveau). Validé dans l'application (test manuel 5). |
| **C-13** | Relevé en traitant C-12 : les lignes d'erreur des journaux des traitements par lot (`Log_*.txt`, ouverts dans le Bloc-notes) sont produites par `_()` : en klingon pIqaD et en langues tengwar, elles s'affichent en carrés. Même règle que l'Audit 7 applique au journal des erreurs. | Corrigé en trois volets. (A) Les threads de lot travaillent sous `latin_texts()` (`_start_batch_thread`, `_LoadWorker.run` et `_SaveWorker.run` de l'import de métadonnées ; les deux lignes d'erreur ajoutées sur le thread de l'interface passent par `_wt`) : les messages d'erreur traduits qu'ils construisent sont en latin. (B) Les textes de progression (`update_progress`, `update_page_bar`) sont envoyés à `_ProgressDialog` comme fonctions, résolues par la fenêtre dans sa langue et sa police, et rejouées par `_retranslate` : la fenêtre garde l'alphabet de la langue et suit un changement de langue pendant le lot (défaut antérieur, règle UI n° 2) ; le libellé de la barre de pages reçoit aussi la police courante. (C) Les en-têtes des 8 journaux, en anglais figé (reste de P2-8), sont traduits : bloc `dialogs.batch_log` (23 clés, 46 langues, vérification par clés), écrits par `log_line`/`log_title` (`_wt`). Garde-fou `tests/test_batch_logs_latin.py` (4 tests). Validé dans l'application (test manuel 17 : en-têtes traduits, journaux en lettres latines en klingon et en sindarin, progression qui suit un changement de langue pendant le lot). |
| **C-11** | Relevé en écrivant les tests manuels de C-9 : les lots d'images (un CBZ par image et un seul CBZ) refusent une image par `raise Exception("invalid or corrupted image: …")`, « unsupported format: ICO files cannot be converted », « unsupported multi-frame image (…) » : textes anglais en dur dans le journal. | Corrigé à la demande de l'utilisateur : trois clés (`messages.errors.batch_image_unreadable`, `batch_image_ico`, `batch_image_multiframe`), validées et traduites dans les 45 autres langues, aux six endroits des deux lots d'images ; détail de Pillow passé par `exception_text`. En klingon, sindarin et quenya, trois mots relevés à la relecture et corrigés avant application (`moj'be'` mal formé ; sindarin `ôl` = rêve et `ribed` absent d'Eldamo ; quenya `ole` → `ola-` « devenir », `ilya` = tous → `rimba` « nombreux »). Validé dans l'application (test manuel 9). |

---

## Error paths audited with no issue found

- **Enregistrement depuis un panneau** : document fermé pendant l'écriture → abandon silencieux, destination intacte ; échec → document resté « modifié », réservations libérées, nouvelle tentative possible ; fichier verrouillé ou en lecture seule → messages dédiés (`FileInUseError`, `ReadOnlyFileError`) ; disque plein contrôlé avant l'écriture.
- **« Enregistrer et fermer »** : un échec laisse le document ouvert ; la fermeture différée n'a lieu qu'avec `success`.
- **Lots de conversion** : page en échec → `_IncompleteCbz`, source gardée ; annulation → CBZ jeté, source gardée, résumé après l'arrêt réel ; timeout PDF → process remplacé.
- **Rotation, redressage, redimensionnement, conversion** : annulation restaurée après l'arrêt réel du worker ; échecs de page listés.
- **Chargement d'une archive seule et d'un PDF** : erreurs affichées, `current_file` remis à zéro, fichiers en attente traités.
- **Macros** : exception d'une étape = échec de l'étape, verrou levé dans un `finally`.
- **ComicVine** : réponses périmées ignorées, bouton OK réactivé après une erreur.
- **Journal des erreurs** : n'échoue jamais (`write_error` sans exception).
- **Remplacement atomique face aux verrous** : vérifié par les essais de l'ancien P0-1 (erreur 32 avant toute modification, nouvelles tentatives, original intact).

**Fausses pistes écartées** : `PdfLoadWorker` face à la mort du process (le `poll` suivi de `is_alive` rend la fenêtre d'exposition négligeable, la mort pendant l'attente fait lever `recv()` dans un `try`) ; rotation et redimensionnement annulés « affichés comme succès » ; recompression annulée (temporaire supprimé, original intact) ; réécriture du ComicInfo.xml par la Bibliothèque sur un CBZ qui n'en a pas (ses appelants exigent qu'il existe).

## Error-state invariants

| Invariant | Garanti par | Violé par |
|---|---|---|
| L'original reste intact tant qu'aucun remplacement contrôlé n'a réussi | `replace_file_atomically` + `check_written_cbz_structure` (panneaux ; désormais aussi recompression, import de métadonnées, Bibliothèque) ; temporaire gardé quand il est la seule copie (`is_kept_temp`) | P3-1, P3-2 (corrigés) |
| Après toute fin, réussie ou en erreur, `operation_running()` est faux | `end_operation` (`finally` ou slot dédié) ; `run()` qui émet toujours un signal de fin | P4-5 (corrigé) |
| Le résumé ne paraît qu'après l'arrêt réel du traitement | lots (`_start_batch_thread`) ; désormais aussi l'import de métadonnées en lot | P1-2 (corrigé), P2-1 |
| Une page n'est retirée que si elle est ailleurs, sous sa forme réelle | `cut_selected` (copie complète avant retrait), page réelle relue (`copy_zip_member_as_stored`) | P1-1 (corrigé) |
| Toute erreur visible a un message | fenêtre « Fichiers ignorés », `ErrorDialog` ; désormais aussi l'ouverture groupée, la Bibliothèque, le presse-papiers, l'export, les macros, la configuration et les journaux de lot | P2-3 à P2-7, P3-4 à P3-6 (corrigés) |
| Le fichier du document correspond aux pages chargées | `_install_loaded_pages` ; désormais `read_archives` dans l'ouverture groupée | P2-9 (corrigé) |
| Un lot va toujours jusqu'à son résumé | `_start_batch_thread` (`_BatchCancelled`, désormais toute exception) ; `_recv` du lot PDF face à un process mort | P2-1 (corrigé) |
| Les réservations sont libérées après la dernière écriture | `_start_batch_thread` (`finally`), `_claim_files_for_write` ; désormais `_finish_cancel` | P1-2 (corrigé) |
| Une ressource système ouverte est refermée | `finally` autour de chaque `OpenClipboard` | P3-3 (corrigé) |

## Missing error/cancellation tests

**Ajoutés** (suite passée de 893 à 906 tests avec les P1, puis à 911 avec les P2, à 932 avec les P3, suites complètes passées ; 955 avec P4-5 et P4-2) :

| Fichier | Couvre |
|---|---|
| `test_clipboard_unreadable_pages.py` (nouveau, 9 tests, 10 cas) | P1-1 : page réelle relue (CRC faux, homonymes), compression non prise en charge refusée, référence de membre posée et jamais périmée, Couper complet, refus avec message (archive modifiée, page sans référence) |
| `test_batch_metadata_cancel.py` (nouveau, 4 tests) | P1-2 : résumé après la fin réelle de l'écriture, fichier compté s'il a été écrit, écriture arrêtée non comptée, fin pendant le branchement, annulation sans écriture |
| `test_error_reporting.py` (nouveau, 4 tests) | P2-1 (process PDF mort : lot terminé, deux PDF tentés, process remplacé, sources gardées), P2-3 (archives toutes invalides : erreur, pas annulation), P2-9 (première archive illisible à la lecture : aucune page partielle, document nommé d'après la suivante), P2-7 (macro non enregistrée : message, fenêtre ouverte) — `_run_pdf_conversion` exécutée en entier par AST avec un faux canal, sans process |
| `test_clipboard_unreadable_pages.py` (1 nouveau) | P2-5 : presse-papiers tenu par un autre programme, message et rien de coupé |
| `test_check_operation_end.py` (nouveau, 14 tests), `test_pdf_channel_reader.py` (nouveau, 9 tests) | P4-5 et P4-2 (voir leur tableau ; suite : 955 tests) |
| `test_check_dialog_show_nonmodal.py` (nouveau, 2 tests) | P4-4 (suite : 957 tests) |
| `test_check_atomic_file_writes.py` (4 nouveaux) | P4-3 : contrôle déclaré et présent pour chaque écrivain de ZIP (suite : 961 tests) |
| `test_check_plain_text_labels.py` (3 nouveaux) | C-4 : aucun `QLabel` construit par une f-string hors des cas justifiés ; noms de pages en `PlainText` (suite : 964 tests) |
| `test_batch_metadata_comicinfo.py` (nouveau, 3 tests) | C-5 : seul le ComicInfo.xml de la racine pré-remplit l'import en lot (suite : 967 tests) |
| `test_altered_pages.py` (nouveau, 17 tests) | C-15 : page au CRC faux dans de vraies archives ZIP, 7z et RAR (affichée et marquée si elle se décode, rouge sinon), marque qui suit les octets, page déplacée vers l'autre panneau qui la garde, TIFF de plusieurs pages, question avant l'enregistrement (suite : 998 tests) |
| `test_audit7_p3.py` (nouveau, 21 tests) | P3-1 (`ReplaceFileW` simulé : temporaire gardé, ignoré par le ménage ; temporaire ordinaire supprimé), P3-2 (`_CancellableZip` et contrôle de structure), P3-3 (presse-papiers refermé), P3-4 (`exception_text`), P3-5 (`_log_label_text`), P3-6 (handler, clé non chiffrée, fenêtre de la clé API, un seul avertissement par session), P3-8 (trace d'une erreur signalée, journal d'un process enfant, appels présents dans `ErrorDialog` et les deux process PDF) |

**Toujours manquants** :
- P2-2 : nombre écrit contre nombre attendu avec un ajout appliqué en fin d'écriture — la suite d'enregistrement est dans des fonctions imbriquées et des fenêtres Qt ;
- P2-4, P2-6 : messages de la Bibliothèque et de l'export interrompu — fenêtres Qt ;
- P3-2 : contrôle dans la recompression et dans la Bibliothèque — fonctions imbriquées ou méthodes de fenêtre ;
- P3-7 : aucun CBZ vide — fonction imbriquée dans un lot à fenêtre de progression.

**Tests déterministes proposés** : faux `Connection` qui lève `EOFError` au k-ième `recv` ; `ReplaceFileW`/`os.replace` remplacés par des fonctions qui échouent à l'étape N ; faux `QThread` synchrone pour les orchestrateurs (modèle de `test_batch_metadata_cancel.py`) ; `OpenClipboard` simulé qui lève.

## Recommended fixes

À la demande de l'utilisateur, les deux P0 puis les quatre P1 ont été vérifiés avant toute correction (P0-1, P0-2 → P3 ; P1-3 → P4 ; P1-4 → P2), puis les deux P1 réels ont été corrigés et couverts par des tests automatiques ; suite complète passée (906 tests) ; tests dans l'application faits depuis (tests manuels 1 à 4). Entrée ajoutée à la section [1.8.12] du CHANGELOG ; skills `clipboard`, `archive-image-loading` et `batch-metadata-import` mis à jour ; compteurs de tests de `CLAUDE.md` et `RELEASE.txt` mis à jour. Restent :

1. ~~**P2**~~ — faits : les cinq P2 vérifiables sans Qt ont d'abord été reproduits (tous confirmés), puis les neuf ont été corrigés d'une traite, dix nouvelles clés traduites et vérifiées ; tests automatiques pour P2-1, P2-3, P2-5, P2-7, P2-9. Tests dans l'application faits depuis (tests manuels 5, 6, 9, 17). Le reste de P2-8 (lignes « Fichiers ignorés » de l'ouverture groupée et en-têtes anglais des journaux, résolus à l'écriture) a été corrigé par C-13 et C-16.
2. ~~**P3**~~ — faits : P3-3 à P3-7 reproduits avant correction, puis les huit corrigés d'une traite (P3-1 en défense), avec C-7 ; six nouvelles clés traduites et contrôlées ; 21 tests automatiques. Suite complète passée (932 tests) ; tests dans l'application faits depuis (tests manuels 7, 8, 9, 16).
3. **P4** — P4-5, P4-2, P4-4 et P4-3 faits (tests automatiques ; suite : 961 tests). Reste P4-1 (harmonisation, sans effet visible).
4. ~~**Hors périmètre**~~ — tous faits : C-4 (sécurité, trois affichages de noms de pages, garde-fou étendu), C-5 (règle ComicInfo.xml dans l'import en lot ; suite : 967 tests), C-6 (code mort supprimé), C-9, C-10 et C-11. Seul P4-1 reste, laissé de côté par décision de l'utilisateur (harmonisation sans effet visible, risquée).

---

# Audit 8 — Fuites mémoire et cycle de vie des fenêtres (version 1.9.0)

- **Période** : octobre 2026. **Rapport initial** (avant toute correction) : aucune ligne de code n'a été modifiée ; les statuts ci-dessous sont ceux du constat initial et seront complétés après les corrections, sans réécrire les constatations.
- **Objet** : rechercher les fuites mémoire Python, les fenêtres et widgets Qt qui survivent à leur fermeture, les workers, timers, signaux et processus qui prolongent la vie d'objets devenus inutiles, et les ressources natives ou fichiers temporaires dont la libération n'est pas garantie. La fenêtre de la Bibliothèque, ouverte au démarrage et gardée pendant toute la session, est volontairement permanente : seule la croissance de ce qu'elle accumule est examinée. Le panneau 2, gardé caché entre deux splits (`MainWindow._finish_close_split`, pour éviter une invalidation shiboken en chaîne), est lui aussi permanent par choix. Distinct des audits 1 à 7, dont il reprend les constats voisins par renvoi.
- **Méthode** : analyse statique uniquement. Lecture des chemins de création, de stockage des références, de fermeture et de libération ; trois scans AST jetables (hors dépôt) : (1) chaque sous-classe de `QDialog`/`QWidget` de `modules/qt/` — `WA_DeleteOnClose`, `deleteLater`, connexion et déconnexion de `language_signal`, `closeEvent`, `finished` ; (2) chaque `QMenu` créé avec un parent puis `exec()`/`popup()` sans destruction ; (3) chaque fonction qui appelle `entries.ensure_image_loaded` sans libérer l'image décodée. Puis recherche des collections globales (listes, dictionnaires, ensembles au niveau module ou de classe) et de leurs points d'ajout et de retrait, des processus `multiprocessing`, des fichiers temporaires. **Aucune mesure à l'exécution** : `CLAUDE.md` interdit de lancer Qt sans accord de l'utilisateur ; les comportements Qt invoqués (une fenêtre fermée sans `WA_DeleteOnClose` n'est que masquée et reste enfant de son parent ; `done()`/`reject()` par Échap n'appelle pas `closeEvent` ; une connexion à une lambda n'est pas rompue par la destruction d'un objet qu'elle capture) sont ceux documentés par Qt et PySide6 ; les tailles citées sont calculées, pas mesurées.
- **Code de référence** : MosaicView 1.9.0 (dépôt au commit `d901137`), Python 3.11.9, PySide6.

## Executive summary

| Priorité | Constats | Certitude | Statut (rapport initial) |
|---|---|---|---|
| **P0** | 0 | — | — |
| **P1** | 1 | Confirmed (reproduit dans l'application) | Corrigé (tests automatiques ; mesure dans l'application) |
| **P2** | 1 | Confirmed par le code | Corrigé et validé dans l'application (test automatique) |
| **P3** | 5 | 3 Confirmed, 2 Very likely | Tous corrigés et validés dans l'application (P3-2 sauf les menus de la Bibliothèque, non vérifiés) |
| **P4** | 4 | 4 Confirmed | P4-1 à P4-3 corrigés ; P4-4 en partie (nouveaux garde-fous ; taille de l'historique non retenue) |
| **Constats ajoutés pendant les corrections** | 12 | C-2, C-4, C-5, C-6, C-9, C-12 confirmés par print ; C-11 par la trace de l'utilisateur ; les autres par le code | C-1 à C-9 et C-11 corrigés et validés ; C-10 : incident de méthode, réparé ; C-12 : défaut extérieur (API ComicVine), non corrigé |

**Constat principal** : dans `modules/qt/`, **50 classes de fenêtres** (sur 80 sous-classes de `QDialog`) ne sont jamais détruites : ni `WA_DeleteOnClose`, ni `deleteLater` sur elles-mêmes, et leur point d'entrée ne fait que `show()`. Fermer une de ces fenêtres la **masque** ; elle reste enfant Qt de son parent — panneau, fenêtre principale ou fenêtre de la Bibliothèque, qui vivent toute la session — avec tout ce qu'elle référence. Chaque ouverture en crée une nouvelle. Le plus souvent la rétention est modeste (textes, widgets), mais plusieurs de ces fenêtres gardent des images : la fenêtre de jointure (P1-1), la création d'icône, le GIF animé, le redimensionnement (P2-1), les fenêtres de macros, qui retiennent la visionneuse fermée (P3-1).

**Principales zones à risque** : jointure de pages répétée (assemblage des pages doubles d'une B.D. entière) ; outils ouverts depuis la mosaïque sur des pages en haute résolution (icône, GIF, redimensionnement, conversion) ; macros ; clics droits répétés dans la Bibliothèque ; glisser-déposer abandonné.

**Ce qui est solide** : l'historique (20 états au plus, `bytes` partagés par référence, vidé à la fermeture), la fermeture d'un fichier (`force_close_file` libère images décodées, `bytes`, vignettes, et arrête les opérations), la reconstruction de la mosaïque (`_teardown_scene_items`), la visionneuse (`WA_DeleteOnClose`, images libérées, signaux globaux débranchés), les processus PDF (chaque lancement apparié à un arrêt dans un `finally`), les règles QThread de `CLAUDE.md` (`dispose_qthread`, `park_qthread`), les fenêtres de base de `dialogs_qt.py` (toutes en `WA_DeleteOnClose`). Voir la section des zones examinées.

### Causes communes

| Cause | Constats |
|---|---|
| **« Fermer » pris pour « détruire »** : une fenêtre non modale fermée n'est que masquée, et son parent permanent la garde | P1-1, P2-1, P3-1, P3-4 ; même cause que l'Audit 4, P3-5 (`_ComicVineUrlDialog` gardée cachée comme enfant du panneau), corrigé alors pour cette seule fenêtre. Le commentaire de `_ComicVineDialog._on_close` parle encore de « la destruction de la fenêtre », qui n'a pas lieu |
| **Image décodée mise en cache sur la page (`entry["img"]`) sans responsable de sa libération** | P1-1, P2-1 (création d'icône) ; voisin de l'Audit 2, P2-4 (image périmée après Annuler) et de l'Audit 6, P3-3 (nombres non plafonnés) |
| **Lambda branchée sur un signal global, débranchée seulement par `finished`** | P3-3 ; piège déjà décrit dans `CLAUDE.md` (règle UI n° 2, « deleteLater() sans finished »), ici par la destruction du parent |
| **Nettoyage reporté à la fermeture de l'application** | P3-5, P4-2 |
| **Plusieurs façons de garder un worker en vie** | P4-1 ; prolonge l'Audit 4, P4-2 (« Six manières de garder un worker en vie », non traité définitivement) |

---

## P0 — Critique

Aucun. Aucune rétention trouvée ne menace l'intégrité des données : les fenêtres masquées ont toutes débranché leur traduction et ne modifient plus le document (leurs suites vérifient `doc_generation` ou n'ont plus de déclencheur).

---

## P1 — Élevée

### P1-1 · Jointure de pages : images décodées en pleine résolution laissées sur les pages, et retenues jusqu'à la fermeture de l'application quand les sources sont supprimées

- **Certitude** : Confirmed par le code (chaîne de références complète) ; ampleur calculée, non mesurée · après vérification : Confirmed (reproduit dans l'application) · **Gravité** : élevée dans l'usage visé par l'outil (jointure de toutes les pages doubles d'une B.D.) · **Statut** : Corrigé (tests automatiques ; mesure dans l'application : plus aucune fenêtre ni image retenue)
- **Code** : `merge_dialog_qt.py` → `open_merge_window`, `MergeDialog.__init__` (`self._source_entries`), `MiniMosaicCanvas.__init__` (`self._entries`) et `MiniMosaicCanvas._load_thumbs` (`self._thumbs`, chaque élément garde `"entry"`), `MergeDialog._update_preview`, `MergeDialog._finish_join` (`loaded = [ensure_image_loaded(...)]`), `MergeDialog._ask_delete_sources` (`state.images_data.pop(idx)`) ; `entries.ensure_image_loaded` ; `undo_redo._create_entries_snapshot_from`.
- **Cycle de vie observé** :
  1. `open_merge_window` crée un `MergeDialog(parent, …)` (parent : le panneau), sans `WA_DeleteOnClose` ; la fenêtre se ferme par `self.close()`, qui ne fait que la masquer. Elle reste enfant du panneau jusqu'à la fin de la session (`_close_comic_child_dialogs` ne fait que `close()`).
  2. `_load_thumbs`, `_update_preview` et `_finish_join` appellent `ensure_image_loaded(entry)`, qui **décode la page en pleine résolution et la garde dans `entry["img"]`** ; aucune de ces trois fonctions ne la libère (`free_image_memory` n'est jamais appelée dans le module, contrairement à la rotation, au redimensionnement, à la conversion, au redressage, au découpage).
  3. « Oui, supprimer les sources » : les pages sources sont retirées de `state.images_data`. L'historique ne les garde pas : un état copie chaque page dans un nouveau dictionnaire, sans `img` (`_NOT_IN_META`). La fenêtre masquée est alors **la seule à référencer ces dictionnaires** (`_source_entries`, `_canvas._entries`, `_canvas._thumbs`), avec leurs `bytes` et leur image décodée. `force_close_file` ne peut pas les libérer : elles ne sont plus dans le document.
  4. « Non, garder les sources » ou Annuler : les images décodées restent sur les pages du document jusqu'à la fermeture du fichier, ou jusqu'à la fermeture d'une visionneuse (qui libère toutes les images du document).
- **Scénario** : B.D. de 2 500 × 3 500 pixels en RVB (26 Mo par page décodée, plus les `bytes`) ; l'utilisateur joint 30 paires de demi-pages en supprimant les sources → environ 60 × 26 Mo ≈ 1,5 Go d'images décodées retenues, plus 30 fenêtres masquées avec leurs vignettes et leur aperçu. Fermer la B.D. n'en libère rien.
- **Comportement attendu** : la fenêtre fermée est détruite ; les images qu'elle a décodées pour son propre usage sont libérées (celles qui l'étaient déjà avant son ouverture, par une visionneuse ouverte, restent).
- **Incertitudes** : ampleur non mesurée ; une page dont `img` était déjà chargée avant l'ouverture de la fenêtre n'est pas concernée par le point 2.
- **Tests existants** : aucun sur la libération (`test_check_operation_end.py` couvre la fin d'opération de la jointure animée, pas la mémoire).
- **Tests manquants** : (a) garde AST : toute fonction de `merge_dialog_qt.py` qui appelle `ensure_image_loaded` libère ce qu'elle a chargé, ou le délègue à une fonction de fermeture ; (b) test sans Qt de la règle « une image chargée par la fenêtre est libérée à sa fermeture, une image déjà chargée est laissée » sur la fonction de libération extraite par AST ; (c) test manuel : trente jointures avec suppression des sources, mémoire du process (Gestionnaire des tâches) et nombre de fenêtres vivantes (`len(panel.findChildren(QDialog))`, à afficher par un print de diagnostic) avant et après.
- **Correction recommandée** : `WA_DeleteOnClose` sur `MergeDialog` (en vérifiant `_AnimatedJoinWorker`, déjà gardé par `_active_workers` et inscrit par `register_cancel_on_close`, `_preview_timer`, `SizeAdjustmentDialog` et `YesNoCancelDialog` qui lui sont liés — la question des sources est déjà parentée à `merge_parent`, pas à la fenêtre) ; noter à l'ouverture les pages dont `img` est vide et les libérer (`free_image_memory`) à la fermeture ; libérer de même les images chargées par `_finish_join` une fois la planche produite.
- **Interactions** : historique (pas de rétention par lui) ; visionneuse (libère tout le document à sa fermeture, ce qui masque le défaut au cas 4) ; fermeture du fichier ; renumérotation.
- **Vérification avant correction** (print de diagnostic temporaire dans `open_merge_window`, à chaque ouverture de la jointure : fenêtres `MergeDialog` vivantes, pages du document avec image décodée, pages retirées du document encore référencées par ces fenêtres ; essai de l'utilisateur, quatre jointures avec « Oui » puis fermeture de la B.D.) : fenêtres vivantes 0 → 1 → 2 → 3 → 4, aucune visible ; pages retirées gardées 0 → 2 → 4 → 6 → 8, avec 38 Mo d'images décodées et 5 Mo de bytes, **toujours là après la fermeture de la B.D.** (seules les deux pages de la dernière fenêtre, encore dans le document à la fermeture, avaient été libérées par `force_close_file`). Le diagnostic a montré un troisième mécanisme, absent du rapport initial : la page jointe elle-même gardait une image décodée sur le document (+1 page et environ 13 Mo par jointure), posée par `_finish_join` (`new_entry["img"] = merged_img`).
- **Correction appliquée** (`merge_dialog_qt.py`) :
  - `MergeDialog` en `WA_DeleteOnClose`. `_ask_delete_sources`, appelée après la fermeture (jointure fixe) ou à la fin du worker (jointure animée), ne lit que des attributs Python de la fenêtre (`_state`, `_source_entries`, `_doc_generation`, `_callbacks`), jamais l'objet Qt détruit : vérifié sur tout son corps.
  - Nouvelle fonction `_decoded_source(entry, cache)` : l'image décodée d'une page source est gardée dans le cache de la fenêtre (`MergeDialog._decoded`, partagé avec `MiniMosaicCanvas`), et `entry["img"]` est remis à `None` après le décodage par `ensure_image_loaded` (orientation EXIF et première image d'une animation inchangées). Une image déjà décodée sur la page (visionneuse ouverte) est reprise telle quelle, sans être touchée. Les vignettes, l'aperçu et la jointure passent tous par elle.
  - `MergeDialog._image_positions(positions)` : positions dont chaque page est remplacée par `{"img": image de la fenêtre}`, seule entrée donnée à `detect_merge_adjustment` et `merge_images_2d`, qui lisent `entry["img"]`. Une première version de la correction n'y faisait passer que `merge_images_2d` : `detect_merge_adjustment` (clic sur Joindre) recevait alors des pages sans image et levait `AttributeError` — relevé dans l'application par l'utilisateur, corrigé, et couvert par un garde-fou.
  - `MergeDialog._release_images`, sur `finished` (croix, Annuler, Échap, jointure lancée) : arrête le minuteur de l'aperçu et vide le cache. La fenêtre peut rester référencée côté Python jusqu'à la réponse à la question sur les sources : sans ce vidage, ses images le resteraient aussi.
  - La page jointe ne reçoit plus d'image décodée (`new_entry["img"]` retiré) : une retouche suivante la relit depuis ses bytes, tels qu'ils seront enregistrés. Rien n'en dépendait (vignette et `<Pages>` lisent les bytes).
  - `_connect_lang` débranche aussi la traduction à la destruction de la fenêtre (`destroyed`), et `_disconnect_lang` ne déconnecte qu'une fois : sinon, `SizeAdjustmentDialog`, fille de `MergeDialog`, détruite avec elle pendant que la question d'ajustement est affichée, restait branchée sur `language_signal` (cas de P3-3, que la destruction de `MergeDialog` aurait créé ici).
- **Tests** : `tests/test_merge_dialog_memory.py` (nouveau, 8 tests, fonctions extraites par AST, sans Qt) : image gardée par la fenêtre et jamais par la page, décodée une seule fois ; image déjà décodée sur la page reprise sans être mise en cache ; page illisible ; `WA_DeleteOnClose` et libération sur `finished` ; aucun autre décodage ni image posée sur une page dans le module ; les trois appels à `detect_merge_adjustment`/`merge_images_2d` reçoivent les images de la fenêtre ; vraie détection d'ajustement sur ces images, pages laissées vides ; déconnexion unique de la traduction. Suite complète : 1025 tests passés. **Dans l'application** (même print, quatre jointures puis fermeture et réouverture) : 0 fenêtre vivante, 0 page du document avec image décodée, 0 page retirée retenue à chaque ouverture. Sans régression (tests manuels de l'utilisateur) : jointure « Non » puis Annuler et Refaire ; rotation de la planche jointe (relue depuis ses bytes) ; fermeture de la jointure pendant la question d'ajustement de taille, puis changement de langue, sans erreur ; jointure de deux morceaux d'un GIF animé scindé (question sur les sources posée après la destruction de la fenêtre).

---

## P2 — Moyenne

### P2-1 · 50 classes de fenêtres non modales ne sont jamais détruites : chaque ouverture laisse une fenêtre masquée et tout ce qu'elle référence

- **Certitude** : Confirmed par le code (scan AST et lecture de chaque point d'entrée) ; mécanisme mesuré dans l'application sur la jointure (P1-1) · **Statut** : Corrigé et validé dans l'application (tests automatiques ; ouverture et fermeture de chaque fenêtre, croix et Échap, par l'utilisateur)
- **Mécanisme** : la classe ne pose pas `WA_DeleteOnClose`, n'appelle pas `deleteLater`, et sa fonction d'ouverture fait `dlg = Classe(parent, …); dlg.show()`. La fermeture (croix, bouton, `close()`, Échap → `reject()`) masque la fenêtre ; le parent Qt la garde. La traduction est bien débranchée (`finished` → `_on_close`) : aucun effet visible, seulement de la mémoire. `PanelWidget._close_comic_child_dialogs` parcourt aussi toutes ces fenêtres masquées à chaque fermeture de fichier (coût croissant, négligeable).
- **Fenêtres concernées** (classe → ce qu'elle garde ; parent) :

| Fenêtre | Retient | Gravité de la rétention |
|---|---|---|
| `ico_creator_qt.IcoCreatorDialog` | `_original_img` : copie RGBA **pleine résolution** de la page (4 octets par pixel, 35 Mo pour 2 500 × 3 500), plus `entry["img"]` décodée sur la page, jamais libérée ; piles d'annulation de la phase B (256 × 256) | forte, à chaque création d'icône |
| `animated_gif_dialog_qt.AnimatedGifDialog` | `_gif_images` : copies des pages (`e.copy()`) avec leurs `bytes`, images décodées et `_thumb_px` ; pour « Modifier le GIF animé », toutes les images extraites du GIF. `closeEvent` libère les images PIL et les pixmaps, mais pas les `bytes` ; une fermeture par Échap (`reject()`, sans `closeEvent`) ne libère rien | forte |
| `resize_dialog_qt.ResizeDialog`, `conversion_dialogs_qt._ConvertFormatDialog`, `_QualityDialog`, `_ConversionCompleteDialog` (voir aussi la note ¹) | `_selected_entries` (pages du document) : sans coût tant qu'elles y restent ; après leur suppression du document, leurs `bytes` restent retenus par la fenêtre masquée | moyenne |
| `comicvine_dialog_qt._ComicVineDialog` | résultats, couvertures téléchargées (pixmaps), `state` ; ouverte une fois par import isolé (l'import en lot réutilise la même fenêtre, mais la garde après le lot avec l'`AppState` du dernier fichier — couverture et ComicInfo.xml — et l'orchestrateur, capturé par `on_done`) | moyenne |
| `comicinfo_dialog_qt._ComicInfoDialog`, `nfo_dialog_qt._NfoDialog`, `comicvine_update_check_qt._UpdateDiffDialog`, `duplicate_detection_qt._DuplicatesWindow` | page éditée, `state` ; depuis la Bibliothèque (`LibraryWindow`, parent permanent), l'`AppState` virtuel de chaque comic édité | faible à moyenne |
| `scan_dialog_qt.ScanDialog`, `web_import_qt.WebImportDialog`, `batch_drop_dialog_qt.BatchDropDialog`, `macro_tool_qt` (4 fenêtres, voir P3-1), `text_tool_qt._ColorPickerDialog` (parent : la visionneuse, détruite avec elle) | widgets, rappels | faible |
| `user_guide_qt._HelpDialog`, `_ExportSuccessDialog`, `changelog_dialog_qt._ChangelogDialog` (tout le CHANGELOG mis en forme), `license_dialog_qt._LicenseDialog`, `_FullLicenseDialog` (texte complet d'une licence), `donation_dialog_qt._DonationDialog`, `distillat_dialog_qt._DistillatDialog`, `update_checker_qt._UpdateDialog`, `comicvine_apikey_dialog_qt._ApiKeyDialog` | arbre de widgets (le mode d'emploi en compte plusieurs centaines), textes | faible par ouverture |
| `batch_dialogs_qt` : `_ConfirmDialog`, `_ProgressDialog`, 6 fenêtres de résumé, `_ImgModeDialog`, `_RecompressConfirmDialog` ; `batch_metadata_dialog_qt` : `_MetadataConfirmDialog`, `_MetadataSummaryDialog`, `_CancelConfirmDialog` ; `deskew_qt._DeskewSummaryDialog` ; `pdf_loading_qt._MsgDialog`, `PdfSuccessDialog` (supprimée depuis : jamais ouverte, code mort) ; `pdf_unlock_qt._PdfUnlockedSuccessDialog` | trois fenêtres par lot, listes d'erreurs et de renommages | faible |
| `library_dialogs` : `NewDbDialog`, `RenameDbDialog`, `ConfirmDeleteDialog` | voir P3-4 | faible |

Aussi : `archive_loader._MessageDialog` (message d'erreur de chargement) et `icon_toolbar_qt._IconConfigDialog` (configuration de la colonne d'icônes, dont le `deleteLater` ne vise que les cellules de sa grille ; garde son cache de vignettes `_photo_cache`).

¹ `SplitDialog` n'est pas parmi les 50 : comme `OutlierDialog`, `ZipCompressionDialog`, `YesNoCancelDialog` et `SizeAdjustmentDialog`, il se détruit dans sa méthode `_finish` (boutons, croix). Aucune de ces cinq classes ne redéfinit `reject` : une fermeture par Échap la masque sans passer par `_finish`, donc sans destruction et sans émettre `result_signal` (l'appelant n'est pas prévenu). Lu dans le code, non reproduit.

- **Scénario** : session de retouche : 20 icônes créées, 10 GIF, 15 redimensionnements de sélections ensuite supprimées → plusieurs centaines de Mo retenus jusqu'à la fermeture de MosaicView ; ouverture répétée du mode d'emploi : quelques Mo à chaque fois.
- **Attendu** : une fenêtre fermée est détruite après le traitement des événements en attente ; ses workers éventuels survivent jusqu'à leur fin par les mécanismes existants (`park_qthread`, `_active_workers`).
- **Tests existants** : `test_check_no_modal.py`, `test_check_dialog_show_nonmodal.py` (affichage, pas la destruction).
- **Tests manquants** : garde AST — toute sous-classe de `QDialog` de `modules/qt/` pose `WA_DeleteOnClose` (ou appelle `deleteLater` sur **tous** ses chemins de fermeture, `reject` compris), sauf une liste d'exceptions justifiées ; test manuel : ouvrir et fermer dix fois chaque fenêtre lourde, compter les fenêtres vivantes.
- **Correction recommandée** : `WA_DeleteOnClose` classe par classe (une destruction différée laisse lisibles, dans le slot de `finished`, les attributs comme `dlg.confirmed`) ; vérifier pour chacune qu'aucun code ne la réutilise après fermeture (`_BatchMetadataOrchestrator._current_dlg`, lu jusqu'à la fin du lot, à remettre à `None` à la fermeture), que ses workers sont parqués à la fermeture (déjà fait pour `_ComicVineDialog`, à vérifier pour `ScanDialog` et `WebImportDialog`), et corriger en même temps P3-3, que cette correction rendrait plus fréquent. Libérer les images décodées par la création d'icône à sa fermeture.
- **Interactions** : `PanelWidget._close_comic_child_dialogs` (ferme les fenêtres du comic : avec la destruction, elles disparaîtront au lieu d'être masquées) ; Bibliothèque ; import de métadonnées en lot ; macros.
- **Correction appliquée** (toutes les fenêtres d'une traite, à la demande de l'utilisateur ; aucun print par fenêtre, le mécanisme ayant été mesuré sur la jointure) :
  - `setAttribute(Qt.WA_DeleteOnClose)` dans les 50 classes, dans `_ImgSummaryDialog` (manquée par le scan du rapport initial : son `deleteLater` ne vise qu'un libellé) et dans les cinq fenêtres à `_finish` de la note ¹, ainsi que dans `ExtensionCorrectionDialog`, `DpiDialog`, `PdfUnlockDialog` et `_FirstPageDialog` (même défaut que ces cinq, trouvé en corrigeant) : les 80 sous-classes de `QDialog` sont détruites à leur fermeture. Pose de l'attribut appliquée par script (exception n° 2 de `CLAUDE.md` : 33 fichiers sauvegardés, essai à blanc, comparaison) ; voir C-10 pour l'incident de fins de ligne de ces scripts.
  - Avant la pose, recensement des références gardées à ces fenêtres : `_duplicates_window` (testée par `isValid`), `_zip_compression_dialog` (`RuntimeError` rattrapée), `_donation_dlg`/`_distillat_dlg` (jamais réutilisées), `_help_windows` (retirée sur `finished`), `_macro_record_dialog` (remise à `None` par l'annulation et la fin de l'enregistrement) : sans risque. `_BatchMetadataOrchestrator._current_dlg` : remise à `None` sur `destroyed` (C-7). Aucun worker n'a une de ces fenêtres pour parent Qt ; un seul n'était référencé que par elle : `ScanDialog` (C-8). Les suites appelées après fermeture (`_ConvertFormatDialog._on_ok`, `_MacroReadDialog` après `close()` et `processEvents()`, `_UpdateDiffDialog._on_update_clicked`) ne lisent que des attributs Python ou un `parent()` encore vivant (destruction différée jusqu'au retour dans la boucle d'événements).
  - Création d'icône : l'image décodée pour la fenêtre est retirée de la page si la page ne l'avait pas avant (`IcoCreatorDialog.__init__`, `already_decoded`) ; la fenêtre travaille sur sa copie RGBA.
  - Bibliothèque : voir P3-4.
- **Tests** : `tests/test_check_dialogs_destroyed.py` (nouveau, 8 tests, scan AST de `modules/qt/`) : toute sous-classe de `QDialog` pose `WA_DeleteOnClose` ; toute fenêtre qui redéfinit `closeEvent` redéfinit `reject` (exceptions nommées : `ImageViewer`, dont Échap passe par son raccourci `_on_escape`, et `_ErrorLogDialog`, dont `finished` fait le même nettoyage) ; un `reject` n'appelle pas `close()` si `closeEvent` appelle `QDialog.closeEvent` ; traduction débranchée à la destruction (P3-3) ; helpers `_connect_lang` ; déconnexion silencieuse. Suite complète : 1047 tests passés. **Dans l'application** : chaque fenêtre ouverte puis fermée par la croix et par Échap, numérisation (fermeture pendant la liste des scanners, puis vrai scan), PDF, lots, import de métadonnées en lot, Bibliothèque, macros, création d'icône, GIF animé, redimensionnement, conversion, ComicVine, mode d'emploi rouvert : sans erreur, sans plantage. Quatre défauts relevés pendant ce test, corrigés : C-2, C-5, C-6, C-4.

---

## P3 — Faible

| # | Constat | Certitude | Code | Correction recommandée |
|---|---|---|---|---|
| **P3-1** | **Les fenêtres de macros retiennent la visionneuse fermée.** `_MacroRecordDialog`, `_MacroReadDialog`, `_MacroNameDialog`, `_MacroReportDialog` (parent : le panneau, jamais détruites, P2-1) gardent `self._viewer`. La visionneuse a `WA_DeleteOnClose` : son objet C++ est détruit, mais l'objet Python reste vivant avec tous ses attributs — `_PageWorkStore` (images collées, image de travail de la transparence, blocs de texte, formes), `_sharpness_preview_img`, `callbacks`, `state`. La lecture depuis la mosaïque (`viewer_factory`) garde la dernière visionneuse temporaire. | Very likely (chaîne de références confirmée ; contenu variable) | `macro_tool_qt.py` → `_MacroRecordDialog.__init__`, `_MacroReadDialog.__init__` (`viewer.destroyed.connect(self.close)` ferme la fenêtre, sans la détruire) ; `ImageViewer.closeEvent` | Destruction des fenêtres (P2-1) ; et `self._viewer = None` sur `viewer.destroyed` |
| **P3-2** | **Menus contextuels jamais détruits.** Créés avec un parent, affichés par `exec()`, puis abandonnés : le parent les garde, avec leurs actions et les lambdas qu'elles capturent (texte sélectionné, ligne, chemin). Un menu par clic droit. Parents permanents : `LibraryWindow._on_context_menu`, `_on_header_context_menu`, `_meta_label_context_menu`, `_action_recent_dbs` ; `tabs_qt.TabBar.contextMenuEvent` ; `sorting_qt.show_sort_menu_qt` ; `icon_toolbar_qt` (`_show_mail_context_menu`). Les sept fonctions `utils.setup_*_context_menu` (champs de saisie, libellés, navigateurs de texte), utilisées entre autres par la Bibliothèque. Le modèle correct existe : `context_menus_qt.py` fait `menu.deleteLater()` après `exec()`. | Confirmed | ci-contre ; `image_viewer_qt.ImageViewer._show_context_menu` et `nfo_dialog_qt._NfoDialog._show_text_menu` aussi, sans conséquence durable (parent détruit avec la fenêtre, une fois P2-1 corrigé) | `menu.deleteLater()` après `exec()` ; garde AST sur le motif `QMenu(parent)` + `exec` sans `deleteLater` |
| **P3-3** | **Traduction branchée sur une fenêtre détruite avec son parent.** Les fenêtres branchent une lambda sur `language_signal.changed` (objet global) et la débranchent dans le slot de `finished`. Si le parent est détruit pendant que la fenêtre est ouverte, la fenêtre est détruite **sans** `finished` : la lambda reste branchée, garde l'objet Python, et chaque changement de langue lève `RuntimeError: Internal C++ object already deleted` (pile envoyée au journal des erreurs par `sys.excepthook`). Cas actuel : `_ColorPickerDialog` (parent : la visionneuse) ouvert quand la visionneuse se ferme ; `ConfirmYNDialog(self, …)` ouvert par la visionneuse. Cas futurs : une fois P2-1 corrigé, `MsgDialog(dlg, …)` posé sur `_ComicInfoDialog` ou `AnimatedGifDialog` (fenêtre illisible, extraction partielle) puis fermeture de la fenêtre parente. | Very likely (comportement documenté de PySide6 ; non reproduit) | `dialogs_qt` (6 classes), helpers `_connect_lang` de 9 modules, `text_tool_qt._ColorPickerDialog` | Débrancher aussi sur `destroyed`, ou brancher une méthode liée d'un `QObject` (PySide6 rompt alors la connexion à la destruction du receveur) ; à traiter avec P2-1 |
| **P3-4** | **Bibliothèque (fenêtre permanente) : accumulation de fenêtres et de bases fermées.** `NewDbDialog`, `RenameDbDialog`, `ConfirmDeleteDialog` restent enfants de `LibraryWindow` après fermeture (P2-1) ; les lambdas `accepted` de `RenameDbDialog` et `ConfirmDeleteDialog` capturent l'objet `LibraryDb` de la base de l'époque, retenu après le changement de base (connexion SQLite fermée, objet seul). `_db_dialogs` garde les fenêtres fermées jusqu'au changement de base suivant. S'y ajoutent les éditeurs ComicInfo ouverts depuis la Bibliothèque (P2-1) et ses menus contextuels (P3-2). Les scans, rafraîchissements et recherches, eux, libèrent leurs données (`setRowCount(0)`, `_rows`/`_main_rows` réaffectés, `_FieldRow` et sous-champs détruits par `deleteLater`, aperçu précédent parqué et ignoré par `sender()`). | Confirmed | `library_window.py` → `_action_new_db`, `_action_rename_db`, `_action_delete_db`, `_close_db_dialogs` | Destruction des fenêtres (P2-1) ; retrait de `_db_dialogs` à la fermeture de chacune |
| **P3-5** | **Glisser-déposer : copie des pages laissée dans les temporaires.** À chaque début de glisser, `MosaicCanvas._start_drag` écrit toutes les pages sélectionnées dans `%TEMP%\MosaicViewTemp\drag_xxxxxxxx` (nécessaire pour un dépôt dans l'Explorateur). Le dossier n'est supprimé qu'après un dépôt interne ou vers l'autre panneau (`_drop_was_internal`). Un glisser abandonné (Échap, dépôt sur une cible qui refuse) laisse la copie jusqu'à la fermeture de MosaicView (`cleanup_all_temp_files` dans `MainWindow.closeEvent`) ; le commentaire dit « nettoyé au prochain démarrage », ce que le démarrage ne fait pas (seuls `_MEI*` et les anciens dossiers du presse-papiers y sont nettoyés). Après un plantage, la copie reste jusqu'à la fermeture normale suivante. | Confirmed | `mosaic_canvas.MosaicCanvas._start_drag` ; `temp_files.cleanup_all_temp_files` | Supprimer aussi le dossier quand `drag.exec()` rend `IgnoreAction` ; le dépôt externe accepté doit garder le sien (la cible lit après) |

**Corrections** :

| # | Statut | Correction | Tests |
|---|---|---|---|
| **P3-1** | Corrigé (avec P2-1), validé dans l'application (enregistrement, lecture depuis la visionneuse et depuis la mosaïque, rapport) | Les quatre fenêtres de macros sont détruites à leur fermeture : leur référence à la visionneuse disparaît avec elles. `_MacroReadDialog` reste fermée par `viewer.destroyed`, qui la détruit désormais. Pas de `self._viewer = None` ajouté : inutile une fois la fenêtre détruite. | `test_check_dialogs_destroyed.py` |
| **P3-2** | Corrigé (test automatique ; validé dans l'application sur les onglets et les autres menus ; menus de la Bibliothèque non vérifiés, ComicVine ne répondant pas pendant le test) | `menu.deleteLater()` après `exec()`, après la lecture de l'action choisie, aux 16 endroits relevés : `icon_toolbar_qt` (menu du mail), `image_viewer_qt.ImageViewer._show_context_menu`, quatre menus de `LibraryWindow`, `nfo_dialog_qt._NfoDialog._show_text_menu`, `sorting_qt.show_sort_menu_qt`, `tabs_qt.TabBar.contextMenuEvent`, les sept `utils.setup_*_context_menu`. Un nouveau scan ne trouve plus aucun menu affiché sans destruction. | `tests/test_check_context_menus_deleted.py` (nouveau, 2 tests : tout `QMenu` créé avec un parent et affiché par `exec`/`popup` est détruit dans la même fonction ; le scan détecte un menu abandonné) |
| **P3-3** | Corrigé (avec P2-1), validé dans l'application (changement de langue après la fermeture de la jointure pendant sa question d'ajustement, et après diverses fermetures : aucune erreur) | `language_signal.disconnect_on_destroy(widget, handler)` (nouveau, `language_signal.py`) : débranche `handler` à la destruction de `widget`, en silence s'il l'est déjà (`_disconnect_quietly` neutralise le `RuntimeWarning` de PySide6). Branché dans les 12 helpers `_connect_lang` et dans les 50 fenêtres qui branchent la traduction directement (dont les 6 fenêtres de base de `dialogs_qt.py`, la visionneuse et `_BookmarkPopup`) ; `merge_dialog_qt._connect_lang` a sa variante (P1-1). Insertion par script (exception n° 2 de `CLAUDE.md`). | `test_check_dialogs_destroyed.py` (toute fenêtre qui branche la traduction la débranche à sa destruction ; helpers ; déconnexion silencieuse) |
| **P3-4** | Corrigé, validé dans l'application (création, renommage, suppression d'une base) | Les trois fenêtres de `library_dialogs.py` détruites à leur fermeture (P2-1) ; `LibraryWindow._track_db_dialog` inscrit une confirmation dans `_db_dialogs` et l'en retire sur `finished`. | `test_check_dialogs_destroyed.py` ; manuel |
| **P3-5** | Corrigé et validé dans l'application (glisser annulé par Échap : plus de dossier `drag_*` laissé) | `MosaicCanvas._start_drag` supprime aussi le dossier `drag_*` quand `drag.exec()` rend `Qt.IgnoreAction` (glisser abandonné, cible qui refuse) ; un dépôt externe accepté garde le sien. Le commentaire faux (« nettoyé au prochain démarrage ») est corrigé : le nettoyage a lieu à la fermeture. | `tests/test_drag_temp_cleanup.py` (nouveau, 1 test sur le code de `_start_drag`, qui exige Qt) |

---

## P4 — Amélioration

| # | Constat |
|---|---|
| **P4-1** | `_ComicVineDialog._dying_workers` (attribut de classe) n'est purgé qu'au parcage suivant : les derniers workers parqués, terminés, restent référencés avec leurs données (image téléchargée) jusqu'à la prochaine utilisation de ComicVine. `park_qthread` (`utils.py`), purgé par un minuteur, n'a pas ce défaut. Prolonge l'Audit 4, P4-2. |
| **P4-2** | Les journaux des lots (`Log_*.txt` de `%TEMP%\MosaicViewTemp`) ne sont jamais supprimés automatiquement : `cleanup_all_temp_files(keep_logs=True)` à la fermeture les garde volontairement (le résumé d'un lot donne leur chemin), et seul le bouton du mode d'emploi les efface. Un fichier par lot, accumulés sans limite d'âge. |
| **P4-3** | `state.active_dialogs`, liste globale déclarée dans `state.py`, n'est utilisée nulle part (code mort). |
| **P4-4** | Observabilité : aucun test ni garde-fou sur la destruction des fenêtres, la libération des images décodées ou la fermeture des menus ; l'historique est borné en nombre d'états (`MAX_HISTORY = 20`), pas en octets — 20 redimensionnements de toutes les pages gardent 20 versions de la B.D. (voulu, mais sans indication pour l'utilisateur ni mesure). |

**Statut** :
- **P4-1** — Corrigé (tests automatiques de la suite ; non vérifié dans l'application, ComicVine ne répondant pas pendant le test) : `_ComicVineDialog._dying_workers` supprimé ; `_park_running_worker` confie un worker encore actif à `park_qthread` (`utils.py`), qui le libère dès la fin réelle de son thread (minuteur), et `_BatchMetadataOrchestrator._rescue_dlg_workers` n'a plus à sauter un worker déjà parqué (`park_qthread` n'en garde qu'une référence). Une des « six manières de garder un worker en vie » de l'Audit 4, P4-2, disparaît.
- **P4-2** — Corrigé : `temp_files.cleanup_all_temp_files(keep_logs=True)` (fermeture de l'application) supprime les journaux `Log_*.txt` de plus de `LOG_MAX_AGE_DAYS` jours (30, d'après la date de modification ; âge illisible : journal gardé). Test : `tests/test_temp_files_logs.py` (`test_closing_removes_logs_older_than_the_limit`).
- **P4-3** — Corrigé : vérification complète avant suppression — aucune mention ailleurs que sa définition (tous les fichiers du dépôt), aucun accès indirect (`import *`, `__all__`, `getattr` à nom variable, `vars()`/`globals()`/`__dict__`, nom construit), jamais lue d'après l'AST de `state.py`, et déjà inutilisée dans le commit initial. La ligne et son commentaire sont retirés de `state.py`. Sans effet constaté : suite complète passée (1051 tests, dont `test_check_internal_imports.py`), parcours ordinaire de l'application sans erreur.
- **P4-4** — En partie : destruction des fenêtres, libération des images de la jointure et destruction des menus ont désormais leurs garde-fous (`test_check_dialogs_destroyed.py`, `test_merge_dialog_memory.py`, `test_check_context_menus_deleted.py`) ; rien pour la taille de l'historique. **Taille de l'historique : non retenu (choix de l'utilisateur).** Un budget de mémoire (oubli des plus anciens états au-delà d'une taille) a été proposé puis écarté : il ferait perdre des annulations sans prévenir, risque jugé plus grave que la mémoire consommée. L'historique garde ses 20 états, quelle que soit leur taille.

---

## Constats ajoutés pendant les corrections

| # | Constat | Statut |
|---|---|---|
| **C-1** | **Échap ferme sans répondre.** `QDialog.reject` (Échap) masque la fenêtre sans passer par `closeEvent`. Toute fenêtre dont la réponse, la libération ou le nettoyage sont dans `closeEvent` ne les fait pas sur Échap : l'appelant n'est jamais prévenu. Concerne les cinq fenêtres de la note ¹ de P2-1, `ExtensionCorrectionDialog`, `DpiDialog`, `PdfUnlockDialog`, `_FirstPageDialog`, `_ProgressDialog` (masquée en plein lot, puis détruite sous `WA_DeleteOnClose` pendant que le thread du lot la met à jour), puis, relevées pendant les tests : `ConfirmDialog`, `QuestionYNCDialog`, `ConfirmYNDialog`, `DuplicateFilenameDialog`, `ExistingFilesDialog`, et les fenêtres de C-2 et C-3. Pour `DpiDialog`, le chargement du PDF restait en suspens avec son process pré-ouvert (établi par le code). | Corrigé : `reject` redéfini partout. `self.close()` quand `closeEvent` n'appelle pas `QDialog.closeEvent` ; sinon le travail de `closeEvent` puis `super().reject()` (`AnimatedGifDialog`, `_BookmarkPopup` par `_forget_in_parent`, C-2, C-3) — `QDialog.closeEvent` rappelle `reject`, un `close()` y ferait refuser la fermeture. Garde-fou `test_check_dialogs_destroyed.py`. Validé dans l'application (croix et Échap sur chaque fenêtre). |
| **C-2** | **Conversion : Échap sur la fenêtre de fin laisse la B.D. verrouillée.** `_ConversionCompleteDialog` envoie sa réponse dans `closeEvent` (croix) mais pas par Échap : `_after_complete` n'est jamais appelé, la conversion ne se termine jamais (`end_operation`), toutes les commandes qui modifient ou enregistrent la B.D. restent sans effet jusqu'à sa fermeture. Défaut antérieur à l'audit. Signalé par l'utilisateur ; confirmé par print (`finished` reçu, aucune réponse envoyée). | Corrigé : `reject` → `_fire_done()` puis `super().reject()` (réponse « tout garder », comme la croix). Validé dans l'application. |
| **C-3** | **Enregistrement : même défaut sur `SaveSuccessDialog`** (question « supprimer l'original ? » après « Enregistrer sous » ou une conversion en CBZ) : par Échap, la suite de l'enregistrement (`_after_save_as`, `_after_cbz_converted`, `_done`) n'est jamais appelée. Même mécanisme que C-2, établi par le code. | Corrigé comme C-2 (réponse « non »). Validé dans l'application. |
| **C-4** | **GIF animé : la fenêtre ferme l'image d'une page du document.** `AnimatedGifDialog` copie les pages superficiellement ; une page déjà décodée (visionneuse ouverte) partage son objet PIL avec sa copie, que `_update_metadata` et `_free_gif_images` ferment : la visionneuse lève ensuite `ValueError: Operation on closed image`. Confirmé par print et par la trace de l'utilisateur. | Corrigé : une copie qui a des `bytes` reçoit `img = None` et décode la sienne ; les images extraites d'un GIF à modifier (sans `bytes`) gardent la leur. Validé dans l'application. |
| **C-5** | **Titre de la fenêtre après l'annulation d'un PDF** : il garde le nom du PDF. Les sorties en échec ou en annulation de `PdfLoader` (`_after_failed_load`) remettent `current_file` à `None` sans rafraîchir le titre. Signalé par l'utilisateur, confirmé par print. Défaut antérieur. | Corrigé : `_after_failed_load` rappelle `_refresh_title` du panneau. Validé dans l'application. |
| **C-6** | **Bibliothèque : l'aperçu ne suit pas l'édition d'un ComicInfo.xml.** `_on_edit_done` met à jour le tableau mais ne relance pas l'aperçu, lu seulement au changement de sélection ; et hors filtre, `_rows` (lu par l'aperçu) peut être une copie de `_main_rows` (après une suppression) que l'édition ne met pas à jour. Signalé par l'utilisateur, confirmé par print. Défaut antérieur. | Corrigé : `_rows` mis à jour dès que ce n'est pas `_main_rows`, puis `_on_selection_changed` si le comic édité est le seul sélectionné. Validé dans l'application. |
| **C-7** | **Import de métadonnées en lot : référence à la fenêtre ComicVine détruite.** Avec `WA_DeleteOnClose`, `_current_dlg` désigne un objet détruit après la fermeture ; une progression d'écriture arrivée pendant une annulation en attente (`_cancelling`) l'utiliserait. Trouvé en corrigeant P2-1. | Corrigé : `_current_dlg` remis à `None` sur `destroyed`. |
| **C-8** | **Numérisation : workers WIA détruits avec la fenêtre.** `ScanDialog` est la seule à garder des workers (`_list_worker`, `_caps_worker`, appels COM non interruptibles) que rien d'autre ne référence : détruite à sa fermeture, elle emporterait leur dernière référence (« QThread: Destroyed while thread is still running ») ; son délai d'attente des capacités (`QTimer.singleShot`) viserait la fenêtre détruite. Trouvé en corrigeant P2-1. | Corrigé : `_on_close` (renommée depuis `_on_close_no_scan`) débranche leurs signaux, les confie à `park_qthread` et pose `_closed`, testé par `_on_caps_timeout`. Validé dans l'application (fermeture pendant la liste des scanners, puis scan). |
| **C-9** | **Hors périmètre — recherche ComicVine par nom de fichier.** L'utilisateur, en testant l'import en lot, a signalé une série proposée sans rapport avec le fichier. Deux causes, confirmées par print sur les vraies listes renvoyées par ComicVine : la sélection automatique compare les séries au terme entier, titre de l'épisode compris ; l'import en lot ne nettoyait pas le nom de fichier (à partir du 2ᵉ fichier). Le prétendu blocage de l'import en lot n'était qu'une réponse lente de ComicVine (27 s). | Corrigé : `series_part_of_terms` (partie du terme avant le numéro d'épisode), meilleur des deux scores dans `_Page1Series.populate_series` ; nettoyage du nom de fichier dans `_BatchMetadataOrchestrator._update_dialog`. Test `tests/test_comicvine_series_part.py` (14 tests). Validé dans l'application. Reste : `_clean_filename_for_search` prend pour un préfixe de numérotation un nombre qui commence le nom d'une série — non traité, faute d'exemples de noms de fichiers réels. **Ensuite traité** sur trois bases de test de l'utilisateur (772 fichiers, dont 699 avec une série enregistrée, lues en lecture seule ; nettoyage du code extrait par AST appliqué à chaque nom et comparé à la série enregistrée) : le préfixe actuel (`^\d+[\s_\-]+`) retirait une année ou un nombre du nom de la série ; et la règle de date (`AAAA-MM-JJ` avec `-` ou espace seulement) en laissait un morceau en tête pour les autres formes (`_`, `.`, jour-mois-année, année-mois). Correction : `_LEADING_DATE` (toutes formes de date en tête, année 1900-2099, mois 01-12, jour 01-31, année-mois jamais suivie d'un autre nombre, parenthèses ou crochets) et `_NAMING_PREFIX` (nombre qui commence par un zéro ou compte au moins 5 chiffres), règles de module communes à `_clean_filename_for_search`, `_cache_key_for_terms` et `_guess_issue_number`, qui en avaient chacune leur copie ; `series_part_of_terms` accepte une lettre après le numéro d'épisode. Mesure sur les 699 fichiers : partie « série » égale à la série enregistrée pour 651 avant, 655 après ; les écarts restants sont des différences de nommage entre les fichiers et ComicVine, que la ressemblance de la sélection automatique rattrape en partie. Un seul score recule (une année gardée en tête du nom, 0,83 → 0,75, la série restant la meilleure). Test : `test_comicvine_series_part.py` porté à 42 cas (toutes formes de date, préfixe, nombres gardés, fausses dates, lettre après le numéro). |
| **C-10** | **Incident de méthode : fins de ligne converties par les scripts de modification en masse.** Les scripts (exception n° 2 de `CLAUDE.md`) lisaient les fichiers avec conversion des fins de ligne et les réécrivaient en LF : 21 fichiers en CRLF convertis. La comparaison avec la sauvegarde passait par `git diff` avec `core.autocrlf`, qui masquait l'écart ; une retouche de script en échec a aussi laissé s'exécuter l'ancienne version, chaînée dans la même commande. | Réparé : fichiers recopiés depuis la sauvegarde ou remis en CRLF, puis chaque fichier comparé à sa sauvegarde octet par octet (`git -c core.autocrlf=false diff --no-index`) et ses fins de ligne vérifiées homogènes. Scripts corrigés (lecture sans conversion, fin de ligne de la ligne voisine), lancés en commandes séparées (essai à blanc, puis écriture). |
| **C-11** | **Régression introduite par la correction de P4-1.** `park_qthread` détruit un worker à sa fin (`dispose_qthread`), alors que `_dying_workers` se contentait de l'oublier. `_park_running_worker` ne remet pas toujours l'attribut de la fenêtre à `None` : l'attribut désigne alors un objet détruit, et le parcage suivant — celui de `_on_close` à la fermeture de la fenêtre ComicVine — levait `RuntimeError: Internal C++ object (_ImageWorker) already deleted` sur `isRunning()`, sans parquer les workers suivants de la liste. Relevé par l'utilisateur dans la console. | Corrigé : `_park_running_worker` commence par `shiboken6.isValid(worker)` et ne fait rien d'un objet détruit (il a forcément fini). Test `tests/test_comicvine_park_worker.py` (garde placée avant la déconnexion des signaux et avant `isRunning()`). Validé dans l'application (changements de série répétés pendant le chargement, puis fermeture : aucune erreur). Suite complète : 1079 tests passés. |
| **C-12** | **Colonne « Numéros » de la recherche ComicVine à 0 pour toutes les séries** (signalé par l'utilisateur). Print de diagnostic dans `comicvine_scraper.search_series` : ComicVine renvoie lui-même `count_of_issues = 0` pour chaque série, le champ étant bien présent dans la réponse. MosaicView affiche fidèlement la valeur reçue ; ni `search_series` ni l'affichage de la colonne n'ont changé. | Non corrigé : défaut extérieur (API ComicVine), print retiré. **Requêtes de vérification** faites ensuite hors de l'application (scripts jetables appelant `search_series` et `get_series_summary` du dépôt, clé lue en lecture seule) : pour une même recherche, la recherche renvoie 0 pour chaque série, la fiche de chaque série (`/volume/4050-id/`) le bon nombre ; la liste des séries (`/volumes/`) aussi, y compris filtrée par identifiants (`filter=id:a|b|c…`) : les nombres des 100 séries d'une page en une seule requête (100 sur 100, environ 3 s avec le délai de 2 s). Seul le point d'accès de recherche est en défaut. Aucun signalement public trouvé (forum développeurs, GitHub). Décision reportée par l'utilisateur, notée dans ses idées à implémenter. Contrainte : 200 requêtes par heure et par ressource ; `volumes` sert déjà au chargement des épisodes et à la vérification des mises à jour, une requête de plus par page de résultats risque la limite en import en lot. Options : case vide au lieu de 0 ; nombres demandés seulement hors lot ; toujours demandés ; attendre une correction de ComicVine. |

---

## Zones examinées sans problème trouvé

- **Historique** (`undo_redo.py`) : 20 états au plus ; `bytes` partagés par référence, images décodées et caches exclus des copies (`_NOT_IN_META`) ; historique vidé par `reset_history` à la fermeture du fichier.
- **Fermeture d'un fichier** (`file_close_qt.force_close_file`) : arrêt des opérations (`cancel_operations_on_close`), `doc_generation` incrémenté, images décodées fermées, `bytes`, `img_id` et vignettes mis à `None` sur chaque page, état vidé.
- **Mosaïque** : `MosaicCanvas._teardown_scene_items` détruit chaque élément avant la reconstruction ; cache de vignettes rangé sur les pages (`qt_pixmap_large`), vidé avec elles ou par `invalidate_pixmap_cache`.
- **Visionneuse** : `WA_DeleteOnClose` ; à la fermeture, minuteurs arrêtés, surveillance du presse-papiers et traduction débranchées, images du document libérées, retrait de `image_viewer_refs` ; panneaux d'outils enfants de la visionneuse, détruits avec elle. Seule réserve : P3-1.
- **Fenêtres de base** (`MsgDialog`, `ConfirmDialog`, `ErrorDialog`, `InfoDialog`, `QuestionYNCDialog`, `ConfirmYNDialog`) et fenêtres de `file_close_qt`, `file_operations_qt`, `_BookmarkPopup`, `_ErrorLogDialog`, `_ComicVineUrlDialog` : `WA_DeleteOnClose`.
- **Workers QThread** : `dispose_qthread` et `park_qthread` (purge par minuteur) ; `_active_workers` de la rotation, du redressage et de la jointure animée, `_running_workers`, `_running_unlock_workers`, `_active_orchestrators`, `_pending_confirmations` : chaque ajout a son retrait dans le slot de fin. Aperçu de la Bibliothèque : worker précédent parqué, résultat périmé écarté par `sender()`.
- **Lots** : `_active_batches` retiré dans chaque fin de lot ; `_batch_threads` et `_batch_thread_parents` purgés au lot suivant (un thread terminé ne garde plus sa fonction).
- **Processus PDF** : chaque `_spawn_pdf_process` a son `_kill_pdf_process` dans un `finally` (lot PDF, import de métadonnées) ou à la fin et à l'annulation du worker ; `_active_processes` vidé ; `PdfProbe.shutdown` à la fermeture d'une base, à la fin de l'import en lot et pour chaque déverrouillage ; `shutdown_pdf_probes` à la fermeture de l'application ; extrémité d'écriture du canal fermée dans le process principal (`PdfProbe`) ou libérée avec les arguments du process (`_spawn_pdf_process`, Python 3.11 les supprime après `start()`) ; `multiprocessing` récupère les process terminés au lancement suivant.
- **Ouverture avec l'application par défaut** : un thread de surveillance par fichier, arrêté au bout d'une heure, à la fermeture du document (`doc_generation`) ou à la réouverture du même fichier.
- **Infobulles** (`OverlayTooltip`) : une par widget hôte ; `TabBar._rebuild` retire le bouton détruit du suivi (`untrack`).
- **Panneau 2** : gardé caché entre deux splits, volontairement ; ses fenêtres et opérations sont fermées par `_stop_panel2_activities`.
- **Journal des erreurs** : rotation (15 jours, 5 Mo).

**Fausses pistes écartées** : `metadata_signal.py` et `minimap_widget_qt.py` (connexions entre objets permanents) ; lots qui gardent leur fenêtre de progression (masquée seulement, P2-1, sans thread ni signal actif) ; `_spawn_pdf_process`, qui ne ferme pas `out_send` (libéré avec les arguments du process).

**Limites** : aucune mesure à l'exécution ; mémoire native (Qt, Pillow, MuPDF) non mesurée ; les parents ont été déduits des points d'appel ; chemins rares de fermeture (destruction du parent pendant une opération) non reproduits.

---

## Inventaire des fenêtres et widgets importants

| Fenêtre / widget | Création | Propriétaire | Fermeture / destruction |
|---|---|---|---|
| Fenêtre principale, panneau 1 | au démarrage | application | fin de session |
| Panneau 2 (`PanelWidget`) | premier split | fenêtre principale | caché, réutilisé (voulu) |
| Bibliothèque (`LibraryWindow`) | au démarrage | application | fin de session (voulu) ; base fermée par `LibraryDb.close` |
| Visionneuse (`ImageViewer`) et ses 18 panneaux d'outils | à chaque ouverture | panneau ; panneaux : la visionneuse | `WA_DeleteOnClose` |
| Fenêtres de base de `dialogs_qt`, de `file_close_qt`, de `file_operations_qt` | à la demande | panneau ou fenêtre appelante | `WA_DeleteOnClose` |
| `ExtensionCorrectionDialog`, `DpiDialog`, `PdfUnlockDialog`, `_FirstPageDialog`, `YesNoCancelDialog`, `SizeAdjustmentDialog`, `SplitDialog`, `OutlierDialog`, `ZipCompressionDialog` | à la demande | panneau / fenêtre appelante | `deleteLater` dans leur méthode de fin (pas par Échap pour les cinq dernières, note ¹ de P2-1) |
| Les 50 fenêtres de P2-1 | à chaque ouverture, jamais réutilisées | panneau, fenêtre principale ou Bibliothèque | **masquées seulement** |
| `_ComicVineDialog` de l'import en lot | une par lot, réutilisée de fichier en fichier | panneau | masquée à la fin du lot (P2-1) |
| Menus contextuels de `context_menus_qt` | à chaque clic droit | widget cliqué | `deleteLater` après `exec()` |
| Menus contextuels de P3-2 | à chaque clic droit | widget cliqué | **jamais** |
| Infobulles `OverlayTooltip` | une par widget hôte | widget hôte | avec lui |
| Texte rouge en surimpression (`canvas_overlay_qt`) | à la demande | canevas | `deleteLater` à la fin |

---

## Workers, timers, signaux, processus et fichiers temporaires

- **Workers** : rien qui tourne au-delà de son utilité hors P4-1 (rétention de workers terminés) ; les règles de `CLAUDE.md` sont respectées dans les chemins lus. Corriger P2-1 ajoute une contrainte : une fenêtre détruite ne doit plus être visée par le signal d'un worker encore actif (slots débranchés ou worker parqué à la fermeture).
- **Timers** : minuteurs enfants de leur fenêtre (arrêtés avec elle une fois détruite) ; `QTimer.singleShot` à lambda : délais courts.
- **Signaux** : P3-3.
- **Processus** : voir les zones examinées ; aucun process laissé vivant trouvé.
- **Fichiers temporaires** : P3-5, P4-2 ; le reste de `MosaicViewTemp` est vidé à la fermeture.

---

## Scénarios de test recommandés (par priorité)

1. **P1-1** — trente jointures de deux pages en supprimant les sources, puis fermeture de la B.D. : mémoire du process avant, après les jointures, après la fermeture ; nombre de `MergeDialog` vivants.
2. **P2-1** — dix ouvertures-fermetures de la création d'icône, du GIF animé (fermeture par la croix, puis par Échap), du redimensionnement, du mode d'emploi : nombre de fenêtres vivantes et mémoire après chaque série.
3. **P3-1** — enregistrer une macro avec un travail non validé (image collée), fermer la visionneuse, fermer la fenêtre de macro : la visionneuse doit disparaître (`weakref` de diagnostic).
4. **P3-3** — ouvrir le sélecteur de couleur du texte, fermer la visionneuse, changer de langue : aucune erreur au journal.
5. **P3-2** — cent clics droits dans la Bibliothèque : nombre de `QMenu` enfants de `LibraryWindow`.
6. **P3-5** — glisser une sélection puis Échap : le dossier `drag_*` doit disparaître.

Ces scénarios demandent Qt : à faire par l'utilisateur dans l'application, avec des prints de diagnostic posés pour l'occasion. Les tests automatiques possibles sans Qt sont des gardes AST (destruction des `QDialog`, menus, libération des images de la jointure) et des tests de fonctions extraites (libération des seules images chargées par la fenêtre).

---

## Tests ajoutés et tests toujours manquants

**Ajoutés** (suite complète : 1051 tests passés) :
- `tests/test_merge_dialog_memory.py` (8 tests) — P1-1.
- `tests/test_check_dialogs_destroyed.py` (8 tests) — P2-1, P3-3, C-1.
- `tests/test_comicvine_series_part.py` (42 tests) — C-9.
- `tests/test_check_context_menus_deleted.py` (2 tests) — P3-2.
- `tests/test_drag_temp_cleanup.py` (1 test) — P3-5.
- `tests/test_temp_files_logs.py` : 1 test ajouté — P4-2.

**Toujours manquants** :
- Mesure de la mémoire et du nombre de fenêtres vivantes : demande Qt, faite à la main par print de diagnostic (P1-1), pas automatisable sans lancer l'application.
- Suites appelées après la fermeture d'une fenêtre (lecture d'attributs Python seulement) : vérifiées à la lecture du code, aucun garde-fou général.
- Workers gardés par une fenêtre et parqués à sa fermeture (C-8) : pas de garde AST.
- Glisser abandonné (P3-5) : le test ne vérifie que le code de `_start_drag`, un vrai glisser exigeant Qt.

---

## Corrections restant à faire

Faits : P1-1, P2-1, P3-1 à P3-5, P4-1 à P4-3, C-1 à C-9. Validation dans l'application à faire : menus de la Bibliothèque (P3-2) et changement de série pendant une recherche ComicVine (P4-1), ComicVine n'ayant pas répondu pendant le test. Restent :
1. **C-9 (reste)** — fait (voir la fiche C-9) ; à valider dans l'application.

---

# Audit 9 — Journal des erreurs : couverture, robustesse, confidentialité et exploitabilité (version 1.9.1)

- **Période** : octobre 2026. **Rapport initial** enregistré avant toute correction ; les statuts sont complétés après chaque lot de corrections (lots A, B et C appliqués, puis P4-1), sans réécrire les constatations.
- **Objet** : déterminer quelles informations sont nécessaires pour comprendre un incident après coup, où elles doivent être produites et comment les relier, sans bruit excessif ni exposition de données privées. L'audit couvre la couverture des erreurs (exceptions, workers, process enfants, plantages natifs), la qualité du contexte, la politique de gravité, la robustesse du mécanisme, la confidentialité et l'exploitabilité par l'utilisateur et le développeur. Il ne refait pas l'audit de la gestion des erreurs (Audit 7), dont il reprend les constats voisins par renvoi.
- **Échelle de priorités propre à cet audit** (elle remplace, pour cette section seulement, celle de l'en-tête commun) : **P0** perte d'informations essentielles à la sécurité ou à l'intégrité des données, ou aucun diagnostic possible d'un incident critique · **P1** erreurs importantes qui passent inaperçues ou sont impossibles à diagnostiquer, ou dégradation sérieuse de la fiabilité du journal · **P2** défauts de contexte, de corrélation, de confidentialité ou de robustesse qui compliquent sensiblement le diagnostic · **P3** incohérences de format, bruit, doublons, ergonomie limitée · **P4** améliorations facultatives. Certitude et statut suivent les conventions communes.
- **Méthode** : analyse statique uniquement. Lecture complète de `modules/qt/error_log.py` et des parties concernées de `error_log_dialog_qt.py`, `dialogs_qt.ErrorDialog`, `MosaicView.main`, `utils.stop_running_qthreads`/`qthreads_still_running`, `comicvine_scraper._get_json`, des process PDF (`pdf_loading_qt._pdf_persistent_process`, `pdf_probe._probe_process`), des `run()` des workers et des boucles des lots. Recherches transversales : module `logging`, `print`, `traceback.print_exc`, `sys.exc_info`, `qInstallMessageHandler`, `unraisablehook`, émissions de signaux d'erreur portant `str(e)`, marqueurs `# repli :` et `# sans conséquence :`. Lecture des textes du journal dans `locales/fr.json` et des tests `tests/test_error_log.py` et `tests/test_audit7_p3.py`. **Aucune exécution** : `CLAUDE.md` interdit de lancer Qt sans l'accord de l'utilisateur. Le comportement de PySide6 invoqué (une exception levée dans un slot ou dans `QThread.run` passe par `sys.excepthook`) est celui documenté, confirmé par l'Audit 7 (P2-7, trace observée dans le journal).
- **Code de référence** : MosaicView 1.9.1 (dépôt au commit `d4e9951`), Python 3.11, PySide6.

## Executive summary

| Priorité | Constats | Certitude | Statut |
|---|---|---|---|
| **P0** | 0 | — | — |
| **P1** | 3 | 2 Confirmed, 1 Very likely | Tous corrigés (P1-1, P1-2 : lot A ; P1-3 : lot B) |
| **P2** | 8 | 5 Confirmed, 1 Very likely, 2 Possible | Tous corrigés (P2-1, P2-4, P2-5 : lot A ; P2-2, P2-3, P2-7, P2-8 : lot B ; P2-6 : lot C) |
| **P3** | 4 | 2 Confirmed, 2 Possible | Tous corrigés (P3-1 : lot B ; P3-2 à P3-4 : lot C) |
| **P4** | 3 | Améliorations proposées (une déconseillée) | P4-1 fait, à la demande de l'utilisateur (avec C-12) ; P4-2 et P4-3 non retenus |
| **Constats ajoutés pendant les corrections** | 12 | Confirmed | C-1 à C-6 et C-9 à C-12 corrigés ; C-7 et C-8 déjà corrigés par l'Audit 8 (entrées du journal antérieures), et un second chemin de C-7, trouvé en vérifiant, corrigé |

**Constat principal** : le journal capte bien ce que **personne ne rattrape** (exception non interceptée, slot Qt, thread, plantage natif), mais il perd la pile de la plupart des erreurs **rattrapées loin de la fenêtre qui les affiche**. Un worker transforme l'exception en texte (`self.error.emit(str(e))`), puis la fenêtre d'erreur s'ouvre dans le slot, hors de tout bloc `except` : `log_handled_error` ne reçoit rien. Le défaut d'un module (`KeyError`, `AttributeError`…) se présente alors à l'utilisateur comme une erreur ordinaire au message cryptique, et rien ne permet de le diagnostiquer ensuite (P1-1, P2-3). C'est la limite laissée par l'Audit 7, P3-8.

**Principales zones à risque** :
- workers de l'import d'archive, de la Bibliothèque, de l'impression, de l'import Web, de ComicVine, de la numérisation, du déverrouillage PDF et de l'import de métadonnées en lot ;
- process PDF ;
- ajouts différés à la fin d'une opération (`AppState.end_operation`) et étapes de macro ;
- erreur répétée en boucle (peinture, minuteur).

**Causes communes** :

| Cause | Constats |
|---|---|
| **L'exception devient du texte avant d'atteindre le journal** (signal `Signal(str)`, canal d'un process enfant, liste d'erreurs d'un lot) | P1-1, P2-3, P2-5 ; prolonge l'Audit 7, P3-8 |
| **Sortie d'erreur standard comme seule destination** (`sys.stderr` vaut `None` dans l'exe) | P1-2, P2-4, P2-6 ; même cause que le constat d'origine du journal (Audit 7, « Complément 1.8.11 ») |
| **Aucune limite par entrée ni par répétition** | P1-3, P2-7 |
| **Texte extérieur écrit tel quel dans le journal** | P2-1, P2-8, P3-1 |

**Ce qui est solide** (détail dans la section des zones examinées) :
- un seul mécanisme, sans concurrent : ni `logging` ni `print` d'erreur, sauf les deux `print_exc` de P1-2 ;
- verrou entre process testé avec de vrais process ;
- ménage par remplacement d'un seul coup ;
- `fsync` à chaque entrée ;
- aucune récursion possible depuis une écriture ;
- textes latins ;
- fichiers de secours des plantages natifs, ramassés à trois moments ;
- convention `run()` → `cancelled.emit(); raise` (garde-fou `test_check_operation_end.py`) et relance des exceptions des threads de lot, qui envoient au journal toute erreur qui interrompt une opération ;
- sortie d'erreur de 7-Zip et d'UnRAR récupérée dans les messages ;
- annulations et fichiers ignorés jamais écrits comme incidents.

---

## Cartographie du système existant

- **Écriture** : `error_log.append_entry(title, body, …)` : en-tête `===== date — MosaicView version — processus N — nature =====`, puis le corps. L'écriture se fait sous `_FileLock` (`msvcrt.locking` sur `errors.lock` + `threading.Lock` du process), est forcée sur le disque et ne lève jamais. Au-delà de `MAX_BYTES` (5 Mo), `_prune_unlocked` garde les entrées les plus récentes tenant dans `PRUNE_TARGET_BYTES` (4 Mo) ; au démarrage, `prune` retire aussi celles de plus de `MAX_AGE_DAYS` (15 jours).
- **Entrées des erreurs Python** (`_Journal.write_error`, trace mise en forme sous `localization.latin_texts()`) :
  - `make_excepthook` (`sys.excepthook`) : « exception non rattrapée », y compris dans un slot Qt, un minuteur ou `QThread.run` ; `KeyboardInterrupt` exclu ;
  - `make_thread_excepthook` (`threading.excepthook`) : « exception non rattrapée dans le thread X » ; `SystemExit` exclu ;
  - `log_handled_error(exc)`, appelée par `dialogs_qt.ErrorDialog.__init__` avec `sys.exc_info()[1]` : « erreur signalée à l'utilisateur », seulement si la fenêtre est ouverte pendant le traitement d'une exception.
- **Plantages natifs** : `faulthandler` (SIGSEGV, SIGFPE, SIGABRT, SIGILL, exceptions SEH de Windows) écrit les piles Python de tous les threads dans un fichier de secours caché par process (`_open_crash_buffer` ; process PDF : `start_child_crash_log`). `collect_crash_buffers` verse ces fichiers dans le journal au démarrage (`MosaicView.main`), quand un process PDF est vu mort (`pdf_loading_qt._stopped`) et à la fermeture (`atexit`).
- **Mise en place** : `start(version)`, une fois, depuis `MosaicView.main`, après le relais à une instance déjà ouverte. Avant cet appel, `faulthandler.enable()` vers le terminal couvre le démarrage (mode développement seulement).
- **Consultation** : `error_log_dialog_qt.show_error_log` (menu « À propos », menu du canvas vide, mode d'emploi) : lecture seule, de la plus récente à la plus ancienne ; boutons Copier et Envoyer. `mail_content` envoie au plus 7 jours et 500 Ko, avec le chemin du journal complet si des entrées ont été laissées.
- **Mécanismes voisins, distincts par rôle** : journaux des lots `Log_*.txt` (dans `%TEMP%\MosaicViewTemp`, un par lot, destinés à l'utilisateur, conservés 30 jours ; Audit 7, P2-8 et C-13) ; journal de la numérisation `Log_scan.txt`. Ils listent les fichiers en échec et leur raison, jamais une pile. Leur coexistence avec le journal des erreurs est justifiée : l'un dit *quels fichiers* ont échoué, l'autre *pourquoi le programme* a échoué.
- **Niveaux de gravité** : il n'y en a pas au sens de `logging`. Le journal n'écrit que des erreurs (rien sans erreur), et la nature de l'en-tête tient lieu de niveau : non rattrapée et plantage = erreur inattendue ou critique ; signalée = erreur d'opération montrée à l'utilisateur. Les informations de fonctionnement, les annulations et les fichiers volontairement ignorés ne sont pas écrits ; ils vont au besoin dans les journaux des lots. Cette politique est cohérente avec le principe « un démarrage sans erreur n'écrit rien », et **il n'est pas recommandé** de la remplacer par des niveaux INFO/DEBUG (voir P4-3).

### Catégories d'erreurs couvertes

| Catégorie | Couverture |
|---|---|
| Exception non interceptée, thread principal, slot, minuteur | Complète (pile, version, date) |
| Exception non interceptée dans un `threading.Thread` | Complète |
| Exception qui interrompt un worker à opération (`begin_operation`) ou un thread de lot | Complète (relancée après `cancelled.emit()`) |
| Erreur rattrapée puis affichée par `ErrorDialog` dans le bloc `except` | Pile complète, **sans le message affiché** (P2-2) |
| Erreur rattrapée dans un worker et envoyée en texte à la fenêtre | **Aucune trace** (P1-1) |
| Erreur d'un élément dans une boucle (page, membre d'archive, fichier d'un lot, page PDF) | Message dans la liste d'erreurs ou le journal du lot, **jamais de pile, même pour un défaut du programme** (P2-3) |
| Exception Python dans un process PDF | Message de 200 caractères au plus ; **aucune pile** ; si elle arrête le process, seulement « process arrêté » (P2-5) |
| `traceback.print_exc()` | **Perdue dans l'exe** (P1-2) |
| Exception « ignorée » (`__del__`, callback de weakref) | **Perdue dans l'exe** (P2-4) |
| Message `qWarning`/`qCritical`/`qFatal` de Qt | **Perdu dans l'exe** ; pour un `qFatal`, seule la pile Python (via SIGABRT) est gardée (P2-6) |
| Plantage natif (Qt, Pillow, MuPDF, codec) | Piles Python de tous les threads, au démarrage suivant |
| Gel de l'interface | Aucune trace (P4-2, limite) |
| Process tué (Gestionnaire des tâches), coupure de courant, `os._exit` | Aucune trace possible (limite technique) |

### Limites techniques qui ne peuvent pas être supprimées raisonnablement

- **Pile native (C/C++) d'un plantage** : `faulthandler` ne donne que les piles Python. Une pile native exigerait un minidump (`MiniDumpWriteDump`) et les symboles de Qt et de MuPDF, disproportionné pour l'usage.
- **Arrêt brutal** (`TerminateProcess`, coupure de courant, mémoire épuisée au niveau du système) : aucun code ne s'exécute. Le `fsync` à chaque entrée garantit seulement que les entrées *déjà écrites* survivent.
- **`os._exit`** à la fin de `main` (worker non interruptible) : `atexit` n'est pas exécuté, donc le dernier ramassage des fichiers de secours n'a pas lieu. Ils sont ramassés au démarrage suivant : rien n'est perdu.
- **Mode développement** : `faulthandler` n'écrit que vers une destination, le fichier de secours. La pile d'un plantage natif n'apparaît donc plus dans le terminal (choix assumé et documenté).

---

## P0 — Critique

Aucun. Aucune perte d'information ne touche l'intégrité des données : les erreurs qui en menacent (enregistrement, conversion, suppression des sources) sont signalées à l'utilisateur par les mécanismes de l'Audit 7, et l'opération est refusée ou annulée. Ce qui manque, c'est leur diagnostic, pas leur signalement.

---

## P1 — Élevée

### P1-1 · Les erreurs rattrapées dans un worker ou un process enfant n'arrivent jamais au journal

- **Certitude** : Confirmed par le code · **Gravité** : élevée, les défauts du programme dans ces chemins sont impossibles à diagnostiquer · **Statut** : Corrigé (lot A ; tests automatiques, essais manuels de l'utilisateur)
- **Code** : `run()` qui font `except Exception as e: self.<signal>.emit(str(e))` (ou `exception_text(e)`, ou `error_to_signal_payload(e)`) :
  - `import_merge_qt.ImportMergeWorker` ;
  - `library_window` (worker du scan) ;
  - `printing_qt` (préparation de l'impression) ;
  - `web_import_qt` (résolution d'URL) ;
  - `comicvine_dialog_qt` (cinq workers : recherche, issues, métadonnées, image de couverture, URL directe) ;
  - `scan_dialog_qt` (trois étapes WIA) ;
  - `pdf_unlock_qt` (copie déverrouillée) ;
  - `batch_metadata_dialog_qt._LoadWorker`/`_SaveWorker`.

  Process enfants :
  - `pdf_loading_qt._pdf_persistent_process` (`out_queue.send(('error', str(e)[:200]))`) ;
  - `pdf_probe._probe_process` (`(ERROR, str(e) or type(e).__name__)`).

  Réception : `dialogs_qt.ErrorDialog.__init__` → `error_log.log_handled_error(sys.exc_info()[1])`.
- **Constat** : la pile est perdue au moment où l'exception devient du texte. La fenêtre d'erreur s'ouvre ensuite dans le slot du signal, où `sys.exc_info()` est vide, et `log_handled_error` ne fait rien (comportement documenté par l'Audit 7, P3-8 : « sans exception en cours (message reçu d'un worker), rien »). Dans un process enfant, `_journal` n'existe pas, donc `log_handled_error` ne ferait rien non plus.
- **Scénario** : un défaut du code de l'import d'archive (`ImportMergeWorker`) lève `KeyError('name')`. L'utilisateur voit une fenêtre d'erreur dont le message est `'name'`. Il envoie son journal : il est vide pour cet incident. Même chose pour une `AttributeError` dans le scan de la Bibliothèque, ou dans la préparation d'une impression.
- **Comportement attendu** : toute erreur qui met fin à une opération et qui est montrée à l'utilisateur laisse sa pile au journal, comme une fenêtre d'erreur ouverte dans un `except` (règle posée par l'Audit 7, P3-8). L'entrée est écrite depuis le thread ou le process où l'exception est encore disponible.
- **Correction recommandée** :
  - une fonction `error_log.log_exception(exc, context=None)`, utilisable depuis n'importe quel thread et depuis un process enfant (`append_entry` y fonctionne déjà, avec la version transmise par `MOSAICVIEW_VERSION`) ;
  - écriture sous `latin_texts()`, avec la nature « erreur signalée à l'utilisateur » ;
  - appel juste avant l'émission du signal d'erreur dans chaque `run()` cité, et avant l'envoi au canal dans les deux process.

  Les erreurs réseau attendues de ComicVine (`ComicVineNetworkError` : délai dépassé, pas de connexion, clé refusée) n'ont pas de pile utile : elles sont exclues (voir P2-3, « erreur attendue »). **À corriger avec P2-1** (clé API dans les causes chaînées).
- **Tests existants** : `test_audit7_p3.py` vérifie que `ErrorDialog` appelle `log_handled_error`, pas l'origine worker.
- **Tests manquants** : (a) `log_exception` depuis un thread et depuis un vrai process enfant écrit une pile ; (b) garde-fou AST : dans un module de `modules/qt/`, un `except` qui émet un signal ou envoie au canal avec `str(e)`/`exception_text(e)` appelle aussi `log_exception` ou porte une exemption justifiée.
- **Interactions** : traductions (texte latin), ComicVine (P2-1), process PDF (P2-5), lots (P2-3).
- **Correction appliquée** :
  - `error_log.log_exception(exc, title_key)` : écrit la pile depuis n'importe quel thread ou process enfant, et l'affiche aussi dans le terminal (mode développement, même sans journal).
  - `error_log.log_if_unexpected(exc, title_key)` : même chose, sauf pour une erreur attendue. `error_log.is_expected_error` considère comme attendues :
    - `OSError`, `EOFError`, `MemoryError` ;
    - les erreurs d'une bibliothèque de lecture, reconnues par le module de leur classe sans l'importer (`_EXPECTED_MODULES` : zipfile, tarfile, PIL, rarfile, py7zr, fitz/pymupdf, requests, urllib3) ;
    - les exceptions du projet qui déclarent `expected_error = True` : `comicvine_scraper.ComicVineNetworkError`, et `pdf_unlock_qt._ProbeFailed`, échec rapporté par le process PDF, qui a déjà écrit sa propre pile.

    Ce premier tri anticipe une partie de P2-3.
  - Appel ajouté avant l'émission du signal dans les 18 `except` larges des workers cités.
  - Process PDF : les 9 requêtes de `_pdf_persistent_process` passent par `pdf_loading_qt._send_request_error`, qui écrit la pile puis envoie le message ; `pdf_probe._probe_process` appelle `log_if_unexpected` avant d'envoyer `ERROR`.
  - Dans un process enfant, `start_child_crash_log` pose aussi le journal du process. Les titres des entrées lui viennent de l'application : `error_log.pass_titles_to_children`, appelée par `pdf_loading_qt._spawn_pdf_process` et `PdfProbe._ensure_process`, les transmet par la variable d'environnement `MOSAICVIEW_LOG_TITLES`, et `error_log._text` les lit quand les traductions ne sont pas chargées.
  - Nouveau titre `error_log.entry.pdf_error` (« erreur du moteur PDF »).
- **Tests** : `tests/test_error_log_capture.py` (nouveau) :
  - pile écrite depuis un thread ;
  - erreurs attendues non écrites (6 cas), défauts écrits (5 cas) ;
  - `ComicVineNetworkError` déclarée attendue ;
  - titres transmis aux process enfants ;
  - vrai process enfant qui écrit son erreur rattrapée ;
  - garde-fou AST : tout `except` large de `modules/qt/` qui émet ou envoie l'exception en texte appelle `log_exception`, `log_if_unexpected` ou `log_handled_error` (et contrôle qu'il voit au moins 15 sites).

  Essais manuels de l'utilisateur, sans entrée nouvelle au journal comme attendu : PDF normal puis abîmé, ComicVine sans réseau et avec une clé invalide, import Web d'une adresse inexistante.

### P1-2 · `traceback.print_exc()` : pile perdue dans l'exécutable

- **Certitude** : Confirmed par le code · **Gravité** : élevée pour `end_operation` (un ajout de pages perdu sans aucune trace) · **Statut** : Corrigé pour la trace (lot A) ; l'avertissement de l'utilisateur reste hors périmètre
- **Code** : `state.AppState.end_operation` (exécution des ajouts différés par `run_when_idle`) et `macro_engine` (boucle de lecture d'une macro, `apply_step_to_entry` dans un `try`).
- **Constat** : dans l'exe, `sys.stderr` vaut `None`. `traceback.print_exc()` écrit alors vers `None`, et `print` ignore l'écriture : la pile disparaît.
  - **`end_operation`** : un ajout différé (page numérisée, téléchargée ou reçue d'un programme externe pendant une opération) qui échoue n'est ni appliqué, ni signalé, ni tracé.
  - **Macro** : l'utilisateur voit l'échec de l'étape, mais sa cause est perdue.
- **Comportement attendu** : la pile va au journal. Pour `end_operation`, l'utilisateur devrait en plus savoir qu'un ajout a échoué ; c'est de la gestion d'erreur, hors du périmètre de cet audit, signalé ici comme constat transversal (voir Audit 4 et Audit 7 pour `run_when_idle`).
- **Correction recommandée** : remplacer les deux `traceback.print_exc()` par `error_log.log_exception(exc)` (qui garde l'affichage dans le terminal en mode développement), avec une nature « erreur inattendue rattrapée ». Ajouter un garde-fou qui interdit `traceback.print_exc`/`print_exception` dans `modules/qt/` hors de `error_log.py`.
- **Tests manquants** : le garde-fou AST ; `AppState.end_operation` avec un ajout qui lève (module sans Qt) : entrée écrite, ajouts suivants exécutés.
- **Correction appliquée** : les deux `traceback.print_exc()` sont remplacés par `error_log.log_exception(e, "error_log.entry.caught")`, avec un nouveau titre, « erreur inattendue rattrapée ». Les imports `traceback` devenus inutiles sont retirés de `state.py` et de `macro_engine.py`.
- **Tests** : `test_error_log_capture.py` (`test_no_traceback_printing_outside_the_error_log` : aucun `print_exc`/`print_exception` dans `modules/qt/` hors `error_log.py`). Le test existant `test_operation_running.py` (`test_failed_addition_does_not_drop_the_next_ones`) vérifie que la pile atteint toujours le terminal (voir C-2).

### P1-3 · Une erreur répétée inonde le journal et en chasse la cause d'origine

- **Certitude** : Very likely (mécanisme établi par le code, non reproduit) · **Gravité** : élevée quand elle survient, car elle fait perdre l'entrée la plus utile · **Statut** : Corrigé (lot B ; tests automatiques)
- **Code** : `make_excepthook`, `_Journal.write_error`, `append_entry`, `_prune_unlocked`.
- **Constat** : aucune limite par répétition. Une exception levée dans un `paintEvent`, un `hoverMoveEvent` ou un minuteur se répète à chaque rafraîchissement. Chaque occurrence ouvre le verrou, écrit une entrée complète et force un `fsync`. Une fois les 5 Mo atteints, **chaque** écriture relit, découpe et réécrit tout le fichier.
- **Conséquences** :
  - l'interface ralentit nettement, chaque écriture prenant de quelques millisecondes à quelques dizaines ;
  - quelques milliers de répétitions suffisent à retirer toutes les entrées antérieures, y compris la première erreur, souvent la cause réelle (par exemple l'échec d'un chargement qui a laissé un objet incohérent, que chaque rafraîchissement retrouve ensuite) ;
  - le mail ne contient plus que des copies d'une même pile.
- **Comportement attendu** : une erreur identique (même type, mêmes fichiers, fonctions et lignes de la pile) n'est écrite que quelques fois par session ; le nombre de répétitions est noté.
- **Correction recommandée** : dans `_Journal` (et dans `log_exception`), une empreinte par erreur (type + suite des `(fichier, fonction, ligne)` de la pile). Au-delà de 3 occurrences dans la session, rien n'est écrit. À la 10e, à la 100e et à la 1000e, une ligne courte « répétée N fois » est ajoutée. Sous un verrou des threads, sans lecture du fichier.
- **Tests manquants** : 50 erreurs identiques → 3 entrées complètes et une mention de répétition ; deux erreurs différentes → deux séries indépendantes.
- **Correction appliquée** :
  - `error_log._occurrence(exc_type, tb)` compte les occurrences de chaque erreur dans le process ; l'empreinte est le type plus la suite des `(fichier, fonction, ligne)` de la pile, sous `_occurrences_lock`.
  - `_Journal.write_error` écrit l'entrée complète les `MAX_REPEATS` (3) premières fois. Ensuite, aux paliers `REPEAT_MARKS` (10, 100, 1000, 10000, 100000), il écrit seulement la ligne de l'exception, sous le nouveau titre `error_log.entry.repeated` (« même erreur, répétée {count} fois (détail dans les entrées précédentes) ») ; entre deux paliers, il n'écrit rien.
  - Tous les chemins y passent : crochets, `log_exception`, `log_handled_error`, `logged_child_process`, `make_unraisablehook`, qui passe désormais par `write_error`. Le titre est transmis aux process enfants (`_CHILD_TITLE_KEYS`).
- **Tests** : `test_error_log_capture.py` (`test_a_repeated_error_is_written_three_times_then_counted`, `test_different_errors_are_counted_separately`). Les fixtures de `test_error_log.py` et `test_error_log_capture.py` remettent le compteur à zéro, puisque plusieurs tests lèvent la même erreur.

---

## P2 — Moyenne

### P2-1 · Clé API ComicVine en clair dans les causes chaînées d'une exception

- **Certitude** : Possible aujourd'hui (aucun chemin actuel ne l'écrit) ; Confirmed dès que P1-1 est corrigé sans précaution · **Gravité** : fuite d'un secret dans un fichier que l'utilisateur envoie par mail · **Statut** : Corrigé (lot A, avec P1-1)
- **Code** : `comicvine_scraper._get_json`. `raise RuntimeError(_redact_api_key(str(last_exc))) from last_exc`, et `raise network_error from last_exc`. `last_exc` est une exception de `requests` (`HTTPError` de `raise_for_status`, `ConnectionError`), dont le message contient l'URL appelée avec `api_key=<clé>`.
- **Constat** : `_redact_api_key` ne masque que le message de l'exception levée. `traceback.format_exception` écrit aussi la cause chaînée (« The above exception was the direct cause… »), message en clair compris. Aujourd'hui, les workers ComicVine ne transmettent que du texte (P1-1), donc rien n'atteint le journal. Mais un appel à `log_exception` (P1-1), ou une exception non rattrapée dans ce chemin, écrirait la clé, que l'utilisateur enverrait ensuite par le bouton « Envoyer ».
- **Correction recommandée** : masquer la clé dans `append_entry` même, pour toute entrée (piles, messages, fichiers de secours) : `api_key=…`, `apikey=…`, `token=…` → `***`, sur le modèle de `_redact_api_key`. Un seul point, qui protège aussi tout futur appelant.
- **Tests manquants** : une exception chaînée dont la cause contient `api_key=SECRET` → l'entrée contient `api_key=***` et pas `SECRET`.
- **Correction appliquée** : `error_log._redact` (expression `_SECRET_RE` : `api_key=`, `apikey=`, `access_token=`, `token=`, `password=`, sans tenir compte de la casse), appliquée au corps de toute entrée par `append_entry` : piles, causes chaînées, fichiers de secours versés par `collect_crash_buffers`.
- **Tests** : `test_error_log_capture.py` (`test_api_key_of_a_chained_cause_is_masked`).

### P2-2 · L'entrée d'une erreur signalée ne contient pas le message montré à l'utilisateur

- **Certitude** : Confirmed · **Statut** : Corrigé (lot B ; test automatique, vérifié dans l'application)
- **Code** : `dialogs_qt.ErrorDialog.__init__`, `error_log.log_handled_error`.
- **Constat** : seule la pile est écrite. Le message de la fenêtre, qui cite souvent le fichier, l'étape (« impossible d'écrire… », « archive illisible… ») ou la cause traduite, est perdu, alors qu'il est exactement ce que l'utilisateur décrira en signalant le problème. Deux erreurs de même type sur deux fichiers différents sont indiscernables. Le titre de la fenêtre manque aussi.
- **Correction recommandée** : `log_handled_error(exc, message=None)`. `ErrorDialog` passe son titre et son message, résolus sous `latin_texts()` au moment de l'écriture (ce sont des fonctions `() -> str`), et ils sont écrits en tête du corps de l'entrée. Ce même texte passe par l'échappement de P3-1. Coût : un appel de fonction, aucun texte nouveau à traduire.
- **Tests manquants** : `log_handled_error` avec message → message puis pile ; message en pIqaD → latin.
- **Correction appliquée** : `log_handled_error(exc, title=None, message=None)`. `ErrorDialog.__init__` passe son titre et son message, texte ou fonction `() -> str`. `error_log._dialog_text` les résout sous `latin_texts()` et les place avant la pile (paramètre `context` de `write_error`).
- **Tests** : `test_error_log_capture.py` (`test_handled_error_is_written_with_the_message_of_its_window`) ; `test_audit7_p3.py` adapté au nouvel appel.
- **Vérification dans l'application** : export de deux pages dont un fichier de destination est en lecture seule. L'entrée commence par « Échec de l'enregistrement » et le message traduit, puis donne la pile avec la cause d'origine (`PermissionError` → `ReadOnlyFileError`).

### P2-3 · Erreurs d'un élément dans une boucle : aucune distinction entre erreur attendue et défaut du programme

- **Certitude** : Confirmed · **Statut** : Corrigé (lot B ; tests automatiques)
- **Code** : `archive_loader` (lecture d'un membre : `except Exception as e: return …, str(e)`), boucles par fichier des lots (`batch_dialogs_qt` : `except Exception as e: conversion_errors.append(f"{basename}: {exception_text(e)}")`), pages des process PDF (`_send_page_error`), import de métadonnées en lot.
- **Constat** : ces `except Exception` rattrapent à la fois les erreurs attendues (archive abîmée, membre trop gros, image illisible, disque plein) et les défauts du programme (`TypeError`, `AttributeError`, `KeyError`, `NameError` après un renommage…). Les deux finissent en une ligne « fichier : message » sans pile. Écrire la pile de toutes ces erreurs serait du bruit : un lot sur un dossier d'archives abîmées produirait des centaines d'entrées. N'en écrire aucune rend un défaut de code introuvable (le lot dit « 'NoneType' object has no attribute 'size' » pour chaque fichier).
- **Correction recommandée** : une fonction `error_log.log_if_unexpected(exc, context)`, qui n'écrit que les exceptions **hors** d'une liste d'erreurs attendues :
  - `OSError` (dont `FileNotFoundError`, `PermissionError`, disque plein) ;
  - `EOFError` et `MemoryError` ;
  - `zipfile.BadZipFile`, `zipfile.LargeZipFile` et `tarfile.TarError` ;
  - `PIL.UnidentifiedImageError` et `Image.DecompressionBombError` ;
  - erreurs de `rarfile` ;
  - erreurs du projet : `AlteredMemberError`, membre trop gros, `_IncompleteCbz`, `FileInUseError`, `ReplacementPendingError` ;
  - `ComicVineNetworkError`.

  Elle est appelée dans ces boucles en plus de la ligne actuelle, qui reste. Le contexte (nom du fichier passé par `log_text`) est écrit avec la pile. Le filtre P1-3 évite qu'un même défaut répété sur chaque fichier inonde le journal.
- **Tests manquants** : `OSError` → rien ; `TypeError` → entrée avec contexte et pile ; garde-fou sur la liste des exceptions attendues (chaque nom importable).
- **Correction appliquée** : le tri `is_expected_error` / `log_if_unexpected` du lot A est appliqué aux boucles.
  - **Lots** : `batch_dialogs_qt._failure_text(error)` écrit la pile d'un défaut puis rend `exception_text(error)`. Elle remplace `exception_text(e)` dans les lignes d'erreur des journaux de lot, ainsi que l'erreur brute de suppression de la source (`batch_source_delete_failed`) et des pages de `_copy_pages_to_cbz`.
  - **Chargement** : `archive_loader._archive_read_error` et `ArchiveLoader._emit_read_error` ; lecture d'un membre (le `except` final de la lecture d'un membre, membres TAR) ; renommage d'une archive au mauvais type (`_resolve_filepath`).
  - **Autres boucles** : pages d'un TIFF (`entries`) ; ajout de fichiers (`PanelWidget`) ; nettoyages (`temp_files`, `PanelWidget`, mode d'emploi) ; pages à imprimer ; téléchargements Web ; pages du moteur PDF (`pdf_loading_qt._send_page_error`, titre `pdf_error`).
  - **Exceptions du projet déclarées attendues** (`expected_error = True`) : `AlteredMemberError`, `FileTooLargeError`, `ScanError`, `DownloadTooLargeError`, `MissingPageDataError`, `_IncompleteCbz`.
  - **Refus des lecteurs d'archive** : ils levaient de simples `ValueError`/`RuntimeError` (taille au-delà de `MAX_MEMBER_SIZE`, nom joker, archive 7z invalide, échec de 7-Zip ou d'UnRAR). Ils lèvent maintenant `archive_names.ArchiveRefusedError` (sous-classe de `ValueError`) et `ArchiveToolError` (sous-classe de `RuntimeError`), toutes deux attendues : les `except ValueError` et `except RuntimeError` existants les attrapent toujours. Ces classes sont importées là où elles sont levées (voir C-6).
- **Tests** : `test_error_log_capture.py` :
  - le garde-fou couvre désormais aussi les listes d'erreurs (`.append`) et reconnaît les aides du module qui écrivent au journal. Une seule exemption justifiée, `scan_wia._log_item_properties` : un relevé de diagnostic où une propriété WIA illisible est attendue. Le test vérifie qu'il voit au moins 15 envois et 30 ajouts ;
  - `test_project_exceptions_for_normal_failures_are_expected`.

  `test_batch_copy_pages.py` et `test_error_reporting.py` sont adaptés : ils extraient `_failure_text` avec les fonctions qu'ils exécutent.

### P2-4 · Pas de `sys.unraisablehook` : exceptions « ignorées » perdues dans l'exe

- **Certitude** : Confirmed (absence vérifiée dans tout le dépôt) · **Statut** : Corrigé (lot A)
- **Code** : `error_log.start`.
- **Constat** : une exception levée dans un `__del__`, une callback de `weakref`, la fermeture d'un générateur, un finaliseur, ou signalée par une extension en C comme « non levable », passe par `sys.unraisablehook`. Celui-ci écrit sur `sys.stderr`, qui vaut `None` dans l'exe : elle est perdue.
- **Correction recommandée** : `start()` installe un `unraisablehook` qui écrit l'entrée (nature « exception ignorée », message de Python compris), puis appelle le précédent. **Piège à éviter** : un `__del__` peut s'exécuter pendant une écriture du journal dans le même thread (ramasse-miettes). Le verrou `_lock` n'étant pas réentrant, l'écriture imbriquée se bloquerait. Un drapeau par thread (`threading.local`) doit faire abandonner une écriture lancée depuis une écriture en cours.
- **Tests manquants** : hook installé et chaîné ; écriture imbriquée abandonnée sans blocage (écriture simulée qui déclenche le hook).
- **Correction appliquée** :
  - `error_log.make_unraisablehook`, installé par `start()`, écrit l'entrée sous le nouveau titre `error_log.entry.unraisable` (« exception ignorée par Python »), avec le message de Python et l'objet concerné, puis appelle le crochet précédent.
  - `append_entry` abandonne une écriture demandée pendant une autre écriture du même thread (drapeau `_writing`, `threading.local`), remis à faux dans un `finally`.
- **Tests** : `test_error_log_capture.py` :
  - `test_unraisable_exception_is_written_then_passed_on` ;
  - `test_start_installs_the_unraisable_hook` ;
  - `test_a_write_requested_during_a_write_is_dropped_without_blocking` : l'écriture imbriquée est déclenchée pendant l'écriture, et le thread doit se terminer.

### P2-5 · Exception Python qui arrête un process PDF : seulement « process arrêté »

- **Certitude** : Very likely · **Statut** : Corrigé (lot A), par un autre moyen que celui recommandé (voir C-1)
- **Code** : `error_log.start_child_crash_log`, `pdf_loading_qt._pdf_persistent_process`, `pdf_probe._probe_process`.
- **Constat** : un process enfant n'installe que `faulthandler`. Une exception Python qui échappe à la boucle de requêtes (envoi au canal qui échoue, erreur dans la lecture d'une requête, `MemoryError` dans un `except`) termine le process. Sa pile va sur la sortie d'erreur du process enfant, inexistante dans l'exe. L'application voit `('process_stopped',)` et affiche « process arrêté », sans cause.
- **Correction recommandée** : `start_child_crash_log` installe aussi un `sys.excepthook` qui écrit l'entrée (« exception dans le moteur PDF ») par `append_entry`. P1-1 couvre les erreurs rattrapées par requête.
- **Tests manquants** : vrai process enfant qui lève après `start_child_crash_log` → entrée écrite.
- **Correction appliquée** : la correction recommandée (`sys.excepthook` dans l'enfant) ne fonctionne pas (C-1). À la place, le décorateur `error_log.logged_child_process` est posé sur `_pdf_persistent_process` et `_probe_process`. Une exception qui sort de la fonction est écrite sous le nouveau titre `error_log.entry.pdf_uncaught` (« exception non rattrapée dans le moteur PDF »), puis relancée. `functools.wraps` garde le nom de la fonction, par lequel `multiprocessing` la retrouve pour la lancer ; vérifié par `pickle`. Les garde-fous qui repèrent ces deux fonctions par leur nom (`test_check_pymupdf_separate_process.py`, `test_check_no_shared_pdf_process.py`, `test_audit7_p3.py`) sont inchangés et passent.
- **Tests** : `test_error_log_capture.py` :
  - `test_child_process_writes_its_caught_and_fatal_errors` : vrai process lancé en `spawn`, qui écrit une erreur rattrapée puis l'exception qui l'arrête, avec les titres reçus de l'application et sa version ;
  - `test_pdf_process_request_errors_are_logged` : décorateur et `_send_request_error` présents.

  `test_error_log.py` est adapté : le test du fichier de secours remet `_journal` à son état d'origine, puisque `start_child_crash_log` le pose désormais.

### P2-6 · Messages de Qt perdus dans l'exe (dont le texte d'un `qFatal`)

- **Certitude** : Confirmed (aucun `qInstallMessageHandler` dans le dépôt) · **Statut** : Corrigé (lot C ; test automatique de l'écriture, sans message de Qt réel)
- **Code** : `MosaicView.main`.
- **Constat** : Qt écrit ses avertissements et ses erreurs sur la sortie d'erreur. Pour un `qFatal`, Qt appelle `abort()`. `faulthandler` intercepte SIGABRT et garde les piles Python, mais **pas le texte de Qt**, qui est justement la seule indication de la cause (« QThread: Destroyed while thread is still running », cité par `CLAUDE.md` comme plantage connu). Les `qCritical` (fichier de police illisible, échec d'OpenGL…) sont perdus de même.
- **Correction recommandée** : un gestionnaire `qInstallMessageHandler` posé dans `MosaicView.main` après `start()` (`error_log` doit rester sans Qt). Il écrit seulement `QtCriticalMsg` et `QtFatalMsg`, avec la catégorie et le texte, puis appelle le gestionnaire précédent. Les `QtWarningMsg` sont trop bavards (polices, styles) pour le journal. L'écriture d'un message fatal se fait avant le retour (Qt arrête le process juste après).
- **Tests** : impossible sans Qt ; test manuel (message `qCritical` provoqué), ou test du seul filtre extrait par AST.
- **Correction appliquée** :
  - `MosaicView._install_qt_message_handler()`, appelée par `main` juste après `error_log.start`, pose un gestionnaire `qInstallMessageHandler`. Les messages `QtCriticalMsg` et `QtFatalMsg` vont à `error_log.log_qt_message(level, message, category)`, qui écrit l'entrée sous le nouveau titre `error_log.entry.qt_message` (« message d'erreur de Qt »), avant le retour. La même limite de répétitions que pour les erreurs s'applique, avec l'empreinte niveau + texte.
  - Tous les messages gardent leur destination habituelle : gestionnaire précédent s'il existe, sinon sortie d'erreur en mode développement.
  - `error_log` reste sans Qt : la conversion des types de message Qt se fait dans `MosaicView.py`.
- **Tests** : `test_error_log_capture.py` :
  - `test_serious_qt_messages_are_written_and_repeats_limited` : écriture et répétitions ;
  - `test_main_installs_the_qt_handler_and_logs_a_forced_exit` : gestionnaire posé après `start`.

  Aucun message `critical` de Qt ne peut être provoqué depuis l'application : le gestionnaire lui-même n'est pas vérifié à la main.

### P2-7 · Une entrée plus grosse que la taille cible du ménage est supprimée aussitôt écrite

- **Certitude** : Possible (mécanisme confirmé par le code, déclenchement rare) · **Statut** : Corrigé (lot B ; test automatique)
- **Code** : `append_entry`, `_prune_unlocked`, `_pruned`.
- **Constat** : aucune limite de taille par entrée. Si le fichier dépasse `MAX_BYTES` après l'écriture, `_pruned` retire les entrées de la plus ancienne à la plus récente tant que le total dépasse `PRUNE_TARGET_BYTES`. Une entrée de plus de 4 Mo est donc retirée elle-même, et le journal entier avec elle. Cas : exception dont le message embarque de grandes données (texte d'une réponse réseau, `repr` d'octets), ou piles de très nombreux threads.
- **Correction recommandée** : tronquer le corps d'une entrée à une taille raisonnable (par exemple 256 Ko), en gardant le début et la fin de la pile (la fin porte l'exception), avec une ligne « … N octets omis … ».
- **Tests manquants** : entrée de 6 Mo → entrée tronquée gardée, entrées précédentes gardées.
- **Correction appliquée** : `error_log._clean_body`, appelée par `append_entry` pour toute entrée, ramène un corps de plus de `MAX_ENTRY_CHARS` (256 000 caractères) à son premier quart et à ses trois derniers quarts, avec une ligne `[… N …]` à la place du milieu.
- **Tests** : `test_error_log_capture.py` (`test_a_huge_entry_is_shortened_and_keeps_the_previous_ones`).

### P2-8 · Chemins du profil Windows et noms de fichiers dans le journal envoyé, sans avertissement

- **Certitude** : Confirmed · **Gravité** : confidentialité · **Statut** : Corrigé (lot B ; tests automatiques, vérifié dans l'application)
- **Code** : `append_entry` (corps écrit tel quel) ; `error_log_dialog_qt.mail_content` ; textes `help.config_error_log_note`, `error_log.mail_body_hint`.
- **Constat** :
  - les piles contiennent les chemins complets des sources (exe : `C:\Users\<compte>\AppData\Local\Temp\_MEI…\…`) ;
  - les messages contiennent les chemins des fichiers de l'utilisateur et des noms d'archives, de pages et de dossiers, donc le nom du compte Windows (souvent le nom réel) et des titres de sa collection ;
  - ni la fenêtre du journal, ni le mode d'emploi, ni la consigne du mail n'indiquent que le journal peut contenir des noms de fichiers et de dossiers.
- **Données indispensables et facultatives** :
  - indispensables : type d'exception, pile (fichiers et lignes *du programme*), message, version, date ;
  - utiles mais réductibles : le nom du fichier en cause (souvent nécessaire au diagnostic : extension, caractères particuliers) ;
  - inutiles : le nom du compte dans le chemin du profil.
- **Correction recommandée** :
  1. Dans `append_entry`, remplacer le chemin du profil (`os.path.expanduser("~")`) par `%USERPROFILE%`, et celui du dossier temporaire `_MEI…` de PyInstaller par `<app>`. Rien d'utile n'est perdu, et la pile devient plus courte et lisible.
  2. Une phrase dans `help.config_error_log_note` et sous les boutons de la fenêtre : le journal peut contenir des noms de fichiers et de dossiers ; le relire avant l'envoi (il est copié dans le presse-papiers et collé par l'utilisateur, qui garde la main).

  Les noms de fichiers ne sont pas masqués : ils sont souvent la clé du diagnostic, et l'envoi est volontaire et visible.
- **Tests manquants** : chemin du profil remplacé ; chemin `_MEI` remplacé.
- **Correction appliquée** :
  1. `error_log._shorten_paths`, appelée par `_clean_body`, remplace le dossier de l'exe (`sys._MEIPASS`) par `<MosaicView>` et le dossier du profil par `%USERPROFILE%`, sans tenir compte de la casse. Les formes longue, courte 8.3 (`_short_path`, `GetShortPathNameW`) et à barres obliques sont toutes remplacées ; les motifs sont calculés une fois (`_path_names`).
  2. Nouvelle clé `error_log.privacy_note` : « Le journal peut contenir des noms de fichiers et de dossiers (le nom de votre compte Windows en est retiré). Relisez-le avant de l'envoyer : il est copié dans le presse-papiers, et c'est vous qui le collez dans le mail. ». Elle s'affiche dans la fenêtre du journal (`_ErrorLogDialog._privacy_lbl`, en gras et italique, couleur de texte du thème, retraduite) et à la suite du paragraphe du mode d'emploi (`user_guide_qt._error_log_note_html`).
- **Tests** : `test_error_log_capture.py` (`test_profile_and_app_folders_are_not_written`).
- **Vérification dans l'application** : dans l'entrée écrite par l'essai de P2-2, chaque chemin apparaît sous la forme `%USERPROFILE%\…`, sans le nom du compte.

---

## P3 — Faible

| N° | Constat | Certitude | Code | Comportement actuel | Correction recommandée |
|---|---|---|---|---|---|
| **P3-1** | **Fausse entrée créée par un texte extérieur.** Une ligne du corps qui commence par `===== AAAA-MM-JJ hh:mm:ss — ` est prise pour un en-tête par `_HEADER_RE` et `split_entries`. Un message d'exception qui cite un nom de membre d'archive contenant un saut de ligne peut en produire une. | Possible | `append_entry`, `split_entries` | Entrée coupée en deux, date fausse : ménage par âge, tri et sélection du mail faussés ; message trompeur dans la fenêtre | Dans `append_entry`, préfixer d'une espace toute ligne du corps qui commence par `=====` |
| **P3-2** | **Attente du verrou sur le thread de l'interface** : jusqu'à `LOCK_TIMEOUT` (10 s) si un autre process garde le verrou (process gelé pendant une écriture). Le cas normal (verrou tenu quelques millisecondes) est sans effet. | Possible | `_FileLock.__enter__` | Interface figée jusqu'à 10 s, puis entrée abandonnée | Délai réduit à 2 s quand l'appel vient du thread principal ; sinon inchangé |
| **Statut P3-1** | Corrigé (lot B ; test automatique) | | | `_clean_body` décale d'une espace toute ligne du corps qui commence par `=====` (`_FAKE_HEADER_RE`) | `test_error_log_capture.py` (`test_a_line_that_looks_like_a_header_does_not_create_an_entry`) |
| **Statut P3-2** | Corrigé (lot C ; test automatique) | | | `_FileLock` attend `MAIN_THREAD_LOCK_TIMEOUT` (2 s) depuis le thread principal, `LOCK_TIMEOUT` (10 s) ailleurs | `test_error_log_capture.py` (`test_lock_wait_is_shorter_on_the_main_thread`) |
| **Statut P3-3** | Corrigé (lot C ; test automatique, cas non provoqué à la main) | | | `utils.running_qthread_names()` (classes des workers restés actifs) remplace `qthreads_still_running`, qui ne rendait qu'un booléen et n'avait pas d'autre appelant. Avant `os._exit`, `main` les écrit par `error_log.log_forced_exit` (titre `error_log.entry.forced_exit`, « fermeture forcée : traitements en arrière-plan encore en cours »). `CLAUDE.md` mis à jour | `test_error_log_capture.py` (`test_forced_exit_names_the_workers_still_running`, ordre des appels dans `main`) |
| **Statut P3-4** | Corrigé autrement que recommandé (lot C ; test automatique, vérifié dans l'application) — voir C-9 | | | La configuration (`platform.platform()`, versions de Python, PySide6, Pillow, `MosaicView.exe` ou `.py`) est la deuxième ligne de **chaque entrée** (`error_log._environment_line`, titre `error_log.entry.environment`, valeurs calculées une fois par process), donc aussi du mail ; transmise aux process enfants (`_CHILD_TITLE_KEYS`) | `test_error_log_capture.py` (`test_every_entry_gives_the_configuration_on_its_second_line`) |
| **P3-3** | **Fermeture forcée non tracée** : quand un worker ne s'arrête pas, `main` termine par `os._exit` sans noter lequel. | Confirmed | `MosaicView.main`, `utils.qthreads_still_running` | Aucun indice d'un worker non interruptible (réseau, WIA), cause possible d'une fermeture lente | Une entrée « fermeture forcée » listant les classes des workers restés actifs, avant `os._exit` |
| **P3-4** | **Mail sans environnement** : ni version de Windows, ni Python, ni Qt, ni exe/sources. | Confirmed | `error_log_dialog_qt.mail_content` | Le développeur doit les demander | Une ligne en tête du texte copié (`platform.platform()`, versions de Python, PySide6, Pillow, `sys.frozen`), une seule fois, pas dans chaque entrée |

---

## P4 — Améliorations facultatives

- **P4-1 · Fil des dernières actions (corrélation).** Aucune entrée ne dit quelle opération était en cours, sur quel fichier, dans quel panneau, ni si elle avait été annulée ou remplacée. Proposition : une mémoire circulaire des ~20 dernières actions importantes, jamais écrite sur le disque en l'absence d'erreur et jointe à chaque entrée. Exemples : « ouverture panneau 1 : X.cbz », « enregistrement… », « lot CBR→CBZ (12 fichiers) », « opération rotation annulée », « résultat tardif ignoré (doc_generation) ». C'est la seule façon de relier deux opérations simultanées sur deux panneaux sans identifiant d'opération partout. Coût moyen : une fonction, une douzaine de points d'appel (ouverture, enregistrement, fermeture, début et fin d'opération par `begin_operation`/`end_operation`, lots, abandon d'un résultat tardif). Utilité réelle pour les incidents difficiles à reproduire. Les noms de fichiers y passent par `log_text`, et P2-8 s'applique.
  - **Statut** : fait, à la demande de l'utilisateur (tests automatiques, vérifié dans l'application).
  - **Mécanisme** : `error_log.record_action(key, panel=None, **params)` garde dans `_trail` (`collections.deque`, `TRAIL_SIZE` = 20, sous `_trail_lock`) l'heure, le panneau, la clé `error_log.trail.<key>` et ses paramètres. Rien n'est écrit sur le disque. `_trail_text()` rend le bloc « Dernières actions : » (une ligne par action : heure à la milliseconde, `panneau N —` si connu, texte traduit sous `_text`).
  - **Où il apparaît** : `_Journal.write_error` l'insère entre le message de la fenêtre et la pile. `log_qt_message` et `log_forced_exit` l'ajoutent à leur entrée. Pas dans les entrées courtes « même erreur, répétée N fois », ni dans celles des process enfants (fil vide).
  - **Paramètres** : les caractères de contrôle d'un paramètre sont échappés (`_visible`), et le bloc passe par `_clean_body`, comme le reste de l'entrée (profil masqué, P2-8).
  - **Points d'enregistrement** :
    - `PanelWidget._load_files` (`open` ou `add`, avec `describe_paths`) ;
    - `file_close_qt.force_close_file` (`close`) ;
    - `file_operations_qt._write_cbz_with_overlay` (`save`) ;
    - `save_selection_to_folder` (`export`, nombre de pages) ;
    - `BatchClaims.start` (`batch`, nombre de fichiers) ;
    - `AppState.begin_operation` et `end_operation` (`operation_start`, `operation_end`, classe du worker ; une seconde fin du même jeton n'ajoute rien).

    Le numéro du panneau vient du nouvel attribut `AppState.panel_number`, posé par `PanelWidget` (1 ou 2 ; `None` ailleurs).
  - **Non retenus** : l'abandon d'un résultat tardif (`doc_generation`), réparti sur trop de sites pour un gain faible ; la conservation des dernières actions en cas de plantage natif (fil gardé en mémoire, perdu avec le process), proposée puis écartée par l'utilisateur.
  - **Tests** : `test_error_log_capture.py` (4 tests) : bloc dans une entrée, ordre, panneau, nom échappé, 20 dernières seulement ; pas de bloc sans action ; `describe_paths` ; opérations enregistrées avec leur panneau ; présence des cinq points d'enregistrement. Les fixtures remettent `_trail` à zéro.
  - **Vérifié dans l'application** : ouverture d'une BD dans le panneau 2, rotation, redimensionnement, conversion, puis export en échec. L'entrée donne les dix actions dans l'ordre, avec leur heure et leur panneau.
- **P4-2 · Surveillance des gels.** Un `QTimer` réarmant `faulthandler.dump_traceback_later(30, exit=False, file=<fichier de secours>)` donnerait la pile d'un gel de plus de 30 s. Inconvénients : la pile est versée avec l'en-tête « plantage », le minuteur est arrêté par une boîte native ou le glisser-déposer, ce qui donne de faux positifs, et il y a une seule échéance par process. Utilité à démontrer : aucun gel signalé à ce jour. Non recommandé tant qu'un gel réel n'est pas rapporté.
- **P4-3 · Mode de diagnostic détaillé activable par l'utilisateur.** Évalué et **déconseillé**. Le besoin concret qu'il servirait (savoir ce qui précédait l'erreur) est couvert par P4-1 sans action de l'utilisateur, qui devrait sinon reproduire l'incident après coup, ce qui est justement le cas difficile. Il demanderait aussi des centaines de points de traçage, un réglage, son interface et sa traduction dans 46 langues.

---

## Zones examinées sans problème trouvé

- **Mécanisme unique** : aucun `logging`, aucun `print` d'erreur (hormis P1-2), aucun mécanisme concurrent.
- **Récursion et cascade** : `append_entry` rattrape toute exception ; `_Journal.write_error` replie sur `repr(exc)` si la mise en forme échoue ; les crochets appellent toujours le précédent. Une erreur du journal ne peut ni masquer l'erreur d'origine ni empêcher la fermeture.
- **Accès concurrents** : threads et process testés (`test_threads_writing_together_lose_nothing`, `test_two_processes_writing_together_lose_nothing`).
- **Ménage** : par remplacement d'un seul coup (temporaire + `os.replace`), sous le verrou ; un échec laisse l'ancien journal. Fichier abîmé : le texte avant le premier en-tête est ignoré, les octets invalides sont remplacés.
- **Dossier indisponible ou protégé** : `start()` rend `None` et l'application démarre sans journal ; `append_entry` abandonne l'écriture. L'utilisateur n'en est pas averti, ce qui est acceptable : l'avertir à chaque erreur serait pire.
- **Emplacement et droits** : `%APPDATA%\MosaicView\errors`, propre au compte (droits NTFS du profil), hors de `%TEMP%` (purgé par Windows), non effacé par « Effacer le fichier de configuration ».
- **Fichiers de secours** : un par process, cachés, supprimés à la fermeture normale ; vides → supprimés ; ouverts par un process vivant → laissés ; ramassés à trois moments.
- **Erreurs pendant la fermeture** : `aboutToQuit` puis `atexit` ; les crochets restent en place jusqu'au bout.
- **Gravité et bruit** : les annulations, fichiers ignorés et pages illisibles ne sont pas écrits dans le journal des erreurs. L'en-tête distingue « non rattrapée », « signalée » et « plantage ».
- **Textes latins** : en-têtes par `_wt()`, piles sous `latin_texts()` (`test_traces_and_headers_never_use_a_fictional_alphabet`).
- **Exploitabilité** : la fenêtre est accessible depuis deux menus et le mode d'emploi, avec le chemin cliquable, la copie et l'envoi (7 jours, 500 Ko, chemin du journal complet si tronqué). Chaque entrée porte la date, la version et le process. Pour un incident de lot, le journal du lot (`Log_*.txt`) complète le journal des erreurs ; son chemin est donné par le résumé du lot.
- **Workers à opération et threads de lot** : la convention `try: self._run()` / `except Exception: self.cancelled.emit(); raise` envoie la pile au journal (garde-fou `tests/test_check_operation_end.py`) ; `_start_batch_thread._run` relance après `conversion_done`.
- **Sous-processus 7-Zip / UnRAR** : sortie d'erreur lue (`archive_loader._run_and_read`) et reprise dans le message.
- **Marqueurs `# repli :` (88) et `# sans conséquence :` (63)** : contrôlés par `test_check_no_silent_pass.py`. Ils désignent des valeurs de repli sans perte. Les écrire dans le journal serait du bruit, sauf ceux qui cachent un défaut du programme, que P2-3 couvre sans les toucher un par un.

## Fausses pistes écartées

- **Double écriture d'une même erreur** (fenêtre d'erreur dans un `except` puis relance) : aucun cas trouvé.
- **`sys.exc_info()` périmé dans `ErrorDialog`** (fenêtre d'une validation ouverte depuis le bloc `except` d'une autre erreur) : elle écrirait la pile de cette autre erreur, qui reste l'erreur en cours et a un lien avec l'ouverture. Sans conséquence trompeuse trouvée.
- **Exceptions des slots Qt hors du journal** : PySide6 les fait passer par `sys.excepthook` (trace observée lors de l'Audit 7, P2-7).

## Tests existants et manquants

- **Existants** :
  - `tests/test_error_log.py` : en-tête, absence d'écriture sans erreur, crochets chaînés, lecture filtrée, ménage par âge et par taille, threads et vrais process simultanés, fichiers de secours, absence d'alphabet fictif, anciens fichiers, contenu du mail ;
  - `tests/test_audit7_p3.py` : erreur signalée, journal d'un process enfant, appels présents.
- **Manquants** (détaillés dans chaque fiche) :
  - erreur d'un worker et d'un process enfant écrite avec sa pile (P1-1) ;
  - garde-fou AST des `except` qui émettent `str(e)` (P1-1) ;
  - garde-fou contre `print_exc` (P1-2) ;
  - répétitions limitées (P1-3) ;
  - clé API masquée (P2-1) ;
  - message joint (P2-2) ;
  - erreur attendue non écrite / défaut écrit (P2-3) ;
  - `unraisablehook` sans blocage (P2-4) ;
  - exception d'un process enfant (P2-5) ;
  - entrée géante (P2-7) ;
  - chemins du profil (P2-8) ;
  - fausse entrée (P3-1).

  Le gestionnaire de messages Qt (P2-6) ne peut être vérifié qu'à la main. Tous ces tests sont déterministes, sans délai, et ne comparent jamais le texte exact d'une pile.
- **Ajoutés (lot A)** : `tests/test_error_log_capture.py` (nouveau, 24 tests : P1-1, P1-2, P2-1, P2-4, P2-5, dont un vrai process enfant et deux garde-fous AST) ; `tests/test_error_log.py` adapté. Suite complète : 1103 tests passés.
- **Ajoutés (lot B)** : 7 tests dans `test_error_log_capture.py` (P1-3, P2-2, P2-3, P2-7, P2-8, P3-1) ; garde-fou étendu aux listes d'erreurs et aux aides qui écrivent au journal. Adaptés : `test_error_log.py` (compteur de répétitions), `test_audit7_p3.py` (appel de `ErrorDialog`), `test_batch_copy_pages.py` et `test_error_reporting.py` (`_failure_text`). Suite complète : 1110 tests passés.
- **Ajoutés (lot C)** : 5 tests dans `test_error_log_capture.py` (P2-6, P3-2, P3-3, P3-4, ordre des appels dans `main`). Suite complète : 1115 tests passés.
- **Ajoutés (P4-1 et C-12)** : 5 tests dans `test_error_log_capture.py` (dernières actions ; heures à la milliseconde et lecture des anciennes entrées). Suite complète : 1120 tests passés.
- **Ajoutés (second chemin de C-7)** : `tests/test_viewer_closed_image.py` (2 tests). Suite complète : 1122 tests passés.
- **Toujours manquant** : l'export vers un dossier (C-5) n'a pas de test automatique, la fonction ouvrant des fenêtres Qt ; il est vérifié à la main.

## Plan de mise en œuvre recommandé

**Corrections nécessaires** :
1. **Lot A — erreurs perdues** : P1-1 avec P2-1 (indissociables), P1-2, P2-4 (avec le drapeau anti-réentrance), P2-5.
2. **Lot B — fiabilité et contexte** : P1-3, P2-2, P2-3, P2-7, P2-8, P3-1.
3. **Lot C — compléments** : P2-6 (Qt), P3-2, P3-3, P3-4.

**Améliorations facultatives** : P4-1 (le plus utile des trois) ; P4-2 et P4-3 non recommandés en l'état.

| Amélioration | Utilité | Coût relatif |
|---|---|---|
| P1-1 + P2-1 | Très haute | Moyen (≈ 20 sites, une fonction) |
| P1-2, P2-4, P2-5 | Haute | Faible |
| P1-3 | Haute (protège tout le reste) | Faible |
| P2-2 | Haute | Très faible |
| P2-3 | Moyenne à haute | Moyen (liste des erreurs attendues, ≈ 30 boucles) |
| P2-7, P3-1, P2-8 (masquage) | Moyenne | Très faible |
| P2-8 (texte d'avertissement) | Moyenne | Faible (une clé, 46 langues) |
| P2-6 | Moyenne | Faible (test manuel seulement) |
| P3-2, P3-3, P3-4 | Faible | Très faible |
| P4-1 | Moyenne à haute | Moyen |

---

## Constats ajoutés pendant les corrections

| N° | Constat | Correction |
|---|---|---|
| **C-1** | Relevé en écrivant le test de P2-5 : dans un process `multiprocessing`, une exception qui sort de la fonction cible est rattrapée par `BaseProcess._bootstrap`, qui l'écrit sur la sortie d'erreur du process ; `sys.excepthook` n'est jamais appelé. La correction recommandée par la fiche P2-5 n'aurait rien écrit. | Décorateur `error_log.logged_child_process` (voir P2-5). |
| **C-2** | Régression du lot A, relevée par la suite de tests (`test_operation_running.py::test_failed_addition_does_not_drop_the_next_ones`) : la première version de `log_exception` ne faisait rien sans journal en place, y compris l'affichage dans le terminal que `print_exc` assurait. En mode développement sans journal, la pile d'un ajout différé en échec n'apparaissait plus nulle part. | `log_exception` affiche la pile dans le terminal dans tous les cas, et ne l'écrit dans le journal que s'il est en place. Test existant inchangé. |
| **C-3** | Relevé en traduisant les nouveaux titres : le mot « Python » n'était protégé ni dans `conversion_tools/convert_piqad_csur.py` ni dans `convert_tengwar_csur.py` (`PRESERVE_RE`), ni admis par `conversion_tools/klingon/check_tlh.py` (`ALLOWED`). Il aurait été en partie transcrit dans les variantes pIqaD et tengwar. | Ajouté aux trois listes. Les variantes CSUR régénérées ne changent que sur les 4 nouvelles clés. |
| **C-4** | Relevé par la vérification des traductions : en lituanien et en letton, « exception ignorée par Python » plaçait « Python » devant le participe, sans cas (`Python ignoruota išimtis`). | Relative, sans déclinaison du nom : `išimtis, kurią ignoravo Python`, `izņēmums, ko ignorēja Python`. |

| **C-5** | Relevé en testant P2-2 dans l'application. L'export d'une seule page ouvrait la boîte native « Enregistrer sous » (`_get_save_filename`). Pour une boîte d'enregistrement native, Qt active toujours `FOS_NOREADONLYRETURN`, sans option pour le retirer : Windows refuse alors lui-même un fichier en lecture seule (« Ce fichier est en lecture seule. Essayez un nom de fichier différent. ») et ne rend jamais le nom. MosaicView n'apprenait rien du refus, et le comportement différait de l'export de plusieurs pages. | Corrigé à la demande de l'utilisateur : `file_operations_qt.save_selection_to_folder` demande toujours un dossier (`QFileDialog.getExistingDirectory`), même pour une seule page. MosaicView écrit lui-même chaque fichier sous le nom de sa page (`windows_safe_relpath`, `unique_names`, `safe_join`), pose sa propre question avant de remplacer un fichier existant (`ExistingFilesDialog`) et affiche sa fenêtre d'erreur en cas de refus, écrite au journal. La branche propre à une page est supprimée, avec ses imports (`windows_safe_component`, `same_image_format`), toujours employés ailleurs. On ne peut plus renommer la page au moment de l'export. Vérifié à la main, pas de test automatique (fenêtres Qt). |
| **C-6** | Relevé en appliquant P2-3 : plusieurs tests exécutent les lecteurs d'archive hors de leur module, en extrayant leurs fonctions par AST dans un espace de noms construit à la main (`test_7z_member_extraction.py`, `test_altered_pages.py`, `test_archive_member_reading.py`, `test_batch_metadata_comicinfo.py`, `test_batch_metadata_save.py`). Une classe d'exception définie dans `archive_loader.py` y aurait été introuvable (`NameError`). | `ArchiveRefusedError` et `ArchiveToolError` sont définies dans `archive_names.py` (sans Qt) et importées par les lecteurs au point où ils les lèvent, comme `_check_member_size` importe déjà `format_file_size`. Ces tests sont inchangés. |
| **C-7** | Hors périmètre, relevé en lisant le journal réel de l'utilisateur : `ValueError: Operation on closed image` dans `image_viewer_qt._display_single_page` (`img.copy()`), en changeant de page à la molette dans la visionneuse (`navigate` appelée deux fois de suite). | À examiner à part, d'après le rapport initial. **Après vérification** : même erreur et même chemin que l'Audit 8, C-4 (fenêtre GIF animé qui fermait l'image d'une page affichée par la visionneuse), corrigé depuis. L'entrée du journal date des essais de l'Audit 8, avant la correction (erreur à 15 h 03, correction commitée à 17 h 37 le même jour). Very likely ; aucune nouvelle occurrence. **Vérification active, à la demande de l'utilisateur** : la fenêtre GIF ne ferme plus que ses propres copies (`copy["img"] = None` pour une copie qui a des bytes) ; les autres fermetures d'une image de page sont sans danger (`free_image_memory` remet `img` à `None`, `image_ops` ne ferme que des images créées sur place). **Second chemin trouvé, d'une autre nature** : la visionneuse est non modale et ne tient pas compte d'une opération en cours, et un traitement lancé depuis la mosaïque (rotation, redimensionnement, redressage, découpage, conversion) ferme l'image décodée de la page dans son thread (`rotate_entry_data` : `img.close()` avant d'y placer la nouvelle). Si la visionneuse affiche cette page au même instant, entre la lecture de l'image et sa copie dans `_display_single_page` (de l'ordre de la milliseconde), la copie échoue. Effet limité (affichage raté une fois, page intacte), Possible. **Corrigé** : la copie est protégée ; sur une image fermée, la visionneuse décode une image à elle depuis les bytes de la page (`entries.open_page_image`), sans jamais écrire dans la page, que le traitement est peut-être en train de remplir (l'effacer ferait échouer sa fin). La fin du traitement rafraîchit déjà la visionneuse (`refresh_image_viewers_after_external_undo_redo`). Tests : `tests/test_viewer_closed_image.py` (2 tests, lecture du code : repli présent, aucune écriture dans la page) ; le croisement lui-même ne peut être provoqué ni par un test ni à la main. Essai manuel sans régression (navigation, zoom, plein écran, page animée, rotation de toute la BD pendant le défilement dans la visionneuse). |
| **C-8** | Hors périmètre, relevé au même endroit : `RuntimeError: Internal C++ object (_ImageWorker) already deleted` dans `comicvine_dialog_qt._park_running_worker` (`worker.isRunning()`), appelée par `_on_close` à la fermeture de la fenêtre ComicVine. Le worker de couverture était déjà détruit côté Qt. | À examiner à part, d'après le rapport initial. **Après vérification** : déjà corrigé par l'Audit 8, C-11. `_park_running_worker` commence aujourd'hui par `shiboken6.isValid(worker)` ; l'entrée du journal est antérieure à cette correction. Confirmed par le code. |
| **C-9** | Relevé par l'utilisateur à la relecture du lot C : la première correction de P3-4, conforme à la recommandation de la fiche, ne mettait la configuration qu'en tête du texte copié pour le mail. Le journal lui-même, lu dans la fenêtre ou ouvert dans le Bloc-notes, ne la donnait pas. | Corrigé : la configuration est la deuxième ligne de chaque entrée (voir P3-4). La ligne propre au mail (`error_log_dialog_qt.environment_line`) est supprimée : le mail reprend les entrées. |
| **C-10** | Relevé par l'utilisateur pendant le lot C, hors périmètre : dans les menus « À propos » (barre de menus et menu contextuel du canvas vide), « Ouvrir le journal d'erreurs » était placé parmi les commandes de don et de contact. | Corrigé : juste après « Changelog », avant le séparateur (`menubar_qt`, `context_menus_qt`). Vérifié dans l'application. |
| **C-11** | Relevé en traduisant les titres du lot C : « Pillow », « PySide6 » et « Qt » n'étaient protégés ni dans `convert_piqad_csur.py` ni dans `convert_tengwar_csur.py`, ni admis par `check_tlh.py` (PySide6). « Qt » ne peut pas être protégé tel quel : la suite de lettres apparaît dans des mots klingons (`QaQtaH`). | Ajoutés aux listes, « Qt » en mot entier seulement (`\bQt\b`). Aucune valeur existante n'emploie ces noms : seules les nouvelles clés changent dans les variantes CSUR. |
| **C-12** | Relevé par l'utilisateur après P4-1 : l'heure des entrées et des dernières actions était à la seconde. Deux actions d'une même seconde (début et fin d'une opération courte) ne se départageaient que par leur ordre, et l'heure de l'erreur ne pouvait pas être comparée finement à celle de la dernière action. | Corrigé : en-tête et dernières actions à la milliseconde (`error_log._milliseconds`). `_HEADER_RE` accepte l'en-tête avec ou sans millisecondes : les entrées déjà écrites restent lues (fenêtre, ménage, mail). Test `test_times_are_given_to_the_millisecond_and_old_entries_still_read`. Vérifié dans l'application. |

**Traductions** :
- Lot A : 4 nouveaux titres d'entrées (`error_log.entry.caught`, `unraisable`, `pdf_error`, `pdf_uncaught`).
- Lot B : `error_log.entry.repeated` et `error_log.privacy_note`. En arménien, deux phrases étaient séparées par un point latin au lieu de la fin de phrase arménienne (`:`), avec majuscule à la suivante ; corrigé à la vérification.
- Lot C : `error_log.entry.qt_message`, `forced_exit` et `environment`. En arabe, « الإعداد » (le réglage) remplacé par « التكوين » (la configuration) à la vérification.
- P4-1 : le bloc `error_log.trail` (10 clés). Le contrôle sindarin a refusé un pluriel construit (`cerdh`), remplacé par la forme attestée `gerth` (pluriel de `carth`, « action »). À la vérification, le mot « panneau » a été aligné sur celui que l'application emploie déjà dans 7 langues (grec, estonien, croate, islandais, maltais, slovène, vietnamien).

Chaque fois, en français puis dans les 42 autres fichiers de langue. Les langues fictives sont passées par leurs chaînes de contrôle, et les mots retenus ont été ajoutés à leurs lexiques. Toutes ces clés ont été vérifiées dans toutes les langues (mode « par clés » de `verify-translation`).

## Corrections restant à faire

Lots A, B et C faits, ainsi que P4-1 : tous les constats P1 à P3, P4-1, C-1 à C-6 et C-9 à C-12. C-7 et C-8 étaient déjà corrigés par l'Audit 8 ; le second chemin de C-7 est corrigé. Restent, non retenus :
1. P4-2 (surveillance des gels) et P4-3 (mode diagnostic détaillé), non recommandés.
2. La conservation des dernières actions en cas de plantage natif (fichier écrit au fil des actions, versé au démarrage suivant), proposée puis écartée.

---

# Audit 10 — Qualité, pertinence et couverture réelle de la suite de tests (version 1.9.1)

- **Période** : octobre 2026. **Rapport initial** présenté avant toute modification ; corrections ensuite, P0 d'abord, puis les constats annexes, chacune validée par l'utilisateur (suite complète passée, essais dans l'application).
- **Objet** : dernier audit de la série. Il ne cherche pas des bugs de l'application, mais ceux que la suite de tests **ne détecterait pas** : couverture du code, des comportements, des états et transitions, capacité réelle à révéler une régression. Il s'appuie sur les sections « tests manquants » des Audits 1 à 9.
- **Méthode** : analyse statique. Lecture de `tests/` (86 fichiers, environ 890 fonctions de test hors paramétrage), de `conftest.py`, `run_tests.py`, `requirements-dev.txt`, et du code réellement exécuté par chaque test (import direct, ou fonctions extraites par AST et exécutées dans un espace de noms monté à la main). Deux scans AST en lecture seule de `modules/qt/`, sans Qt : modules exercés par au moins un test fonctionnel ; vérificateur du garde-fou anti-singleton appliqué à tous les modules. Aucun outil de couverture (`pytest-cov`) ni de mutation n'est configuré : la couverture est estimée module par module, et la mutation raisonnée (« ce test échouerait-il si l'on retirait telle ligne ? »). Aucun test lancé par Claude (règle de `CLAUDE.md`) ; l'utilisateur a passé la suite à chaque étape.
- **Code de référence** : MosaicView 1.9.1 (dépôt au commit `20aa1ad`), Python 3.11, pytest 8, PySide6.

## Executive summary

| Priorité | Constats | Certitude | Statut |
|---|---|---|---|
| **P0** — aucun test contre une perte de données | 5 | 5 Confirmed (aucun test ni garde-fou, vérifié par lecture) | Tous corrigés (tests et garde-fous ajoutés) |
| **P1** — risque important non couvert | 7 | 6 Confirmed, 1 Possible | Tous corrigés (tests et garde-fous), dans un second temps, après les P0 |
| **P2** — fonctionnalité insuffisamment testée | 8 | Confirmed | Tous corrigés (tests) |
| **P3** — robustesse des tests | 6 | 4 Confirmed, 2 Very likely | P3-1 à P3-5 corrigés ; P3-6 accepté |
| **P4** — maintenabilité | 4 | — | Non corrigés au moment du rapport ; tous corrigés ensuite (P4-4 en 1.10.0, voir la section P4) |
| **Constats ajoutés pendant les corrections** (code de l'application) | 9 | 8 Confirmed, 1 Very likely | Tous corrigés |

**État général** : la suite (1122 tests au début de l'audit, 1424 à la fin) repose sur deux piliers solides — des tests unitaires de modules purs (écriture atomique, lecteurs d'archives, conservation des propriétés d'image, ComicInfo.xml, base de la Bibliothèque, cœur d'Annuler/Refaire, journal des erreurs, registre des lots, noms hostiles) et des garde-fous AST qui imposent les règles d'architecture de `CLAUDE.md`. Ce qui manquait presque entièrement : **l'orchestration**, c'est-à-dire l'enchaînement « écrire → contrôler → remplacer ou supprimer », les fins différées, les fins de workers, la fermeture pendant une opération, tout ce qui vit dans les modules Qt. Au début de l'audit, 67 modules sur 122 (environ 30 000 lignes sur 82 000) n'étaient exercés par aucun test fonctionnel, seulement par les garde-fous ; les grands modules (`file_operations_qt`, `batch_dialogs_qt`, `panel_widget`, `image_viewer_qt`, `library_window`) ne l'étaient que pour une à trois fonctions chacun.

**Bugs critiques qui pouvaient passer malgré la suite** (avant correction) : suppression d'un original sans relecture du CBZ produit (conversion depuis un panneau, Bibliothèque) ; source supprimée par une boucle de lot après un échec de contrôle ; perte du commentaire d'archive à l'enregistrement d'un panneau ; écrasement de modifications faites ailleurs ; enregistrement d'un document fermé pendant la chaîne de validation.

**Causes communes** :

| Cause | Constats |
|---|---|
| Logique critique dans une fonction imbriquée ou une méthode de fenêtre Qt, inexécutable hors Qt | P0-1, P0-2, P1-4, P1-5, P2-3 (même cause que les « toujours manquants » des Audits 1 à 8) |
| Garde-fou AST qui vérifie la **présence** d'un appel, pas son **ordre** ni son **chemin** | P0-1, P0-2, P1-2 |
| Test qui remplace par un faux le code qu'il prétend protéger | P0-3 |
| Contrôles de contexte (`doc_generation`, identité du worker) dispersés, sans fonction commune testable | P1-1 (même cause que l'Audit 4, P4-2) |
| Espace de noms des fonctions extraites monté à la main, sans contrôle des dépendances | P3-3 (relevé par l'Audit 1, jamais traité) |

**Ce qui est solide** : voir [Tests qui protègent réellement](#tests-qui-protègent-réellement). La suite est déterministe (une seule course réelle, rendue déterministe par une barrière), sans réseau réel, bien isolée (`APPDATA` redirigé, garde-fou `test_check_tests_isolated.py`), et les garde-fous récents s'auto-contrôlent.

---

## P0 — Absence de test contre une perte de données

### P0-1 · La relecture avant suppression de l'original, dans les conversions depuis un panneau, n'était protégée par rien

- **Certitude** : Confirmed · **Gravité** : haute · **Statut** : Corrigé (garde-fou).
- **Code** : `file_operations_qt.py` → `save_as_cbz` (fermeture `_after_save_as`), `_write_apply_new_names` (fermetures `_after_cbz_converted`, `_after_pdf_converted`) ; `library_window.py` → `LibraryWindow._convert_file_to_cbz` ; garde-fou `tests/test_check_atomic_file_writes.py`.
- **Constat** : la suppression de l'original dépend d'un appel à `verify_written_cbz(nouveau, nombre)` juste avant `_safe_delete`. Aucun test n'exécutait ces fermetures (imbriquées dans des fonctions qui ouvrent des fenêtres Qt). Le garde-fou ne déclarait pour `_write_zip_with_progress` que la nature « remplace » (`_write_document_unlocked`) : la nature « neuf » (relecture avant suppression) n'y figurait pas pour les trois chemins de `file_operations_qt`. Pour la Bibliothèque, `_check_problem(func, "neuf")` contrôlait la **présence** d'une relecture dans la fonction, jamais qu'elle **précède** la suppression.
- **Mutations non détectées** : retirer la ligne `verify_written_cbz(...)` d'une des trois fermetures ; placer la relecture après `_safe_delete` dans `_convert_file_to_cbz`.
- **Comportement attendu** : l'original n'est supprimé qu'après la relecture réussie du CBZ ; sinon il est gardé et le document repasse à « modifié » (`_mark_save_unverified`).
- **Correction** : règle 4 de `test_check_atomic_file_writes.py`. Pour chaque fichier de `SOURCE_DELETERS` (panneaux, Bibliothèque, lots, import de métadonnées), toute suppression de la source d'une conversion — mise à la Corbeille (`_safe_delete`, `safe_delete`, `send_to_trash`, `callbacks['safe_delete_file']`) ou `os.remove` du même chemin — doit être **précédée**, dans la fonction la plus proche, d'une relecture. Le test vérifie aussi que son scan voit toujours au moins le nombre attendu de suppressions (18), et un auto-contrôle (`test_reread_rule_detects_a_missing_or_late_check`) prouve qu'il détecte une relecture absente ou tardive. La suppression des bases de la Bibliothèque (`_on_delete_accepted`) est écartée par `NOT_A_CONVERSION`.
- **Complété en 1.10.0** : la fonction pure « relire puis supprimer la source » existe et est testée fonctionnellement (`converted_cbz.reread_then_delete_source`, `test_converted_cbz.py`) ; les fermetures du panneau et de la Bibliothèque l'appellent (voir P4-4).
- **Renvoi** : Audit 2, tests toujours manquants (« relecture avant suppression dans les fins différées »).

### P0-2 · Six boucles de lot qui suppriment ou remplacent des fichiers n'étaient jamais exécutées

- **Certitude** : Confirmed · **Gravité** : haute · **Statut** : Corrigé (tests).
- **Code** : `batch_dialogs_qt.py` → `_run_cbr_conversion`, `_run_cb7_conversion`, `_run_cbt_conversion`, `_run_img_conversion`, `_run_imgs_to_single_cbz`, `_run_recompress`.
- **Constat** : seule `_run_pdf_conversion` était exécutée de bout en bout (`test_error_reporting.py`), sur le seul chemin « process PDF mort ». Les briques (`_copy_pages_to_cbz`, relecture, `_interruptible_zip_writer`, `BatchClaims`) étaient testées une à une, jamais leur enchaînement. Le garde-fou des appelants de l'écrivain des lots se contentait d'**une** des deux natures (relecture ou contrôle de structure), présente **n'importe où** dans la fonction.
- **Mutations non détectées** : retirer le `continue` après un échec de relecture (source supprimée alors que le CBZ a été jugé abîmé) ; inverser `is_permanent` ; supprimer la source dans la branche « fichier mal nommé, simple renommage » ; remplacer l'original avant le contrôle dans `_run_recompress` ; ne plus signaler une archive vide.
- **Correction** : `tests/test_batch_loops.py` (nouveau). Les six boucles et leurs aides sont extraites par `tests/ast_loader.py` et exécutées **dans leur vrai thread de lot**, sur de vrais fichiers ; seules les fenêtres (progression, résumé), les signaux Qt et les lecteurs RAR et 7z (en mémoire : `rarfile` n'écrit pas de RAR, la lecture 7z a ses propres tests) sont remplacés, et `modules.qt.archive_loader` par un module contenant ses vraies fonctions de lecture et de taille. Cas couverts : succès (CBZ relu identique, pages dans l'ordre, source à la Corbeille ou supprimée définitivement), relecture en échec, page illisible, archive vide, format inconnu, suppression refusée (CBZ gardé, erreur au journal du lot), annulation entre deux fichiers (le suivant intact, réservations libérées), fichier mal nommé (renommé, rien de supprimé), ordre de deux chapitres et homonymes ; recompression (membres homonymes et commentaire gardés, CBZ déjà au bon niveau intact, original gardé si le contrôle échoue, archive non-CBZ ignorée, ZIP nommé `.cbr` renommé puis recompressé).
- **Toujours manquant** : chemin de succès et page manquante du lot PDF (Audit 1, P0-2 et P1-8) — le banc de `test_error_reporting.py` le permet, non fait.

### P0-3 · Le cœur réel de l'enregistrement d'un panneau n'était jamais exécuté

- **Certitude** : Confirmed · **Gravité** : haute · **Statut** : Corrigé (tests).
- **Code** : `file_operations_qt.py` → `_write_document_with_progress`, `_write_document_unlocked`, `_write_zip_with_progress`, `_zip_comment`, `_bytes_with_entry_dpi`, `_DocumentChangedDuringSave`.
- **Constat** : `test_operation_running.py` (`_document_writer`) **remplace** `_write_document_unlocked` par un lambda : il teste le verrou autour de l'écriture, pas l'écriture. `test_altered_pages.py` ne vérifiait que la présence de l'appel `forget_altered_pages`. Le commentaire d'archive n'était testé que pour les écrivains des lots et de l'import de métadonnées, jamais pour Enregistrer ou Enregistrer sous.
- **Mutations non détectées** : `comment = b""` (métadonnées ComicBookInfo perdues à chaque enregistrement) ; retirer la condition `whole_document` autour de `forget_altered_pages` (enregistrer une sélection effacerait la marque des pages altérées du document) ; retourner `True` au lieu de `history_top(state) is top_before` ; retirer le contrôle de `doc_generation` après l'écriture.
- **Correction** : `tests/test_panel_save_write.py` (nouveau, 11 tests), avec les vraies `replace_file_atomically`, `check_written_cbz_structure` et `cbz_members`, et un vrai `AppState`. Vérifié sur le fichier produit, relu : pages, ordre, dossiers ignorés, homonymes sous des noms distincts, DPI ; commentaire d'archive recopié au même endroit comme dans un autre fichier, absent pour une sélection ; document fermé (pages vidées) ou remplacé pendant l'écriture → `_DocumentChangedDuringSave`, fichier existant intact, aucun temporaire ; page sans données refusée ; action enregistrée dans l'historique pendant l'écriture → document non déclaré enregistré ; marque des pages altérées retirée seulement quand tout le document est écrit dans son fichier.

### P0-4 · La réécriture d'un fichier modifié ailleurs n'était pas testée

- **Certitude** : Confirmed · **Gravité** : haute · **Statut** : Corrigé (tests et garde-fou).
- **Code** : `file_operations_qt._confirm_if_changed_on_disk`, `utils.file_signature`, `state.disk_signature`.
- **Constat** : seule protection contre l'écrasement des modifications d'un autre panneau, de la Bibliothèque, de l'import de métadonnées en lot ou d'un autre programme ; aucun test ne l'exécutait.
- **Mutations non détectées** : remplacer la condition de comparaison par `True` ; oublier `state.disk_signature = file_signature(...)` après un enregistrement (question à tort, ou plus de question au suivant).
- **Correction** : `tests/test_changed_on_disk.py` (nouveau, 8 tests), fenêtre de question remplacée par une fausse (`sys.modules`) : fichier inchangé ou document sans signature → écriture sans question ; fichier réécrit ailleurs → question, « Non » par défaut, nom du fichier dans le message ; Oui écrit, Non abandonne ; une seule réponse prise en compte ; Oui après la fermeture du document abandonne ; deux panneaux sur le même fichier. Garde-fou AST : toute écriture du document entier (`_write_document_with_progress`, `_write_cbz_with_overlay` sans `entries`) est suivie, dans la même fonction, de la mise à jour de `state.disk_signature`.
- **Renvoi** : Audit 1, P0-6 (test toujours manquant).

### P0-5 · La chaîne de validation de l'enregistrement n'était pas testée, alors que c'est une fonction pure

- **Certitude** : Confirmed · **Gravité** : haute · **Statut** : Corrigé (tests).
- **Code** : `file_operations_qt._run_validation_chain`, `_finish_apply_new_names`, `_mark_save_unverified`.
- **Constat** : la docstring de `_run_validation_chain` décrit la perte : document fermé pendant une étape → la suite enregistrerait l'état vidé (ou le document suivant). Aucune des trois fonctions n'était appelée par un test.
- **Mutations non détectées** : retirer `if _document_changed(): return` ; `_done(True)` au lieu de `_done(saved)` ; retirer le contrôle de génération de `_mark_save_unverified`.
- **Correction** : `tests/test_save_validation_chain.py` (nouveau, 12 tests) : étapes en ordre, arrêt sur un refus, document fermé ou remplacé pendant une étape, réponse donnée plus tard puis après la fermeture ; document marqué enregistré seulement si son contenu est celui écrit (page ajoutée, octets remplacés, document fermé → non) ; relecture en échec → document repassé à « modifié », historique compris, sauf si le document a changé.

---

## P1 — Risques importants non couverts

Constats du rapport initial (non corrigés à ce moment-là : l'utilisateur avait demandé les P0 d'abord). Corrections appliquées dans un second temps : voir [Corrections des P1](#corrections-des-p1) sous le tableau.

| N° | Système | Constat | Certitude | Piste |
|---|---|---|---|---|
| **P1-1** | Fins de workers | Environ 90 contrôles `doc_generation` / identité du worker dans les fins de workers (`image_transforms_qt`, `conversion_dialogs_qt`, `resize_dialog_qt`, `deskew_qt`, `merge_dialog_qt`, `web_import_qt`, `scan_dialog_qt`, `pdf_loading_qt`, `import_merge_qt`, `comicvine_update_check_qt`) sans test fonctionnel ; seuls `AppState.run_when_idle` et le retour en arrière des macros les exercent. Retirer `if state.doc_generation != doc_generation: return` d'une fin de rotation n'est détecté par rien. | Confirmed | Contexte capturé au lancement avec `still_valid()` (Audit 4, P4-2), testé avec des appels dans un ordre inattendu, puis garde-fou AST des slots de fin |
| **P1-2** | Double panneau | `test_check_no_deferred_singleton.py` ne scanne que 2 fichiers (`SCANNED_FILES`), alors que 51 modules lisent le singleton. Le même vérificateur, appliqué à tout `modules/qt/`, trouve 28 lectures non reconnues, la plupart légitimes (point d'entrée synchrone, forme ternaire `state if state is not None else …` non reconnue). La forme acceptée `callbacks.get('state') or _state_module.state` garde un repli silencieux sur le singleton. | Confirmed | Scan de tout `modules/qt/`, forme ternaire reconnue, liste blanche justifiée des points d'entrée synchrones |
| **P1-3** | Fermeture pendant une opération | `utils.register_cancel_on_close` / `cancel_operations_on_close` (pures) jamais testées ; aucun garde-fou qu'un `begin_operation` s'accompagne d'une inscription, ni que chaque sous-classe de `QThread` expose un attribut d'annulation reconnu par `stop_running_qthreads`. | Confirmed | Tests unitaires sur un faux canvas ; garde-fou AST |
| **P1-4** | Restaurer l'original | Trois implémentations (`effects_tool_qt.perform_restore_effect`, `color_depth_tool_qt`, `image_mode_tool_qt`), aucune testée : une rotation faite après l'effet puis avant la restauration disparaît (octets capturés avant l'effet) — voulu ou non, rien ne le fixe ; `<Pages>`, marque altérée, page déplacée non vérifiés. | Possible (comportement non fixé) | Décider du comportement attendu, puis extraire la décision |
| **P1-5** | Visionneuse + suppression ou déplacement de pages | `ImageViewer._sync_with_document` (fermeture quand la page affichée disparaît) non testée ; `_PageWorkStore`, lui, l'est. Renvoi Audit 2. | Confirmed | Extraire la décision « page encore présente » |
| **P1-6** | Commandes bloquées pendant une opération | `test_blocked_commands_exist` vérifie seulement que les clés existent ; le filtre réel de `PanelWidget` et les suites différées qui relisent `operation_running()` ne sont pas testés. Renvoi Audits 2 et 3. | Confirmed | Extraire la décision du distributeur de commandes |
| **P1-7** | Déplacement entre panneaux | `MosaicCanvas._on_inter_panel_drop` : seul `_copy_entry` est testé ; ni le retrait de la source après copie, ni le refus pendant un chargement (Audit 3, P1-4). | Confirmed | Extraction AST de la décision |

### Corrections des P1

Tous corrigés par des tests et des garde-fous, sans refonte du code de l'application (la fonction commune `still_valid()` proposée pour P1-1 n'a pas été écrite : les tests portent sur le code tel qu'il est). Pour exécuter des méthodes de classes Qt sans Qt, `tests/ast_loader.py` a reçu `load_methods(module, classe, méthodes, **dépendances)` (classe réduite à ces méthodes, que le test hérite pour fournir le reste de l'objet) et l'extraction des affectations annotées.

- **P1-1 et P1-3** — **Statut** : Corrigé. `tests/test_operation_lifecycle.py` (nouveau, 10 tests) exécute la vraie fin de la rotation et du miroir (`image_transforms_qt._run_transform`) avec un faux worker dont le test émet lui-même les signaux, dans l'ordre voulu : fin normale ; annulation, y compris après la dernière page ; fermeture du fichier pendant le traitement (`cancel_operations_on_close` puis changement de `doc_generation` : ni rollback ni point d'historique dans le document suivant, opération terminée, worker libéré) ; résultat d'un document remplacé sans annulation, ignoré ; erreur dans la fin, opération quand même terminée ; et les aides `register_cancel_on_close`, `unregister_cancel_on_close`, `cancel_operations_on_close`. `tests/test_check_operation_close.py` (nouveau, 5 tests) : chaque fonction qui appelle `begin_operation` inscrit son annulation et compare `doc_generation` (attribut ou `getattr(state, 'doc_generation', …)`, forme employée par `macro_engine.run_macro_on_entries`), sauf l'écriture d'un enregistrement (`NOT_CANCELLABLE_OPERATIONS`, raison donnée) ; chaque `QThread` de `modules/qt/` expose une convention d'annulation reconnue par `utils.stop_running_qthreads`, ou figure dans `NON_INTERRUPTIBLE` avec sa raison (15 workers : réseau, WIA, `PdfProbe`, impression, lecture d'un seul fichier du lot de métadonnées) ; listes jamais périmées ; conventions du test identiques à celles de `stop_running_qthreads`. Les autres fins de workers (conversion, redimensionnement, redressage, jointure, import web, numérisation, PDF) restent couvertes par le seul garde-fou, pas par un test de séquence.
- **P1-2** — **Statut** : Corrigé. `test_check_no_deferred_singleton.py` réécrit (7 tests) : tout `modules/qt/` (122 fichiers), quel que soit le nom d'import du module `state` (`_state_module`, `_st`…), et tout `from modules.qt.state import state` ; formes sûres reconnues (`x or singleton`, `if state is None`, `x if … else singleton`, `.dark_mode`, réglage de toute l'application) ; les autres lectures admises seulement dans `ALLOWED`, chacune avec sa raison (commandes exécutées tout de suite sur le panneau actif, sauvegarde et restauration du singleton, thème), liste jamais périmée ; auto-contrôles (lecture nue, lecture dans une suite différée, autres alias). Une lecture inutile du singleton, dans un code exécuté par les threads de chargement, a été supprimée au passage (C-5).
- **P1-4** — **Statut** : Corrigé (tests). Décision de l'utilisateur : « Restaurer l'original » rend la page d'avant **toute** modification par l'outil, pas un Annuler supplémentaire ; une retouche faite ensuite par un autre outil disparaît aussi (récupérable par Annuler, la restauration étant une étape de l'historique). `tests/test_restore_original.py` (nouveau, 22 tests, les trois outils) : retour aux octets d'avant le premier changement, même après un autre outil ; nouvelle étape d'historique, Annuler revenant à la version modifiée ; original oublié ensuite ; bonne page après une insertion, rien pour la page qui a pris sa position ; aucune étape pendant la lecture d'une macro ; rien sans original ; effet choisi oublié.
- **P1-5** — **Statut** : Corrigé (tests). `tests/test_viewer_document_sync.py` (nouveau, 7 tests) : visionneuse fermée sans question quand sa page disparaît ; même page suivie après une insertion ou une suppression avant elle, jamais celle qui a pris sa position ; pas de réaffichage pendant un outil actif ; seulement le nom remis à jour sinon ; seules les visionneuses du document prévenues, une visionneuse détruite oubliée.
- **P1-6** — **Statut** : Corrigé (tests). `tests/test_operation_running.py` (4 nouveaux) : chacune des 121 clés de `build_menubar_callbacks` est classée, bloquée (`BUSY_BLOCKED_COMMANDS`) ou libre (`FREE_WHILE_BUSY`, par motif) — une nouvelle commande non classée fait échouer le test ; vrai `PanelWidget._build_menubar_callbacks` exécuté : commande bloquée sans effet et grisée (`mv_blocked`) pendant une opération, exécutée sur son propre panneau, singleton rendu ensuite, opération de l'autre panneau sans effet ici.
- **P1-7** — **Statut** : Corrigé (tests). Le dépôt est traité par `PanelWidget._on_inter_panel_drop` (la fiche citait `MosaicCanvas`, qui ne fait que le transmettre). `tests/test_inter_panel_move.py` (nouveau, 8 tests) : pages retirées de la source et insérées dans l'ordre, copies indépendantes, sélectionnées, point d'historique des deux côtés ; refus complet pendant une opération sur l'un des documents ou un chargement dans la cible ; second ComicInfo.xml renommé `ComicInfo_0002.xml` ; position hors limites ramenée à la fin ; source vidée sans fichier non marquée modifiée.

---

## P2 — Fonctionnalités insuffisamment testées

Constats du rapport initial ; corrections appliquées dans un troisième temps, après les P1 et les P3 : voir [Corrections des P2](#corrections-des-p2) sous le tableau.

| N° | Système | Lacune | Test proposé |
|---|---|---|---|
| P2-1 | ComicVine | `comicvine_scraper._get_json` (nouvelles tentatives, 401/403, `status_code`, JSON inattendu) et `_redact_api_key` (règle de sécurité n° 2 de `CLAUDE.md`) jamais testés ; seul le masquage du journal l'est | Faux module `_requests`, `time.sleep` remplacé ; clé absente du message affiché |
| P2-2 | Redressage | `deskew.detect_skew_angle`, `deskew_entry_data`, `straighten_geometry.line_to_correction` (signe de l'angle) sans aucun test | Angle connu → correction attendue ; format, ICC, EXIF gardés |
| P2-3 | Conversion de format, découpe, redimensionnement, recadrage, GIF, ICO | Logique dans les fenêtres Qt (Audit 1, P0-5 ; Audit 5, P1-6, P1-9) | Extraire les fonctions d'encodage |
| P2-4 | Ajout d'une archive | `ImportMergeWorker.run` jamais exécuté (Audit 6, C-3) | Extraction AST comme pour `LoadWorker` |
| P2-5 | Bibliothèque | Conversion et réécriture du ComicInfo.xml dans `LibraryWindow` : seulement le garde-fou (`library_db` est bien couvert) | Extraction de la fin de conversion |
| P2-6 | PDF | Lot PDF : chemin de succès et page manquante | Banc de `test_error_reporting.py` |
| P2-7 | Cas limites | Page de 0 octet, JPEG tronqué, en-tête qui ment sur la taille, nom de plus de 260 caractères : non testés comme invariants (`is_corrupted` cohérent, jamais d'exception) ; fuzzing reporté (Audit 6) | Paramétrage de `create_entry` sur des octets mutés |
| P2-8 | Assertion faible | `test_image_ops.py::test_merge_2d_no_ask_adjustment_func_defaults_to_keep_original` : `assert result is not None` seulement | Taille (250 × 300) et placement des deux images |

### Corrections des P2

Tests seulement, sans modification du code de l'application. Les fonctions des modules Qt sont exécutées par `tests/ast_loader.py` (`load`, `load_methods`), fenêtres, signaux, process et réseau remplacés ; images et archives sont réelles.

- **P2-1 (ComicVine)** — **Statut** : Corrigé. `tests/test_comicvine_requests.py` (nouveau, 13 tests), module `requests` et attentes remplacés : réponse correcte (clé et format passés) ; clé refusée (401/403) et codes ComicVine connus (100, 101, 107) traduisibles, sans nouvelle tentative ; code inconnu gardé, sans `<` ni `>` ; délai dépassé et connexion impossible : trois tentatives espacées (`_RETRY_DELAYS`), puis erreur traduisible ; une réussite après un échec suffit ; toute autre erreur sans la clé API en clair (`api_key=***`) ; `_redact_api_key` seule ; transport d'une erreur par un signal Qt (`error_to_signal_payload`, `error_message_fn`).
- **P2-2 (redressage)** — **Statut** : Corrigé. `tests/test_deskew.py` (nouveau, 14 tests) : page inclinée de +3° ou −2° détectée avec l'angle et le signe à appliquer, puis ressortie droite (angle redétecté nul) ; page droite, page blanche, fichier qui n'est pas une image : inchangés ; format, mode et profil ICC gardés, JPEG resté JPEG, GIF animé avec toutes ses images ; `line_to_correction` : trait nul, horizontal, montant (sens du tracé sans effet), presque vertical (signe), et même convention que la détection automatique.
- **P2-3 (logique des fenêtres)** — **Statut** : Corrigé en partie.
  - Découpe — `tests/test_split_page.py` (nouveau, 10 tests, `split_dialog_qt.split_page`) : morceaux exacts insérés après la page, historique avant et après ; JPEG avec profil et DPI, **WebP sans perte resté sans perte** pixel pour pixel (Audit 5, P1-9), GIF animé avec toutes ses images ; rien si la page a été supprimée ou une opération lancée pendant que la fenêtre était ouverte, ni sur Annuler ; sélection vide ou multiple : message.
  - Création d'un GIF animé — `tests/test_animated_gif_creation.py` (nouveau, 8 tests, `AnimatedGifDialog._create_animated_gif`) : toile à la taille de la plus grande page, centrage sur fond blanc, délai commun ou délai propre à chaque image d'un GIF modifié, transparence, nombre de lectures (jouée une fois si l'original l'était), commentaire, noms `Animated_N`, rien pendant une opération ni sans page (Audit 5, P1-6, C-3).
  - Conversion de format — `tests/test_format_conversion_flow.py` (nouveau, 8 tests, `perform_conversion`, `_ConversionWorker._run`) : pages insérées après la sélection ; **seuls les originaux réellement convertis proposés à la suppression**, échecs expliqués (Audit 1, P0-5) ; opération en cours jusqu'à la réponse ; Annuler ; fermeture pendant la conversion ou pendant la question ; vrai worker sur une page lisible et une illisible.
  - Redimensionnement — `tests/test_resize_pages.py` (nouveau, 8 tests, `_ResizeWorker._run`, `cluster_and_find_reference`) : pourcentage, largeur imposée, page double, page aberrante laissée telle quelle, GIF animé, pages sans données ou illisibles signalées, annulation, regroupement des largeurs.
  - Recadrage et création d'icône — d'abord laissés de côté : leur calcul semblait mêlé au tracé à la souris et à l'affichage, et les tester paraissait demander d'en sortir une fonction (modification de l'application). **À la relecture, c'était une erreur d'appréciation** : `perform_crop` a déjà un mode sans souris (`override_px`, celui des macros) et lit le tracé par quelques attributs simples (`_crop_start`, `_crop_end`, `display_offset_*`, `display_width/height`, `zoom_level`) ; dans `ico_creator_qt`, le calcul est déjà rangé dans des méthodes séparées de l'affichage. Testés sans aucune modification de l'application : `tests/test_crop_and_icon.py` (nouveau, 16 tests).
    - Recadrage (`CropViewerMixin.perform_crop`) : rectangle en pixels (pixels exacts, format gardé, historique avant et après) ; tracé à la souris converti en pixels (décalage, zoom 2), ramené dans l'image, effacé ensuite, étape de macro en pixels absolus ; tracé vide ou inversé (message, page inchangée) ; rectangle de macro hors de la page refusé sans message ; JPEG resté JPEG.
    - Icône (`_CropCanvas.get_crop_in_image_coords`, `_clamp_rect_to_image` ; `IcoCreatorDialog._on_validate_crop`, `_on_validate_no_crop`, `_prepare_phase_b`, `_apply_transparency`, `_on_validate_final`) : carré converti en pixels et gardé dans l'image ; recadrage carré ou image complétée en carré transparent, ramenés à 256×256 ; pipette (couleur voisine dans la tolérance rendue transparente, autre couleur gardée, pixel déjà transparent sans effet) ; `.ico` aux six tailles (`_ICO_SIZES`), inséré après la page source retrouvée même déplacée, à sa position d'origine si elle a été supprimée, point d'historique ; rien pendant une opération.
- **P2-4 (ajout d'une archive)** — **Statut** : Corrigé. `tests/test_import_merge_worker.py` (nouveau, 7 tests, `ImportMergeWorker.run` avec les vrais lecteurs d'archive) : ordre naturel, préfixe `NEW01-` (dossier compris), ComicInfo.xml sous son nom, archive d'origine notée ; membre trop grand : page illisible avec sa raison et l'emplacement de son membre, autre fichier dans « Fichiers ignorés » ; TIFF de plusieurs pages éclaté ; CBZ mal nommé ; annulation ; archive illisible.
- **P2-5 (Bibliothèque)** — **Statut** : Corrigé. `tests/test_library_file_writes.py` (nouveau, 11 tests) : `_rewrite_comicinfo_in_cbz` (seul le ComicInfo.xml de la racine remplacé, annexes, homonymes et commentaire gardés, original intact si le contrôle échoue ou si un lot traite le fichier) ; `_convert_file_to_cbz` (toutes les pages écrites ; rien d'écrit si un CBZ du même nom existe, si un fichier de l'archive est illisible ou si une page n'a pas de données ; original supprimé seulement à la demande et après relecture, gardé si elle échoue ; base remplacée entre-temps non touchée ; seconde conversion refusée pendant la première).
- **P2-6 (lot PDF)** — **Statut** : Corrigé. `tests/test_batch_loops.py` (8 nouveaux), moteur PDF scripté (`batch_ready`, `batch_page`, `page_error`, `error`, `done`) et vraie lecture du canal (`read_pdf_message`) : succès, page PNG gardée en `.png`, page non rendue ou pages manquantes (PDF gardé, moteur gardé), erreur du moteur (PDF gardé, moteur remplacé, fichier suivant converti), PDF à mot de passe laissé de côté, PDF protégé par son propriétaire converti mais jamais supprimé, CBZ qui ne se relit pas. Renvoi : Audit 1, P0-2 et P1-8.
- **P2-7 (cas limites)** — **Statut** : Corrigé. `tests/test_page_edge_cases.py` (nouveau, 9 tests) : fichier vide, PNG et JPEG tronqués, octets quelconques, texte nommé `.png` : page illisible avec sa raison, octets gardés ; page de 1×1 ; 120 versions abîmées au hasard (graine fixe) d'un JPEG et d'un PNG : jamais d'exception, toute page déclarée lisible a des dimensions valides et se décode ; nom de 300 caractères gardé et écrit dans un CBZ.
- **P2-8** — **Statut** : Corrigé. Le test vérifie la taille (250 × 300), la page de gauche intacte, le fond blanc au-dessus d'elle et la page de droite ; le test voisin (`ask_adjustment_func`) vérifie aussi les hauteurs proposées et la taille obtenue (300 × 300).

**Constat ajouté pendant ces corrections** : aucun défaut de l'application. Avertissement `DeprecationWarning` de Pillow (`Image.getdata`, supprimée en Pillow 14) relevé par l'utilisateur dans `test_split_page.py` : comparaison faite par `tobytes()`. Aucun autre appel à `getdata` dans le projet.

---

## P3 — Robustesse et fiabilité des tests

| N° | Constat | Statut |
|---|---|---|
| P3-1 | Tests sautés en silence : `Rar.exe` à un chemin fixe (`test_altered_pages.py`), `importorskip` de `pymupdf` et `tifffile`, `7z.exe`. Le critère de `RELEASE.txt` est « tous PASSED » ; un test sauté n'échoue pas, et `run_tests.py` ne liste pas les tests sautés. | **Corrigé** : `run_tests.py` pose `MOSAICVIEW_TESTS_NO_SKIP` et passe `-ra` ; `conftest.pytest_sessionfinish` fait alors échouer la suite (code de sortie 1, message) si un test a été sauté. `python -m pytest tests` garde les sauts permis. Règle ajoutée à `RELEASE.txt` et `CLAUDE.md` |
| P3-2 | `test_library_db.py` : `time.sleep(1.1)` pour faire avancer la date de modification ; `test_config_manager.py` : `sleep(0.05)` | **Corrigé** : date de modification posée par `os.utime` ; le test de la configuration compare aussi le contenu du fichier |
| P3-3 | Extraction AST avec espace de noms monté à la main (30 fichiers) : une dépendance ajoutée plus tard lève `NameError`, et dans un `except Exception:` de repli le test vérifie le repli sans le savoir (relevé par l'Audit 1) | **Traité pour les nouveaux tests** : `tests/ast_loader.py` (`load(module, noms, **dépendances)`) refuse, avant exécution, tout nom global lu par les définitions extraites et absent de l'espace de noms, des définitions extraites et des fonctions intégrées. Étendue ensuite aux affectations annotées et aux méthodes de classe (`load_methods`). Les 30 fichiers existants n'ont pas été migrés : chacun monte son espace de noms à sa façon, la conversion de tous risquait de casser des tests fiables pour un gain faible. Migration au fil des modifications, imposée par `tests/test_check_ast_extraction.py` : un nouveau fichier qui extrait à la main échoue, et la liste `LEGACY` des 30 anciens ne fait que raccourcir (un fichier migré doit en être retiré) ; règle ajoutée à `CLAUDE.md`. En 1.10.0, 4 fichiers migrés avec la refonte de P4-4 (`test_batch_zip_writer.py`, `test_batch_metadata_save.py`, `test_audit7_p3.py`, `test_error_reporting.py`) et `load_methods` étendu aux constantes de classe (`class_attrs`, 2 tests dans `test_check_ast_extraction.py`) ; la migration de `test_error_reporting.py` a révélé trois fonctions du chargeur d'archives que l'ancienne extraction ne fournissait pas (`_get_7z_exe`, `_to_short_path`, `_tar_info_read`, non appelées par ces tests). **Corrigé** (1.10.0) : les 26 fichiers restants migrés, sans changer ce que vérifie chaque test ; liste `LEGACY` supprimée, le garde-fou refuse toute extraction à la main ; aucun cas restant à justifier. `ast_loader.load_inner(module, ("Classe", "méthode"), noms, **dépendances)` ajouté pour une fonction définie dans une méthode (`_copy_entry` de `PanelWidget._on_inter_panel_drop`, `test_altered_pages.py` ; 2 tests dans `test_check_ast_extraction.py`) ; `test_comicvine_series_part.py` ne modifie plus de nœud (`load_methods` garde `@staticmethod`). Le contrôle des dépendances a trouvé : `test_password_protected_cb7_reports_every_page` (`test_batch_copy_pages.py`) sans `threading` ni `_check_member_size`, chaque page échouait sur `NameError` et non sur le mot de passe — le test passait sans rien prouver ; une fois exécutée pour de vrai, la lecture a révélé C-10 ; `test_clipboard_unreadable_pages.py` sans `zipfile` ni `AlteredMemberError` (la page au CRC faux était illisible par `NameError`, rattrapé par la boucle du test ; même résultat avec les vraies dépendances) ; `test_archive_member_reading.py` (mêmes noms, branche non exécutée) et `test_batch_metadata_cancel.py` (`_wt`, `exception_text`, branches d'erreur non exécutées) |
| P3-4 | Garde-fous sans auto-contrôle (`test_check_no_modal`, `test_check_internal_imports`, `test_check_single_trash`, `test_check_no_swallowed_loop_errors`, `test_check_no_shared_pdf_process`, `test_check_tests_isolated`) : un scan qui ne trouve plus rien passe. `test_check_no_modal` ne voit pas les API statiques modales (`QMessageBox.question`, `QInputDialog.get*`, `QColorDialog.getColor`), aujourd'hui absentes du code | **Corrigé** : chacun des cinq garde-fous de scan a un test qui lui fait trouver un cas fautif écrit pour l'occasion (et admettre les cas permis), et un test qui vérifie qu'il parcourt bien tout le paquet ; `test_check_no_modal` voit en plus `QMessageBox`, `QInputDialog`, `QColorDialog` et `QFontDialog` statiques (`STATIC_MODAL`, boîtes de fichiers natives toujours admises ; depuis 1.10.2, refusées aussi : `QFileDialog.get*` remplacées par la fenêtre de choix de l'application, `file_picker_qt`). `test_check_tests_isolated` n'est pas un scan (vrais process) : sans objet |
| P3-5 | `BatchClaims.start(...)` appelé sans `finish()` dans deux tests (`test_error_reporting.py`, `test_batch_metadata_cancel.py`) : lots laissés dans `batch_claims._running`, sans effet aujourd'hui (`tmp_path` unique) | **Corrigé** : ces deux tests terminent le lot qu'ils démarrent ; fixture automatique de `conftest.py` qui termine, après chaque test, tout lot resté en cours |
| P3-6 | Vrais process et verrous `msvcrt` (`test_error_log.py`, `test_pdf_probe.py`) : lents, propres à Windows, justifiés | Accepté |

## P4 — Maintenabilité

| N° | Constat | Statut |
|---|---|---|
| P4-1 | Couplage au texte du code : `test_comicvine_park_worker.py` (positions dans `ast.unparse`), `test_viewer_closed_image.py` (cherche `img.copy()`), attendus `"record_action('save'"` de `test_error_log_capture.py`. Justifié pour une règle d'architecture, fragile pour un comportement | **Corrigé** pour les deux tests de comportement : `test_comicvine_park_worker.py` (5 tests) exécute la mise à l'écart d'un worker encore actif, slots débranchés et worker gardé vivant ; `test_viewer_closed_image.py` (3 tests) exécute `ImageViewer._display_single_page` sur une image fermée (page affichée depuis ses octets, page inchangée), une page sans octets et une page ordinaire. Les attendus de `test_error_log_capture.py` restent : ils vérifient une règle d'architecture |
| P4-2 | Duplication : chargeurs AST `_nodes`, faux `_Signal`/`_Progress` réécrits fichier par fichier | **Corrigé** : `tests/fakes.py` (faux signal Qt, fausse traduction) remplace les copies de 10 fichiers ; `test_batch_metadata_cancel.py` garde la sienne (débranchement différent). Les chargeurs AST relèvent de P3-3 |
| P4-3 | Coût : chaque garde-fou relit tout `modules/qt/` (déjà relevé par l'Audit 5) ; la suite dure environ 110 s | **Corrigé** : `ast_loader.module_tree(path)` analyse chaque fichier une fois pour toute la suite (cache invalidé si la date ou la taille change) ; 13 garde-fous l'utilisent. L'arbre est partagé, donc lu seulement : un test qui modifie un nœud fait son propre `ast.parse` |
| P4-4 | Code dupliqué qui multiplie la surface non testée : branches CBR/CB7/CBT/EPUB et PDF presque identiques dans `_write_apply_new_names` ; six boucles de lot qui répètent « écrire → relire → supprimer ». Renvoi Audit 1, P4-1 | **Corrigé** (version 1.10.0, d'abord non retenu) : séquence écrite une seule fois dans `modules/qt/converted_cbz.py`, sans Qt. `write_cbz` écrit dans un temporaire, contrôle la structure ou relit entièrement, puis donne son nom ; `delete_source` supprime l'original et refuse si ce CBZ n'a pas été relu avant de prendre son nom ; `reread_then_delete_source`, pour un CBZ déjà nommé (panneau, Bibliothèque), relit puis supprime. Branchés : les six lots (`_interruptible_zip_writer` n'est plus qu'une enveloppe de `write_cbz`, `_InterruptibleZip` retiré), l'import de métadonnées (son écrivain et `_CancellableZip` retirés), « Enregistrer sous », la conversion d'« Appliquer » (les deux branches fusionnées) et la Bibliothèque (`file_operations_qt._safe_delete` et la clé `safe_delete_file` des callbacks retirées). 27 tests de comportement sur de vrais fichiers (`test_converted_cbz.py`). Garde-fou `test_check_atomic_file_writes.py` : une conversion ne supprime sa source que par ces fonctions, `delete_source(w, …)` exige un écrivain qui relit refermé avant l'appel, tout appel à `write_cbz` relit ou contrôle la structure, chaque règle avec son auto-contrôle. Défauts relevés en route et corrigés : un original impossible à supprimer donnait une ligne vide au journal de l'import de métadonnées (`exception_text`, pile au journal des erreurs) ; panneau et Bibliothèque supprimaient l'original sans vérifier que le CBZ n'avait pas été réécrit ailleurs pendant la question « Supprimer l'original ? » (signature comparée, `ConvertedCbzChangedError`, message `messages.errors.converted_cbz_changed` traduit dans toutes les langues). Fichiers de test migrés vers `ast_loader` : `test_batch_zip_writer.py`, `test_batch_metadata_save.py`, `test_audit7_p3.py`. Suite : 1469 tests |

---

## Constats ajoutés pendant les corrections

Problèmes de l'application relevés en écrivant les tests ; les deux premiers figuraient dans le rapport initial comme « constats annexes A et B », C-7 et C-8 viennent de la relecture finale de l'audit, C-9 d'une remarque de l'utilisateur à la fin de l'audit.

### C-1 · Une image refusée par un lot d'images était écrite au journal des erreurs comme un défaut du programme

- **Certitude** : Confirmed (lecture du code) · **Gravité** : faible · **Statut** : Corrigé.
- **Code** : `batch_dialogs_qt.py` → `_run_img_conversion`, `_run_imgs_to_single_cbz`, `_failure_text` ; `error_log.is_expected_error`.
- **Constat** : une image illisible, une icône ou un fichier à plusieurs images levaient une `Exception` nue. `_failure_text` appelle `log_if_unexpected`, qui ne reconnaît comme attendue qu'une erreur système ou une exception marquée `expected_error = True` : chaque image refusée était donc écrite au journal des erreurs, avec sa pile, alors que c'est un cas normal, déjà consigné dans le journal du lot (même cause que l'Audit 9, P2-3).
- **Correction** : exception `_UnusableImage` (`expected_error = True`) à la place des six `raise Exception(...)`.
- **Tests** : `test_batch_loops.py` — journal des erreurs vide pour une image illisible (deux lots), une icône et un GIF animé. Vérifié dans l'application (lot sur un dossier contenant une image abîmée et un `.ico`).

### C-2 · Recompression et vignettes des lots : lecture sans la limite de taille par fichier

- **Certitude** : Very likely (mécanisme établi, non reproduit avec une vraie archive géante) · **Gravité** : moyenne (mémoire) · **Statut** : Corrigé.
- **Code** : `batch_dialogs_qt.py` → `_run_recompress` (membres et vignette), vignettes de `_run_cbr_conversion` et `_run_cbt_conversion`.
- **Constat** : `CLAUDE.md` fait de `MAX_MEMBER_SIZE` (500 Mo) la limite unique de tous les lecteurs. La recompression lisait chaque membre par `zin.read(info)` sans contrôle, et les vignettes de la fenêtre de progression lisaient la première image par `arc.read(nom)` ou `extractfile(...).read()`. Une archive piégée ou un membre énorme était chargé entier en mémoire. La vignette de la recompression lisait en outre par nom (homonymes). Même faille que l'Audit 6, P3-1, sur des chemins que cet audit n'avait pas vus.
- **Correction** : `_check_member_size(info.file_size)` avant chaque lecture de la recompression et de sa vignette (lue par `ZipInfo`) ; vignettes CBR et CBT par `_rar_read` et `_tar_info_read`. La limite vaut **par fichier de l'archive**, jamais pour l'archive : un CBZ de plusieurs Go fait de pages ordinaires se recompresse comme avant (question explicite de l'utilisateur) ; un membre au-delà fait laisser ce CBZ intact, avec une ligne au journal du lot.
- **Tests** : `test_batch_loops.py` — membre trop grand refusé et original intact ; archive plus grosse que la limite mais sans fichier au-delà, recompressée ; page géante jamais lue pour la vignette d'un CBR. Vérifié dans l'application (recompression d'un gros CBZ).

### C-3 · Lots : un CBZ abîmé était supprimé par son nom après avoir pris ce nom

- **Certitude** : Confirmed · **Gravité** : haute · **Statut** : Corrigé.
- **Code** : `batch_dialogs_qt.py` → `_interruptible_zip_writer`, `_InterruptibleZip`, les six boucles de conversion ; `utils.verify_written_cbz`.
- **Constat** : chaque conversion écrivait son CBZ (temporaire renommé), puis le relisait (`_cbz_verified`) et, s'il était abîmé, le supprimait **par son nom**. Le rapport initial jugeait le risque presque nul, la réservation `batch_claims` empêchant un autre lot d'utiliser ce nom. **L'utilisateur l'a corrigé** : la réservation ne protège que des autres lots ; un « Enregistrer sous » depuis un panneau, l'Explorateur ou un autre programme peut écrire sous ce nom entre le renommage et la suppression, et ce fichier aurait été supprimé. Cela contredit la règle de `CLAUDE.md` (« jamais renommé puis supprimé par son nom »), que seul le CBZ incomplet (`_IncompleteCbz`) respectait.
- **Correction** : `_interruptible_zip_writer(path, verify=True, …)` relit entièrement le temporaire (`verify_written_cbz(tmp, expected_count, shown_path=path)`, nouveau paramètre `shown_path` pour nommer le CBZ final dans le message) **avant** `replace_file_retrying`. Chaque boucle pose dans son bloc le nombre de fichiers attendu (`cbz.expected_count`). Un CBZ qui ne se relit pas lève `WrittenFileCheckError` sans avoir porté son nom : rien à supprimer. `_cbz_verified` est supprimée. Le lot PDF rattrape cette erreur à part, sans redémarrer son moteur. La recompression passe `verify=False` (aucune source supprimée ; contrôle de structure avant de remplacer l'original, comme avant).
- **Tests** : `test_batch_zip_writer.py` (5 tests : CBZ nommé si le nombre est bon, jamais nommé sinon, fichier écrit entre-temps sous ce nom par un autre programme jamais supprimé, relecture du temporaire sous le nom final, `verify=False`) ; garde-fou `test_batch_writer_rereads_the_cbz_before_giving_it_its_name` (relecture avant renommage, l'écrivain ne supprime que son temporaire) ; les garde-fous des règles 3 et 4 reconnaissent la relecture intégrée à l'écrivain. Vérifié dans l'application (conversions CBR et CBT).

### C-4 · Import de métadonnées en lot : même défaut que C-3

- **Certitude** : Confirmed · **Gravité** : haute · **Statut** : Corrigé.
- **Code** : `batch_metadata_dialog_qt.py` → `_BatchMetadataOrchestrator._save_state_for_file`.
- **Constat** : relevé en corrigeant C-3. Pour un CBR, CB7, CBT ou PDF converti, le CBZ prenait son nom, était relu, puis supprimé par `os.remove(filepath)` s'il ne se relisait pas.
- **Correction** : pour une conversion (`is_conversion`), relecture complète du temporaire (nombre de fichiers compris) avant `replace_file_retrying`. Un échec passe par le nettoyage du temporaire et remonte comme un échec d'écriture, original gardé. Un CBZ réécrit sur lui-même garde le seul contrôle de structure.
- **Tests** : `test_batch_metadata_save.py` (4 tests : relecture du temporaire avant le nommage, CBZ jamais créé si elle échoue, fichier écrit entre-temps jamais supprimé, pas de relecture complète pour une réécriture sur place). Vérifié dans l'application.

### C-5 · Lecture inutile du panneau actif dans `create_entry`

- **Certitude** : Confirmed · **Gravité** : faible · **Statut** : Corrigé.
- **Code** : `entries.py` → `create_entry`.
- **Constat** : relevé par le garde-fou de P1-2 étendu à tout `modules/qt/`. `create_entry` affectait `state = _state_module.state` sans jamais s'en servir, alors qu'elle est appelée par les threads de chargement — exactement la lecture différée du singleton que la règle de `CLAUDE.md` interdit, ici sans effet.
- **Correction** : ligne et import de `modules.qt.state` (devenu inutile) supprimés. Garde-fou : `test_check_no_deferred_singleton.py`.

### C-6 · ComicVine : réponse de forme inattendue

- **Certitude** : Confirmed · **Gravité** : faible · **Statut** : Corrigé.
- **Code** : `comicvine_scraper.py` → `_get_json`, `search_series`, `get_series_issues`, `get_issue_details`, `get_series_details`, `get_series_summary`.
- **Constat** : relevé en écrivant le test d'une réponse de forme inattendue. Une réponse qui n'était pas du JSON (page HTML de maintenance, portail captif) ou pas un objet était traitée comme une panne réseau : trois tentatives espacées de 5 puis 10 s, puis message technique en anglais non traduit. Un nombre total de résultats nul ou qui n'est pas un nombre (`int(None)`), ou un élément de la liste des résultats qui n'est pas un objet, faisait échouer la recherche avec un message technique.
- **Correction** : `comicvine_scraper._get_json` lève aussitôt `ComicVineNetworkError("comicvine.error_api_bad_answer")`, traduisible et sans nouvelle tentative ; `_result_list` ignore les éléments qui ne sont pas des objets ; `_total_results` remplace un total inutilisable par le nombre de résultats reçus jusqu'à la page lue ; les fonctions de détail rendent « aucune donnée » pour un résultat qui n'est pas un objet. Tests : `tests/test_comicvine_requests.py`.
- **Constat annexe** : `MergeDialog._start_animated_join` créait la page jointe avec sa propre liste d'extensions au lieu d'`archive_names.IMAGE_EXTS` (règle de `CLAUDE.md`) ; corrigé, ainsi que la même copie dans `_finish_join` (jointure d'images fixes).

### C-7 · Nettoyage au démarrage des dossiers du presse-papiers à la racine de `%TEMP%` : dossier d'une instance encore ouverte supprimé

- **Certitude** : Confirmed (lecture du code ; scénario non reproduit) · **Gravité** : faible (cas très improbable) · **Statut** : Corrigé (version 1.9.2).
- **Code** : `temp_files.py` → `cleanup_legacy_root_clipboard_dirs`, `cleanup_all_temp_files`.
- **Constat** : relevé en relecture finale. Au démarrage, les dossiers `%TEMP%\clipboard_<nombre>_<nombre>`, écrits à cet endroit par les versions antérieures à 1.6.2, étaient supprimés sans condition d'âge. Une de ces anciennes versions encore ouverte pouvait venir d'en créer un pour un Copier ou un Couper : le Coller dans l'Explorateur ne trouvait alors plus les fichiers. Le test existant vérifiait les noms supprimés, pas ce cas. Priorité proposée P2, ramenée à P3 : il faut une version antérieure à 1.6.2 ouverte en même temps que la nouvelle, et seul le Coller échoue (les pages coupées reviennent par Annuler dans l'ancienne instance).
- **Correction** : un dossier modifié depuis moins de 12 h est gardé, comme les dossiers du presse-papiers de `MosaicViewTemp` ; âge illisible : dossier gardé, retenté au démarrage suivant. Délai commun aux deux nettoyages : constante `CLIPBOARD_MAX_AGE`.
- **Tests** : `test_temp_files_logs.py` — test existant adapté (dossiers vieillis), et `test_legacy_cleanup_keeps_recent_clipboard_dirs` (dossier ancien supprimé, dossier récent gardé).

### C-8 · Jointure d'images animées : erreur du worker absente du journal des erreurs

- **Certitude** : Confirmed (lecture du code) · **Gravité** : faible · **Statut** : Corrigé (version 1.9.2).
- **Code** : `merge_dialog_qt.py` → `_AnimatedJoinWorker.run`.
- **Constat** : relevé en relecture finale. `run()` rattrapait toute exception de `merge_animated_2d` et la remplaçait par `None`, sans l'écrire au journal : l'utilisateur voyait la fenêtre d'échec, mais la pile était perdue, contrairement à la règle de `CLAUDE.md` (`log_if_unexpected` avant d'envoyer un échec par un signal). Une annulation ne lève jamais d'exception (`merge_animated_2d` rend `None`) : toute exception rattrapée ici est un vrai échec.
- **Correction** : `error_log.log_if_unexpected(e)` avant `done(None)` ; une erreur attendue (mémoire, fichier, Pillow) n'est pas écrite.
- **Tests** : aucun nouveau ; la fin de la jointure animée, échec compris, est couverte par `test_operation_lifecycle.py`.

### C-9 · Journal envoyé par mail : texte collé contre la consigne de collage

- **Certitude** : Confirmed (signalé par l'utilisateur) · **Gravité** : faible (présentation) · **Statut** : Corrigé (version 1.9.2).
- **Code** : `utils.py` → `copy_log_for_mail` ; `error_log_dialog_qt.send_error_log_by_mail`, `scan_dialog_qt._send_scan_log_by_mail`.
- **Constat** : l'envoi par mail du journal des erreurs ou du journal des numérisations copie le journal dans le presse-papiers et ouvre le client mail avec une consigne de collage (Ctrl+V). Le client place le curseur au début du corps, devant la consigne : le journal collé finissait sur la même ligne que la consigne, qui lui restait accolée. Les deux retours à la ligne du corps `mailto:` placés après la consigne n'y changeaient rien.
- **Correction** : fonction commune `copy_log_for_mail`, qui copie le journal suivi d'exactement deux retours à la ligne, appelée par les deux envois. Le bouton « Copier » de la fenêtre du journal copie toujours le journal tel quel.
- **Tests** : `test_mail_log_copy.py` (5 tests) — deux retours à la ligne exactement, quelle que soit la fin du journal (4 cas) ; garde-fou AST : toute fonction de `modules/qt/` qui ouvre un `mailto:` avec un corps copie par `copy_log_for_mail`, jamais par `_copy_to_clipboard`, et le scan retrouve bien les deux envois connus.

### C-10 · CB7 protégé par mot de passe : chargement bloqué quand l'application est lancée depuis un terminal

- **Certitude** : Confirmed (reproduit par l'utilisateur) · **Gravité** : moyenne (mode développement seulement) · **Statut** : Corrigé (version 1.10.0).
- **Code** : `archive_loader.py` → `_run_and_read` (lecture d'un membre 7z), `_list_7z_files` (liste des membres).
- **Constat** : relevé pendant la migration de P3-3. 7z était lancé avec l'entrée standard de l'application. Pour une archive chiffrée, sans mot de passe fourni, il demande ce mot de passe et l'attend sur cette entrée : lancée depuis un terminal, l'application restait bloquée (mosaïque vide, chargement jamais terminé), et 7z restait en vie après sa fermeture, ce qui empêchait de la relancer. Sans console (exe), 7z échoue aussitôt. La liste des membres avait le même défaut pour une archive aux noms chiffrés. UnRAR n'est pas concerné (`rarfile` le lance déjà sans entrée standard).
- **Correction** : `stdin=subprocess.DEVNULL` sur les deux appels : 7z échoue tout de suite, la page devient illisible (cadre rouge).
- **Tests** : `test_password_protected_cb7_reports_every_page` passe désormais par la vraie lecture, sans faux `Popen` ; manuel, CB7 protégé ouvert depuis un terminal.

**Autres faits, sans constat** : avertissement `UserWarning: Duplicate name` signalé par l'utilisateur au premier passage de la suite, venu d'un test qui crée volontairement deux membres homonymes (`test_recompression_keeps_every_member_and_the_archive_comment`) : déclaré attendu sur ce seul test (`pytest.mark.filterwarnings`).

---

## Tests qui protègent réellement

Vraies données, résultat final vérifié, échecs provoqués **au milieu** des opérations :
- `test_utils_atomic_write.py`, `test_utils_replace_retry.py`, `test_audit7_p3.py` (`ReplaceFileW` simulé, temporaire devenu la seule copie) ;
- `test_batch_zip_writer.py` (CBZ incomplet ou abîmé jamais nommé, annulation, fichier existant intact), `test_batch_metadata_save.py`, `test_batch_metadata_cancel.py` (faux `QThread` synchrone, ordre exact de fin) ;
- `test_error_reporting.py` (lot PDF entier avec un faux canal) — modèle repris par `test_batch_loops.py` ;
- `test_batch_claims.py` : seul test de course réelle, rendue déterministe par `threading.Barrier` ;
- `test_undo_redo.py`, `test_undo_redo_keys.py`, `test_operation_running.py`, `test_loaded_pages_install.py`, `test_additions_undo_point.py` : séquences, pas seulement états ;
- `test_page_preservation.py`, `test_image_formats.py`, `test_tiff_pages.py` : références calculées avec Pillow, égalité des pixels pour les formats sans perte ;
- `test_archive_member_reading.py`, `test_7z_member_extraction.py`, `test_altered_pages.py` : vraies archives ;
- `test_untrusted_names.py`, `test_pillow_formats.py`, `test_web_import_limits.py` ;
- `test_error_log.py`, `test_error_log_capture.py` (vrais process), `test_library_db.py` ;
- garde-fous auto-contrôlés : `test_check_worker_document_state.py`, `test_check_operation_end.py` (qui exécute aussi les `run()`), `test_check_dialogs_destroyed.py`, `test_check_atomic_file_writes.py`.

## Tests qui donnaient une protection faible ou trompeuse

| Test | Ce qu'il semblait couvrir | Ce qu'il vérifiait | Après l'audit |
|---|---|---|---|
| `test_operation_running.py::test_save_blocks_document_commands_while_writing`, `test_addition_during_write_is_not_marked_saved` | L'enregistrement | Le verrou seul : écriture remplacée par un lambda | Complétés par `test_panel_save_write.py` (P0-3) |
| `test_check_atomic_file_writes.py` (nature « neuf », écrivains des lots) | Relecture avant suppression | La présence d'un appel quelque part dans la fonction | Règle 4, ordre contrôlé (P0-1) |
| `test_check_no_deferred_singleton.py` | Aucune lecture différée du singleton | 2 fichiers sur 51 | Inchangé (P1-2) |
| `test_blocked_commands_exist` / `test_blocked_icons_exist` | Commandes bloquées | L'orthographe des clés | Inchangé (P1-6) |
| `test_altered_pages.py::test_every_cbz_save_of_the_document_asks_first` | Question avant l'enregistrement, marque oubliée | La présence des appels, pas la condition `whole_document` | Complété par `test_panel_save_write.py` |
| `test_viewer_closed_image.py` | Image fermée par un worker | La forme du code | Réécrit : exécute l'affichage (P4-1) |
| `test_comicvine_park_worker.py` | Worker ComicVine encore actif mis à l'écart | Des positions dans le texte du code | Réécrit : exécute la mise à l'écart (P4-1) |
| `test_merge_2d_no_ask_adjustment_func_defaults_to_keep_original` | Jointure sans question | « pas None » | Inchangé (P2-8) |

## Mutation testing conceptuel

| Mutation | Détectée avant | Détectée après |
|---|---|---|
| Retirer `verify_written_cbz` avant la suppression (conversion depuis un panneau) | Non | Oui (règle 4) |
| Retirer le `continue` après une relecture en échec (lots) | Non | Oui (`test_batch_loops.py` ; la relecture est désormais dans l'écrivain) |
| `comment = b""` dans l'enregistrement d'un panneau | Non | Oui |
| Toujours répondre « fichier inchangé » dans `_confirm_if_changed_on_disk` | Non | Oui |
| Retirer le contrôle de génération de `_run_validation_chain` | Non | Oui |
| Retirer le contrôle de génération d'une fin de rotation | Non | Oui (`test_operation_lifecycle.py`) ; pour les autres fins de workers, seul le garde-fou voit l'absence totale de comparaison |
| Ne plus préserver l'alpha, l'ICC, l'EXIF, les 16 bits | Oui | Oui |
| Sortir `end_operation` du `finally` | Oui | Oui |
| Annuler/Refaire autorisés pendant une opération | Oui | Oui |
| Lire un membre ZIP par son nom | Oui | Oui |
| Accepter un EPS nommé `.jpg` | Oui | Oui |

## Missing tests identified by previous audits

Repris des sections « toujours manquants » des Audits 1 à 9 :

| Audit | Test manquant | Statut |
|---|---|---|
| 1, P0-6 | Confirmation avant réécriture d'un fichier modifié ailleurs | Ajouté (`test_changed_on_disk.py`) |
| 1, P0-2 / P1-8 | Lot PDF avec un faux process qui saute une page ou ne répond plus | Process mort ajouté par l'Audit 7 ; page non rendue, pages manquantes, erreur du moteur ajoutées (P2-6) |
| 1, P0-5 | Originaux à supprimer après une conversion de format partielle | Ajouté (`test_format_conversion_flow.py`, P2-3) |
| 2 | Relecture avant suppression dans les fins différées | Garde-fou d'ordre ajouté (P0-1) ; test fonctionnel pour la Bibliothèque (P2-5), pas pour les fermetures de `file_operations_qt` |
| 2 | Fermeture de la visionneuse quand sa page est retirée | Ajouté (`test_viewer_document_sync.py`, P1-5) |
| 2, 3 | Commandes réellement grisées pendant une opération | Ajouté (`test_operation_running.py`, P1-6) |
| 3, P1-4 | Dépôt entre panneaux refusé pendant un chargement | Ajouté (`test_inter_panel_move.py`, P1-7) |
| 4 | Décision « résultat encore valide ? » testée hors ordre | Ajouté pour la rotation et la conversion de format (`test_operation_lifecycle.py`, `test_format_conversion_flow.py`) ; autres fins par le garde-fou |
| 4 | Boucle de lot entière avec une source modifiée entre deux pages | Boucles ajoutées (`test_batch_loops.py`), sans ce scénario précis |
| 5 | Création d'un GIF, découpe d'un WebP sans perte | Ajouté (`test_animated_gif_creation.py`, `test_split_page.py`, P2-3) |
| 6 | Fuzzing, ComicVine | ComicVine ajouté (P2-1) ; fuzzing limité à `create_entry`, graine fixe (P2-7) ; Hypothesis toujours reporté |
| 7, P3-7 | Aucun CBZ vide créé par un lot | Ajouté (`test_no_cbz_created_when_no_image_is_readable`) |

## Interaction test matrix

| A | B | Avant l'audit | Après |
|---|---|---|---|
| Enregistrement | Annuler/Refaire | Bon (unitaire) | Inchangé |
| Enregistrement | Fermeture | Absent | `test_panel_save_write.py`, `test_save_validation_chain.py` |
| Enregistrement | Ajout asynchrone | Bon, sur une écriture factice | Écriture réelle aussi |
| Conversion depuis un panneau | Suppression de l'original | Absent | Garde-fou d'ordre |
| Lot | Annulation | Écrivain seulement | Boucles entières |
| Lot | Fichier écrit par un autre programme | Absent | `test_batch_zip_writer.py`, `test_batch_metadata_save.py` |
| Lot | Lot / import de métadonnées | Très bon (`batch_claims`) | Inchangé |
| Panneau | Autre panneau / Bibliothèque sur le même fichier | Absent | `test_changed_on_disk.py` |
| Double panneau | Fin asynchrone | Absent | Garde-fou anti-singleton sur tout le paquet ; wrapper testé (P1-2, P1-6) |
| Visionneuse | Suppression de page | Partiel (`_PageWorkStore`) | `test_viewer_document_sync.py` (P1-5) |
| Restaurer l'original | Autre outil / Annuler | Absent | `test_restore_original.py` (P1-4) |
| Animation | Conversion, rotation | Bon | Plus découpe, redimensionnement, redressage (P2-2, P2-3) |
| PDF | Lot | Process mort seulement | Succès et échecs de page (P2-6) |
| Conversion de format | Annuler / fermeture | Absent | `test_format_conversion_flow.py` (P2-3) |
| Bibliothèque | Conversion / base remplacée | Garde-fou seulement | `test_library_file_writes.py` (P2-5) |

## State-transition test gaps

- Fait : document ouvert → enregistrement en cours → fermé ou remplacé pendant l'écriture ; validation à l'étape *n* → fermeture → étape suivante ; relecture en échec → « modifié » ; lot annulé entre deux fichiers.
- Faits ensuite : rotation A lancée → fichier fermé → fichier B ouvert → fin de A (P1-1) ; opération lancée → fermeture → annulation inscrite appelée (P1-3) ; page affichée dans la visionneuse → supprimée depuis la mosaïque (P1-5) ; conversion de format → question « Supprimer les originaux ? » → fermeture → réponse (P2-3).
- Ajoutées ensuite : les mêmes séquences pour le redimensionnement, le redressage automatique et la jointure d'images animées (`test_operation_lifecycle.py`).

## Async/concurrency test gaps

Tests déterministes : aucun ne parie sur un `sleep` pour provoquer une course. Manquent : fins tardives, double réponse d'une suite (hors `_confirm_if_changed_on_disk`, désormais testée), worker remplacé dont le signal arrive quand même, fins dans le panneau inactif. Le modèle à suivre existe : faux `QThread` synchrone de `test_batch_metadata_cancel.py`, appels déclenchés à la main, et désormais vrais threads de lot avec des fenêtres factices (`test_batch_loops.py`).

## Data-preservation test gaps

Point fort au niveau de l'image. Comblé au niveau de l'archive : commentaire, ordre, noms, homonymes à l'enregistrement d'un panneau et dans les lots. Comblé ensuite : propriétés après redressage automatique, redimensionnement, découpe et recadrage (P2-2, P2-3). Reste : `<Pages>` après « Restaurer l'original » (seul l'appel est fait, la valeur écrite n'est pas vérifiée ; Audit 5, P2-9).

## Security test gaps

Couverture bonne (Audit 6). Ajouté : limite de taille par fichier dans la recompression et les vignettes (C-2) ; clé API ComicVine jamais affichée en clair (P2-1) ; pages abîmées au hasard (P2-7). Restent : réponse JSON ComicVine de forme inattendue (liste au lieu d'un objet…), fuzzing des autres analyseurs avec Hypothesis (reporté).

---

## Tests ajoutés et tests toujours manquants

**Ajoutés** (suite passée de 1122 à 1185 tests avec les P0, 1186 avec C-1, 1195 avec C-2 et C-3, 1199 avec C-4, puis 1269 avec les P1 et les P3, puis 1365 avec les P2, 1381 avec le recadrage et l'icône, 1397 avec les tests de séquence et P4-1, 1399 avec le garde-fou de P3-3, 1418 avec la jointure animée et les réponses ComicVine (C-6), 1419 avec C-7, 1424 avec C-9 ; suite complète passée à chaque étape, l'application lancée et fermée sans erreur après les P1 et P3) :

| Fichier | Couvre |
|---|---|
| `tests/ast_loader.py` (nouveau, aide commune, sans test) | P3-3 : extraction AST qui refuse une dépendance absente |
| `tests/test_save_validation_chain.py` (nouveau, 12 tests) | P0-5 |
| `tests/test_panel_save_write.py` (nouveau, 11 tests) | P0-3 |
| `tests/test_changed_on_disk.py` (nouveau, 8 tests) | P0-4, dont garde-fou de `disk_signature` |
| `tests/test_check_atomic_file_writes.py` (3 nouveaux) | P0-1 (règle 4 et son auto-contrôle), C-3 (relecture avant renommage) ; règles 3 et 4 adaptées à la relecture intégrée à l'écrivain |
| `tests/test_batch_loops.py` (nouveau, 34 tests) | P0-2, C-1, C-2 |
| `tests/test_batch_zip_writer.py` (5 nouveaux) | C-3 |
| `tests/test_batch_metadata_save.py` (4 nouveaux) | C-4 |
| `tests/test_operation_lifecycle.py` (nouveau, 10 tests) | P1-1, P1-3 |
| `tests/test_check_operation_close.py` (nouveau, 5 tests) | P1-1, P1-3 (garde-fous) |
| `tests/test_check_no_deferred_singleton.py` (réécrit, 4 de plus) | P1-2, C-5 |
| `tests/test_restore_original.py` (nouveau, 22 tests) | P1-4 |
| `tests/test_viewer_document_sync.py` (nouveau, 7 tests) | P1-5 |
| `tests/test_operation_running.py` (4 nouveaux) | P1-6 |
| `tests/test_inter_panel_move.py` (nouveau, 8 tests) | P1-7 |
| `test_check_no_modal.py`, `test_check_internal_imports.py`, `test_check_no_swallowed_loop_errors.py`, `test_check_no_shared_pdf_process.py`, `test_check_single_trash.py` (2 nouveaux chacun) | P3-4 |
| `tests/conftest.py`, `run_tests.py`, `test_library_db.py`, `test_config_manager.py`, `test_error_reporting.py`, `test_batch_metadata_cancel.py` (adaptés) | P3-1, P3-2, P3-5 |
| `tests/test_comicvine_requests.py` (nouveau, 13 tests) | P2-1 |
| `tests/test_deskew.py` (nouveau, 14 tests) | P2-2 |
| `tests/test_split_page.py` (10), `test_animated_gif_creation.py` (8), `test_format_conversion_flow.py` (8), `test_resize_pages.py` (8) (nouveaux) | P2-3 |
| `tests/test_import_merge_worker.py` (nouveau, 7 tests) | P2-4 |
| `tests/test_library_file_writes.py` (nouveau, 11 tests) | P2-5 |
| `tests/test_batch_loops.py` (8 nouveaux) | P2-6 |
| `tests/test_page_edge_cases.py` (nouveau, 9 tests) | P2-7 |
| `tests/test_image_ops.py` (2 adaptés) | P2-8 |
| `tests/test_crop_and_icon.py` (nouveau, 16 tests) | P2-3 : recadrage et création d'icône (suite : 1381 tests) |
| `tests/test_operation_lifecycle.py` (11 nouveaux) | Tests de séquence : fin du redressage automatique (4) et du redimensionnement (7) — fin reçue deux fois, annulation qui restaure les octets, fichier fermé, résultat tardif, échecs listés |
| `tests/test_comicvine_park_worker.py` (réécrit, 5 tests), `tests/test_viewer_closed_image.py` (réécrit, 3 tests) | P4-1 |
| `tests/fakes.py` (nouveau, aide commune, sans test) | P4-2 |
| `tests/ast_loader.py` (`module_tree`), 13 garde-fous `test_check_*` (adaptés) | P4-3 |
| `tests/test_check_ast_extraction.py` (nouveau, 2 tests) | P3-3 : migration imposée au fil des modifications (suite : 1399 tests) |
| `tests/test_operation_lifecycle.py` (6 nouveaux) | Test de séquence de la fin de la jointure d'images animées : page jointe et question sur les sources, format commun gardé (GIF sinon), Annuler, fichier fermé, document remplacé, échec signalé |
| `tests/test_comicvine_requests.py` (13 nouveaux) | C-6 : réponse illisible, lecture des réponses (résultats vides, champs nuls, objet au lieu d'une liste, éléments qui ne sont pas des objets, total qui n'est pas un nombre, adresses d'image) (suite : 1418 tests) |
| `tests/test_temp_files_logs.py` (1 nouveau, 1 adapté) | C-7 (suite : 1419 tests) |
| `tests/test_mail_log_copy.py` (nouveau, 5 tests) | C-9 (suite : 1424 tests) |

`run_tests.py` (résumé de ce que vérifie la suite) et le nombre de tests de `CLAUDE.md` et `RELEASE.txt` sont à jour.

En 1.10.0 : les 30 fichiers de test qui extrayaient à la main migrés vers `tests/ast_loader.py` (P3-3), `load_inner` et ses 2 tests ajoutés, liste `LEGACY` supprimée (suite : 1477 tests).

## Corrections restant à faire

Faits : P0-1 à P0-5, puis P1-1 à P1-7, P3-1, P3-2, P3-4, P3-5, P3-3 (pour les nouveaux tests, puis pour tous en 1.10.0, avec C-10), C-1 à C-5, puis P2-1 à P2-8 (le recadrage et la création d'icône de P2-3 en dernier). Entrées ajoutées à la section [1.9.1] du CHANGELOG (C-1 dans « Error log », C-2 à C-4 dans « Batch processes ») ; skills `batch-processing`, `batch-cbr-convert`, `batch-cb7-convert`, `batch-cbt-convert`, `batch-img-convert`, `batch-pdf-convert`, `batch-recompress`, `batch-metadata-import`, `save-export` et `archive-image-loading` mis à jour, ainsi que `CLAUDE.md`. Ensuite : tests de séquence du redimensionnement et du redressage automatique, P4-1 à P4-3, et garde-fou de la migration de P3-3 (faite au fil des modifications) ; P4-4, d'abord non retenu, corrigé en 1.10.0. Enfin : test de séquence de la jointure d'images animées, et C-6 (réponses ComicVine) avec ses tests ; clé `comicvine.error_api_bad_answer` traduite dans toutes les langues et vérifiée, entrée « ComicVine » du CHANGELOG [1.9.1] complétée, skills `comicvine-metadata-fetch` et `page-merge` mis à jour. Skills `page-crop` et `create-ico` complétés après les tests du recadrage et de l'icône. Après les P2 : skills `batch-pdf-convert`, `comicvine-metadata-fetch`, `page-straighten`, `archive-image-loading`, `library`, `page-split`, `animated-gif`, `image-format-conversion`, `page-resize` et `corrupted-images` complétés (tests et pièges des tests), `CLAUDE.md` aussi (`load_methods` de `tests/ast_loader.py`). Skills des systèmes couverts par les tests des P1 et P3 mis à jour (`panels`, `undo-redo`, `file-close`, `rotate-flip`, `viewers`, `drag-and-drop`, `adjust-color-depth`, `adjust-effects`, `adjust-image-mode`, `batch-processing`), ainsi que `CLAUDE.md` (garde-fous cités dans les règles du double panneau, des workers, des commandes bloquées, et fenêtres statiques modales de Qt ajoutées aux interdits). En les relisant : le skill `viewers` décrivait les originaux et l'effet mémorisé comme rangés par position de page (`{page_idx: …}`) alors que le code les range par `page_key` — corrigé. Enfin, en relecture finale : C-7 et C-8, entrées « Copy and Paste » et « Error log » de la section [1.9.2] du CHANGELOG, skills `temp-files`, `clipboard` et `page-merge` mis à jour, nombre de tests de `CLAUDE.md` et `RELEASE.txt` porté à 1419. Puis C-9 (journal envoyé par mail) : entrée « Sending a log by email » de la section [1.9.2] du CHANGELOG, dont le titre devient « Minor fixes and improvements », skills `config-storage` et `scan` mis à jour (paragraphe d'historique retiré du second), nombre de tests de `CLAUDE.md` et `RELEASE.txt` porté à 1424.

---

# Audit 11 — Sécurité globale : dépendances, processus externes, réseau, secrets, distribution (version 1.10.0)

- **Période** : octobre 2026. **Rapport initial** enregistré avant toute correction ; statuts complétés après les corrections (intégrées à la version 1.10.0, pas encore publiée), sans réécrire les constatations.
- **Objet** : audit de sécurité complémentaire de l'Audit 6 (fichiers malformés et entrées hostiles), qu'il ne refait pas. Domaines : dépendances et composants tiers ; exécution de processus externes ; réseau et API ; secrets et informations sensibles ; fichiers temporaires ; privilèges et isolation ; distribution et mises à jour ; journalisation et divulgation d'informations ; configuration de sécurité ; chaîne de développement et de livraison.
- **Échelle de priorités propre à cet audit** (elle remplace, pour cette section seulement, celle de l'en-tête commun, comme pour l'Audit 6) : **P0** compromission grave et réaliste (exécution de code non autorisée, compromission importante des données ou du système) · **P1** vulnérabilité exploitable à impact sérieux sur la confidentialité, l'intégrité ou le système · **P2** vulnérabilité dont l'impact ou les conditions d'exploitation sont plus limités · **P3** risque limité, protection perfectible, défense en profondeur insuffisante · **P4** amélioration de conception utile à la sécurité, sans vulnérabilité démontrée. Certitude et statut suivent les conventions communes (*Confirmed* / *Very likely* / *Possible*).
- **Méthode** : identification de l'architecture réelle (application PySide6 pour Windows, distribuée par PyInstaller en deux variantes, ONE DIR et ONE FILE, publiées à la main sur GitHub Releases ; aucun installateur, aucune mise à jour automatique, aucune CI : `.github/` ne contient que des modèles d'issues). Lecture des deux `.spec`, de `requirements*.txt`, `RELEASE.txt`, `.gitignore`, des fichiers suivis par Git ; inventaire des paquets du `.venv` de compilation ; recherche transversale de tous les lancements de programmes (`subprocess`, `os.startfile`, `ShellExecute`, COM), de tous les accès réseau (`urlopen`, `requests`), des chargements de DLL (`ctypes`), du registre (`winreg`), des décodages d'images par Qt, des écritures de fichiers à l'usage d'autres programmes (export Excel), de `eval`/`exec`/`pickle` ; lecture du code de chaque site trouvé jusqu'à son origine. Recherche de secrets dans le code et dans tout l'historique Git (77 commits). Vérifications sans danger, hors du dépôt, dans le dossier temporaire de la session : copie de `whoami.exe` renommée `hostname.exe` placée dans un dossier courant, puis `subprocess.run(['hostname'])` (P2-1) ; comportement d'`openpyxl` 3.1.5 sur une chaîne commençant par `=` (P2-2) ; détection de dossier verrouillé de `cleanup_stale_mei_dirs`. Versions des outils natifs lues dans leurs métadonnées (7-Zip 26.03, non signé comme les binaires officiels ; UnRAR 7.23.0, signature Authenticode valide). Vulnérabilités publiques des dépendances recherchées en ligne (Pillow, PyMuPDF, urllib3, lxml). Aucune commande Qt lancée ; aucune modification de code avant ce rapport.
- **Code de référence** : MosaicView 1.10.0 (dépôt au commit `8e45af3`). Python 3.11.9, PyInstaller 6.21.0, PySide6 6.11.2, Pillow 12.3.0, PyMuPDF 1.28.2, requests 2.34.2, urllib3 2.7.0, lxml 6.1.3, defusedxml 0.7.1, openpyxl 3.1.5, rarfile 4.3, numpy 2.3.3, opencv-python 5.0.0.93, pywin32 312.

## Executive summary

| Priorité | Constats | Certitude | Statut |
|---|---|---|---|
| **P0** | 0 | — | — |
| **P1** | 0 | — | — |
| **P2** | 2 | 2 Confirmed (P2-1 : mécanisme reproduit, dossier courant à l'ouverture par association *Very likely*) | 2 corrigés, validés dans l'application |
| **P3** | 2 | 1 Confirmed (code) / Possible (scénario), 1 Possible | P3-1 corrigé, validé dans l'application ; P3-2 non retenu (choix de l'utilisateur) |
| **P4** | 3 | 1 Confirmed, 1 Possible, 1 informatif | P4-1 corrigé pour la fenêtre d'erreur ; P4-2 corrigé (test automatique) ; P4-3 non retenu |
| **Constats ajoutés pendant les corrections** | 3 | Confirmed | C-1 et C-2 corrigés (Bibliothèque, antérieurs à l'audit, sans rapport avec la sécurité) ; C-3 corrigé (garde-fou de P2-1) |

**Principales zones à risque** :
- lancement de programmes Windows par leur seul nom (`explorer`, `notepad.exe`), que Windows cherche d'abord dans le dossier de l'exe puis dans le dossier courant (P2-1) ;
- fichiers produits pour d'autres programmes à partir de données externes : export Excel de la Bibliothèque (P2-2) ;
- chemins de décodage qui contournent la restriction des formats d'image de l'Audit 6 (P3-1) ;
- intégrité des exécutables livrés et confiance accordée au dossier de l'exe (P3-2, P4-3).

**Causes communes** :

| Cause | Constats |
|---|---|
| **Un emplacement que l'utilisateur ne contrôle pas est traité comme de confiance** (dossier courant, dossier de l'exe ONE FILE, souvent « Téléchargements ») | P2-1, P3-2 ; même famille que l'Audit 6, P2-4 (jonctions NTFS suivies) |
| **Donnée externe transmise à un programme qui l'interprète** (ici un tableur qui exécute `=…`) | P2-2 ; même famille que l'Audit 6, P0-1 et P1-1 (jokers de 7z, HTML des `QLabel`) |
| **Restriction centrale contournée par un chemin secondaire** (repli sur un autre décodeur, autre fenêtre en détection automatique) | P3-1, P4-1 ; même famille que l'Audit 6, C-8 et C-11 (chemins de lecture hors des lecteurs communs) |
| **Livraison manuelle sans trace vérifiable** (pas de signature, d'empreinte publiée ni de versions figées) | P3-2, P4-3 |

**Ce qui est solide** (détail dans « Zones examinées sans problème ») : aucun `shell=True`, aucun `eval`/`exec`/`pickle` ; outils d'archive lancés par chemin absolu dans le dossier de l'exe, avec `--` et l'entrée standard fermée ; TLS vérifié partout (aucun `verify=False` ni contexte SSL désactivé), délais réseau présents ; pas de mise à jour automatique (la vérification ne fait que comparer un numéro et ouvrir une page fixe) ; aucun secret dans le code ni l'historique ; clé API chiffrée par DPAPI et masquée dans les messages et le journal ; aucun privilège élevé (manifeste `asInvoker`, registre `HKCU` seulement) ; PyMuPDF isolé dans des process séparés ; versions des dépendances et des outils natifs embarqués à jour, sans vulnérabilité publique connue dans les versions utilisées.

---

## P0 — Critique

Aucun constat.

## P1 — Élevée

Aucun constat.

---

## P2 — Moyenne

### P2-1 · Programmes Windows lancés par leur seul nom : un `explorer.exe` ou `notepad.exe` placé dans le dossier courant ou à côté de l'exe est exécuté à la place de celui de Windows

- **Certitude** : Confirmed (mécanisme reproduit) ; dossier courant égal au dossier du document à l'ouverture par « Ouvrir avec » / double-clic : *Very likely* (comportement habituel de l'Explorateur, non mesuré dans l'application) · **Gravité** : exécution d'un programme arbitraire avec les droits de l'utilisateur, au clic sur une commande ordinaire · **Statut** : Corrigé
- **Code concerné** :
  - `panel_widget.PanelWidget._open_temp_folder`, `_open_config_folder` : `subprocess.Popen(["explorer", dossier])` (mode d'emploi, section Configuration) ;
  - `error_log_dialog_qt` (clic sur le chemin du journal quand il n'existe pas encore) : `["explorer", self._folder]` ;
  - `user_guide_qt` → `_on_anchor_clicked` : `["explorer", path]`, `["explorer", "/select,", path]` ;
  - `library_window._explorer_select` (repli quand `SHOpenFolderAndSelectItems` échoue, utilisé par toute l'application, skill `explorer-select`) et `LibraryWindow._action_open_explorer` : `['explorer', …]` ;
  - `batch_metadata_dialog_qt._open_log` : `["notepad.exe", path]` (lien « voir le journal » du résumé de l'import de métadonnées en lot) ;
  - mode développement seulement : `archive_loader._get_7z_exe` rend `os.path.abspath(".")\7zip\7z.exe` quand `sys._MEIPASS` n'existe pas, c'est-à-dire un `7z.exe` pris dans le **dossier courant**, lancé ensuite à chaque ouverture d'un CB7 (même construction, sans exécution, pour les ressources de `font_loader.resource_path`, `localization`, `menubar_qt`, `comicinfo_dialog_qt`, `easter_eggs_qt`).
- **Constat** : `subprocess.Popen` avec une liste et sans `executable` appelle `CreateProcess(NULL, ligne de commande)`. Pour un nom sans chemin, Windows cherche dans l'ordre : le dossier de l'exe appelant, **le dossier courant**, `System32`, puis le dossier Windows (`explorer.exe` n'est que dans ce dernier), puis le `PATH`. Le dossier courant n'est écarté que si la variable `NoDefaultCurrentDirectoryInExePath` est définie, ce qui n'est pas le cas d'une session Windows ordinaire. MosaicView ne fixe jamais son dossier courant (aucun `os.chdir`).
- **Reproduction (sans danger)** : dossier contenant une copie de `whoami.exe` nommée `hostname.exe` ; depuis ce dossier, `subprocess.run(['hostname'])` affiche le nom du compte (copie lancée) au lieu du nom de la machine. Avec `NoDefaultCurrentDirectoryInExePath=1`, c'est le vrai `hostname` qui s'exécute.
- **Scénarios de déclenchement** :
  1. L'utilisateur télécharge un lot de BD sous forme d'archive (ZIP, torrent) qui contient aussi un fichier `explorer.exe` (éventuellement caché, attribut conservé par 7-Zip ou WinRAR). Il double-clique sur un CBZ de ce dossier : MosaicView démarre avec ce dossier comme dossier courant. Plus tard, il clique sur « Ouvrir le dossier des fichiers temporaires », sur le chemin du journal, sur « Ouvrir dans l'Explorateur » de la Bibliothèque, ou un repli de `_explorer_select` se produit : le programme du dossier est lancé, sans que l'utilisateur ait double-cliqué sur un exécutable.
  2. Version ONE FILE lancée depuis le dossier Téléchargements : tout `explorer.exe` ou `notepad.exe` présent dans ce dossier (téléchargé par un site, après l'avertissement du navigateur) est lancé de la même manière (dossier de l'exe, premier de l'ordre de recherche).
- **Prérequis** : pouvoir déposer un fichier d'un nom précis dans un dossier que l'utilisateur ouvre ou d'où il lance MosaicView, puis action de l'utilisateur sur l'une des commandes citées. D'où P2 et non P1 : impact fort, conditions réelles mais restreintes.
- **Protections existantes** : aucune pour ce cas ; les outils d'archive embarqués (`7z.exe`, `UnRAR.exe`) sont, eux, lancés par chemin absolu dans l'exe compilé.
- **Comportement attendu** : un programme de Windows est toujours lancé par son chemin complet dans le dossier Windows ; un outil embarqué est cherché à côté du code, jamais dans le dossier courant.
- **Correction recommandée** : une fonction commune dans `utils.py` qui rend le chemin complet d'un programme de Windows (dossier Windows lu par `GetWindowsDirectoryW`, `explorer.exe` à sa racine, `notepad.exe` dans `System32`), utilisée par tous les sites ci-dessus ; `_get_7z_exe` (et, par cohérence, les autres `abspath(".")`) fondé sur l'emplacement du code (`__file__`) en mode développement. Garde-fou AST : aucun appel `subprocess.Popen`/`run` dont le premier élément est un littéral sans chemin.
- **Tests existants** : aucun. **Tests à ajouter** : la fonction commune rend un chemin absolu existant ; garde-fou AST ; `_get_7z_exe` indépendant du dossier courant.
- **Correction appliquée** : `utils.windows_program(name)` — dossier Windows lu par `GetSystemWindowsDirectoryW` (repli : variable `SystemRoot`, puis `C:\Windows`), `explorer.exe` à sa racine, tout autre programme dans `System32` ; utilisée par les 8 sites (`PanelWidget._open_temp_folder`, `_open_config_folder`, fenêtre du journal des erreurs, `user_guide_qt._on_anchor_clicked`, les deux replis de `library_window._explorer_select`, `LibraryWindow._action_open_explorer`, `batch_metadata_dialog_qt._open_log`). `archive_loader._get_7z_exe` hors exe compilé : dossier du projet déduit de `__file__`. Les autres `os.path.abspath(".")` (ressources en mode développement : polices, traductions, icônes) n'exécutent rien et n'ont pas été modifiés.
- **Tests** : `tests/test_windows_programs.py` (nouveau, 6 tests) : `explorer.exe` dans le dossier Windows, `notepad.exe` dans `System32`, chemins existants et indépendants du dossier courant ; garde-fou AST sur `modules/qt/` et `MosaicView.py` (aucun appel `subprocess.Popen`/`run`/`call`/`check_call`/`check_output` dont le programme est un littéral sans dossier), avec son auto-test ; `_get_7z_exe` indépendant du dossier courant. `tests/test_error_reporting.py` adapté (fournit `__file__` à l'extraction AST de `_get_7z_exe`). Manuel, validé : dossiers temporaire et de configuration du mode d'emploi, chemin du journal des erreurs, « Ouvrir dans l'Explorateur » et lien d'export de la Bibliothèque, journal de l'import de métadonnées en lot dans le Bloc-notes. Le lancement de `MosaicView.py` depuis un autre dossier (7z) n'a pas été essayé (couvert par le test automatique).
- **Interactions** : skill `explorer-select` (repli de `_explorer_select`) ; Audit 6, P0-2 (ouverture avec l'application par défaut : elle passe par `os.startfile`, qui n'est pas concerné, car le chemin est complet).

### P2-2 · Export Excel de la Bibliothèque : une métadonnée qui commence par `=` devient une formule exécutée par le tableur

- **Certitude** : Confirmed (code et comportement d'`openpyxl` vérifiés) · **Gravité** : exfiltration du catalogue (chemins, donc nom du compte Windows, titres) ou lien piégé dans un fichier que l'utilisateur considère comme le sien · **Statut** : Corrigé
- **Code concerné** : `library_window.py` → `LibraryWindow._action_export` : chaque valeur est ajoutée par `data.append(str(val))` puis `ws.append(data)`.
- **Constat** : `openpyxl` donne le type « formule » (`data_type == 'f'`) à toute chaîne qui commence par `=` (vérifié : `'=HYPERLINK("http://x","a")'` → `f`). Les colonnes exportées viennent du ComicInfo.xml des fichiers indexés (série, titre, auteurs, résumé, éditeur…) et des noms de fichiers, c'est-à-dire de BD téléchargées. Le classeur produit n'a pas de valeurs calculées en cache : Excel ou LibreOffice calculent les formules à l'ouverture. Le fichier est créé localement, donc sans marque « venu d'Internet » ni mode protégé.
- **Scénario** : un CBZ diffusé avec `<Title>=HYPERLINK("https://site/?d="&B5&C5,"Ouvrir")</Title>` ou une formule réseau (`WEBSERVICE`, `IMPORTXML` dans d'autres tableurs) ; l'utilisateur indexe son dossier, exporte la Bibliothèque et ouvre le classeur : la cellule envoie au site, au clic ou au calcul selon le tableur, le contenu d'autres cellules (dont la colonne des dossiers, qui contient `C:\Users\<compte>`). Les formules DDE (`=cmd|…`) sont bloquées par défaut dans les Excel récents : exécution de commande non retenue.
- **Prérequis** : un comic piégé indexé, un export, puis l'ouverture dans un tableur. D'où P2.
- **Protections existantes** : aucune (les autres affichages de métadonnées sont protégés depuis l'Audit 6, P1-1, mais l'export n'était pas dans son périmètre).
- **Comportement attendu** : toute valeur textuelle est écrite comme texte, affichée telle quelle par le tableur.
- **Correction recommandée** : forcer le type texte (`cell.data_type = 's'`) pour toute cellule dont la valeur est une chaîne, ce qui garde le texte exact (vérifié : écrit en `inlineStr`) au lieu de le préfixer d'une apostrophe. Fonction séparée de la fenêtre pour être testée sans Qt.
- **Tests à ajouter** : une ligne contenant `=…`, `+…`, `-…`, `@…` produit des cellules de type texte, valeurs inchangées ; nombres (taille) gardés numériques.
- **Correction appliquée** : `library_window._excel_text_cells(cells)` (fonction de module, testable sans Qt) donne le type texte (`data_type = 's'`) à toute cellule dont la valeur est une chaîne ; appelée sur chaque ligne de données après `ws.append`. Texte gardé exact, sans apostrophe ajoutée.
- **Tests** : `tests/test_library_excel_export.py` (nouveau, 3 tests, classeur réellement écrit puis relu) : sans correction, `openpyxl` écrit bien une formule (le danger est réel) ; avec correction, aucune formule, valeurs inchangées, type texte ; nombres gardés numériques. Manuel, validé : CBZ de test dont le ComicInfo.xml contient `=1+1`, `=HYPERLINK(…)`, `+2+3`, `@SUM(1,2)`, `-4+5`, indexé puis exporté ; le classeur produit ne contient aucune formule et ces 5 valeurs en texte (vérifié en relisant le fichier).
- **Interactions** : Bibliothèque (`library_db`, index du ComicInfo.xml) ; règle de sécurité n° 3 de `CLAUDE.md` (même principe : le texte externe n'est jamais interprété).

---

## P3 — Faible

### P3-1 · Couverture ComicVine : quand Pillow ne sait pas la lire, les octets sont confiés aux décodeurs de Qt, plus nombreux, ce qui contourne la restriction des formats de l'Audit 6

- **Certitude** : Confirmed (code) / Possible (scénario) · **Statut** : Corrigé (repli supprimé) ; plugins laissés dans les `.spec` (choix de l'utilisateur) · **Lien** : Audit 6, P1-2 (`restrict_pillow_formats`)
- **Code concerné** : `comicvine_dialog_qt.py` → fonction qui convertit la couverture téléchargée (`_ImageWorker` → `QPixmap.fromImage(QImage.fromData(data))`) : Pillow convertit en JPEG ; en cas d'échec, `# repli : données confiées telles quelles à Qt`. `MosaicView_ONE_DIR.spec` / `MosaicView_ONE_FILE.spec` embarquent **tous** les plugins `imageformats` de PySide6 (`qgif`, `qico`, `qjpeg`, `qtiff`, `qwebp`, mais aussi `qsvg`, `qtga`, `qicns`, `qwbmp`, `qpdf`).
- **Constat** : un fichier qu'aucun des 9 formats autorisés ne reconnaît est justement celui qui part vers Qt, qui essaie alors tous ses plugins d'après le contenu. L'adresse vient de la réponse ComicVine ; `_parse_image_url` accepte `http://` : une réponse ou une image servie en clair peut être remplacée par un tiers sur le réseau.
- **Impact** : surface d'attaque élargie (décodeurs SVG, TGA, ICNS, et PDF par PDFium si `Qt6Pdf.dll` est présent) dans le process de l'application, à l'affichage d'une simple vignette. Aucune faille connue n'est exploitée ici : défense en profondeur.
- **Correction recommandée** : en cas d'échec de Pillow, rendre une image vide (même résultat qu'une image illisible aujourd'hui) ; retirer des `.spec` les plugins `imageformats` inutiles (les icônes sont toutes en PNG ou ICO) — modification de distribution, à valider par l'utilisateur.
- **Tests à ajouter** : fonction de conversion extraite par AST : octets non reconnus par Pillow → aucun appel à `QImage.fromData`.
- **Correction appliquée** : `comicvine_dialog_qt._bytes_to_pixmap` rend `None` quand Pillow ne lit pas l'image (la fenêtre affiche alors un tiret, comme pour une image vide) ; seul le JPEG réencodé est confié à Qt, avec son format indiqué (`QImage.fromData(…, "JPEG")`). `_cover_pixmap_from_state` (couverture tirée du comic ouvert) essaie désormais la page suivante quand une page n'est pas lisible, au lieu de renvoyer une image vide.
- **Plugins `imageformats`** : mesurés (1,9 Mo en tout ; `qicns`, `qpdf`, `qsvg`, `qtga`, `qwbmp` : environ 210 Ko). Gain de taille nul et, le seul chemin connu étant fermé, gain de sécurité très faible : laissés, choix de l'utilisateur.
- **Tests** : `tests/test_comicvine_cover_decoding.py` (nouveau, 2 tests, `QImage`/`QPixmap` remplacés) : image lisible confiée à Qt en JPEG ; SVG, PDF et octets quelconques jamais confiés à Qt. Manuel, validé : couvertures ComicVine affichées comme avant ; CBZ de test dont la première page est illisible → la couverture affichée est la page 2.

### P3-2 · Exécutables livrés sans signature ni empreinte publiée ; la version ONE FILE fait confiance au dossier d'où elle est lancée

- **Certitude** : Possible (dépend de l'emplacement choisi par l'utilisateur) · **Statut** : Non corrigé, non retenu — l'utilisateur juge la signature de code (certificat, vérification d'identité, `signtool` ou compilation sur GitHub Actions) disproportionnée pour le projet ; les empreintes publiées et la recommandation du README n'ont pas été retenues non plus
- **Constat** :
  - Les exécutables publiés sur GitHub Releases ne sont pas signés (`codesign_identity=None`, procédure de `RELEASE.txt`), et aucune empreinte SHA-256 n'est publiée : un utilisateur ne peut pas vérifier qu'un exécutable reçu d'un miroir ou d'un tiers est bien celui de l'auteur.
  - La version ONE FILE est typiquement lancée depuis « Téléchargements ». Windows y cherche en premier les DLL non système du chargeur PyInstaller et des process enfants, et Qt ajoute le dossier de l'exe (`QCoreApplication::applicationDirPath`) à ses chemins de plugins. Une DLL ou un sous-dossier de plugins déposé à côté de l'exe pourrait donc être chargé. Ce risque est commun à toute application lancée depuis un dossier partagé avec des téléchargements, et Microsoft le considère comme relevant de l'emplacement choisi ; il n'est pas corrigeable dans le code Python (il intervient avant son exécution). Il complète P2-1, qui, lui, est corrigeable.
- **Correction recommandée** (choix de l'utilisateur) : publier l'empreinte SHA-256 de chaque fichier dans la note de version (coût nul, étape à ajouter à `RELEASE.txt`) ; recommander dans le README de placer l'exe dans un dossier dédié ; signature de code envisageable plus tard (certificat payant).
- **Tests** : sans objet (procédure de publication).

---

## P4 — Informatif

| # | Constat | Certitude | Code | Recommandation |
|---|---|---|---|---|
| **P4-1** | `ErrorDialog` et `InfoDialog` affichent leur message en détection automatique (pas de `Qt.PlainText`). Un message dont la **première ligne** contient une balise connue (ou `&lt;`) est rendu en HTML, `<img src="\\serveur\…">` compris (mécanisme de l'Audit 6, P1-1). Les 96 messages qui insèrent une valeur variable ont été passés en revue : les valeurs externes possibles en première ligne sont des noms de fichiers sur disque (sans `<` ni `>` sous Windows) ou des messages d'exception sans nom de membre ; les noms de membres d'archive passent par des fenêtres déjà en texte brut. **Aucun chemin exploitable trouvé**, mais la protection repose sur la forme de chaque message et de chaque traduction. | Possible | `dialogs_qt.ErrorDialog`, `InfoDialog` | `ErrorDialog` en texte brut par défaut, sauf indication contraire de l'appelant (vérifier les messages qui comptent sur `<br>` ou `&nbsp;`) ; étendre `tests/test_check_plain_text_labels.py`. |
| **P4-2** | Envoi du journal par mail : la ligne ajoutée quand le journal est tronqué (`error_log.mail_partial`) contient le chemin complet du journal, donc `C:\Users\<compte>\…`, alors que tout le reste du journal remplace le dossier du profil par `%USERPROFILE%` (Audit 9, P2-2). | Confirmed | `error_log_dialog_qt.mail_content` | Passer ce chemin par `error_log._shorten_paths`. |
| **P4-3** | Compilation non reproductible et provenance non tracée : `requirements.txt` en `>=` sans fichier de versions figées ; l'environnement de compilation contient des paquets étrangers à l'application (playwright, py7zr, pycryptodomex, pyturbojpeg, beautifulsoup4, psutil…), qui n'entrent dans l'exe que s'ils sont importés, mais rendent son contenu dépendant de cet environnement ; `7z.exe`, `7z.dll` et `UnRAR.exe` sont versionnés sans source ni empreinte notées (versions vérifiées à jour, skill `check-embedded-versions`). | — | `requirements.txt`, `.spec`, `7zip/`, `unrar/` | Fichier de versions figées pour la compilation (`pip freeze` de l'environnement utilisé) ; empreintes et adresse de téléchargement des outils natifs dans leur `license.txt` ou dans le skill `check-embedded-versions`. |

---

**Suites données aux P4** :

| # | Statut | Correction | Tests |
|---|---|---|---|
| **P4-1** | Corrigé pour `ErrorDialog` ; `InfoDialog` inchangé | Vérification faite avant la correction : aucun des 42 messages affichés par `ErrorDialog` ne contient de HTML, dans aucune des 47 langues, et aucun appelant n'y ajoute de lien. `setTextFormat(Qt.PlainText)` posé dans `ErrorDialog.__init__` avant tout texte ; rien ne change à l'écran. `InfoDialog` affiche volontairement des liens (chemin d'un fichier exporté) : laissé en détection automatique, sans chemin exploitable connu. | `test_check_plain_text_labels.py` (1 nouveau : `test_error_dialog_is_plain_text`) |
| **P4-2** | Corrigé | `mail_content` passe le chemin du journal par `error_log._shorten_paths` : `%USERPROFILE%\…`, comme le reste du journal. | `test_error_log.py` (test existant de `mail_content` complété : chemin du profil absent, `%USERPROFILE%` présent). Non essayé dans l'application (journal tronqué difficile à provoquer) |
| **P4-3** | Non retenu | Choix de l'utilisateur : pas d'étape supplémentaire à la publication (versions figées), provenance des outils natifs jugée sans intérêt pour le projet. | — |

## Constats ajoutés pendant les corrections

| # | Constat | Suite |
|---|---|---|
| **C-1** | Antérieur à l'audit, sans rapport avec la sécurité. Relevé par l'utilisateur pendant le test manuel de P2-2 : une bibliothèque qui vient d'être créée n'apparaît pas dans les bibliothèques récentes. Cause, lue dans le code et confirmée par l'observation : `add_to_recent_dbs` n'était appelée que par `LibraryWindow._action_open_db`, jamais par `_on_new_db_accepted`. La base n'était retrouvable qu'en allant chercher son fichier `.mvdb`. | Corrigé : `_on_new_db_accepted` l'ajoute aux récentes dès sa création. Validé dans l'application. Pas de test automatique (méthode de la fenêtre Qt). |
| **C-2** | Antérieur à l'audit, sans rapport avec la sécurité. Relevé au même moment : après la création d'une bibliothèque, le bouton d'export reste masqué alors que le premier scan a rempli le tableau. Cause : le bouton n'est rendu visible que par le chargement d'une base (`_populate_table`, chargement par lots) ; `_on_scan_finished` met à jour le tableau et le nombre de résultats sans s'en occuper, et le tableau d'une base neuve est vide au moment où le bouton est masqué. | Corrigé : `_on_scan_finished` rend le bouton visible selon le nombre de résultats (et le masque si le scan a vidé le tableau). Validé dans l'application. Pas de test automatique (méthode de la fenêtre Qt). |
| **C-3** | Relevé par la suite de tests, après la correction de P2-1 : le garde-fou de `test_windows_programs.py` prenait pour un lancement de programme tout appel de méthode nommée `run` (`PdfProbe.run("count", …)`, `PdfProbe.run("cover", …)`, `run("unlock", …)`, `run("cover_jpeg", …)`) : 4 faux positifs. | Corrigé : seuls les appels de `subprocess.X` comptent ; l'auto-test vérifie qu'un `probe.run('count', p)` n'est pas signalé. |

## Zones examinées sans problème significatif, fausses pistes écartées

- **Dépendances (vulnérabilités publiques)** : Pillow 12.3.0 contient les correctifs des failles 2026 (PSD, polices, EPS, McIdas ; corrigées en 12.2.0 et 12.3.0), et ces décodeurs sont de toute façon écartés par `restrict_pillow_formats` ; urllib3 2.7.0 contient le correctif de CVE-2026-44431 (en-têtes transmis lors d'une redirection d'origine différente, corrigé en 2.7.0) ; lxml 6.1.3 est postérieur aux correctifs de CVE-2026-41066 (6.1.0) et CVE-2026-49825 (`Cleaner`, 6.1.1 ; `Cleaner` n'est pas utilisé) ; CVE-2026-3029 de PyMuPDF concerne la commande `embedded_get` de son interface en ligne de commande, jamais appelée par MosaicView. Aucune dépendance vulnérable confirmée. **Alertes non confirmées** : avis MuPDF CVE-2026-25556 et CVE-2026-7233 relayés par des agrégateurs sans détail technique ni plage de versions ; non retenus, PyMuPDF restant isolé dans des process séparés.
- **Outils natifs** : 7-Zip 26.03 et UnRAR 7.23.0, à jour ; seules les commandes de lecture (`l`, `e -so`, `p`) sont utilisées, jamais l'extraction sur disque : les failles d'extraction (liens symboliques, traversée) ne sont pas atteignables ; `-spd` et `--` déjà en place (Audit 6).
- **Processus externes** : listes d'arguments, jamais `shell=True` ; entrée standard fermée ; `CREATE_NO_WINDOW` ; codes de retour contrôlés (`_list_7z_files`, `_rar_bytes_without_crc`) ; sortie limitée en taille (`_run_and_read`) ; `UnRAR.exe` fixé par chemin absolu (`rarfile.UNRAR_TOOL`) dans l'exe compilé ; process PDF lancés par `multiprocessing` en `spawn` (exe par chemin absolu, canal authentifié). `os.startfile` ne reçoit que des chemins complets (pas de recherche dans le dossier courant).
- **Arguments de ligne de commande** : `QApplication(sys.argv)` accepte des options de Qt (`-platformpluginpath`…), mais la seule entrée extérieure est `"%1"` de la déclaration « Ouvrir avec », toujours un chemin absolu : non atteignable sans un raccourci forgé, qui pourrait lancer n'importe quoi de lui-même.
- **Réseau** : `urllib` et `requests` vérifient les certificats (aucun contexte désactivé) ; délais partout (5 s mise à jour, 10 s images, 30 s ComicVine) ; identifiants ComicVine strictement numériques dans les URL ; clé API envoyée seulement à l'hôte fixe ComicVine, en HTTPS ; `urllib` refuse les redirections vers `file://` ; la vérification de mise à jour ne télécharge rien d'exécutable (compare `tag_name` avec `packaging.Version`, ouvre une page fixe). Redirection vers `ftp://` acceptée par `urllib` pour l'import Web : sans conséquence (lecture seule, tailles limitées depuis l'Audit 6, P3-4).
- **Secrets** : aucun secret dans le code ni l'historique Git (recherche de motifs de clés de 40 caractères hexadécimaux, `api_key`, `password`, `token`) ; clé ComicVine chiffrée par DPAPI (liée au compte Windows), masquée dans les erreurs (`_redact_api_key`) et dans tout le journal (`error_log._redact`, causes chaînées comprises) ; `.mosaicview_config.json` exclu du dépôt.
- **Fichiers temporaires** : `%TEMP%\MosaicViewTemp` est dans le profil de l'utilisateur (pas de répertoire partagé entre comptes) ; temporaires écrits à côté des fichiers de l'utilisateur par `mkstemp` (`make_temp_path`) ; fichiers ouverts avec l'application par défaut limités à une liste blanche (Audit 6, P0-2) ; `cleanup_stale_mei_dirs` ne supprime un dossier `_MEI*` que s'il peut être renommé — vérifié : un dossier dont un fichier est ouvert est refusé (`WinError 5`), donc un `_MEI` d'une application PyInstaller en cours d'exécution est épargné.
- **Privilèges** : aucun manifeste d'élévation (PyInstaller, `uac_admin` absent : `asInvoker`) ; seule écriture système : `HKCU\Software\Classes\Applications\MosaicView.exe` (« Ouvrir avec »), commande correctement entre guillemets ; aucun service, aucune tâche planifiée.
- **Exécution de code dynamique** : aucun `eval`, `exec`, `pickle`, `marshal` ; macros JSON dispatchées par noms connus ; les deux `__import__` portent sur des noms fixes.
- **Base `.mvdb`** : requêtes paramétrées, noms de colonnes et opérateurs pris dans des listes blanches (`_SEARCHABLE`, `_OP_MAP`, `link` limité à `AND`/`OR`). Une base hostile peut au plus ralentir (vue ou déclencheur coûteux) ; une `.mvdb` reste un fichier de l'utilisateur (Audit 6, P2-3).
- **Affichages Qt** : `QTextEdit` des métadonnées et du `.nfo` remplis par `setPlainText` ; les autres décodages Qt de données venues d'une page passent d'abord par Pillow puis PNG (`renumbering_qt`, `resize_dialog_qt`), seule la couverture ComicVine faisait exception (P3-1).
- **Canal d'instance unique** : nom prévisible déjà traité (Audit 6, P4-5). **Constat rectifié ensuite (1.10.4)** : les droits par défaut du canal ne le réservent pas au compte courant. Relevés sur le poste de l'utilisateur pendant que MosaicView tournait : lecture pour Tout le monde et pour l'accès anonyme, contrôle total pour Système et Administrateurs (`D:(A;;FR;;;WD)(A;;FR;;;AN)(A;;FA;;;SY)(A;;FA;;;BA)`). Un autre compte standard ne peut pas écrire de chemin, mais une connexion en lecture seule suffisait à faire remonter la fenêtre (chemin vide). `QLocalServer.UserAccessOption` n'y aurait rien changé (sous Windows, Qt ne construit ses propres droits que pour `WorldAccessOption`). **Corrigé** : le serveur lit le PID du client (`single_instance_qt._pipe_client_pid` : `GetNamedPipeClientProcessId`, 0 pour un client d'un autre ordinateur) et coupe, avant la bannière et sans rien traiter, toute connexion qui n'est pas d'un process du compte courant (`process_owner.process_belongs_to_current_user`). Un lancement de MosaicView refusé par erreur ne reçoit pas de bannière et démarre normalement avec son fichier. Tests : `test_process_owner.py` (4 nouveaux, dont un canal nommé réel).
- **Journal de numérisation envoyé par mail** : propriétés du scanner, aucune donnée sensible relevée.
- **Chaîne de livraison** : aucune CI ni action automatisée, donc aucun jeton exposé ; publication manuelle (`RELEASE.txt`) ; fichiers de développement (`idees.txt`, `prompt.txt`, configuration, `.venv`) exclus du dépôt et absents des `.spec`.

## Recoupements avec les audits précédents

- Audit 6, P1-1 et P4-1 (texte externe interprété par Qt) : P4-1 en est la suite pour les fenêtres génériques ; P2-2 applique le même principe à un autre interpréteur (tableur).
- Audit 6, P1-2 (formats de Pillow) : P3-1 est un chemin qui la contourne.
- Audit 6, P2-4 (jonctions NTFS) : même erreur de confiance envers un emplacement que l'utilisateur ne maîtrise pas que P2-1.
- Audit 9, P2-2 (chemins du profil masqués) : P4-2 en est un reste.

## Tests

- **Existants concernés** : `test_comicvine_requests.py` (masquage de la clé, réponses), `test_error_log_capture.py` (secrets masqués dans le journal), `test_pillow_formats.py`, `test_check_plain_text_labels.py`, `test_untrusted_names.py`, `test_7z_member_extraction.py`.
- **Manquants au rapport initial** : lancement des programmes Windows par chemin complet (P2-1) ; type texte des cellules de l'export Excel (P2-2) ; absence de repli vers Qt pour la couverture (P3-1) ; chemin du journal raccourci dans le mail (P4-2).
- **Ajoutés** (suite passée de 1477 à 1489 tests) :

| Fichier | Couvre |
|---|---|
| `test_windows_programs.py` (nouveau, 6 tests) | P2-1 : chemins complets des programmes de Windows, garde-fou AST des lancements par nom nu, `7z.exe` indépendant du dossier courant |
| `test_library_excel_export.py` (nouveau, 3 tests) | P2-2 |
| `test_comicvine_cover_decoding.py` (nouveau, 2 tests) | P3-1 |
| `test_check_plain_text_labels.py` (1 nouveau) | P4-1 |
| `test_error_log.py` (test existant complété) | P4-2 |

- **Toujours manquants** : C-1 et C-2 (méthodes de la fenêtre Qt de la Bibliothèque, validées dans l'application seulement) ; P2-1 dans l'application avec un faux `explorer.exe` dans le dossier courant (reproduction faite hors de l'application, sur le mécanisme de `subprocess`).

## Plan de correction (ordre proposé)

1. **P2-1** : fonction commune des chemins de programmes Windows, appliquée aux 8 sites, `_get_7z_exe` (et autres `abspath(".")`) fondés sur `__file__`, garde-fou AST. Aucune dépendance.
2. **P2-2** : cellules texte dans l'export Excel, fonction testable sans Qt.
3. **P3-1** : suppression du repli vers Qt ; retrait des plugins `imageformats` inutiles des `.spec` sur accord de l'utilisateur (modification de distribution).
4. **P4-2** : chemin raccourci dans le mail (une ligne).
5. **P3-2, P4-3** : décisions de distribution (empreintes publiées, versions figées, provenance des outils natifs), à documenter dans `RELEASE.txt` / README si l'utilisateur les retient.
6. **P4-1** : `ErrorDialog` en texte brut par défaut, après revue des messages qui contiennent du HTML voulu ; optionnel.

## Corrections restant à faire

Faits : P2-1, P2-2, P3-1, puis P4-2 et P4-1 (fenêtre d'erreur), C-3, puis C-1 et C-2 ; suite complète passée (1489 tests) ; validés dans l'application sauf P4-1 (aucun changement visible), P4-2 et la partie 7z de P2-1 (tests automatiques seulement). Entrées ajoutées à la section [1.10.0] du CHANGELOG (cinq puces « Security » : P2-1, P2-2, P3-1, P4-1, et la partie 7z de P2-1 ; une puce « Error log » : P4-2 ; deux puces « Library » : C-1, C-2 ; titre complété) ; nombre de tests porté à 1489 dans `CLAUDE.md` et `RELEASE.txt` ; section « Sécurité » de `CLAUDE.md` complétée (n° 5 : jamais d'octets bruts confiés à Qt ; n° 6 : programmes lancés par leur chemin complet ; n° 7 : valeurs externes écrites comme données dans un fichier destiné à un autre programme) ; skills mis à jour : `explorer-select` (chemin complet de l'Explorateur, garde-fou), `library` (bases récentes à la création, bouton d'export, cellules texte de l'export Excel), `comicvine-metadata-fetch` (couvertures décodées par Pillow seulement), `config-storage` (chemin raccourci dans le mail du journal). Fichiers de test manuel (CBZ piégés, aucun contenu dangereux) laissés hors du dépôt, dans `C:\tmp\MosaicView_audit11\`.

Non retenus, par choix de l'utilisateur : P3-2 (signature et empreintes des exécutables), P4-3 (versions figées, provenance des outils natifs), retrait des plugins `imageformats` inutiles (P3-1), `InfoDialog` en texte brut (P4-1, liens voulus).

---

# Consolidation des tests — lacunes restantes des audits 4 à 11 (version 1.10.0)

- **Période** : octobre 2026 (dépôt au commit `5455d5b`, version 1.10.0 non publiée).
- **Objet** : pas un nouvel audit. Reprendre les tests déclarés « toujours manquants » par les audits 4 (asynchronisme), 7 (erreurs et annulations), 8 (cycle de vie des fenêtres), 9 (journal des erreurs), 10 (couverture des tests) et 11 (sécurité), vérifier dans le code actuel s'ils manquent encore, et ajouter ceux qui apportent une garantie utile. Ordre : P0 (perte de données), P1 (mauvais document, état incohérent), P2, P3.
- **Méthode** : lecture des sections de ces audits, du code concerné et des tests existants avant chaque ajout. Tests sans Qt, sans réseau, sans attente : fonctions et méthodes des modules Qt extraites par `tests/ast_loader.py`, vrai `AppState`, vrais fichiers sur disque ; seuls les workers, l'affichage et les fenêtres sont remplacés. Un résultat « déjà en file d'attente » est rejoué en appelant le slot avec son émetteur (`sender()`) ou les slots captés à l'émission, après l'annulation ou le remplacement : la course de Qt (connexion vérifiée à l'émission, pas à la livraison) devient une séquence déterministe. Aucun outil de couverture n'a été exécuté : aucune couverture mesurée n'est annoncée. Aucun test lancé par Claude (règle de `CLAUDE.md`) ; la suite a été passée par l'utilisateur à chaque étape.

## Résultat

| Niveau | Lacunes examinées | Tests ajoutés | Défaut de production |
|---|---|---|---|
| P0 | Source supprimée pendant une conversion par lot (Audits 4 et 10) ; import de métadonnées enregistré après une réécriture du fichier ; source modifiée par un autre programme pendant sa conversion | 7 + 15 | 2, corrigés (C-1, C-2) |
| P1 | Résultats périmés : ouverture d'archive et de PDF, ajout d'une archive, fusion d'un PDF, vérification des mises à jour ComicVine (Audit 4, P1-2, P1-4, P2-3, C-3) ; confirmations de la Bibliothèque après un changement de base | 30 + 6 | 1, corrigé (C-3) |
| P2 | Aperçu de la Bibliothèque (Audit 4, P2-2) ; images déposées puis archive ouverte (Audit 4, P2-1) | 8 | — |
| P3 | Annulations à la fermeture, ajouts différés, arrêt à la sortie | 0 (déjà couverts) | — |

Suite : 1489 tests au début, 1534 après la première série, **1555** à la fin (protection contre une source modifiée, fusion d'un PDF), tous passés. Les nombres de tests comptent les cas d'un test paramétré.

## Tests ajoutés et invariants vérifiés

| Fichier | Tests | Invariant |
|---|---|---|
| `test_batch_loops.py` | 6 (CBR et CB7) | Source supprimée par un autre programme entre deux pages, qui écrit au même moment le CBZ visé : le CBZ incomplet du lot ne prend jamais ce nom (fichier de l'autre programme ni remplacé ni supprimé), aucun temporaire, rien à la Corbeille, échec compté et consigné (page en cause nommée) ; le lot passe au fichier suivant et le convertit ; source disparue juste après la relecture du CBZ : CBZ complet gardé, conversion comptée, échec de la suppression signalé. Les faux lecteurs RAR et 7z échouent désormais si l'archive a quitté le disque (comme `rarfile` et 7z, qui la rouvrent à chaque page) |
| `test_batch_metadata_save.py` | 1 (+1 docstring corrigée) | CBZ réécrit par un autre programme entre le chargement et l'enregistrement de l'import de métadonnées : pages relues au moment d'enregistrer, seul ComicInfo.xml remplacé, couverture lue au chargement jamais réécrite |
| `test_stale_async_results.py` (nouveau) | 34 | **Ouverture d'une archive** (`ArchiveLoader`) : fin, erreur, annulation, renommage d'extension ou question d'extension d'un chargement remplacé ou annulé jamais appliqués (document, fichier courant, fenêtre, annonce de fin) ; erreur puis annulation du même chargement : une seule fin ; fin livrée deux fois : installée une fois. **Ouverture d'un PDF** (`PdfLoader`) : mêmes cas ; Annuler traité pendant le `processEvents` qui précède le démarrage : worker jamais branché ni démarré, process PDF arrêté (C-3 de l'Audit 4). **Vérification des mises à jour ComicVine** : réponse ou erreur après un changement de document : aucune fenêtre, bouton rendu, worker libéré ; bouton détruit entre-temps : sans exception ; « Tout mettre à jour » après un changement de document : rien d'écrit ; pendant une opération : écrit à sa fin. **Aperçu de la Bibliothèque** : couverture d'une sélection précédente jamais affichée à la place de la courante, ni de « aperçu indisponible », ni après un changement de base. **Ajout d'une archive** (`import_and_merge_archive`) : résultat ou erreur en file d'attente au clic sur Annuler, fin après la fermeture du fichier, document remplacé : rien d'ajouté ; pendant une opération : ajouté à sa fin, abandonné si le document change avant. **Images déposées puis archive ouverte** (`PanelWidget._start_replacing_load`) : chargement d'images arrêté, texte retiré, résultat tardif sans effet, images reprises dans l'archive une fois chargée, abandonnées si elle est fermée ; second dépôt : la fin du premier est ignorée. Chaque groupe a un témoin (le résultat courant est bien appliqué) |
| `test_batch_loops.py` (suite) | 7 | Source modifiée par un autre programme (C-2) : CBR ou CB7 réécrit entre deux pages, CBT réécrit sur place, PDF réécrit pendant le rendu de ses pages, image réécrite après sa lecture (un CBZ par image, et tout dans un seul CBZ : seules les autres images sont supprimées) → aucun CBZ, ou CBZ gardé sans suppression de la source, source intacte, rien à la Corbeille, échec consigné ; PDF : le process n'est pas relancé (pas une panne du moteur). Source modifiée juste après la relecture du CBZ : CBZ complet gardé, source gardée |
| `test_converted_cbz.py` | 7 | `delete_source` avec signature : source inchangée → Corbeille ; réécrite ou retirée après la lecture → jamais supprimée, `SourceChangedError` ; erreur attendue (absente du journal des erreurs). Garde-fou AST : chaque conversion appelle `delete_source` avec `source_signature=` (au moins 7 appels), avec son propre test de détection |
| `test_batch_metadata_save.py` (suite) | 1 | Import de métadonnées d'un CBT réécrit par un autre programme pendant sa conversion : aucun CBZ, CBT gardé |
| `test_stale_async_results.py` (suite) | 6 | **Fusion d'un PDF** (`import_and_merge_pdf`) : pages ajoutées au comic ; résultat en file d'attente au clic sur Annuler, après la fermeture du fichier, ou pour un document remplacé : rien d'ajouté ; pendant une opération : ajouté à sa fin ; fichier fermé pendant le `processEvents` qui précède le démarrage : process jamais lancé (C-3) |
| `test_library_deferred_db_actions.py` | 4 | Les vraies suites `_on_delete_accepted` et `_on_rename_accepted`, sur de vraies bases : confirmation demandée pour la base A, base B ouverte avant la réponse → aucune base supprimée ni renommée, B reste ouverte ; témoins pour la base ouverte. Avant, seule `_same_db` était testée, pas son emploi par ces suites |

**Capacité à détecter une régression** (mutation raisonnée, non exécutée) : retirer `if not self._from_current_worker(): return` d'un slot d'`ArchiveLoader`, le contrôle `_current()` d'un slot de `PdfLoader`, le contrôle de génération de `show_comicvine_update_check` ou de `_on_update_clicked`, celui de `self.sender()` dans `_on_preview_ready`, `cancelled_flag` ou la génération dans `import_and_merge_archive`, `_same_db` dans les deux suites de la Bibliothèque, ou `_IncompleteCbz` dans les lots, fait échouer au moins un test (état du document, fichiers sur le disque, fenêtres ouvertes ou annonce de fin vérifiés, jamais la seule absence d'exception). Pour la question d'extension d'`ArchiveLoader`, la fenêtre est remplacée par `None` : l'ouvrir lèverait une exception.

## Défauts de production découverts

### C-1 · Import de métadonnées en lot : la couverture lue au chargement remplaçait celle du fichier

- **Priorité** : P0 (modification faite ailleurs annulée sans avertissement), gravité faible · **Certitude** : Confirmed (code ; révélé en écrivant le test) · **Statut** : Corrigé.
- **Code** : `batch_metadata_dialog_qt.py` → `_BatchMetadataOrchestrator._save_state_for_file` (branche CBZ), `_load_state_for_file`.
- **Constat** : le state d'un CBZ contient sa couverture, lue au chargement pour l'afficher dans la fenêtre ComicVine (aucun code ne la modifie : seul ComicInfo.xml l'est). À l'enregistrement, parfois plusieurs minutes plus tard, `_write_non_manifest` écrivait toutes les entrées du state, couverture comprise, et la recopie de l'archive sautait le membre de même nom. Si un autre programme avait réécrit le CBZ entre-temps (les panneaux et les lots en sont empêchés par `batch_claims`), l'ancienne couverture remplaçait la nouvelle, et une couverture retirée revenait.
- **Correction** : la branche CBZ n'écrit depuis le state que ComicInfo.xml (`_write_xml_only`, comme les autres branches) ; toutes les autres entrées sont recopiées depuis l'archive relue. Les branches de conversion (CBR, CBT, CB7, PDF) n'étaient pas concernées.
- **Tests** : `test_cbz_rewritten_between_loading_and_saving_keeps_its_new_pages` ; `test_cbz_homonym_members_are_both_kept` inchangé dans son attendu (les deux homonymes recopiés), docstring corrigée. Skill `batch-metadata-import` corrigé (il décrivait la couverture comme « potentiellement modifiée par l'utilisateur »). Une phrase ajoutée à la puce « Batch metadata import » du CHANGELOG.

### C-2 · Lots et import de métadonnées : une source modifiée par un autre programme pendant sa conversion était supprimée

- **Priorité** : P0 (perte de la nouvelle version d'un fichier), très faible probabilité · **Certitude** : Confirmed (code ; scénario reproduit par les tests) · **Statut** : Corrigé.
- **Code** : `batch_dialogs_qt.py` (lots CBR, CB7, CBT, PDF, un CBZ par image, tout dans un seul CBZ), `batch_metadata_dialog_qt.py` → `_save_state_for_file` (branches de conversion), `converted_cbz.py` → `delete_source`.
- **Constat** : les pages d'un CBR ou d'un CB7 sont lues une à une, l'archive étant rouverte à chaque page. Si un autre programme la remplaçait pendant la conversion, le CBZ mélangeait les pages des deux versions, se relisait correctement, puis la nouvelle version était supprimée (Corbeille par défaut). Même suppression d'une version plus récente pour les autres sources, réécrites entre leur lecture et la suppression. Contrairement à ce qu'indiquait la première version de cette section, un CBT n'est pas protégé par son ouverture : Python l'ouvre en partageant l'accès en écriture.
- **Correction** : signature de la source (`utils.file_signature` : date de modification et taille) relevée avant sa lecture ; comparée dans le bloc d'écriture, avant que le CBZ prenne son nom (`converted_cbz.check_source_unchanged` : CBZ incomplet jeté, aucun CBZ), puis par `delete_source(…, source_signature=…)` juste avant la suppression (CBZ complet gardé, source gardée). `SourceChangedError` est une erreur attendue (`expected_error = True`, absente du journal des erreurs) ; son texte, `messages.errors.batch_source_changed`, traduit dans les 46 locales, s'affiche dans le journal du lot. Lot PDF : l'erreur ne fait pas relancer le process PDF.
- **Limite** : une réécriture qui garde la même taille et la même date de modification à la nanoseconde n'est pas vue.
- **Tests** : voir le tableau (`test_batch_loops.py`, `test_converted_cbz.py` dont le garde-fou AST, `test_batch_metadata_save.py`). Une modification est simulée par `os.utime` (Windows refuse l'écriture d'un fichier ouvert par le test, pas le changement de date). Puce ajoutée au CHANGELOG ; skill `batch-processing` mis à jour.

### C-3 · Fusion d'un PDF : un fichier fermé pendant le démarrage de la fusion recevait quand même ses pages

- **Priorité** : P1 (pages ajoutées à un autre document), faible probabilité · **Certitude** : Confirmed (code ; révélé en écrivant le test) · **Statut** : Corrigé.
- **Code** : `pdf_loading_qt.py` → `import_and_merge_pdf`.
- **Constat** : la génération du document (`state.doc_generation`) était relevée après le `QApplication.processEvents()` qui affiche l'indicateur de progression, et l'annulation à la fermeture n'était inscrite qu'ensuite. Une fermeture du fichier traitée pendant ce `processEvents` passait donc inaperçue : la fusion démarrait et ses pages allaient au document ouvert ensuite dans le panneau.
- **Correction** : génération relevée avant le `processEvents` ; si elle a changé après, l'indicateur est retiré et la fusion n'est pas lancée.
- **Tests** : `test_pdf_merge_not_started_when_the_file_is_closed_while_events_are_processed`, et les cinq autres tests de la fusion d'un PDF. Skill `pdf-loading` mis à jour. Puce ajoutée au CHANGELOG.

## Déjà suffisamment couvert (aucun test ajouté)

- Une annulation inscrite qui échoue n'empêche pas les autres à la fermeture du fichier (`test_operation_lifecycle.py::test_failing_cancel_does_not_prevent_the_others`).
- Un ajout différé en échec n'empêche pas les suivants (`test_operation_running.py::test_failed_addition_does_not_drop_the_next_ones`, Audit 4, P2-6).
- Arrêt à la sortie de l'application (`aboutToQuit`) : Qt appelle chaque slot séparément, l'échec de l'un n'empêche pas les suivants.
- Fins de la rotation, du miroir, du redimensionnement, du redressage automatique, de la jointure animée, de la conversion de format (`test_operation_lifecycle.py`, `test_format_conversion_flow.py`) ; chaîne de validation (`test_save_validation_chain.py`) ; enregistrement fermé ou remplacé pendant l'écriture (`test_panel_save_write.py`) — dont le nombre écrit contre attendu de l'Audit 7, P2-2, couvert indirectement.
- Relecture avant suppression de l'original depuis un panneau ou la Bibliothèque : `converted_cbz.reread_then_delete_source` (`test_converted_cbz.py`) et règle 4 de `test_check_atomic_file_writes.py`.
- Import de métadonnées : relecture du temporaire avant le nommage, fichier écrit entre-temps sous ce nom jamais supprimé (`test_batch_metadata_save.py`, Audit 10, C-4).

## Scénarios encore non couverts

| Scénario | Risque | Raison |
|---|---|---|
| Source réécrite sans changer ni sa taille ni sa date de modification (C-2) | P0, quasi nulle | La signature ne compare que ces deux valeurs ; un hachage complet relirait chaque source une fois de plus |
| Fins de l'import web et de la numérisation | P1, faible | Fermetures imbriquées avec fenêtres Qt ; contrôle de génération et `run_when_idle` présents, imposés par `test_check_operation_close.py` (présence de la comparaison, pas sa place) |
| Workers gardés par une fenêtre et parqués à sa fermeture, suites appelées après la fermeture (Audit 8) | P3 | Demande Qt (fenêtres vivantes, mémoire) ; validés dans l'application à l'Audit 8 |
| Bibliothèque : bases récentes à la création, bouton d'export après le premier scan (Audit 11, C-1, C-2) | P2, faible | Méthodes de fenêtre étroitement liées aux widgets ; validés dans l'application. Aucun test ajouté, en accord avec l'utilisateur |
| Lancement de MosaicView depuis un dossier qui contient un faux `explorer.exe` (Audit 11, P2-1) | P2 | Seul le mécanisme est testé (`test_windows_programs.py` : chemins complets, indépendants du dossier courant, garde-fou AST des lancements par nom nu, `7z.exe` cherché à côté du code). Un test de bout en bout lancerait le vrai Explorateur ; **ce n'est pas une validation du scénario** |
## Vérifications manuelles restant nécessaires

1. Lancer `MosaicView.py` (et l'exe) depuis un dossier contenant une copie renommée `explorer.exe` d'un programme sans danger, puis « Ouvrir le dossier des fichiers temporaires » et « Ouvrir dans l'Explorateur » de la Bibliothèque : le vrai Explorateur doit s'ouvrir.
2. Import de métadonnées en lot sur un CBZ : pendant que la fenêtre ComicVine est ouverte, remplacer sa première page avec un autre programme, puis valider : la nouvelle page doit rester.
3. Lot CBR → CBZ sur une grosse archive : pendant sa conversion, la remplacer par une autre archive du même nom. L'original (la nouvelle archive) doit rester, aucun CBZ ne doit être créé, et le journal du lot doit afficher le message « modifié par un autre programme pendant sa conversion », dans la langue de l'application.
4. Les courses de Qt (résultat livré après Annuler) restent non reproductibles à la main ; les tests en couvrent la logique, pas le comportement exact de la boucle d'événements.

`UnRAR.exe` absent de l'installation n'est pas retenu comme risque : il est toujours inclus dans la compilation (décision de l'utilisateur).

## Commandes exécutées et résultats

Toutes par l'utilisateur, `run_tests.py` (suite complète, aucun test sauté permis) :

1. Après les tests P0 et P1 : 1520 passés, 4 en échec — `test_stale_async_results.py`, vérification des mises à jour ComicVine : `TypeError` dans le faux signal du test, qui passait au slot `_cleanup()` l'argument de `finished(dict)`, alors qu'un signal PySide ne passe que les arguments qu'un slot attend. Défaut du test, pas de l'application : faux signal propre à ces tests (`_TruncatingSignal`), `tests/fakes.py` inchangé.
2. Après correction : **1524 passés**.
3. Après l'ajout d'une archive et les images déposées : **1534 passés** (147 s).
4. Après la protection contre une source modifiée (C-2), la fusion d'un PDF (C-3) et les traductions : **1555 passés** (156 s).

Traductions de `messages.errors.batch_source_changed` vérifiées clé par clé dans toutes les langues (skill `verify-translation`) : 7 écarts de vocabulaire corrigés (bulgare, tchèque, slovaque, hongrois, ukrainien : mot des boutons de conversion par lot ; irlandais : « programme » ; sindarin : mot de la conversion), variantes pIqaD et tengwar régénérées, 46 fichiers JSON valides.

Aucun échec intermittent observé sur ces quatre passages ; aucun test ne dépend d'une attente, du réseau ou du hasard.

## Autres fichiers modifiés

`CLAUDE.md` et `RELEASE.txt` (nombre de tests : 1555), `run_tests.py` (résumé de ce que vérifie la suite), `CHANGELOG.md` (C-1, C-2, C-3), `locales/*.json` (C-2), skill `batch-metadata-import` (C-1). À la demande de l'utilisateur, les nouveaux tests sont cités dans les skills des systèmes concernés : `archive-image-loading` (chargement et ajout d'archive, images déposées puis archive ouverte), `pdf-loading`, `comicvine-metadata-fetch` (vérification des mises à jour, piège du faux signal), `library` (aperçu, confirmations sur la base), `batch-processing` (source supprimée pendant un lot, protection contre une source modifiée).

---

# Audit 12 — Fuzzing ciblé : noms, fichiers malformés, PDF, ComicInfo.xml, enchaînements (version 1.10.0)

- **Période** : octobre 2026 (dépôt au commit `2ec230b` au départ, version 1.10.0 non publiée), en trois étapes validées une à une par l'utilisateur.
- **Objet** : compléter les audits précédents (notamment l'Audit 6, fichiers malformés, et l'Audit 11, sécurité) par du fuzzing : envoyer en grand nombre des entrées abîmées ou piégées aux fonctions qui lisent, transforment, convertissent et écrivent les fichiers de l'utilisateur, pour trouver plantages, blocages, problèmes de mémoire, comportements incohérents et données perdues ou altérées ; corriger les problèmes confirmés, avec un test de régression qui échoue avant la correction et passe après. Priorités : P0 intégrité des données, sortie du dossier de destination ; P1 sécurité et robustesse ; P2 comportement incorrect ; P3 ressources et cas limites.
- **Méthode** :
  - **Générateurs écrits pour le projet**, sans dépendance ajoutée (Hypothesis n'est pas installé) ni corpus externe : assemblages de fragments piégés pour les noms ; pour les fichiers, graines de synthèse (images de chaque format et mode, CBZ, EPUB, CBT nu, gzip et bzip2, CB7 créés par le 7z.exe embarqué, RAR 4 « stockés » écrits octet par octet, PDF créés par PyMuPDF, ComicInfo.xml générés), puis mutations aveugles (bits inversés, valeurs limites dans des champs de 2 ou 4 octets, coupes, insertions, duplications) et mutations des champs d'en-tête ZIP (méthode, drapeaux de chiffrement et d'UTF-8, CRC, tailles, positions). Graine aléatoire affichée à chaque campagne ; chaque entrée est numérotée et reproductible.
  - **Vrais lecteurs, sans Qt** : fonctions des modules qui importent Qt extraites par `tests/ast_loader.py` (lecteurs d'`archive_loader.py`, moteur PDF `_pdf_persistent_process` et `read_pdf_message` de `pdf_loading_qt.py`, boucles et noms des lots de `batch_dialogs_qt.py`), `entries.py`, `image_ops.py`, `comic_info.py`, `converted_cbz.py` importés pour de vrai avec un `utils.py` de remplacement fait de ses vraies fonctions extraites. Mêmes réglages de Pillow qu'au démarrage (limite de pixels, formats restreints). Le moteur PDF tourne dans un process séparé, comme dans l'application.
  - **Oracle** : invariants vérifiés entrée par entrée (aucune exception ne sort d'une fonction qui doit tout rattraper, taille lue jamais supérieure à la taille annoncée, page jamais omise en silence, fichier écrit relu à l'identique, réécriture d'un ComicInfo.xml relisible et fidèle) ; pour l'export, le vrai disque NTFS (fichiers réellement créés dans un dossier temporaire) ; erreurs que `error_log.is_expected_error` classerait « inattendues » comptées à part (elles iraient dans le journal des erreurs de l'utilisateur).
  - **Protection de l'ordinateur** : chaque cible de fichiers dans un process de travail placé dans un objet job de Windows (limite du total du process et de ses 7z.exe, UnRAR.exe et process PDF réunis — `JOB_OBJECT_LIMIT_JOB_MEMORY`, non une limite par process qui laisserait 1 Go à chacun —, fixée à 1 Go au-dessus de leur départ, mesuré une fois le process prêt et, pour la cible pdf, ses deux process PDF démarrés, qui occupent à eux seuls environ 600 Mo ; tués avec lui) ; blocage au-delà de 20 s (50 s pour une entrée PDF), plantage natif et pic de l'ensemble (`PeakJobMemoryUsed`) de plus de 600 Mo au-dessus du départ détectés, entrée en cause gardée, campagne reprise à l'entrée suivante ; bombes de décompression bornées à 1,5 Go ; tout dans des dossiers temporaires, `APPDATA` redirigé ; aucun fichier de l'utilisateur lu ou écrit.
  - Aucun test de la suite lancé par Claude (règle de `CLAUDE.md`) : chaque attendu vérifié hors suite, sans Qt, sur le code corrigé puis sur une copie de `HEAD` (`git archive`), où chaque test de régression échoue ; suite passée par l'utilisateur à chaque étape. Aucune couverture mesurée n'est annoncée.

## Résultat

| Niveau | Constats confirmés | Corrigés | Non corrigés |
|---|---|---|---|
| P0 | 2 (F-10, R-5 : ComicInfo.xml réécrit illisible) | 2 | — |
| P1 | 4 (F-1, F-5, F-6, F-7) | 4 | — |
| P2 | 3 (F-2, F-3, F-8) | 3 | — |
| P3 | 9 (F-4, F-9, F-11, R-1 à R-4, Q-1, Q-2) | 7 | 2, par décision de l'utilisateur (Q-1, Q-2), corrigés ensuite en 1.10.3 |

Aucun plantage natif, aucun blocage, aucun processus externe laissé en vie, aucune page perdue en silence sur l'ensemble des campagnes. Suite : 1555 tests au début, puis 1569, 1587, 1588, 1597 et **1602** à la fin, tous passés (les nombres comptent les cas d'un test paramétré).

## Campagnes

| Étape | Cibles | Durée cumulée | Entrées | Limites |
|---|---|---|---|---|
| 1 — noms et chemins | `contained_member_name`, `safe_join`, `_flat_names` + `_unique_flat_name`, export réel sur NTFS (`windows_safe_relpath` + `unique_names` + `safe_join`), `cbz_members`, `zip_member_name`, `tar_entry_name` (noms et octets TAR quelconques), `log_text`, `name_for_real_format`, `name_incoming_comic_infos` | ~3 min 45 (2 passages de 105 et 120 s) | ~3,6 millions | noms seuls, pas de fichiers |
| 2 — fichiers malformés | images (create_entry, affichage, réenregistrement) ; CBZ et EPUB (détection, liste, ordre EPUB, lecture des pages) ; CBT ; CB7 (7z.exe) ; CBR (RAR 4 stockés) ; bombes de décompression | ~16 min | ~115 000 | RAR : pas d'outil pour créer des archives compressées ou RAR 5 ; CB7 : 3 niveaux de compression |
| 3 — PDF, ComicInfo.xml, enchaînements | moteur PDF réel (rendu, images brutes, fusion, lot, préouverture) et `PdfProbe` ; lecture et réécriture de ComicInfo.xml ; ouverture → enregistrement (`cbz_members`, `converted_cbz.write_cbz` avec relecture) → réouverture | ~22 min, mesures de mémoire comprises | ~3 400 PDF, ~170 000 ComicInfo.xml, ~4 100 enchaînements | PDF générés par PyMuPDF (texte, images JPEG/PNG, rotations, chiffrement propriétaire) |

Le budget initial de 30 minutes a été prolongé par l'utilisateur à l'étape 3 (environ 42 minutes en tout). Les deux outils de campagne restent dans le projet (`fuzz/fuzz_names.py`, `fuzz/fuzz_files.py`, graine aléatoire, durée réglable ; aucun fichier laissé sans constat, sinon rapport et entrées en cause dans `fuzz/resultats/`, hors Git et vidé à chaque campagne), hors de la suite de tests ; une version courte de chaque contrôle, à graine fixe, fait partie de la suite (`tests/test_fuzz_names.py`, `tests/test_fuzz_files.py`).

## Constats

### F-1 · Lettre de lecteur laissée en tête d'un nom de membre du CBZ produit par l'import de métadonnées en lot

- **Priorité** : P1 · **Certitude** : Confirmed (fuzzing, `HEAD` en échec) · **Statut** : Corrigé.
- **Code** : `archive_names.py` → `contained_member_name`.
- **Constat** : `C:C:/x.jpg`, `/C:/D:/x.jpg` ou `/c:` donnaient `C:/x.jpg` : un chemin absolu écrit dans le CBZ, qu'un autre lecteur de BD extrairait hors du dossier de la BD. Le résultat changeait aussi d'un second passage à l'autre.
- **Correction** : lettre de lecteur retirée tant que le premier segment restant en commence par une.

### F-2 · CBT aux noms qui ne sont pas en UTF-8 : ni enregistrable en CBZ ni convertible

- **Priorité** : P2 (aucune perte : erreur signalée, original gardé) · **Certitude** : Confirmed (vrai lot sur un CBT latin-1, vérifié par l'utilisateur dans l'application) · **Statut** : Corrigé.
- **Code** : `archive_names.py` → `tar_entry_name` ; `batch_metadata_dialog_qt.py` → `_save_state_for_file` (branche CBT).
- **Constat** : `tarfile` lit ces noms en UTF-8 avec `surrogateescape` ; les demi-caractères obtenus (`\udcXX`) s'affichaient abîmés et `zipfile` refusait de les écrire.
- **Correction** : octets d'origine relus en cp1252, ou en latin-1 à défaut ; la branche CBT de l'import de métadonnées passe aussi par `tar_entry_name`.

### F-3 · Membres nommés « .. », « . » ou sans nom dans les CBZ des lots CBR, CB7, CBT

- **Priorité** : P2/P3 · **Certitude** : Confirmed · **Statut** : Corrigé.
- **Code** : `batch_dialogs_qt.py` → `_flat_names`, `_unique_flat_name`.
- **Constat** : un membre `x/..` devenait une entrée ZIP `..` ; `C:` une entrée sans nom (`os.path.basename` lit « C: » comme un lecteur).
- **Correction** : segments vides, `.` et `..` retirés, `_` à la place d'un nom vide.

### F-4 · Préfixe « /./ » d'un nom TAR retiré à moitié

- **Priorité** : P3 · **Certitude** : Confirmed · **Statut** : Corrigé (`tar_entry_name` : préfixes retirés dans n'importe quel ordre).

### F-5 · Bombe de décompression dans le membre « mimetype » d'un ZIP

- **Priorité** : P1 · **Certitude** : Confirmed (bombe réelle de 1,5 Mo lue sous limite de mémoire) · **Statut** : Corrigé.
- **Code** : `archive_type_detector.py` → `detect_archive_type`, appelée à chaque ouverture et pour chaque fichier d'un lot.
- **Constat** : `zf.read('mimetype')`, sans contrôle de taille et par nom : un CBZ de 1,5 Mo a fait monter le process à 839 Mo avant la limite (environ 3 Go sans elle), sans plafond avec ZIP64 ; la `MemoryError` était rattrapée en silence.
- **Correction** : quelques octets lus, par le `ZipInfo` du premier membre de ce nom.

### F-6 · Même bombe dans les documents d'un EPUB

- **Priorité** : P1 · **Certitude** : Confirmed (même bombe) · **Statut** : Corrigé.
- **Code** : `archive_names.py` → `epub_reading_order` (`container.xml`, OPF, documents de la « spine »).
- **Correction** : contrôle de `MAX_MEMBER_SIZE` avant lecture ; refusé, l'ordre des noms prend le relais.

### F-7 · Lectures sans limite de taille dans la Bibliothèque

- **Priorité** : P1/P2 · **Certitude** : Confirmed par lecture du code (inventaire de toutes les lectures de membres ; la Bibliothèque importe Qt et n'a pas été soumise au fuzzing) · **Statut** : Corrigé.
- **Code** : `library_window.py` → `_PreviewWorker.run` (couverture EPUB : `container.xml`, OPF), `LibraryWindow._rewrite_comicinfo_in_cbz` (recopie des autres membres).
- **Correction** : `archive_loader._check_member_size` avant chaque lecture. Test : `test_library_file_writes.py` (`test_member_too_large_keeps_the_original`, fixture complétée de la vraie fonction de taille). La couverture EPUB n'a pas de test.

### F-8 · Résolution NaN ou infinie : page affichée, toute retouche en échec

- **Priorité** : P2 · **Certitude** : Confirmed · **Statut** : Corrigé (`entries.py` → `image_dpi` : valeur non finie = absence de résolution ; `round` levait `ValueError` dans `page_dpi`).

### F-9 · Archive abîmée écrite dans le journal des erreurs

- **Priorité** : P3 · **Certitude** : Confirmed · **Statut** : Corrigé.
- **Code** : `error_log.py` → `is_expected_error`.
- **Constat** : zipfile signale aussi des données abîmées par des exceptions de Python (`zlib.error`, `LZMAError`, `NotImplementedError`, `RuntimeError` « chiffré », `UnicodeDecodeError` d'un nom d'en-tête), classées « inattendues ».
- **Correction** : `_raised_by_reader_library` — exception levée dans le code d'une bibliothèque de lecture (dernier niveau Python de sa pile), sauf `TypeError`, `AttributeError`, `NameError`, `KeyError` (appel incorrect du programme).

### F-10 · ComicInfo.xml réécrit illisible

- **Priorité** : P0 (perte de toutes les métadonnées de la BD pour MosaicView et les autres lecteurs ; annoncé P1 dans le rapport de l'étape 3, reclassé selon les conventions de ce fichier) · **Certitude** : Confirmed (cas isolés puis fuzzing, `HEAD` en échec) · **Statut** : Corrigé.
- **Code** : `comic_info.py` → `_serialize_comic_xml` (éditeur, import ComicVine, synchronisation de `<Pages>` et du nombre de pages).
- **Constat** : la balise `<ComicInfo …>` d'origine était recopiée par l'expression `<ComicInfo[^>]*>` puis décodée en UTF-8 : un ComicInfo.xml vide (`<ComicInfo/>`, que certains outils créent), un `>` dans un attribut ou un `<ComicInfo` dans un commentaire placé avant donnaient un fichier illisible ; un attribut latin-1 faisait échouer la réécriture.
- **Correction** : `_comic_info_open_tag` relit la balise par `expat` et la réécrit attribut par attribut ; balises `xmlns` usuelles reproduites à l'identique.

### F-11 · CBT compressé abîmé écrit dans le journal des erreurs

- **Priorité** : P3 · **Certitude** : Confirmed (enchaînements) · **Statut** : Corrigé (`gzip`, `bz2`, `lzma`, `_compression` ajoutés à `_EXPECTED_MODULES` : la décompression d'un CBT est faite par eux pour tarfile).

### Risques résiduels traités à la demande de l'utilisateur

- **R-1 · GIF plus grand que son format** (P3, Corrigé) : 97 octets annonçant 65 559 pixels de large (Pillow compose la taille à partir de la position de l'image incluse) ; affiché, il ne pouvait plus être retouché. `entries.create_entry` en fait une page illisible avant tout décodage (`image_ops.FORMAT_MAX_SIZE["GIF"]`). Règle limitée au GIF, dont c'est le maximum absolu.
- **R-2 · Moteur PDF qui grossit pendant un long lot** (P3, Corrigé) : environ 0,1 Mo par PDF (400 PDF sains : 203 → 248 Mo), sans limite sur un lot de milliers de fichiers ; la même boucle dans un seul process ne grossit pas (1 200 PDF : 204 → 206 Mo) : la croissance tient à l'échange entre process, cause exacte non isolée. `batch_dialogs_qt.py` → `_run_pdf_conversion` remplace le moteur entre deux fichiers tous les `_PDF_FILES_PER_ENGINE` (200) PDF.
- **R-3 · Réécriture de ComicInfo.xml qui change le fichier à chaque enregistrement** (P3, Corrigé) : une balise qui mêle texte et sous-balises recevait de nouveaux blancs (écrite désormais à l'identique sur une ligne, `_inline_xml`) ; un retour chariot était relu comme un saut de ligne (écrit `&#13;`). Toute réécriture d'un fichier déjà réécrit donne les mêmes octets (61 300 documents, aucun écart).
- **R-4 · Noms qu'UTF-8 ne peut pas porter** (P3, Corrigé) : `expat` accepte dans un fichier UTF-16 ou ISO-8859-1 des noms (« µ… ») qu'il refuse en UTF-8. Seuls cette balise ou cet attribut étranger sont omis (`_writable_name`) ; la solution d'abord proposée (garder l'ancien fichier) aurait fait perdre la modification de l'utilisateur dans l'éditeur et l'import ComicVine.
- **R-5 · Caractère de contrôle dans un texte** (P0 par son effet, Corrigé ; trouvé en écrivant le dernier filet de R-4) : un `\x0b` d'une description ComicVine ou d'un collage rendait le ComicInfo.xml illisible. Les caractères que XML ne peut pas contenir sont retirés ; en dernier filet, le XML produit est relu avant d'être rendu, et une erreur est levée plutôt que d'écrire un fichier illisible.

### Non corrigés, par décision de l'utilisateur

- **Q-1 · Image minuscule qui annonce une taille énorme** (P3) : un BMP ou un TIFF de 1 Ko annonçant jusqu'à 500 millions de pixels fait réserver 1,2 à 2 Go le temps du décodage, puis la page devient illisible ; aucun plantage. Conséquence directe de la limite de pixels du projet ; une parade (refuser un format non compressé bien plus petit que ses pixels) risquait de refuser de vraies images.
  - **Mise à jour (version 1.10.3) : corrigé, sur décision de l'utilisateur après une nouvelle étude.** Mesures (Pillow 13, une page par process neuf) : le BMP et le TIFF **non compressés** piégés ne se reproduisent plus (refusés avec 2 à 5 Mo : Pillow contrôle désormais la longueur du fichier avant de réserver la mémoire) ; restaient un **WebP** forgé de 450 octets (trouvé en 1.10.3 par la cible « chaîne » : 24 × 2 097 168 pixels annoncés, 827 Mo réservés, se présente comme animé) et un **TIFF compressé** de 162 octets (680 Mo). La crainte d'origine est confirmée pour une règle générale « fichier trop petit pour ses pixels » : une vraie page blanche A4 à 600 dpi en WebP sans perte pèse 1,4 Ko. Correction : `entries.check_announced_size`, appelée avant tout décodage (création d'une page, décodeurs communs, lots, couvertures de la Bibliothèque, remplacement d'une page) — WebP et GIF plus grands que leur format ne le permet refusés (l'encodeur WebP refuse au-delà de 16 383 pixels, fixe comme animé) ; PNG et TIFF dont la compression a un taux maximal connu refusés s'ils sont trop courts pour leur image, même à 1 bit par pixel et au taux maximal, marge ×2 (fichier forcément incomplet). Après : 3 et 4 Mo ; vraies grandes pages (scan A4 1200 dpi, double page 600 dpi, pages blanches WebP, PNG, TIFF) décodées à l'identique. Limite de pixels inchangée. Tests : `tests/test_announced_size.py`.
- **Q-2 · Compromis de `_raised_by_reader_library`** (P3) : une `ValueError` levée par zipfile à cause d'un mauvais appel du programme serait classée attendue (message à l'écran, mais pas de pile dans le journal). Une liste exacte des messages serait plus stricte mais fragile face aux versions de Python.
  - **Mise à jour (version 1.10.3) : corrigé, sur décision de l'utilisateur après une nouvelle étude, sans liste de messages.** Toutes les `ValueError` de zipfile (27) et de tarfile (18) de Python 3.11 ont été relues : chacune signale un mauvais appel (archive ou membre déjà fermé, mode d'ouverture, lecture et écriture mêlées, date antérieure à 1980 à l'écriture), aucune des données abîmées (qui lèvent `BadZipFile`, `ReadError`, `zlib.error`, `EOFError`…). `_raised_by_reader_library` classe donc imprévue toute `ValueError` levée dans ces deux modules (`_CALL_ERROR_MODULES`), sauf `UnicodeDecodeError` (nom mal codé dans l'archive, une donnée). Pillow, rarfile et les modules de décompression n'y sont pas : leurs `ValueError` peuvent venir des données. Tests : `tests/test_error_log_capture.py` (archive ZIP fermée puis lue, mode tarfile inexistant : imprévues ; nom UTF-8 invalide dans un ZIP, ZIP tronqué : attendues).

## Fausses pistes écartées

- Collisions de casse Unicode (`ſ`/`s`, `ς`/`σ`, `ı`/`i`, `µ`/`μ`) dans `unique_names` : NTFS ne les confond pas (vérifié par écriture réelle).
- `.. ` et `...` normalisés en `..` par Windows : jamais.
- Programmes 7z ou UnRAR « encore en vie » : délai de comptage de Windows ; aucun après 3 s d'attente.
- Page lue plus petite que sa taille annoncée : membre stocké dont seule la taille annoncée est fausse, CRC juste, octets complets.
- `name_for_real_format` avec une barre oblique inverse : un nom de page n'en contient jamais.
- Artefacts du harnais, corrigés dans les outils : fichier gardé qui n'était pas l'entrée en cause (copie faite après coup), pages refusées à l'affichage par la seule limite de 1 Go du harnais, différences d'une réécriture de ComicInfo.xml dues à une racine renommée par mutation ou au contenu de `<Pages>` (régénéré par MosaicView).

## Faits vérifiés et conclusions

- **Vérifié** : chaque constat corrigé a un test qui échoue sur la copie de `HEAD` et passe après correction (hors F-7 couverture EPUB, sans test, et R-2, dont le test exécute la vraie boucle du lot avec un moteur scripté) ; la suite complète (1602 tests) est passée chez l'utilisateur ; le CBT latin-1 de F-2 a été ouvert et enregistré par l'utilisateur dans l'application.
- **Conclusion, non démontrée** : l'absence de plantage natif et de blocage sur ces campagnes ne prouve pas leur absence ; les mutations aveugles explorent mal les structures compressées profondes (flux deflate, LZMA, objets PDF compressés).

## Zones non testées

- Tout ce qui demande Qt : fenêtres (Bibliothèque, éditeur ComicInfo, visionneuse, outils d'image), presse-papiers, glisser-déposer, enchaînements complets de l'application (seules leurs fonctions de lecture et d'écriture ont été exercées).
- RAR compressés et RAR 5 (aucun outil pour les créer), relecture par UnRAR en dehors du cas « somme de contrôle fausse » ; EPUB au-delà d'un modèle minimal ; PDF chiffrés par mot de passe utilisateur au-delà du refus, copie déverrouillée (`PdfProbe`, commande `unlock`).
- Réseau (ComicVine, import web), numérisation WIA, partages réseau, chemins de plus de 260 caractères, plusieurs instances simultanées.

## Tests ajoutés

| Fichier | Tests | Invariant |
|---|---|---|
| `test_fuzz_names.py` (nouveau) | 5 | Fuzzing à graine fixe des noms : dossier d'extraction jamais quitté, noms de lots écrivables et distincts, export réel sur NTFS sans écrasement, noms TAR quelconques écrivables dans un ZIP, journal d'une seule ligne |
| `test_untrusted_names.py`, `test_archive_member_reading.py`, `test_batch_unique_flat_name.py`, `test_batch_loops.py` | 9 | F-1 à F-4 ; vrai lot CBT latin-1 |
| `test_fuzz_files.py` (nouveau) | 20 | F-5, F-6, F-8, F-9, F-11, R-1 ; fuzzing à graine fixe des images, CBZ, CBT et de la réécriture de ComicInfo.xml (image annonçant plus de 4 millions de pixels écartée avant décodage) |
| `test_library_file_writes.py` | 1 | F-7 (réécriture de ComicInfo.xml de la Bibliothèque) |
| `test_comic_info.py` | 11 | F-10, R-3, R-4, R-5 |
| `test_batch_loops.py`, `test_error_reporting.py` | 1 (+1 espace de noms complété) | R-2 |

## Autres fichiers modifiés

`CHANGELOG.md` (puces CBT, sécurité, métadonnées, lot PDF ; puce « Tests » complétée par le fuzzing et les corrections invisibles à l'usage) ; `CLAUDE.md` (nombre de tests ; règle du CHANGELOG reformulée à la demande de l'utilisateur : les changements internes importants y sont décrits) ; `RELEASE.txt` (nombre de tests) ; outils `fuzz/fuzz_names.py` et `fuzz/fuzz_files.py` (nouveaux, à la racine) ; skills `archive-image-loading`, `batch-processing`, `batch-metadata-import`, `library`, `config-storage`, `comicinfo-metadata-editor`, `batch-pdf-convert`. Écart signalé : `archive-image-loading` et `CLAUDE.md` affirmaient que toute lecture de membre contrôlait sa taille ; le détecteur de type, l'ordre EPUB et deux lectures de la Bibliothèque faisaient exception (F-5 à F-7).

## Complément — fonctions qui reçoivent un texte externe

Les quatre fonctions de la table « Fuzzing utile » de l'Audit 6 qui n'avaient que des tests à cas fixés ont été ajoutées à `fuzz/fuzz_names.py` (12 cibles), avec leur version courte dans `tests/test_fuzz_names.py` (4 tests) :

| Cible | Invariant | Résultat |
|---|---|---|
| `tabs_qt._page_attr_int` | jamais d'exception, toujours un entier | tenu (`١٢` et `1_000` acceptés par `int()`, sans conséquence pour une valeur de tri) |
| `web_import_qt.extract_images_from_js_loops` | moins de 3 s par page, adresses http(s) distinctes, au plus `_MAX_EXTRACTED_URLS` | F-12 |
| `comicvine_scraper._strip_html` | aucune balise ni commentaire en sortie | F-13 |
| `open_with_default_app_qt.openable_temp_name` | extension de la liste blanche, à la lecture du nom et une fois écrit sur NTFS | tenu |

Les deux constats ont été trouvés par des cas faits à la main avant la campagne ; les générateurs les retrouvent sur `HEAD` (273 descriptions sur 1500 avec une balise en sortie ; durée de plus de 3 s dès la 23ᵉ page). Campagnes de 5 s par cible, deux graines : aucun échec après correction. Suite complète passée chez l'utilisateur après les corrections (1619 tests), import Web vérifié dans l'application.

### F-12 · Import Web : durée sans limite sur une page hostile

- **Priorité** : P1 · **Certitude** : Confirmed (mesures, `HEAD`) · **Statut** : Corrigé.
- **Code** : `web_import_qt.py` → `extract_images_from_js_loops`, `_find_matching_brace`.
- **Constat** : la limite d'adresses ne comptait que les adresses nouvelles. Une boucle qui affecte toujours la même adresse faisait tout le travail (50 expressions identiques × 5 000 tours : 4 s, croissance linéaire, multipliée par les 200 boucles admises) ; sans accolade fermante, le corps de chaque boucle allait jusqu'à la fin de la page (20 boucles sur 1 Mo : 4,8 s ; 200 boucles sur 20 Mo : un quart d'heure environ).
- **Correction** : corps lu sur `_MAX_JS_LOOP_BODY` caractères au plus ; budget de `_MAX_JS_EVALUATIONS` évaluations par page (chaque expression examinée et chaque tour). Les deux cas : moins d'une seconde.

### F-13 · Description ComicVine : balise recollée par son propre retrait

- **Priorité** : P1 · **Certitude** : Confirmed · **Statut** : Corrigé.
- **Code** : `comicvine_scraper.py` → `_strip_html`.
- **Constat** : `&lt;&lt;b&gt;img src=x&gt;` décodé en `<<b>img src=x>` ; le retrait unique de `<b>` laissait `<img src=x>` dans le Summary de ComicInfo.xml, rendu en HTML par d'autres lecteurs. Les commentaires écrits en entités ressortaient aussi.
- **Correction** : retrait répété (10 passes au plus, `_TAG_RE`, commentaires et `<?…?>` compris), puis suppression de toute suite de `<` qui ouvrirait encore une balise. Non traité, par choix : une balise sans `>` final.

### F-14 · Ouverture avec l'application par défaut d'un fichier au chemin très profond

- **Priorité** : P3 · **Certitude** : Confirmed (`RecursionError` dans le harnais, puis `HEAD` en échec) · **Statut** : Corrigé.
- **Code** : `open_with_default_app_qt.py` → `open_file_with_default_app`.
- **Constat** : les dossiers et le fichier temporaires étaient créés sans rattraper d'erreur, et l'appelant (`PanelWidget`, double-clic) non plus : un chemin trop long pour Windows (`OSError`) ou de milliers de dossiers (`RecursionError` d'`os.makedirs`) faisait échouer le double-clic sans message (erreur au journal seulement).
- **Correction** : création et écriture dans un `try` qui affiche `_warn_unsafe_path` (message existant, « emplacement non valide ») ; test `test_open_with_warns_when_the_path_cannot_be_written` (`tests/test_untrusted_names.py`).
- **Même cause, relevé ensuite** : `os.startfile` non rattrapé non plus — un type de la liste blanche sans application associée (erreur Windows 1155) faisait échouer le double-clic sans message. Corrigé : choix d'application de Windows (`openas`), comme l'Explorateur ; autre refus ou échec d'`openas` → `_warn_open_failed` (clé `messages.warnings.default_app_open_failed`, ajoutée aux 46 locales et vérifiée par `verify-translation`) ; deux tests dans `tests/test_untrusted_names.py`.

---

# Audit 13 — Invariants fonctionnels (version 1.10.1)

- **Période** : novembre 2026 (dépôt au commit `afde358` au départ, version 1.10.1 non publiée).
- **Objet** : recenser 49 fonctionnalités et vérifier leurs invariants : ce qui est affiché est ce qui est enregistré, une fenêtre non modale ne travaille pas sur un état périmé, une opération garde l'ordre, les attributs et le type des pages.
- **Méthode** : audit en lecture seule, par lecture du code, sans exécution : aucun défaut n'était reproduit à ce stade. Chaque constat a ensuite été expliqué à l'utilisateur, confirmé par lui dans l'application quand c'était possible, puis corrigé sur sa décision.
- **Rédaction** : cette section et la suivante ont été écrites après coup, à partir de l'historique des échanges, du changelog et des commits, et non au fil des corrections. Les noms de code ont été contrôlés sur le dépôt ; les priorités des fonctionnalités de l'Audit 14, qui n'en avaient pas toujours, ont été attribuées à la rédaction selon les conventions de ce fichier.

## Résultat

| Niveau | Constats | Traitement |
|---|---|---|
| P0 | F7 | Corrigé |
| P1 | F1 à F5 | Corrigés |
| P2 | F6, F8, F9 | Corrigés |
| P3 | F10, F11, F13, F14 | Corrigés |
| Ambiguïtés | A1, A2, A3 | Tranchées par l'utilisateur |
| Hypothèses | H1 à H5 | H1, H3, H4 confirmées et corrigées ; H2 non confirmée, test de protection ajouté ; H5 déjà corrigée par F6 |

Il n'y a pas de F12 : la numérotation saute de F11 à F13. Suite : 1713 tests au début, 1994 à la fin de cette étape, tous passés.

## Constats

| N° | Priorité | Défaut | Correction | Code |
|---|---|---|---|---|
| **F7** | P0 | L'import ComicVine remplaçait un ComicInfo.xml refusé par le parseur par un fichier ne contenant que les champs ComicVine ; en lot, écrit directement dans le CBZ, sans retour | L'utilisateur a refusé le blocage de la fonction : le fichier est lu en mode réparation, l'original gardé en annexe (`ComicInfo_0002.xml`), à l'ouverture comme en lot et dans la Bibliothèque | `comic_info.py` → `_comic_tree`, `repair_comic_info_on_open`, `replace_comic_info_bytes` |
| **F1** | P1 | Redimensionnement : dimensions figées à l'ouverture de la fenêtre ; une page tournée ou recadrée entre-temps était déformée | La fenêtre suit les pages tant qu'elle est ouverte, nouveau contrôle à la validation | `resize_dialog_qt.py` → `_refresh_from_pages`, `_pages_changed_since` |
| **F2** | P1 | Conversion de format : sélection figée, une page supprimée entre-temps revenait convertie | La fenêtre suit les pages | `conversion_dialogs_qt.py` → `_pages_in_document`, `_follow_pages`, `_refresh_from_pages` |
| **F3** | P1 | Conversion avec « Supprimer les originaux » sur une sélection non contiguë : ordre des pages changé | Chaque page convertie arrive juste après son original | `conversion_dialogs_qt.py` |
| **F4** | P1 | Conversion : attributs `<Page>` perdus (couverture, double page, signet) | Transmis à la page qui remplace l'original | `comic_info.py` → `transfer_page_attrs` |
| **F5** | P1 | Tri et renumérotation ne resynchronisaient pas `<Pages>` : attributs décalés à la réouverture | Resynchronisation immédiate, annulable, et ordre des noms écrit à l'enregistrement | `comic_info.py` → `sync_pages_in_xml_data` |
| **F6** | P2 | Ordre affiché différent de l'ordre enregistré, sans signal ; ajout d'une archive qui retriait tout le document | Question à l'enregistrement, ajouts placés à la fin sans retri | `file_operations_qt.py`, `import_merge_qt.py` |
| **F8** | P2 | Seuil, niveaux, suppression des couleurs, inversion et noir et blanc passaient une page grise en RVB | La page reste grise, 1 bit si aucun gris n'apparaît ; une palette passe en couleurs complètes | `image_processing_qt.py` → `apply_adjustments` |
| **F9** | P2 | Annuler un redimensionnement gardait les dimensions annulées en mémoire | Dimensions oubliées à la restauration | `resize_dialog_qt.py` |
| **F10** | P3 | Pages en palette ou 1 bit redimensionnées au plus proche voisin : traits fins coupés | Redimensionnement propre, type de page conservé | `resize_dialog_qt.py` |
| **F11** | P3 | Fenêtre des dimensions aberrantes : choix rangés par nom, partagés entre homonymes | Une réponse par page, questions limitées aux vrais écarts | `resize_dialog_qt.py` → `OutlierDialog` |
| **F13** | P3 | Corrections faites à l'enregistrement hors historique ; `PageCount` modifié même après annulation de la boîte d'enregistrement | Appliquées à l'écriture seulement, avec leur état d'historique | `file_operations_qt.py` |
| **F14** | P3 | Recadrage : message d'échec réduit au titre ; rectangle non validé retrouvé sur une autre page après une suppression | Vraie cause affichée ; rectangle rattaché à sa page | `image_viewer_qt.py` → `perform_crop` |
| **A1** | — | La scission garde l'original sans le dire | Question après la scission : garder ou supprimer | `split_dialog_qt.py` → `SplitOriginalDialog` |
| **A2** | — | Multiplicateur de page arrondi : page déformée au-delà de la saisie | Page proche ni d'une simple ni d'une double : soumise dans la fenêtre des pages aberrantes | `resize_dialog_qt.py` |
| **A3** | — | Un tri doit-il survivre à l'enregistrement sans renumérotation ? | Réglé par la question de F6 | `file_operations_qt.py` |
| **H1** | P2 | Repli latin-1 : apostrophes typographiques, euro et tirets perdus (ComicInfo.xml, NFO, import web) | Lecture en codage Windows | `comic_info.py`, `nfo_dialog_qt.py` |
| **H3** | P2 | Lots : deux sous-dossiers de noms proches pouvaient inverser l'ordre de lecture, source ensuite supprimée | Numéro en tête des noms dans ce seul cas | `batch_dialogs_qt.py` → `_flat_names` |
| **H4** | P2 | « Enregistrer la sélection » écrivait le `<Pages>` du comic entier ; ordre perdu sans signal | ComicInfo.xml limité aux pages écrites, question sur l'ordre | `file_operations_qt.py` |

## Constats ajoutés pendant les corrections

- Onglet Métadonnées : avec peu de champs et une liste de pages, les lignes s'étalaient sur toute la hauteur ; elles restent groupées en haut, avec un test de protection.
- Règle ajoutée à `CLAUDE.md` à cette étape, à la demande de l'utilisateur : ne pas écrire dans le changelog que des textes sont traduits dans toutes les langues.

---

# Audit 14 — Fonctionnalités non examinées (version 1.10.1)

- **Période** : novembre 2026, à la suite de l'Audit 13.
- **Objet** : les 16 fonctionnalités que l'Audit 13 n'avait pas examinées, dans l'ordre approuvé par l'utilisateur : (1) dessin, texte, clonage, flou et collage ; (2) transparence ; (3) rotation et miroir ; (4) redressage ; (5) copier, couper, coller ; (6) déplacement entre panneaux ; (7) aplatissement ; (8) doublons ; (9) Bibliothèque, édition et conversion ; (10) recompression en lot ; (11) chargement PDF ; (12) GIF animé ; (13) créateur d'icône ; (14) export vers un dossier et vignettes ; (15) éditeur NFO ; (16) ajout d'un PDF à un comic ouvert.
- **Méthode** : pour chacune, audit en lecture seule (lecture du code, essais sans Qt sur des fichiers générés), puis explication constat par constat, confirmation par l'utilisateur et correction sur sa décision. Aucun test de la suite lancé par Claude.
- **Rédaction** : voir l'Audit 13. Les numéros sont ceux des échanges, préfixés par la fonctionnalité (`N3-R1`), car D1 ou R1 y désignent plusieurs constats. Le chargement PDF a sa propre section ci-dessous. Les fonctionnalités 11 à 16 ont chacune leur section, à la suite de celle-ci.

## Résultat

| Fonctionnalité | Constats retenus | Total de la suite à la fin |
|---|---|---|
| 1 — Dessin, texte, clonage, flou, collage | 14 | 2120 |
| 2 — Transparence | 2 | 2139 |
| 3 — Rotation et miroir | 3 | 2155 |
| 4 — Redressage | 5, plus le refus au recadrage | 2169 |
| Viewer et mosaïque (points ouverts de 3 et 4) | 4, plus la visionneuse unique | 2243 |
| 5 — Copier, couper, coller | 4 | 2272 |
| 6 — Déplacement entre panneaux | 2 (2 retirés) | 2279 |
| 7 — Aplatissement | 1 | 2283 |
| 8 — Doublons | 3 | non relevé (entre 2283 et 2336) |
| 9 — Bibliothèque | 7 | 2336 |
| 10 — Recompression en lot | 5 (1 retiré) | 2356 |
| 11 — Chargement PDF (section à part) | 11 | 2405 |
| 12 — GIF animé (section à part) | 19, puis G13 trouvé par le fuzzing | 2492, puis 2687 après les corrections de la 1.10.3 |
| 13 — Créateur d'icône (section à part) | 11 | 2520 |
| 14 — Export vers un dossier et vignettes (section à part) | 5 | 2529 |
| 15 — Éditeur NFO (section à part) | 5 | 2539 |
| 16 — Ajout d'un PDF à un comic ouvert (section à part) | 5 (1 retiré) | 2578 |

## Fonctionnalité 1 — Dessin, texte, clonage, flou, collage

| N° | Priorité | Défaut | Correction |
|---|---|---|---|
| **N1-D1** | P0 | Clonage, flou : changer de page pendant un coup de pinceau écrasait l'autre page par la copie de la première | Page, mode de lecture, Annuler, Refaire et Coller figés tant que le bouton est tenu ; zoom libre ; trait non enregistrable abandonné avec un message |
| **N1-D2** | P0 | Collage : Ctrl+V ou un dépôt contournait le grisage ; une image animée ou un TIFF multipage perdait ses autres images | Refusés sur ces pages (`_paste_image_refused_on_current_page`) |
| **N1-D3** | P1 | La touche D passait en double page avec un outil actif : dessin sur la mauvaise page ou perdu | Touche sans effet et menu grisé tant qu'un outil est sélectionné |
| **N1-D4** | P1 | Outil déjà sélectionné utilisable pendant une opération de fond : son annulation ne restaurait plus le comic | Clics, Valider, curseurs, Annuler, Refaire et Coller sans effet pendant l'opération ; zoom et navigation libres |
| **N1-D5** | P1 | Page CMJN : un trait changeait les couleurs de toute la page, qui quittait le CMJN | Seuls les pixels dessinés changent, mode et profil gardés |
| **N1-D6** | P2 | PNG et TIFF sans transparence : canal alpha inutile (+17 % et +33 % mesurés) | Page inchangée sauf pixels réellement transparents |
| **N1-D7** | P2 | Texte : zoomer après la frappe faussait la taille et les coupures | Le texte suit le zoom, validé à la taille choisie |
| **N1-D8** | P2 | Formes : épaisseur à l'écran indépendante du zoom | Aperçu identique au résultat |
| **N1-D9** | P2 | Texte près du bord haut ou gauche décalé à la validation (15 px mesurés) | Reste à sa place, l'excédent est coupé |
| **N1-D10** | P2 | Image déposée sans orientation EXIF ; PNG gris 16 bits collé presque blanc | Corrigés |
| **N1-D11** | P2 | Échec d'un outil : « Erreur » seul ou `{error}` en clair, rien au journal | Cause affichée, détail au journal, travail non validé conservé. **Fenêtre jamais vue à l'écran** : l'erreur ne se déclenche pas à la demande ; seuls les tests automatiques la couvrent |
| **N1-D12** | P3 | Macro : forme semi-transparente rejouée opaque, premier point d'un trait de flou appliqué deux fois | Enregistrement fidèle ; les anciennes macros rejouent leur ancien contenu |
| **N1-D13** | P1 | Transparence non validée, basée sur une copie, écrasant une rotation faite depuis la mosaïque | Travail abandonné dès que la page change, la page garde son changement (décision de l'utilisateur) |
| **N1-D14** | P1 | Forme semi-transparente perçant la page au lieu de s'y mélanger | Mélange commun aux formes, au texte et aux images collées, page opaque |

**Écarté** : la conversion répétée du collage à chaque rafraîchissement n'a pas été mesurée, donc pas comptée.

## Fonctionnalité 2 — Transparence

- **N2-T1** (P2) : aperçu perdu en revenant sur une page alors que Valider l'appliquait encore. Aperçu rétabli.
- **N2-T2** (P2) : un clic en mode Zone mémorisait chaque pixel (2 Go pour 2000×3000, mesuré), sur le thread de l'interface. Calcul sur l'image entière avec numpy, même résultat, vérifié par comparaison à l'ancien calcul.

## Fonctionnalité 3 — Rotation et miroir

- **N3-R1** (P3) : un Ctrl+Z de trop, sans effet visible. État « avant » posé seulement si la page a changé. Le test initial de l'utilisateur ne le montrait pas ; confirmé ensuite dans l'application.
- **N3-R2** (P2) : échec d'écriture laissant l'image non écrite dans la page, sans message. Même fenêtre que les autres outils, image retirée. Non déclenchable à la demande.
- **N3-R3** (P2) : travail non validé non déplacé par la rotation. Rotation refusée avec un message tant qu'il reste du travail.

## Fonctionnalité 4 — Redressage

- **N4-S1** (P2) : coins noirs sur une page CMJN. Vrai blanc CMJN. **Décision de l'utilisateur** : les coins restent blancs et opaques sur une page transparente, sinon on ne distingue plus la page d'origine.
- **N4-S2** (P3) : lot sans page redressée marquant le comic modifié. Marqué seulement si une page change.
- **N4-S3** (P2) : travail non validé non déplacé. Refus, étendu au recadrage sur décision de l'utilisateur.
- **N4-S4** (P2) : erreur réelle présentée comme une absence d'inclinaison. Vraie cause, journal, image retirée.
- **N4-S5** (P3) : page grise 16 bits : inclinaison presque jamais détectée (20000/65535 devenait 255). Page ramenée à 256 nuances.

## Commandes de la mosaïque et visionneuse

Le refus de N3-R3 ne protégeant que les commandes lancées depuis la visionneuse, un relevé a été demandé par l'utilisateur.

- **Refus depuis la mosaïque** (option B) : rotation, miroir, redressage automatique et redimensionnement refusés sur une page qui a du travail en attente ; Annuler et Refaire aussi.
- **Visionneuse unique par panneau** : décision de l'utilisateur, le contrôle entre visionneuses étant jugé insuffisant.
- **N-M1** (P1) : page affichée supprimée ou déplacée depuis la mosaïque : fermeture sans question et perte du travail de toutes les pages. La visionneuse passe à la page voisine et garde ce travail.
- **N-M2** (P2) : « Restaurer l'original » effaçait les changements faits depuis. Grisé dès que la page a changé. Un ancien test présentait l'effacement comme voulu : remplacé.
- **N-M3** (P2) : rotation depuis la mosaïque pendant l'enregistrement d'une macro. Refusée sur la page enregistrée.
- **N-M4** (P1) : enregistrement sans le travail en attente, sans message. Question avant les cinq commandes d'écriture.
- **Écarté** : commande de la mosaïque pendant un coup de pinceau : le trait est enregistré dès que la visionneuse perd le focus.
- **Plus léger, corrigé** : point source du clonage et départ de la ligne droite du flou oubliés quand les dimensions changent.

## Fonctionnalité 5 — Copier, couper, coller

- **N5-C1** (P1) : un second collage pendant un chargement annulait le premier sans message. File d'attente, Annuler arrête aussi ce qui attend.
- **N5-C2** (P2) : plusieurs PDF collés ou déposés : seul le premier pris ; archive ignorée avec un PDF. Tout est pris, une question de résolution par PDF.
- **N5-C3** (P2) : fichier de type non géré coupé mais impossible à recoller. Première décision revue par l'utilisateur : Couper le laisse dans le comic, avec un message, et coupe le reste.
- **N5-C4** (P3) : « Copier l'archive » annonçait un succès malgré des modifications non enregistrées ou un fichier disparu. Message exact, centré sur le panneau source.
- **Écartés après vérification** : nom piégé (23 essais, aucune perte), Couper sur ComicInfo.xml, Annuler après Couper ou Coller.
- **Non vérifié** : affichage du message en pIqaD, test proposé et non rapporté.

## Fonctionnalité 6 — Déplacement entre panneaux

- **N6-D1** (P1) : pages déplacées sélectionnées sans que l'affichage suive : Supprimer agissait sur des pages non encadrées. Confirmé par des prints, puis corrigé.
- **N6-D4** (P1) : marques de `<Pages>` sur de mauvaises pages après un déplacement. **Décision de l'utilisateur** : le marquage suit la page ; une couverture déplacée vers une BD qui en a déjà une garde sa marque.
- **Retirés par l'utilisateur** : N6-D2 (Annuler grisé dans un panneau vide, même état qu'à l'ouverture d'un comic) et N6-D3 (travail perdu avec la page qui quitte son panneau, comme une suppression).
- **Vérifié** : un `.dff` glissé arrive bien dans l'autre comic.

## Fonctionnalité 7 — Aplatissement

- **N7-F1** (P3) : état « avant » forcé sur un état identique : deux Annuler pour une action, à l'aplatissement, à la jointure, dans la fenêtre des doublons, au remplacement d'une image abîmée et pour un fichier annexe modifié dans un autre programme. Forçage retiré. Le skill `apply-image-operation` recommandait ce forçage comme obligatoire : corrigé, ainsi que les skills voisins.
- **N7-F2** : après un aplatissement depuis un sous-dossier, Annuler revient à la racine. **Laissé ainsi par décision de l'utilisateur.**
- **Écarté** : le `.nfo` passe par l'éditeur intégré et n'a pas ce défaut ; mon test était faux.
- **À connaître** : l'aplatissement de chapitres aux noms identiques donne un ordre que la question de F6 signale à l'enregistrement.

## Fonctionnalité 8 — Doublons

- **N8-G1** (P0) : la fenêtre retenait des positions : d'autres pages que celles cochées pouvaient être supprimées (double clic, page retirée entre-temps, deux fenêtres). Pages retenues elles-mêmes, bouton grisé pendant la question, fenêtre unique ramenée au premier plan.
- **N8-G2** (P3) : liste qui glissait vers le bas, puis, découvert aux tests, qui remontait après une suppression. Position conservée, diagnostic par prints.
- **N8-G3** (P3) : page revenue à l'original par une macro sans recalcul de son empreinte. Empreinte effacée.
- **Corrigé aussi** : nom contenant `&` mal affiché.

## Fonctionnalité 9 — Bibliothèque

- **N9-B2** (P1) : page altérée convertie sans la question d'un panneau. Même question.
- **N9-B3** (P2) : `.cbr` qui est un ZIP : conversion en échec après la correction d'extension, ligne périmée. Renommage suffisant, base mise à jour ; question propre à la conversion.
- **N9-B4** (P2) : tableau mélangé après une conversion. Tri suspendu pendant la mise à jour.
- **N9-B5** (P2) : écriture sur le thread de l'interface, deux panneaux figés. Écriture en arrière-plan (`_FileTaskWorker`), commandes d'écriture grisées. Une première version protégeait l'écriture sans traiter ses suites, mal faite et reprise après le test de l'utilisateur.
- **N9-B6** (P3) : second ComicInfo.xml à la racine supprimé. Gardé en `ComicInfo_0002.xml`, comme un panneau.
- **N9-B7** (P2) : deux éditeurs sur le même comic, le dernier écrasant l'autre. Un seul éditeur, commande grisée.
- **N9-B8** (P3) : ComicInfo.xml du dossier des pages déplacé ; cri de Wilhelm pour un cas ordinaire ; aperçu périmé. Corrigés. Un CBZ de même nom prend désormais le nom libre suivant.
- **Hors constats** : la construction du ComicInfo.xml par la vérification ComicVine de la Bibliothèque est un choix voulu et définitif (`CLAUDE.md`). Je l'avais signalé à tort.

## Fonctionnalité 10 — Recompression en lot

- **N10-R1** (P1) : date, commentaire et attributs de chaque fichier de l'archive remplacés. Conservés, seule la compression change. **Décision de l'utilisateur** : la date du CBZ reste celle du jour, depuis le lot comme depuis le bouton ZIP, qui avait le même défaut et que j'avais oublié au départ.
- **N10-R2** (P2) : seul le premier fichier examiné : CBZ annoncé à tort « déjà au taux ». Tous examinés, dans le lot et l'indicateur ZIP. Clic sans effet au taux 0 corrigé.
- **N10-R3** (P2) : tout réécrit à chaque passage au-dessus du taux 0. Résultat comparé à l'original, gardé si identique. Non testé à la main, par choix de l'utilisateur.
- **N10-R4** (P3) : fichiers renommés non annoncés. Annoncés et comptés. Non testé à la main, par choix de l'utilisateur.
- **N10-R5** (P3) : fichier illisible compté « pas un CBZ ». Compté en erreur et nommé au journal.
- **N10-R6** (P3) : résumé faux après Annuler ; état ZIP périmé dans un panneau. Corrigés.
- **Retiré, fausse alerte** : vignette de progression annoncée couchée. `create_centered_thumbnail` applique déjà le sens d'affichage : je n'avais pas lu la fonction appelée. La modification inutile, son test et la phrase du changelog ont été retirés.

## Erreurs de l'audit lui-même

Annonces fausses, gardées ici pour qu'elles ne soient pas refaites : N10-R6 ci-dessus ; un test de compteur annoncé qui n'existait pas ; le `.nfo` de N7-F1 ; un commentaire erroné sur le rejeu des macros après N-M2 ; une recherche mal filtrée sur les skills, qui en a laissé croire aucun concerné par N7-F1 ; et `RAPPORT_AUDITS.md` lui-même, non tenu à jour au fil des corrections alors que le manque aurait dû être signalé dès la première.

## Reste à voir

Rien : les fonctionnalités 11 à 16 ont chacune leur section, plus bas.

---

# Audit 14 (suite) — Fonctionnalité 11 : chargement PDF (version 1.10.1)

- **Période** : novembre 2026 (dépôt au commit `30cf516` au départ, version 1.10.1 non publiée).
- **Place dans la série** : onzième des seize fonctionnalités de l'Audit 14.
- **Objet** : ouverture d'un PDF, résolution des pages, extraction des images, mode « images brutes », lot PDF → CBZ et import de métadonnées pour ce qu'ils partagent avec le moteur, messages d'échec, déverrouillage. L'ajout d'un PDF à un comic ouvert fait l'objet d'une fonctionnalité à part (voir « Reste à voir »), mais il profite des corrections du moteur.
- **Méthode** :
  - lecture de `pdf_loading_qt.py`, `pdf_page_images.py`, `pdf_unlock_qt.py`, `pdf_probe.py` et de leurs appelants dans `panel_widget.py` ;
  - mesures sans Qt sur des PDF de synthèse, écrits à la main quand PyMuPDF refuse de les créer (flux d'image abîmés), et sur le vrai moteur `_pdf_persistent_process`, extrait par `tests/ast_loader.py` ;
  - aucun test de la suite lancé par Claude (règle de `CLAUDE.md`) ; chaque correction testée par l'utilisateur dans l'application, sur des PDF de test fournis.

## Résultat

| Niveau | Constats confirmés | Corrigés | Non corrigés |
|---|---|---|---|
| P0 | 2 (PDF-1, PDF-2) | 2 | — |
| P1 | 2 (PDF-3, PDF-4) | 2 | — |
| P2 | 3 (PDF-5, PDF-6, PDF-7) | 3 | — |
| P3 | 4 (PDF-8 à PDF-11) | 4 | — |

Suite : 2356 tests au début, **2405** à la fin, tous passés.

## Constats

### PDF-1 · Pages rendues à une résolution beaucoup trop basse

- **Priorité** : P0 (le lot PDF → CBZ supprime ensuite le PDF) · **Certitude** : Confirmed (mesuré) · **Statut** : Corrigé.
- **Code** : `pdf_page_images.py` → `page_resolution` (remplace `best_page_image`), `_drawn_dpi`, `_images_cover_page`, `_limited_dpi` ; appelée par `_convert`, `_convert_merge` et `batch_convert` de `_pdf_persistent_process`.
- **Constat** : avec « Pas de modification des images », la résolution d'une image était calculée en divisant ses pixels par la taille de **toute la page**, même si elle n'en occupait qu'une partie. Mesures sur une page A4 sans texte : dessin vectoriel avec un logo de 16×16 → page de 16×23 pixels ; image de 1×1 → 1×2 pixels ; image de 800×800 dessinée sur 100 points (576 dpi réels) → environ 134 pixels au lieu de 800. Avec du texte, la même image passait à 300 dpi au lieu de 576. Une image listée dans les ressources sans être dessinée comptait aussi.
- **Correction** : résolution calculée sur la taille réellement dessinée (transformation de `get_image_info`, valable aussi sur une page tournée). Texte, tracés ou annotations : au moins 300 dpi. Images seules couvrant la page, bandes de scanner comprises : leur résolution, sans agrandissement. Images seules ne couvrant pas la page : leur résolution, au moins 72 dpi. Plafond de 2400 dpi et, au-delà de 300 dpi, de 100 millions de pixels, sauf image plus grande : le nouveau calcul ferait sinon rendre toute une page à 2400 dpi pour une petite image très fine (557 millions de pixels en A4). Les seuils, jusque-là écrits trois fois, sont réunis dans cette fonction.
- **Prix assumé** : une page basse résolution avec un simple rectangle de fond passe à 300 dpi, plus lourde mais sans perte.

### PDF-2 · Image abîmée rendue sans avertissement

- **Priorité** : P0 (lot PDF → CBZ et import de métadonnées : PDF supprimé après l'écriture d'une page abîmée) · **Certitude** : Confirmed (mesuré) · **Statut** : Corrigé, sauf une limite ci-dessous.
- **Code** : `pdf_page_images.py` → `image_damage`, `_flate_image_is_damaged`, `_raise_if_drawn_image_unreadable` ; `pdf_loading_qt.py` → `_report_damage`, `_page_damage`, `_forget_warnings`, message `page_damaged`, `PdfLoadWorker.run`, `PdfMergeWorker.run` ; `batch_metadata_dialog_qt.py`.
- **Constat** : PyMuPDF ne lève aucune erreur sur une image abîmée : elle sort blanche, noire ou coupée. Seuls les avertissements de MuPDF la révèlent.
- **Correction** :
  - image illisible dessinée par la page (JPEG 2000 abîmé) : `page_error`, page signalée dans « Fichiers ignorés », jamais blanche ;
  - image abîmée mais rendue : à l'ouverture et à l'ajout, page gardée avec le cadre orange des pages altérées et question avant l'enregistrement (choix de l'utilisateur, qui l'a préféré au retrait de la page) ;
  - lot et import de métadonnées : la page compte comme une erreur, le PDF est conservé ;
  - `ignoring zlib error` ne compte que si une image Flate de la page ne se décompresse pas : ce message peut viser un autre flux, sans conséquence.
- **Piège trouvé en vérifiant** : MuPDF garde une image décodée en mémoire et ne redit rien ensuite. La vignette de `batch_open` cachait donc la page 0 : `fitz.TOOLS.store_shrink(100)` vide cette mémoire avant la conversion. Le mode « images brutes », dont le relevé préalable décode tout, lit les avertissements page par page pendant ce relevé.
- **Limites restantes** : un JPEG abîmé en son milieu reste indétectable (aucun avertissement). Une image répétée n'est signalée que sur sa première page, ce qui suffit au lot pour conserver le PDF. Toute la page reçoit le cadre orange si une seule de ses images est abîmée. Le texte des avertissements dépend de PyMuPDF : surveillé par `tests/test_pdf_damaged_images.py`.

### PDF-3 · PDF dont aucune page n'a pu être produite : panneau vide mais « occupé »

- **Priorité** : P1 · **Certitude** : Confirmed (code lu, puis constaté par l'utilisateur) · **Statut** : Corrigé.
- **Code** : `PdfLoader._on_finished`.
- **Constat** : avec une liste de pages vide (bandeau de 120000 pixels à 600 dpi), le document restait ouvert sous le nom du PDF, marqué modifié et ajouté aux récents ; le fichier ouvert ensuite y était ajouté. `_on_empty_pdf` documentait déjà ce piège, sans que ce chemin en profite.
- **Correction** : même sortie que les autres échecs (`current_file = None`, erreurs affichées, `_after_failed_load`).

### PDF-4 · Une image abîmée faisait abandonner tout le PDF en mode « images brutes »

- **Priorité** : P1 · **Certitude** : Confirmed (mesuré) · **Statut** : Corrigé.
- **Code** : `pdf_page_images.py` → `image_placements`, `original_images` ; `pdf_loading_qt.py` → `_convert_images`.
- **Constat** : trois défauts à la suite.
  - Le relevé préalable (`get_image_info(xrefs=True)`) levait sur un JPEG 2000 abîmé, hors de toute protection : aucune page ne s'ouvrait.
  - Le signalement d'une image illisible plantait lui-même : `original_images` rendait un texte à `_send_page_error`, qui attend une exception (`AttributeError` dans `log_if_unexpected`). Relevé en corrigeant, absent du rapport initial.
  - Avec seulement des images illisibles, `('no_images',)` annonçait un PDF sans image et perdait les erreurs, contrairement à ce que disait le skill `pdf-loading`.
- **Correction** : erreur rangée par page et rendue à sa place dans l'ordre, exception transmise telle quelle (sa pile reste disponible pour le journal), `done` dès qu'une image illisible a été signalée. Le code est aligné sur le skill, pas l'inverse.

### PDF-5 · Page tournée par rapport au PDF (orientation EXIF)

- **Priorité** : P2 · **Certitude** : Confirmed (mesuré) · **Statut** : Corrigé.
- **Code** : `pdf_page_images.py` → `_without_rotation`, `_jpeg_with_upright_exif`, `raw_page_image`, `_stored_image`.
- **Constat** : un PDF ignore l'orientation EXIF d'un JPEG, que MosaicView applique à toute page. L'image extraite telle quelle sortait tournée d'un quart de tour. Aucune raison écrite ne justifiait ce comportement (code, skills, historique, changelog) : la décision de la version 1.8.8 d'afficher droites les photos ne vise pas les PDF.
- **Correction** : la balise est remise à 1 dans le JPEG, sans réencodage : un seul octet change, pixels et autres métadonnées restent identiques. C'est mieux que le rendu de la page proposé dans le rapport initial. Orientation indiquée seulement dans le XMP : page rendue, ou PNG sans perte en mode « images brutes ».

### PDF-6 · Message d'erreur avec `{error}` en clair

- **Priorité** : P2 · **Certitude** : Confirmed · **Statut** : Corrigé.
- **Code** : `PdfLoader._on_preopen_failed`, `_send_request_error`.
- **Constat** : le message de pré-ouverture était affiché sans son paramètre : « Impossible de charger le PDF : {error} ». Une exception sans texte aurait aussi donné un message vide.
- **Correction** : `ErrorDialog` avec la raison, comme `_on_error` ; nom du type d'exception à défaut de texte.

### PDF-7 · Limite du JPEG écrite seulement dans la console

- **Priorité** : P2 · **Certitude** : Confirmed (mesuré : 65500 pixels passent, 65501 non) · **Statut** : Corrigé. Demandé par l'utilisateur pendant ses tests.
- **Code** : `_save_page_jpeg`, `_JPEG_TOO_LARGE_MARK`, `pdf_page_error_text`.
- **Constat** : libjpeg écrit « Maximum supported image dimension is 65500 pixels » directement dans la console, et l'utilisateur ne voyait que « broken data stream when writing image file ».
- **Correction** : taille contrôlée avant l'écriture, plus rien dans la console ; l'ancien message est gardé, comme demandé, et complété par la limite traduite (`messages.errors.pdf_failure.jpeg_too_large`).

### PDF-8 · Question de qualité posée pour un PDF qui ne peut pas s'ouvrir

- **Priorité** : P3 · **Certitude** : Confirmed · **Statut** : Corrigé.
- **Code** : `PdfLoader.load` → `_watch_preopen`.
- **Constat** : pour un PDF illisible ou protégé par un mot de passe, l'échec était déjà connu pendant l'affichage de la question, mais annoncé seulement après OK.
- **Correction** : `DpiDialog` se ferme dès que l'échec est connu, puis le message s'affiche. La fenêtre reste visible un court instant, le temps que le process démarre.

### PDF-9 · Lien de la copie déverrouillée

- **Priorité** : P3 · **Certitude** : Confirmed · **Statut** : Corrigé.
- **Code** : `_PdfUnlockedSuccessDialog._open_file`.
- **Constat et correction** : le lien ouvrait le dossier sans sélectionner le fichier ; il passe par `_explorer_select`, comme les autres fenêtres de succès (skill `explorer-select`).

### PDF-10 · Textes du cadre orange parlant de somme de contrôle

- **Priorité** : P3 · **Certitude** : Confirmed · **Statut** : Corrigé.
- **Constat et correction** : conséquence de PDF-2, un PDF n'ayant pas de somme de contrôle. `tooltip.altered` et `altered_pages_save` parlent désormais de données endommagées dans le fichier d'origine, ce qui reste juste pour une archive.

### PDF-11 · Incohérences de vocabulaire relevées en traduisant

- **Priorité** : P3 · **Certitude** : Confirmed · **Statut** : Corrigé.
- **Constat et correction** : `sjn.json` mélangeait `i golu` et `i olu` (mutation douce : `i olu`, 8 clés corrigées) ; `mt.json` employait `stampa` pour « image » à 14 endroits contre 125 `immaġni` (remplacés, `Istampa`, `tistampa`, `stampata` et `stampar`, qui signifient « imprimer », étant gardés).

## Fausses pistes écartées

- **Mesure erronée, signalée à l'utilisateur** : « MuPDF ne signale rien sur une image JPEG ou Flate abîmée », annoncé d'abord comme une limite. La mesure lisait ses avertissements après un premier décodage de l'image, qui les avait déjà émis et effacés. Mesurés sur un document neuf, ils existent, ce qui a rendu PDF-2 corrigeable. Toute mesure de ces avertissements se fait donc sur un document neuf.
- JPEG en CMJN sans `/Decode` : le PDF et Pillow lisent les mêmes couleurs ; avec le marqueur Adobe, PyMuPDF ajoute `/Decode`, et la page est rendue.
- Fermeture du fichier pendant la question de qualité : `DpiDialog` est fermée avec lui (`_close_comic_child_dialogs`), le résultat périmé n'est pas atteignable.
- Objets de page abîmés : pas d'abandon, les pages restent comptées.
- Détection du mot de passe propriétaire et copie déverrouillée : justes (non chiffré = 1, propriétaire seul = 2, copie sans chiffrement).
- Enregistrement d'un PDF ouvert : conversion en CBZ, le PDF n'est jamais écrasé.

## Reste à voir

- **Fonctionnalité 16 (ajout d'un PDF à un comic ouvert)** : le texte de progression affiche « 0 pages » pendant toute la fusion (`total=0` écrit en dur dans `import_and_merge_pdf`), et ce chemin n'a pas de pré-ouverture : la question de qualité y est encore posée avant de savoir si le PDF s'ouvre.
  - **Statut** : Corrigé (version 1.10.2), voir la section de la fonctionnalité 16 (M1, M2).
- Le premier texte d'un chargement affiche brièvement « 0 pages » et « Page 0 / 0 ».
  - **Certitude** : Confirmed (code lu), mais invisible à l'usage : le texte est réécrit avec le vrai nombre de pages quelques centièmes de seconde plus tard, dès que le process renvoie son message `total` (constat de l'utilisateur, qui voyait toujours le bon nombre).
  - **Statut** : Corrigé (version 1.10.3). Le nombre de pages lu à la pré-ouverture (`preopen_ok`, disponible depuis M2 de la fonctionnalité 16) était perdu entre `_wait_preopen` et le chargement ; il est transmis par `_ask(total)` à `PdfLoader._start_pdf_loading(…, total_pages=…)`, qui l'affiche dès le premier texte (`_show_overlay(0, 0, total_pages, dpi)`), comme le faisait déjà l'ajout d'un PDF à un comic ouvert.
  - **Tests** : `tests/test_stale_async_results.py` → `test_pdf_first_progress_text_shows_the_page_count` (nouveau), `test_quality_question_stays_for_a_pdf_that_opens` (nombre de pages transmis au chargement). Suite : 2674 tests, tous passés. Vérifié dans l'application par l'utilisateur.

## Tests ajoutés

49 tests : `tests/test_pdf_page_images.py` (13 : résolution, orientation EXIF et XMP), `tests/test_pdf_damaged_images.py` (27, nouveau : vrai moteur sur des PDF abîmés, lot, images brutes, workers, limite JPEG), `tests/test_stale_async_results.py` (6 : panneau vide, question de qualité fermée), `tests/test_pdf_original_images.py` (2), `tests/test_pdf_unlock_link.py` (1, nouveau).

## Autres fichiers modifiés

`fuzz/fuzz_files.py` (dépendances du moteur extrait), `tests/test_check_no_swallowed_loop_errors.py` et `tests/test_batch_loops.py`, `locales/*.json` (46 fichiers, vérifiés par `verify-translation`), `modules/qt/entries.py` (docstring de `mark_altered`), `CHANGELOG.md`, compteurs de tests, skills `pdf-loading`, `batch-pdf-convert`, `batch-metadata-import`, `corrupted-images`, `save-export`, `clipboard`, `archive-image-loading`.

---

# Audit 14 (suite) — Fonctionnalité 12 : GIF animé (version 1.10.1)

- **Période** : novembre 2026 (dépôt au commit `cdfbb2b` au départ, version 1.10.1 non publiée).
- **Place dans la série** : douzième des seize fonctionnalités de l'Audit 14.
- **Objet** : fenêtre « Créer / Modifier le GIF animé » (extraction des images d'un GIF, réglages, création, ajout au document), puis lecture d'une image animée dans la visionneuse, examinée à partir des tests de l'utilisateur.
- **Méthode** :
  - lecture complète d'`animated_gif_dialog_qt.py`, de la lecture animée d'`image_viewer_qt.py` (`toggle_gif_playback`, `_schedule_gif_frame`, `_animate_gif_frame`) et des fonctions d'`entries.py` qu'elles appellent ;
  - mesures sans Qt sur des GIF de synthèse (dégradés, délais variés, commentaire en codage Windows, transparence) et sur les vraies fonctions extraites par `tests/ast_loader.py` ;
  - aucun test de la suite lancé par Claude ; chaque correction testée par l'utilisateur dans l'application, sur des GIF de test fournis.

## Résultat

| Niveau | Constats confirmés | Corrigés | Non corrigés |
|---|---|---|---|
| P1 | 4 (G1, G2, G3, G5) | 4 | — |
| P2 | 11 (G4, G7, G8, G10, V1, V2, V3, M1, M2, M3, M4) | 10 | 1 (V3) |
| P3 | 4 (G6, G9, G11, G12) | 4 | — |

Ajout demandé par l'utilisateur pendant l'audit : réglage du délai de chaque image (idée notée de longue date).

Suite : 2405 tests au début, **2492** à la fin, tous passés.

## Constats

### G1 · « Modifier » dégradait les couleurs, même sans rien changer

- **Priorité** : P1 (le GIF d'origine restait dans le document) · **Certitude** : Confirmed (mesuré) · **Statut** : Corrigé.
- **Code** : `animated_gif_dialog_qt.py` → `_extract_gif_frames`.
- **Constat** : toutes les images extraites passaient en RGBA, que Pillow réduit moins fidèlement à 256 couleurs. Sur un dégradé recréé sans rien toucher : 250 couleurs ramenées à 176, écart jusqu'à 23 sur 255. La case « Optimiser » était en plus ignorée (elle l'est pour toute image transparente).
- **Correction** : RGB si aucune image n'a de transparence, RGBA pour toutes sinon. Écart mesuré : 0 sur les quatre GIF de test.

### G2 · Rythme perdu sans prévenir

- **Priorité** : P1 · **Certitude** : Confirmed (mesuré) · **Statut** : Corrigé.
- **Code** : `AnimatedGifDialog.__init__`, `_gif_settings` ; puis `gif_writer.frame_delay`.
- **Constat** : la fenêtre promettait de garder le délai de chaque image tant que le réglage n'était pas touché, mais comparait la moyenne au réglage qui l'avait ramenée dans 20–5000 ms, et refusait un délai 0. `100, 100, 0` devenait `60, 60, 60` ; `10, 10, 10` devenait `20, 20, 20` ; `6000` devenait `5000`.
- **Correction** : d'abord, détection du vrai changement du réglage. Puis, avec le délai de chaque image (voir G12), délai rangé dans l'entrée de l'image (`gif_duration`, 0 compris), `None` valant le délai commun.

### G3 · Création sur le fil de l'interface

- **Priorité** : P1 · **Certitude** : Confirmed (simulé et mesuré) · **Statut** : Corrigé.
- **Code** : `_GifWorker`, `_start_creation`, `gif_writer.build_gif`.
- **Constat** : la création laissait passer les événements entre deux images. Fichier fermé pendant ce temps : le GIF arrivait dans le panneau redevenu vide, marqué modifié. Croix de la fenêtre : « Operation on closed image ». 20 secondes de gel pour 30 pages de 1500×2200, sans Annuler.
- **Correction** : création dans un QThread, avec les conventions communes (`begin_operation`, `register_cancel_on_close`, `doc_generation`, fin garantie, résultat ajouté sur le thread Qt). Annuler arrête et garde la fenêtre ; la croix arrête puis ferme ; fermer le comic arrête et rien n'arrive.

### G4 · Image absente du GIF sans message

- **Priorité** : P2 · **Certitude** : Confirmed (mesuré) · **Statut** : Corrigé.
- **Code** : `gif_writer.pages_left_out`, `_create_animated_gif`, `_PageUnreadable`.
- **Constat** : une page illisible était retirée avec pour seul signe « [?] » sur sa vignette ; d'une page animée, seule la première image était reprise.
- **Correction** : question listant ces pages avant de créer ; page lisible à l'en-tête mais pas au décodage, découverte pendant la création, écartée sans décaler les délais et signalée dans « Fichiers ignorés ».

### G5 · Fenêtre travaillant sur un état périmé

- **Priorité** : P1 · **Certitude** : Confirmed (code lu, puis constaté par l'utilisateur) · **Statut** : Corrigé.
- **Code** : `_refresh_from_pages`, `_reload_frame`, `_move_image`.
- **Constat** : copie des pages prise à l'ouverture ; une page supprimée ou tournée ensuite entrait dans le GIF telle qu'elle était. Même défaut que les fenêtres de redimensionnement et de conversion.
- **Correction** : la fenêtre suit les pages (`add_document_listener`) : page supprimée retirée, revenant à sa place avec Annuler, page retouchée relue avec son délai.

### G6 · Toutes les pages décodées en mémoire dès l'ouverture

- **Priorité** : P3 · **Certitude** : Confirmed (code lu, puis mesuré) · **Statut** : Corrigé.
- **Constat** : chaque vignette gardait l'image entière décodée (environ 36 Mo par page de 12 mégapixels).
- **Correction** : image libérée après sa vignette quand elle peut être relue ; une seule image décodée à la fois pendant la création (générateur passé à Pillow). Pic mesuré : 131 Mo pour 30 grandes pages, contre 283 Mo pour les seules images décodées avant.

### G7 · Deux GIF de même nom

- **Priorité** : P2 · **Certitude** : Confirmed (mesuré) · **Statut** : Corrigé.
- **Constat et correction** : le nom `Animated_N.gif` venait d'un comptage ; après suppression d'`Animated_1.gif`, `Animated_2.gif` revenait. `gif_writer.next_gif_name` prend le numéro suivant le plus grand.

### G8 · Accents du commentaire perdus, puis réécrits ainsi

- **Priorité** : P2 · **Certitude** : Confirmed (mesuré : `café €` devenait `caf `) · **Statut** : Corrigé.
- **Constat et correction** : un commentaire écrit en codage Windows était lu comme UTF-8. `entries.gif_comment_text` essaie l'UTF-8 puis le codage Windows.

### G9 · Erreur sans raison, absente du journal

- **Priorité** : P3 · **Certitude** : Confirmed (mesuré sur une `MemoryError`) · **Statut** : Corrigé.
- **Constat et correction** : `exception_text` donne le type d'une exception sans texte, `log_if_unexpected` envoie une erreur imprévue au journal des erreurs.

### G10 · Glisser entre deux fenêtres GIF

- **Priorité** : P2 · **Certitude** : Confirmed (code lu) · **Statut** : Corrigé.
- **Constat et correction** : le numéro d'une vignette venue d'une autre fenêtre désignait ici une autre image, ou aucune. `_ThumbsContainer._own_drag` refuse ce glisser.

### G11 · Unité « ms » écrite en dur

- **Priorité** : P3 · **Certitude** : Confirmed · **Statut** : Corrigé.
- **Constat et correction** : unité traduite ; depuis M4, clé `seconds_suffix`, abréviation de « seconde » déjà employée par chaque langue dans la fenêtre.

### G12 · Liste qui ne défile pas pendant un glisser

- **Priorité** : P3 · **Certitude** : Confirmed (code lu, puis constaté par l'utilisateur) · **Statut** : Corrigé.
- **Constat et correction** : avec beaucoup d'images, une vignette ne pouvait pas être déposée hors de la partie visible. La liste défile près de ses bords (`_auto_scroll_step`, minuterie).

### V1 · Visionneuse : chaque image restait le délai de la suivante

- **Priorité** : P2 · **Certitude** : Confirmed (constaté par l'utilisateur, puis simulé) · **Statut** : Corrigé.
- **Code** : `image_viewer_qt.py` → `_animate_gif_frame`, `_schedule_gif_frame`, `toggle_gif_playback`.
- **Constat** : la minuterie était programmée avec le délai de l'image suivante, déjà désignée par `gif_current_frame`. Sur un GIF `300, 3000, 300, 300`, le rouge restait 3 secondes au lieu du vert.
- **Correction** : délai de l'image qui vient d'être affichée ; ▶ affiche aussitôt l'image courante.

### V2 · Visionneuse : délai 0 invisible

- **Priorité** : P2 · **Certitude** : Confirmed · **Statut** : Corrigé.
- **Constat et correction** : une image à 0 ou 10 ms passait trop vite pour être vue. `entries.gif_playback_delay` la montre 100 ms, comme les navigateurs ; le fichier garde sa valeur.

### V3 · Visionneuse : fond d'effacement montré à la place de la transparence

- **Priorité** : P2 · **Certitude** : Confirmed (mesuré) · **Statut** : Non corrigé, par décision de l'utilisateur.
- **Constat** : un GIF dont la première image, opaque, s'efface à la couleur de fond (disposal 2), et dont les suivantes ont de la transparence, est composé par Pillow sur cette couleur (vert dans le GIF de test), là où un navigateur montre ce qui est derrière.
- **Correction possible, non retenue** : déclarer à la lecture, dans une copie des octets, une couleur inutilisée de la première image comme transparente (vérifié : le pixel devient transparent). Impossible si la première image emploie les 256 couleurs, et à faire à chaque point de lecture d'un GIF, pour un cas rare. Les GIF créés par MosaicView ne sont pas concernés.

### M1 · Menus en anglais sur les ascenseurs et les champs numériques

- **Priorité** : P2 (règle n° 6 de `CLAUDE.md`) · **Certitude** : Confirmed (constaté par l'utilisateur, dans la fenêtre GIF puis partout) · **Statut** : Corrigé.
- **Code** : `utils._QtMenuReplacer`, `install_qt_menu_replacer`, `_show_lineedit_menu` ; `MosaicView.main`.
- **Constat** : aucun des 37 champs numériques créés dans 25 modules, ni aucun ascenseur de l'application, n'avait de menu traduit : Qt construit le sien, en anglais.
- **Correction** : un filtre posé une fois sur l'application. Ascenseurs : aucun menu ; champs numériques : menu traduit d'une zone de saisie ; un widget qui a son propre menu le garde.

### M2 · Entrée dans un champ numérique lançait la création

- **Priorité** : P2 · **Certitude** : Confirmed (code lu, puis constaté par l'utilisateur) · **Statut** : Corrigé.
- **Constat et correction** : `QAbstractSpinBox` laisse passer Entrée, qui déclenchait le bouton par défaut « Créer ». `_NumberSpin` valide le nombre et garde la touche.

### M3 · Pas de 1 ms sur le délai commun

- **Priorité** : P2 · **Certitude** : Confirmed (remarqué par l'utilisateur) · **Statut** : Corrigé.
- **Constat et correction** : valeur par défaut de Qt, jamais réglée ; un GIF enregistre ses délais en centièmes de seconde, et 105 ms affichés étaient écrits 100 ou 110. Flèches à 10 ms, comme celles de chaque image.

### M4 · Délais en millisecondes, unité que le GIF n'enregistre pas

- **Priorité** : P2 · **Certitude** : Confirmed (remarqué par l'utilisateur ; troncature lue dans `GifImagePlugin` de Pillow 13 : `int(durée / 10)`) · **Statut** : Corrigé.
- **Constat** : M3 réglait les flèches, mais on pouvait toujours taper 125 ms, écrit 120 ms sans message ; la moyenne proposée comme délai commun après « Modifier » (`sum // len`) pouvait aussi tomber hors du centième.
- **Correction** : affichage seul. Les champs de délai (`_SecondsSpin`) gardent leur valeur en millisecondes, mais affichent et lisent des secondes au centième (`0,10 s`), plus de deux décimales refusées ; moyenne arrondie au centième (`_average_delay`). Les nombres de la fenêtre (délais, fréquence, durée totale, poids estimé) prennent le séparateur décimal de la langue (`_decimal_separator`, par `QLocale` ; point pour une langue fictive ou un séparateur autre que virgule et point).

## Ajouts demandés par l'utilisateur

- **Question après « Modifier »** : garder le GIF d'origine ou le remplacer ; remplacé, le nouveau prend sa place, son nom et ses attributs `<Page>` (`GifOriginalDialog`, `_replace_edited_gif`).
- **Délai de chaque image** : champ entre « - » et « + » sous chaque vignette ; le réglage commun devient « Appliquer un délai commun à toutes les images » et remet toutes les images à sa valeur. Plage élargie au délai d'origine (0 ou 8000 ms affichés tels quels), durée et fréquence calculées sur les vrais délais.
- **Délais en secondes, séparateur de la langue** : voir M4. Aides du séparateur placées dans `utils.py` (`decimal_separator`, `decimal_text`), partagées avec l'info-bulle de la mosaïque.
- **Durée d'une image animée dans l'info-bulle de la mosaïque** : nouvelle ligne sous le nombre d'images (`tooltip.animation_duration`), durée d'une lecture telle que la visionneuse la joue, délais de 0 ou 10 ms comptés 100 ms (`entries.animation_play_duration`, sur `gif_playback_delay`) : la durée du fichier donnerait 0 s pour une animation visible à l'écran.

## Erreurs de l'audit lui-même

- **Effet annoncé sans lire le code appelé** : l'image 3 de Bbbb.gif devait, selon moi, passer en un éclair après « Modifier » ; l'utilisateur a constaté le même rythme partout. Je n'avais pas lu la lecture de la visionneuse, dont le décalage (V1) faisait en réalité passer vite l'image 2.
- **Transparence mal décrite** : j'ai annoncé « l'image précédente reste visible » pour Gggg.gif, alors que Pillow remplit avec la couleur de fond déclarée (V3).
- **Système remplacé au lieu d'être réparé** : les flèches du champ de chaque image étant invisibles, j'ai remplacé le champ par des boutons sans le demander ; les chiffres ont disparu. Le champ d'origine a été remis, puis mesuré (23 pixels de haut en police 9, flèches de 11 pixels) avant toute correction.
- **Texte de commande** : une réécriture par `sed` au début de la fonctionnalité, contraire à la règle de `CLAUDE.md`.

## Limites restantes

- L'extraction des images d'un GIF à modifier se fait encore sur le fil de l'interface : un très long GIF fige l'application un moment à l'ouverture.
  - **Statut** : Corrigé (version 1.10.3). Lecture par `_GifExtractWorker` (QThread), lancée par `_extract_then_open` : texte de progression `labels.gif_extracting` et lien Annuler sur la mosaïque, arrêt à la fermeture du fichier (`register_cancel_on_close`), résultat abandonné si Annuler, `doc_generation` changée ou GIF retiré du document, lecture recommencée si le GIF a été retouché entre-temps, second « Modifier » sans effet pendant la lecture. Tests : `tests/test_gif_frame_extraction.py` (progression, arrêt demandé qui libère les images, signal de fin du worker même sur erreur imprévue).
- La fenêtre « Modifier » ne suit pas le GIF d'origine : supprimé pendant qu'elle est ouverte, le nouveau GIF est quand même créé, et la question de fin n'a plus d'effet.
  - **Statut** : Corrigé (version 1.10.3). `_on_document_changed` suit le GIF d'origine par son jeton (`_follow_edited_gif`) : absent, « Créer » est grisé et une ligne rouge le dit (`dialogs.gif_animated.original_missing`, choix de l'utilisateur) ; rétabli par Annuler, tout revient. La question garder/remplacer n'est posée que si l'original est encore là. Relevé par l'utilisateur au test : « Créer » désactivé gardait l'apparence d'un bouton actif, le style des boutons n'ayant pas de règle `:disabled` ; ajoutée à `_btn_style`. Tests : `tests/test_animated_gif_window.py`, `tests/test_animated_gif_creation.py`.
- Changer le délai commun efface les délais individuels, sans retour arrière dans la fenêtre.
  - **Statut** : sans objet (décision de l'utilisateur) : remplacer tous les délais est le rôle même d'un délai commun.
- Le fuzzing passe désormais par `build_gif` (`fuzz/fuzz_files.py`, cible `images`), mais n'a pas été lancé.
  - **Statut** : lancé (cible `images`, 300 s, graine 718905227, 45 118 entrées, 42 constats). Un seul vrai défaut, ci-dessous. Les autres : pics de mémoire et entrées lentes d'images annonçant des centaines de millions de pixels (Audit 12, Q-1, accepté) ; « quantization error », `MemoryError` à l'enregistrement et pages « refusées à l'affichage », dus à la limite de 1 Go du harnais (une même entrée, rejouée sans limite, donne un GIF correct).

### G13 · Page de plus de 65 535 pixels de côté : toute la création échouait (trouvé par le fuzzing)

- **Priorité** : P2 · **Certitude** : Confirmed (reproduit hors du harnais) · **Statut** : Corrigé (version 1.10.3).
- **Code** : `gif_writer.py` → `build_gif`, `pages_left_out`, `too_large_for_gif`, `GIF_MAX_SIDE` ; `animated_gif_dialog_qt.py` → `_create_animated_gif`, `_confirm_left_out`, `_after_gif_added`.
- **Constat** : le format GIF note largeur et hauteur sur 16 bits. Une page de plus de 65 535 pixels de côté (longue bande verticale, par exemple) faisait lever `OverflowError: int too big to convert` par Pillow à l'écriture : toute la création échouait, avec ce message à l'écran et une entrée au journal des erreurs. La conversion de format vérifiait déjà cette limite (`FORMAT_MAX_SIZE["GIF"]`), pas `build_gif`.
- **Correction** : une telle page est écartée comme une page illisible (lu dans l'en-tête, sans décoder). Avant la création, une question à part l'annonce avec la raison (`left_out_too_large`), suivie de celle des pages illisibles ou à plusieurs images ; après, la fenêtre « Fichiers ignorés » donne la bonne raison (`page_too_large`). Vérifié par script sur l'entrée du fuzzing : plus d'échec.
- **Tests** : `tests/test_animated_gif_creation.py` (page écartée, limite exacte gardée, question propre puis celle des autres pages, refus).

Suite : **2687** tests attendus après ces corrections (161 tests des fichiers concernés passés ; suite complète à relancer par l'utilisateur).

## Tests ajoutés

87 tests : `tests/test_animated_gif_creation.py` (réécrit : GIF produit relu, délais, couleurs, transparence, pages écartées, arrêt), `tests/test_animated_gif_window.py` (nouveau : suivi des pages, mémoire, délais, délais en secondes et séparateur de la langue, boutons, Entrée, glisser, question après « Modifier », thread), `tests/test_gif_frame_extraction.py`, `tests/test_viewer_gif_rhythm.py` (nouveau : rythme et délais courts, durée de l'info-bulle), `tests/test_qt_menu_replacer.py` (nouveau : filtre des menus et pose au démarrage), `tests/test_check_operation_end.py` (`_GifWorker`, `on_created` déclarés).

## Autres fichiers modifiés

`modules/qt/gif_writer.py` (nouveau, sans Qt), `modules/qt/entries.py` (`gif_comment_text`, `gif_playback_delay`, `animation_play_duration`), `modules/qt/tooltips_qt.py` (durée d'une image animée), `modules/qt/panel_widget.py` (`canvas` dans les callbacks), `modules/qt/utils.py` (filtre des menus, séparateur décimal) et `MosaicView.py` (filtre des menus), `fuzz/fuzz_files.py`, `conversion_tools/` (`ms` dans les contrôles des langues fictives et les scripts CSUR, désormais inutilisé par les locales), `locales/*.json` (46 fichiers, vérifiés par `verify-translation` ; `milliseconds_suffix` remplacé par `seconds_suffix`), `idees.txt` (idée du délai par image retirée), `CHANGELOG.md`, compteurs de tests, skills `animated-gif`, `viewers`, `qt-context-menus`, `create-ico`.

---

# Audit 14 (suite) — Fonctionnalité 13 : créateur d'icône (version 1.10.1)

- **Période** : novembre 2026 (version 1.10.1 non publiée).
- **Place dans la série** : treizième des seize fonctionnalités de l'Audit 14.
- **Objet** : fenêtre « Créer une icône » (découpe carrée, transparence à la pipette, validation, ajout au document), et ses points d'entrée. Un défaut des sous-dossiers de la mosaïque, trouvé pendant les tests de l'utilisateur, a été traité dans la foulée.
- **Méthode** :
  - lecture complète d'`ico_creator_qt.py`, des fonctions d'`entries.py` qu'il appelle, et de la sélection de la mosaïque dans les sous-dossiers (`mosaic_canvas.py`, `menubar_callbacks_qt.py`) ;
  - mesures sans Qt sur les vraies fonctions (extraites par `tests/ast_loader.py`) : nom d'une icône faite depuis une page rangée dans un dossier, rendu d'une page en gris 16 bits et d'une page CMJN ;
  - comparaison avec les versions 1.10.0 et 1.0.0, et recherche dans tout l'historique du dépôt, pour dater le défaut des sous-dossiers ;
  - aucun test de la suite lancé par Claude, sauf l'écart signalé plus bas ; chaque correction testée par l'utilisateur dans l'application, sur des fichiers de test fournis.

## Résultat

| Niveau | Constats confirmés | Corrigés | Non corrigés |
|---|---|---|---|
| P2 | 5 (I1, I2, I3, S1, S2) | 5 | — |
| P3 | 5 (I4 à I8) | 5 | — |
| P4 | 1 (I9) | 1 | — |

Suite : 2492 tests au début, **2520** à la fin, tous passés.

## Constats

### I1 · Icône d'une page rangée dans un dossier créée dans un autre dossier

- **Priorité** : P2 · **Certitude** : Confirmed (mesuré) · **Statut** : Corrigé.
- **Constat** : pour la page `Bbbb/001.jpg`, le nom donné était `ICO001_Bbbb/001.ico` : le préfixe se plaçait devant le dossier et créait un dossier `ICO001_Bbbb` à la racine. Depuis `Bbbb`, l'icône restait invisible, mais bloquait l'enregistrement (`_check_no_ico`). La numérotation ignorait les icônes rangées dans un dossier.
- **Correction** : décision de l'utilisateur, la commande est **grisée tant que la BD a des dossiers**, comme la renumérotation : menu du clic droit, menu Images, colonne d'icônes ; `create_ico_from_selected` sort sans rien faire (`_has_folders`). La première proposition (garder le dossier dans le nom) et la seconde (un message de refus) ont été écartées comme trop lourdes.

### I2 · Page en gris 16 bits : icône entièrement blanche

- **Priorité** : P2 · **Certitude** : Confirmed (mesuré : un gris de 32831 sur 65535 devenait 255) · **Statut** : Corrigé.
- **Correction** : `_page_image` ramène l'image à 256 nuances (`to_display_mode`) avant de la convertir en RGBA. Une page CMJN, mesurée, gardait déjà ses couleurs.

### I3 · Fenêtre travaillant sur l'image prise à son ouverture

- **Priorité** : P2 · **Certitude** : Confirmed (code lu, puis constaté par l'utilisateur) · **Statut** : Corrigé.
- **Constat** : une page tournée ou retouchée pendant que la fenêtre était ouverte donnait une icône de l'image d'avant, sans message ; une page supprimée donnait quand même son icône.
- **Correction** : la fenêtre suit la page par son jeton (`add_document_listener`, `_on_document_changed`). Pendant la découpe, la page retouchée est rechargée. Pendant la transparence, le travail est gardé et un avertissement rouge (choisi par l'utilisateur) dit que l'icône sera faite de l'image affichée ; même avertissement si la page est supprimée, retiré si Annuler la ramène. « Retour à la découpe » repart de l'image actuelle.
- **Décision de l'utilisateur** : la phase de transparence ne recharge pas la page (il faudrait refaire la découpe et perdre la transparence) ; l'avertissement suffit.

### I4 · Un seul état d'historique, posé après l'ajout

- **Priorité** : P3 · **Certitude** : Confirmed (code lu) · **Statut** : Corrigé.
- **Constat et correction** : contraire à la règle du projet ; une modification d'avant restée sans état était annulée avec l'icône. État posé avant et après (`save_state_qt`, qui n'ajoute rien si rien n'a changé).

### I5 · Zoom et redimensionnement très coûteux

- **Priorité** : P3 · **Certitude** : Confirmed (calcul, puis constaté par l'utilisateur) · **Statut** : Corrigé.
- **Constat** : chaque cran de zoom et chaque pixel d'agrandissement de la fenêtre redimensionnait toute l'image avec Pillow et redessinait le damier carreau par carreau : environ 518 000 carreaux et 130 Mo par cran pour une image de 64 pixels au zoom maximal.
- **Correction** : image réduite par Qt une fois par taille, jamais agrandie dans un pixmap (agrandie au dessin), damier en motif rempli d'un seul appel.

### I6 · Étape d'annulation à chaque clic, même sans déplacer le cadre

- **Priorité** : P3 · **Certitude** : Confirmed (code lu) · **Statut** : Corrigé.
- **Correction** : l'état du cadre est retenu au clic et enregistré au relâchement seulement s'il a bougé (`_rect_moved`).

### I7 · Deux icônes du même nom

- **Priorité** : P3 · **Certitude** : Confirmed (code lu) · **Statut** : Corrigé.
- **Constat et correction** : le nom était choisi au passage à la transparence ; deux fenêtres sur la même page donnaient le même nom. Il est choisi à la validation et passé par `utils.unique_names`, l'outil du projet contre les noms en double, que l'utilisateur a dû rappeler.

### I8 · Clic juste à côté de l'image agissant sur son bord

- **Priorité** : P3 · **Certitude** : Confirmed (code lu) · **Statut** : Corrigé.
- **Constat et correction** : `int()` ramenait à 0 un clic juste à gauche ou au-dessus de l'image ; `math.floor` le laisse hors de l'image.

### I9 · Skill `create-ico` contraire au code

- **Priorité** : P4 · **Certitude** : Confirmed · **Statut** : Corrigé.
- **Constat et correction** : le skill disait qu'une page supprimée n'avait pas d'icône ; le code l'insère à sa position d'origine, et son test le vérifie. Skill aligné sur le code, puis réécrit avec les corrections ci-dessus.

### S1 · Sous-dossiers : on pouvait tout faire, alors qu'on ne doit que naviguer et aplatir

- **Priorité** : P2 · **Certitude** : Confirmed (constaté par l'utilisateur, historique du dépôt vérifié) · **Statut** : Corrigé.
- **Constat** : dans un sous-dossier, le double-clic ouvrait la visionneuse et ses outils, et les touches, la barre de menus et la colonne d'icônes agissaient sur la sélection, comme à la racine. Seuls le glisser et la renumérotation y étaient refusés. Le code était identique en 1.0.0, en 1.10.0 et au début de l'audit : rien n'avait été retiré. L'impression qu'un sous-dossier était inerte venait de S2.
- **Correction** : règle de l'utilisateur, **on n'y peut que descendre, remonter ou aplatir**. Souris, touches de la mosaïque, dépôt de fichiers, raccourcis globaux (`MainWindow._on_comic`), commandes des menus sur la BD (`panel_widget.SUBFOLDER_BLOCKED_COMMANDS`, grisées par `mv_blocked`) et colonne d'icônes (toutes inactives sauf « Aplatir », clic droit sans effet) n'agissent plus. Restent libres les commandes qui ne touchent pas à la BD. Description complète : skill `flatten-directories`.
- **Limite** : une entrée de menu qui appelle sa commande à travers une lambda reste d'apparence active, mais sans effet.

### S2 · Clic droit sur une image non sélectionnée d'un sous-dossier : erreur

- **Priorité** : P2 · **Certitude** : Confirmed (trace de la console fournie par l'utilisateur) · **Statut** : Corrigé.
- **Constat** : `select_single` cherchait la page parmi les vignettes et tombait sur « .. », qui n'a pas de numéro de page (`AttributeError`). Le menu ne s'ouvrait pas ; sans console, dans l'exe, rien ne se voyait. Le code date de la version 1.0.0.
- **Correction** : recherche par `getattr(…, "real_idx", None)`. Le clic droit dans un sous-dossier ne fait de toute façon plus rien (S1).

## Décisions de l'utilisateur

- « Retour à la découpe » perd la transparence sans question : voulu.
- Image animée ou TIFF de plusieurs pages : icône faite de la première image, sans message : voulu.
- Phase de transparence qui ne recharge pas une page retouchée : laissé en l'état, avec l'avertissement.

## Erreurs de l'audit lui-même

- **Solutions trop lourdes** : pour I1, un nom gardant le dossier, puis un message de refus, alors qu'il suffisait de griser la commande ; pour I7, un calcul maison avant l'outil du projet (`unique_names`).
- **Correction qui a ouvert un menu** : en corrigeant S2, le menu du clic droit s'est mis à s'ouvrir dans un sous-dossier, alors qu'il ne devait rien faire. Repris aussitôt.
- **Compte rendu ambigu** : en bloquant le double-clic sur un fichier, seul « .. » était cité comme encore possible, laissant croire que l'entrée dans un dossier était bloquée.
- **Tests lancés par Claude** : pytest lancé sur deux tests de `test_operation_running.py`, contrairement à la règle du projet.
- **Comptes attendus** : plusieurs totaux de la suite annoncés pendant les corrections (jusqu'à 2483) étaient faux ; le dernier passage donne 2520, soit 2492 au début plus les 28 tests ajoutés.

## Tests ajoutés

28 tests : `tests/test_subfolder_lock.py` (9, nouveau, demandé par l'utilisateur après les corrections : chaque commande du panneau classée, bloquée dans un sous-dossier ou libre avec son motif ; raccourcis globaux passés par `_on_comic` ; touches de la mosaïque ; dépôt de fichiers ; clic droit sur une icône), `tests/test_crop_and_icon.py` (11 : gris 16 bits, refus et grisage avec dossiers, page suivie, avertissement, page revenue, états d'historique, nom jamais pris, étape d'annulation, clic hors de l'image ; deux tests existants adaptés au nom réel et à l'état d'historique), `tests/test_subfolder_right_click.py` (7, nouveau : clic droit, clic gauche, double-clic sur une image et sur un dossier, colonne d'icônes), `tests/test_operation_running.py` (1 : commandes des menus dans un sous-dossier ; un test existant passe de « Tout sélectionner » au changement de thème comme commande libre).

## Autres fichiers modifiés

`modules/qt/ico_creator_qt.py`, `modules/qt/context_menus_qt.py`, `modules/qt/menubar_qt.py`, `modules/qt/menubar_callbacks_qt.py`, `modules/qt/icon_toolbar_qt.py`, `modules/qt/mosaic_canvas.py`, `modules/qt/panel_widget.py`, `MosaicView.py`, `locales/*.json` (46 fichiers, clé `source_changed`, vérifiés par `verify-translation`), `CHANGELOG.md`, skills `create-ico`, `flatten-directories`, `icon-toolbar`, `drag-and-drop`, `mosaic-thumbnails`.

---

# Audit 14 (suite) — Fonctionnalité 14 : export vers un dossier et vignettes (version 1.10.1)

- **Période** : novembre 2026 (version 1.10.1 non publiée).
- **Place dans la série** : quatorzième des seize fonctionnalités de l'Audit 14.
- **Objet** : « Enregistrer la sélection dans un dossier » (`file_operations_qt.save_selection_to_folder`) et l'export des vignettes (raccourci caché Ctrl+Alt+T, `MainWindow._export_thumbnails`).
- **Méthode** :
  - lecture complète des deux exports, de leurs fonctions d'écriture (`_write_file_safely`, `_bytes_with_entry_dpi`) et de leurs fenêtres de résumé ;
  - mesures sans Qt sur les vraies fonctions : page illisible d'une archive (`create_entry` sans données), durée de l'export des vignettes sur des pages scannées de synthèse ;
  - aucun test de la suite lancé par Claude ; chaque correction testée par l'utilisateur dans l'application, sur des fichiers de test fournis.

## Résultat

| Niveau | Constats confirmés | Corrigés | Non corrigés |
|---|---|---|---|
| P2 | 2 (X1, X3) | 2 | — |
| P3 | 3 (X2, X4, X5) | 3 | — |

Ajouts à la demande de l'utilisateur : question avant l'export d'une page altérée, dernier dossier de l'export des vignettes.

Suite : 2520 tests au début, 2528 après les premières corrections, **2529** après celle de X2, tous passés.

## Constats

### X1 · Page sans données absente de l'export sans que le résumé le dise

- **Priorité** : P2 · **Certitude** : Confirmed (mesuré, puis constaté par l'utilisateur) · **Statut** : Corrigé.
- **Constat** : une page que l'archive n'a pas pu fournir (données compressées abîmées : aucune donnée, cadre rouge) était écartée, et le résumé ne comptait que les fichiers écrits.
- **Correction** : pages sans données comptées et annoncées par une phrase du résumé (`FileSavedDialog`, `messages.info.files_saved.missing_pages`).

### X2 · Vignette dont l'écriture échoue : sautée sans raison

- **Priorité** : P3 · **Certitude** : Confirmed (code lu ; non reproduit dans l'application, faute d'un dossier à la fois sélectionnable et refusé en écriture) · **Statut** : Corrigé, à la demande de l'utilisateur.
- **Constat** : une vignette qui ne peut pas être écrite est sautée, et le résumé ne donne que le nombre de fichiers écrits.
- **Correction** : `_ThumbnailWorker._run` compte les échecs et garde la raison du premier (`exception_text`, après `log_if_unexpected`) ; `done` les transmet, et `ThumbnailSavedDialog` les affiche en rouge sous le résumé (`messages.info.thumbnails_saved.failed`). L'exception déclarée pour cette boucle dans `tests/test_check_no_swallowed_loop_errors.py` est retirée : l'erreur n'y est plus avalée.

### X3 · Export des vignettes figeant l'application

- **Priorité** : P2 · **Certitude** : Confirmed (mesuré : environ 30 s pour 200 pages scannées de 3000×4500 ; constaté par l'utilisateur) · **Statut** : Corrigé.
- **Correction** : à la demande de l'utilisateur, nouveau module `thumbnail_export_qt.py`. La liste est préparée sur le fil de l'interface, puis un QThread décode et écrit les vignettes ; progression par le texte rouge de la mosaïque avec « [ Annuler ] », arrêt à la fermeture du fichier, `done` toujours émis. Un JPEG est décodé directement en petit (`draft`) : 0,15 s par page au lieu de 0,22 s mesurés. La réduction seule, proposée d'abord, a été écartée par l'utilisateur au profit du thread.

### X4 · Message d'échec de l'export vers un dossier parfois sans raison

- **Priorité** : P3 · **Certitude** : Confirmed (code lu) · **Statut** : Corrigé.
- **Constat et correction** : l'erreur était citée par `str(e)`, vide pour une `MemoryError` ; elle passe par `temp_files.exception_text`.

### X5 · Vignette tronquée laissée par un échec d'écriture

- **Priorité** : P3 · **Certitude** : Confirmed (code lu) · **Statut** : Corrigé.
- **Constat et correction** : chaque vignette était écrite directement sous son nom final ; elle l'est par un temporaire (`replace_file_atomically`).

## Ajouts demandés par l'utilisateur

- **Pages altérées** (cadre orange) : l'export vers un dossier pose la même question qu'un enregistrement en CBZ, le fichier exporté paraissant sain (`_confirm_altered_pages_qt`).
- **Dernier dossier des vignettes** : réglage `last_thumbnail_export_dir`, propre à cet export.
- **Gardé tel quel** : l'étape « noms en double » avant l'export, qui peut renuméroter la BD ouverte.

## Erreurs de l'audit lui-même

- **Mauvais fichier de test pour X1** : `Eeee.cbz`, dont la page abîmée a des données (seule l'image est abîmée) et est donc exportée ; l'utilisateur a conclu à juste titre que le défaut n'était pas reproduit. Un fichier correct (données compressées abîmées dans l'archive) a ensuite confirmé le défaut.
- **Mauvais dossier de test pour X2** : `C:\Program Files`, accessible en écriture à l'utilisateur ; puis un dossier dont l'écriture était refusée par une règle d'accès, mais qui ne pouvait pas non plus être choisi. Supprimé à la demande de l'utilisateur. X2 reste non reproduit dans l'application ; sa correction est vérifiée par un test.

## Tests ajoutés

9 tests : `tests/test_export_thumbnails.py` (6 : liste des vignettes, écriture complète par un temporaire, progression, Annuler, thread avec arrêt à la fermeture et dernier dossier, vignette refusée comptée avec sa raison) et `tests/test_export_folder.py` (3, nouveau : pages sans données annoncées par le résumé). `tests/test_altered_pages.py` vérifie aussi l'export vers un dossier ; `tests/test_check_no_swallowed_loop_errors.py` suit la boucle déplacée dans `_ThumbnailWorker._run`.

## Autres fichiers modifiés

`modules/qt/thumbnail_export_qt.py` (nouveau), `MosaicView.py`, `modules/qt/file_operations_qt.py`, `locales/*.json` (46 fichiers, clés `labels.exporting_thumbnails`, `messages.info.files_saved.missing_pages` et `messages.info.thumbnails_saved.failed`, vérifiées par `verify-translation`), `CHANGELOG.md`, compteurs de tests, skills `save-export`, `canvas-overlay-progress`.

---

# Audit 14 (suite) — Fonctionnalité 15 : éditeur de fichier NFO (version 1.10.1)

- **Période** : novembre 2026 (version 1.10.1 non publiée).
- **Place dans la série** : quinzième des seize fonctionnalités de l'Audit 14.
- **Objet** : création et modification d'un fichier `.nfo` (`nfo_dialog_qt._NfoDialog`), validation dans le document (`PanelWidget._commit_annex_text`, `_append_annex_entry`), double-clic sur un fichier non-image (`PanelWidget._open_non_image_entry`).
- **Méthode** :
  - lecture complète de la fenêtre et de ses fonctions de validation côté panneau ;
  - fichiers de test fournis à l'utilisateur : un `.nfo` sain, un `.nfo` dont les données compressées sont abîmées, puis un `ComicInfo.xml` et un `.txt` abîmés ;
  - aucun test de la suite lancé par Claude ; chaque correction testée par l'utilisateur dans l'application.

## Résultat

| Niveau | Constats confirmés | Corrigés | Non corrigés |
|---|---|---|---|
| P2 | 1 (N1) | 1 | — |
| P3 | 4 (N2, N3, N4, N5) | 4 | — |

Suite : 2529 tests au début, **2539** à la fin, tous passés.

## Constats

### N1 · Fichier non-image illisible : annoncé « ignoré » alors qu'il est dans la mosaïque, double-clic sans effet

- **Priorité** : P2 · **Certitude** : Confirmed (constaté par l'utilisateur) · **Statut** : Corrigé.
- **Constat** : à l'ouverture, un `.nfo` dont le membre d'archive ne se lit pas figurait dans la mosaïque, alors que la fenêtre « Fichiers ignorés » le disait ignoré, avec un message technique (« Error -3 while decompressing data »). Le double-clic ne faisait rien : l'éditeur lisait des données absentes, et l'erreur n'allait qu'à la console. Même situation pour tout fichier non-image (ComicInfo.xml, texte…), à l'ouverture comme à l'ajout d'une archive.
- **Correction** (choix de l'utilisateur, appliqué à tout fichier non-image) : le fichier reste dans la mosaïque, traité comme une page illisible sans être marqué corrompu (`entries.is_unreadable_file`). Sa raison lui est rattachée (`_attach_read_errors`, `ImportMergeWorker`) et sort de « Fichiers ignorés ». Il a un cadre rouge et une info-bulle avec la raison, et le double-clic affiche une fenêtre « Fichier illisible » (`messages.errors.unreadable_file`). Les erreurs de décompression de zlib, bz2 et lzma sont maintenant traduites en « données abîmées » (`read_errors._CAUSES`), pour les pages aussi.

### N2 · Menus du clic droit de la fenêtre

- **Priorité** : P3 · **Certitude** : Confirmed (code lu) · **Statut** : Corrigé.
- **Constat** : menu natif anglais sur le champ du nom ; menu local de la zone de texte, qui ne suivait pas le thème sombre, sans Annuler ni Refaire.
- **Correction** : menus communs (`setup_lineedit_context_menu`, `setup_textedit_context_menu`). Annuler et Refaire ajoutés au menu commun des zones de texte, donc dans toute l'application.

### N3 · Nom de fichier avec « / » ou des caractères refusés par Windows

- **Priorité** : P3 · **Certitude** : Confirmed (code lu) · **Statut** : Corrigé.
- **Constat** : « / » créait un dossier dans la BD, et les caractères ou noms refusés par Windows étaient acceptés.
- **Correction** : refus avec un message (`_name_error_key`, même règle que `utils.windows_safe_component`, textes existants des macros). Les vérifications du nom, écrites une fois par mode, sont réunies dans `_checked_filename`.

### N4 · « Enregistrer » sans modification

- **Priorité** : P3 · **Certitude** : Confirmed (code lu) · **Statut** : Corrigé.
- **Constat** : le document passait à « modifié » et le fichier était réécrit en UTF-8 sans changement.
- **Correction** (choix de l'utilisateur) : bouton grisé tant que le nom et le texte n'ont pas changé (`_update_save_button`).

### N5 · Liste locale des extensions d'image

- **Priorité** : P3 · **Certitude** : Confirmed (code lu) · **Statut** : Corrigé.
- **Constat et correction** : `_append_annex_entry` utilisait sa propre liste au lieu d'`archive_names.IMAGE_EXTS`.

## Décisions de l'utilisateur

- **Fermer la fenêtre avec du texte tapé** : le texte est perdu sans question, comme dans l'éditeur ComicInfo ; comportement gardé.
- **Deux textes identiques** : l'info-bulle et la fenêtre « Fichier illisible » partagent la même clé de titre.

## Erreurs de l'audit lui-même

- **Audit commencé sans autorisation** : l'audit de cette fonctionnalité a été mené et présenté alors que l'utilisateur n'avait demandé que la fin de la précédente.

## Tests ajoutés

10 tests : `tests/test_nfo_dialog.py` (6, nouveau : noms valables, noms refusés, noms réservés, bouton grisé, doublons, extensions communes), `tests/test_archive_member_reading.py` (1 : règle `is_unreadable_file` ; un test existant adapté, la raison d'un fichier non-image lui étant rattachée), `tests/test_read_errors.py` (3 : erreurs de zlib, bz2 et lzma ; l'exemple de message inconnu remplacé). `tests/test_import_merge_worker.py` adapté : le `.nfo` illisible garde sa raison au lieu d'aller dans « Fichiers ignorés ».

## Autres fichiers modifiés

`modules/qt/nfo_dialog_qt.py`, `modules/qt/utils.py`, `modules/qt/panel_widget.py`, `modules/qt/entries.py`, `modules/qt/archive_loader.py`, `modules/qt/import_merge_qt.py`, `modules/qt/mosaic_canvas.py`, `modules/qt/tooltips_qt.py`, `modules/qt/read_errors.py`, `locales/*.json` (46 fichiers, clé `messages.errors.unreadable_file`, vérifiée par `verify-translation`), `CHANGELOG.md`, compteurs de tests, skills `nfo-editor`, `corrupted-images`, `archive-image-loading`, `qt-context-menus`, `save-export`.

---

# Audit 14 (suite) — Fonctionnalité 16 : ajout d'un PDF à un comic ouvert (version 1.10.2)

- **Période** : novembre 2026 (version 1.10.2 non publiée).
- **Place dans la série** : seizième et dernière des seize fonctionnalités de l'Audit 14.
- **Objet** : ajout d'un ou plusieurs PDF à un comic ouvert (`PanelWidget._merge_pdfs`, `_show_dpi_dialog_for_merge`, `pdf_loading_qt.import_and_merge_pdf`, `PdfMergeWorker`), question de qualité (`DpiDialog`), et par extension l'ouverture d'un PDF seul (`PdfLoader.load`), qui partage la question.
- **Méthode** :
  - lecture complète du chemin de l'ajout, du dépôt de fichiers à l'insertion des pages, comparé au chemin de l'ouverture ;
  - diagnostic du double affichage de la question par des prints dans les trois gestionnaires de dépôt, retirés après confirmation ;
  - mesure du temps de démarrage du process PDF (import de PyMuPDF, `-X importtime`) ;
  - fichiers de test fournis à l'utilisateur dans `C:\tmp\test_pdf_merge` (PDF de 80, 5 et 3 pages, protégé par mot de passe, abîmé, sans page) ;
  - tests de la suite lancés par Claude uniquement sur les fichiers modifiés, à la demande de l'utilisateur ; chaque correction testée par l'utilisateur dans l'application.

## Résultat

| Niveau | Constats confirmés | Corrigés | Non corrigés |
|---|---|---|---|
| P2 | 2 (M2, M4) | 2 | — |
| P3 | 3 (M1, M5, M6) | 3 | — |

Suite : 2554 tests au début, **2578** à la fin.

## Constats

### M1 · Texte de progression « 0 pages »

- **Priorité** : P3 · **Certitude** : Confirmed (code lu) · **Statut** : Corrigé.
- **Constat** : pendant l'ajout, le texte disait « Conversion de 0 pages… » ou « Extraction de 0 pages… », sans la ligne « Page x / total » de l'ouverture : `PdfMergeWorker` jetait le nombre de pages et la page en cours.
- **Correction** : signaux `progress` et `scanning` à trois valeurs (pourcentage, page, total), texte construit comme `PdfLoader._show_overlay` (`_render`), nombre de pages lu à l'ouverture du PDF affiché dès le départ.

### M2 · Question de qualité posée pour un PDF qui ne s'ouvre pas

- **Priorité** : P2 · **Certitude** : Confirmed (constaté par l'utilisateur) · **Statut** : Corrigé.
- **Constat** : pour un PDF protégé par mot de passe, abîmé ou sans page, l'ajout posait la question de qualité, et l'erreur n'arrivait qu'après le choix. L'ouverture d'un PDF seul ouvrait la question pendant l'ouverture du PDF, puis la fermait pour afficher l'erreur.
- **Correction** (exigence de l'utilisateur, aux deux endroits) : le PDF est ouvert d'abord ; la question n'est posée que s'il s'ouvre, sinon seul le message s'affiche (`ask_pdf_merge_quality`, `PdfLoader.load`). Le process qui a ouvert le PDF est confié à la conversion (`PdfMergeWorker(pdf_process=…)`). Le thread `_drain_preopen` et l'attente de 10 s au clic sur OK disparaissent : la réponse du process est lue par `read_pdf_message` sur le thread de l'interface.

### M4 · Plusieurs PDF déposés sur un comic ouvert : conversions simultanées, question « en double »

- **Priorité** : P2 · **Certitude** : Confirmed (reproduit par l'utilisateur) · **Statut** : Corrigé.
- **Constat** : la question du PDF suivant s'affichait dès la réponse à la précédente, au même endroit, sans attendre la fin de la conversion. L'utilisateur, qui avait déposé deux PDF sans s'en rendre compte, voyait une fenêtre « en double », et les deux conversions tournaient ensemble : mémoire doublée, textes de progression superposés, pages ajoutées dans l'ordre de fin des conversions.
- **Correction** (choix de l'utilisateur, pour un dépôt sur un comic ouvert) : `import_and_merge_pdf` appelle `on_done` une seule fois, à la fin réelle de l'ajout (pages ajoutées, erreur, Annuler après l'arrêt du worker, fichier fermé) ; `_merge_pdfs` ne pose la question suivante qu'à ce moment.

### M5 · Nom du PDF absent de la question

- **Priorité** : P3 · **Certitude** : Confirmed (code lu) · **Statut** : Corrigé.
- **Constat et correction** : rien n'indiquait à quel PDF se rapportait la question ; `DpiDialog(file_name=…)` l'affiche sous la question, raccourci au milieu s'il est trop long, en texte brut, à l'ouverture comme à l'ajout.

### M6 · Plusieurs secondes sans rien d'affiché avant la question

- **Priorité** : P3 · **Certitude** : Confirmed (mesuré) · **Statut** : Corrigé.
- **Constat** : relevé par l'utilisateur après M2, la question mettant au moins 4 s à apparaître. Le démarrage d'un process PDF chargeait l'extension `pymupdf.layout` (analyse de mise en page par IA, ONNX), installée d'office par PyMuPDF 2.0 et chargée par son import : 3,6 s sur 3,7. Inutilisée par MosaicView, déjà exclue de l'exe par les `.spec`.
- **Correction** : `modules/qt/__init__.py` la marque absente avant tout import de PyMuPDF (1,1 à 1,4 s au lieu d'environ 4 s, en mode développement ; Bibliothèque, lots et tests en profitent aussi). Texte « Ouverture du fichier PDF... » (`labels.pdf_opening`, clé existante inutilisée) affiché pendant l'attente (`OpeningText`).

## Décisions de l'utilisateur

- **Question de qualité** : jamais affichée pour un PDF qui ne s'ouvre pas, même un instant.
- **Plusieurs PDF** : un à la fois, la question suivante après la fin de l'ajout précédent ; poser toutes les questions d'abord a été écarté.

## Erreurs de l'audit lui-même

- **M3 sans objet** : présenté comme un ajout au mauvais document si le comic était fermé pendant la question ; `_close_comic_child_dialogs` ferme déjà toutes les fenêtres du panneau, question comprise. Retiré.
- **M4 mal décrit d'abord** : présenté comme des pages ajoutées dans un ordre aléatoire, alors que les questions se suivaient déjà et que chaque PDF avait son préfixe ; seul le chevauchement des conversions était réel.
- **Fausse hypothèse sur le double affichage** : un dépôt traité à la fois par le panneau et la fenêtre principale ; les prints ont montré un seul passage par dépôt, et la cause était le dépôt de deux PDF.
- **Première correction de M2 refusée** : la question s'ouvrait pendant l'ouverture du PDF puis se fermait à l'échec, comme à l'ouverture d'un PDF seul ; corrigée ensuite aux deux endroits.
- **Retrait des prints** : trois lignes collées à leur voisine (fins de ligne Windows), ce qui cassait la syntaxe ; rétablies à l'identique.

## Tests ajoutés

24 tests : `tests/test_pdf_merge_quality.py` (8, nouveau : PDF ouvert avant la question, aucune question pour un PDF illisible, sans page ou dont le process s'arrête, process et nombre de pages confiés à l'ajout, refus, document fermé pendant l'attente), `tests/test_stale_async_results.py` (13 : `on_done` après chaque issue et après l'arrêt réel du worker annulé, process reçu confié au worker, texte de progression, messages d'échec, ouverture d'un PDF seul sans question pour un PDF illisible, attente de l'ouverture, fichier fermé pendant l'attente), `tests/test_paste_files.py` (3 : PDF suivant après la fin du précédent, process confié à l'ajout, document fermé pendant un ajout). Tests existants adaptés : fausse question de qualité, fin de l'ajout, test « OK cliqué pendant l'ouverture » supprimé (cas devenu impossible) ; `tests/test_pdf_channel_reader.py` ne déclare plus d'exception pour `_drain_preopen`, supprimé.

## Autres fichiers modifiés

`modules/qt/pdf_loading_qt.py`, `modules/qt/panel_widget.py`, `modules/qt/__init__.py`, `CHANGELOG.md`, compteurs de tests, skills `pdf-loading`, `archive-image-loading`, `canvas-overlay-progress`.

---

# Audit 15 — Vignettes de BD dans l'Explorateur : DLL et installation (version 1.11.4)

- **Période** : décembre 2026 (version 1.11.4 non publiée).
- **Objet** : le fournisseur de miniatures chargé par Windows (`thumbnail_provider/`, C++ et module Rust des DjVu), son installation dans Program Files et HKLM (`explorer_thumbnails.py`), la relance de MosaicView en administrateur et la proposition de mise à jour (`explorer_thumbnails_qt.py`). Fonctionnalité arrivée en 1.11.0, jamais auditée.
- **Angle** : la DLL lit des fichiers téléchargés dès que l'Explorateur affiche leur dossier, sans que l'utilisateur les ouvre, dans un process de Windows ; l'installation s'exécute en administrateur et vaut pour toute la machine. Recherchés : ce qu'un fichier piégé peut coûter à Windows (mémoire, temps), ce qu'un programme malveillant déjà présent sous le compte de l'utilisateur peut obtenir de l'étape administrateur, et ce qui reste sur la machine dans le temps.
- **Méthode** : lecture complète de `dll_entry.cpp`, `thumbnail_provider.cpp`, `archive_cover.cpp`, `image_decode.cpp`, `cbz_reader.cpp`, `sevenzip.cpp`, `pdf_render.cpp`, `djvu_cover.cpp`, `mv_limits.h`, `explorer_thumbnails.py` ; lecture ciblée (allocations dimensionnées par une valeur lue dans le fichier) de `tar_reader.cpp`, `mobi_reader.cpp`, `epub_order.cpp`, `zip_names.cpp`, `djvu_cover/src/lib.rs` ; vérification dans `third_party/miniz/miniz.c` du contrôle des tailles compressées. Aucun fichier piégé fabriqué, aucun essai de la DLL (`thumbnail_provider/tests/`) : les certitudes ci-dessous viennent du code.

## Résultat

| Niveau | Constats | Corrigés | Non corrigés |
|---|---|---|---|
| P2 | 2 (V1, V2) | 2 (V1, V2) | — |
| P3 | 3 (V3, V4, V5) | 2 (V3, V4) | 1 (V5, laissé tel quel par décision de l'utilisateur) |

Plus une limite connue, non corrigeable dans l'architecture actuelle (V6).

## Constats

### V1 · Le process administrateur réécrit un fichier du dossier temporaire de l'utilisateur

- **Priorité** : P2 · **Certitude** : Possible (mécanisme établi, non reproduit) · **Statut** : Corrigé.
- **Emplacement** : `explorer_thumbnails_qt.py` → `_ElevatedRun.start` (fichier de résultat créé par `tempfile.mkstemp` dans `%TEMP%` de l'utilisateur, chemin passé en ligne de commande) ; `explorer_thumbnails.py` → `run_elevated_command` (`open(result_path, "w")`).
- **Constat** : le process administrateur ouvre en écriture, en le vidant, un chemin fourni par le process non administrateur, dans un dossier que l'utilisateur contrôle. `open` suit les liens. Un programme malveillant qui tourne sous le compte de l'utilisateur peut, entre la création du fichier et son écriture (le temps que l'utilisateur réponde à l'autorisation de Windows), le remplacer par un lien vers un fichier protégé : le process administrateur vide ce fichier et y écrit le JSON du résultat.
- **Impact** : écrasement d'un fichier protégé avec les droits administrateur. Utile surtout quand un utilisateur standard saisit le mot de passe d'un administrateur, et quand MosaicView lui-même est dans un dossier protégé (sinon le programme malveillant pourrait plus simplement modifier MosaicView, voir V6).
- **Correction** : `run_elevated_command` écrit par `_open_result_file`, qui ouvre le fichier existant sans suivre de lien (`FILE_FLAG_OPEN_REPARSE_POINT`, jamais de création, sans partage pendant l'écriture) et le refuse s'il n'est plus le fichier vide créé par l'application : lien ou jonction, plusieurs noms (lien physique), non vide, ou vrai chemin (`GetFinalPathNameByHandleW`) différent du chemin donné, ce qui couvre un dossier du chemin remplacé par une jonction. Les deux chemins sont comparés sous leur forme longue : le dossier temporaire est souvent donné sous sa forme abrégée (`PROPRI~1`). Un refus n'empêche pas l'installation : l'application n'affiche alors que le code de sortie. Vérifié sur la machine de l'utilisateur (fichier créé par `mkstemp` accepté, rempli, absent, lien physique, lien symbolique, jonction sur un dossier et dossier refusés, fichier visé intact) ; tests `tests/test_thumbnails_result_file.py`.

### V2 · La 7z.dll installée peut vieillir sans limite

- **Priorité** : P2 · **Certitude** : Confirmed (code lu) · **Statut** : Corrigé (seule partie corrigeable).
- **Emplacement** : `explorer_thumbnails_qt.py` → `offer_update_on_startup` (clé `explorer_thumbnails_offered`) ; `explorer_thumbnails.install`.
- **Constat** : la 7z.dll copiée dans `Program Files\MosaicView\Thumbnails` décompresse les CBR et CB7 téléchargés à l'affichage de leur dossier, sans que l'utilisateur les ouvre. Elle n'est remplacée que par « Mettre à jour les vignettes », proposé une seule fois par version au démarrage : après « Plus tard », plus rien ne le rappelle. Si MosaicView est supprimé (application portable) sans désactiver les vignettes, la DLL et la 7z.dll restent déclarées et chargées indéfiniment, sans aucune mise à jour possible.
- **Impact** : une faille corrigée dans 7-Zip (mise à jour 26.06 de la 1.11.0, par exemple) reste exploitable par un simple fichier présent dans un dossier affiché.
- **Correction** : `_offer_update` propose la mise à jour à chaque démarrage tant que `status()` rend `OUTDATED`, quel que soit le fichier qui diffère (décision de l'utilisateur) ; la clé de configuration `explorer_thumbnails_offered` n'est plus lue ni écrite. Mode d'emploi (`help.explorer_thumbnails_content`) mis à jour en conséquence.
- **Correction de l'audit** : le mode d'emploi demandait déjà de désactiver les vignettes avant de supprimer MosaicView (« désactivez les vignettes avant de le supprimer ») ; rien à y ajouter. Un MosaicView supprimé sans cette désactivation laisse toujours sa 7z.dll en place, ce que le programme ne peut pas empêcher.

### V3 · Mémoire réservée d'après une taille annoncée, avant toute lecture

- **Priorité** : P3 · **Certitude** : Confirmed (reproduit) · **Statut** : Corrigé.
- **Emplacement** : `cbz_reader.cpp` → `read_packed_member` (`packed(member.m_comp_size)`, membres bzip2 et LZMA).
- **Constat** : la taille compressée annoncée par un membre ZIP64 (jusqu'à 1 Go) était réservée et remplie de zéros avant la lecture, sans être comparée à la taille du fichier : miniz ne la contrôle que hors ZIP64 (`mz_zip_reader_read_central_dir`). Reproduit : un CBZ de 797 octets annonçant 900 Mo faisait engager 909 Mo au process qui fabrique la miniature. La DLL en tirait de plus une vignette, alors que MosaicView refuse ce fichier (`zipfile` : « Overlapped entries »). L'Explorateur peut fabriquer plusieurs miniatures en même temps.
- **Correction de l'audit** : le constat citait aussi `tar_reader.cpp` → `read_tar_cover` (`cover.resize(length)`). Ce chemin n'est pas atteignable : `TarParser::list` vérifie déjà, comme `tarfile`, que le dernier octet des données de chaque membre est dans le fichier, et refuse l'archive sinon (vérifié sur un CBT piégé : 8 Mo engagés, avant comme après).
- **Correction** : `read_packed_member` refuse le membre (`MemberRead::Failed`, l'erreur de `zipfile`) quand ses données annoncées dépassent ce qui reste du fichier après leur position, avant toute réservation. Vérifié avec la DLL d'avant et celle d'après sur le CBZ piégé (909 Mo → 8 Mo, plus de vignette, comme MosaicView) et sur un témoin ZIP64 sain (vignette identique) ; `cases_zip_bzip2_lzma.py`, `cases_cbt_cb7.py`, `cases_cbr.py` et `cases_name_limits.py` sans écart.

### V4 · CB7 ou CBR solide : décompression sans limite de ce qui précède la couverture

- **Priorité** : P3 · **Certitude** : Confirmed (reproduit) · **Statut** : Corrigé.
- **Emplacement** : `sevenzip.cpp` → `Archive::stream` / `ExtractCallback` (`SetCompleted` ne faisait rien).
- **Constat** : dans une archive solide, extraire la couverture oblige 7-Zip à décompresser tous les membres qui la précèdent dans le même bloc. Rien ne bornait ce volume, alors que les CBT compressés ont `kMaxDecompressedTar`. Reproduit : un CB7 de 2 Mo et un CBR de 390 Ko, avec 9 Go de remplissage avant la couverture dans le même bloc solide, étaient entièrement décompressés (21 s et 5,5 s) ; quelques Mo suffisent pour des dizaines de Go, donc pour de longues minutes.
- **Correction** : `ExtractCallback::SetCompleted` arrête l'extraction (`E_ABORT`) au-delà de `kMaxDecompressedArchive` (8 Go, `mv_limits.h`, même valeur que `kMaxDecompressedTar`, décidée par l'utilisateur) : pas de vignette. Vérifié avec la DLL d'avant et celle d'après : CB7 et CBR à 9 Go sans vignette (arrêt à 8 Go, environ 18 s pour un CB7, 5 s pour un CBR), témoins à 1 Go avec la même vignette ; scripts d'essai des formats sans écart. Un vrai CB7 ou CBR dont la couverture viendrait après plus de 8 Go de données dans son bloc n'aurait plus de vignette (jamais une autre page), cas sans exemple réel connu.

### V5 · DjVu : la taille entière du fichier est réservée

- **Priorité** : P3 · **Certitude** : Possible (dépend de l'allocateur de Windows) · **Statut** : Non corrigé (décision de l'utilisateur).
- **Emplacement** : `djvu_cover/src/lib.rs` → `SparseFile::new` (`alloc_zeroed` de la taille du fichier, jusqu'à `kMaxDjvuFile`, 4 Go).
- **Constat** : la mémoire physique n'est utilisée que pour les parties lues, mais le bloc entier compte dans la mémoire engagée de Windows. Pour un très gros document, cela peut faire échouer d'autres programmes pendant la fabrication de la miniature. Il faut un vrai fichier de cette taille : pas de piège en quelques Ko.
- **Piste de correction** : abaisser `kMaxDjvuFile` à la taille des plus gros documents réels, ou réserver sans engager.

### V6 · Limite connue : l'étape administrateur fait confiance à des fichiers modifiables par l'utilisateur

- **Priorité** : P2 · **Certitude** : Confirmed (architecture) · **Statut** : Non corrigé (limite d'une application portable).
- **Constat** : MosaicView est relancé en administrateur depuis son propre emplacement (souvent « Téléchargements » ou un dossier de l'utilisateur), et `install()` copie dans Program Files la DLL lue par `resource_path`, qui est en ONE FILE un dossier temporaire de l'utilisateur. Un programme malveillant qui tourne sous ce compte peut modifier ces fichiers avant la copie : sa DLL serait installée dans Program Files et chargée pour tous les comptes.
- **Raison** : sans installateur qui place MosaicView dans un dossier protégé, le programme relancé en administrateur est lui-même modifiable ; aucun contrôle fait par ce programme ne peut y remédier.

## Points vérifiés sans problème

- Compteurs de références COM, fabrique statique, aucune exception transmise à Windows (`GetThumbnail` dans un `try`).
- 7z.dll chargée seulement depuis le chemin écrit dans HKLM, chemin complet exigé (`load_7z`).
- Décodeurs d'image limités aux formats de MosaicView, format jugé sur le contenu ; dimensions contrôlées avant le décodage des pixels (`make_thumbnail`).
- Rendus PDF : au plus quatre fils en même temps, délai de 30 s, DLL gardée chargée tant qu'un fil travaille (`render_pdf_cover`).
- Dossier Program Files demandé à Windows, jamais lu dans une variable d'environnement ; fournisseur précédent rétabli à la désactivation ; seules `install` et `uninstall` acceptées par le process administrateur.

## Décisions de l'utilisateur

- V3 et V4 : à corriger, avec une limite de 8 Go pour V4.
- V1 : à corriger.
- V2 : proposer la mise à jour à chaque démarrage tant que les vignettes installées ne sont pas à jour, quel que soit le fichier qui diffère.
- V5 : ne pas corriger (risque jugé faible : il faut un vrai document de grande taille).

# Audit 16 — Documents DjVu (version 1.11.4)

- **Période** : décembre 2026 (version 1.11.4 non publiée).
- **Objet** : la lecture des documents DjVu, arrivée en 1.11.3 (`djvu_book.py`, décodeur djvu-rs 0.46.0 dans le process de l'application) et ses appelants : ouverture d'un document (`archive_members`, `archive_loader`), aperçu et nombre de pages de la Bibliothèque (`library_window`, `library_db`), lot DjVu → CBZ (`batch_dialogs_qt._run_djvu_conversion`), vignette de l'Explorateur (règle « même page que MosaicView »).
- **Angle** : djvu-rs tourne dans le process de MosaicView, contrairement à PyMuPDF. Recherchés : ce qu'un document piégé ou simplement très grand peut coûter (mémoire, plantage de l'application, autre panneau compris), et les pages réelles que MosaicView ne sait pas lire.
- **Méthode** : lecture complète de `djvu_book.py`, lecture ciblée du lot DjVu → CBZ et des appels dans la Bibliothèque. Essais sans Qt, hors suite de tests : documents fabriqués par `tests/djvu_builder.py` (une page qui annonce de grandes dimensions, fond JPEG réduit 12 fois comme dans un vrai DjVu), lus par `DjvuBook` dans un process enfant limité en mémoire (job Windows), mémoire maximale mesurée ; vignette de l'Explorateur obtenue par `harness.exe` sur la DLL livrée. Le fuzzing de l'audit 12 couvrait déjà les documents abîmés (erreurs imprévues, arrêts internes).

## Résultat

| Niveau | Constats | Corrigés | Non corrigés |
|---|---|---|---|
| P2 | 1 (D1) | 1 (D1) | — |
| P4 | 1 (D2) | 1 (D2) | — |

## Constats

### D1 · Pages de plus de 67 millions de pixels illisibles

- **Priorité** : P2 · **Certitude** : Confirmed (reproduit) · **Statut** : Corrigé.
- **Emplacement** : `djvu_book.py` → `DjvuBook._render` (`djvu_page.render()`, rendu de la page entière).
- **Constat** : djvu-rs refuse de rendre en une fois une page de plus de 67 108 864 pixels (8192 × 8192, image RGBA de 256 Mo) : arrêt interne « range end index … out of range for slice of length 0 », quelle que soit la mémoire libre (essai avec 8 Go permis : 8192 × 8192 lue, 8200 × 8200 refusée). Une page A3 scannée à 600 dpi (7016 × 9921, 69,6 millions de pixels) dépasse ce seuil ; la limite de MosaicView est d'un milliard de pixels.
- **Impact** : une telle page est refusée (cadre rouge, message incompréhensible tiré de djvu-rs) ; un lot DjVu → CBZ ne convertit pas le document (source gardée, erreur listée : aucune perte). L'aperçu de la Bibliothèque (`DjvuBook.cover`) et la vignette de l'Explorateur, rendus à taille réduite, réussissent sur ces pages : ils montrent une couverture que MosaicView n'ouvre pas, ce que la règle « même page que MosaicView » interdit (vérifié sur une page de 9000 × 9000 : miniature faite par la DLL, `first_page` refusé).
- **Piste de correction** : au-delà du seuil, rendre la page par bandes horizontales (`render(region=(0, y, largeur, hauteur_de_bande))`, API de djvu-rs) assemblées dans l'image finale. Vérifié : pixels identiques au rendu entier, sur un fond détaillé agrandi, pour des bandes de 777, 1000 et 4096 lignes. Rien à changer dans la DLL : elle rend déjà à la taille de la miniature. Conséquence à accepter : une page jusqu'au milliard de pixels devient lisible, avec la mémoire que cela demande (environ 3 Go pour l'image RGB finale), comme pour une image ordinaire à la même limite.
- **Correction** : `DjvuBook._render_rgb` rend la page entière jusqu'à `_MAX_RENDER_PIXELS` (8192 × 8192), au-delà par bandes horizontales d'au plus autant de pixels. Les bandes se découpent dans l'orientation d'affichage de la page : pour une page tournée d'un quart de tour (drapeaux 5 ou 6 du bloc INFO), largeur et hauteur sont échangées. Le découpage dans l'orientation d'origine donnait une image fausse, sans aucune erreur. djvu-rs ne donne pas cette orientation en Python : `_oversized_pages`, qui parcourt déjà les en-têtes des blocs, garde le premier bloc INFO de chaque page, celui que lit djvu-rs (`_displayed_size`). La page est refusée comme avant plutôt que rendue de travers dans trois cas : les pages du fichier ne correspondent pas à celles de djvu-rs, les dimensions du bloc INFO ne sont pas celles de djvu-rs, ou un rendu réduit (environ 512 pixels de côté) contredit l'orientation lue. Vérifié hors de la suite : lecture identique octet pour octet au rendu entier pour les quatre orientations, en abaissant le seuil ; pages réelles de 9000 × 9000 et de 12000 × 7000 tournées dans les deux sens, lues en 15 à 16 s. Tests : `test_page_beyond_the_single_render_limit_is_rendered_in_bands` (quatre orientations, page couleur et page noir et blanc) et `test_page_in_bands_whose_orientation_is_unknown_is_refused` (`tests/test_djvu_book.py`).
- **Constat annexe, corrigé** : l'aperçu de la Bibliothèque (`DjvuBook._render_cover`) et la vignette de l'Explorateur (`djvu_cover/src/lib.rs`, qui le copie) calculaient la taille du rendu réduit d'après les dimensions non tournées. Or `render(size=…)` attend la taille dans l'orientation d'affichage. Pour une page tournée d'un quart de tour, l'image était donc écrasée : une page de 77 × 120 donnait un aperçu de 120 × 77. Correction : la taille se calcule sur les dimensions affichées, `_info_display_size` côté Python et `display_width`/`display_height` de djvu-rs côté DLL. Quand le bloc INFO de la page est introuvable, l'aperçu prend l'orientation d'un rendu réduit (`_probe_shape`) plutôt que d'écraser la page. Vérifié : à taille réelle, l'aperçu est identique à la page lue dans les quatre orientations. `cases_djvu.py` compare désormais la DLL à `DjvuBook.cover` lui-même, et non plus à une copie du calcul ; avec 9 documents tournés ajoutés, il trouve 0 écart sur 1 521 documents. DLL recompilée. Tests : `test_cover_of_a_rotated_page_keeps_the_orientation_of_the_page` et `test_cover_orientation_without_the_info_block_comes_from_a_reduced_render`.

### D2 · Document lu en entier en mémoire, sans limite de taille

- **Priorité** : P4 · **Certitude** : Confirmed (code lu) · **Statut** : Corrigé.
- **Emplacement** : `DjvuBook.__init__` (`djvu_rs.Document.open`), appelé aussi par la Bibliothèque pour compter les pages (`library_db`).
- **Constat** : djvu-rs charge tout le fichier en mémoire à l'ouverture, sans plafond. Il faut un vrai fichier de cette taille (pas de piège en quelques Ko) ; un DjVu fait d'ordinaire quelques dizaines de Mo.
- **Piste de correction** : aucune nécessaire ; éventuellement un refus au-delà d'une taille de fichier, comme la DLL (`kMaxDjvuFile`).
- **Décision** : d'abord laissé tel quel, puis corrigé, l'utilisateur ayant relevé l'écart avec la DLL des vignettes, qui ne fait pas de vignette au-delà de 4 Go. Les tailles d'un DjVu s'écrivent sur 4 octets : aucun vrai document ne dépasse 4 Go. La limite ne refuse donc que des fichiers fabriqués ou suivis d'octets en trop, et ne gêne aucun utilisateur ; la recommandation de ne rien changer reposait sur l'idée fausse qu'elle pourrait refuser un vrai gros document.
- **Correction** : `djvu_book.MAX_DOCUMENT_SIZE` (4 Gio, valeur de `kMaxDjvuFile`) : au-delà, `DjvuBook` lève `ArchiveListRefusedError` avant que djvu-rs lise le fichier, avec la raison « taille > limite » en octets, affichée « fichier trop volumineux (taille, au-delà de 4 Go) » dans la langue du moment (`read_errors.read_error_text`). Le refus vaut pour l'ouverture, la Bibliothèque et la conversion en lot. Commentaire de `kMaxDjvuFile` mis à jour, DLL recompilée. Tests (`tests/test_djvu_book.py`) : refus juste au-delà de la limite, ouverture juste à la limite, raison affichée ; limite identique à celle de `mv_limits.h`.

## Points vérifiés sans problème

- Mémoire épuisée pendant un rendu : djvu-rs échoue proprement et la page est refusée, sans plantage du process (essai limité à 2 Go). Les arrêts internes de djvu-rs (`PanicException`) deviennent un refus (`_guarded`).
- Mémoire d'une page au seuil (8192 × 8192) : 783 Mo au plus pour la lecture et l'encodage en PNG.
- Blocs plus grands que leur page refusés avant le rendu (`_oversized_pages`) ; nombre de blocs examinés plafonné.
- Lot DjVu → CBZ : une page refusée empêche la validation du CBZ (`_IncompleteCbz`), le document d'origine n'est jamais supprimé ; source vérifiée inchangée avant suppression.

## Décisions de l'utilisateur

- D1 : corrigé (rendu par bandes).
- Aperçu écrasé des pages tournées (constat annexe de D1) : corrigé, dans MosaicView et dans la DLL.
- D2 : corrigé (refus des fichiers DjVu de plus de 4 Go, comme la DLL des vignettes).

---

# Audit 17 — Livres MOBI et AZW3 (version 1.11.4)

- **Période** : décembre 2026 (version 1.11.4 non publiée).
- **Objet** : la lecture des livres MOBI et AZW3, arrivée en 1.11.2 (`mobi_book.py`, sans bibliothèque externe, dans le process de l'application) et sa copie dans la DLL des vignettes de l'Explorateur (`mobi_reader.cpp`).
- **Angle** : ce qu'un livre piégé, de petite taille, peut coûter à MosaicView (temps de calcul, mémoire). Les livres abîmés au hasard sont déjà couverts par le fuzzing de l'audit 12 et par `cases_mobi.py`.
- **Méthode** : lecture complète de `mobi_book.py`, lecture ciblée des budgets de travail de la DLL (`spend`, `kMaxMobiWork`). Essais sans Qt, hors suite de tests : livres fabriqués par `tests/mobi_builder.py` et l'aide `kf8_part` de `tests/test_mobi_book.py`, ouverts par `MobiBook` et chronométrés à plusieurs tailles, pour mesurer comment la durée grandit.

## Résultat

| Niveau | Constats | Corrigés | Non corrigés |
|---|---|---|---|
| P2 | 1 (M1) | 1 (M1, EPUB compris) | — |
| P3 | 1 (M2) | 1 (M2) | — |

## Constats

### M1 · Recherche des images du texte en temps quadratique : un petit livre bloque son ouverture pendant des heures

- **Priorité** : P2 · **Certitude** : Confirmed (reproduit) · **Statut** : Corrigé.
- **Emplacement** : `mobi_book.py` → `_RECINDEX_RE` (MOBI6, `MobiBook._load`) et `_IMAGE_TAG_RE` (KF8, `_kf8_references`, `_url_references`).
- **Constat** : les deux expressions commencent par `<img` puis avancent jusqu'au prochain `>` (`[^>]*?`) en cherchant l'attribut. Dans un texte fait de `<img ` répétés sans aucun `>`, chaque début de balise parcourt tout le reste du texte : la durée grandit comme le carré de la taille. Mesuré : 10 Ko de texte, 0,25 s ; 20 Ko, 0,9 s ; 40 Ko, 3,7 s, pour un MOBI6 comme pour un AZW3. Par extrapolation (taille × 10, durée × 100) : 400 Ko de texte, 6 min environ ; 4 Mo, une dizaine d'heures. Le texte est compressé dans le livre : un fichier de moins d'un Mo suffit.
- **Impact** : l'ouverture du livre ne se termine pas. Le fil de travail occupe un cœur du processeur, et le panneau reste en chargement. L'interface reste réactive : la recherche laisse travailler les autres fils, vérifié par un fil qui n'a jamais attendu plus de 0,02 s pendant une recherche de 3,7 s. Le scan de la Bibliothèque, son aperçu, les lots (conversion, vérification des extensions) restent bloqués sur ce fichier. À la fermeture, MosaicView ne peut pas arrêter ce travail : la sortie forcée est notée dans le journal des erreurs, comme prévu (`stop_running_qthreads`). La DLL des vignettes n'est pas concernée : sa recherche est bornée par `kMaxMobiWork`, au-delà duquel elle ne fait pas de vignette.
- **Même défaut dans l'EPUB (hors périmètre de cet audit)** : `archive_names.epub_reading_order` cherche les images avec la même expression, et les entrées du sommaire (`<itemref … idref`) avec une expression de même forme. Le texte d'un EPUB est compressé par le ZIP, bien plus fortement : un EPUB de 619 octets bloque 22 s, et la durée est multipliée par 4 chaque fois que le texte double (1,4 s, 5,4 s, 21,8 s). Un EPUB de quelques Ko bloquerait des jours. Ce défaut touche l'ouverture de tout EPUB, d'où qu'il vienne. La DLL des vignettes est protégée par son budget (`epub_order.cpp`).
- **Piste de correction** : remplacer ces recherches par un parcours en temps linéaire qui rend exactement les mêmes résultats : repérer chaque début de balise, puis le `>` suivant une seule fois. Dès qu'il n'y a plus de `>`, aucune balise ne peut plus se terminer : arrêt. Le nouveau parcours serait comparé à l'expression actuelle sur des milliers de textes tirés au hasard, pour garantir le même ordre des pages. La DLL n'a rien à changer. Autre voie, plus simple : un budget de travail comme celui de la DLL, avec l'ordre des enregistrements (MOBI) ou des noms (EPUB) au-delà. Mais un vrai livre très long pourrait alors perdre son ordre de lecture.
- **Correction** : nouveau module `tag_search.py` (`TagSearch`), qui rend exactement le résultat de `re.findall` pour les motifs de la forme `<(?:\w+:)?NOM\b[^>]*?ATTRIBUT` (premier attribut), `[^>]*ATTRIBUT` (dernier, `last=True`) ou `[^>]*>` (balise entière). Il repère les débuts de balise par une expression qui ne lit que leur nom. La fin de chaque balise et l'attribut sont cherchés une seule fois, avec un mémo du dernier résultat : un passage du texte déjà parcouru n'est jamais relu. Il remplace les cinq recherches : `_IMAGE_TAGS` et `_RECINDEX_TAGS` (`mobi_book.py`, ex-`_IMAGE_TAG_RE` et `_RECINDEX_RE`), `_EPUB_ITEMS`, `_EPUB_ITEMREFS` et `_EPUB_IMAGE_TAGS` (`archive_names.py`). Celle des entrées du manifeste (`<item …>`) était aussi quadratique sans `>` : relevée pendant la correction. Vérifications hors suite :
  - environ 2 millions de textes tirés au hasard, morceaux délicats et balises presque correctes abîmées, comparés au motif d'origine pour les cinq recherches : aucun écart ;
  - textes piégés : 40 Ko en 0,03 s au lieu de 3,7 s ; l'EPUB de 619 octets en 0,06 s au lieu de 22 s ; 40 Mo en 15 à 23 s, durée proportionnelle à la taille ;
  - texte de livre ordinaire de 9 Mo avec 2 000 images : 0,062 s, contre 0,060 s avec `re` ;
  - `cases_mobi.py` (41 cas fabriqués et 2 500 livres abîmés) et `cases_epub.py` (28 cas) : la DLL et MosaicView choisissent toujours la même page.
  
  DLL recompilée : seul un commentaire qui citait l'ancien nom a changé. Tests : `tests/test_tag_search.py`, avec la comparaison au motif d'origine sur des textes à graine fixe et des fichiers piégés ouverts en moins de 5 s.

### M2 · Travail répété : flux SVG relus à chaque renvoi, réassemblage des fragments par copies successives

- **Priorité** : P3 · **Certitude** : Confirmed (reproduit) · **Statut** : Corrigé.
- **Emplacement** : `MobiBook._url_references` (renvoi `kindle:flow`) et `MobiBook._assemble`.
- **Constat** :
  - Chaque balise qui renvoie à un dessin SVG à part (`kindle:flow:XXXX`) relance la recherche dans tout ce flux, sans garder le résultat. Mesuré, pour un flux de 4 Mo : 500 renvois, 3 s ; 1 000, 5,2 s ; 2 000, 9,3 s. La durée grandit comme le nombre de renvois × la taille du flux : 100 000 renvois vers un flux de 60 Mo prendraient environ une heure.
  - Chaque fragment inséré dans un squelette recopie tout le document en cours, même un fragment vide. Mesuré, avec 3 000 fragments vides : squelette de 1 Mo, 0,25 s ; 4 Mo, 1 s ; 16 Mo, 3,7 s. 100 000 fragments dans un squelette de 64 Mo prendraient environ 8 min.
- **Impact** : même effet que M1, mais il faut un fichier plus gros (texte de plusieurs dizaines de Mo, compressé) pour atteindre des durées gênantes. La DLL borne ces deux travaux (`spend` dans `mobi_reader.cpp`).
- **Piste de correction** : garder le résultat de chaque flux (même résultat à chaque renvoi) ; réassembler un document par une liste de morceaux joints une seule fois, au lieu de copies successives. Les deux gardent exactement le même ordre des pages.
- **Mesure fausse, relevée pendant la correction** : les 3,7 s du livre à 3 000 fragments vides dans un squelette de 16 Mo ne venaient pas du réassemblage, mais de la décompression des 16 Mo de texte (PalmDOC, octet par octet). Ce temps est proportionnel à la taille du texte, comme pour un vrai livre de cette taille : ce n'est pas un défaut. Le réassemblage n'en prenait qu'une petite part, et il n'est coûteux qu'avec des fragments non vides insérés en tête d'un long squelette : 1 Mo et 2 000 fragments d'un octet, 1,3 s ; à l'échelle de plusieurs index, des heures.
- **Correction** :
  - un flux à part n'est suivi qu'à son premier appel (`flows_read` dans `_kf8_references`) : `_pages` ne garde que la première apparition d'une image, les appels suivants n'ajoutaient donc rien à l'ordre. 2 000 renvois vers un flux de 4 Mo : 0,97 s au lieu de 9,3 s, et la durée ne dépend plus du nombre de renvois ;
  - le document est complété en place (`bytearray`), un fragment vide n'est plus inséré, et les octets déplacés par les insertions sont comptés : au-delà de `_MAX_ASSEMBLY_MOVES` (1 Gio), les index sont jugés abîmés et l'ordre du texte brut prend le relais, comme pour un index illisible. Un vrai livre déplace quelques Mo. Ce plafond est au-dessus du budget de la DLL (`kMaxMobiWork`), qui compte au moins autant pour la même insertion : quand MosaicView passe à l'ordre du texte brut, la DLL ne fait pas de vignette, jamais une autre page ;
  - `cases_mobi.py` (41 cas fabriqués, 2 500 livres abîmés) : la DLL et MosaicView choisissent toujours la même page. DLL inchangée : elle gardait déjà le résultat de chaque flux et bornait le réassemblage.
  
  Tests : `test_kf8_flow_called_many_times_is_read_once`, `test_kf8_fragments_too_costly_to_insert_fall_back_to_the_raw_text_order`, `test_kf8_empty_fragments_cost_nothing_to_insert` (`tests/test_mobi_book.py`).

## Points vérifiés sans problème

- Livre protégé par DRM : refusé (`ProtectedBookError`), dans la partie MOBI6 comme dans la partie KF8 d'un combo, jamais contourné.
- Table des enregistrements contrôlée (positions dans l'ordre, dans le fichier) ; enregistrements de structure limités à 1 Mo (`MAX_STRUCTURE_RECORD`), texte à 64 Mo (`MAX_BOOK_TEXT`), avec arrêt dès que le texte décompressé dépasse sa taille annoncée.
- Décompressions : PalmDOC contrôlée (distance, littéraux) ; HUFF/CDIC avec profondeur limitée (`_MAX_HUFF_DEPTH`), boucle d'une entrée sur elle-même détectée, sortie limitée à 1 Mo par enregistrement.
- Image lue limitée à `MAX_MEMBER_SIZE` ; image absente du livre (rangée dans le `.azw.res`) gardée comme page illisible (`MissingImageError`), jamais perdue.
- Index KF8 abîmés : repli sur l'ordre du texte brut, puis des enregistrements, sans exception imprévue.
- DLL des vignettes : toutes les recherches et le réassemblage comptent leurs étapes (`spend`, `kMaxMobiWork`), et la recherche des images d'un EPUB a son propre budget.

## Décisions de l'utilisateur

- M1 : corrigé, pour les livres MOBI et AZW3 et pour les EPUB.
- M2 : corrigé.
- Z1 et Z2 (fuzzing de contrôle, ci-dessous) : corrigés.
- GIF démesuré d'un livre MOBI (fuzzing de contrôle) : limite Q-1 de l'audit 12, acceptée.

## Fuzzing de contrôle après les corrections

- **Campagne** : cibles `zip` (CBZ et EPUB) et `mobi`, 300 s chacune, graine 231155118 : 18 567 et 16 584 entrées, aucune erreur imprévue, aucune entrée lente (au plus 0,23 s), 5 constats, tous des pics de mémoire. Aucun ne vient de `TagSearch` ni des corrections M1 et M2. Mémoire rendue à Windows dès la fin de la lecture (mesuré : 11 Mo avant, 4 115 Mo au pic, 11 Mo après).
- **Livre MOBI (1 constat)** : GIF qui annonce une image de 7176 × 45128 pixels ; limite Q-1 de l'audit 12, acceptée.
- **Z1 · Taille compressée annoncée au-delà du fichier (1 constat, P3)** — **Statut** : Corrigé.
  - **Constat** : zipfile réserve d'un coup la taille compressée annoncée avant de lire un membre (lecture du fichier de cette taille). Un EPUB de quelques Ko dont un membre annonce 2 Go en faisait réserver 1 à 2 Go. Le contrôle de zipfile (« Overlapped entries ») se fonde sur la position du membre suivant : la position absurde d'un autre membre le désactive. La DLL des vignettes refusait déjà ce membre.
  - **Correction** : `archive_names.check_zip_member_in_file`, appelée avant chaque lecture entière d'un membre (`archive_members._zip_info_read`, `epub_reading_order`, couverture EPUB de la Bibliothèque) : données annoncées au-delà de la fin du fichier → `BadZipFile` « Truncated member », page illisible « fichier incomplet », comme dans la DLL. Fichier du constat : plus aucune réservation. Comparaison avec la DLL (`cases_epub.py`, `cases_zip_bzip2_lzma.py`) : aucun écart. Tests : `test_member_whose_data_goes_beyond_the_file_is_refused_before_reading`, `test_member_within_the_file_is_still_read` (`tests/test_archive_member_reading.py`).
- **Z2 · Dictionnaire LZMA démesuré (3 constats, P3)** — **Statut** : Corrigé.
  - **Constat** : un membre ZIP compressé en LZMA annonce dans son en-tête la taille du dictionnaire de son décodeur, que Python réserve en entier avant de décompresser. Un CBZ de quelques Ko qui annonce 4 Go en fait réserver 2 à 4 Go, le temps de lire la page. La DLL ramène déjà ce dictionnaire à la taille du membre (`read_packed_member`) : mêmes octets produits, aucune donnée ne remontant avant le début du membre.
  - **Correction** : toute lecture d'un membre ZIP passe par `archive_names.read_zip_member` / `open_zip_member` (lecteur commun, EPUB, détection du format, Bibliothèque, recompression, import de métadonnées, écriture du ComicInfo.xml depuis la Bibliothèque). Un dictionnaire annoncé au-delà de 64 Mo (`_LZMA_DICTIONARY_KEPT`, le plus grand de 7-Zip par défaut) est ramené à la taille du membre, 64 Mo au moins ; en deçà, il est gardé. Une erreur de décompression levée par ce code devient une `BadZipFile`, comme celles de zipfile (erreur attendue, raison de page inchangée).
  - **Équivalence mesurée** sur des membres LZMA fabriqués au hasard puis abîmés, lus par zipfile et par `read_zip_member` : 16 000 membres (graines 1 à 4), 0 écart de contenu ni d'erreur. Deux variantes écartées : arrêter la sortie à la taille du membre (158 écarts sur 4 000 : « Corrupt input data » devenu erreur de CRC, page affichée altérée au lieu d'illisible) ; ramener tout dictionnaire à la taille du membre comme la DLL (3 écarts sur 12 000 : un membre abîmé que zipfile lit en entier, page altérée, devenait illisible, le décodage d'un membre abîmé pouvant dépasser sa taille).
  - **Tests** (`tests/test_archive_member_reading.py`) : `test_lzma_members_are_read_exactly_as_zipfile_reads_them` (dictionnaire normal, 4 Go, 1 Go), `test_lzma_dictionary_beyond_64_mb_is_reduced`, `test_damaged_lzma_member_still_fails`.
