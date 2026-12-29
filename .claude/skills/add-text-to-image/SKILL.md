---
name: add-text-to-image
description: Ajout de texte sur une page (« Insertion de texte »), outil de la visionneuse, et filtrage du HTML donné à Qt. Utiliser pour text_tool_qt.py, rich_text_safety.py (safe_rich_text).
---

# Ajout de texte sur une image — MosaicView

Outil de la barre d'outils flottante de la visionneuse principale (`ImageViewer`, `image_viewer_qt.py`) — voir skill `viewers` pour l'architecture générale en mixins et les décisions transversales. L'utilisateur clique sur l'image pour placer un ou plusieurs **blocs de texte riche** (police, taille, gras/italique/souligné, couleur avec alpha) superposés en transparence par-dessus l'image, déplaçables librement, puis "aplatis" (rendus définitivement) dans les pixels de l'image PIL au clic sur "Valider". Usage typique : ajouter une bulle de traduction, un titre, une légende ou une correction de texte directement sur une page scannée.

Tout le mécanisme vit dans `modules/qt/text_tool_qt.py`, sans fenêtre dédiée séparée.

## Fichier unique — `modules/qt/text_tool_qt.py`

Comme `crop_tool_qt.py`/`straighten_tool_qt.py`/`clone_tool_qt.py`, deux mixins hérités par les deux classes centrales de `image_viewer_qt.py` (`class _ViewerCanvas(CropCanvasMixin, StraightenCanvasMixin, CloneCanvasMixin, TextCanvasMixin, QLabel)` / `class ImageViewer(CropViewerMixin, StraightenViewerMixin, CloneViewerMixin, TextViewerMixin, QDialog)`) — voir skill `viewers` pour la règle architecturale absolue (jamais de code d'outil dans `image_viewer_qt.py`).

- **`_ColorPickerDialog`** (`QDialog`) + `_ColorSwatch`/`_HueSatSquare`/`_ValueSlider` — sélecteur de couleur maison, voir section dédiée plus bas.
- **`_RichTextOverlay`** (`QTextEdit`) — un bloc de texte individuel, transparent, superposé sur `_ViewerCanvas`. Auto-redimensionné à son contenu (`_adjust_size`), bordure pointillée bleue (actif/éditable) ou grise (figé, outil désélectionné). Signaux `content_changed`/`block_move(dx,dy)`/`activated`. **Aucune ressource externe** (CLAUDE.md, Sécurité, règle 8) : `insertFromMimeData` (collage, dépôt, Coller du menu contextuel) insère le HTML reçu filtré par `rich_text_safety.safe_rich_text`, sinon le texte brut, jamais l'insertion de Qt ; `loadResource` rend une image vide pour toute ressource, pour que le document ne lise jamais le fichier désigné. Les `setHtml` du module (macro : `perform_text_step` ; blocs mémorisés d'une page : `_restore_text_for_page`) passent aussi par `safe_rich_text`. **Piège** : Qt lit lui-même images, feuilles de style et fonds d'un HTML, chemin réseau compris (`file://serveur/x.png`, fuite du hash NTLM du compte) ; les copies du document faites pour le rendu (`doc.clone()`) n'ont pas de widget parent et ne sont protégées que par le filtrage du HTML entré. Testé par `tests/test_rich_text_safety.py`.
- **`_TextBlock`** — associe un `_RichTextOverlay` à sa position en coordonnées **image** (`img_pos`, stable indépendamment du zoom/pan), plus `display_scale` (zoom auquel sont exprimées les tailles de police du document, tenu égal au zoom courant), `page_wrap_width` et `layout_ratio` (largeur de retour à la ligne, voir section positionnement) et `top_y_offset_img` (décalage vertical figé une seule fois — voir section positionnement).
- **`_TextOptionsPanel`** (`QWidget`) — panneau flottant de formatage (police/taille/gras/italique/souligné/couleur), même mécanisme que `_StraightenAnglePanel`/`_CloneOptionsPanel` (skill `viewers`), instancié dans `_ViewerToolbar.__init__` (`viewer_toolbar_qt.py`) et accessible via `self._toolbar._text_panel`.
- **`TextCanvasMixin`** — état + interactions souris, hérité par `_ViewerCanvas`.
- **`TextViewerMixin`** — rendu final, validation, persistance par page, hérité par `ImageViewer`.

## HTML donné à Qt, dans toute l'application — `rich_text_safety.py` (CLAUDE.md, Sécurité n° 8)

- **Danger** : un `QTextEdit`/`QTextDocument` lit lui-même les fichiers que désigne un HTML (`<img src>`, `<link>`, `@import`, `background`, `url(...)`), y compris pendant l'analyse. `file://serveur/x.png` devient un chemin réseau, et Windows envoie au serveur le hash NTLM du compte, sans clic (passage d'une page web piégée collé, macro piégée).
- **Tout `setHtml` / `insertHtml` reçoit directement `safe_rich_text(html)`** : liste blanche de balises et d'attributs de mise en forme, le reste en texte échappé. Seule exception : les documents de l'application elle-même, affichés en lecture seule (changelog, licences, mode d'emploi).
- **Tout champ de saisie `QTextEdit`** fait `setAcceptRichText(False)`, ou filtre lui-même ce qu'on y colle : `insertFromMimeData` par `safe_rich_text`, et `loadResource` qui ne charge rien (modèle : `_RichTextOverlay`, ci-dessus).
- **Garde-fou** : `tests/test_rich_text_safety.py`, exceptions par module dans `ALLOWED_FIXED_HTML`, avec leur raison.

## Placer, déplacer, activer un bloc — `TextCanvasMixin`

- **Nouveau bloc** : `text_mouse_press` (appelé depuis `_ViewerCanvas.mousePressEvent` quand `active_tool == "text"`) — clic sur une zone vide → `add_text_block(ix, iy)` crée l'overlay, lui applique le format par défaut des contrôles courants (`_TextOptionsPanel.apply_default_format_to_block`) puis l'active et lui donne le focus. **Ordre d'appel critique** : format appliqué + `overlay.show()` **avant** `_text_activate_block()` — l'inverse provoquait un access violation natif (currentCharFormat() sur un QTextEdit encore caché).
- **Plusieurs blocs peuvent coexister** sur la même page (pas de limite), chacun avec sa position/contenu/formatage propre, stockés dans `_ViewerCanvas._text_blocks` (liste).
- **Un seul bloc "actif" à la fois** (`_text_active_block_ref`) : bordure bleue vs grise, seul lui reçoit les changements de format de `_TextOptionsPanel`. Cliquer sur un bloc existant l'active ; cliquer sur une zone vide en crée un nouveau qui devient actif.
- **Bloc vide abandonné retiré automatiquement** : si un clic (sur un bloc existant ou une zone vide) survient pendant qu'un bloc actif est resté vide (`is_empty()`), il est supprimé via `_remove_block()` avant de traiter le nouveau clic — évite l'accumulation de `_RichTextOverlay` fantômes qui déstabilisait Qt (cause racine des access violations lors d'un changement rapide de zone de frappe, voir section pièges).
- **Déplacement d'un bloc existant** : glisser-déposer à la souris (seuil de 16 px² avant bascule en mode drag, `text_mouse_move`/`text_mouse_press`), ou **Ctrl+flèches** au clavier quand l'overlay a le focus (`_RichTextOverlay.keyPressEvent` → signal `block_move` → `_on_text_block_move_signal`).
- **Détection du bloc sous la souris** (`_text_block_at`) : parcourt `_text_blocks` en ordre **inverse** (le dernier ajouté a priorité en cas de chevauchement), marge de tolérance 4px.
- **Clic hors image** : coordonnées bornées via `_clamp_to_image` avant `add_text_block` — un bloc n'est jamais créé à une position aberrante hors des limites de l'image. Il peut ensuite être glissé pour dépasser de la page, et ce qui dépasse est coupé à la validation.
- **Désélection de l'outil "text"** (icône re-cliquée, ou un autre outil activé) : les blocs **ne sont pas effacés** (même principe que le rectangle de crop conservé en gris) — `_text_set_frozen(True)` les fige (`overlay.setReadOnly(True)`, plus de focus possible, bordure grise). Resélectionner l'outil les rend à nouveau éditables.
- **Mode simple page forcé à la sélection de l'outil** : couvert par la règle absolue et inconditionnelle de `_ViewerToolbar.set_active_tool` (s'applique à tous les outils de la barre sans exception, voir skill `viewers` section "Sélection d'outil"). **Raison d'être de cette règle, propre à ce fichier** : `_TextBlock.img_pos` est stocké en pixels **image absolus** (voir `_text_widget_to_image`), pas en fractions relatives 0-1 comme le rectangle de crop (`crop_rel_x1`...) — sans ce forçage, un bloc placé en mode double/continu ne serait jamais résolu vers l'une des deux pages réelles et resterait mal positionné une fois validé.

## Formatage — `_TextOptionsPanel`

Panneau flottant sous `_ViewerToolbar`, visible **uniquement** quand `active_tool == "text"` **et** qu'un bloc est actif (`set_visible_for_tool`, appelé depuis `_ViewerToolbar.set_active_tool` et `_on_text_block_activated`) — un outil sélectionné sans bloc actif n'affiche pas la barre de formatage. Contrôles : `QFontComboBox`, `QSpinBox` (taille 6-500), 3 `QPushButton` checkable (gras/italique/souligné), bouton couleur carré ouvrant `_ColorPickerDialog`.

- **Appliquer un format** passe par `_RichTextOverlay.apply_char_format(fmt)` (`mergeCharFormat` sur la sélection/position courante), puis redonne le focus à l'overlay pour que la frappe continue.
- **Synchronisation inverse** (`sync_from_block`) : différée via un **timer unique coalescé** (`request_sync`/`_run_pending_sync`, `QTimer(singleShot=True)`) plutôt que des `QTimer.singleShot()` empilés — `content_changed`/`activated` sont émis en pleine réentrance d'un événement Qt natif (frappe, changement de focus), et une resynchronisation immédiate ou des callbacks empilés sur un état périmé provoquaient des access violations natifs (voir section pièges). Garde `hasFocus()` avant `fmt.fontFamily()` — le seul appel identifié comme cause de crash en cas de changement de focus pendant que le callback était en vol.
- **Taille de police — deux échelles** : la spinbox affiche une taille **logique** (voulue en pixels sur l'image finale) ; le document Qt affiché à l'écran utilise cette taille × `block.display_scale`, sans arrondi. **`display_scale` vaut pour tout le bloc et reste égal au zoom courant** : `_text_reposition_block` remet les tailles à l'échelle quand le zoom change (`_RichTextOverlay.scale_fonts` → `_scale_document_fonts`), et `_on_font_size_changed` ne le repose jamais, sinon le reste du bloc ressortirait à une autre taille. `scale_fonts` vide l'Annuler local de la frappe (`setUndoRedoEnabled(False)` puis `True`), sinon Ctrl+Z y annulerait un changement de zoom, et son drapeau `_rescaling` évite `content_changed` à chaque fragment. **Piège** : tout appel qui change la taille d'un texte déjà posé rappelle `_text_reposition_block`, pour remesurer `layout_ratio`.

## Sélecteur de couleur maison — `_ColorPickerDialog`

**`QColorDialog` a été abandonné** après plusieurs tentatives infructueuses de le rendre lisible en mode sombre (ses widgets internes sont peints nativement par l'OS ou cassés par le moteur `QStyleSheetStyle` du stylesheet global de l'appli) — remplacé par une fenêtre 100% maison qui suit `get_current_theme()` comme n'importe quelle autre fenêtre du projet. Non-modale (`setModal(False)`, résultat via signal `color_picked`).

- **`_HueSatSquare`** : nuancier 2D (teinte 0-359° en abscisse, saturation 0-255 en ordonnée), dégradé peint à pleine luminosité, curseur = cercle blanc/noir.
- **`_ValueSlider`** : barre verticale de luminosité (V du HSV), dégradé noir→teinte pleine.
- **Grille de 16 couleurs de base** (`_BASIC_COLORS`, `_ColorSwatch`), champ hexadécimal, 4 curseurs+spinbox R/V/B/Alpha.
- **Piège corrigé — clic sur le nuancier restait noir** : la couleur initiale (`#000000`, texte par défaut) a `value()=0` en HSV ; `_ValueSlider._val` héritait de 0, donc `QColor.fromHsv(h, s, 0)` restait toujours noir quelle que soit la teinte cliquée. `_on_hue_sat_changed` force `val=255` si la valeur courante est `<= 0`.
- **Piège corrigé — bandes noires derrière les labels** : dès qu'un stylesheet est actif sur le `QDialog` parent, un `QLabel` dont le style ne pose que `color` (pas de fond) retombe sur un fond opaque par défaut du moteur `QStyleSheetStyle` — chaque label doit explicitement poser `background: transparent;` dans son propre stylesheet.
- **Piège corrigé — spinbox R/V/B/Alpha restaient noires malgré un style posé** : un style `QLineEdit { ... }` ne cible que les vrais `QLineEdit` (comme le champ hexadécimal) — un `QSpinBox` est une classe différente même s'il héberge un `QLineEdit` interne. Style `QSpinBox { ... }` séparé et explicite nécessaire.
- **Piège corrigé — carré de couleur active empiétait sur le texte du dessous** : `QLabel` de taille fixe (`setFixedSize`) avec seulement `background` en stylesheet peut voir sa taille ignorée en présence d'un stylesheet actif sur un ancêtre — nécessite `setAttribute(Qt.WA_StyledBackground, True)`.
- **Affichage par `show_nonmodal()`** (`AppWindowMixin`, skill `window-title`) : sans taille imposée, la fenêtre y reçoit la taille de son contenu (`adjustSize`) **avant** d'être centrée — sinon `dialog.height()` vaudrait encore une hauteur par défaut au moment du centrage, et la fenêtre serait mal placée. Centrée sur `self._viewer` (`ImageViewer`, la visionneuse), pas sur `self` (`_TextOptionsPanel`, petit panneau flottant qui donnerait une position peu pertinente).
- Traductions : `dialogs.text_viewer.pick_color_title` (titre de la fenêtre, posé par `set_window_title`), section `dialogs.color_picker.*` (`basic_colors_label`/`hex_label`/`red_label`/`green_label`/`blue_label`/`alpha_label`), propagées aux 45 langues.

## Curseur du panneau flottant

`text_update_cursor` pose un curseur spécifique sur le **canvas** selon le survol (`SizeAllCursor` sur un bloc déplaçable, curseur de texte sinon). `_TextOptionsPanel.enterEvent`/`_check_really_left` le réinitialisent (`setCursor(Qt.ArrowCursor)`/`unsetCursor()`), sinon il resterait affiché par-dessus les contrôles du panneau au survol — voir skill `viewers`, section "Piège transversal — le curseur spécifique d'un outil reste affiché par-dessus son propre panneau flottant".

## Positionnement — point cliqué = début horizontal, centre vertical figé

Décision explicite de l'utilisateur après plusieurs itérations ratées (centrage horizontal essayé puis abandonné — dérive pendant la frappe, largeur de wrap mal calculée) :

- **Horizontal** : `block.img_pos` est le bord **gauche** du texte (le point cliqué = début de la ligne, comme dans n'importe quel éditeur), jamais recentré.
- **Vertical** : le point cliqué reste le **centre vertical** du bloc, mais **tel qu'il était au moment du placement initial** — `_TextBlock.top_y_offset_img`, calculé une seule fois (`(overlay.height() / 2) / display_scale_à_la_création`, en pixels **image**) et **jamais recalculé** ensuite, ni à l'écran (`_text_reposition_block`) ni au rendu final (`_text_render_all_blocks`). Recalculer ce décalage avec la hauteur courante (après plusieurs lignes tapées) faisait dériver le bloc de plus en plus loin du point cliqué à mesure que le texte s'allongeait — bug corrigé en figeant la valeur une fois pour toutes et en la persistant (`_save_text_for_current_page`/`_restore_text_for_page`).
- **Largeur de wrap** : `block.page_wrap_width`, distance en **pixels de la page** entre le point cliqué et le bord droit réel de l'image, recalculée à chaque repositionnement (`_text_reposition_block`) et utilisée telle quelle au rendu final. À l'écran, `_RichTextOverlay.set_max_width(page_wrap_width × layout_ratio)`. **Piège mesuré : Qt arrondit la taille des lettres à un pixel entier**, quels que soient `setUseDesignMetrics` et `PreferNoHinting`. La largeur du texte, ramenée en pixels de la page, varie donc en dents de scie avec le zoom (de 467 à 481 pour une même ligne de 30 caractères), et une largeur simplement proportionnelle au zoom fait changer une lettre de ligne. `_layout_ratio(doc, display_scale)` mesure donc le rapport réel entre le texte à l'écran et le texte aux tailles de la page (`idealWidth` de deux clones du document, ou d'un texte d'essai si le bloc est vide). Résultat mis en cache dans `layout_ratio`, pour le couple `(zoom, doc.revision())` : la méthode est aussi appelée à chaque déplacement de la page. **Limite** : un bloc mêlant plusieurs tailles a un seul rapport, alors que chaque taille s'arrondit différemment.
- **Mise en page indépendante de l'écran** (`_RichTextOverlay.__init__`) : `setDocumentMargin(0)` (la marge par défaut, fixe en pixels d'écran, prendrait plus de place sur la page au dézoom ; le texte démarre donc exactement au point cliqué), `setUseDesignMetrics(True)`, `PreferNoHinting` sur la police par défaut (aussi dans `apply_default_format_to_block`), et `FixedPixelWidth` dans `set_max_width` (par défaut, `QTextEdit` donnerait au document la largeur de sa zone d'affichage, bordure déduite ; le widget a donc 2 pixels de plus dans `_adjust_size`).
- **`WrapAnywhere`** (pas `WordWrap`) : un mot unique très long (texte de test sans espaces) continuait sinon indéfiniment sur une seule ligne sans jamais revenir à la ligne.
- **Calcul de largeur** : `doc.idealWidth()` (largeur réellement nécessaire au contenu), **pas** `doc.documentLayout().documentSize().width()` qui retourne toujours `textWidth` une fois celui-ci fixé, pas la largeur du contenu — utiliser l'un à la place de l'autre inversait le sens du wrap automatique.

## Rendu final — `TextViewerMixin._text_render_all_blocks`

Convertit chaque bloc non vide en image PIL et le colle sur une copie de l'image de travail, dans l'ordre de `_ViewerCanvas._text_blocks` (ordre d'ajout, pas modifiable manuellement) :

1. Clone le `QTextDocument` de l'overlay et remet ses tailles de police en pixels de la page (`_scale_document_fonts(doc, 1.0 / block.display_scale)`). **Jamais un dessin du document de l'écran mis à l'échelle par le `QPainter`** : Qt arrondissant la taille des lettres, le résultat dépendrait du zoom au moment de valider.
2. Pose la largeur de retour à la ligne en pixels de la page (`block.page_wrap_width`), la même que celle de l'écran une fois ramenée à son échelle réelle. Une macro enregistre cette largeur (`page_width`) ; pour une macro plus ancienne, `perform_text_step` la déduit de `max_width / display_scale`.
3. Rend dans un `QImage` ARGB32 transparent puis convertit en PIL via `Image.frombytes('RGBA', ..., 'raw', 'BGRA')` — **ordre de canaux `BGRA`, pas `RGBA`**, spécifique au format mémoire natif de `QImage.Format_ARGB32` ; une erreur d'ordre ici inverserait rouge et bleu silencieusement.
4. Position = `img_pos.x()` / `img_pos.y() - top_y_offset_img` (valeur **figée**, jamais recalculée ici), passée telle quelle à `entries.composite_layer(img, text_pil, x, y)`, négative comprise : ce qui dépasse de la page est coupé, comme le montre l'aperçu, et le texte se mélange à la page sans la rendre transparente (skill `apply-image-operation`). **Ne jamais la borner à la page** : un clic en haut de page, dont le centre vertical place le haut du bloc hors de la page, le ferait descendre à la validation. Testé par `tests/test_text_edges.py`.
5. Un bloc vide (`is_empty()`) est silencieusement ignoré.

## Validation — `TextViewerMixin.perform_text`/`validate_text`

Entièrement synchrone (pas de worker QThread), suit le pattern (A) complet du skill `apply-image-operation`, undo/redo **unifié** avec l'historique global du panneau (pas d'historique interne séparé, contrairement à l'ancienne fenêtre) :

1. `validate_text()` (branché sur le bouton "Valider" flottant partagé, `_VALIDATE_KEYS["text"] = "buttons.validate_text"`, skill `viewers`) — si aucun bloc non vide, `MsgDialog` d'avertissement (`messages.warnings.no_text_block`) et arrêt ; sinon `perform_text()`.
2. `save_state()` (undo global, sans `force=True`) avant modification.
3. `composed = self._text_render_all_blocks(base_img)` puis conversion de mode source si nécessaire (`entry['_orig_mode']`, capturé une seule fois à la première application de texte sur la page — pas à l'ouverture de la visionneuse) : si le mode d'origine n'a pas de canal alpha **et** que le format de fichier ne le supporte pas de façon fiable (hors `.png`/`.webp`/`.avif`/`.tiff`/`.tif`/`.ico`/`.bmp` — un BMP garde sa transparence : `entries.encode_page` l'écrit avec un en-tête qui la déclare, skill `apply-image-operation`), aplatit sur fond blanc opaque avant sauvegarde. L'image de base est `drawing_base_image(entry['bytes'])` (sens d'affichage, 16 bits ramenés à 256 nuances, CMJN converti par son profil) et le résultat passe par `drawn_page_image(entry['bytes'], out_img)` avant `save_image_to_bytes` : la page retrouve son mode d'origine (niveaux de gris, 1 bit, palette, gris 16 bits et CMJN dont seuls les pixels du texte changent) et un texte en couleur devient gris sur une page qui n'est pas en couleur (skill `apply-image-operation`, « Décoder la page »). Même règle pour les formes, le collage d'image, le clonage et le flou.
4. Invalidation complète des caches (variante A du skill `apply-image-operation`), synchronisation `ComicInfo.xml` (skill `comicinfo-metadata-editor`), `state.modified = True`, `save_state(force=True)` après modification.
5. `self._canvas.clear_text_blocks()` (tous les blocs de la page détruits, le texte est maintenant fusionné dans les pixels), `_text_blocks_by_page.pop(current_idx)`, `display_image(keep_crop_rect=True)`, `self._toolbar.refresh_undo_redo_state()`. Sans `keep_crop_rect=True`, `display_image()` appelle `clear_crop()`, qui remet aussi le pan à 0 : une page zoomée et déplacée reviendrait au centre après la validation (skill `viewers`, « Piège — reset du pan après chaque commit »).

**Enregistrement impossible** : le `except` de `perform_text` retire l'image non écrite de la page (`entries.forget_unsaved_page_image`), affiche la cause (`dialogs_qt.page_operation_failed`, message avec `{error}`, pile au journal des erreurs) et réaffiche la page ; les blocs restent en place pour réessayer. Une page sans données est nommée dans le message. Pas de fenêtre en lecture de macro (`skip_history`). Même règle pour les formes, le collage et la transparence ; testé par `tests/test_drawing_tools_failure.py`.

## Undo/redo — unifié, pas de système séparé

Contrairement à l'ancienne `text_viewer_qt.py` (trois systèmes empilés), l'outil migré n'a que **deux** niveaux :

1. **Undo natif de frappe Qt**, local à chaque `_RichTextOverlay` tant qu'il a le focus (`document().undo()/redo()`, détourné via `Ctrl+Z`/`Ctrl+Y` dans `_RichTextOverlay.keyPressEvent`) — comportement standard de `QTextEdit`, pas un système ajouté. Concerne uniquement la frappe non encore validée, et se vide quand le zoom change (`scale_fonts`). Testé pour les calculs par `tests/test_text_zoom.py` ; `scale_fonts` et `_layout_ratio`, qui travaillent sur de vrais documents Qt, se vérifient par les tests manuels.
2. **Historique global de l'appli** (`callbacks['save_state']`, skill `undo-redo`) — un seul point créé à la validation (clic sur "Valider"), comme crop/straighten/clone. Décision explicite (discussion de conception) : pas de point d'historique à chaque frappe.

Plus d'historique interne par page à la `ImageViewer` — l'ancienne `text_viewer_qt.py` en avait un (snapshot jamais relu de toute façon). La persistance du travail **non validé** (blocs en cours d'édition, changement de page) passe entièrement par `_text_blocks_by_page`, pas par un niveau d'undo.

## Persistance par page — `_text_blocks_by_page`

`ImageViewer._text_blocks_by_page` (`_PageWorkStore` : accès par position de page, rangement par clé de page, skill `viewers`), défini dans `__init__` comme `_crop_by_page`/`_straighten_by_page` (skill `viewers`), mais liste de N blocs par page au lieu d'une seule géométrie :

- **`_save_text_for_current_page()`** (`TextViewerMixin`) : appelée dans `_show_image_position` avant de changer `current_idx` — mémorise pour chaque bloc `(img_x, img_y, html, display_scale, top_y_offset_img)`. `display_scale` et `top_y_offset_img` doivent être conservés tels quels (pas recalculés) : le HTML sérialisé contient des tailles de police déjà mises à l'échelle de ce facteur, et le décalage vertical doit rester la valeur figée au tout premier placement.
- **`_restore_text_for_page(idx)`** : `clear_text_blocks()` puis recrée un `_TextBlock` par entrée sauvegardée via `add_text_block()`, **écrase ensuite** `display_scale`/`top_y_offset_img` avec les valeurs sauvegardées (`add_text_block` les repose par défaut au zoom courant / à la hauteur du widget encore vide — il faut les remplacer par les vraies valeurs d'origine), `overlay.setHtml(html)`, puis repositionne. Les blocs restaurés sont figés (`_text_set_frozen`) si l'outil "text" n'est pas l'outil actif au moment du retour sur la page.
- Contribue à `_has_unvalidated_work()` (skill `viewers`, confirmation de fermeture) au même titre que `_crop_by_page`/`_straighten_by_page`.
- **Limitation connue partagée avec crop/straighten** (skill `viewers`) : pas redessiné en mode double page (`_display_double_page` ne redessine aucun overlay).

## Pièges connus (access violations natifs, tous corrigés)

Trois crashs distincts rencontrés et corrigés en conditions réelles, tous diagnostiqués par prints avant correction (voir historique du chantier) :

1. **Premier clic de placement** : `_text_activate_block()` appelée avant que l'overlay soit formaté/affiché → `currentCharFormat()` sur un `QTextEdit` encore caché plantait Qt nativement. Fix : format + `show()` **avant** activation (voir `add_text_block`).
2. **Pendant la frappe** : `content_changed` émis synchrone depuis `keyPressEvent`, resynchroniser `_TextOptionsPanel` immédiatement en pleine réentrance plantait. Fix : différé via `request_sync`/timer unique coalescé.
3. **Changement rapide de zone de frappe** : cause racine = accumulation de blocs vides jamais nettoyés, chacun avec son focus/timer en vol — terrain instable pour Qt. Fix réel : `_remove_block()` du bloc actif vide avant tout nouveau clic (`text_mouse_press`), **pas** seulement la garde `hasFocus()` sur `fmt.fontFamily()` (qui protège un symptôme différent, plus mineur, du même type de crash).

**Si un nouveau crash Qt natif (access violation, pas d'exception Python) apparaît sur cet outil** : vérifier en premier si des blocs vides s'accumulent, puis si un callback différé peut s'exécuter sur un `QTextCharFormat`/overlay déjà périmé — ce sont les deux causes déjà rencontrées ici, avant d'explorer une piste nouvelle.

## Points d'entrée UI

**Un seul point d'entrée** : directement dans la visionneuse principale déjà ouverte, en sélectionnant l'icône Texte dans la barre d'outils flottante (`_ViewerToolbar`, `viewer_toolbar_qt.py` : `BTN_Text.png`, `tool_id="text"`, tooltip enrichi `viewer.toolbar_text_tooltip` + `dialogs.text_viewer.instruction` sur une seconde ligne). Il n'existe pas de point d'entrée dédié depuis la mosaïque qui ouvrirait directement la visionneuse avec cet outil présélectionné — pas de menu contextuel, pas d'entrée de barre de menu, pas de bouton dans la colonne d'icônes.

## Traductions

`locales/*.json` : section `dialogs.text_viewer` — `instruction`, `size_label`/`color_label`, `bold_btn`/`italic_btn`/`underline_btn` (labels courts "G"/"I"/"S"), `pick_color_title` (titre de la fenêtre, posé par `set_window_title`). Section `dialogs.color_picker` (6 clés, pour `_ColorPickerDialog`) : `basic_colors_label`/`hex_label`/`red_label`/`green_label`/`blue_label`/`alpha_label`. `buttons.validate_text` (bouton flottant). `viewer.toolbar_text_tooltip` (icône barre d'outils). `messages.warnings.no_text_block`/`messages.errors.text_failed` (validation). Toutes propagées aux 45 langues (39 naturelles + tlh/sjn/qya latin + 3 CSUR) — voir skill `add-translation`.

Documenté dans le mode d'emploi (`user_guide_qt.py`) au sein de la section « Outils de la visionneuse » (`help.viewer_tools_content`, puce « Texte », skill `user-guide`).

## Comment étendre

- **Changer l'ordre de superposition des blocs** (actuellement : ordre d'ajout) : `_text_render_all_blocks` boucle sur `self._canvas._text_blocks` dans l'ordre de la liste — nécessiterait un contrôle UI dédié ou un tri explicite avant la boucle.
- **Ajouter un nouvel attribut de formatage** (ex. interlignage, alignement) : nouveau contrôle dans `_TextOptionsPanel.__init__`, nouveau handler `_on_xxx_changed` suivant le pattern des 3 boutons bascule existants (garde `_ignore_format_signals`, construit un `QTextCharFormat`/`QTextBlockFormat`, appelle `apply_char_format` ou l'équivalent bloc, redonne le focus), l'ajouter à `sync_from_block` pour la synchronisation inverse et à `apply_default_format_to_block` pour le format initial d'un bloc neuf.
- Respecter les 9 règles UI Qt obligatoires du CLAUDE.md pour `_ColorPickerDialog` (non-modale, thème, retraduction, barre de titre dessinée par Qt avec `set_window_title`, skill `window-title` — déjà en place).

## Pièges connus (complément)

- **Pas de point d'entrée depuis la mosaïque** (menu contextuel, barre de menu, colonne d'icônes) — ne pas chercher `PanelWidget._text_selected_image()`, elle n'existe pas ; l'outil texte ne s'atteint que depuis l'intérieur de la visionneuse déjà ouverte.
- **Curseur du panneau flottant** — `_TextOptionsPanel` doit réinitialiser le curseur posé par `text_update_cursor` sur le canvas (`enterEvent`/`_check_really_left`), sinon il reste affiché par-dessus le panneau au survol.

## Références croisées

- `viewers` — architecture générale de la fusion progressive (mixins CanvasMixin/ViewerMixin, `_ViewerToolbar`, bouton "Valider" partagé, undo/redo unifié, persistance par page, piège overlays interactifs pan/zoom/resize) ; ce skill-ci ne documente que ce qui est spécifique à l'outil texte.
- `page-crop`, `page-straighten`, `clone-zone` — les 3 autres outils de la même famille, même pattern de mixins, à comparer pour la complexité relative (crop/straighten = une seule géométrie par page, clone = pas de persistance, texte = N blocs persistés) ; même absence de point d'entrée mosaïque.
- `apply-image-operation` — pattern général d'invalidation de caches suivi ici en variante (A) complète.
- `undo-redo` — mécanique de l'historique global de l'appli, seul niveau externe restant (plus d'historique interne séparé).
- `comicinfo-metadata-editor` — mise à jour des dimensions/attributs de page dans `ComicInfo.xml` après validation.
- `add-translation` — méthode de propagation des clés `dialogs.color_picker.*` aux 45 langues.
- `user-guide` — absence actuelle de section dédiée, à vérifier si une tâche touche à ce fichier.
