---
name: save-export
description: Enregistrement et écriture des CBZ, export vers un dossier, export des vignettes. Utiliser pour file_operations_qt.py, converted_cbz.py, save_as_cbz, apply_new_names, thumbnail_export_qt.py.
---

# Sauvegarde et export CBZ — MosaicView

Toutes les opérations qui écrivent un fichier CBZ (ou exportent des pages en dehors d'une archive) sont regroupées dans un seul fichier : `modules/qt/file_operations_qt.py`. Cinq fonctions publiques (dont `apply_new_names`, qui couvre deux cas), une chaîne de validation asynchrone partagée, et une dizaine de dialogues non-modaux dédiés.

## Les 5 fonctions publiques

| Fonction | Déclenchée quand | Résultat |
|---|---|---|
| `save_as_cbz(parent, canvas, callbacks)` | Archive ouverte (CBZ ou autre format), **modifiée ou non**, même vidée de tous ses fichiers (après la question « BD vide »), "Enregistrer sous" (menu Fichier, menu contextuel) ; aussi l'icône Enregistrer (`apply_save`, skill `icon-toolbar`) en mode « Enregistrer sous » — mode par défaut sur un CBZ non modifié | Nouveau fichier CBZ écrit depuis l'état en mémoire (modifications comprises), ancien optionnellement supprimé — sauf si le fichier choisi est le fichier ouvert (voir "Pièges") |
| `save_selection_as_cbz(parent, callbacks, canvas=None)` | Sélection non vide, "Enregistrer la sélection en CBZ" | Nouveau CBZ contenant uniquement les entrées sélectionnées |
| `save_selection_to_folder(parent, callbacks)` | Sélection non vide, "Exporter la sélection" | Toujours un dossier, une page ou plusieurs, bytes écrits sans conversion (avec la résolution de la page, `_bytes_with_entry_dpi`), chaque fichier par `_write_file_safely` (voir « Export vers un dossier ») ; pages exportées = celles sélectionnées au lancement (`launch_pages`, gardées par objet, dans l'ordre du document au moment d'écrire), jamais la sélection du moment où le dossier est choisi (`tests/test_deferred_file_choices.py`) |
| `create_cbz_from_images(parent, canvas, callbacks, on_complete=None)` | Pas d'archive ouverte, images chargées, "Créer une archive CBZ" ; aussi « Oui » à la fermeture d'images modifiées (skill `file-close`) | Nouveau CBZ à partir d'images isolées |
| `apply_new_names(parent, canvas, callbacks, on_complete)` | Ctrl+S, menu Fichier ou icône Enregistrer : « Enregistrer » (`labels.apply_save_cbz`, CBZ modifié), « Convertir en CBZ » (BD ouverte dans un format de `archive_names.CBZ_CONVERTIBLE_EXTS`, modifiée ou non ; règle d'activation `menubar_qt.file_command_states`, skill `menu-bar`) ; aussi « Enregistrer et fermer » (skill `file-close`) | Écrase le `.cbz` existant, **ou** convertit la BD → nouveau `.cbz` |

Tous les points d'entrée sont câblés dans `menubar_callbacks_qt.py` vers des méthodes de `PanelWidget` (`_save_as_cbz`, `_save_selection_as_cbz`, `_save_selection_to_folder`, `_create_cbz_from_images`, `_apply_new_names`, dans `panel_widget.py`), elles-mêmes appelées depuis la barre de menu, la colonne d'icônes et/ou le menu contextuel selon la fonction, ainsi que par le flux de fermeture (`create_cbz_cb`/`apply_new_names_cb`, skill `file-close`). Toutes passent `self._file_op_callbacks()` comme `callbacks`.

## State du panneau — toujours `callbacks["state"]`, jamais le singleton

`PanelWidget._file_op_callbacks()` fournit `"state": self._state`. Chaque fonction publique le lit en tête (`state = callbacks.get("state") or _state_module.state`, le singleton n'étant qu'un repli pour un appelant qui ne le fournirait pas) puis **propage ce `state` local partout** : `_check_no_ico(parent, state)`, `_check_no_video(parent, state)`, les lambdas de la chaîne de validation, et `_write_apply_new_names(parent, canvas, callbacks, _done, state)`.

**Why** : ces fonctions s'exécutent souvent en différé — appelées par un dialogue de fermeture non modal, ou poursuivies après les dialogues non modaux de la chaîne de validation. Pendant ce temps l'utilisateur peut cliquer dans l'autre panneau, ce qui repointe le singleton `modules.qt.state.state` (voir skill `panels`). Relire le singleton à ce moment-là fait écrire le fichier de l'autre panneau, puis fermer le premier sans l'avoir sauvegardé. Garde-fou : `tests/test_check_no_deferred_singleton.py` (scan AST) échoue sur toute lecture de `_state_module.state` dans ce fichier qui n'est ni `x or _state_module.state` ni dans un `if state is None:`.

## Où lire la suite

Le détail est dans des fichiers annexes de ce dossier. **Avant de modifier du code, lire en entier l'annexe du sujet concerné.**

| Annexe | À lire pour | Sections et passages cités ailleurs |
|---|---|---|
| `validation.md` | Questions posées avant d'enregistrer, fenêtres de ce fichier | « Vérifications pré-sauvegarde communes », « Pages altérées », « Dialogues Qt dédiés » |
| `ecriture.md` | Écrire un CBZ, remplacer un fichier, temporaires, place libre, commentaire d'archive, DPI | « Écriture effective du ZIP », `cbz_members`, « Commentaire d'archive », « Verrou du document pendant l'écriture », `replace_file_atomically`, `make_temp_path` |
| `suppression-original.md` | Supprimer l'ancien fichier après l'enregistrement, Corbeille | « Suppression qui sera définitive », « Relecture avant suppression de l'original » |
| `pieges.md` | **Toute modification d'une commande d'enregistrement** | « Pièges connus », « Le document a pu changer pendant ces confirmations », « Le fichier ouvert a pu être réécrit ailleurs », « Fichier traité par un lot » |
| `export.md` | Export vers un dossier, noms Windows, vignettes, choix du fichier | « Export vers un dossier », « Noms de fichiers écrits sur le disque », « Export des vignettes », « Choix du fichier » |

« Plus haut », « plus bas », « ci-dessus » ou « ci-dessous » peuvent désigner un passage d'un autre de ces fichiers : le retrouver par ce tableau. Une nouvelle information va dans l'annexe de son sujet, pas ici.

## Comment modifier

- **Ajouter une nouvelle validation pré-sauvegarde** : écrire une fonction `_ma_validation_qt(parent, ..., on_done)` suivant le pattern `on_done(True/False)`, l'ajouter à la liste passée à `_run_validation_chain` dans `save_as_cbz`/`create_cbz_from_images`/`apply_new_names`, et dans `save_selection_as_cbz`/`save_selection_to_folder` si elle concerne aussi une sélection (tous ces endroits, pas un seul, si la validation doit s'appliquer partout).
- **Changer le niveau de compression utilisé à la sauvegarde** : ne touche pas ce fichier — voir skill `zip-compression`, `zip_compression_kwargs(comp_level)` est déjà le point de passage central, appelé ici depuis `parent._zip_compression_config().get_zip_compression_level()`.
- **Changer le comportement de suppression de l'ancien fichier** : la suppression passe par `converted_cbz.reread_then_delete_source` (skill `batch-processing`, « Écrire, relire, supprimer »), qui met à la Corbeille par `utils.send_to_trash`, **seule implémentation de la mise à la Corbeille de l'application** (send2trash, repli sur `SHFileOperationW` avec `FOF_ALLOWUNDO`, jamais de suppression définitive à la place ; `OSError` si le fichier n'a pas été déplacé). Garde-fou : `tests/test_check_single_trash.py` échoue sur tout import de send2trash ou appel à `SHFileOperationW` hors d'`utils.py`. Utilisé par `save_as_cbz`/`_write_apply_new_names`, jamais appelé sans confirmation préalable de l'utilisateur (toujours derrière un `SaveSuccessDialog`/`on_done(True)`). Toute modification de la séquence se fait dans `converted_cbz.py`, jamais par une copie dans ce fichier (garde-fou `tests/test_check_atomic_file_writes.py`).
- **Ajouter un nouveau format source pour `apply_new_names`** (ex. un futur format d'archive) : l'extension entre dans `archive_names.CBZ_CONVERTIBLE_EXTS` (dérivée de `COMIC_EXTS`), liste unique lue par la branche de conversion de `_write_apply_new_names` et par la règle d'activation de « Convertir en CBZ » (menu Fichier, Ctrl+S, icône Enregistrer) : jamais une liste recopiée à l'un de ces endroits, la commande serait active sans rien convertir. Ajouter ses textes de confirmation s'ils diffèrent, comme pour le PDF (la branche demande un nouveau nom `.cbz`, refuse le nom du fichier ouvert lui-même — `_is_conversion_source`, `is_same_path`, message `messages.errors.convert_target_is_source` : il serait écrasé, puis « Supprimer l'original ? » supprimerait le fichier qu'on vient d'écrire —, écrit, propose suppression de l'original via `SaveSuccessDialog`).

## Références croisées

- `zip-compression` — `zip_compression_kwargs()`, réglage par panneau utilisé à chaque écriture ZIP de ce fichier.
- `icon-toolbar` — bouton Enregistrer (`apply_save`) : choisit parmi les fonctions publiques de ce fichier selon l'état du panneau, mode changé au clic droit.
- `renumbering` — `renumber_for_save` (`PanelWidget._renumber_for_save`), appelé depuis `DuplicateFilenameDialog` et `PageOrderDialog` quand l'utilisateur choisit "renuméroter".
- `create-ico` — `_check_no_ico`, blocage de sauvegarde tant qu'un `.ico` traîne dans la mosaïque.
- `animated-gif` — avertissement `_check_animated_gifs_qt` avant sauvegarde (les lecteurs de BD n'affichent que la première frame d'une image animée).
- `page-resize` — gestion du DPI à la volée dans `_write_zip_with_progress`.
- `explorer-select` — `_explorer_select()`, appelée par `_open_file_location` (lien des confirmations d'enregistrement).
- `canvas-overlay-progress` — mécanisme central de progression, utilisé par `_SavingOverlay` (texte « Sauvegarde X% »).
- `archive-image-loading` — le pendant lecture de la sécurité anti-évasion de chemin (Zip Slip à l'ouverture, `safe_join` couvrant ici seulement l'écriture vers un dossier).
- `temp-files` — **non utilisé** par les sauvegardes : leur fichier temporaire est créé à côté de la destination (`converted_cbz.write_cbz` ou `replace_file_atomically`, tous deux par `make_temp_path`), jamais dans `MosaicViewTemp` ; le ménage des temporaires abandonnés à côté des comics est `remove_stale_temp_files`, décrit plus haut.
- `config-storage` — la configuration et les macros sont écrites de façon atomique par `config_manager.write_json_atomically`, même principe que `replace_file_atomically` mais sans Qt.
- `mosaic-thumbnails` — piège du singleton `_state_module.state` partagé entre panneaux, à l'origine de la propagation explicite de `state` dans la chaîne de validation décrite plus haut.
- `undo-redo` — `mark_history_saved(state)`, appelée après chaque sauvegarde réussie pour que l'indicateur `modified` des snapshots corresponde au fichier écrit ; `mark_history_unsaved(state)`, sa contrepartie quand le CBZ écrit ne se relit pas (`_mark_save_unverified`).
- `file-close` — « Enregistrer et fermer » (`apply_new_names_cb`) et « Oui, créer un CBZ » (`create_cbz_cb(on_complete=...)`) : la fermeture attend la fermeture de la confirmation de sauvegarde.
