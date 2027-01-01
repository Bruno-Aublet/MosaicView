---
name: qt-tooltips
description: Info-bulles (vignette, widget, cellule de tableau). Utiliser pour tout tooltip, OverlayTooltip, setToolTip, hoverMoveEvent.
---

# Tooltips Qt — MosaicView

**Jamais `QToolTip` ni `widget.setToolTip(...)` natif Qt** (flashe ou disparaît aux micro-mouvements de souris sur un `QGraphicsView`, et ne respecte de toute façon ni le thème ni la police courante). Un seul mécanisme réutilisable dans tout le projet : `OverlayTooltip` (`modules/qt/overlay_tooltip_qt.py`) — un `QLabel` overlay repositionné près du curseur, stylé selon le thème, avec sa police mise à jour dynamiquement.

Avant d'écrire le moindre code de tooltip, chercher si une instance `OverlayTooltip` existe déjà sur la fenêtre/canvas courant (`self._overlay_tip`, `self.viewport()._overlay_tip`, etc.) et la réutiliser. Ne jamais en créer une deuxième sur le même widget parent.

## Trois façons d'utiliser `OverlayTooltip` selon le contexte

### 1. Canvas/vignettes (`QGraphicsView`, survol d'un item de scène)

`MosaicCanvas` (`mosaic_canvas.py`) expose deux méthodes qui délèguent à son `self._overlay_tip` :
```python
canvas.show_item_tooltip(html)   # affiche/replace le contenu
canvas.hide_item_tooltip()       # cache
```
À appeler depuis les hover events de l'item de scène (pas du canvas lui-même) :
```python
def hoverMoveEvent(self, event):
    c = self._canvas()
    if c:
        text = self._get_tooltip_text()
        c.show_item_tooltip(self._format_tooltip(text) if text else "")
    super().hoverMoveEvent(event)

def hoverEnterEvent(self, event):
    ...  # même logique que hoverMoveEvent

def hoverLeaveEvent(self, event):
    c = self._canvas()
    if c:
        c.hide_item_tooltip()
    super().hoverLeaveEvent(event)
```
Le canvas cache aussi le tooltip dans son propre `leaveEvent` (souris qui quitte tout le viewport, pas juste un item) :
```python
def leaveEvent(self, event):
    self.hide_item_tooltip()
    super().leaveEvent(event)
```
Voir dans `mosaic_canvas.py` les `hoverEnterEvent`/`hoverMoveEvent`/`hoverLeaveEvent` de `ThumbnailItem`/`DirItem` (côté item) et `MosaicCanvas.show_item_tooltip`/`hide_item_tooltip`/`leaveEvent` (côté canvas).

**Piège — texte recalculé seulement aux mouvements de souris** : une page modifiée pendant que le curseur reste immobile sur sa vignette (Annuler/Refaire au clavier) garderait l'ancien texte (poids, dimensions). `MosaicCanvas.refresh_item_tooltip()` recalcule le tooltip affiché pour l'item actuellement sous le curseur (`itemAt` sur la position du curseur, remontée jusqu'à l'item qui porte `_get_tooltip_text`, masqué sur la zone du nom), et ne fait rien si aucun tooltip n'est affiché (`OverlayTooltip.is_visible()`). Appelé par `undo_redo_qt.restore_state_qt` et `PanelWidget._set_page_marks` (type de page changé depuis l'onglet Métadonnées) ; à appeler aussi après toute autre modification d'une page qui peut survenir sans mouvement de souris.

**Texte de l'info-bulle d'une vignette** : `tooltips_qt.get_tooltip_text(state, idx)`. Ordre : nom ; marques de la page (altérée, extension corrigée) ; séparateur et archive d'origine (plusieurs sources seulement) ; séparateur et **type de page** du ComicInfo.xml, seulement s'il est défini (`comic_info.page_type_of`, libellé `page_type_label`, clé `tooltip.page_type`), pour ne jamais avoir deux séparateurs de suite ; séparateur ; poids (`utils.format_file_size`, unité et séparateur décimal de la langue), dimensions, résolution, DPI, profondeur de couleur, images d'une animation. `page_type_label` (même module) est aussi le libellé de la colonne Type du tableau Pages (skill `tabs`).

### 2. Widget quelconque d'un QDialog (QCheckBox, QLineEdit, header de tableau...)

Suivi automatique Enter/MouseMove/Leave, sans toucher aux événements du widget :
```python
self._overlay_tip.track(widget, html)       # installe le suivi, un texte par widget
self._overlay_tip.set_tracked_html(html, widget)  # met à jour le texte après coup (ex. retranslate())
self._overlay_tip.untrack(widget)            # retire le suivi
```
Exemple réel (`ResizeDialog.__init__`, `resize_dialog_qt.py`) :
```python
def _tip_html():
    text = _("dialogs.reduce_size.multi_page_width_tooltip")
    escaped = _html.escape(text).replace("\n", "<br>")
    return (
        f'<table style="max-width:360px;white-space:normal;">'
        f'<tr><td>{escaped}</td></tr>'
        f'</table>'
    )
self._overlay_tip.track(self._multi_page_cb, _tip_html())
```
**Widget désactivé** : `track()` couvre aussi un widget désactivé (`setEnabled(False)`, ou parent désactivé), sans rien à faire de plus. Qt ne livre plus `Enter`/`MouseMove` à un widget désactivé, donc `_MouseTracker` ne se déclenche pas sur lui ; c'est `_DisabledWidgetsTracker` qui prend le relais : un filtre unique installé sur l'application au premier `track()` (`_register_for_disabled_widgets`), qui voit passer tous les `MouseMove` (même ceux qu'aucun widget ne reçoit), retrouve le widget sous le curseur (`QApplication.widgetAt` puis ses parents) et, si c'est un widget suivi et désactivé, affiche son texte (`_MouseTracker.html_for`). Il ne cache que le tooltip qu'il a lui-même affiché, et garde les `OverlayTooltip` en référence faible (fenêtre fermée → `isValid` avant de cacher). Piège : le `Leave` d'un widget actif voisin arrive après le `MouseMove` qui a affiché le tooltip du widget grisé ; `_MouseTracker` ne cache donc que son propre tooltip ou un tooltip sans widget (`_visible_widget in (obj, None)`), jamais celui d'un autre widget suivi. Ne s'applique pas à `_FixedTooltipFilter` ni à `_CellTooltipFilter` (un tableau entièrement désactivé n'affiche pas ses tooltips de cellule).

Si le texte peut changer (langue, valeur dynamique), rappeler `set_tracked_html(...)` dans `_retranslate()` — même règle que tout texte affiché (voir CLAUDE.md, retraduction à la volée).

**Piège — `set_tracked_html()` ne rafraîchit pas un tooltip déjà affiché à l'écran** : il ne fait que remplacer le texte stocké pour le widget ; le nouveau contenu n'apparaît qu'au prochain `Enter`/`MouseMove` détecté sur ce widget. Si le texte peut changer **sans que la souris bouge** — typiquement une icône bi-mode dont le tooltip dépend d'un état basculé par clic droit pendant que le curseur reste immobile dessus (ex. `_ViewerToolbar._update_straighten_tooltip`/`_update_sharpness_tooltip`, `viewer_toolbar_qt.py`, skill `viewers`), ou un indicateur de la statusbar dont le `refresh()` est rappelé juste après un clic ailleurs dans la même barre (skill `status-bar`) — appeler `force_refresh_visible(widget)` juste après `set_tracked_html(...)` dans tout handler de bascule d'état déclenché par un clic (pas un survol) :
```python
self._overlay_tip.set_tracked_html(tip, self._buttons["sharpness"])
self._overlay_tip.force_refresh_visible(self._buttons["sharpness"])
```
`force_refresh_visible(widget)` réaffiche immédiatement le tooltip avec son texte à jour si et seulement si le tooltip actuellement visible est bien celui de **ce** widget précis (no-op sinon — que le tooltip soit masqué, ou affiché pour un autre widget). `OverlayTooltip` mémorise pour quel widget le tooltip actuellement visible a été montré (`_visible_widget`, mis à jour par `show_tooltip(html, widget=...)`) — c'est cette info qui permet la comparaison. Ne jamais remplacer `force_refresh_visible(widget)` par un simple `if self._overlay_tip._label.isVisible(): self._overlay_tip.show_tooltip(html)` : `isVisible()` est vrai dès qu'un tooltip est affiché quel que soit le widget concerné, donc ce raccourci réaffiche le tooltip du mauvais widget dès que deux indicateurs/widgets suivis par le même `OverlayTooltip` peuvent voir leur `refresh()`/mise à jour de texte déclenchés l'un après l'autre dans la foulée d'un seul clic (ex. `StatusBar.refresh()`, qui recalcule les 3 indicateurs à la suite).

### 3. Cellules tronquées d'un `QTableWidget`

`_CellTooltipFilter` (même fichier) : n'affiche l'overlay que si le texte de la cellule dépasse la largeur de colonne. S'installe sur le viewport de la table, pas sur la table elle-même — voir les usages existants pour le pattern d'installation exact avant d'en ajouter un nouveau.

## Format HTML du contenu

Toujours `<table style="max-width:360px;white-space:normal;"><tr><td>texte</td></tr></table>`, jamais `<p>` : un bloc `<p>` affiché dans ce `QLabel` ajoute une ligne vide parasite en bas (Qt applique un `margin-bottom` aux blocs `<p>` dans ce contexte, pas aux `<table><td>`). `MAX_WIDTH = 340` est déjà appliqué par la classe (`self._label.setMaximumWidth(...)`) — le `max-width:360px` dans le HTML est une marge de sécurité pour le wrap interne, pas une largeur à recalculer.

**Hauteur** : `show_tooltip` agrandit le label à `heightForWidth(largeur)` après `adjustSize()`, avant de le placer. **Piège** : `adjustSize()` seul calcule la hauteur pour la largeur idéale du texte ; quand elle dépasse `MAX_WIDTH`, le texte prend plus de lignes et la dernière est coupée (visible surtout en grande police). Tests : `tests/test_overlay_tooltip.py`.

**Toujours lu en HTML, valeurs échappées par l'appelant** : le label de `OverlayTooltip` est en `Qt.RichText` déclaré (`__init__`), jamais en détection automatique (garde-fou `test_every_label_with_variable_text_declares_its_format`, `tests/test_check_plain_text_labels.py`). Tout texte venu d'ailleurs placé dans le contenu (nom de page, nom de fichier, métadonnée) passe par `html.escape` avant d'y être inséré, sauts de ligne remplacés ensuite par `<br>` (modèle ci-dessus) — sinon une balise `<img src="\\serveur\…">` dans un nom de page serait rendue au survol, et Windows contacterait ce serveur (CLAUDE.md, Sécurité n° 3).

**Contenu coûteux à calculer** : `is_visible_for(widget)` dit si le tooltip affiché est celui de ce widget. Un contenu cher (estimation de la mémoire d'un panneau, skill `status-bar`) n'est recalculé que dans ce cas ; pour qu'il soit juste dès l'apparition, le calculer sur `QEvent.Enter` dans un filtre installé sur le widget **après** `track()` (un filtre installé en dernier est appelé en premier, avant celui qui affiche le tooltip) — modèle : `StatusBar.eventFilter` / `_update_memory_tooltip`.

**Image dans un tooltip** : `<img src="file:///…" width=… height=…>` dans la cellule `<td>`. Le texte riche de Qt réduit l'image sans lissage : livrer l'image déjà à sa taille d'affichage (et en double taille pour un écran à haute densité, choisie par le code d'après `devicePixelRatioF()`), jamais une grande image réduite par `width`/`height`. Une adresse vient de `QUrl.fromLocalFile(chemin).toString()`, échappée par `html.escape(…, quote=True)`. Seulement pour une image de l'application : jamais un chemin ou une adresse venus d'un fichier de l'utilisateur (règle n° 3 de la section Sécurité de `CLAUDE.md`). Modèle : `status_bar_qt._gauge_icon_src`.

## Instanciation

Une instance par fenêtre/canvas, créée une fois :
```python
self._overlay_tip = OverlayTooltip(parent_widget)  # viewport() pour un QGraphicsView, le widget lui-même sinon
```
Penser à appeler `update_font()` quand la police change et `_apply_style()`/`apply_theme()` quand le thème change (déjà fait pour le canvas dans `_apply_theme_bg()` — reproduire le même câblage pour toute nouvelle instance).

## Pièges à ne pas reproduire

- **`setToolTip()` sur un `QAction` de `QMenu`** : ne s'affiche jamais dans l'usage normal d'un menu (le highlight au survol prend toute la place, pas de délai de hover) — inutile de l'ajouter sur un item de menu, ex. le sous-menu "Bases récentes" (`library_window.py`, `menubar_qt.py`).
- **Paramètre `tooltip` non renseigné** : si un helper de construction de bouton expose un paramètre `tooltip` optionnel (ex. `ico_creator_qt.py::_make_icon_btn`), vérifier qu'il est bien renseigné à chaque appel — un paramètre jamais passé ne sert à rien et doit être retiré plutôt que laissé mort dans la signature.

Si un vrai tooltip est voulu sur ce type de bouton/item, utiliser `OverlayTooltip` (méthode 2 ci-dessus), pas `setToolTip()`.
