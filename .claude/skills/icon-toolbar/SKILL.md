---
name: icon-toolbar
description: Colonne d'icônes verticale (boutons, ordre, activation, taille, réglette et choix de langue en bas). Utiliser pour icon_toolbar_qt.py, wheel_hook.py, ICON_DEFINITIONS.
---

# Colonne d'icônes — MosaicView

La colonne d'icônes est la barre verticale à gauche de la mosaïque, dans chaque panneau (deux instances indépendantes en split-view). Ce n'est pas une `QToolBar` Qt native : c'est une grille de `QLabel` cliquables (`IconLabel`) dans un `QGridLayout`, avec drag & drop interne pour réordonner, plus un footer (taille icônes, réglette vignettes, combo langue, copyright).

## Fichier unique — `modules/qt/icon_toolbar_qt.py` (~2200 lignes)

Tout vit dans ce seul fichier, sauf le hook molette global du combo langue (`modules/qt/wheel_hook.py`, voir « Molette sur le combo langue ») :
- **`ICON_DEFINITIONS`** : liste ordonnée de tous les boutons connus de l'appli (actifs par défaut + "hors layout par défaut"). Chaque entrée : `{"id", "tooltip_key", "png"}`, parfois `"img_path"` (icône hors dossier `icons/`, ex. mail/paypal) ou `"png_alt"/"tooltip_key_alt"` (bouton à deux états : `split_ui` change d'icône et de tooltip, `animated_gif` seulement de tooltip).
- **`DEFAULT_LAYOUT`** : sous-ensemble d'ids d'`ICON_DEFINITIONS`, dans l'ordre, affiché par défaut pour un nouveau profil (avant toute personnalisation utilisateur).
- **`_ACTIVATION_RULES`** : dict `id → callable(state_getters) -> bool | None`. `None` = toujours actif (jamais grisé).
- **`class IconLabel(QLabel)`** : une icône. Survol, focus clavier, clic gauche (déclenche l'action), clic droit (spécial `renumber`/`apply_save`/`open_mail`/`scan_import`), drag & drop.
  - Clic droit sur `open_mail` → `_show_mail_context_menu()` (menu "copier l'adresse") ; clic gauche → callback `open_mail` de `toolbar_callbacks` (`build_icon_toolbar`, ouvre le client mail). Les deux passent par `get_support_email()` (`modules/qt/utils.py`), jamais l'adresse en dur — reconstruite à partir de morceaux séparés pour ne pas apparaître en clair dans le repo public (cible de scraping). Même fonction réutilisée par les skills `menu-bar` et `scan`.
- **`class IconGrid(QWidget)`** : le `QGridLayout` conteneur, gère la logique de drop (calcul de l'index d'insertion, indicateur visuel rouge).
- **`class ThumbSizeSlider`** / **`class LanguageComboWidget`** : les deux widgets du footer, sous les boutons `[−][⚙][+]`.
- **`class _IconConfigDialog(QDialog)`** : fenêtre non-modale de configuration (icônes actives ↔ masquées, checkboxes réglette/combo).
- **`class IconToolbarQt(QWidget)`** : le widget racine, orchestrateur de tout ce qui précède.
- **`build_icon_toolbar(mw, *, is_primary=True)`** : factory appelée par `panel_widget.py`, construit `state_getters` et `callbacks` et instancie `IconToolbarQt`. `mw` est toujours le `PanelWidget` lui-même (panel1 ou panel2), `mw._main_window` donnant accès à `MainWindow`. **Asymétrie à connaître** : panel1 reçoit les callbacks bruts (`build_menubar_callbacks(mw)`), panel2 la version enveloppée (`mw._build_menubar_callbacks()`, qui pointe le singleton `modules.qt.state.state` sur panel2 le temps de l'appel). Un callback de panel1 qui lit le singleton dépend donc de l'invariant « singleton == panneau actif » (voir skill `panels`) — pour tout nouveau callback, préférer une méthode de `PanelWidget` qui utilise `self._state`. Toute entrée qui a besoin du panneau doit recevoir `mw` (le `PanelWidget`), jamais un de ses widgets internes (ex. `open_library` → `mw._open_library`, voir skill `library`).

## Ajouter une nouvelle icône

1. Déposer le PNG dans `icons/` (ou ailleurs si `img_path` est utilisé, voir `open_mail`/`donation`).
2. Ajouter une entrée dans `ICON_DEFINITIONS` avec un `id` unique, le nom du PNG, et une `tooltip_key` (clé de traduction — `None` seulement si le tooltip est géré autrement, ex. `renumber` qui a un tooltip dynamique selon son mode).
3. Si le bouton doit apparaître par défaut : l'ajouter à `DEFAULT_LAYOUT` à la position voulue. Sinon il reste disponible via la fenêtre de configuration (`⚙`) dans la colonne "masquées".
4. Ajouter une règle dans `_ACTIVATION_RULES` (ou `None` si toujours actif) — s'appuie sur les clés de `state_getters` (voir le dict `state_getters` de `build_icon_toolbar` pour les state_getters existants : `has_file`, `has_images`, `has_selection`, `has_selected_images`, `has_undo`, `has_redo`, `single_image_selected`, etc. — en ajouter un nouveau si besoin).
5. Ajouter le callback correspondant dans le dict `toolbar_callbacks` de `build_icon_toolbar`, typiquement en réutilisant une entrée déjà présente dans `cb` (`build_menubar_callbacks`/`mw._build_menubar_callbacks`) — la colonne d'icônes et le menu bar partagent la même couche de callbacks, ne pas dupliquer la logique métier.
6. Ajouter une entrée dans `IconToolbarQt._LABEL_KEYS` — clé de traduction du **nom affiché dans la fenêtre de configuration** (`_IconConfigDialog`), distincte de `tooltip_key`. Sans ça, `_get_icon_label()` retourne l'`id` brut non traduit.
7. Si le bouton a un tooltip fixe (pas dynamique comme `renumber`/`split_ui`/`animated_gif`/`apply_save`, qui ont chacun leur branche dans `IconLabel.enterEvent`), rien d'autre à faire : `IconLabel.enterEvent` résout `tooltip_key` automatiquement via `OverlayTooltip` (skill `qt-tooltips`) — ne jamais appeler `setToolTip()` natif. **Texte d'un seul tenant, sans `\n`** (ex. `tooltip.batch_all_to_cbz`, icône `batch_all_cbz`) : `OverlayTooltip` coupe lui-même ses lignes à sa largeur maximale (`MAX_WIDTH`) ; des retours à la ligne écrits dans la traduction s'ajoutent à ces coupures et donnent des lignes en escalier dès qu'une ligne dépasse cette largeur (langue plus longue, police plus grande). Les anciennes infobulles des lots en ont encore, assez courtes pour tenir en français.

**Ne jamais** coder en dur un texte de tooltip ou de label — toujours passer par une `tooltip_key`/entrée `_LABEL_KEYS` résolue via `_()`, cf. règle CLAUDE.md sur le texte codé en dur.

## Activation/désactivation contextuelle (icône grisée)

`IconToolbarQt.refresh_states()` parcourt `self._icon_widgets` et appelle `_is_active(icon_id)` pour chaque icône, qui exécute la règle correspondante dans `_ACTIVATION_RULES` contre `state_getters`. Une exception dans la règle est absorbée silencieusement (`return False` — l'icône se grise plutôt que de crasher).

**Sous-dossier** : avant toute règle, `_is_active` rend inactive toute icône sauf `flatten_directories` quand le getter `in_subfolder` est vrai (`state.current_directory` non vide), et `IconLabel.mousePressEvent` ignore le clic droit (mode de renumérotation, mail, journal de numérisation). Règle complète et autres points d'entrée : skill `flatten-directories`, « Dans un sous-dossier ».

Une icône grisée n'est pas désactivée au sens de Qt (`IconLabel.set_active` change seulement le pixmap et le curseur) : elle reçoit toujours les événements de souris. `IconLabel.enterEvent` affiche son tooltip qu'elle soit active ou non ; seul le fond de survol est réservé aux icônes actives (l'icône `renumber` le prend aussi grisée, pour signaler que son clic droit reste disponible).

`refresh_states()` doit être rappelé après **tout événement qui change l'éligibilité d'un bouton** : sélection modifiée, fichier ouvert/fermé, undo/redo empilé, etc. Chercher les appels existants dans `panel_widget.py` (grep `refresh_states(` / `_refresh_toolbar_states(`) comme modèle si un nouvel événement doit aussi déclencher un rafraîchissement.

Cas spécial `split_ui` (bouton à deux états, icône ET tooltip changent selon `split_active`) : `refresh_states()` gère aussi ce swap de pixmap (bloc `split_ui` juste après la boucle d'activation) — s'inspirer de ce bloc pour tout futur bouton bi-état plutôt que de forcer un cas via `_ACTIVATION_RULES` (qui ne gère que actif/grisé, pas le changement d'icône).

Cas spécial `animated_gif` (bouton bi-mode, une seule icône qui regroupe deux commandes des menus) : actif si un seul GIF animé est sélectionné (mode édition) **ou** si au moins 2 images le sont (mode création). Pas de swap de pixmap, seul le tooltip change (`tooltip_key` / `tooltip_key_alt`, choisi dans `IconLabel.enterEvent` selon le state_getter `selected_animated_gif`). Les conditions et le choix du mode au clic sont des fonctions locales de `build_icon_toolbar` (`_gif_create_entries`, `_selected_animated_gif`, `_animated_gif_action`), qui recopient les conditions des menus — voir skill `animated-gif` pour la liste des endroits à garder synchronisés. Même approche pour tout futur bouton qui fusionnerait plusieurs commandes : le mode est déterminé au clic par le callback, jamais par une valeur figée à la construction.

Cas spécial `apply_save` (bouton Enregistrer, plusieurs commandes d'enregistrement, mode changé au clic droit) :
- **Modes possibles** : fonction locale `_save_modes()` de `build_icon_toolbar`, mêmes conditions que les entrées du menu Fichier (`menubar_qt.py`), mode par défaut en premier. Images sans archive → `create_cbz` ; BD dont l'extension est dans `archive_names.CBZ_CONVERTIBLE_EXTS`, modifiée ou non → `apply_create_cbz` (« Convertir en CBZ ») seul (`save_as` y ferait la même chose) ; CBZ modifié → `apply_save_cbz` puis `save_as` ; CBZ non modifié → `save_as` ; sélection non vide → en plus `save_selection` et `save_to_folder`. Le dict `save_modes_def` associe chaque mode à la clé de son libellé dans les menus (`buttons.save_as`, `labels.apply_save_cbz`…) et au callback de `cb` qu'il appelle (`save-export`).
- **Choix de l'utilisateur** : `save_choice` (`mode`, `generation`), propre à l'instance, donc au panneau, non persisté. `_cycle_save_mode` (callback `cycle_save_mode`, clic droit dans `IconLabel.mousePressEvent`, ignoré si l'icône est grisée) passe au mode suivant, en boucle. `_current_save_mode` renvoie ce choix s'il fait encore partie des modes possibles et si `state.doc_generation` n'a pas changé (document fermé ou remplacé), sinon l'oublie et renvoie le mode par défaut. Elle est appelée par la règle d'activation (state_getter `save_mode`), donc à chaque `refresh_states()` : un choix devenu impossible est oublié dès le changement d'état, il ne revient pas si l'état redevient favorable.
- **Clic gauche / Entrée** : `_save_action` lance le callback du mode courant.
- **Tooltip** : `IconLabel._save_tooltip()` — libellé du mode courant (state_getter `save_mode_label`) suivi, après une ligne vide, de `tooltip.save_mode_hint` uniquement s'il y a plus d'un mode (`save_mode_count`). Les libellés des menus tiennent parfois sur deux lignes, d'où la ligne vide. Réaffiché au relâchement du clic droit (`_pending_tooltip`, même mécanisme que `renumber`).
- **Sans effet à la fermeture** : la fermeture d'un document modifié appelle toujours `apply_new_names`/`create_cbz_from_images` (skill `file-close`), quel que soit le mode choisi.
- **Ajouter une commande d'enregistrement** : une entrée dans `save_modes_def` et sa condition dans `_save_modes()`, à garder alignée sur le menu Fichier.

## Ordre et visibilité — persistance et réordonnancement

### Drag & drop interne (glisser une icône pour réordonner)

`IconGrid._calc_insert()` calcule la position d'insertion par distance de Manhattan au centre de la cellule la plus proche, puis décide avant/après selon le quadrant du curseur dans la cellule. `IconGrid.dropEvent` → `IconToolbarQt._reorder_by_drop()` modifie `self._layout` (liste d'ids, ordre d'affichage), sauvegarde en config, puis `_populate_grid()` reconstruit toute la grille.

Auto-scroll pendant le drag près des bords du `QScrollArea` : `IconGrid._update_auto_scroll()`/`_do_auto_scroll()`, indépendant du calcul d'insertion.

### Fenêtre de configuration (`⚙`) — `_IconConfigDialog`

Non-modale (`setModal(False)` + `setWindowModality(Qt.NonModal)`, conforme à la règle CLAUDE.md n°4), deux panneaux (actives / masquées) avec sélection multiple + flèches ← → pour déplacer, boutons Réinitialiser/OK/Annuler. `_do_ok()` applique `self._active_ids` à `tb._layout`, les checkboxes réglette/combo à `tb._show_thumb_slider`/`tb._show_lang_combo`, sauvegarde tout en config, puis `tb._populate_grid()`.

### Persistance — indépendante par panneau

Chaque panneau (1 et 2 en split-view) a ses propres clés de config, via `modules/qt/config_manager.py` :
- Panneau 1 : `icon_toolbar_layout`, `icon_size_index`, `show_thumb_slider`, `show_lang_combo` (méthodes `get_/set_` directes de `ConfigManager`).
- Panneau 2 : mêmes concepts sous `*_panel2`, exposés au panneau 2 via l'adaptateur `Panel2Config` qui redirige les mêmes noms de méthode (`get_icon_toolbar_layout`, etc.) vers les clés `_panel2` — **`IconToolbarQt` ne sait jamais si elle est panneau 1 ou 2**, elle appelle toujours les mêmes noms sur l'objet `config` qu'on lui a injecté.
- La **largeur** de la colonne (`buttons_column_width`/`buttons_column_width_panel2`, largeur du splitter interne du panneau, distincte du palier d'icône) n'est pas gérée par ce fichier : elle est lue/écrite par `session_restore_qt.py` (panneau 1) et `MosaicView.py::_open_split` (panneau 2), et contrainte par `PanelWidget._update_splitter_constraints()` (`panel_widget.py`). Voir piège dédié ci-dessous.

Il n'y a **aucune synchronisation automatique** entre les deux panneaux : personnaliser la colonne du panneau 1 ne change rien au panneau 2, et inversement. Si une tâche demande une synchro cross-panneaux, c'est un comportement nouveau à construire, pas un bug existant.

## Paliers de taille d'icône

```python
# ICON_SIZE_LEVELS — (taille px, colonnes max)
[(96, 3), (64, 4), (48, 5)]
```

Index 0 = grande (défaut), index 2 = petite. Boutons `[−]`/`[+]` du footer (`_decrease_icon_size`/`_increase_icon_size`) déplacent `_size_index` et appellent `_apply_size_change()` : vide les caches pixmap, sauvegarde en config, recalcule `_cols` selon la largeur réellement disponible (pas seulement le max du palier — `adapt_cols_to_width()` fait ce recalcul aussi au redimensionnement du splitter, voir `panel_widget.py::_on_splitter_moved`), reconstruit la grille, restaure le focus clavier sur l'icône qui l'avait (par `icon_id`, pas par référence Qt directe — le widget peut avoir été détruit par `deleteLater()` entre-temps).

`FOOTER_SCALE_LEVELS = [1.0, 0.8, 0.65]` fait rétrécir en parallèle la réglette de vignettes et le combo langue du footer (`_apply_footer_scale()`) — volontairement pas strictement proportionnel au palier d'icône, juste assez pour rester lisible aux petites tailles.

**Ajouter un 4e palier** : ajouter un triplet à `ICON_SIZE_LEVELS` et une valeur à `FOOTER_SCALE_LEVELS` à la même position — tout le reste (bornes des boutons `[−]/[+]`, `_update_size_buttons()`) lit dynamiquement `len(ICON_SIZE_LEVELS)`, pas de borne codée en dur à corriger ailleurs dans ce fichier.

## Footer — réglette vignettes et combo langue

Sous les boutons `[−][⚙][+]`, une ligne optionnelle (masquable indépendamment via les checkboxes de `_IconConfigDialog`) contenant `ThumbSizeSlider` (3 crans small/normal/large, Espace pour cycler — voir skill `mosaic-thumbnails` pour ce que ce slider pilote côté mosaïque) et `LanguageComboWidget` (liste déroulante des langues, coche ✓ sur la langue active, police spéciale appliquée par item pour les langues CSUR piqaD/Tengwar via `_LangComboDelegate` — voir skill `fonts` pour le mécanisme de sélection de police complet, dont ce combo est un cas particulier avec une taille fixe indépendante de l'offset global).  Puis un séparateur et le copyright cliquable (`_FooterLabel`, ouvre la licence — voir skill `license-window` pour la fenêtre elle-même et les autres points d'entrée).

### Molette sur le combo langue — hook global `modules/qt/wheel_hook.py`

La molette doit changer la langue quand le curseur survole `_LangCombo`, même si la fenêtre principale n'est pas la fenêtre active (une fenêtre non modale de l'appli a le focus). Qt ne livrant pas toujours la molette à une fenêtre inactive, un hook souris bas niveau Win32 (`WH_MOUSE_LL`, classe `WheelHook`) capte la molette dans son propre thread, la met en file, et `WheelHook._drain` (`QTimer` du thread Qt) la distribue via `_dispatch`.
- **Hook posé seulement quand il sert** : `WheelHook._on_timer` (toutes les 50 ms) appelle `_update_hook`, qui le veut (`_wanted`) si `_needs_hook` est vrai pour un combo : visible, curseur dessus, aucune autre fenêtre par-dessus (`_root_window_at`), fenêtre inactive (Qt livre lui-même la molette à la fenêtre active). Le thread, toujours en attente, est réveillé par `WM_APP` et pose ou retire le hook lui-même (`_apply_wanted`). **Piège** : ne jamais le laisser posé en permanence. Windows attend sa réponse à chaque mouvement de souris, dans toutes les fenêtres du système ; sa réponse est du Python, et un encodage JPEG garde le verrou de Python (GIL) plus de 100 ms sur une grande page : le pointeur freinerait partout pendant une compression. **Position relue par le timer, pas par les événements d'entrée et de sortie du combo** : une fenêtre qui s'ouvre ou se ferme sous un curseur immobile, ou un combo détruit, ne laisse pas le hook dans un mauvais état. Testé par `tests/test_wheel_hook.py`.
- **Instance unique** : `_wheel_hook_singleton` (`icon_toolbar_qt.py`), créé par le premier `_LangCombo.__init__`, qui démarre son thread et son timer (`install`) ; les combos suivants (panneau 2) s'y ajoutent par `register`, et s'en retirent par `unregister` sur `destroyed`.
- **Filtres de `_dispatch`**, tous nécessaires : fenêtre `ApplicationModal` sous le curseur → rien ; curseur hors du rectangle du combo → combo suivant ; **toute autre fenêtre posée sur le combo** → ignoré : `_root_window_at` (`WindowFromPoint` + `GetAncestor(GA_ROOT)`, fonctions déclarées sur une instance `ctypes.WinDLL("user32")` propre au module, pour ne pas changer `restype`/`argtypes` de `ctypes.windll.user32` dans tout le process) doit rendre la fenêtre du combo (`target.window().winId()`). Ce seul test couvre les fenêtres d'autres programmes (Explorateur), les fenêtres natives ouvertes par l'appli dans son propre process (assistant d'impression, pilote de scanner), les autres fenêtres Qt de l'appli et la liste déroulante du combo. Les tooltips (`OverlayTooltip`, `QLabel` enfant sans fenêtre Windows propre) ne changent pas la fenêtre racine et ne bloquent donc pas la molette.
- **Piège fenêtre recouvrante** : `QApplication.widgetAt()` ne connaît que les fenêtres Qt de l'appli — sur une fenêtre externe ou native posée par-dessus, il rend le combo caché dessous, ou `None`, et ne protège donc de rien. Comparer le process de la fenêtre sous le curseur à celui de l'appli ne suffit pas non plus : une boîte Ouvrir/Enregistrer sous native s'exécute dans le process de l'appli. Tout filtre de recouvrement doit raisonner sur le vrai Z-order Windows (fenêtre racine sous le curseur), jamais sur `widgetAt` ni sur le process.
- **Crans entiers, cumul symétrique** : le hook ne transmet que des crans entiers (`angleDelta` multiple de 120 : `QComboBox` change d'un élément par événement, quel que soit le delta). Les petits deltas d'un pavé tactile sont cumulés dans `WheelHook._wheel_accum` jusqu'à un cran, avec `int(... / 120)` qui tronque vers zéro. **Piège** : `delta // 120` arrondit vers −∞ — un petit mouvement ne faisait rien vers le haut et un cran entier vers le bas.
- **Pas de double traitement** : `_LangCombo.wheel_from_hook` ne fait rien si la fenêtre du combo est la fenêtre active (Qt livrera l'événement natif) ; à l'inverse `_LangCombo.wheelEvent` ignore l'événement natif quand la fenêtre est inactive (le hook s'en charge, cas « faire défiler les fenêtres inactives » de Windows), ainsi qu'un événement propagé alors que le curseur n'est pas physiquement sur le combo. Le drapeau `_from_hook` distingue l'appel venant du hook.

## Navigation clavier

Chaque widget focusable (icône, boutons `[−][⚙][+]`, slider, combo, copyright) implémente `keyPressEvent` avec ↑↓←→ pour circuler. `IconToolbarQt._navigate()` (grille d'icônes) et `_navigate_footer()`/`_navigate_footer_horiz()` (footer) gèrent la transition entre les deux zones. Si un nouveau widget est ajouté au footer, il doit exposer un attribut `._toolbar` pointant vers l'`IconToolbarQt` parente (pattern déjà suivi par `_FooterBtn`, `_ThumbSlider`, `_LangCombo`, `_FooterLabel`) et déléguer à `_navigate_footer`/`_navigate_footer_horiz` sur ↑↓←→.

## Conformité aux règles UI Qt obligatoires (CLAUDE.md)

Avant de considérer un changement sur cette colonne comme terminé, vérifier explicitement :
- Thème sombre/clair : `set_hover_color()` et `set_slider_theme()` doivent être appelés au changement de thème (appelés par `toggle_theme_qt.apply_theme`, une fois par panneau). `set_hover_color()` retient la couleur pour les prochains survols puis appelle `IconLabel.refresh_highlight()` sur chaque icône de la colonne, qui repose le fond de celle qui a le focus clavier (avec liseré, comme `focusInEvent`) ou de celle qui est sous le curseur (active, ou `renumber`, comme `enterEvent`). **Piège** : ces fonds sont posés une seule fois, à l'entrée du curseur ou du focus ; sans ce rappel, l'icône du thème qu'on vient de cliquer garde le fond de l'ancien thème tant que le curseur reste dessus. Tout nouveau fond posé sur une icône dans un gestionnaire d'événement doit aussi être reposé par `refresh_highlight`.
- Changement de langue à la volée : `update_language()` retraduit label réglette + tooltips footer + copyright ; `_IconConfigDialog._retranslate()` fait de même pour la fenêtre de config, connectée à `language_signal.changed` et déconnectée dans `_on_close()` (piège `deleteLater()` sans `finished` — voir CLAUDE.md règle UI n°2 : ce dialogue utilise `accept()`/`reject()` donc `finished` est bien émis, mais si un futur dialogue dérivé change ce comportement, revérifier).
- `_IconConfigDialog` est non-modale, barre de titre dessinée par Qt (titre posé par `set_window_title`, skill `window-title`). Centrage : `setWindowFlags(Qt.Window)` (obligatoire, sinon `move()` avant `show()` est sans effet — absent = régression silencieuse) + `position_dialog_on_parent(dlg, panel)` appelé dans `_open_config_window` **avant** `dlg.show()`, pattern standard sans flash (voir `dialogs_qt.py::position_dialog_on_parent`). Le `panel` de centrage doit être le `PanelWidget` complet, jamais `self` (l'`IconToolbarQt`, large de seulement ~130-260px selon le palier d'icône) : centrer un dialogue de 1100px sur cette colonne étroite pousse son `x` très négatif, clampé à 0 par le clamp écran de `_center_on_widget` → dialogue plaqué au bord gauche au lieu d'être centré. `_open_config_window` remonte donc la hiérarchie Qt (`parentWidget()` en boucle) jusqu'à trouver l'instance `PanelWidget` avant d'appeler `position_dialog_on_parent`.

## Pièges connus

- **Le layout stocké (`self._layout`) ne contient que des ids présents dans `self._defs`** — filtré à la lecture de la config (`[i for i in saved if i in self._defs]`, dans `IconToolbarQt.__init__`) : si un id est renommé/supprimé d'`ICON_DEFINITIONS`, les configs utilisateur existantes qui le référencent l'oublient silencieusement plutôt que de crasher. Pas besoin de migration explicite.
- **Les caches pixmap (`_pm_cache`/`_pm_cache_gray`) sont indexés par `icon_id`** (et `f"split_ui_{png_key}"` pour le cas bi-état) — vidés uniquement au changement de palier de taille (`_apply_size_change`). Une icône PNG remplacée sur disque en cours de session ne sera pas rechargée sans redémarrage ou changement de palier.
- **`_reorder_by_drop` évite les no-ops** (insérer juste avant/après sa propre position ne fait rien) — sinon `_populate_grid()` se déclenche inutilement et fait perdre le focus clavier en cours de drag.
- Deux instances d'`IconToolbarQt` coexistent en split-view (une par `PanelWidget`), totalement indépendantes (pas de référence croisée) — toute modification doit être pensée pour fonctionner identiquement sur les deux, sans supposer qu'une seule existe.
- **Largeur de colonne sauvegardée (`buttons_column_width*`) pouvant dépasser le maximum courant** : cette largeur est indépendante du palier d'icône (`icon_size_index*`) et n'est jamais reclampée quand on change de palier en cours de session (`_apply_size_change()` ne touche que `_cols`/la grille, pas `_left_panel.setMaximumWidth()` — c'est `PanelWidget._update_splitter_constraints()`, appelé séparément via le callback `on_icon_size_changed`, qui fixe ce maximum). Si l'utilisateur élargit la colonne à un grand palier d'icône puis la réduit, la largeur restée en config peut dépasser le maximum du nouveau palier. Rattrapé au redémarrage (`session_restore_qt.py::_restore` et `MosaicView.py::_apply_ratio`) en clampant la largeur restaurée à `_left_panel.minimumWidth()`/`maximumWidth()` juste après l'appel à `_update_splitter_constraints()` — sans ce clamp, `QSplitter.setSizes()` placerait le séparateur à la largeur sauvegardée alors que `_left_panel` refuse de dépasser son maximum, laissant un espace vide visible entre la colonne et le séparateur.

## Références croisées

- `menu-bar` — structure de callbacks parallèle (`build_menubar_callbacks`), sans configuration par panneau ni fenêtre de personnalisation ; nombreuses entrées dupliquées entre les deux (rotation, conversion, redimensionnement, aplatissement...).
- `keyboard-navigation` — `get_first_icon()`, point d'entrée de la colonne d'icônes dans le cycle TAB global entre zones (`ZoneTabNavigator`).
- `license-window` — `_FooterLabel`, widget copyright du footer qui ouvre la fenêtre de licence.
- `animated-gif` — icône bi-mode `animated_gif` (création/édition), conditions d'activation dupliquées avec les menus.
- `zip-compression` — icône `recompress_to_default` (hors layout par défaut), state_getter `can_recompress_to_default`, condition dupliquée avec le menu Archives (`_populate_archives_menu`).
