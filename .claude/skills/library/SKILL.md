---
name: library
description: Bibliothèque (catalogue, base .mvdb, scan, recherche, extensions, export Excel). Utiliser pour library_db.py, library_window.py, virtual_library_panel.py, flow_layout_qt.py, le menu « Bibliothèque ».
---

# Bibliothèque — MosaicView

La Bibliothèque est un **catalogue** indépendant de la mosaïque : elle indexe en base SQLite tous les comics/ebooks/PDF/vidéos/etc. d'un ou plusieurs répertoires sur disque, permet de les rechercher par métadonnées ComicInfo, et ouvre le fichier choisi dans un panneau (`panel1`/`panel2`, voir skill `panels`). Elle ne touche jamais aux `images_data` d'un panneau réel tant que l'utilisateur n'a pas explicitement ouvert un fichier.

## Fichiers clés

- **`modules/qt/library_db.py`** — moteur SQLite pur (aucun Qt). Classe `LibraryDB` : création/ouverture de la base, scan incrémental du disque, recherche par critères, lecture/écriture `is_read`.
- **`modules/qt/library_window.py`** (~3965 lignes) — la fenêtre `LibraryWindow(QWidget)` : toute l'UI (toolbar, panneau de critères, prévisualisation, tableau de résultats), plus les workers Qt (`_ScanWorker`, `_PreviewWorker`).
- **`modules/qt/library_dialogs.py`** — dialogues annexes (ex. `NewDbDialog` pour créer une nouvelle base, accepte un paramètre `preset_dir` utilisé par le traitement batch de création de bibliothèque — voir skill `batch-library-create`).
- **`modules/qt/virtual_library_panel.py`** — `VirtualLibraryPanel`, le panneau logique (sans UI) que certaines opérations utilisent pour réutiliser le code panneau existant (ex. lecture ComicInfo) sans instancier un vrai `PanelWidget`. Voir skill `panels` section "La bibliothèque comme panneau virtuel".
- **`modules/qt/recent_dbs.py`** — liste des `.mvdb` récemment ouverts (persistée), utilisée par le sous-menu "Bases de données récentes" — voir skill `recent-items` pour ce module et son pendant `recent_files.py`.
- **`modules/qt/menubar_qt.py`** (`_populate_library_menu`) — construit le menu "Bibliothèque" (libellé « Base de données » en français, aussi monté dans le menu contextuel du canvas) : ouverture de la fenêtre, liste des DB récentes, puis les commandes de gestion de la base ajoutées au même niveau par `LibraryWindow.build_db_menu` — voir skill `menu-bar` pour la structure générale de la barre de menus.
- **`modules/qt/panel_widget.py`** (`_prewarm_library`, `_open_library`, `_open_library_db`) — point d'entrée depuis un panneau réel.

## Le fichier `.mvdb`

Une base bibliothèque est un fichier SQLite unique avec l'extension `.mvdb`. Il n'y a pas de format propriétaire : `sqlite3` suffit pour l'inspecter directement. `LibraryDB.rename()` est la seule opération qui renomme ce fichier ; `_backup()` copie systématiquement l'ancien contenu vers `<db>.mvdb.old` avant toute écriture destructive (scan, set_read, set_master_dir, add_directory, rename).

### Schéma (3 tables)

- **`comics`** — une ligne par fichier indexé. Colonnes fixes (`relative_path` UNIQUE, `filename`, `file_extension`, `file_size`, `file_modified_at`, `indexed_at`, `has_comicinfo`, `can_have_comicinfo`, `is_read`, `page_count`) + tous les champs ComicInfo (`_COMICINFO_FIELDS` : `series`, `writer`, `summary`, `characters`, etc.) stockés en TEXT même pour des valeurs numériques (`number`, `volume`, `year`...).
- **`directories`** — les répertoires indexés. `is_master=1` marque le répertoire maître (racine utilisée pour calculer `relative_path` de tous les fichiers, y compris ceux des répertoires additionnels `is_master=0`). Une seule ligne peut avoir `is_master=1`.
- **`meta`** — clé/valeur libre, utilisée aujourd'hui uniquement pour `columns_config` (liste JSON des colonnes visibles du tableau, par base).

### Extensions indexées

Le fichier définit des ensembles disjoints en tête (`_ARCHIVE_EXTS`, `_EBOOK_EXTS`, `_VIDEO_EXTS`, `_AUDIO_EXTS`, `_OTHER_SCAN_EXTS`) qui forment `_ALL_EXTS` (tout ce que le scan ramasse) et `_MEDIA_TYPE_*` (catégories du champ virtuel `media_type`, calculé à la volée depuis `file_extension`, jamais stocké). **Piège** : ajouter une extension à indexer nécessite de la mettre dans le bon set ET dans exactement une catégorie `_MEDIA_TYPE_*` (ou la laisser tomber dans `mt_other` par omission volontaire) — ne jamais dupliquer une extension dans deux catégories, elles doivent rester disjointes (commentaire explicite à côté de ces ensembles, en tête de `library_db.py`).

**Livres MOBI/AZW3** (`.mobi`, `.azw`, `.azw3`, `.prc`, dans `_EBOOK_EXTS`) : ouverts dans MosaicView depuis la Bibliothèque comme une BD, avec une couverture dans l'aperçu ; leur nombre de pages n'est pas compté, comme pour l'EPUB (décision de l'utilisateur). Un livre MOBI mal nommé (en `.cbz`, `.cbr`…) est signalé et renommé en `.azw3` ou `.mobi` selon son contenu (voir « Archives mal nommées »). `.kfx` reste un simple ebook catalogué : ce format n'est pas lu.

**Documents DjVu** (`.djvu`, `.djv`, dans `_EBOOK_EXTS`, catégorie « Livres numériques » ; `_DJVU_EXTS`) : ouverts dans MosaicView depuis la Bibliothèque comme une BD (skill `archive-image-loading`, section « DjVu »). Leur nombre de pages est compté par `_count_pages` (`djvu_book.DjvuBook`, `len(book.pages)`) : lu dans le document sans rendre aucune page, moins d'un centième de seconde ; un document refusé reste sans nombre. Couverture : voir « Couverture de l'aperçu ». Un DjVu mal nommé (en `.cbz`…) est signalé et renommé en `.djvu` comme toute archive mal nommée (format réel `DJVU`, absent de `_READ_KINDS` : ni ComicInfo.xml ni nombre de pages tant qu'il garde ce nom). « Convertir en CBZ » le convertit par le lot DjVu (`_CONVERTIBLE_EXTS`, skill `batch-processing`).

## Où lire la suite

Le détail est dans des fichiers annexes de ce dossier. **Avant de modifier du code, lire en entier l'annexe du sujet concerné.**

| Annexe | À lire pour | Sections et passages cités ailleurs |
|---|---|---|
| `scan.md` | Scan, ComicInfo.xml catalogué, comptage des pages, réindexation, extensions fausses | « Scan incrémental », « Quel ComicInfo.xml est catalogué », « Ce qui compte comme une page », « Arrêt du scan quand la base change », « Annulation du scan », « Archives mal nommées » |
| `affichage.md` | Aperçu, couverture, métadonnées affichées, recherche, bases récentes, export Excel | « Aperçu », « Couverture de l'aperçu », « Métadonnées sous l'aperçu », « Bases récentes », « Export Excel », « Recherche par critères » |
| `fenetre.md` | Boutons, opérations en cours, écritures, vie et placement de la fenêtre, ouverture d'un comic dans un panneau | « Barres de boutons et taille de la fenêtre », « Écritures dans un fichier », « Opération en cours », « Callbacks différés et changement de base », « Confirmations liées à la base ouverte », « Cycle de vie de la fenêtre », « Ouvrir un comic depuis la Bibliothèque », « Placement des fenêtres de la Bibliothèque » |
| `conversion.md` | « Convertir en CBZ » (une archive, un PDF, une image, plusieurs fichiers), et ce que d'autres skills décrivent | « Ce qui n'est PAS géré ici », « Jamais d'échec silencieux », « Convertir en CBZ », « Plusieurs fichiers » |

« Plus haut », « plus bas », « ci-dessus » ou « ci-dessous » peuvent désigner un passage d'un autre de ces fichiers : le retrouver par ce tableau. Une nouvelle information va dans l'annexe de son sujet, pas ici.

## Chemin d'un fichier indexé — `LibraryDB.get_absolute_path(comic_id)`

Utilisé par toutes les actions sur un fichier de la base (ouvrir dans MosaicView, ouvrir avec l'application par défaut, montrer dans l'Explorateur, convertir en CBZ, éditer ComicInfo.xml, aperçu). `relative_path` est relatif au répertoire maître :
- fichier du maître → `safe_join(master, rel)` ;
- fichier d'un **répertoire additionnel** → chemin relatif en `../…`, ou absolu s'il est sur un autre lecteur (`os.path.relpath` lève `ValueError`, le scan garde alors le chemin absolu) : `safe_join` le refuse, et le chemin reconstruit (`normpath(join(master, rel))`) n'est accepté que s'il est dans l'un des répertoires de la base (`_is_in_library_dirs`) ;
- sinon `None` : les appelants ignorent l'action. Une ligne d'une base abîmée ou reçue d'un tiers ne peut ainsi pas livrer un fichier quelconque du disque à la conversion (qui supprime la source) ou à `os.startfile`. **Limite** : les répertoires sont eux-mêmes lus dans la base ; une `.mvdb` reste un fichier de l'utilisateur, de confiance.
Ne jamais supprimer le repli des répertoires additionnels (ils deviendraient inaccessibles). Testé par `tests/test_library_db.py` (répertoire additionnel accessible, chemins hors des répertoires refusés).

## Ajouter un nouveau champ de recherche/colonne

1. Ajouter la colonne dans `_CREATE_COMICS` (`library_db.py`) si c'est un nouveau champ ComicInfo — l'ajouter aussi à `_COMICINFO_FIELDS` pour qu'`_index_file` le peuple depuis le XML.
2. L'ajouter à `LibraryDB._SEARCHABLE` pour qu'il soit accepté par `search`/`search_cursor` (whitelist anti-injection — une omission ici rend le champ silencieusement ignoré, pas une erreur).
3. Si le champ est numérique stocké en TEXT, l'ajouter à `_INT_CAST_FIELDS`. Si c'est un booléen texte façon ComicInfo (`Yes`/`No`), l'ajouter à `_YESNO_TEXT_FIELDS`.
4. Côté UI : ajouter l'entrée à `_ALL_FIELDS`/`_ALL_COLUMNS`/`_DEFAULT_COLUMNS` (constantes en tête de `library_window.py`) pour qu'une `_FieldRow` et une colonne de tableau soient générées automatiquement.
5. Toute base `.mvdb` existante ne verra la nouvelle colonne remplie qu'après un rescan (`_action_scan`) — `CREATE TABLE IF NOT EXISTS` ne rajoute pas de colonne à une table déjà créée avec un schéma plus ancien (pas de migration `ALTER TABLE` en place aujourd'hui). Si une migration de schéma s'avère nécessaire, le signaler avant de l'implémenter plutôt que de supposer que `IF NOT EXISTS` suffit.
