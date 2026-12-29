---
name: page-straighten
description: « Redresser l'image », manuel (ligne tracée dans la visionneuse) ou automatique (page ou sélection). Utiliser pour straighten_tool_qt.py, deskew.py, deskew_qt.py, perform_straighten, perform_auto_straighten.
---

# Redressage d'image — MosaicView

Deux mécanismes **complémentaires**, ni l'un ni l'autre ne remplace l'autre :

1. **Redressage manuel** — l'utilisateur trace un **trait de référence** sur une image (bordure de case, ligne d'horizon...) directement dans la **visionneuse principale de lecture** (`ImageViewer`, `modules/qt/image_viewer_qt.py`), outil `"straighten"` de sa barre d'outils flottante. Le code interprète l'orientation du trait, en déduit l'angle de correction, applique une rotation libre. **La visionneuse est le SEUL point d'accès au mode manuel** : aucune commande dédiée dans le menu Images/menu contextuel, et l'icône de la colonne verticale n'est pas bi-mode (voir section dédiée plus bas) — le mode manuel ne se sélectionne que via l'icône straighten de la barre d'outils flottante de la visionneuse elle-même.
2. **Redressage automatique (deskew)** — détecte l'inclinaison **sans intervention** de l'utilisateur via la transformée de Hough (OpenCV). Reste fondamentalement une fonction batch séparée (`deskew_selected_qt`, sur la sélection courante de la mosaïque, sans fenêtre de prévisualisation), accessible depuis la colonne d'icônes (bouton mono-fonction), le menu Images, et le menu contextuel — **mais l'icône Redressage de la barre d'outils de la visionneuse est en plus bi-mode** (clic droit bascule manuel/auto) : en mode auto, un clic gauche sur l'icône lance `ImageViewer.perform_auto_straighten()`, qui applique le même algorithme de détection à la **seule page actuellement affichée** dans la visionneuse — une troisième voie d'accès, ni tout à fait "batch" ni "manuel avec trait", voir section dédiée plus bas.

Distinct de la rotation 90°/miroir de la mosaïque (voir skill `rotate-flip`) — **aucun code partagé**, malgré le mot "rotation" en commun. Le redressage (manuel ou auto) corrige une **inclinaison involontaire** avec un angle fin arbitraire ; `rotate-flip` fait pivoter une image **volontairement** de 90° exacts.

## Colonne d'icônes — mono-fonction automatique

**L'icône `straighten` de la colonne d'icônes n'est pas bi-mode** : elle ne déclenche que le redressage **automatique en lot** (`deskew_selected_qt(...)` sur la sélection courante de la mosaïque), au même titre que ses homologues du menu Images et du menu contextuel. Le clic droit sur cette icône n'a pas d'effet spécial (pas de bascule de mode) ; son tooltip est fixe (`tooltip.straighten` = "Redresser l'image automatiquement"). Le callback `"straighten"` de la colonne d'icônes (`icon_toolbar_qt.py`) pointe directement vers le même callback que `deskew_selected` du menu.

**`state.straighten_mode` reste utilisé, mais uniquement par l'icône bi-mode straighten interne à la barre d'outils de la visionneuse** (voir section dédiée plus bas) — `PanelWidget._set_straighten_mode()` persiste ce mode. La colonne d'icônes n'a pas de bi-mode équivalent.

**Activation** : `has_selected_images()` (`_ACTIVATION_RULES["straighten"]`, `icon_toolbar_qt.py`).

## Où lire la suite

Le détail est dans des fichiers annexes de ce dossier. **Avant de modifier du code, lire en entier l'annexe du sujet concerné.**

| Annexe | À lire pour | Sections et passages cités ailleurs |
|---|---|---|
| `manuel.md` | Trait tracé dans la visionneuse, panneau d'angle, icône de sa barre d'outils (manuel et automatique) | « Redressage manuel », « Le canvas », « Calcul de l'angle », `_StraightenAnglePanel`, « Persistance du trait entre pages », « Icône Redressage de la barre d'outils », « Piège transversal » |
| `automatique.md` | Détection de l'inclinaison, redressage de la sélection, fenêtre de résumé | « Redressage automatique (deskew) », « Détection de l'angle », « Orchestration », `_DeskewSummaryDialog` |

« Plus haut », « plus bas », « ci-dessus » ou « ci-dessous » peuvent désigner un passage d'un autre de ces fichiers : le retrouver par ce tableau. Une nouvelle information va dans l'annexe de son sujet, pas ici.

## Points d'entrée UI

**Automatique (en lot) — trois points d'entrée**, tous conditionnés à `has_selected_images()` :

1. **Menu contextuel** (clic droit mosaïque, skill `qt-context-menus`) — entrée `context_menu.image.straighten_auto` de `_populate_images_menu` (`menubar_qt.py`), reprise par `show_image_context_menu` (`context_menus_qt.py`) → `callbacks['deskew_selected']`.
2. **Barre de menu** — `menubar_qt.py`, même clé/callback.
3. **Colonne d'icônes** — bouton `straighten`, mono-fonction, pointe directement vers le même callback `deskew_selected`.

Callbacks (`PanelWidget._deskew_callbacks()`) : `parent`, `save_state`, `render_mosaic`, `update_button_text`, `refresh_status`, `canvas`, `state`, `rollback` — même forme que `_image_transforms_callbacks()` du skill `rotate-flip` (worker + overlay + annulation), plus `parent` pour le centrage de la fenêtre de résumé.

**Manuel (unitaire) — un seul point d'entrée** : l'icône bi-mode `straighten` **de la barre d'outils de la visionneuse principale** (section "Icône Redressage de la barre d'outils" plus haut), une fois la visionneuse déjà ouverte par un autre moyen (double-clic sur une vignette). Il n'existe pas de point d'entrée dédié depuis la mosaïque ou les menus qui ouvrirait directement la visionneuse sur cet outil.

**Cette distinction est définitive** : même si d'autres commandes rejoignent un jour la barre d'outils de la visionneuse, l'icône bi-mode de la colonne d'icônes et ses 2 entrées de commande (menu contextuel, barre de menus) doivent SURVIVRE, précisément parce qu'ils restent le seul accès au traitement par lot — `perform_auto_straighten()` ne traite jamais qu'une seule page (celle affichée dans la visionneuse), jamais la sélection de la mosaïque ; ne pas confondre avec `deskew_selected_qt` qui reste le seul moyen de traiter un lot.

## Traductions

`locales/fr.json` (et 45 autres langues, dont les 3 variantes CSUR régénérées par script) :
- `context_menu.image.straighten_auto`.
- `tooltip.straighten` (nom du bouton mono-fonction de la colonne d'icônes/fenêtre de config des icônes, "Redresser l'image automatiquement") + `tooltip.straighten_mode_0`/`straighten_mode_1` (tooltip dynamique au survol de l'icône bi-mode **de la barre d'outils de la visionneuse uniquement**, selon le mode courant).
- `dialogs.straighten_viewer.instruction` + `angle_label` — utilisées par le panneau d'angle (voir plus haut).
- `viewer.toolbar_straighten_tooltip` (icône de la barre d'outils, préfixe en gras du tooltip bi-mode) + `viewer.toolbar_crop_instruction` (même traitement pour le crop) + `buttons.validate_straighten` (bouton "Valider" flottant, partagé avec `buttons.validate_crop`) + `messages.warnings.no_straighten_line.title`/`.message` + `messages.errors.straighten_failed.title`/`.message` — propagées aux 45 langues + 3 CSUR.
- `messages.warnings.no_skew_detected.title`/`.message` (« Inclinaison non mesurable » : redressage automatique unitaire depuis la barre d'outils quand aucun angle fiable n'est trouvé sur la page affichée ; le message indique comment passer en mode manuel) et `messages.warnings.page_already_straight.title`/`.message` (même cas pour une page mesurée droite). **Piège de vérification tlh/sjn/qya** : un mot fictif "calqué" sur une clé existante peut malgré tout ne pas être un mot réellement construit — un vrai mot se convertit intégralement en CSUR par les scripts de conversion, tandis qu'un néologisme non reconnu reste partiellement visible en latin dans le résultat régénéré. Toujours vérifier chaque mot d'une phrase fictive par grep dans le fichier source avant exécution, même quand la phrase est calquée sur une clé existante.
- `labels.deskewing` (overlay de progression, placeholder `{percent}`).
- `dialogs.deskew_summary.title`/`message` (placeholder `{success}`) et `already_straight`/`not_measurable`/`errors` (libellés de section, placeholder `{count}`) — fenêtre de résumé. Le titre dit « Redressage automatique », comme le reste de l'outil : jamais « redressement », qui a un autre sens.
- `context_menu.canvas.reset` — la ligne "renumérotation → auto" a une ligne sœur juste après, "redressage automatique → manuel".

Vocabulaire fictif réutilisé pour "redresser" (jamais réinventé) : sindarin `taerechad` (nom, « fait de rendre droit », `taer` + `echad-`) / `Echado taer` (verbe), inclinaison = `pend` (attesté « pente »), quenya `Lempina`, klingon `wanmoH` (canon `wan` « être droit » + causatif ; nom `wanmoHghach`, inclinaison = `tomghach`). Pour "angle" : klingon `tajvaj` (canon), sindarin `pend` (même mot que l'inclinaison), quenya `Rembë`. En sindarin, ne pas employer le néologisme Eldamo `tírada-` (« redresser ») : il entre en collision avec `Tírad` (« visionneuse »). Voir skill `add-translation` pour la procédure complète (fr d'abord, jamais enchaîner sans autorisation explicite, lexiques de référence tlh/sjn/qya).

**Mode d'emploi** (skill `user-guide`) : section « Redresser » de `_HelpDialog._SECTIONS` dans `user_guide_qt.py` (`help.straighten` / `help.straighten_content`). Son texte décrit le redressage automatique (accès, coins blancs, plusieurs pages) et la fenêtre de résumé avec ses quatre cas (pages redressées, déjà droites, non mesurables à redresser à la main, en erreur), puis renvoie à la section « Outils de la visionneuse » pour le manuel. Un changement des cas du résumé (`_DeskewSummaryDialog`) ou de leur sens se reporte dans ce texte, dans toutes les langues.

## Comment étendre

- **Ajuster la frontière horizontale/verticale du manuel** (actuellement 45° pile) : uniquement `if abs_angle <= 45:` dans `modules/qt/straighten_geometry.py::line_to_correction` — la même convention est dupliquée dans `deskew.py::detect_skew_angle`, à modifier en parallèle si on change l'une sans l'autre volontairement.
- **Ajuster les seuils de fiabilité du deskew automatique** (`_MIN_LENGTH_FRACTION`, `_PEAK_WINDOW_DEG`, `_MIN_PEAK_SEGMENTS`, `_MIN_PEAK_RATIO`, `_DIAGONAL_TOLERANCE_DEG`, les seuils Canny dans `deskew.py`) : valeurs empiriques, voir section dédiée — avant tout changement, mesurer sur la page réelle qui pose problème (script hors application, ou `print()` de diagnostic dans `detect_skew_angle` / `_peak_angle`) (voir piège CLAUDE.md "toujours diagnostiquer avec des prints avant d'appliquer un fix"), jamais deviner un nouveau seuil à l'aveugle.
- **Changer l'algorithme de rotation** : `entries.rotate_page_image`, commune au manuel (`straighten_tool_qt.py::perform_straighten`) et à l'automatique (`deskew.py::deskew_entry`, image fixe) ; l'image animée passe par sa propre lambda dans `deskew_entry`.
- **Appliquer le redressage manuel à plusieurs pages d'un coup** : n'existe pas (le manuel reste strictement page par page) — si demandé un jour, s'inspirer directement du pattern déjà en place pour l'automatique (`_run_deskew`/`_DeskewWorker`) plutôt que de le réinventer.
- Respecter les 9 règles UI Qt obligatoires du CLAUDE.md pour toute nouvelle fenêtre des deux mécanismes — voir en particulier le piège du thème dynamique documenté dans la section `_DeskewSummaryDialog` ci-dessus (et le piège transversal `OverlayTooltip`/thème dynamique documenté dans le skill `viewers`).

## Tests

`tests/test_deskew.py` (sans Qt : `deskew.py` et `straighten_geometry.py` n'importent pas PySide6) : page de traits horizontaux tournée d'un angle connu (`lined_page`), détectée avec l'angle et le signe à appliquer par `PIL.Image.rotate`, puis ressortie droite (angle redétecté nul) ; page droite, page blanche, fichier non image inchangés ; format, mode, profil ICC gardés, JPEG resté JPEG, GIF animé avec toutes ses images ; page à palette (coins blancs quelle que soit sa première couleur, trait lissé, transparence et DPI gardés), page 1 bit (coins blancs, mode gardé), page CMJN (vrai blanc) et page transparente (coins blancs opaques), par `rotate_page_image` ; page grise 16 bits détectée ; cadre noyé dans des centaines de traits en tous sens (`framed_page`, `stroked_page`) détecté à 0°, 2,5° et −4,1°, grande page à peu de traits tournée de 4,09° (bord long coupé par le pas de 1° de Hough) détectée, traits sans direction dominante et hachures à 45° non mesurables — ces pages échouaient avec l'ancien calcul (longueur à la moitié du petit côté, médiane de tous les angles) ; page mesurée droite (`ALREADY_STRAIGHT`) jamais confondue avec une page non mesurable (`NOT_MEASURABLE`), angle déjà mesuré appliqué par `apply_skew_angle` sans nouvelle détection, worker qui range pages redressées, droites, non mesurables et vraies erreurs chacune dans sa liste, image non écrite retirée ; `line_to_correction` (trait nul, horizontal, montant dans les deux sens de tracé, presque vertical et son signe) et même convention que la détection automatique. **Piège** : un changement des seuils de Canny/Hough ou du vote peut faire échouer ces tests sur les pages synthétiques ; vérifier alors sur de vraies pages avant d'ajuster un test, et vérifier qu'un nouveau test échoue bien avec le calcul qu'il est censé remplacer.

La fin du redressage automatique sur le thread Qt (`_run_deskew`) est exécutée par `tests/test_operation_lifecycle.py` (fixture `run_deskew`, faux worker et fausse `_DeskewSummaryDialog`) : fin normale (changement enregistré, résumé affiché), lot sans page redressée (document non marqué modifié), annulation qui rend le document, fichier fermé pendant l'opération (rien touché), résultat tardif d'un document remplacé ignoré.

## Pièges connus

### Commun aux deux
- **Invalidation de cache complète (variante A)** dans les deux mécanismes — voir skill `apply-image-operation` pour la distinction exacte entre variante (A) complète et (B) partielle (cette dernière utilisée par `rotate-flip`).
- **Activation identique pour les deux modes** (`has_selected_images`).
- **Mode d'emploi** : une section dédiée (`help.straighten_content`, voir la section « Traductions ») décrit l'automatique et renvoie à la section « Outils de la visionneuse » pour le manuel.

## Références croisées

- `rotate-flip` — l'autre mécanisme de rotation de MosaicView (90°/miroir) ; le deskew automatique en reprend directement le squelette worker/overlay/rollback (`_run_deskew` ≈ `_run_transform`), comparer les deux pour toute évolution du pattern commun.
- `apply-image-operation` — pattern général suivi en variante (A) complète par le manuel ET l'automatique.
- `undo-redo` — mécanique de l'historique global de l'appli, utilisée directement par le manuel (pas d'historique local séparé) et un seul point pour tout le lot côté automatique.
- `viewers` — la visionneuse principale (`ImageViewer`) contient le redressage manuel comme outil de sa barre d'outils flottante ; le deskew automatique n'a pas de fenêtre de prévisualisation. Voir en particulier sa section "Barre d'outils flottante" pour l'architecture complète partagée avec le crop, et son piège transversal `OverlayTooltip`/thème dynamique.
- `page-crop` — l'autre outil de la même barre d'outils ; les deux se gatent mutuellement sur le clic-gauche du canvas et partagent le même bouton "Valider" flottant.
- `icon-toolbar` — bouton `straighten` de la colonne d'icônes, mono-fonction : déclenche uniquement le redressage automatique en lot (`deskew_selected`), activé si `has_selected_images()`. Le bi-mode manuel/auto (bascule au clic droit) n'existe que sur l'icône de la barre d'outils de la visionneuse (skill `viewers`).
- `qt-context-menus` — les deux entrées du menu contextuel clic droit.
- `add-translation` — procédure complète de traduction, lexiques de référence tlh/sjn/qya, vocabulaire "redresser"/"angle" déjà établi et réutilisé.
- `comicinfo-metadata-editor` — mise à jour des dimensions de page dans `ComicInfo.xml` après redressage, manuel comme automatique.
- `user-guide` — absence actuelle de section dédiée pour les deux mécanismes.
- `qt-tooltips` — le tooltip enrichi de l'icône Redressage (titre + instruction) suit le pattern `OverlayTooltip` standard du projet.
