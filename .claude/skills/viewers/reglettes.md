# Visionneuse — netteté, luminosité/contraste, saturation, suppression des couleurs

Annexe du skill `viewers`. Règles absolues et sommaire : `SKILL.md`, à lire en premier.

### Ce que ces outils ont en commun

Outils à comparaison avant / après : lire d'abord `comparaison.md` (essai, « Appliquer », « Annuler », changement de page, page refusée). Aucun geste souris sur la page, donc un `*CanvasMixin` vide.

- **Panneau** : réglettes et spinboxes synchronisées ; `valueChanged` appelle `_viewer._compare_setting_changed()`, et c'est tout. Ni aperçu propre à l'outil, ni application au relâchement.
- **`_X_settings()`** : réglages à essayer, `None` au neutre.
- **`perform_X(skip_history=False)`** : applique le réglage du panneau par `apply_image_adjustments()` et rend vrai si c'est fait, faux au neutre ou en cas d'erreur. Appelée par « Appliquer » et par la lecture d'une macro (`macro_engine.py`, qui règle d'abord le panneau par `set_value(s)_silent`).
- **`_reset_X_preview()`** : remet le panneau au neutre (`panel.reset()`). Rien n'est mémorisé d'une page ou d'un point d'historique à l'autre : le réglage appliqué fait partie de la page, le remontrer l'essaierait une seconde fois.
- **Refus** : `_single_image_refusal` (image animée, TIFF de plusieurs pages).
- **Bulle de l'icône** : `viewer.toolbar_<outil>_instruction`.

| Outil | Module | Panneau | Réglages (neutre) | Formule |
|---|---|---|---|---|
| `sharpness`, mode 0 | `sharpness_tool_qt.py` | `_SharpnessOptionsPanel` | `sharpness` -100..+100 (0) | `adjust-sharpness` |
| `sharpness`, mode 1 | `sharpness_tool_qt.py` | `_UnsharpOptionsPanel` | `unsharp_radius`, `unsharp_percent`, `unsharp_threshold` (intensité 0) | `adjust-sharpness` |
| `brightness` | `brightness_tool_qt.py` | `_BrightnessOptionsPanel` | `brightness`, `contrast` -100..+100 (0, 0) | `adjust-brightness-contrast` |
| `saturation` | `saturation_tool_qt.py` | `_SaturationOptionsPanel` | `saturation` -100..+100 (0) | `adjust-saturation` |
| `remove_colors` | `remove_colors_tool_qt.py` | `_RemoveColorsOptionsPanel` | `remove_colors_intensity` 0..100 (0) | `adjust-remove-colors` |

### Le cas de la netteté — sharpness/unsharp, bi-mode

- **Un seul outil pour deux modes** : `_sharpness_settings()` et `_apply_sharpness()` (`perform_sharpness` ou `perform_unsharp`) choisissent d'après `_ViewerToolbar._sharpness_mode()`, et `COMPARE_TOOLS` désigne le panneau par la propriété `_ViewerToolbar._current_sharpness_panel`.
- **Le clic droit bascule `state.sharpness_mode`** 0/1 (`_toggle_sharpness_mode`). Outil déjà actif : il le reste, les deux panneaux reviennent au neutre et la comparaison repart du début (`_restart_compare`) ; les panneaux n'ayant pas la même hauteur, les cadres sont replacés.
- `_reset_sharpness_preview()` remet **les deux** panneaux au neutre, sinon celui qui est masqué garderait un réglage abandonné jusqu'à la bascule suivante.
- **Unsharp Mask** : rayon et seuil sont sans effet tant que l'intensité vaut 0 ; c'est alors un réglage neutre, « Appliquer » reste gris.
- **L'icône change avec le mode** (contrairement à straighten) : `BTN_Sharpness.png` / `BTN_Unsharp.png` par `_ToolButton.set_icon_filename()`, à la construction ET dans `retranslate()` (un mode changé ailleurs, comme une remise aux valeurs par défaut, laisserait sinon l'ancienne icône dans une visionneuse ouverte).
- **Mode persisté** : `config_manager.py::get_/set_sharpness_mode()` (panel1 et panel2), `panel_widget.py::_set_sharpness_mode`, remise à zéro dans `session_restore_qt.py`. Pas de bouton dans la colonne d'icônes : `_set_sharpness_mode()` n'appelle que `_refresh_open_image_viewers_modes()` (icône et info-bulle des visionneuses ouvertes, `update_image_viewer_if_open`). Ne pas confondre avec `PanelWidget._refresh_open_image_viewers()` (réaffichage après un undo/redo externe) : deux méthodes qui ne doivent jamais porter le même nom, la seconde définition masquerait la première.

### Le cas de la luminosité/contraste

Deux réglettes dans un seul panneau, l'une au-dessus de l'autre, toujours essayées et appliquées ensemble (luminosité puis contraste). Pas de bi-mode.

### Le cas de la saturation

Une réglette, pas de bi-mode.

### Le cas de la suppression des couleurs

Une réglette, pas de bi-mode, bornes `0..100` (pas `-100..+100`).

Garde-fous : `tests/test_viewer_compare.py` (essai identique à la page appliquée pour chaque outil, choix du mode de netteté).
