# Traitements par lot — points d'entrée et callbacks

Annexe du skill `batch-processing` ; sommaire dans `SKILL.md`.

## Les deux points d'entrée

### 1. Menu Fichier > Batch (`menubar_qt.py` : sous-menu `batch_menu` de `_populate_file_menu` ; `buttons.batch_metadata` dans `_populate_metadata_menu`)

Chaque entrée de menu appelle directement une méthode `PanelWidget._batch_convert_*` (`panel_widget.py`) qui demande le dossier (fenêtre de choix de l'application, `_ask_batch_directory` → `file_picker_qt.ask_directory`, non modale) puis lance directement le bon flux — pas de passage par `BatchDropDialog`, le choix est déjà fait par l'entrée de menu cliquée.

```
menubar_qt.py → callbacks["batch_convert_cbr_to_cbz"] → mw._batch_convert_cbr_to_cbz()
              → PanelWidget._batch_convert_cbr_to_cbz → _qt_batch_cbr(self, self._get_batch_callbacks())
              → batch_dialogs_qt.batch_convert_cbr_to_cbz(parent, callbacks, directory=None)
```

Ordre du sous-menu : conversion complète (`menu.batch_all_to_cbz`, `batch_dialogs_qt.batch_convert_all_to_cbz` : demande le dossier puis ouvre la fenêtre de choix, la même qu'au dépôt d'un dossier, par `drop_handler_qt.show_batch_choice(parent, [dossier], callbacks, from_menu=True)` — intro `dialogs.batch_drop.intro_chosen`), séparateur, CBR, CB7, CBT, DjVu, PDF, images, séparateur, vérification des extensions, séparateur, recompression (`menu.batch_recompress`, `batch_recompress_cbz` → `PanelWidget._batch_recompress_cbz` → `batch_dialogs_qt.batch_recompress_cbz`, qui demande le dossier, liste ses fichiers par `recompress_files` — la même liste que le dépôt d'un dossier — puis ouvre `batch_recompress_cbz_confirm`), puis « Réduire le poids des pages des BD » (`menu.batch_page_weight`, callback `batch_compress_pages` → `PanelWidget._batch_compress_pages` → `batch_page_weight_qt.batch_compress_pages`), et enfin « Supprimer les tags dans toutes les BD d'un dossier » (`menu.batch_page_tags`, callback `batch_remove_tags`, skill `page-tags`).

`batch_metadata` (menu) appelle `PanelWidget._batch_metadata()`, qui gère lui-même la sélection de dossier avant d'appeler `show_batch_metadata_dialog` ; un dossier sans CBZ/CBR/CB7/CBT/PDF affiche `ErrorDialog` (clés `dialogs.batch_metadata.no_files_title`/`_message`, les mêmes que `_make_batch_metadata` du drop).

### 2. Drag & drop d'un dossier (`drop_handler_qt.py`)

Point d'entrée unique : `handle_dropped_paths(parent, paths, load_files_callback, batch_callbacks, from_drop)`.
- Sépare `paths` en `dirs`/`files`. Si mélange dossiers+fichiers → message d'erreur, rien ne se passe.
- Si un ou plusieurs dossiers → `show_batch_choice(parent, dirs, batch_callbacks, from_menu=False)`, qui affiche `BatchDropDialog` puis, une fois choisi, scanne `dirs` (tous les dossiers droppés en une passe, récursivement) et appelle le flux correspondant avec `directories=dirs` (pour l'affichage des liens dans le résumé — plusieurs dossiers possibles ici, contrairement au menu qui n'en a qu'un).
- **`BatchDropDialog`** (`batch_drop_dialog_qt.py`) : cinq choix exclusifs (boutons radio de `_btn_group`, `_choices` → `"all"`, `"page_weight"`, `"page_tags"`, `"metadata"`, `"library"`) : en tête, « Convertir les BD en CBZ » (`_radio_all`, choisi par défaut) avec une flèche (`_btn_expand`, texte ►/▼ thémé dans `_retranslate` ; jamais ▶ U+25B6, que Windows dessine comme un emoji, dans une autre police) qui déplie ou replie `_sub_box` ; puis, sous un séparateur, « Réduire le poids des pages des BD » (`_radio_weight` : hors du groupe, jamais choisi d'avance, jamais enchaîné — décision de l'utilisateur) et, juste en dessous, la suppression des tags (`_radio_tags`, mêmes règles ; grisée avec une info-bulle tant qu'aucun tag n'est enregistré, `_update_tags_choice` rejouée par `page_tags_qt.tags_signal`, skill `page-tags`), puis, sous un autre séparateur, l'import de métadonnées et la Bibliothèque. **En tête, centrés, dans cet ordre** (décision de l'utilisateur) : ce qui a été déposé (`_lbl_intro` : `intro_single`, `intro_multiple`, ou `intro_chosen` depuis le menu), le chemin de chaque dossier (`_dir_links`, liens créés par `batch_dialogs_qt._add_dir_links`, début remplacé par « ... » au-delà de 60 caractères), la note des sous-dossiers, puis la question (`_lbl_question`, `dialogs.batch_drop.question`), juste au-dessus des choix. Au plus `_MAX_DIRS` (5) chemins, puis le nombre des autres dossiers (`_lbl_more`, `more_dirs_single` / `more_dirs_multiple`), pour que la fenêtre ne dépasse pas l'écran ; tous les dossiers sont traités. Le clavier est donné à `_btn_expand` à la fin de `__init__`, sinon le premier lien le prendrait. Dans les langues dont l'accord dépend du nombre, `intro_multiple` et `more_dirs_multiple` placent le nombre après le texte (« dossiers déposés : 5 »). `_sub_box` contient les sept traitements du groupe, **cases à cocher** (`_step_checks`, constante de module `STEPS` : type → clé `buttons.*`, `STEP_KINDS`), en retrait de 54 pixels : CBR, CB7, CBT, DjVu, PDF, images, extensions, puis la recompression, sans trait entre elles (un séparateur avant la recompression rendait la liste difficile à lire). Cocher ou décocher une case choisit le groupe. **Sélection partielle** : `_radio_all` est un `_PartialRadio`, bouton radio qui dessine un tiret à la place du point (`paintEvent` : tiret blanc tracé sur le rond bleu du bouton choisi, skill `dark-mode`) quand une partie seulement des cases est cochée (`set_partial`, appelé par `_update_ok`) — Qt n'a pas d'état partiel pour un bouton radio. **Reclic sur le groupe déjà choisi** : toutes ses cases sont recochées (`_on_group_clicked` ; l'état d'avant le clic est relevé par `pressed` dans `_all_was_checked`, `clicked` arrivant après le changement d'état) ; le premier clic depuis un autre choix ne fait que choisir le groupe ; la note des sous-dossiers (`_lbl_note`, `dialogs.batch_drop.recursive_note`) est sous les chemins des dossiers, au-dessus de tous les choix (placée sous la Bibliothèque, elle semblait ne valoir que pour les deux derniers choix) ; OK grisé si le groupe est choisi sans aucune case (`_update_ok`). **Cases retenues jusqu'à la fermeture de l'application** (décision de l'utilisateur) : `_session_checked`, ensemble de module mis à jour à chaque case (`_on_step_toggled`), tout coché au lancement, jamais enregistré dans la configuration. Groupe replié à chaque ouverture (`_expanded = False`) ; replier ne change pas les cases. Résultat : `chosen`, et pour `"all"` `steps` (types cochés, ordre de `STEP_KINDS`). `show_batch_drop_dialog` appelle `callbacks["batch_all"](steps)` ou `callbacks["batch_" + chosen]()`. Dans `show_batch_choice`, `_make_batch_all(steps)` lance **un seul traitement coché seul** (dict `single` : type → `_make_batch_*`, avec sa fenêtre, son résumé et son journal), **plusieurs par la conversion complète** (`convert_all_to_cbz(..., steps=steps)`). Hauteur fixe recalculée par `_fit_height` (dépliage, langue, police) : `layout.totalHeightForWidth` compte les marges de la fenêtre, barre de titre comprise, que `setFixedSize` du mixin ajoute lui-même — elles sont retirées. Garde-fous `tests/test_convert_all_batch.py` : `test_every_choice_of_the_window_leads_to_a_treatment` (clés de `callbacks` et de `single`, traitements du groupe = étapes de la chaîne), cases retenues, OK grisé, étapes non cochées jamais lancées.
- Si des fichiers seuls (pas de dossier) → passe directement à `load_files_callback` (ouverture normale, pas de batch).
- **Piège** : les imports de `show_batch_choice` sont locaux à la fonction ; un nom supprimé ou renommé dans `batch_dialogs_qt.py` lève une `ImportError` au drop, avalée par Qt — le drop de dossier ne fait alors plus rien, sans message (skill `drag-and-drop`, flux 4).

**Différence clé menu vs drop** : le menu ouvre un seul dossier choisi via dialogue (`directory` singulier, `directories=None`), le drop peut agrafer plusieurs dossiers déposés simultanément (`directories=[...]`, affichés comme liens multiples dans le résumé via `_add_dir_links`).

## Le dict `batch_callbacks` — contrat obligatoire

Toute fonction `batch_convert_*`/`batch_recompress_cbz_confirm`/`show_batch_metadata_dialog` reçoit un dict `callbacks` fourni par `PanelWidget._get_batch_callbacks()` (`panel_widget.py`) :

```python
{
    "natural_sort_key":          lambda s: ...,   # tri naturel des noms de fichiers
    "create_centered_thumbnail": ...,              # génère la vignette PIL affichée en progression
    "get_mosaicview_temp_dir":   self._get_temp_dir,        # dossier pour écrire les logs d'erreurs
    "compute_auto_multipliers":  ...,   # renumérotation auto (utilisé par le flux PDF, voir skill renumbering)
    "generate_auto_filenames":   ...,
    "state":                     self._state,   # AppState du panneau (utilisé par le flux PDF pour renumber_mode)
}
```

Si tu ajoutes un nouveau flux batch qui a besoin d'une info supplémentaire (ex. un nouveau callback), l'ajouter à ce dict central plutôt que de le passer en paramètre séparé — tous les appelants (menu ET drop) passent par cette même fonction. La mise à la Corbeille n'y figure pas : la source d'une conversion est supprimée par `converted_cbz.delete_source` (voir « Suppression de la source »).
