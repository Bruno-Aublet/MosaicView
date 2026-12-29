---
name: duplicate-detection
description: Pages en double d'une BD (badge, indicateur, fenêtre « Doublons »). Utiliser pour entry["_hash"], recompute_duplicate_groups.
---

# Détection des doublons de page — MosaicView

Détecte les pages **strictement identiques** (hash MD5 exact sur `entry["bytes"]`) au sein d'une même archive ouverte. Ne détecte pas les quasi-doublons (recadrage, recompression, résolution différente) — uniquement une correspondance binaire exacte. Même principe, mais entre une BD et les tags enregistrés par l'utilisateur : skill `page-tags`.

## Cœur du mécanisme — `modules/qt/duplicate_detection_qt.py`

Toute la logique de calcul et la fenêtre de gestion vivent dans ce seul fichier.

- **`recompute_duplicate_groups(state)`** : parcourt `state.images_data`, hash paresseusement (seulement si `entry["_hash"] is None`) chaque entrée image non corrompue, puis regroupe par hash identique. Assigne sur chaque entrée :
  - `entry["_is_duplicate"]` (bool) — `True` si au moins 2 entrées partagent le même hash.
  - `entry["_duplicate_group"]` — le hash lui-même sert d'identifiant de groupe (stable entre deux recalculs tant que le contenu du groupe ne change pas), ou `None` si pas de doublon.
  - Les entrées non-image ou corrompues (`is_corrupted`) sont explicitement exclues (`_hash = None`, `_is_duplicate = False`) — voir skill `corrupted-images` pour la détection/l'affichage/le remplacement de ces entrées.
- **`get_duplicate_groups(state)`** : appelle `recompute_duplicate_groups` puis retourne une liste de groupes `[(real_idx, entry), ...]`, chaque groupe trié par `real_idx` croissant, groupes eux-mêmes triés par `real_idx` de leur première page. Utilisé pour peupler la fenêtre de gestion.
- **`has_any_duplicate(state)`** : recalcule puis retourne `True`/`False` — utilisé partout où on doit juste savoir s'il faut activer/afficher quelque chose (menus, indicateur statusbar), sans construire la liste complète.
- **`delete_pages(state, pages, save_state, render_mosaic, refresh_tabs=None)`** : supprime ces entrées, retrouvées par identité au moment de l'appel. Appelée par la fenêtre de doublons et par « Rechercher les tags dans cette BD » (skill `page-tags`). Une page déjà retirée est ignorée, et rien n'est ajouté à l'historique si plus aucune n'est présente.
- **`delete_entries_by_index(state, indices, save_state, render_mosaic, refresh_tabs=None)`** : suppression par liste d'indices explicite (indépendante de `state.selected_indices`), appelée par `delete_pages`, à positions calculées à l'instant même. Suit le pattern standard : `save_state()` avant, sans `force` (skill `undo-redo`), `sync_pages_in_xml_data`, `save_state(force=True)` après, `render_mosaic`. Sans effet si une opération en arrière-plan tourne sur le document (`state.operation_running()`, skill `undo-redo`) : la fenêtre des doublons est non modale.

### Cache `_hash` — invalidation obligatoire à toute modification de `entry["bytes"]`

`_hash` est un **cache paresseux** : `recompute_duplicate_groups` ne le recalcule que si `entry["_hash"] is None`. Toute fonction qui modifie `entry["bytes"]` (crop, resize, rotation, flip, ajustements, remplacement d'image...) **doit** mettre `entry["_hash"] = None` pour forcer le rehash au prochain passage — sinon la page garde l'ancien statut de doublon (faux positif ou faux négatif) après modification.

C'est déjà fait dans tous les points d'écriture existants (`image_ops.py`, `image_transforms_qt.py`, `image_processing_qt.py`, `crop_tool_qt.py`, `straighten_tool_qt.py`, `clone_tool_qt.py`, `text_tool_qt.py`, `shapes_tool_qt.py`, `transparency_tool_qt.py`, `color_depth_tool_qt.py`, `effects_tool_qt.py`, `image_mode_tool_qt.py`, `blur_tool_qt.py`, `paste_image_tool_qt.py`, `resize_dialog_qt.py`, `deskew.py`, `image_viewer_qt.py`, `file_operations_qt.py`, `undo_redo_qt.py`, `macro_engine.py` — `_apply_restore_step` et `rollback_macro_reading`, qui remettent la page dans son état d'avant —, `panel_widget.py`) — voir skill `apply-image-operation` pour le pattern général de modification d'image, qui inclut cette invalidation. **Si tu écris une nouvelle fonction qui touche à `entry["bytes"]`, ajoute `entry["_hash"] = None` dedans**, sinon la détection de doublons devient silencieusement fausse pour cette page.

`create_entry()` (`entries.py`) initialise `_hash`/`_is_duplicate`/`_duplicate_group` à la création d'une entrée (chargement initial d'une archive, import de fichier).

## Affichage — trois surfaces indépendantes

### 1. Badge sur la vignette — `mosaic_canvas.py`

- `ThumbnailItem.paint()` : si `entry.get("_is_duplicate")`, dessine `_get_duplicate_pixmap()` (`icons/Duplicates 8.png`, marge 8%) en coin **supérieur gauche** de la vignette (opposé au ruban marque-page, coin supérieur droit), `setOpacity(0.85)`, taille `max(32, tw // 2)`.
- Tooltip de la vignette (`_format_tooltip`) : préfixe `<b>{_('tooltip.duplicate_image')}</b>` si `_is_duplicate`.
- **`refresh_duplicate_overlay()`** (méthode du canvas) : recalcule les groupes puis force un `item.update()` (repaint) sur tous les `ThumbnailItem` — ne reconstruit pas toute la scène. C'est la méthode à appeler après une opération qui peut changer le statut de doublon sans passer par un `render_mosaic()` complet. Appelée depuis `image_transforms_qt.py`, `image_viewer_qt.py`, `resize_dialog_qt.py`.
- `render_mosaic()` appelle aussi `recompute_duplicate_groups(st)` systématiquement à chaque reconstruction complète de la scène.
- Deux pixmaps globaux mis en cache (`_get_duplicate_pixmap` marge 8% pour la mosaïque, `_get_duplicate_pixmap_wide_margin` marge 20% pour minimap/statusbar) — icônes séparées car la même image lue à des tailles très différentes ne reste pas lisible avec la même marge.

### 2. Indicateur de la statusbar — `status_bar_qt.py`

Pour le mécanisme générique de la barre (layout, `refresh()`, `OverlayTooltip`) → skill `status-bar`. Spécifique aux doublons :

- Icône grisée si aucun doublon (`_get_duplicate_indicator_pixmap(grayed=not active)`, dérivé de `_get_duplicate_pixmap_wide_margin`), curseur `PointingHandCursor` uniquement si actif (`_set_duplicate_indicator_state`).
- **Clic gauche sur l'indicateur** : ouvre la fenêtre de gestion. Callback branché via `set_duplicate_click_callback()`, câblé dans `PanelWidget._build_center_panel` vers `self._show_duplicates_window`. N'a d'effet que si `active` (doublons présents).
- Tooltip dynamique (`tooltip.duplicate_indicator` / `tooltip.duplicate_indicator_none`), vide si aucun fichier ouvert.

### 3. Pastille sur la minimap — `minimap_widget_qt.py`

Dans `_paint_overlays()` : pour chaque entrée avec `_is_duplicate`, dessine `_get_duplicate_pixmap_wide_margin()` (même pixmap que l'indicateur statusbar, cohérence visuelle à petite taille).

## Fenêtre de gestion — `_DuplicatesWindow` dans `duplicate_detection_qt.py`

- Ouverte via `show_duplicates_window(parent, state, save_state, render_mosaic, refresh_tabs=None)`, non-modale (règle CLAUDE.md), centrée sur le panneau source. **Une seule par panneau** : `PanelWidget._show_duplicates_window` ramène au premier plan la fenêtre déjà ouverte (`self._duplicates_window`, `raise_`, `activateWindow`). **Piège** : seule la dernière ouverte reçoit `refresh()`, une autre resterait sur un document qui a changé.
- Accessible depuis (actifs seulement si `has_any_duplicate`) : menu Édition (`_populate_edit_menu`, `menubar_qt.py`), dans la barre et au clic droit sur une zone vide qui le reprend ; clic droit sur une vignette (`show_image_context_menu`, `context_menus_qt.py`, même condition) — plus le clic sur l'indicateur statusbar.
- Structure : un groupe = un `QFrame` avec titre (`dialogs.duplicates.group_title`, numéro + nombre de membres), boutons "tout sélectionner"/"tout désélectionner" du groupe, puis une ligne par page (vignette 45×60 + checkbox avec nom, chemin affiché seulement si l'archive a une structure de sous-dossiers via `_has_subdirectory_structure`). Le nom passe par `_checkbox_text` : Qt prend un `&` pour la marque d'un raccourci clavier, le masque et souligne la lettre qui suit.
- **Cases cochées mémorisées par `id(entry)` (identité d'objet Python), jamais par `real_idx`** (`_rebuild_list`) : après une suppression, les `real_idx` se décalent — mémoriser par position ferait cocher à tort une entrée qui a hérité de la position d'une autre, avec risque de suppression non voulue.
- Boutons de groupe (`_on_group_select_clicked`/`_on_group_deselect_clicked`) retrouvent leur `QFrame` via `self.sender().parent()`, jamais via une lambda capturant le frame — une lambda retenue par la connexion C++ d'un bouton enfant créerait un cycle Python qui retarderait la destruction du frame détaché jusqu'au GC (voir aussi le commentaire équivalent dans `qt-context-menus` pour le même piège).
- Suppression (`_on_delete_clicked`) : passe par `DeleteConfirmDialog` (non-modal, `file_close_qt.py`, qui reçoit le poids en octets et l'écrit lui-même dans la langue du moment, skill `file-close`) avant d'appeler `delete_pages`, avec les pages cochées elles-mêmes. **Piège** : des positions retenues au clic désigneraient d'autres pages si le document change avant la réponse. Le bouton est grisé tant que la question est ouverte (`_delete_confirm`, `_on_delete_confirm_closed`, branché sur `finished`). Après suppression, si des doublons subsistent, `refresh()` ; sinon `self.close()`.
- `refresh()` est appelée à chaque `status_changed` du canvas, donc à chaque clic dans la mosaïque (`PanelWidget._refresh_duplicates_window_if_open`). Elle ne reconstruit la liste que si `_groups_key` (position, entrée, nom et empreinte de chaque page) diffère de `_shown_key`. **Piège** : une reconstruction à chaque clic ramènerait la liste en haut.
- `_rebuild_list` retire tous les éléments du layout (`takeAt`), espace final compris : gardé, chaque reconstruction en ajouterait un au-dessus des groupes. Elle ramène la liste en haut, et la zone ne connaît sa nouvelle hauteur qu'ensuite, en plusieurs étapes : la position lue au début (`_pending_scroll`) est remise à chaque `rangeChanged` (`_on_scroll_range_changed`), plafonnée au maximum, puis oubliée au bout de 200 ms (`_forget_pending_scroll`) pour qu'un redimensionnement de la fenêtre ne la rétablisse pas. Testé par `tests/test_duplicates_window.py`.

## Comment étendre

- **Changer le critère de doublon** (ex. tolérer une différence de nom mais pas de contenu — déjà le cas ; ou aller vers un hash perceptif/quasi-doublon) : modifier uniquement `recompute_duplicate_groups`. Le hash MD5 exact sur les bytes est le seul point de comparaison ; toute la UI en aval (badge, statusbar, minimap, fenêtre) consomme uniquement `_is_duplicate`/`_duplicate_group` et n'a pas à changer.
- **Ajouter une nouvelle surface d'affichage** (ex. un badge dans un autre widget) : lire `entry.get("_is_duplicate")` après un appel à `recompute_duplicate_groups(state)` (ou `has_any_duplicate`/`get_duplicate_groups` qui l'appellent déjà) — ne jamais lire `_is_duplicate` sans être sûr qu'un recalcul a eu lieu depuis la dernière modification de `bytes`.
- **Icônes** : `icons/Duplicates 8.png` (marge réduite, mosaïque) et `icons/Duplicates 20.png` (marge large, minimap/statusbar) — respecter cette convention de nommage si une variante supplémentaire est ajoutée.
- Respecter les 9 règles UI Qt obligatoires du CLAUDE.md pour toute modification de `_DuplicatesWindow` (non-modale déjà en place, ne pas régresser).
- **Mode d'emploi** : les doublons ont leur propre section (`help.duplicates_content`), à tenir à jour si le comportement change — skill `user-guide`.

## Pièges connus

- **Oublier d'invalider `_hash`** après une nouvelle fonction de modification d'image → doublons obsolètes affichés indéfiniment (voir section cache ci-dessus).
- **Confondre `real_idx` et position dans le groupe** : les indices retournés par `get_duplicate_groups` sont des `real_idx` (index brut dans `images_data`), pas des positions parmi les images — cohérent avec le reste de la codebase (`selected_indices` etc.) mais à vérifier si on croise avec du code utilisant une numérotation différente (ex. `page_idx` des bookmarks, qui lui est une position parmi les images).
- **`refresh_duplicate_overlay()` vs `render_mosaic()`** : le premier ne fait qu'un repaint ciblé (pas de reconstruction de scène) — à préférer après une opération qui ne change ni le nombre de pages ni leur ordre. Un `render_mosaic()` complet recalcule de toute façon les doublons donc pas besoin d'appeler les deux.
