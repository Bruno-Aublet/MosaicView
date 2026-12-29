# Visionneuse — affichage, zoom, déplacement

Annexe du skill `viewers`. Règles absolues et sommaire : `SKILL.md`, à lire en premier.

## Piège transversal — `OverlayTooltip` et le thème dynamique

`OverlayTooltip._apply_style()` (`modules/qt/overlay_tooltip_qt.py`) lit `state.dark_mode` et applique un stylesheet **une seule fois**, au moment où elle est appelée — elle n'est PAS un widget qui suit le thème tout seul. Si le `_apply_theme()`/`_retranslate()` d'une fenêtre ne rappelle jamais `self._overlay_tip.apply_theme()` (alias de `_apply_style()`), le tooltip reste figé au thème actif au moment de l'ouverture de la fenêtre, même après un changement de thème pendant qu'elle reste ouverte. `_ViewerToolbar._apply_theme()` le fait déjà. **Si un nouveau bug de tooltip figé au mauvais thème est signalé ailleurs**, vérifier en premier si l'instance `OverlayTooltip` concernée rappelle bien `apply_theme()`/`_apply_style()` depuis sa fonction de thème dynamique — `OverlayTooltip` est instancié dans plusieurs fichiers du projet, pas seulement ici.

## Architecture d'affichage

Le canvas `_ViewerCanvas.paintEvent` étire le pixmap à l'affichage plutôt que de le redimensionner en PIL à chaque cran de zoom :
```python
target = QRectF(self.display_offset_x, self.display_offset_y, self.display_width, self.display_height)
painter.drawPixmap(target, pm, QRectF(pm.rect()))
```
avec `pm` stocké à résolution source (page simple, ou image combinée pour le mode double page) — c'est Qt (`SmoothPixmapTransform`) qui fait l'étirement à chaque frame, quel que soit le niveau de zoom, rapide par construction. **Si un futur bug de lag réapparaît, vérifier en premier qu'aucun `.resize()` PIL n'a été réintroduit dans le chemin de zoom** (un `Image.resize()` PIL complet à chaque cran de zoom est nettement plus coûteux) — c'est la régression la plus probable.

**Fond de la visionneuse (canvas + `QDialog`)** : suit le thème via `theme['canvas_bg']` (`get_current_theme()`, `state.py`), les mêmes valeurs que le fond du canvas de la mosaïque (`#f5f5f5` clair / `#2b2b2b` sombre, voir skill `mosaic-thumbnails` et `dark-mode`) plutôt qu'un noir fixe. Posé à l'`__init__` de `_ViewerCanvas` (`setStyleSheet`) et dans le `paintEvent` (`fillRect`), puis réappliqué dans `ImageViewer._retranslate()` (`self._canvas.setStyleSheet(...)` + style du `QDialog`) pour suivre un changement de thème en direct sans fermer/rouvrir la visionneuse — même pattern que les autres couleurs de cette fenêtre.

## Pan : toujours additionné au centrage, jamais recalculé à part

Le pan (clic droit + glisser) est un offset stocké séparément (`pan_offset_x/y`) et **additionné** au centrage géométrique à chaque redessin :
```python
x = self._offset.x() + (self.width() - w) // 2
```
**Piège à ne pas réintroduire** : si le calcul d'offset ignore le pan et repart du centrage pur à chaque zoom, l'image se recentre à chaque cran de molette. Vérifier ce pattern avant de toucher au calcul d'offset.

### Piège transversal — overlays interactifs qui se désynchronisent de l'image au pan/zoom/resize

Les outils crop/straighten/clone de la visionneuse principale dessinent chacun un **overlay superposé positionné** en plus de l'image elle-même : le rectangle de recadrage (`CropCanvasMixin`), le trait de référence du redressage manuel (`StraightenCanvasMixin`), le marqueur de source du tampon de clonage (`CloneCanvasMixin`) — tous les trois dans `_ViewerCanvas` via leurs mixins respectifs. Dans tous les cas, l'overlay est interactif (tracé/déplacé à la souris) donc naturellement défini au départ en **coordonnées widget** — mais si ces coordonnées ne sont jamais reconverties après un pan, un zoom, ou un redimensionnement de la fenêtre, l'overlay reste figé à sa position écran pendant que l'image glisse/zoome/se recentre dessous, donnant l'impression qu'il "ne suit pas" l'image.

**Pattern correct pour les 3 overlays existants** : stocker la position de l'overlay en coordonnées **image** (stables, indépendantes de l'affichage) en plus des coordonnées widget dérivées pour le dessin, et **reconvertir explicitement à chaque pan, zoom, et redimensionnement** — pas seulement au tracé initial. La reconversion se fait systématiquement en tête du `paintEvent` du canvas (`paint_crop_rect`/`paint_straighten_line`/`paint_clone_marker`, appelées depuis `_ViewerCanvas.paintEvent`), pas dupliquée dans chaque handler séparément — Qt rappelle `paintEvent` automatiquement après pan/zoom/resize.

**Si un nouvel overlay interactif est ajouté à un futur outil de la barre**, vérifier explicitement les trois cas avant de considérer la fonctionnalité terminée :
1. **Pan** (clic droit maintenu) — l'overlay doit se redessiner à jour à chaque `mouseMoveEvent` de pan, pas seulement au relâchement.
2. **Zoom** (molette, `Ctrl+Plus`/`Ctrl+Minus`, `Ctrl+0`, `Ctrl+1`) — reconversion après tout changement de `_zoom`/`zoom_level`.
3. **Redimensionnement de la fenêtre** — cas le plus facile à oublier (pas de `resizeEvent` par défaut sur `QWidget`) ; le plus sûr est de faire la reconversion en tête de `paintEvent` lui-même (Qt le rappelle automatiquement dans les trois cas ci-dessus), comme fait `_ViewerCanvas.paintEvent` pour les 3 overlays existants, plutôt que de dupliquer l'appel dans chaque handler séparément.

Même exigence pour un overlay **transitoire** (qui n'existe que pendant un geste, pas affiché en dehors) : l'aperçu de ligne droite du tampon de flou (Shift+clic, `BlurCanvasMixin.paint_blur_line_preview`, voir skill `blur-stamp`) stocke ses deux extrémités en coordonnées image et les reconvertit dans `paintEvent`, exactement comme les 3 overlays persistants ci-dessus — la nature transitoire de l'aperçu ne dispense pas de la reconversion.

## Raccourcis clavier zoom

- `Ctrl+Plus` / `Ctrl+Minus` : `adjust_zoom(+0.1)` / `adjust_zoom(-0.1)` (pas de bouton +/- à l'écran, Ctrl+molette aussi disponible).
- `Ctrl+0` : ajuste le zoom à la fenêtre (`fit_zoom_to_window()`).
- `Ctrl+1` : zoom à 100% = taille réelle des pixels de l'image (`reset_zoom()`).
- Molette seule : navigation entre pages (ou scroll vertical en mode `webtoon`, voir plus haut).

## Sémantique du zoom : 100% = taille réelle des pixels

Dans ces visionneuses, `zoom_level = 1.0` signifie 1 pixel image = 1 pixel écran — jamais un multiple de la taille "ajustée à la fenêtre". Le fit-to-window est un calcul ponctuel (au premier affichage, ou sur demande via `fit_to_window()`/`fit_zoom_to_window()`), pas la référence du pourcentage affiché. Ne jamais réintroduire un calcul du type `final_w = img_w * ratio_fit * zoom_level` (upscale caché au-delà de la résolution native, source de lag et de confusion sur ce que "100%" veut dire).

## Fit-to-window qui suit le redimensionnement de la fenêtre

Dans `image_viewer_qt.py`, tant que l'utilisateur n'a fait aucun zoom manuel (`self._manual_zoom` reste `False`), le fit-to-window reste valable quelle que soit la taille ultérieure de la fenêtre — agrandir, maximiser, ou passer en plein écran (F11) recalcule le zoom pour continuer à remplir la fenêtre, au lieu de garder le zoom figé calculé pour la taille d'origine.

- **`_manual_zoom`** : `True` dès que l'utilisateur zoome explicitement (molette, `Ctrl+Plus`/`Ctrl+Minus`, `Ctrl+1`) — un resize après ça ne touche plus au zoom, comportement figé volontaire. **`Ctrl+0` (`fit_zoom_to_window()`) fait exception** : il pose `_manual_zoom = False` (pas `True`) puisqu'il *choisit* explicitement le mode auto-fit — un resize après un Ctrl+0 continue donc à re-fitter.
- **`_on_resize_debounced()`** : callback du timer de debounce resize (150 ms, `self._resize_timer`). Si `_manual_zoom` est `False`, force `self._zoom_initialized = False` avant `display_image(keep_crop_rect=True)` pour déclencher le recalcul de fit déjà fait au premier affichage (`_display_single_page`/`_display_double_page`, `if not self._zoom_initialized: ...`).
- **`toggle_fullscreen()` (F11/double-clic)** applique la même logique de recalcul immédiatement (pas seulement via le debounce resize déclenché en cascade par `showFullScreen()`/`showNormal()`), pour éviter un bref affichage à l'ancien zoom avant que le debounce ne rattrape 150 ms plus tard.
- **Piège à ne pas réintroduire** : ne pas remettre `_manual_zoom = True` dans `fit_zoom_to_window()` — ça casserait le re-fit automatique après un Ctrl+0 suivi d'un agrandissement de fenêtre.

## Piège performance — `_make_checkerboard_pil` (fond damier transparence)

`modules/qt/entries.py::_make_checkerboard_pil(w, h, tile)` génère le fond en damier affiché derrière toute image avec canal alpha (`_compose_on_checkerboard`, appelé dans `_display_single_page` de la visionneuse principale et dans les miniatures de la mosaïque). **Pas spécifique à une visionneuse ni à un mode** — touche ces deux points d'appel dès qu'une image transparente de grande taille est affichée.

Implémentée par tuilage par blocs (motif de base 2×2 cases construit une fois, puis répété via `paste()`), pas par une double boucle Python pixel par pixel — cette dernière approche invisible sur une page de comics classique ou une miniature (peu de pixels) provoquerait un gel UI perceptible sur une page verticale de webtoon (plusieurs millions de pixels). **Si un lag réapparaît sur l'affichage d'une image transparente de grande taille (quelle que soit la fenêtre), vérifier en premier qu'aucune boucle pixel par pixel n'a été réintroduite dans `_make_checkerboard_pil` ou une fonction similaire.**
