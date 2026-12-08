---
name: batch-cbt-convert
description: Localiser ou modifier la conversion par lot CBT→CBZ (tarfile stdlib par archive_names.open_tar et le lecteur commun, sans dépendance externe). Utiliser dès qu'une tâche touche à batch_convert_cbt_to_cbz ou au traitement "Conversion en lot de fichiers CBT en CBZ".
---

# Conversion par lot CBT→CBZ — MosaicView

Un des 8 traitements par lot du projet (skill `batch-processing`, **à lire en premier** pour l'architecture commune : pattern confirm/progress/summary, contrat `batch_callbacks`, registre anti-GC `_active_batches`, deux points d'entrée menu/drop). Ce skill-ci détaille uniquement les spécificités du flux CBT — ne pas dupliquer ici ce qui est déjà couvert par le skill général.

Convertit récursivement tous les fichiers `.cbt` d'un dossier en `.cbz`, dans `modules/qt/batch_dialogs_qt.py` (`batch_convert_cbt_to_cbz` → `batch_convert_cbt_to_cbz_confirm` → `_run_cbt_conversion`, résumé `_CbtSummaryDialog`).

**Flux le plus simple des 4 conversions classiques** (skill `batch-processing`, section "Comment ajouter un nouveau flux") — pas de dépendance externe (`rarfile` pour CBR) ni de binaire embarqué (`7z.exe` pour CB7) ni de process séparé (PDF) : uniquement `tarfile`, module de la bibliothèque standard Python, ouvert par `archive_names.open_tar`. Recommandé comme modèle de copie pour un nouveau flux batch simple.

## Lecture de l'archive — lecteur commun, jamais `tarfile.open` direct

Le TAR est toujours ouvert par `archive_names.open_tar` (appelée par le lecteur commun et par `detect_archive_type`) : `tarfile.open(chemin, 'r:*')`, compression détectée automatiquement (TAR non compressé, gzip, bzip2, xz), en-têtes contrôlés avant leur lecture. Un CBT aux noms ou en-têtes démesurés (quelques Ko compressés qui occuperaient des centaines de Mo) ou contenant un fichier « creux » est refusé avec sa raison : erreur du lot, CBT gardé (skill `archive-image-loading`, « Noms et en-têtes démesurés »). Ouverture deux fois, indépendamment (comme CBR) :

1. **Vignette** : `_emit_first_page_thumbnail(cbt_path, …)`, qui passe par `archive_members.first_page` (même page qu'à l'ouverture, mêmes protections) ; vignette vide si l'archive ne se lit pas.
2. **Conversion réelle** : lecteur commun (`open_archive(cbt_path, "CBT")`, `archive.files()` : fichiers ordinaires seulement — tous, pas seulement les images, mêmes raisons que CBR : préserver `.nfo`/`ComicInfo.xml` —, noms sans « ./ », dans l'ordre de l'ouverture), extraits un par un par `archive.read` → `_tar_info_read(archive, tarinfo)` (`archive_members.py` : refuse avant lecture un membre annoncé à plus de `MAX_MEMBER_SIZE` — un membre TAR « creux » de taille annoncée énorme serait rempli de zéros en mémoire —, page alors en échec et CBT gardé ; skill `archive-image-loading`, « Lecture des membres »). Itérer sur les `TarInfo` évite le piège des homonymes de `getmember(nom)`.

La vignette ne montre que des images (`IMAGE_EXTS`, choix de `first_page`) ; la boucle de conversion traite tous les fichiers, sans filtre d'extension.

## Détection du vrai format et redirection

Même mécanique que les autres flux (`detect_archive_type`) — 5 formats de redirection possibles pour un `.cbt` mal nommé : **CBZ, CBR, CB7, EPUB et MOBI** (`renamed_cbz`/`renamed_cbr`/`renamed_cb7`/`renamed_epub`/`renamed_mobi` ; un livre MOBI prend `.azw3` ou `.mobi` selon son contenu), renommage par `_rename_misnamed`, résumé et journal à 5 compteurs conditionnels (ligne écrite seulement si > 0, « Renommés (CBT→CBZ) ») identiques en structure à `batch-cbr-convert`/`batch-cb7-convert`.

## Écriture du CBZ, suppression, log, résumé

Strictement identiques aux deux autres flux "archive classique" (voir `batch-cbr-convert` pour le détail complet, transposable directement) : normalisation `CMYK`/`YCbCr`/`I`/`F` par `_normalized_page_bytes`, fallback écriture brute si PIL échoue, CBZ aplati avec noms homonymes suffixés `_2`, `_3`… via `_unique_flat_name(member.name, written_names)` (skill `batch-processing`, section "Écriture du CBZ de sortie"), `gc.collect()` tous les 20 pages, nom `.cbz` libre réservé auprès des autres lots et lot refusé si un autre lot traite déjà l'un de ses fichiers (skill `batch-processing`, « Un seul lot à la fois sur les mêmes fichiers »), CBZ incomplet jeté sans prendre son nom (`_IncompleteCbz`), suppression de la source par `converted_cbz.delete_source(cbz, cbt_path, permanent=is_permanent)` après la fermeture du TAR (skill `batch-processing`, « Écrire, relire, supprimer »), `Log_cbttocbz_{timestamp}.txt`, `_CbtSummaryDialog` (lancé par la Bibliothèque avec `on_finished`, résumé non affiché mais rendu à la chaîne, `("cbt", summary_data)`, comme pour CBR). La boucle est la fonction commune `_copy_pages_to_cbz`, avec `lambda m: _tar_info_read(archive, m)` comme lecteur (taille contrôlée avant lecture, `MAX_MEMBER_SIZE`) et `lambda m: _tar_entry_name(m.name)` comme nom de page — `tar_entry_name` (`modules/qt/archive_names.py`, module sans Qt partagé par tous les lecteurs) retire le préfixe `./` ou `/` que certains outils ajoutent, comme à l'ouverture d'un CBT (skill `archive-image-loading`) : sans lui, le CBZ produit contenait un faux sous-dossier « . » à aplatir avant tout enregistrement ; un membre illisible (TAR tronqué…) empêche la suppression du CBT (skill `batch-processing`, "Suppression de la source — uniquement après une sortie complète").

## Comment étendre

- **Ce fichier est le modèle recommandé** pour créer un nouveau flux de conversion batch simple — voir la section "Comment ajouter un nouveau flux" du skill `batch-processing`, qui recommande explicitement CBT comme base à copier plutôt que CBR/CB7/PDF/IMG.

## Pièges connus

- **Jamais de liste d'extensions locale** : toujours `IMAGE_EXTS` importée d'`archive_names.py` ; une copie locale incomplète écartait les pages `.jfif`/`.pjpeg`/`.pjp`/`.ico` de la vignette d'aperçu.
- **Jamais de `tarfile.open` direct** : `tarfile` lit sans limite les en-têtes étendus (noms longs, en-têtes PAX) ; seule `archive_names.open_tar` les contrôle. Elle garde `'r:*'` (compression déduite automatiquement) : ne pas fixer un mode explicite (`'r:gz'`, etc.).
- Voir aussi les pièges génériques déjà documentés dans `batch-cbr-convert` (converted_count incrémenté même si suppression échoue, collision de nom de log à la minute près) — identiques ici.

## Références croisées

- `batch-processing` — architecture commune (pattern confirm/progress/summary/thread, contrat de callbacks, registre anti-GC, points d'entrée menu/drop) ; à lire avant ce skill-ci ; recommande ce flux CBT comme modèle de copie pour un nouveau format.
- `batch-cbr-convert` — détail complet du pattern d'écriture CBZ/log/résumé à 5 compteurs, transposable directement ici.
- `batch-cb7-convert` — le troisième format de redirection possible pour un fichier `.cbt` mal nommé.
- `zip-compression` — réglage appliqué à l'écriture du CBZ de sortie.
- `temp-files` — emplacement du log d'erreurs/renommages.
