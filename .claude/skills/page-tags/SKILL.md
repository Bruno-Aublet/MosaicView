---
name: page-tags
description: Tags à supprimer (pages ajoutées par les scanneurs), fichiers .mvtags, recherche dans la BD, lot (TagRemoval, TAGS_EXT). Utiliser pour page_tags.py, page_tags_qt.py, page_tag_removal.py, batch_page_tags_qt.py. Pas la balise Tags du ComicInfo.xml.
---

# Tags à supprimer — MosaicView

Un **tag** est une page que des scanneurs ajoutent à une BD pour signer leur travail. L'utilisateur donne ces pages à l'application, qui les garde et les retire ensuite de la BD ouverte (menu Archives) ou de toutes les BD d'un dossier (lot).

## Règles à ne jamais enfreindre

- **Une page n'est supprimée que si son image est strictement identique, à l'octet près, à celle d'un tag enregistré.** Son nom et sa place dans la BD ne comptent pas, ni, pour un JPEG, les informations annexes de son fichier (date, résolution, commentaires) : des outils y inscrivent une date propre à chaque BD, et un seul tag doit reconnaître toutes ces versions. Un autre format est comparé en entier. Jamais de comparaison approchée (empreinte visuelle, dimensions, tolérance).
- **Un tag n'est jamais modifié** : copie exacte des octets, aucun outil dans la fenêtre qui l'agrandit. Un seul octet changé et il ne reconnaît plus rien.
- **Une page choisie par l'utilisateur est enregistrée aussitôt, sans redemander** (décision de l'utilisateur) : page d'une BD, image déposée ou choisie. Elle est montrée sélectionnée dans la fenêtre, d'où elle peut être supprimée.
- **Deux exceptions attendent le clic sur « Ajouter les tags cochés »**, dans la zone « À ajouter » : les tags d'un `.mvtags`, qui peut venir de n'importe qui et que l'utilisateur n'a pas encore vus, et les pages unies. Chaque tag accepté fait supprimer des pages.
- **Le lot est séparé** : jamais une étape de « Convertir les BD en CBZ », jamais choisi d'avance dans la fenêtre de dépôt. Suppression définitive décochée par défaut.
- **Sans rapport avec le type de page** : « Ajouter aux tags à supprimer » ne change ni la page, ni son type, ni le ComicInfo.xml, ni l'historique. L'entrée est séparée du sous-menu « Type de page » par un trait.

## Fichiers

| Fichier | Rôle |
|---|---|
| `modules/qt/page_tags.py` | Sans Qt : stockage, lecture, export, import, examen d'une page |
| `modules/qt/page_tags_qt.py` | Fenêtre « Tags à supprimer », son worker, la visionneuse des tags, `tags_signal` ; recherche dans la BD ouverte (`find_tags_in_comic`) |
| `modules/qt/page_tag_removal.py` | Sans Qt : retire les tags d'une BD (`remove_tags`) |
| `modules/qt/batch_page_tags_qt.py` | Le lot : confirmation, boucle, journal, résumé |
| `comic_info.comic_info_without_pages` | ComicInfo.xml d'une BD dont des pages sont retirées |

## Stockage — `page_tags.py`

- Un fichier par tag dans `tags_dir()` (`%APPDATA%\MosaicView\tags`), nommé `<empreinte SHA-256>.<extension du vrai format>`. Pas d'index : la liste est celle des fichiers dont le nom correspond à `_TAG_FILE`, les autres sont ignorés. La même page n'est donc jamais enregistrée deux fois.
- `list_tags()` ne relit pas le contenu ; `read_tag(tag)` le relit, compare son empreinte et lève `DamagedTagError` s'il a changé. Un tag abîmé est montré comme tel et ignoré par le lot et l'export ; ajouter de nouveau la bonne page le remplace.
- `add_tag` écrit par `replace_file_atomically`. `delete_tag` supprime définitivement, sans Corbeille (la confirmation l'annonce).
- `tag_index(on_tag, cancelled)` : `TagIndex` des tags lisibles et nombre de tags abîmés, pour le lot et la recherche dans la BD ouverte. Il relit **tous** les tags (environ 4 ms chacun) : jamais sur le thread de l'interface. Interrompu par `cancelled`, l'index est incomplet, à ne pas utiliser. `TagIndex` contient `digests` (empreintes de l'image seule, qui décident seules qu'une page est un tag : `recognizes`), `crcs`, `sizes` et `jpegs` (qui écartent des pages sans les lire en entier). Rien n'est enregistré : tout est calculé d'après les copies des tags.
- **Image seule** : `image_part(data)` retire d'un JPEG les segments `_JPEG_ANNEXES` (APP0 à APP15 et commentaire) placés avant les données de l'image ; `image_digest_of` en rend l'empreinte. APP14 (Adobe) est gardé, il dit comment lire les couleurs. JPEG à l'en-tête abîmé, ou autre format : tous les octets. Le nom d'un fichier de tag reste l'empreinte du fichier entier (`digest_of`), qui sert à reconnaître un tag abîmé.
- `examine_page(data, taille)` : décode toute la page, rend son vrai format, ses dimensions, sa vignette et `uniform`. Une page est **unie** si l'écart de chaque couleur ne dépasse pas `_UNIFORM_SPREAD` (la compression JPEG fait varier un peu une page blanche) ; une animation n'est jamais dite unie.
- `page_bytes_as_opened(state, entry)` : octets de la page dans le plus ancien état de l'historique qui la contient. Une page retouchée depuis l'ouverture n'est plus celle des autres BD.

### Vignettes gardées — `thumbs_dir()`

`tags\thumbs\<empreinte du tag>.webp` : vignette du tag, prête à afficher, pour ne pas décoder chaque page à l'ouverture de la fenêtre.

- **Affichage seulement** : jamais utilisée pour reconnaître une page d'une BD, ni par le lot, ni par l'export. Le dossier peut être supprimé sans rien perdre, il est refait à l'ouverture suivante.
- **Sous-dossier obligatoire** : à côté des tags, `<empreinte>.webp` passerait pour un tag (`_TAG_FILE`).
- **WebP** (`_THUMB_QUALITY`) : léger, et garde les bandes transparentes autour de la page, qui laissent voir le fond du thème. Un JPEG les perdrait.
- `save_thumb(tag, page)` y inscrit, en JSON dans le champ EXIF `_THUMB_NOTE`, l'`ExaminedPage` et le poids et la date du fichier du tag, qui périment la vignette s'ils changent. Rien n'est écrit si le tag a été supprimé entre-temps.
- `saved_page(tag, taille)` rend l'`ExaminedPage` avec sa vignette, `saved_image_digest(tag)` la seule empreinte de l'image, sans décoder. `None` si la vignette manque, est abîmée, périmée ou d'une autre taille : elle est à refaire.
- **Piège** : ces deux fonctions ne lisent pas le tag, elles ne disent donc pas s'il est abîmé. Seul `read_tag` le dit.
- **Piège** : un nouveau champ d'`ExaminedPage`, ou un changement de sa signification, rend fausses les vignettes déjà gardées. Un champ ajouté sans valeur par défaut les fait refaire ; pour un changement de sens ou de dessin de la vignette, les périmer soi-même (par exemple un numéro de version dans la note).
- `delete_tag` supprime aussi la vignette (`delete_thumb`).

### Fichier `.mvtags`

ZIP des fichiers de tags, écrit par `converted_cbz.write_cbz` (`export_tags`) et lu par `archive_members.open_archive` (`read_tags_file`), comme toute archive. Ni les noms ni le contenu n'y sont crus : chaque page est réexaminée et son empreinte recalculée. L'import ajoute, il ne remplace jamais les tags existants.

- **Poids total non limité**, parce que les octets des pages proposées ne restent jamais en mémoire : ne pas les y remettre, un fichier énorme ou piégé la saturerait. Les limites communes des archives (poids d'une page, nombre de fichiers) s'appliquent toujours.
- `read_proposed_pages(path, [(rang, empreinte)])` relit des pages déjà examinées, au moment de les ajouter ou de les agrandir. Une page se repère par son rang, deux pouvant porter le même nom, et son empreinte est revérifiée : seule une page que l'utilisateur a vue peut devenir un tag. `TagsFileChangedError` si le fichier a été déplacé, modifié, ou son disque débranché.
- `pack_thumb` / `unpack_thumb` : vignette compressée sans perte d'une page qui attend d'être ajoutée.
- `export_tags(path, on_tag, cancelled)` : `ExportCancelled` si annulé, sans laisser de fichier. L'annulation n'a plus d'effet pendant la relecture finale de `write_cbz`.

## Fenêtre — `_PageTagsWindow` (`page_tags_qt.py`)

`show_page_tags_window(panel, sources=())` ouvre la fenêtre, **unique pour toute l'application** (les tags sont communs aux deux panneaux), ou ramène devant celle qui est ouverte, et lui propose les `TagSource`.

**Entrées**, toutes vers `offer(sources)` :
- menu Système → « Gérer la liste des tags » (`menu.page_tags`, callback `show_page_tags`), actif même sans BD ouverte ni tag : sans page proposée ;
- menu Images ou clic droit sur une page → « Ajouter aux tags à supprimer » (`PanelWidget._add_page_tags`) : pages sélectionnées ;
- dépôt de fichiers dans la fenêtre, ou pages glissées depuis la mosaïque : toujours une copie (`Qt.CopyAction`), la source garde les siennes ;
- boutons « Choisir des images » et « Importer des tags » ;
- `.mvtags` déposé sur la mosaïque ou ouvert avec l'application : intercepté en tête de `PanelWidget._load_files`, même document occupé, jamais ajouté au document ;
- double-clic sur un `.mvtags` dans l'Explorateur : `_open_associated_path` (`MosaicView.py`), avec le **panneau actif**, pour que la fenêtre prenne le clavier (skills `app-registration`, `single-instance`).

**Arrivée d'une page examinée** (`_on_candidate`) : page choisie par l'utilisateur → `_store`, qui l'enregistre, puis `_TagList.reveal` (sélection, défilement, clavier à la liste) ; page déjà enregistrée, même sous une autre version (`ExaminedPage.image`) → son tag montré sélectionné de la même façon, et annoncée dans un cadre au-dessus de la liste (`_status`, comme les fichiers refusés) ; tag importé (`_Candidate.origin`, qui dit son fichier, son rang et son import) ou page unie → `_propose`, dans « À ajouter ». Toutes les pages d'une même série restent sélectionnées ensemble (`clearSelection` seulement au début, dans `offer`).

**Zone « À ajouter »** : masquée quand elle est vide ; case sous la vignette, à côté des dimensions (`_CheckedTagDelegate`, section « BD ouverte ») ; page unie décochée d'avance, avec un avertissement. « Ajouter » reste grisé tant que des pages sont en cours d'examen ou d'ajout.

**Longs travaux** : import, ajout des pages cochées et export se font dans le worker, avec un texte rouge et un lien Annuler (`_TaskText`, skill `canvas-overlay-progress`) **dans cette fenêtre**, jamais sur un panneau : ils ne concernent aucune BD. Rien n'est affiché sous `_TEXT_DELAY`. Chaque `_TaskText` crée l'`Event` qui annule son travail seul.
- **Import** (`_import`) : les fichiers donnés avant sa fin forment un seul import, compté à part (`_import_total`, `_import_left`) des pages choisies (`_examining`). Annuler (`_undo_import`) retire toutes ses pages, et seulement elles. **Piège** : des signaux du worker sont encore en route au moment du clic ; `_count_examined` les écarte d'après l'`Event` de leur import.
- **Ajout** (`_add_checked`, `_on_added`, `_on_add_done`) : terminé, il fait oublier les pages non cochées ; après une erreur ou Annuler, tout ce qui n'est pas ajouté reste proposé. Un signal `added` est toujours traité, même après Annuler : le tag est déjà sur le disque.
- **Export** : `_exporting` reste posé jusqu'à l'arrêt réel du worker. La confirmation (`_on_exported`) est une `InfoDialog` en HTML, tout son texte échappé, où le chemin est un lien vers `_open_file_location` (skill `explorer-select`). **Piège** : le menu du clic droit d'`InfoDialog` est débranché avant de poser celui d'un chemin (`setup_path_label_context_menu`), sinon les deux s'ouvriraient, et le premier copierait la cible interne du lien.
- **Piège** : avec des milliers de pages, rien de proportionnel à la liste ne se fait à chaque page. D'où `_TagList.items_by_digest`, un dictionnaire tenu à jour (une vignette s'ajoute et se retire uniquement par `add` et `remove`), et `_refresh_summary` appelé seulement toutes les 20 pages.

**Visionneuse** (`_TagViewer`, `_TagPane`) : ouverte par un double-clic sur une vignette (`_TagViewerOwner`, commun avec `_FoundTagsDialog`), sans aucun outil. **Mêmes gestes que la visionneuse principale** (exigence de l'utilisateur, skill `viewers`) : molette et ← → changent de page, Ctrl+molette et Ctrl+Plus/Moins agrandissent, Ctrl+0 et Ctrl+1, déplacement au bouton droit (ou gauche), F11 et double-clic pour le plein écran, Échap quitte le plein écran puis ferme. `_PageTagsWindow._turn_page` parcourt la liste d'où vient la page, sans boucler, saute les tags abîmés, et sélectionne la vignette correspondante. `_TagPane` hérite de `_ImagePane` (aperçu de la compression), où la molette agrandit : ne pas changer celle-ci pour les besoins des tags.

**`_TagWorker`** : un seul thread pour la fenêtre, qui prend son travail dans cet ordre :
1. un agrandissement (`_to_open`, une seule place : une nouvelle demande remplace celle qui attend, sinon une molette tournée vite finirait sur une page dépassée) ;
2. les examens de pages choisies par l'utilisateur et l'export (`_jobs`) ;
3. les vignettes des tags enregistrés (`_to_load`, rempli par `load(tags)` avant `start()`) : relues par `saved_page`, sinon refaites en décodant la page, puis gardées. Une page ajoutée n'attend donc pas que la liste soit affichée ;
4. les imports et les ajouts (`_long`) : des générateurs, avancés d'une page à la fois, pour que tout ce qui précède passe entre deux pages. `run` les ferme en s'arrêtant, sinon leur fichier de tags resterait ouvert ;
5. la vérification (`_verify`) des tags montrés d'après leur vignette gardée (`_to_verify`) : un tag abîmé perd sa vignette et est annoncé par `damaged` (`_on_damaged`), un peu après l'affichage de la liste.

**Piège** : une page proposée se compare à **tous** les tags, même pas encore affichés, sinon une autre version d'un tag serait enregistrée en double. Avant chaque examen, `_index_tags` cherche donc l'image des tags pas encore affichés, d'après leur vignette gardée (`saved_image_digest`), sinon en lisant le tag sans le décoder, et émet `indexed`. La fenêtre compare d'après `_images` (empreinte du tag → empreinte de son image, tags abîmés exclus), jamais d'après `_pages`, qui ne contient que les tags déjà affichés ; tout ajout ou retrait d'un tag met les deux à jour. Si la page est déjà enregistrée, `_examine` charge et vérifie son tag avant de l'annoncer (`_unverified`) : la fenêtre peut ainsi le montrer sélectionné, ou le remplacer par la page s'il est abîmé.

La vignette d'un tag qui vient d'être enregistré est déjà faite : elle voyage, compressée, dans `_Candidate.page.thumb`. Pour une page choisie, `_store` la confie au worker (`keep_thumb`) ; pour une page de « À ajouter », le worker l'écrit lui-même (`_add_tags`). `_pages` ne garde jamais de vignette (`thumb=None`), pour ne pas occuper la mémoire. Un échec d'écriture d'une vignette n'est pas montré à l'utilisateur, elle sera refaite.

Le worker n'émet que des `QImage`. Convention d'annulation : `_cancelled`, attente bornée. Libéré par `_release` à la fermeture (`closeEvent`, `reject`, `destroyed`).

**Échec d'enregistrement** d'un tag (disque plein, dossier protégé) : `ErrorDialog` avec `play_sound=True` (skill `wilhelm-scream-easter-egg`), une seule fois par série (`_add_failed`) ; cette page et les suivantes sont proposées dans « À ajouter ». Sans le son pour `TagsFileChangedError` (fichier déplacé, clé USB retirée : rien de grave).

**`tags_signal.changed`** : émis après tout ajout ou toute suppression. Tout affichage qui dépend de l'existence de tags s'y branche.

## BD ouverte — `find_tags_in_comic` (`page_tags_qt.py`)

`Archives` → `Rechercher les tags dans cette BD` (`menu.find_page_tags`, callback `find_page_tags` → `PanelWidget._find_page_tags`), aussi dans le sous-menu Archives du clic droit sur une zone vide. Compare les pages du document du panneau aux tags et **propose** de les supprimer : jamais de suppression sans réponse.

- **En arrière-plan** : `_TagSearch` (`QThread`) lit tous les tags une seule fois, puis compare les octets relevés au lancement. Une seule recherche à la fois par panneau (`PanelWidget.tag_search`), annulée à la fermeture du fichier (`register_cancel_on_close`), résultat abandonné si `doc_generation` a changé. Texte rouge sur la mosaïque du panneau au-delà de `_TEXT_DELAY`, avec le lien Annuler. Elle ne fait que lire : ce n'est pas une opération au sens de `begin_operation`, et la BD reste modifiable.
- **Comparaison** : sur les octets **actuels** des pages (une page retouchée depuis l'ouverture n'est plus un tag), par `TagIndex.recognizes`. Un tag abîmé et les pages illisibles sont ignorés. À la fin de la recherche, `tags_among` ne garde que les pages encore dans le document et encore identiques à un tag (`page_tags.entries_that_are_tags(entries, index)`).
- **Fenêtres** : aucun tag enregistré → `dialogs.batch_page_tags.no_tags` (la commande reste active, comme celle du lot) ; aucun trouvé → `dialogs.page_tags.none_found` ; sinon `_FoundTagsDialog`, un `ConfirmYNDialog` qui montre au-dessus de la question la vignette et le nom de **chaque** tag trouvé, quatre par rangée, avec un ascenseur au-delà. Vignettes : celles de la mosaïque (`mosaic_canvas._get_pixmap_for_size`).
- **Dessin** : `_CheckedTagDelegate` (commun avec la zone « À ajouter ») dessine chaque vignette dans son cadre, la case et le nom dessous, sur une ligne ; un clic sur l'un ou l'autre coche ou décoche. **Piège** : le dessin par défaut de Qt met la case à gauche de l'image, et on ne sait plus à quelle vignette elle se rapporte. La case est peinte à la main (bordure, fond bleu, `checkmark_white.png`). **Piège** : `ItemIsUserCheckable` est posé d'office par Qt sur tout `QListWidgetItem`, il ne dit pas si une case a été voulue ; une vignette dont l'état n'est pas posé (`setCheckState`) est dessinée décochée.
- **Cases** : une case par vignette, cochée d'avance, même pour un seul tag ; Oui grisé si aucune ne l'est. Question `dialogs.page_tags.found_message_checked` pour plusieurs tags, `dialogs.page_tags.found_message` pour un seul. `ask_async` répond l'ensemble des `entry_key` choisis (`_chosen_keys`), vide pour Non, la croix ou Échap. Décocher ne retire pas le tag de la liste enregistrée, et aucune phrase ne le rappelle (décision de l'utilisateur).
- **Double-clic** : la page s'ouvre dans `_TagViewer`, lue par un `_TagWorker` créé au premier agrandissement et arrêté à la destruction de la fenêtre. Ouverture et fermeture de la visionneuse sont communes avec `_PageTagsWindow` (`_TagViewerOwner`) ; `_turn_page` reste propre à chaque fenêtre. **Piège** : ici une page se repère par son rang, jamais par son empreinte, le même tag pouvant figurer plusieurs fois dans la BD.
- **Réponse Oui** : la question est non modale. Seules partent les pages choisies (reconnues par `undo_redo.entry_key`, qui survit à un Annuler, contrairement à l'identité de l'entrée) qui sont encore des tags, d'après l'index de la recherche (`tags_among`), sans relire les tags : un tag retiré de la liste pendant que la question est affichée compte donc encore ; rien si une opération est en cours. Suppression par `duplicate_detection_qt.delete_pages` (historique, ComicInfo.xml, mosaïque), après avoir vidé `selected_indices`, dont les positions seraient décalées.
- La commande est dans `BUSY_BLOCKED_COMMANDS` et `SUBFOLDER_BLOCKED_COMMANDS` (`panel_widget.py`). Le fichier ne change qu'à l'enregistrement.

## Lot — `batch_page_tags_qt.py` et `page_tag_removal.py`

**Entrées** : `Fichier` → `Conversion de fichiers en lot` → `Supprimer les tags dans toutes les BD d'un dossier` (`batch_remove_tags`, juste avant « Réduire le poids des pages des BD », qui changerait les octets des pages de tag), et la fenêtre de dépôt d'un dossier (`drop_handler_qt._make_batch_page_tags`), toutes deux vers `remove_tags_in(parent, dirs, callbacks)`.

**Aucun tag enregistré** :
- menu : la commande reste active et `_refuse_without_tags` l'explique (`dialogs.batch_page_tags.no_tags`), une entrée de menu grisée n'ayant pas d'info-bulle ;
- fenêtre de dépôt : ligne grisée avec l'info-bulle `dialogs.page_tags.no_tags` (`BatchDropDialog._update_tags_choice`), mise à jour par `tags_signal` même fenêtre ouverte. Si la ligne était choisie, le choix revient au groupe « Convertir les BD en CBZ ».

**Formats** : CBZ, CBR, CB7, CBT, d'après leur format réel. Jamais PDF ni DjVu (pages recalculées), ni EPUB, MOBI, AZW3 (texte perdu) : un tel fichier sous l'extension d'une BD est laissé tel quel et noté au journal.

**`remove_tags`** (une BD) :
1. `_tag_positions` : une page n'est lue que si la liste des fichiers de l'archive permet qu'elle soit un tag, puis elle est comparée par l'empreinte de son image (`TagIndex.recognizes`), jamais par ce premier tri seul. Copie exacte d'un tag :
   - **CBZ** : par le CRC-32 inscrit dans le ZIP (`ZipInfo.CRC`), pas par le poids : une archive abîmée peut annoncer un faux poids pour une page qui se lit bien, et le tag resterait. Un CRC faux rend la page illisible, elle ne peut donc pas être retirée.
   - **CBR, CB7, CBT** : par le poids (un CBT n'a pas de CRC de ses pages). Le lecteur commun ne donne pas celui des membres d'un CB7 : il vient de `_list_7z_members(chemin, sizes)`. Poids inconnu : la page est lue.
   - **Autre version d'un tag JPEG** : le poids de la page doit dépasser celui de l'image du tag de `MAX_ANNEX_SIZE` au plus (`may_be_version`). Dans un CBZ ou un CBT, seul le début de la page est alors lu (`ArchiveReader.read_start`), et le reste si son en-tête et le poids de son image sont ceux d'un tag (`starts_like_version`). Un CBR ou un CB7 ne se lit qu'en entier, un programme étant lancé pour chaque page : le lot y est beaucoup plus lent. Une version aux informations annexes plus lourdes que `MAX_ANNEX_SIZE` n'est pas reconnue par le lot (elle l'est dans la BD ouverte) ; augmenter cette limite fait lire plus de pages ordinaires.
2. Aucun tag : fichier intact, format gardé. Que des tags (les images de `__MACOSX` ne comptent pas) : pages gardées, `only_tags`, signalé dans le résumé et le journal. Dans les deux cas, la BD est quand même réécrite si elle contient un fichier système (skill `batch-processing`, `ecriture-cbz.md`).
3. Sinon, CBZ écrit et relu par l'écrivain du lot. Un `.cbz` est remplacé sous son nom, l'ancien allant à la Corbeille (`trash_replaced`) ou supprimé définitivement ; une BD d'un autre format prend un nom libre réservé, et `delete_source` supprime l'original une fois le CBZ relu.
4. Pages gardées copiées à l'octet près (`keep_bytes=True`). Un fichier illisible refuse toute la BD (`UnreadPagesError`), laissée intacte. La signature de la source est contrôlée avant et après l'écriture.
5. ComicInfo.xml écrit en dernier, par `comic_info_without_pages` : `<Page>` retirées, suivantes renumérotées, `PageCount` déjà présent mis à jour. Recopié tel quel s'il n'est lisible que réparé, ou si un TIFF de plusieurs pages décale les numéros.

**Le reste** (réservation des fichiers, annulation, disque plein, journal en latin, résumé) suit les briques communes : skill `batch-processing`. Journal `removetags` : pages retirées, BD laissées intactes et leur motif, erreurs. Les tags sont lus une fois au lancement : ceux ajoutés pendant le lot ne comptent pas.

**Poids et taux de compression ZIP** : au taux 0, une BD réécrite perd la compression ZIP qu'elle avait et peut devenir plus lourde, même avec des pages en moins. Le taux 0 sert à aller vite : ne jamais proposer de le changer, ni forcer un autre taux dans ce lot.
- **Avant le lancement** : la fenêtre de confirmation l'annonce, au taux 0 seulement (`details` dans `remove_tags_in`, clé `dialogs.batch_page_tags.no_compression`).
- **Résumé** : `_PageTagsSummaryDialog._message` donne le poids des BD modifiées avant et après, par sa propre clé `dialogs.batch_page_tags.weight_line`. Ne pas reprendre celle du lot « Réduire le poids des pages des BD » (`dialogs.batch_page_weight.weight_line`), qui parle de fichiers allégés.

## Modifier

- **Nouveau format traité** : `_COMIC_EXTS` et `_COMIC_KINDS` (`batch_page_tags_qt.py`), puis la lecture dans `_tag_positions` et `_write_kept`. Vérifier d'abord que ses pages sont rendues à l'octet près.
- **Nouvelle façon d'ajouter un tag** : construire des `TagSource` et appeler `show_page_tags_window`, jamais `add_tag` directement.
- **Libellés** : le nom d'une commande est cité dans `help.batch_page_tags_content` ; changer les deux ensemble, dans toutes les langues. `menu.batch_page_tags` et `buttons.batch_page_tags` ont la même valeur, et `menu.page_tags` (« Gérer la liste des tags ») est aussi cité par `dialogs.batch_page_tags.no_tags`, qui nomme en plus le menu Système. Le titre de la fenêtre, `dialogs.page_tags.window_title` (« Tags à supprimer »), est aussi celui de la section du mode d'emploi, cité à la fin de `help.batch_extensions_content` (skill `user-guide`). Mots à employer en klingon, sindarin et quenya : lexiques de `conversion_tools/`.
- **Tests** : `tests/test_page_tags.py`, `tests/test_page_tags_window.py` (ajout direct, ordre de travail du worker, import, ajout et leur annulation, changement de page, recherche dans la BD ouverte), `tests/test_page_tag_removal.py`, `tests/test_app_registration.py`, `tests/test_convert_all_batch.py` (fenêtre de dépôt), `tests/test_fuzz_files.py` et `fuzz/fuzz_files.py` (archives abîmées).

## Pièges

- **Un tag recompressé ou redimensionné est une autre image** : chaque version s'enregistre. Le lot se lance avant « Réduire le poids des pages des BD », qui changerait les octets des pages de tag.
- **Extension jamais crue** : un tag prend celle de son vrai format, sinon la même page aurait deux fichiers.
- **Une page banale enregistrée par erreur** (page blanche) serait supprimée partout où elle est identique : ne pas affaiblir l'avertissement des pages unies.

## Références croisées

- `batch-processing` — briques communes des lots, `BatchDropDialog`.
- `comicinfo-metadata-editor` — `comic_info_without_pages`, type de page.
- `drag-and-drop` — dépôt d'un `.mvtags`, pages glissées depuis la mosaïque.
- `menu-bar`, `qt-context-menus` — entrées des menus.
- `app-registration`, `single-instance` — double-clic sur un `.mvtags`.
- `config-storage` — dossier `%APPDATA%\MosaicView`.
- `canvas-overlay-progress` — texte rouge d'avancement et lien Annuler.
- `file-close` — annulation de la recherche à la fermeture du fichier.
- `explorer-select` — lien vers le fichier exporté.
- `duplicate-detection` — pages identiques dans une même BD, détection sans rapport ; sa fonction `delete_pages` supprime aussi les tags de la BD ouverte.
- `undo-redo` — `entry_key`, historique de la suppression.
- `user-guide` — section « Tags à supprimer » du mode d'emploi (`help.batch_page_tags_content`).
- `viewers` — gestes de la visionneuse principale, repris par celle des tags.
- `image-format-conversion` — `_ImagePane` et `_LinkedView` de l'aperçu de la compression, dont hérite la visionneuse des tags.
