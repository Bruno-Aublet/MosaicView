# Visionneuse — comparaison avant / après

Annexe du skill `viewers`. Règles absolues et sommaire : `SKILL.md`, à lire en premier.

### Principe

Sélectionner un outil de `COMPARE_TOOLS` (`viewer_compare_qt.py`) coupe la visionneuse en deux cadres : « Avant » (la page) et « Après » (la page avec le réglage en cours). **La page n'est modifiée qu'au clic sur « Appliquer »**, toujours depuis ses propres octets : dix essais ne font qu'une perte et une seule étape d'historique. « Appliquer » quitte l'outil ; « Annuler » et Échap reviennent au réglage de départ.

`CompareTool` nomme, pour chaque outil, les méthodes de son mixin viewer et son panneau :

| Champ | Rôle |
|---|---|
| `settings` | `()` → réglages pour `adjust_entry`, `None` s'ils ne changent rien |
| `refusal` | `(entry)` → `None`, ou une fonction `() -> str` qui dit pourquoi l'outil ne peut rien sur la page (jamais un texte déjà résolu : il doit suivre la langue) |
| `apply` | applique le réglage du panneau, vrai si c'est fait |
| `reset` | remet le panneau sur la valeur de départ, sans condition : c'est l'appelant qui décide |
| `follows_page` | vrai si le panneau montre aussi l'état de la page (outils à radios, `transparence-modes.md`) : `reset` est alors appelée à chaque page et garde elle-même le choix en attente |
| `own_work` | vrai si l'outil garde lui-même son travail page par page (transparence) : pas de valeur de départ (`reset` : `None`), et `_compare_touched` ne compte pas, `settings` seule dit s'il y a quelque chose à appliquer. Le travail survit au changement de page et d'outil, n'est jamais essayé sur une autre page, et s'annule par `_cancel_tool_work` / `_on_escape`, pas par `_cancel_compare` |
| `panel` | attribut de `_ViewerToolbar` qui porte le panneau de réglage (une propriété si l'outil a deux panneaux : `_current_sharpness_panel`) |

`_single_image_refusal` est le refus commun des outils qui n'écrivent qu'une image (animation, TIFF de plusieurs pages) ; `_format_refusal` y ajoute un choix que le format de la page ne peut pas garder.

Le panneau de l'outil appelle `_compare_setting_changed()` à chaque changement de valeur, et rien d'autre : ni aperçu, ni application au relâchement.

### Un seul canvas, deux côtés

- **« Après » porte la géométrie du canvas** (`display_offset_x`, `_current_pixmap`…) : un clic d'outil y tombe juste sans calcul particulier. « Avant » est la même image, dessinée `before_shift()` pixels plus à gauche (`paint_before_side`).
- **`page_area()` → `(x, y, largeur, hauteur)`** : zone où la page est placée, intérieur du cadre « Après » en comparaison, tout le canvas sinon. Tout calcul de place ou d'échelle de la page passe par elle, jamais par `canvas.width()` / `height()`.
- **Les cadres commencent sous la barre, le panneau de l'outil et les boutons** (`_controls_bottom`, d'après leurs `sizeHint`). La barre ne se masque donc pas pendant une comparaison (`_ViewerToolbar._on_hide_timeout` relance son décompte). `_on_resize_debounced` refait les lignes de la barre **avant** de replacer la page, sa hauteur en dépendant.
- Titres, dimensions, poids, écart et rappel des gestes sont dessinés (`paint_compare_captions` ; rappel : `gesture_hint_qt.paint_gestures`, commun avec l'aperçu de la compression), donc relus dans la langue courante à chaque dessin. Textes : `viewer.compare_*`. Les titres sont `viewer.compare_before` / `compare_after`, pas ceux de l'aperçu des lots (`dialogs.page_preview.*`), qui parlent de compression dans certaines langues.
- **Bandeau « 16 → 8 bits »** : au bas des cadres (`page_area()`), pour ne cacher ni les poids ni le rappel des gestes.
- **Geste d'outil sur la page** (pipettes des niveaux et de la transparence, `on_after_page(pos)`) : seulement dans la page **et** dans `page_area()`. Agrandie, la page dépasse de son cadre et passe sous « Avant ». Ailleurs, curseur grisé et clic sans effet (`compression-niveaux.md`, « Le cas des niveaux »).

### Calcul de l'essai

- `_CompareWorker` (un `QThread` par comparaison) applique `image_processing_qt.adjust_entry` à une **copie** de la page, sans ses objets d'affichage (`_DISPLAY_KEYS` : un `QPixmap` ne doit pas être détruit dans ce thread). C'est la fonction qu'emploie aussi `apply_image_adjustments` : image et poids montrés sont ceux du résultat.
- Les demandes sont numérotées. Une réponse plus ancienne que la dernière affichée, ou demandée pour une autre page, est ignorée ; les demandes intermédiaires sont sautées.
- **Résultat déjà dessiné par l'outil** (`DRAWN_IMAGE` dans les réglages : image PIL) : montré aussitôt, le worker ne fait que l'encoder au format de la page pour donner son poids. Seule la réponse à la dernière demande est alors affichée (`_compare_answer_is_late`), une plus ancienne effaçant un instant le dernier geste. L'outil donne une **nouvelle** image à chaque geste, jamais la même modifiée : le worker la lit, et c'est en la comparant à la précédente qu'un changement est vu.
- **Calcul annoncé** (exigence de l'utilisateur : ne jamais laisser croire que rien ne se passe) : `_follow_compare_wait`, appelée à chaque demande, réponse ou abandon, pose `_compare_waiting` après `_WAIT_MESSAGE_DELAY_MS`, délai sans lequel le message clignoterait pendant qu'on fait glisser une réglette. Le message est un cartouche sur l'image d'« Après » (`_paint_wait_message`), répété à la place du poids. Texte selon l'outil : `_compare_wait_text` (`dialogs.page_preview.compressing` ou `computing`). Résultat déjà dessiné par l'outil (`_compare_is_drawn`) : pas de cartouche, seul le poids manque.
- La page est suivie par ses octets (`_compare_source`) : changée de page ou modifiée depuis la mosaïque, l'essai est refait sur elle.

### Réglage en attente

- `_compare_touched` : le réglage a été modifié depuis le départ. Il est gardé au changement de page et s'essaie sur la nouvelle, la page quittée restant intacte.
- `_compare_has_work()` : active « Appliquer » / « Annuler » (`_validate_tool_has_work`), et compte dans `_has_unvalidated_work` (question à la fermeture).
- Changer d'outil ou re-cliquer sur l'icône abandonne le réglage sans question (sauf outil `own_work`) : la page n'a pas été touchée. `_sync_compare` appelle le `reset` de l'outil quitté et de l'outil ouvert ; `set_active_tool` n'a rien à faire pour eux.
- `_reset_compare_tools()` (ouverture, changement de page, undo/redo) remet tous les outils au départ, sauf celui dont un réglage attend (un outil `follows_page` est toujours resynchronisé, son choix en attente gardé).
- `_restart_compare()` reprend la comparaison à zéro en gardant l'outil : bascule netteté / netteté adaptative, dont les panneaux n'ont pas la même hauteur.
- Une page refusée n'a pas de travail en attente ; l'outil reste ouvert et la raison s'affiche à la place d'« Après ». L'icône d'un outil ouvert reste donc sélectionnée même grisée.

### Ajouter un outil

1. Une ligne dans `COMPARE_TOOLS` : les boutons et leur place en découlent.
2. Les quatre méthodes dans le mixin viewer de l'outil ; son `perform_*` rend vrai ou faux et reste appelable par une macro.
3. Un essai n'écrit jamais dans `entry`.

Garde-fous : `tests/test_viewer_compare.py`, `tests/test_choice_panel.py`, `tests/test_viewer_zoom.py`.
