# Visionneuse — compression et niveaux

Annexe du skill `viewers`. Règles absolues et sommaire : `SKILL.md`, à lire en premier. Les deux outils fonctionnent par comparaison avant / après : lire d'abord `comparaison.md`, et le début de `reglettes.md` pour ce que partagent les outils à réglettes.

### Le cas de la compression

Module `compression_tool_qt.py`, une réglette `1..100` (`_CompressionOptionsPanel`), icône `BTN_Compression.png`, sans bi-mode. Trois différences avec les autres réglettes :

1. **Icône grisable** : l'outil n'a de sens que sur une page JPEG, WebP ou AVIF non animée (`is_compressible_entry(entry)`, `COMPRESSIBLE_EXTENSIONS`). `ImageViewer._refresh_compression_button_state()` met à jour l'icône et son info-bulle à l'ouverture, à chaque changement de page (`_show_image_position`) et après un undo/redo (`_refresh_after_undo_redo`) ; info-bulle : `viewer.toolbar_compression_instruction`, `viewer.toolbar_compression_disabled`, ou `viewer.toolbar_disabled_animated_gif` sur une image animée (`_ViewerToolbar._update_compression_tooltip`). Outil déjà ouvert sur une telle page : il le reste, et `_compression_refusal` donne la raison à la place d'« Après ».
2. **Réglage de départ : une qualité, pas un neutre.** `_reset_compression_preview()` prend `state.compression_value_by_history_index` (qualité déjà appliquée par l'outil à cette page et à ce point d'historique), sinon l'estimation `detect_jpeg_quality()`. Rien n'est essayé tant que la réglette n'a pas bougé (`_compare_touched`). Qualité 100 : rien à appliquer.
3. **Valeur CIBLE mémorisée, jamais redétectée.** **Piège** : `detect_jpeg_quality()` est bornée à 50-100 ; une page compressée à 1 ressortirait à 50, comme si le réglage n'avait pas été appliqué.

- **`state.compression_value_by_history_index`** : clé `AppState.tool_value_key(idx)` = (jeton de la page, `page_key`) + (repère du point d'historique, `undo_redo.history_point_key`, numéro unique de l'état au sommet). **Piège** : `(position, history_index)` donnerait la valeur à une autre page après une suppression ou un déplacement, et à un autre état après une saturation de l'historique (`MAX_HISTORY`) ou une nouvelle action faite après des Annuler (`tests/test_undo_redo_keys.py`). Le dict est sur `state`, pas sur `ImageViewer` : l'historique survit à la fermeture de la visionneuse. **Tout nouveau dict de ce type d'`AppState` s'ajoute à `reset_per_file_tool_memory()`** (garde-fou `tests/test_split_view_state.py`).
- **Pages WebP/AVIF** : encodées dans leur propre format, sans simulation JPEG (skill `adjust-compression`).

### Le cas des niveaux

Module `levels_tool_qt.py`, icône `BTN_Levels.png`, sans bi-mode. `_LevelsOptionsPanel` porte 7 contrôles sur 2 lignes : réglettes point noir, gamma et point blanc ; puis, centrés, pipette noire, pipette blanche, « Auto », séparateur, réglette seuil.

- **Le seuil est un traitement indépendant** du triplet noir/gamma/blanc (deux blocs séparés dans `apply_adjustments()`, skill `adjust-levels`), d'où le séparateur.
- **Gamma n'a pas de pipette** : c'est une courbe entre les deux points, aucun pixel ne « possède » une valeur de gamma.
- **Neutre** : `(128, 0, 1.0, 255)` (seuil, noir, gamma, blanc). `_reset_levels_preview()` y revient et désarme les pipettes.
- **« Auto »** (`perform_auto_levels`) : `compute_auto_levels()` sur les octets de la page, règle les deux points et relance l'essai. Sans effet sur une page refusée.
- **Pipettes** (seul geste souris des outils à comparaison avec celui de la transparence) : armer une pipette pose `panel.active_pipette = "black"|"white"`. Le clic (`LevelsCanvasMixin.levels_pipette_click`) lit la luminance du pixel dans **la page d'origine**, jamais dans l'essai, règle le point et relance l'essai (`_compare_setting_changed`).
- **Pipettes seulement sur la page du côté « Après »** : `CompareCanvasMixin.on_after_page(pos)` exige un point dans la page **et** dans le cadre (`page_area()` : agrandie, la page dépasse du cadre et passe sous « Avant »), sur une page non refusée. Ailleurs, le clic est sans effet et le curseur est grisé. `levels_update_cursor(pos)` le choisit à chaque mouvement et à la fin d'un déplacement au clic droit.
- **Curseur** (`_build_pipette_cursor`, versions normale et grisée dans `_cursors`) : icône composée avec une croix de visée évidée, qui ne recouvre pas le pixel visé. **Piège pour tout curseur dessiné** : le point actif du `QCursor` doit être exactement le point visé du dessin, pas le coin `(0, 0)`, sinon le clic tombe à côté.
- **Piège** : `_deactivate_pipettes()` ne touche au curseur du canvas que si une pipette était armée. Elle est aussi appelée quand un autre outil vient d'être sélectionné, et effacerait son curseur.
- **Piège retraduction** : `retranslate()` réapplique `setFont(get_current_font(11))` à côté de chaque `setText` des boutons ; sinon ils affichent des carrés vides en tengwar et en pIqaD. Vaut pour tout panneau flottant de la barre.
- **Un clic converti écran → page suppose une seule page affichée** : c'est la raison de la règle « Mode simple page forcé » (`barre-outils.md`), l'image des modes double et continu réunissant deux pages.

### Piège — reset du pan après chaque commit, transversal à tous les outils de la barre

`display_image()` sans `keep_crop_rect=True` appelle `_canvas.clear_crop()`, qui remet `pan_offset_x/y` à 0 (pensé pour l'abandon d'un crop) : une page zoomée et déplacée reviendrait au centre. Le réaffichage qui suit une modification de la page passe donc `keep_crop_rect=True` : outils à comparaison, radios, formes, collage, transparence, fin de stroke du clonage (`_on_clone_paint_end`) et du flou (`_on_blur_paint_end`), validation du texte (`perform_text`) et du redressage (`perform_straighten`, `perform_auto_straighten`, ce dernier effaçant lui-même le trait manuel et la case d'angle), miroir (`_commit_rotation_op(keep_pan=True)`), et Annuler/Refaire (`ImageViewer._refresh_after_undo_redo`). **Exceptions voulues** : la validation du recadrage (`perform_crop`) et la rotation de 90° (`perform_rotate`) recentrent, la taille de l'image ayant changé ; les changements de page et l'ouverture aussi. **Tout nouvel outil ou commit reproduit ce flag dès le départ.**
