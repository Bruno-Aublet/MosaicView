---
name: user-guide
description: Mode d'emploi (fenêtre d'aide « ? »). Utiliser pour ajouter, modifier ou déplacer une de ses sections, clés help.*.
---

# Mode d'emploi (fenêtre d'aide) — MosaicView

## Où c'est

Fichier : `modules/qt/user_guide_qt.py`. Classe principale : `_HelpDialog`. Ouverte via le bouton "?" de la barre latérale (icône d'aide), câblé dans `MosaicView.py::_show_user_guide`.

Le texte affiché n'est **pas** dans `user_guide_qt.py` : il vient de `locales/*.json`, clé racine `"help"`. `user_guide_qt.py` ne contient que la structure (liste des sections, widgets, mise en page), jamais le texte lui-même.

## Comment il est structuré

Liste ordonnée `_HelpDialog._SECTIONS` (définie dans `_HelpDialog._build_ui`) : chaque entrée est un tuple `(title_key, content_key)`.

```python
self._SECTIONS = [
    ("",                          "help.intro"),           # intro sans titre (cas spécial)
    ("help.open_files",           "help.open_files_content"),
    ...
    ("help.mosaic",               ("help.mosaic_content", "help.mosaic_frames_content")),  # tuple, voir plus bas
    ...
    ("dialogs.duplicates.window_title", "help.duplicates_content"),
    ...
    ("help.viewer",               "help.viewer_content"),
    ("help.viewer_tools",         ("help.viewer_tools_content", "help.viewer_work_content")),
    ("help.bookmarks",            "help.bookmarks_content"),
    ...
    ("help.shortcuts",            "help.shortcuts_content"),
    ...
    ("help.metadata",             "METADATA_SECTION"),      # section spéciale, voir plus bas
    ("help.page_types",           "help.page_types_content"),  # type de page (skill comicinfo-metadata-editor)
    ...
]
```

- `title_key` : clé de traduction du titre de la section collapsible (ex. `"help.viewer"` → `_("help.viewer")` = "Visionneuse"). Une section consacrée à une seule commande ou à une seule fenêtre peut prendre la clé du menu (`"menu.batch_page_weight"`) ou du titre de la fenêtre (`"dialogs.duplicates.window_title"`). Vide `""` uniquement pour l'intro (pas de titre, pas de section collapsible).
- `content_key` : soit une clé de traduction normale (texte simple, affiché via `_SelectableText`), soit un **tuple de clés** dont les textes sont affichés l'un après l'autre, séparés par une ligne vide (`_section_text`, utilisée à la construction et à la retraduction), soit un nom en `MAJUSCULES_SECTION` qui déclenche une construction spéciale avec sous-widgets (boutons, liens, aperçus). Le tuple sert à ajouter un paragraphe à une section existante sans modifier son texte, donc sans retraduire celui-ci dans les 46 langues. Exemple : `help.mosaic_frames_content`, l'explication des cadres rouge (page illisible) et orange (page peut-être abîmée, skill `corrupted-images`) ajoutée à la section « La mosaïque ». De même `help.viewer_work_content` (touche D avec un outil sélectionné, travail non validé, « Restaurer l'original » grisé, skill `viewers`) après `help.viewer_tools_content`, `help.save_questions_content` (questions posées avant d'écrire le fichier, skill `save-export`) après `help.save_content`, et `help.page_types_skip_content` (pages « Supprimée » : badge dans la mosaïque, non lues par la visionneuse si le réglage est actif, et alors grisées, skills `viewers` et `mosaic-thumbnails`) après `help.page_types_content`. Les sections des lots sont décrites ci-dessous.

**Sections de la visionneuse et des pages** : chaque sujet n'est expliqué que dans la sienne.
- **« La mosaïque »** (`help.mosaic_content`) : tout ce qui se fait depuis les vignettes, gestes sur une page compris (double-clic, clic droit, glisser vers un dossier).
- **« Doublons »** (`help.duplicates_content`, skill `duplicate-detection`).
- **« Visionneuse »** (`help.viewer_content`) : lecture seulement (navigation, modes de lecture, zoom, plein écran), une seule visionneuse par panneau.
- **« Outils de la visionneuse »** (`help.viewer_tools_content`) : barre d'outils flottante, en deux groupes. D'abord les outils qui travaillent directement sur la page, une puce par outil, puis la phrase sur le bouton vert et Échap. Ensuite les outils avec comparaison avant / après : une explication commune, une puce par type d'outil (réglettes, niveaux, transparence, options à cliquer), puis les règles communes (« Appliquer », « Annuler », changement de page, page non traitable). Un nouvel outil s'ajoute dans son groupe. Ce texte cite en toutes lettres les libellés `viewer.compare_before`, `viewer.compare_after`, `buttons.apply`, `buttons.cancel` et le nom des outils à comparaison (`viewer.toolbar_*_tooltip`) : si l'un d'eux change, il change avec lui, dans toutes les langues (skill `viewers`, annexe `comparaison.md`). Son titre est cité à la fin de `help.straighten_content`.
- **« Marque-pages »** (`help.bookmarks_content`, skill `bookmarks`).

« Enregistrer » et « Compression ZIP » suivent « La mosaïque ». Le français dit toujours « dossier », jamais « répertoire », dans le mode d'emploi comme dans le reste de l'interface.

**Sections des traitements d'un dossier** : des sections qui se suivent, chaque traitement dans la sienne pour que « Conversion en lot » reste courte.
- **« Conversion en lot »** (`help.batch_convert`), trois clés :
  - `help.batch_convert_content` : les deux façons de lancer un lot (menu, dépôt de dossiers), déroulement, journal, devenir de l'original. Cite les noms des menus `menu.file` et `menu.batch_convert`.
  - `help.batch_all_content` : « Convertir les BD en CBZ » (enchaînement des traitements, flèche ▼ qui masque ou affiche leur liste, une seule confirmation), puis « Convertir un seul format » (une puce pour CBR, CB7, CBT et DjVu ensemble, une pour les PDF, une pour les images isolées).
  - `help.batch_extensions_content` : vérification des extensions, réenregistrement des CBZ au taux ZIP par défaut, puis une phrase finale qui renvoie aux sections des autres traitements d'un dossier (`menu.batch_page_clean`, `menu.batch_page_size`, `menu.batch_page_weight`, `dialogs.page_tags.window_title`, `help.metadata`, `help.library`).
- **« Nettoyer et alléger les BD »** (titre `menu.batch_page_clean`) : `help.batch_page_clean_content`, puis `help.system_files_content`. Ne dit que ce qui est propre à l'ensemble et renvoie, pour chaque traitement, à sa section. Pas d'avertissement en rouge : les tags y sont supprimés en premier.
- **« Redimensionner les pages des BD »** (titre `menu.batch_page_size`) : `help.batch_page_size_content`, puis `help.system_files_content`. Les questions sur les pages inhabituelles, communes à ce lot et à la fenêtre de redimensionnement, sont aussi expliquées par `help.resize_pages_questions_content`, à la suite de `help.resize_pages_content` (skill `page-resize`).
- **« Réduire le poids des pages des BD »** (titre `menu.batch_page_weight`) : `help.batch_page_weight_content` (formats traités, règles sur les pages, puis sur les BD et leurs originaux, journal ; toute règle de ce lot qui change se reporte ici et dans `dialogs.batch_page_weight.note`, dans toutes les langues), puis `help.page_preview_content` (aperçu de la compression, skill `image-format-conversion`). Cette dernière clé suit aussi `help.convert_pages_content` : une seule clé, affichée dans les deux sections. Elle cite les libellés `dialogs.page_preview.open_button`, `use_setting` et les noms des deux commandes.
- **« Tags à supprimer »** (titre `dialogs.page_tags.window_title`, plus large que la commande « Gérer la liste des tags », `menu.page_tags`) : `help.batch_page_tags_content` (les enregistrer, les exporter et les importer, les rechercher dans la BD ouverte, lot « Supprimer les tags dans toutes les BD d'un dossier » ; skill `page-tags`). Cite les noms des commandes et des boutons.

L'import de métadonnées et la création d'une bibliothèque sont expliqués dans leurs propres sections (`help.metadata`, `help.library`), jamais dans « Conversion en lot ». Un nouveau traitement de dossier qui n'est pas une conversion reçoit sa section, ajoutée à la phrase finale de `help.batch_extensions_content`. Ne jamais annoncer le nombre de lots dans un texte : il serait à corriger partout à chaque ajout.

**Avertissement en gras et en rouge** : la première puce (deuxième ligne) de `help.batch_page_tags_content`, de `help.batch_page_size_content` et de `help.batch_page_weight_content` dit de supprimer les tags avant de modifier les pages. `_SelectableText._set_text` la met en forme (rouge du thème, `memory_red`), à la construction et à chaque retraduction. Elle est repérée par sa position (`_WARNING_TEXTS`, `_WARNING_LINE`), jamais par son contenu : dans ces trois textes, ne rien insérer avant elle, dans aucune langue. Exception, demandée par l'utilisateur, à la règle de `CLAUDE.md` qui réserve le rouge aux erreurs : ne pas l'étendre à d'autres textes sans son accord.

**Piège** : trois de ces titres sont des clés de menu (`menu.batch_page_clean`, `menu.batch_page_size`, `menu.batch_page_weight`) et un autre le titre d'une fenêtre (`dialogs.page_tags.window_title`). Les renommer renomme la section, mais pas les textes qui la citent (phrase finale de `help.batch_extensions_content`, `help.batch_page_tags_content`, `help.page_preview_content`) : les corriger aussi, dans toutes les langues. Fonctionnement des lots : skill `batch-processing`.

Section « Vignettes dans l'Explorateur » (`help.explorer_thumbnails`, `help.explorer_thumbnails_content`), juste avant `LANGUAGE_SECTION` et dont les clés suivent `help.nfo_editor_content` dans les fichiers de langue : formats et couverture, puis trois puces (activation, mise à jour, désactivation) qui citent les libellés du menu Système, le module installé dans `C:\Program Files\MosaicView\Thumbnails` (à désactiver avant de supprimer MosaicView) et les PDF sans vignette (AES-256, trop abîmés). Si un libellé du menu `menu.explorer_thumbnails_*` change, ce texte le cite et change avec lui, dans toutes les langues (skill `explorer-thumbnails`).

Section « Convertir ou compresser des pages » (`help.convert_pages`, `help.convert_pages_content`), juste après `help.resize_pages` dans `_SECTIONS` : formats proposés, qualité ou poids maximum par page, pages non recompressées, choix de fin, passage du CMJN en RVB. Seul texte du mode d'emploi sur cette conversion (rien dans `help.other_content`). Il cite la commande (`context_menu.image.convert`), les deux choix de la fenêtre de qualité (`dialogs.convert.mode_quality`, `dialogs.convert.mode_target_size`) et les unités Ko/Mo : si l'un de ces libellés change, il change avec lui, dans toutes les langues (skill `image-format-conversion`).

**Textes qui énumèrent les formats lus** (CBZ, CBR, CB7, CBT, EPUB, PDF, livres MOBI et AZW3, documents DjVu) : `help.open_files_content`, `help.explorer_thumbnails_content` et le message `dialogs.batch_extensions.no_files_message` (hors mode d'emploi), plus `feat_thumbnails_desc` de la page web (`index.html`, skill `add-translation`). Un format ajouté ou retiré se reporte dans chacun d'eux, dans toutes les langues. `help.explorer_thumbnails_content` et `feat_thumbnails_desc` ne citent que les formats dont la DLL des vignettes fait la miniature (skill `explorer-thumbnails`).

**Textes qui énumèrent les lots de conversion** (CBR, CB7, CBT, DjVu, PDF, images) : `help.batch_all_content` et l'info-bulle `tooltip.batch_all_to_cbz` (hors mode d'emploi), plus `feat_batch_desc` de la page web (`index.html` : bloc `translations` et texte français de départ dans le HTML, skill `add-translation`), qui cite aussi la réduction du poids des pages. Un lot ajouté ou retiré se reporte dans chacun d'eux, dans toutes les langues, et dans le `README.md` (en anglais seulement) : section « Batch conversions » et ligne « Convert formats ».

L'ordre de la liste = l'ordre d'affichage dans la fenêtre. Pour ajouter une section : insérer un tuple à la position voulue, dans `_SECTIONS`.

## Sections spéciales (`XXX_SECTION`)

Certaines sections ont des widgets au-delà du simple texte (boutons d'action, aperçus, liens cliquables). Repérables par leur `content_key` en majuscules, routées dans la boucle de construction de `_build_ui` (juste après `_SECTIONS`) vers un builder dédié :

| `content_key` | Builder | Contenu |
|---|---|---|
| `METADATA_SECTION` | `_build_metadata_section` | Texte + lien ComicVine scraper |
| `LANGUAGE_SECTION` | `_build_language_section` | Texte + boutons export police pIqaD/Tengwar |
| `CONFIG_SECTION` | `_build_config_section` | Texte + boutons vider fichiers temp/récents/config/presse-papiers ; paragraphe du journal des erreurs (`help.config_error_log_note` suivi de l'avertissement `error_log.privacy_note` — le journal peut contenir des noms de fichiers et de dossiers, à relire avant l'envoi —, construit par `_error_log_note_html()` : le dossier `{errors_dir}` est un lien qui ouvre l'Explorateur sur le journal `errors.log`, fichier sélectionné, ou sur le dossier s'il ne contient encore aucune erreur ; recalculé à chaque retraduction) + boutons « Ouvrir / Envoyer le journal d'erreurs » (`error_log_dialog_qt.show_error_log` / `send_error_log_by_mail`, journal décrit dans le skill `config-storage`) |
| `ICONS_SECTION` | `_build_icons_section` | Texte + bouton sauvegarder toutes les icônes |
| `WILHELM_SCREAM_SECTION` | `_build_wilhelm_scream_section` | Texte + bouton export son — voir skill `wilhelm-scream-easter-egg` pour le mécanisme de déclenchement lui-même et l'export |
| `LICENSE_GPL_SECTION`, `LICENSE_UNRAR_SECTION`, `LICENSE_7ZIP_SECTION` | `_build_license_section` | Texte + lien "voir la licence complète" |

Une section normale (texte seul) n'a besoin d'aucun builder : le `else` de la boucle crée directement un `_SelectableText(_section_text(content_key))`.

**Exports de fichiers de l'application** (polices tengwar `export_tengwar_fonts`, cri de Wilhelm `export_wilhelm_scream`, icônes `save_all_icons`) : la copie passe par `_copy_resource_files([(source, destination)])`, qui rend les fichiers copiés et les échecs avec leur raison, puis la fin par `_report_export` : fenêtre de succès (`_show_success_dialog`), plus la fenêtre « Fichiers ignorés » (`messages.warnings.files_ignored.not_copied`) si une partie a échoué ; toutes les copies échouées → `ErrorDialog` avec la vraie raison (`messages.errors.export_error`) ; aucune source trouvée → message propre à l'export (`no_tengwar_font`, `no_wilhelm_scream_found`, `no_icons_found`). Tout nouvel export de ce type passe par ces deux fonctions. **Piège** : un `except: pass` par fichier annonçait un succès sans dire que des fichiers manquaient, et un échec complet passait pour « aucun fichier trouvé ». Un fichier de même nom déjà présent dans le dossier choisi est écrasé sans question (choix assumé). Testé par `tests/test_resource_export_copy.py`. La police pIqaD (`export_piqad_font`, un seul fichier) a son propre `try/except` qui affiche l'erreur.

## Comment modifier le texte d'une section existante

1. Identifier la clé de contenu dans `_SECTIONS` (ex. section "Visionneuse" → `help.viewer_content`).
2. Modifier **uniquement `locales/fr.json`** d'abord (`data["help"]["viewer_content"]`), avec l'outil Edit — jamais de script pour une modif ponctuelle en français.
3. Proposer le texte à l'utilisateur, attendre validation avant d'écrire.
4. Une fois validé et écrit en fr, ne pas enchaîner sur les autres langues sans autorisation explicite — voir skill `add-translation` pour la procédure complète (script Python, une langue à la fois, vigilance tlh/sjn/qya, régénération des 3 variantes CSUR via `conversion_tools/convert_piqad_csur.py` et `convert_tengwar_csur.py`).

Les valeurs `help.*_content` utilisent `\n` pour les retours à la ligne et `•` pour les puces — reprendre ce format existant plutôt que d'improviser un autre style (voir n'importe quelle section existante dans `fr.json` comme modèle).

## Comment ajouter une nouvelle section

1. Choisir une clé de titre (`help.ma_section`) et une clé de contenu (`help.ma_section_content`), les ajouter dans `fr.json` sous `"help"`.
2. Insérer le tuple `("help.ma_section", "help.ma_section_content")` dans `_SECTIONS` à la position voulue.
3. Si la section n'a besoin que de texte : rien d'autre à faire, elle passe par le `else` générique.
4. Si elle a besoin de widgets interactifs (boutons, liens) : écrire un builder `_build_ma_section(self, section)` sur le modèle des builders existants, l'appeler dans la boucle (`elif content_key == "MA_SECTION": sw = self._build_ma_section(section)`), et l'enregistrer aussi dans `_retranslate()` (voir plus bas) pour que la traduction à la volée fonctionne.

## Piège — retraduction à la volée

**Barre de titre et ouverture** : `_HelpDialog` et `_ExportSuccessDialog` (fenêtre de succès des exports) ont la barre de titre dessinée par Qt (`AppWindowMixin`, skill `window-title`) ; leur titre est posé une fois par sa clé (`set_window_title("help.title")`, `set_window_title(title_key)`) et retraduit par la barre elle-même. `_HelpDialog` est de type `Qt.Dialog` (bouton Fermer seul), `_ExportSuccessDialog` de type `Qt.Window` (Agrandir + Fermer). `show_user_guide` affiche le mode d'emploi par `show_nonmodal()`, qui le place sur le panneau **avant** `show()` (pas de saut à l'ouverture, règle UI n° 5 de CLAUDE.md). Ses textes étant posés à la construction (`_build_ui`), il branche la traduction par `_connect_language(apply_now=False)`.

`_HelpDialog._retranslate()` doit rejouer **toutes** les valeurs affichées (titres de sections, contenus, textes de boutons des sections spéciales ; pas le titre de la fenêtre, retraduit par sa barre) à chaque changement de langue — c'est une fenêtre non-modale, elle peut rester ouverte pendant que l'utilisateur change de langue (règle générale du projet, voir `CLAUDE.md` règle UI n°2). Si une nouvelle section spéciale est ajoutée avec des sous-widgets, son builder doit stocker les références nécessaires dans `self._section_widgets[title_key]` et `_retranslate()` doit les reparcourir pour réappliquer `setText`/`setFont` — copier le pattern d'une section spéciale existante (ex. `sw["clip_note"].retranslate(...)` pour `CONFIG_SECTION`) plutôt que d'improviser.

## Piège — ne jamais repérer un morceau de texte traduit par son contenu latin

`LANGUAGE_SECTION` découpe `help.language_content` en 3 zones d'affichage distinctes (texte normal / paragraphe des liens de polices avec ses boutons d'export / paragraphe d'attribution en italique). Ce découpage est fait par `_split_language_paragraphs()` (module-level), **par position** : les paragraphes (séparés par `\n\n`) avant celui qui contient `{url_piqad}`/`{url_tengwar}` sont le texte normal, celui des URLs est le paragraphe "polices", tout ce qui suit est l'attribution italique.

**Pourquoi par position et pas par contenu** : chercher un mot littéral (ex. `"Claude" in para`) pour identifier le paragraphe d'attribution ne fonctionnerait pas pour toutes les langues — ça marcherait pour celles qui gardent les noms propres en lettres latines (y compris le klingon pIqaD), mais **pas pour `sjn-tengwar`/`qya-tengwar`, où tout le texte — noms propres compris — est transcrit en glyphes tengwar (plage Unicode privée)**. Un tel paragraphe ne serait alors jamais reclassé ni retraduit et resterait figé dans la langue précédente (texte + police).

**Règle générale à respecter dans tout ce fichier** : les seuls repères fiables dans un texte traduit sont les **placeholders** (`{url_piqad}`, `{scraper}`, `{temp_dir}`...) et les **URLs/noms de fichiers littéraux**, que toutes les traductions conservent en caractères latins (vérifié sur les 46 locales, y compris les 2 tengwar) — jamais un mot ou un nom censé apparaître "tel quel" dans la traduction. Les helpers existants (`_text_with_links_html`, `_text_with_explorer_links_html`, `_text_with_angle_bracket_links_html`) respectent déjà cette règle.
