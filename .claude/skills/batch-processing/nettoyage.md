# Traitements par lot — nettoyer et alléger

Annexe du skill `batch-processing` ; sommaire dans `SKILL.md`.

## Nettoyer et alléger les BD — `batch_clean_qt.py` et `page_cleaning.py`

Groupe de trois traitements : supprimer les tags (skill `page-tags`), redimensionner les pages (`dimensions-pages.md`), réduire le poids des pages (`poids-pages.md`), dans cet ordre. Une seule fenêtre de réglages, un seul résumé, un seul journal, et **une seule réécriture par BD** : une page réduite puis allégée n'est compressée qu'une fois, depuis l'image réduite gardée en mémoire. La conversion complète en CBZ, elle, enchaîne des lots entiers (`chaines.md`) : ne pas aligner l'un sur l'autre.

**Entrées** : menu Fichier > Batch (`menu.batch_page_clean`, callback `batch_clean_comics` → `PanelWidget._batch_clean_comics` → `batch_clean_qt.batch_clean_comics`), qui demande le dossier puis ouvre `BatchDropDialog` avec ce groupe choisi d'avance (`preselect="clean"`) ; et dépôt d'un dossier. Cases du groupe : `batch_drop_dialog_qt.CLEAN_STEPS` (`lancement.md`). Dans `drop_handler_qt.show_batch_choice`, `_make_batch_clean(steps)` lance le lot propre d'une étape cochée seule (`single_clean`), et `clean_comics_in(parent, dirs, callbacks, steps)` pour plusieurs. Pas de bouton dans la colonne d'icônes (décision de l'utilisateur).

### Réglages — `_CleanChoice`

- Widget `choice` de `_ConfirmDialog` : une partie par étape cochée (`_add_title` : titre en gras, numéroté dans l'ordre des étapes cochées, trait entre deux parties) ; titres `dialogs.batch_settings.title_tags` / `title_size` / `title_weight` (des noms : « Suppression des tags » ; les cases de `BatchDropDialog` gardent leurs libellés à l'infinitif, `dialogs.batch_page_clean.step_*`) ; `_TagsNote`, `_SizeChoice`, `_WeightChoice`. Lancement et aperçu grisés tant que la dimension demandée n'est pas saisie (`complete`, `ready`).
- **Tags, `_TagsNote`** (`batch_page_tags_qt.py`, commun avec le lot des tags seul, dont c'est le widget `choice`) : une phrase qui dit quelles pages sont supprimées et cite le nombre de tags enregistrés (`_tags_text` : `dialogs.batch_page_clean.tags_note`, `tags_note_one` pour un seul, `dialogs.page_tags.no_tags` pour aucun). Le nombre reste toujours dans cette phrase : affiché seul à côté de « supprimer », il passerait pour le nombre de tags trouvés dans le dossier. Il suit `tags_signal`, fenêtre ouverte. `_tags_explanation` (partie « Tags » de « Détails ») et `_zip_warning` sont communs aux deux lots aussi.
- **Bouton grisé = info-bulle qui dit pourquoi** : `_ConfirmDialog.explain_disabled(clé, *boutons)` la pose sur le bouton de lancement et sur `boutons` (ici l'aperçu), clé `tooltip.batch_dimension_first` ; vide dès que le bouton est actif. Elle est recalculée par `set_start_enabled` et `_retranslate` : l'état de `boutons` change donc avant l'émission de `ready`. Sert aussi au lot des dimensions.
- **Présentation allégée, commune aux quatre fenêtres** (ce lot, tags, dimensions, poids) : paramètre `explain_fn` de `_ConfirmDialog`. Nombre de BD et taille sur une ligne (`dialogs.batch_settings.summary`), réglage, `details_fn` (« enregistrées en CBZ ») et `warning_fn` (taux ZIP à 0, ce lot et celui des tags), séparés par des traits. Ne reste visible que ce qui se règle, ce qui supprime et ce qui demandera une réponse ; **toute autre explication va dans « Détails »** (`_Explanations`), replié à chaque ouverture. `explain_fn` rend `[(titre, [lignes])]`, toujours autant de parties : `_tags_explanation`, `_size_explanation`, le poids, `_files_explanation` (dossiers traités en première ligne). Les autres lots, sans `explain_fn`, gardent leur présentation.
- **Hauteur** : `_ConfirmDialog._limit_heights` partage la place de l'écran entre les réglages (`limit_height`) et les explications dépliées ; au-delà, ils défilent. Sans cela, les boutons sortiraient de l'écran dans une langue aux textes longs, en grande police. La largeur de l'ascenseur est toujours déduite de celle des textes. **Piège** : pour mesurer, elle remet d'abord les textes à leur hauteur entière, ce qui agrandit la fenêtre, que Qt ne rétrécit jamais seul : elle lui rend donc sa hauteur de départ à la fin, sans quoi un changement de langue ou de tags, détails dépliés, laisse un grand vide et sort les boutons de l'écran.
- **Contenu qui change de hauteur** (« Détails », avertissement de détection, avertissement Corbeille) : appeler `_ConfirmDialog.refit`, jamais `adjustSize`, que Qt limite aux deux tiers de l'écran. **Piège** : un layout garde l'ancienne hauteur d'un widget dont le contenu vient de changer jusqu'au tour suivant de la boucle d'événements ; `_activate_layouts` (fenêtre) et `_fit_height` (réglages) les recalculent de l'intérieur vers l'extérieur, sans quoi la fenêtre ne rétrécit pas.
- **Aperçu** : `page_preview_qt.preview_cleaning` (skill `image-format-conversion`).

### Une BD — `_CleanBatch._treat`

1. **Que des tags** : `page_tag_removal.delete_if_only_tags` supprime le fichier (skill `page-tags`).
2. Sinon `page_cleaning.clean_cbz_pages(chemin, CleaningSteps, …)`, sur le CBZ ou sur la copie de travail d'un autre format (`_compress_comic`). Aucun tag trouvé : ils ne sont pas cherchés une seconde fois.

Règles propres à l'ensemble, en tête de `page_cleaning.py` ; les autres sont celles de chaque lot. À retenir :

- Un tag ne compte ni dans la recherche de la page simple, ni dans les questions.
- **Poids maximum comparé après réduction** des dimensions.
- **CBZ pas plus léger que l'original d'un autre format** : original gardé seulement si aucun tag n'est retiré et aucune page réduite (ni fichier système retiré). Sinon le CBZ est gardé, même plus lourd (décision de l'utilisateur).
- **BD aux pages inhabituelles** : rendue entièrement intacte, tags compris, avec son `case`, jusqu'à la réponse de l'utilisateur. Les deux passes et la fenêtre de questions sont celles de `_ResizeBatch`, dont `_CleanBatch` hérite : une modification de la boucle vaut pour les deux lots.

### Textes de la fenêtre de progression

Elle dit ce qui est fait de chaque page, jamais « traitement » (décision de l'utilisateur). Clés `dialogs.batch_page_clean.*_progress` et `searching_tags`, choisies par des attributs de classe de `_ResizeBatch` que `_CleanBatch` redéfinit :

- `_FIRST_KEY` : texte affiché à 0 %, avant toute page (« Recherche des tags... », seulement si cette étape est demandée).
- `_COPY_KEY` : copie de travail d'une BD qui n'est pas un CBZ (« Extraction de la page »).
- `_ACTION_KEYS` : texte selon l'action que `clean_cbz_pages` passe à `on_page(numéro, total, action)` **avant** de la faire (`RESIZING`, `LIGHTENING`, `COPYING` de `page_cleaning.py`) ; une page réduite puis allégée est annoncée deux fois. `_PAGE_KEY` sert quand aucune action n'est passée (lot des dimensions seul).

`_ProgressDialog._grow_to_texts`, commun à tous les lots, agrandit la fenêtre (largeur et hauteur fixes) si un nom long ou une grande police n'y tient plus, sans la réduire avant un changement de langue ou de police. La ligne « Fichier x sur y » est `dialogs.batch_recompress.progress`, commune à cinq lots.

### Résumé et journal

Affichés aussi après une annulation. Une étape non demandée n'y figure pas (`None` dans `_extra_data`, `_summary_counts`). Journal `cleancomics`, sections par `batch_dialogs_qt.write_sections`.

**Tags retirés** : chaque BD traitée remplit un `RemovedComic` (paramètre `record` de `delete_if_only_tags` et de `clean_cbz_pages`), rangé dans `_CleanBatch.removed_tags`. Le résumé, comme celui du lot des tags, hérite de `batch_page_tags_qt._TagsSummaryDialog`, dont le bouton « Voir les tags supprimés » ouvre la fenêtre d'où un tag peut être remis dans des BD : skill `page-tags`, « Tags retirés par un lot ».

**BD citées dans le journal, règle commune à ce lot et à ceux des tags, des dimensions et du poids** (décision de l'utilisateur) : celles qui auraient dû ou pu être modifiées et ne l'ont pas été, avec la raison (`kept`, erreurs, `not_done` après une annulation ou un arrêt). **Une BD où il n'y avait rien à faire est seulement comptée, jamais listée**, et ne suffit pas à créer un journal.

**Tests** : `tests/test_batch_clean.py` (une BD, puis le lot sans Qt), `tests/test_page_preview.py` (aperçu), `tests/test_convert_all_batch.py` (fenêtre de choix) ; fuzzing : `_check_cleaning` de `fuzz/fuzz_files.py`. Mode d'emploi : `help.batch_page_clean_content` (skill `user-guide`).

**Ajouter une étape** : `CLEAN_STEPS`, `single_clean` (`drop_handler_qt.py`), un champ de `CleaningSteps`, son travail dans `clean_cbz_pages`, son réglage dans `_CleanChoice`, sa ligne dans `_summary_counts` et `_write_log`, l'aperçu (`page_preview.CleanedPages`), le mode d'emploi et les traductions.
