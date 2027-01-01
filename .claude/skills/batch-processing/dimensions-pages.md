# Traitements par lot — dimensions des pages

Annexe du skill `batch-processing` ; sommaire dans `SKILL.md`.

## Redimensionner les pages des BD — `batch_page_size_qt.py` et `page_dimensions.py`

Donne une largeur (ou une hauteur) de page à toutes les BD d'un ou plusieurs dossiers. Décisions de l'utilisateur, non négociables :

- **Jamais d'agrandissement** : une page déjà assez petite n'est ni redimensionnée ni réencodée.
- **Aucune tolérance** : la dimension saisie est suivie à la lettre, même pour quelques pixels de moins.
- **Pages aux dimensions inhabituelles : l'utilisateur est toujours consulté**, et la fenêtre de réglage l'annonce (`note_unusual`).
- Pas de pourcentage, ni de case « Dissocier largeur et hauteur » : l'autre dimension suit les proportions.

**Entrées** : menu Fichier > Batch (`batch_resize_pages`) et dépôt d'un dossier (`drop_handler_qt._make_batch_page_size`), toutes deux vers `resize_pages_in(parent, dirs, callbacks)` : `_ConfirmDialog` avec le réglage `_SizeChoice` (paramètre `choice`), puis `_ResizeBatch(...).start(files)`.

**Réglage** (`_SizeChoice`) : remplir la largeur vide la hauteur et inversement ; bouton de lancement grisé sans dimension (`ready` → `set_start_enabled`), avec une info-bulle qui le dit (`explain_disabled`, `nettoyage.md`). Case de détection des pages multiples **cochée à chaque ouverture**, jamais mémorisée (contrairement à la fenêtre de redimensionnement). Décochée : avertissement en rouge, et la note sur les pages inhabituelles disparaît. Largeur et hauteur côte à côte, ou l'une sous l'autre si la place manque (`_row.setDirection`, recalculé par `retranslate`). Largeurs courantes et « jamais agrandies » : sous « Détails » (`_size_explanation`), présentation commune décrite dans `nettoyage.md`, « Réglages ».

**Classes reprises par le lot « Nettoyer et alléger les BD »** (`nettoyage.md`) : `_SizeChoice`, et `_ResizeBatch` dont il redéfinit `_treat`, `_changed`, `_record`, `_extra_data`, `_has_log`, `_show_summary` et `_write_log`. Une modification vaut pour les deux lots.

**Fichiers** : `_comics_of` et `_compress_comic` du lot du poids (`poids-pages.md`, « Une BD ») : CBZ réécrit sur place, autre archive copiée dans un CBZ de travail puis remplacée par un CBZ, livres, PDF et DjVu laissés tels quels et cités dans le journal. `target_bytes=None` dans `_copy_archive` : pas de contrôle des poids par l'index, qui ne dit rien des dimensions. Pas de motif « CBZ pas plus léger » : la dimension est demandée, pas le poids.

### Deux passes

1. **Première passe** (`_run`, `_handle`) : chaque BD est examinée à son tour (dimensions lues dans l'en-tête des pages). Sans question, elle est réduite aussitôt. Sinon `resize_cbz_pages` la rend **intacte** avec son `PagesCase` (`ResizedCbz.case`, vignettes comprises), mise de côté dans `asides` avec sa signature de fichier.
2. **Questions** (`_QuestionsDialog`), une seule fenêtre pour toutes les BD mises de côté, sans rien relire.
3. **Seconde passe** sur les BD répondues, avec `answered=case`. Une BD changée entre-temps (`file_signature`) est laissée intacte et signalée. Seules les images sont relues : les garder toutes en mémoire demanderait plusieurs Go.

Résumé et journal **une seule fois, à la toute fin** (`_finish`), lot annulé ou arrêté compris (demande de l'utilisateur) : BD traitées, réduites, laissées telles quelles, poids avant et après, fichiers système retirés, BD intactes faute de décision (`intact_line`, motif `_KEPT_UNUSUAL`), BD non traitées (`not_done`). **Annulation pendant la première passe** : aucune question n'est posée, les BD mises de côté restent intactes.

### Fenêtre de questions — `_QuestionsDialog`

- Une BD à la fois : position, nom du fichier, questions (`page_multiples_qt.PagesCaseView`, commune avec la fenêtre de redimensionnement, skill `page-resize`), case « Ne pas modifier cette BD » (`PagesCase.skip`). Boutons « BD précédente » et « BD suivante » : les réponses sont dans le `PagesCase`, donc retrouvées et modifiables.
- **« Appliquer mes choix » grisé** tant qu'une BD n'a pas été affichée (`seen`) ou qu'une question est sans réponse (`complete`). Rien n'est modifié avant ce bouton. Une seule BD : ni navigation ni case, le bouton « Ne pas modifier cette BD » suffit.
- « Ne modifier aucune… », croix et Échap : confirmation (`_ask_skip_all`), les réponses étant perdues.
- **Fermeture de l'application** : la fenêtre est inscrite par `batch_dialogs_qt.register_waiting_batch`, que `running_batch_panel()` compte comme un lot en cours ; l'application demande donc confirmation. Une fois confirmée, `closeEvent` ne pose plus de question (la fenêtre principale est masquée) et les BD restent intactes, sans résumé.

### Une BD — `page_dimensions.resize_cbz_pages`

Règles en tête du module. À retenir :

- Détection : `page_multiples.PagesCase(..., shrink_only=True)`, référence propre à chaque BD (`target_size.reference_size`) ; règles dans le skill `page-resize`. Détection décochée : même dimension pour toutes les pages, aucune question.
- Une page garde son format et toutes ses images (GIF animé, TIFF de plusieurs pages, contrairement au lot du poids), et sa compression JPEG (skill `apply-image-operation`). Page illisible : gardée telle quelle et signalée ; page impossible à extraire : la BD entière reste intacte.
- Page mal nommée réduite : elle prend l'extension de son vrai format, et ses voisines de même nom gardent leur ordre (`page_weight._stems_keeping_order`).
- ComicInfo.xml : `comic_info.comic_info_with_page_files` met à jour dimensions et poids des pages réduites ; laissé tel quel si la BD contient un TIFF de plusieurs pages, dont les numéros de `<Page>` ne correspondraient plus.
- Rien de réduit et aucun fichier système : fichier non réécrit (`_NothingToKeep`).

**Tags** : un tag redimensionné n'est plus reconnu. L'info-bulle `tooltip.batch_tags_first` le rappelle dans `BatchDropDialog`, sur ce lot et sur celui du poids, seulement si la case des tags est décochée, **jamais dans les menus** (décision de l'utilisateur).

**Tests** : `tests/test_page_dimensions.py` (calcul des pages, réduction d'une BD, lot sans Qt), fuzzing dans `fuzz/fuzz_files.py`. Mode d'emploi : `help.batch_page_size_content` (skill `user-guide`).
