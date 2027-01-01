---
name: drag-and-drop
description: Glisser-déposer de la mosaïque (dans un panneau, entre panneaux, vers ou depuis l'Explorateur). Utiliser pour MosaicCanvas.dropEvent, _start_drag, drop_handler_qt.py.
---

# Drag & drop — MosaicView

La grille de vignettes (`MosaicCanvas`, voir skill `mosaic-thumbnails`) a **quatre flux de drag & drop distincts**, tous gérés par la même paire `dragEnterEvent`/`dropEvent` mais discriminés par le contenu du `QMimeData`. Il existe aussi des D&D **locaux et indépendants** ailleurs dans l'appli (réordonnancement de la colonne d'icônes, frames d'un GIF animé, lignes de la Bibliothèque) — voir tout en bas, ne pas les confondre avec celui-ci.

## Fichier clé

**`modules/qt/mosaic_canvas.py`** — tout le D&D de la mosaïque vit dans cette seule classe `MosaicCanvas` :
- `_start_drag()` — construit et lance le `QDrag` sortant.
- `dragEnterEvent` / `dragMoveEvent` / `dragLeaveEvent` / `dropEvent` — réception.
- `_calc_insert_visual()` / `_draw_drop_indicator()` / `_clear_drop_indicator()` — indicateur visuel (ligne rouge + triangles) de position d'insertion.
- `_reorder_items_after_drop()` — replace les `ThumbnailItem` existants sans tout recréer (évite un freeze de `render_mosaic()`).

Les callbacks appelés par `MosaicCanvas` sont câblés depuis **`modules/qt/panel_widget.py`** juste après la création du canvas dans `PanelWidget.__init__` (bloc `self._canvas._xxx_callback = ...`) — c'est là qu'il faut regarder pour comprendre *ce que fait* un drop, `mosaic_canvas.py` ne contenant que le mécanisme Qt bas niveau + la logique de réordonnancement intra-panneau.

## Les quatre flux

**Dans un sous-dossier, aucun flux n'est possible** : rien ne peut y être glissé (le clic gauche sur une page ne démarre rien) ni déposé (`MosaicCanvas.dragEnterEvent`/`dropEvent` refusent, `PanelWidget._handle_dropped_paths` ne fait rien). Voir skill `flatten-directories`, « Dans un sous-dossier ».

### 1. Réordonnancement intra-panneau (drag interne)

Glisser une ou plusieurs vignettes **à l'intérieur du même panneau** pour changer leur ordre.

- Mime type : `application/x-mosaicview-indices` (liste d'index réels séparés par des virgules).
- Toujours accompagné de `application/x-mosaicview-panel` (id Python du canvas source, `str(id(self))`) — sert à distinguer drop intra-panneau vs inter-panneaux dans `dropEvent`.
- **Bloqué si sous-dossiers présents** (`_has_subdirectory_structure_callback()` → `True`, c'est-à-dire un `orig_name` contient `/` : page rangée dans un dossier, ou dossier de l'archive, même vide) : le mime `-indices` n'est alors *pas* ajouté au `QMimeData`, seul `-panel` l'est. Résultat : pas d'indicateur rouge, pas de réordonnancement ; si l'utilisateur droppe quand même à l'intérieur du même panneau, `_warn_flatten_dnd_callback()` affiche un avertissement (`_WarnDialog`, clé `messages.warnings.drag_drop_disabled_in_subdirectory`).
- Le drop appelle `dropEvent` → branche `is_inter_panel == False` : retire les entrées de `st.images_data`, recalcule la position d'insertion dans la liste restante, réinsère, `sync_pages_in_xml_data`, déclenche `_renumber_after_drop_callback` (→ `PanelWidget._renumber_no_save`, voir skill `renumbering`) qui renumérote ou non selon `renumber_mode` du panneau (0=OFF ne fait rien, 1=auto, 2=simple — mêmes trois modes que le bouton dédié de la statusbar), recalcule `selected_indices` par **identité d'objet** (`id(e)`, pas par nom — la renumérotation a pu renommer les fichiers), `save_state_callback`, puis `_reorder_items_after_drop()` pour l'affichage.
- Les entrées non-image (fichiers non gérés en tant que page) ne participent jamais au réordonnancement — filtrées avant traitement.

### 2. Déplacement inter-panneaux (panel1 ↔ panel2)

Glisser des vignettes d'un panneau vers l'autre en split-view (voir skill `panels`).

- Détecté dans `dropEvent` en comparant l'id du mime `application/x-mosaicview-panel` reçu à `str(id(self))` du canvas cible (calcul de `is_inter_panel`).
- Nécessite `self._inter_panel_drop_callback` non `None` (câblé uniquement côté `PanelWidget`, jamais sur une mosaïque isolée).
- **Sous-dossiers = rejet dans les deux sens** :
  - Si la source a des sous-dossiers → pas de mime `-indices` → `dropEvent` cible rejette **sans avertissement** : c'est la source qui l'affiche, centré sur son panneau, en fin de `_start_drag()` (`result_action` = `IgnoreAction`). **Piège** : affiché par la cible, il désignait le mauvais panneau (celui où l'on dépose, alors que c'est la BD source qu'il faut aplatir). `_inter_panel_warn_shown` ne sert plus qu'au cas suivant.
  - Si la cible a des sous-dossiers (`_has_subdirectory_structure_callback()` de la cible) → même rejet, même signalisation à la source.
- Sinon, appelle `PanelWidget._on_inter_panel_drop(dragged_reals, insert_real, source_id)` (`panel_widget.py`) :
  1. Retrouve le `PanelWidget` source via `mw._all_panels()` en comparant `id(p._canvas)` à `source_id`. Ne déplace rien si une opération tourne sur l'un des deux documents (`operation_running`), ni si la cible charge une archive ou un PDF (`_replacing_load_in_progress`) : les pages restent dans le panneau source. **Piège** : déposées pendant un chargement, elles seraient renumérotées seules, retirées de la source, puis écrasées par les pages chargées, et l'historique de la cible garderait un état ne contenant qu'elles. Le flux entier (retrait de la source, insertion dans l'ordre, copies indépendantes, sélection, historique des deux côtés, refus pendant une opération ou un chargement, second ComicInfo.xml renommé, position hors limites) est testé par `tests/test_inter_panel_move.py` (méthode extraite par `tests/ast_loader.load_methods`, panneaux remplacés).
  2. Copie chaque entrée déplacée (`_copy_entry`) — **copie indépendante des `bytes`**, widgets UI liés à l'ancien panneau remis à `None` (`name_entry`, `img_id`, `qt_pixmap_large`, etc.), `img` (PIL Image) remis à `None` pour être rechargée à la demande. **Pourquoi** : chaque panneau doit posséder ses propres données ; fermer le panneau source ne doit jamais affecter les bytes désormais dans la cible.
  3. Retire les entrées du panneau source, renumérote côté source (`source_panel._renumber_no_save`), sauvegarde. Si le ComicInfo.xml en est parti, ses métadonnées (`comic_metadata`, copie analysée de ce fichier) sont retirées et ses onglets rafraîchis (`source_panel._sync_comic_metadata()`), avant `sync_pages_in_xml_data`.
  4. Insère les copies dans le panneau cible à `insert_real`, renumérote côté cible, sauvegarde. Un ComicInfo.xml reçu est nommé avant l'insertion (`name_incoming_comic_infos`, skill `comicinfo-metadata-editor`) : il devient les métadonnées de la cible si elle n'en a pas (`self._sync_comic_metadata()`, onglet Métadonnées affiché), sinon il est renommé `ComicInfo_0002.xml`… et la cible garde les siennes ; avant `sync_pages_in_xml_data`. Chaque page déplacée garde ses attributs `<Page>` (couverture, double page…), skill `comicinfo-metadata-editor`. La sélection de la cible devient les pages reçues **avant** la renumérotation : la mosaïque ne lit la sélection qu'en se dessinant, et `PageSelection` la fait suivre ses pages ensuite. **Piège** : posée après le dessin, les vignettes encadrées et le compteur restaient sur l'ancienne sélection, alors que les commandes agissaient sur les pages reçues. **Piège** : sans ces deux étapes, la source garde un onglet Métadonnées sans ComicInfo.xml (jusqu'à Annuler/Refaire), la cible n'affiche pas celui qu'elle a reçu, ou se retrouve avec deux ComicInfo.xml.
  5. Les deux renumérotations passent par `_renumber_no_save`, dont le comportement dépend de `renumber_mode` (0=OFF/1=auto/2=simple, voir skill `renumbering`) : en mode OFF la renumérotation elle-même est sautée mais la mosaïque est quand même redessinée (`render_mosaic()`), en mode simple c'est synchrone, en mode auto ça peut devenir **asynchrone** (dialogue non-modal "1ère page multiple" si la 1ère page déplacée a un ratio large/haut suspect). La finalisation (`_finalize_source`/`_finalize_target`) passe donc toujours par `on_done=`, jamais exécutée en séquence directe — ça doit marcher que la renumérotation ait été synchrone, asynchrone, ou sautée.
    - **Piège** : `_renumber_no_save` est le seul point qui redessine la mosaïque après une insertion/suppression dans `images_data` (flux 1 et 2) — aucun appel `render_mosaic()` de secours n'existe ailleurs dans ces deux flux quand `has_images` est vrai. Toute nouvelle branche ajoutée à `_renumber_no_save` (nouveau mode de renumérotation, cas particulier...) doit donc systématiquement appeler `render_mosaic()` avant de rappeler `finish()`/`on_done()`, sous peine de laisser la mosaïque visuellement périmée jusqu'à un rafraîchissement manuel (F5) alors même que `images_data` est déjà à jour en mémoire.
- Le canvas source marque `_drop_was_internal = True` pour que `_start_drag()` sache nettoyer son dossier temporaire CF_HDROP (voir flux 3) au lieu de le laisser pour un drop externe.

### 3. Drag-out vers l'Explorateur Windows (CF_HDROP)

Glisser des vignettes **hors de MosaicView**, vers l'Explorateur ou une autre application qui accepte des fichiers — mais aussi, en pratique, vers une fenêtre de la visionneuse principale de MosaicView elle-même (skill `paste-image`, outil "Coller une image") : `_start_drag()` écrit **toujours** chaque entrée sélectionnée sur disque et pose des URLs CF_HDROP, même pour un drag purement interne à l'appli (réordonnancement/inter-panneaux, voir flux 1/2 ci-dessus) — la visionneuse profite de ce fait pour accepter indifféremment une page glissée depuis panel1, panel2, ou un fichier glissé depuis l'Explorateur via un seul test (`mime.hasUrls()`), sans avoir besoin de distinguer les mimes internes `x-mosaicview-indices`/`-panel` de ce flux 3.

- Construit dans `_start_drag()` : chaque entrée sélectionnée est écrite dans un dossier temporaire (`get_mosaicview_temp_dir()/drag_<uuid>/`), les `QUrl.fromLocalFile(...)` résultants sont posés sur `mime.setUrls(urls)`.
- **Nom des fichiers écrits** : nom de base de la page, passé par `windows_safe_component` puis `unique_names` (`utils.py`, skill `save-export`, section noms Windows) — un nom venu d'une archive créée ailleurs peut contenir `:` (flux caché : fichier vide dans l'Explorateur), finir par un point, ou être réservé (`CON.jpg`) ; deux pages homonymes de dossiers différents s'écraseraient dans le dossier temporaire et une seule serait déposée. Une page dont l'écriture échoue est sautée, les suivantes sont écrites.
- **Piège chemin court Windows** : `os.makedirs` peut renvoyer un chemin 8.3 (`PROPRI~1`) selon le profil utilisateur ; corrigé explicitement via `GetLongPathNameW` avant de construire les URLs (sinon l'appli cible reçoit un chemin qui peut ne pas résoudre proprement).
- `drag.exec(Qt.CopyAction | Qt.MoveAction)` — toujours autorisé même s'il y a des sous-dossiers ou des non-images dans la sélection (seul le mime `-indices`, donc le réordonnancement *interne*, est bloqué dans ce cas).
- Nettoyage : si le drop a atterri **à l'intérieur de MosaicView** (`_drop_was_internal`) ou si le glisser a été abandonné (Échap, cible qui refuse : `drag.exec()` rend `Qt.IgnoreAction`, `dropped_nowhere`), le dossier temporaire est supprimé aussitôt (les fichiers CF_HDROP ne servent à rien). **Piège** : sans le cas `IgnoreAction`, chaque glisser abandonné laisse une copie de la sélection dans `MosaicViewTemp` jusqu'à la fermeture de l'application. Sinon (drop vers l'extérieur accepté), le dossier est laissé intact — la cible externe peut lire le fichier *après* le retour de `drag.exec()`, il ne faut donc jamais le supprimer immédiatement ; il est nettoyé à la fermeture de l'application (`cleanup_all_temp_files`, skill `temp-files`). La fenêtre « Tags à supprimer » (`_PageTagsWindow.dropEvent`, skill `page-tags`) est une telle cible, bien que dans MosaicView : elle accepte en `Qt.CopyAction`, sans poser `_drop_was_internal`, et lit les fichiers après coup dans son worker. Testé par `tests/test_drag_temp_cleanup.py` (code de `_start_drag`).
- Vignettes grisées pendant le drag (feedback visuel façon ancien tkinter) : pixmap converti en niveaux de gris le temps du `drag.exec()`, restauré après — avec un `try/except RuntimeError` car les `ThumbnailItem` peuvent avoir été détruits entre-temps si `render_mosaic()` a tourné pendant le drag (cas inter-panneaux).

### 4. Drop entrant de fichiers/dossiers/URLs externes

Glisser depuis l'Explorateur (fichiers, dossiers, `.mvdb`, `.url`, `.webloc`) ou depuis un navigateur (image, lien HTTP/HTTPS) **vers** la mosaïque.

- Branche `elif mime.hasUrls() and event.source() is not self` de `dropEvent` — le test `event.source() is not self` exclut explicitement le cas où on droppe une image *depuis MosaicView vers MosaicView* en passant par le mécanisme CF_HDROP (ça, c'est un drag-out suivi d'un drop interne, déjà couvert par les flux 1/2).
- Sépare `local_paths` (fichiers/dossiers locaux) et `web_urls` (`http://`/`https://`).
- **Fichiers/dossiers locaux** → `self._load_callback(local_paths, from_drop=True)` = `PanelWidget._handle_dropped_paths` (`panel_widget.py`) :
  - `.mvdb` → ouvre la Bibliothèque sur cette base (voir skill `library`).
  - `.mvtags` → pris en premier par `PanelWidget._load_files` : ouvre la fenêtre « Tags à supprimer » avec les tags du fichier dans « À ajouter », sans rien enregistrer ni toucher au document ouvert (skill `page-tags`).
  - `.url` / `.webloc` → extrait l'URL interne, si HTTP(S) part sur le chemin `_resolve_and_download` (import web, voir plus bas).
  - Le reste → délégué à `handle_dropped_paths()` dans `modules/qt/drop_handler_qt.py` :
    - Mélange dossiers + fichiers → message d'avertissement, rien n'est chargé.
    - Uniquement des dossiers → `show_batch_choice` (voir skill `batch-processing` : « Convertir les BD en CBZ » en tête de la fenêtre `BatchDropDialog`, groupe déplié à l'ouverture sur la vérification des extensions, les conversions CBR/CB7/CBT/DjVu/PDF/IMG et la recompression ZIP ; puis « Nettoyer et alléger les BD », second groupe déplié : suppression des tags (skill `page-tags`), dimensions et poids des pages ; puis import métadonnées, création de bibliothèque).
    - Uniquement des fichiers → `load_files_callback(files, from_drop=True)`, le chargeur normal d'archive/image.
- **URLs web** → `self._web_import_callback` = `PanelWidget._handle_dropped_web_urls`. Si le mime contient aussi `text/html` (cas fréquent d'un drop depuis navigateur), tente d'abord d'extraire le `<img src="...">` réellement droppé via `_extract_single_img_src` (`web_import_qt.py`) plutôt que l'URL de la page entière. Voir skill `web-import` pour la résolution/le téléchargement qui suit (`_resolve_and_download`), et pour les deux autres façons d'importer depuis le web (saisie manuelle d'URL, drop d'un fichier `.url`/`.webloc`).
- Ce même flux 4 existe **en double, en plus simple**, à deux autres niveaux (mêmes mime types, mêmes callbacks finaux) :
  - `PanelWidget.dragEnterEvent`/`dropEvent` (`panel_widget.py`) — drop n'importe où sur le panneau (pas seulement sur le canvas).
  - `MainWindow.dragEnterEvent`/`dropEvent` (`MosaicView.py`) — drop n'importe où sur la fenêtre, routé vers `self._active_panel._handle_dropped_paths`.
  - Dans les trois cas, `event.mimeData().hasFormat("application/x-mosaicview-indices")` fait `return` sans rien faire — évite qu'un drag interne raté à la position exacte du canvas ne remonte jusqu'à ces gestionnaires plus larges.
- **Piège — exception dans la chaîne du drop = drop qui « ne fait rien »** : une exception levée dans `dropEvent` ou dans ce qu'il appelle (`_handle_dropped_paths`, `handle_dropped_paths`, `show_batch_choice`) est avalée par Qt — trace dans la console seulement, aucune fenêtre. Les imports de `show_batch_choice` sont locaux (dans la fonction) : un nom supprimé ou renommé dans `batch_dialogs_qt.py` (ou `archive_names.py`, `batch_drop_dialog_qt.py`…) ne casse rien au démarrage, seulement le drop de dossier, en silence. Avant de supprimer ou renommer un nom d'un de ces modules, chercher ses imports dans `drop_handler_qt.py` ; liste des extensions d'image : `archive_names.IMAGE_EXTS`, jamais un alias local.

## Indicateur visuel de position d'insertion

Pendant un drag interne (`dragMoveEvent`, flux 1/2 uniquement — pas dessiné pour un drop de fichiers externes) :
- `_calc_insert_visual(scene_pos)` convertit la position souris en index d'insertion (`visual_idx`), en tenant compte de la colonne/ligne et de la moitié gauche/droite de la cellule survolée.
- `_draw_drop_indicator()` dessine une ligne rouge verticale avec deux triangles (haut/bas) à la position calculée — couleur `DROP_COLOR`, épaisseur/taille en dur (`s = 9`, correspond à `_ARROW_SIZE` historique de l'ancien `drag_drop.py` tkinter).
- Auto-scroll : si la souris approche du haut/bas du viewport pendant le drag (`_SCROLL_ZONE = 60` px), un `QTimer` (`_drag_scroll_timer`) scrolle automatiquement, vitesse proportionnelle à la proximité du bord (`_SCROLL_MAX = 50` px/tick).
- Tout est nettoyé dans `dragLeaveEvent` et en fin de `dropEvent`/`_start_drag`.

## Modifier ou étendre ce mécanisme

- **Ajouter un nouveau type de fichier accepté en drop externe** : modifier `PanelWidget._handle_dropped_paths` (extension → traitement spécifique) ou `handle_dropped_paths()`/`show_batch_choice()` dans `drop_handler_qt.py` si c'est un traitement par lot de dossier.
- **Changer ce qui est autorisé/bloqué en présence de sous-dossiers** : toute la logique passe par `_has_subdirectory_structure_callback` (défini par `PanelWidget._has_subdirectory_structure`, teste `'/' in orig_name`) — un seul point à modifier pour changer la condition, mais bien vérifier les **trois** endroits qui la consultent dans `mosaic_canvas.py` (drag interne au départ, drop intra-panneau, drop inter-panneaux côté cible).
- **Changer le comportement d'insertion inter-panneaux** (copie profonde, clés UI réinitialisées) : `PanelWidget._on_inter_panel_drop`, fonction `_copy_entry` — si un nouveau champ d'`entry` référence un widget/objet Qt lié au panneau (comme `name_entry`, `img_id`...), l'ajouter à `_UI_KEYS` pour qu'il soit remis à `None` lors de la copie, sinon risque de crash (wrapper Qt du mauvais panneau).
- **Toucher à la renumérotation post-drop** : ne pas dupliquer la logique ici, voir skill `renumbering` — `_renumber_after_drop_callback`/`_renumber_no_save` est le point d'entrée commun aux flux 1 et 2, potentiellement asynchrone (dialogue non-modal).
- **Ajouter un avertissement/dialogue lié au D&D** : suivre le pattern `_WarnDialog(...).show_nonmodal()` déjà utilisé par `_warn_flatten_required_dnd` — respecter les 9 règles UI Qt obligatoires du `CLAUDE.md` racine (non-modal, thème, langue, police, `_wt()` pour le titre...).
- **Débogage** : la règle CLAUDE.md "toujours diagnostiquer avec des prints avant d'appliquer un fix" s'applique particulièrement bien ici — un bug de D&D implique presque toujours un flux d'événements Qt (`dragEnterEvent`→`dragMoveEvent`→`dropEvent`, ou `mousePressEvent`→`mouseMoveEvent`→`_start_drag`) où l'ordre exact des event handlers déclenchés doit être observé avant de corriger.

## D&D locaux, indépendants — ne pas confondre

Trois autres endroits de l'appli ont leur propre petit mécanisme de D&D, sans rapport avec celui de la mosaïque (pas de mime `-indices`/`-panel`, pas de callbacks `PanelWidget`) :

- **Colonne d'icônes** (`modules/qt/icon_toolbar_qt.py`, `IconLabel`) — réordonnancement des boutons par glisser-déposer, mime type `IconLabel.MIME_TYPE` propre. Voir skill `icon-toolbar`.
- **Fenêtre GIF animé** (`modules/qt/animated_gif_dialog_qt.py`) — réordonnancement des frames, même pattern local (`self.MIME`).
- **Bibliothèque** (`modules/qt/library_window.py`) :
  - Drag-*out* d'un ou plusieurs comics sélectionnés dans la table vers l'extérieur (CF_HDROP, `_do_drag`) — permet par exemple de glisser un comic de la Bibliothèque vers un panneau MosaicView (traité côté panneau comme un drop de fichier externe normal, flux 4 ci-dessus).
  - Drop-*in* limité aux fichiers `.mvdb` (ouvre cette base). Voir skill `library`.

## D&D reçu par la visionneuse principale — profite du flux 3, ne dépend pas des mimes internes

`_ViewerCanvas` (`image_viewer_qt.py`, skill `paste-image`) accepte un drop d'une page glissée depuis n'importe quel panneau (panel1/panel2) OU d'un fichier image glissé depuis l'Explorateur Windows — outil "Coller une image". Contrairement aux D&D locaux ci-dessus, ce n'est PAS un mécanisme indépendant : il exploite directement le fait que `_start_drag()` pose toujours des URLs CF_HDROP en parallèle des mimes internes (flux 3 ci-dessus), donc un seul test (`mime.hasUrls()`, une seule URL locale, extension image reconnue) couvre indifféremment une page de mosaïque ou un fichier externe, sans lire `x-mosaicview-indices`/`-panel` ni `state.images_data`. `Qt.CopyAction` forcé explicitement dans les handlers de la visionneuse — la page source n'est jamais retirée de sa mosaïque (`_drop_was_internal` n'est jamais déclenché par ce drop, propre à `MosaicCanvas.dropEvent`).
