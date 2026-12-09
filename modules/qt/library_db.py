"""
modules/qt/library_db.py — Moteur SQLite de la bibliothèque MosaicView

Gère :
  - Création / ouverture d'une DB bibliothèque (.db)
  - Structure des tables (comics, directories)
  - Scan incrémental (nouveaux / modifiés / supprimés)
  - Lecture/écriture is_read
  - Sauvegarde automatique .db.old avant chaque écriture
"""

import os
import shutil
import sqlite3
import datetime
import time

from modules.qt.utils import safe_join, walk_without_links
from modules.qt.archive_names import IMAGE_EXTS, MAX_MEMBER_SIZE

try:
    import rarfile
except ImportError:
    rarfile = None

# Extensions supportées
_ARCHIVE_EXTS   = {'.cbz', '.cbr', '.cb7', '.cbt', '.zip'}
_EBOOK_EXTS     = {'.epub', '.mobi', '.azw', '.azw3', '.prc', '.kfx', '.kepub',
                   '.djvu', '.djv'}
# Documents DjVu : pages comptées par le décodeur (djvu_book), sans rendu
_DJVU_EXTS      = {'.djvu', '.djv'}
_VIDEO_EXTS     = {'.mp4', '.mkv', '.avi', '.mov', '.wmv', '.flv', '.webm',
                   '.m4v', '.mpg', '.mpeg', '.3gp', '.ts', '.m2ts', '.vob',
                   '.ogv', '.rm', '.rmvb', '.divx', '.asf', '.f4v',
                   '.ifo', '.bup'}
_AUDIO_EXTS     = {'.mp3', '.wav', '.flac', '.aac', '.ogg', '.wma', '.m4a',
                   '.m4b', '.opus', '.aiff', '.alac', '.ape', '.dsd', '.dsf',
                   '.amr', '.mid', '.midi', '.ac3', '.dts', '.m3u',
                   '.xma'}
# Extensions indexées mais sans catégorie de recherche propre : tombent dans
# "Autres" via le complément NOT IN de _MEDIA_TYPE_CLAUSES['mt_other'].
_OTHER_SCAN_EXTS = {'.txt', '.doc', '.cue', '.htm', '.html', '.rtf', '.log',
                    '.xlsx', '.xls', '.placeholder', '.nfo',
                    '.sub', '.swf', '.url'}
_NO_COMICINFO   = ({'.pdf', '.jpg', '.jpeg', '.png', '.gif', '.tiff', '.tif',
                    '.bmp', '.webp', '.avif', '.heic', '.heif'}
                   | _EBOOK_EXTS | _VIDEO_EXTS | _AUDIO_EXTS | _OTHER_SCAN_EXTS)
_ALL_EXTS       = _ARCHIVE_EXTS | _NO_COMICINFO

# Délai maximal (secondes) entre deux validations des écritures d'un scan
# (LibraryDB.scan) : durée au-delà de laquelle une écriture de la fenêtre de
# la Bibliothèque attendrait le verrou d'écriture tenu par le scan.
_SCAN_COMMIT_INTERVAL = 0.2

# Catégories du champ virtuel 'media_type' (calculé depuis file_extension,
# non stocké en base). _MEDIA_TYPE_COMICS/_EBOOKS/_PDF/_IMAGES/_VIDEO/_AUDIO
# doivent rester disjointes ; tout le reste (dont _OTHER_SCAN_EXTS) tombe
# dans "Autres".
_MEDIA_TYPE_COMICS = {'.cbz', '.cbr', '.cb7', '.cbt'}
_MEDIA_TYPE_EBOOKS = _EBOOK_EXTS
_MEDIA_TYPE_PDF    = {'.pdf'}
_MEDIA_TYPE_IMAGES = {'.jpg', '.jpeg', '.bmp', '.png', '.tif', '.tiff', '.webp',
                      '.gif', '.avif', '.heic', '.heif'}
_MEDIA_TYPE_VIDEO  = _VIDEO_EXTS
_MEDIA_TYPE_AUDIO  = _AUDIO_EXTS

# Champs ComicInfo stockés dans la DB (correspond à parse_comic_info_xml)
_COMICINFO_FIELDS = [
    'title', 'series', 'number', 'volume', 'summary', 'writer',
    'penciller', 'inker', 'colorist', 'letterer', 'cover_artist', 'editor',
    'publisher', 'imprint', 'genre', 'web', 'page_count', 'language_iso',
    'format', 'black_and_white', 'manga', 'year', 'month', 'day', 'notes',
    'characters', 'teams', 'locations', 'story_arc', 'story_arc_number',
    'series_group', 'count', 'alternate_series', 'alternate_number',
    'alternate_count', 'age_rating', 'series_complete', 'translator',
    'tags', 'scan_information', 'community_rating', 'review', 'gtin',
]

_CREATE_COMICS = """
CREATE TABLE IF NOT EXISTS comics (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    relative_path    TEXT NOT NULL,
    filename         TEXT NOT NULL,
    file_extension   TEXT NOT NULL,
    file_size        INTEGER,
    file_modified_at TEXT,
    indexed_at       TEXT,
    has_comicinfo    INTEGER NOT NULL DEFAULT 0,
    can_have_comicinfo INTEGER NOT NULL DEFAULT 1,
    is_read          INTEGER NOT NULL DEFAULT 0,
    page_count       INTEGER,
    title            TEXT,
    series           TEXT,
    number           TEXT,
    volume           TEXT,
    summary          TEXT,
    writer           TEXT,
    penciller        TEXT,
    inker            TEXT,
    colorist         TEXT,
    letterer         TEXT,
    cover_artist     TEXT,
    editor           TEXT,
    publisher        TEXT,
    imprint          TEXT,
    genre            TEXT,
    web              TEXT,
    language_iso     TEXT,
    format           TEXT,
    black_and_white  TEXT,
    manga            TEXT,
    year             TEXT,
    month            TEXT,
    day              TEXT,
    notes            TEXT,
    characters       TEXT,
    teams            TEXT,
    locations        TEXT,
    story_arc        TEXT,
    story_arc_number TEXT,
    series_group     TEXT,
    count            TEXT,
    alternate_series TEXT,
    alternate_number TEXT,
    alternate_count  TEXT,
    age_rating       TEXT,
    series_complete  TEXT,
    translator       TEXT,
    tags             TEXT,
    scan_information TEXT,
    community_rating TEXT,
    review           TEXT,
    gtin             TEXT,
    UNIQUE(relative_path)
)
"""

_CREATE_DIRECTORIES = """
CREATE TABLE IF NOT EXISTS directories (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    path       TEXT NOT NULL UNIQUE,
    is_master  INTEGER NOT NULL DEFAULT 0
)
"""

_CREATE_META = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
)
"""


# ── Helpers ───────────────────────────────────────────────────────────────────

def _now_iso():
    return datetime.datetime.now().isoformat(timespec='seconds')


def _date_bound_before(v: str) -> str:
    """Borne inférieure pour 'avant' : retourne v tel quel (comparaison ISO prefix suffit)."""
    return v.strip()


def _date_bound_after(v: str) -> str:
    """Borne pour 'après' : incrémente la partie pertinente selon la précision saisie.
    '2024'      → '2025'
    '2024-03'   → '2024-04'
    '2024-12'   → '2025-01'
    '2024-03-15'→ '2024-03-16'
    '2024-03-31'→ '2024-04-01'  (approximation : on laisse SQLite gérer les débordements via tri lexico)
    """
    v = v.strip()
    parts = v.split('-')
    try:
        if len(parts) == 1:
            return str(int(parts[0]) + 1)
        elif len(parts) == 2:
            y, m = int(parts[0]), int(parts[1])
            if m == 12:
                return f"{y + 1:04d}-01"
            return f"{y:04d}-{m + 1:02d}"
        else:
            y, m, d = int(parts[0]), int(parts[1]), int(parts[2])
            # Utilise datetime pour incrémenter proprement le jour
            dt = datetime.date(y, m, d) + datetime.timedelta(days=1)
            return dt.isoformat()
    except (ValueError, TypeError):
        return v


def _ext(filename):
    return os.path.splitext(filename)[1].lower()


def _can_have_comicinfo(filepath):
    return _ext(filepath) in _ARCHIVE_EXTS


# Valeur par défaut du paramètre `kind` des lectures ci-dessous : format à
# déterminer (_scanned_archive_kind), None voulant dire « contenu non lu »
_DETECT = object()

# Formats dont la Bibliothèque lit le contenu (ComicInfo.xml, nombre de
# pages), d'après le format réel : un EPUB est un ZIP. Jamais le CB7, qui
# demanderait de lancer 7-Zip pour chaque fichier du scan.
_READ_KINDS = {"CBZ": "CBZ", "EPUB": "CBZ", "CBR": "CBR", "CBT": "CBT"}


def _real_archive_kind(filepath):
    """Format réel, lu dans le contenu (archive_type_detector), d'un fichier
    dont l'extension est celle d'une archive (_ARCHIVE_EXTS) ; None pour les
    autres fichiers et pour un format inconnu ou un fichier illisible."""
    if _ext(filepath) not in _ARCHIVE_EXTS:
        return None
    from modules.qt.archive_type_detector import detect_archive_type
    return detect_archive_type(filepath)


def _misnamed_kind(filepath, real_kind):
    """Format réel `real_kind` si l'extension de `filepath` annonce une
    archive d'un autre format (ZIP nommé .cbr…), None sinon. « .zip » est un
    CBZ bien nommé (archive_members.kind_from_extension)."""
    from modules.qt.archive_members import kind_from_extension
    if real_kind is None or real_kind == kind_from_extension(filepath):
        return None
    return real_kind


def _comicinfo_lookup(filepath, read, kind=_DETECT):
    """Le ComicInfo.xml de l'archive, tel que l'ouverture du comic le retient :
    le premier fichier nommé exactement ComicInfo.xml à la racine, ou celui du
    dossier de ses pages (comic_info.comic_info_member, nom TAR sans « ./ » :
    tar_entry_name).
    read=False : True s'il existe ; read=True : ses octets. None si absent ou
    format non géré. kind : format de lecture déjà déterminé
    (_scanned_archive_kind), sinon déterminé ici. Lecteur commun
    (archive_members.open_archive, comme à
    l'ouverture du comic) : ZIP ouvert par open_zip, membre lu par son objet
    d'archive et jamais par nom (homonymes, RAR compris). Taille annoncée
    contrôlée avant la lecture
    (_check_comicinfo_size) : une archive piégée avec un ComicInfo.xml
    énorme épuiserait sinon la mémoire pendant le scan."""
    from modules.qt.comic_info import comic_info_member
    if kind is _DETECT:
        kind = _scanned_archive_kind(filepath)
    if kind is None:
        return None
    from modules.qt.archive_members import open_archive
    with open_archive(filepath, kind) as archive:
        member = comic_info_member(archive.files(), lambda m: m.name)
        if member is None:
            return None
        if not read:
            return True
        _check_comicinfo_size(member.size)
        return archive.read(member)


def _scanned_archive_kind(filepath, real_kind=_DETECT):
    """Format dans lequel la Bibliothèque lit le contenu d'une archive
    (ComicInfo.xml, nombre de pages) : son format réel, lu dans le contenu
    (real_kind, sinon _real_archive_kind), jamais celui de l'extension — un
    ZIP nommé .cbr serait sinon catalogué sans titre ni nombre de pages.
    CBZ (EPUB compris), CBT, et CBR si rarfile est présent ; None pour les
    autres (_READ_KINDS : jamais de CB7)."""
    if real_kind is _DETECT:
        real_kind = _real_archive_kind(filepath)
    kind = _READ_KINDS.get(real_kind)
    if kind == "CBR" and not rarfile:
        return None
    return kind


def _check_comicinfo_size(size):
    """Lève ValueError si la taille annoncée du ComicInfo.xml dépasse
    MAX_MEMBER_SIZE (archive_names, la limite de tous les lecteurs
    d'archives). L'appelant (_read_comicinfo_from_archive) catalogue alors le
    comic sans métadonnées."""
    if size is not None and size > MAX_MEMBER_SIZE:
        raise ValueError(f"ComicInfo.xml: {size} > {MAX_MEMBER_SIZE}")


def _has_comicinfo_in_archive(filepath, kind=_DETECT):
    """Retourne True si l'archive contient un ComicInfo.xml (_comicinfo_lookup)."""
    try:
        return bool(_comicinfo_lookup(filepath, read=False, kind=kind))
    except Exception:
        pass  # repli : archive illisible comptée sans ComicInfo.xml
    return False


def _read_comicinfo_from_archive(filepath, kind=_DETECT):
    """Lit et retourne le contenu bytes de ComicInfo.xml (_comicinfo_lookup), ou None."""
    try:
        return _comicinfo_lookup(filepath, read=True, kind=kind)
    except Exception:
        pass  # repli : aucune métadonnée cataloguée (None)
    return None


def _count_pages(filepath, pdf_probe=None, kind=_DETECT):
    """Retourne le nombre de pages (images dans archive, pages PDF, etc.) ou None.
    Un PDF n'est lu que par pdf_probe (pdf_probe.PdfProbe, process séparé) :
    sans lui, None. kind : format de lecture d'une archive déjà déterminé
    (_scanned_archive_kind), sinon déterminé ici."""
    ext = _ext(filepath)
    try:
        if kind is _DETECT:
            kind = _scanned_archive_kind(filepath)
        if kind is not None:
            # Images comptées comme dans la mosaïque : lecteur commun
            # (fichiers seuls, liens TAR écartés), liste IMAGE_EXTS
            from modules.qt.archive_members import open_archive
            with open_archive(filepath, kind) as archive:
                return len(archive.images())
        elif ext == '.pdf':
            return pdf_probe.page_count(filepath) if pdf_probe else None
        elif ext in _DJVU_EXTS:
            # Nombre de pages lu dans le document, aucune page rendue ; un
            # document refusé (ArchiveRefusedError) reste sans nombre
            from modules.qt.djvu_book import DjvuBook
            with DjvuBook(filepath) as book:
                return len(book.pages)
        elif ext in ('.tiff', '.tif'):
            from PIL import Image
            with Image.open(filepath) as img:
                try:
                    n = 0
                    while True:
                        n += 1
                        img.seek(n)
                except EOFError:
                    return n
        elif ext in IMAGE_EXTS:
            return 1
    except Exception:
        pass  # repli : nombre de pages inconnu (None)
    return None


def _file_mtime_iso(filepath):
    try:
        t = os.path.getmtime(filepath)
        return datetime.datetime.fromtimestamp(t).isoformat(timespec='seconds')
    except Exception:
        return None


def _backup(db_path):
    """Renomme db_path → db_path.old (écrase l'ancienne sauvegarde)."""
    old = db_path + '.old'
    if os.path.exists(db_path):
        shutil.copy2(db_path, old)


# ── LibraryDB ─────────────────────────────────────────────────────────────────

class LibraryDB:
    """
    Interface haut niveau vers une base de données bibliothèque MosaicView.

    Usage :
        db = LibraryDB.create('/chemin/base.mvdb', '/répertoire/maître')
        db = LibraryDB.open('/chemin/base.mvdb')
        stats = db.scan(progress_callback=lambda msg: ...)
        db.set_read([id1, id2], True)
        rows = db.search([{'field': 'series', 'op': 'contains', 'value': 'Aaaa'}])
        db.close()
    """

    def __init__(self, db_path: str):
        self._db_path = db_path
        self._conn: sqlite3.Connection | None = None
        # Process de lecture des PDF (nombre de pages), lancé au premier PDF
        self._pdf_probe = None

    # ── Cycle de vie ──────────────────────────────────────────────────────────

    @classmethod
    def create(cls, db_path: str, master_dir: str) -> 'LibraryDB':
        """Crée une nouvelle DB à db_path avec master_dir comme répertoire maître."""
        if os.path.exists(db_path):
            _backup(db_path)
            os.remove(db_path)
        db = cls(db_path)
        db._connect()
        db._init_schema()
        db._conn.execute(
            "INSERT OR REPLACE INTO directories (path, is_master) VALUES (?, 1)",
            (os.path.normpath(master_dir),)
        )
        db._conn.commit()
        return db

    @classmethod
    def open(cls, db_path: str) -> 'LibraryDB':
        """Ouvre une DB existante."""
        db = cls(db_path)
        db._connect()
        db._init_schema()
        return db

    def close(self):
        if self._pdf_probe is not None:
            self._pdf_probe.shutdown()
            self._pdf_probe = None
        if self._conn:
            self._conn.close()
            self._conn = None

    def reopen(self):
        """Ferme et rouvre la connexion pour voir les données écrites par d'autres connexions."""
        self.close()
        self._connect()

    @property
    def db_path(self):
        return self._db_path

    @property
    def name(self):
        return os.path.splitext(os.path.basename(self._db_path))[0]

    # ── Schéma ────────────────────────────────────────────────────────────────

    def _connect(self):
        self._conn = sqlite3.connect(self._db_path)
        self._conn.row_factory = sqlite3.Row

    def _init_schema(self):
        self._conn.execute(_CREATE_COMICS)
        self._conn.execute(_CREATE_DIRECTORIES)
        self._conn.execute(_CREATE_META)
        self._conn.commit()

    # ── Répertoires ───────────────────────────────────────────────────────────

    def get_master_dir(self) -> str | None:
        row = self._conn.execute(
            "SELECT path FROM directories WHERE is_master=1 LIMIT 1"
        ).fetchone()
        return row['path'] if row else None

    def set_master_dir(self, new_path: str):
        _backup(self._db_path)
        self._conn.execute(
            "UPDATE directories SET path=? WHERE is_master=1", (os.path.normpath(new_path),)
        )
        self._conn.commit()

    def get_additional_dirs(self) -> list[str]:
        rows = self._conn.execute(
            "SELECT path FROM directories WHERE is_master=0"
        ).fetchall()
        return [r['path'] for r in rows]

    def add_directory(self, path: str):
        _backup(self._db_path)
        self._conn.execute(
            "INSERT OR IGNORE INTO directories (path, is_master) VALUES (?, 0)",
            (os.path.normpath(path),)
        )
        self._conn.commit()

    def get_all_dirs(self) -> list[str]:
        rows = self._conn.execute(
            "SELECT path FROM directories ORDER BY is_master DESC"
        ).fetchall()
        return [r['path'] for r in rows]

    # ── Renommage DB ──────────────────────────────────────────────────────────

    def rename(self, new_name: str) -> str:
        """Renomme le fichier .db (même répertoire). Retourne le nouveau chemin."""
        dir_ = os.path.dirname(self._db_path)
        new_path = os.path.join(dir_, new_name + '.mvdb')
        self.close()
        _backup(self._db_path)
        os.rename(self._db_path, new_path)
        self._db_path = new_path
        self._connect()
        return new_path

    # ── Scan ──────────────────────────────────────────────────────────────────

    def scan(self, progress_callback=None, stop_event=None) -> dict:
        """
        Scan incrémental de tous les répertoires.

        progress_callback(msg: str) : appelé pour chaque événement.
        stop_event : threading.Event — si set(), le scan s'arrête proprement.

        Retourne {'new': int, 'updated': int, 'deleted': int}, les chemins
        concernés, et 'misnamed' : (chemin, format réel) des archives mal
        nommées parmi les fichiers indexés.

        Les écritures sont validées au fil du scan (_commit_if_due), pas une
        seule fois à la fin : le scan tourne dans un thread avec sa propre
        connexion, et tant qu'une transaction d'écriture reste ouverte, toute
        écriture de la fenêtre (marquer comme lu, réindexation après un
        enregistrement, édition de ComicInfo.xml) attend le délai de SQLite
        (5 s, thread de l'interface figé) puis échoue (« database is locked »).
        """
        dirs = self.get_all_dirs()
        master = self.get_master_dir()
        last_commit = [time.monotonic()]

        def _commit_if_due():
            if time.monotonic() - last_commit[0] >= _SCAN_COMMIT_INTERVAL:
                self._conn.commit()
                last_commit[0] = time.monotonic()

        # Collecte tous les fichiers sur disque
        disk_files: dict[str, str] = {}  # relative_path → absolute_path
        for d in dirs:
            if not os.path.isdir(d):
                continue
            for root, _, files in walk_without_links(d):
                for fname in files:
                    if _ext(fname) not in _ALL_EXTS:
                        continue
                    abs_path = os.path.join(root, fname)
                    if master:
                        try:
                            rel = os.path.relpath(abs_path, master)
                        except ValueError:
                            rel = abs_path
                    else:
                        rel = abs_path
                    rel = rel.replace('\\', '/')
                    disk_files[rel] = abs_path

        # Fichiers connus en DB
        db_files: dict[str, sqlite3.Row] = {}
        for row in self._conn.execute(
            "SELECT id, relative_path, file_modified_at FROM comics"
        ).fetchall():
            db_files[row['relative_path']] = row

        # misnamed : (chemin, format réel) des archives mal nommées parmi les
        # fichiers indexés par ce scan (nouveaux et modifiés), proposées au
        # renommage à la fin du scan ; un fichier déjà indexé n'est pas relu
        stats = {'new': 0, 'updated': 0, 'deleted': 0,
                 'new_paths': [], 'updated_paths': [], 'deleted_ids': [],
                 'misnamed': []}
        now = _now_iso()
        total = len(disk_files) + len(db_files)
        done = 0

        # Nouveaux et modifiés
        for rel, abs_path in disk_files.items():
            if stop_event and stop_event.is_set():
                break
            mtime = _file_mtime_iso(abs_path)
            fname = os.path.basename(abs_path)
            done += 1
            pct = int(done * 100 / total) if total > 0 else 100

            if rel not in db_files:
                if progress_callback:
                    progress_callback(('new', fname, pct))
                misnamed = self._index_file(rel, abs_path, mtime, now)
                if misnamed:
                    stats['misnamed'].append((abs_path, misnamed))
                stats['new'] += 1
                stats['new_paths'].append(abs_path)
                _commit_if_due()
            else:
                db_row = db_files[rel]
                db_mtime = db_row['file_modified_at']
                if mtime and db_mtime and mtime > db_mtime:
                    if progress_callback:
                        progress_callback(('updated', fname, pct))
                    misnamed = self._index_file(rel, abs_path, mtime, now,
                                                existing_id=db_row['id'])
                    if misnamed:
                        stats['misnamed'].append((abs_path, misnamed))
                    stats['updated'] += 1
                    stats['updated_paths'].append(abs_path)
                    _commit_if_due()

        # Suppressions
        for rel, row in db_files.items():
            if stop_event and stop_event.is_set():
                break
            if rel not in disk_files:
                fname = os.path.basename(rel)
                done += 1
                pct = int(done * 100 / total) if total > 0 else 100
                if progress_callback:
                    progress_callback(('deleted', fname, pct))
                stats['deleted_ids'].append(row['id'])
                self._conn.execute("DELETE FROM comics WHERE id=?", (row['id'],))
                stats['deleted'] += 1
                _commit_if_due()

        self._conn.commit()
        return stats

    def _index_file(self, rel_path, abs_path, mtime, now, existing_id=None):
        """Insère ou met à jour un enregistrement comics. Une archive est lue
        dans son format réel, détecté une fois (_real_archive_kind). Rend ce
        format si l'extension en annonce un autre (archive mal nommée,
        _misnamed_kind), None sinon."""
        fname = os.path.basename(abs_path)
        ext = _ext(abs_path)
        try:
            size = os.path.getsize(abs_path)
        except Exception:
            size = None

        can = ext in _ARCHIVE_EXTS
        has = False
        meta = {}
        page_count = None
        real_kind = _real_archive_kind(abs_path)
        read_kind = _scanned_archive_kind(abs_path, real_kind)

        if can:
            has = _has_comicinfo_in_archive(abs_path, read_kind)
            if has:
                xml_bytes = _read_comicinfo_from_archive(abs_path, read_kind)
                if xml_bytes:
                    from modules.qt.comic_info import parse_comic_info_xml
                    parsed = parse_comic_info_xml(xml_bytes)
                    if parsed:
                        meta = parsed

        # Toujours compter les vraies pages dans l'archive (plus fiable que PageCount XML)
        pdf_probe = None
        if ext == '.pdf':
            if self._pdf_probe is None:
                from modules.qt.pdf_probe import PdfProbe
                self._pdf_probe = PdfProbe()
            pdf_probe = self._pdf_probe
        page_count = _count_pages(abs_path, pdf_probe, read_kind)

        # Préserver is_read si mise à jour
        is_read = 0
        if existing_id is not None:
            row = self._conn.execute(
                "SELECT is_read FROM comics WHERE id=?", (existing_id,)
            ).fetchone()
            if row:
                is_read = row['is_read']

        fields = {
            'relative_path':    rel_path,
            'filename':         fname,
            'file_extension':   ext,
            'file_size':        size,
            'file_modified_at': mtime,
            'indexed_at':       now,
            'has_comicinfo':    int(has),
            'can_have_comicinfo': int(can),
            'is_read':          is_read,
            'page_count':       page_count,
        }
        for f in _COMICINFO_FIELDS:
            v = meta.get(f, '')
            fields[f] = v if v else None
        fields['page_count'] = page_count

        cols = ', '.join(fields.keys())
        placeholders = ', '.join(['?'] * len(fields))
        vals = list(fields.values())

        if existing_id is not None:
            sets = ', '.join(f"{k}=?" for k in fields if k != 'relative_path')
            set_vals = [fields[k] for k in fields if k != 'relative_path']
            self._conn.execute(
                f"UPDATE comics SET {sets} WHERE id=?",
                set_vals + [existing_id]
            )
        else:
            self._conn.execute(
                f"INSERT OR REPLACE INTO comics ({cols}) VALUES ({placeholders})",
                vals
            )
        return _misnamed_kind(abs_path, real_kind)

    def _is_in_library_dirs(self, abs_path: str) -> bool:
        """Vrai si abs_path est un fichier de type indexé situé dans l'un des
        répertoires de la base (maître ou additionnels) — ceux que scan()
        parcourt."""
        if _ext(abs_path) not in _ALL_EXTS:
            return False
        path = os.path.normcase(os.path.abspath(abs_path))
        for d in self.get_all_dirs():
            root = os.path.normcase(os.path.abspath(d))
            try:
                if os.path.commonpath([path, root]) == root:
                    return True
            except ValueError:
                continue
        return False

    def reindex_files(self, abs_paths: list[str], stop_event=None):
        """Réindexe uniquement les fichiers donnés (après modification des métadonnées).
        Un fichier hors des répertoires de la base est ignoré : un fichier
        enregistré ailleurs (Enregistrer sous, autre base ouverte entre-temps)
        n'y est jamais ajouté. stop_event (threading.Event), testé avant
        chaque fichier, arrête la réindexation (fichiers déjà faits gardés)."""
        master = self.get_master_dir()
        now = _now_iso()
        for abs_path in abs_paths:
            if stop_event is not None and stop_event.is_set():
                break
            if not os.path.isfile(abs_path):
                continue
            if not self._is_in_library_dirs(abs_path):
                continue
            if master:
                try:
                    rel = os.path.relpath(abs_path, master)
                except ValueError:
                    rel = abs_path
            else:
                rel = abs_path
            rel = rel.replace('\\', '/')
            mtime = _file_mtime_iso(abs_path)
            row = self._conn.execute(
                "SELECT id FROM comics WHERE relative_path=?", (rel,)
            ).fetchone()
            existing_id = row['id'] if row else None
            self._index_file(rel, abs_path, mtime, now, existing_id=existing_id)
        self._conn.commit()

    def find_misnamed(self, progress_callback=None, stop_event=None, cancel_event=None) -> list:
        """Archives mal nommées de toute la base (bouton « Vérifier les
        extensions ») : (chemin, format réel) de chaque fichier de type
        archive (_ARCHIVE_EXTS) dont l'extension annonce un autre format,
        quelques octets lus par fichier. Un rescan ne relit que les fichiers
        nouveaux ou modifiés : c'est le seul moyen de corriger une base créée
        avant cette détection.

        Chaque fichier trouvé est aussitôt réindexé dans son format réel
        (reindex_files) : sa ligne a ses vraies informations, qu'il soit
        renommé ensuite ou non. Fichier absent du disque : ignoré (le
        prochain scan retirera sa ligne).

        progress_callback((faits, total)) après chaque fichier. stop_event et
        cancel_event (threading.Event), testés avant chaque fichier, arrêtent
        la recherche : la liste rendue est celle des fichiers déjà vérifiés.
        - cancel_event (bouton Annuler) : les fichiers déjà trouvés sont
          quand même relus, puis proposés au renommage ;
        - stop_event (base fermée ou remplacée, application fermée) : aucune
          relecture, et une relecture en cours s'arrête entre deux fichiers
          (reindex_files) — l'arrêt doit être rapide (l'application ferme de
          force un travail qui dure, et la suppression d'une base l'attend).
          Le prochain rescan ou la prochaine vérification relira ces fichiers."""
        def _stopped():
            return stop_event is not None and stop_event.is_set()

        exts = sorted(_ARCHIVE_EXTS)
        ids = [row['id'] for row in self._conn.execute(
            f"SELECT id FROM comics WHERE file_extension IN ({', '.join('?' * len(exts))})",
            exts).fetchall()]
        found = []
        for done, comic_id in enumerate(ids, 1):
            if _stopped() or (cancel_event is not None and cancel_event.is_set()):
                break
            path = self.get_absolute_path(comic_id)
            if path and os.path.isfile(path):
                real_kind = _misnamed_kind(path, _real_archive_kind(path))
                if real_kind:
                    found.append((path, real_kind))
            if progress_callback:
                progress_callback((done, len(ids)))
        if found and not _stopped():
            self.reindex_files([path for path, _kind in found], stop_event=stop_event)
        return found

    def _relative_path(self, abs_path: str) -> str:
        """Chemin d'un fichier tel que la base le range (relative_path) :
        relatif au répertoire maître, absolu sur un autre lecteur, en « / »."""
        master = self.get_master_dir()
        try:
            rel = os.path.relpath(abs_path, master) if master else abs_path
        except ValueError:
            rel = abs_path
        return rel.replace('\\', '/')

    def rename_file(self, old_abs_path: str, new_abs_path: str) -> bool:
        """La ligne du fichier `old_abs_path`, renommé sur le disque en
        `new_abs_path` (extension corrigée), désigne désormais ce nouveau nom :
        même ligne, donc marque « Lu » et métadonnées gardées — un scan la
        supprimerait sinon pour en créer une neuve. Une ligne restée sous le
        nouveau nom (fichier disparu, jamais rescanné) est retirée : le nom
        était libre sur le disque. False si l'ancien nom n'est pas dans la
        base."""
        old_rel = self._relative_path(old_abs_path)
        new_rel = self._relative_path(new_abs_path)
        row = self._conn.execute(
            "SELECT id FROM comics WHERE relative_path=?", (old_rel,)
        ).fetchone()
        if row is None:
            return False
        _backup(self._db_path)
        self._conn.execute("DELETE FROM comics WHERE relative_path=? AND id<>?",
                           (new_rel, row['id']))
        self._conn.execute(
            "UPDATE comics SET relative_path=?, filename=?, file_extension=? WHERE id=?",
            (new_rel, os.path.basename(new_abs_path), _ext(new_abs_path), row['id'])
        )
        self._conn.commit()
        return True

    def remove_by_id(self, comic_id: int):
        """Supprime une ligne de la bibliothèque (fichier disparu du disque,
        ex. remplacé par une conversion). N'affecte pas le fichier réel."""
        self._conn.execute("DELETE FROM comics WHERE id=?", (comic_id,))
        self._conn.commit()

    # ── is_read ───────────────────────────────────────────────────────────────

    def set_read(self, ids: list[int], is_read: bool):
        """Marque les comics (par id) comme lus ou non lus."""
        _backup(self._db_path)
        val = 1 if is_read else 0
        self._conn.executemany(
            "UPDATE comics SET is_read=? WHERE id=?",
            [(val, i) for i in ids]
        )
        self._conn.commit()

    # ── Recherche ─────────────────────────────────────────────────────────────

    # Colonnes autorisées pour la recherche (whitelist anti-injection)
    _SEARCHABLE = {
        'is_read', 'series', 'volume', 'number', 'writer', 'penciller',
        'inker', 'publisher', 'characters', 'teams', 'year', 'month', 'day',
        'page_count', 'file_size', 'filename', 'file_extension', 'title',
        'colorist', 'letterer', 'cover_artist', 'editor', 'imprint', 'genre',
        'language_iso', 'age_rating', 'black_and_white', 'manga', 'locations',
        'story_arc', 'summary', 'web', 'has_comicinfo', 'can_have_comicinfo',
        'relative_path', 'file_modified_at', 'indexed_at',
        'format', 'notes', 'story_arc_number', 'series_group', 'count',
        'alternate_series', 'alternate_number', 'alternate_count',
        'series_complete', 'translator', 'tags', 'scan_information',
        'community_rating', 'review', 'gtin',
    }

    # Champs stockés TEXT mais comparés numériquement → CAST(col AS INTEGER)
    _INT_CAST_FIELDS = {'number', 'volume', 'year', 'month', 'day', 'page_count', 'file_size',
                        'story_arc_number', 'count', 'alternate_number', 'alternate_count'}

    # Champs booléens stockés en TEXT ComicInfo ("Yes"/"No"/"Unknown"/"") plutôt
    # qu'en INTEGER 0/1 — 'true'/'false' doivent comparer à ces littéraux, pas à 1/0.
    _YESNO_TEXT_FIELDS = {'black_and_white', 'manga', 'series_complete'}

    _OP_MAP = {
        'contains':     ("LIKE ?",            lambda v: f"%{v}%"),
        'not_contains': ("NOT LIKE ?",        lambda v: f"%{v}%"),
        'is':           ("= ?",               lambda v: v),
        'empty':        ("IS NULL OR {col} = ''", None),
        'not_empty':    ("IS NOT NULL AND {col} != ''", None),
        'eq':           ("= ?",               lambda v: v),
        'neq':          ("!= ?",              lambda v: v),
        'gt':           ("> ?",               lambda v: v),
        'lt':           ("< ?",               lambda v: v),
        'gte':          (">= ?",              lambda v: v),
        'lte':          ("<= ?",              lambda v: v),
        'between':      ("BETWEEN ? AND ?",   None),
        'true':         ("= ?",               None),
        'false':        ("= ?",               None),
        'before':       ("< ?",               lambda v: _date_bound_before(v)),
        'after':        (">= ?",              lambda v: _date_bound_after(v)),
    }

    # Clauses SQL pour le champ virtuel 'comicvine_format' (non stocké, calculé
    # depuis la colonne 'web' avec les mêmes formats reconnus que
    # comicvine_url_dialog_qt.py::_parse_comicvine_url). Le domaine seul
    # caractérise le format : comicvine.com = ancien (quel que soit le préfixe
    # numérique 37-/4000-/4050- qui suit), comicvine.gamespot.com = nouveau.
    _COMICVINE_FORMAT_CLAUSES = {
        'cv_old':  "(web LIKE '%comicvine.com/%')",
        'cv_new':  "(web LIKE '%comicvine.gamespot.com/%')",
        'cv_none': "(web IS NULL OR ("
                   "web NOT LIKE '%comicvine.com/%'"
                   " AND web NOT LIKE '%comicvine.gamespot.com/%'"
                   "))",
    }

    @staticmethod
    def _in_clause(exts):
        return "file_extension IN (" + ",".join(f"'{e}'" for e in sorted(exts)) + ")"

    # Clauses SQL pour le champ virtuel 'media_type' (non stocké, calculé
    # depuis 'file_extension'). Les catégories sont disjointes (cf. sets
    # _MEDIA_TYPE_* définis en haut du module) ; 'mt_other' est le complément.
    _MEDIA_TYPE_CLAUSES = {
        'mt_comics': _in_clause.__func__(_MEDIA_TYPE_COMICS),
        'mt_ebooks': _in_clause.__func__(_MEDIA_TYPE_EBOOKS),
        'mt_pdf':    _in_clause.__func__(_MEDIA_TYPE_PDF),
        'mt_images': _in_clause.__func__(_MEDIA_TYPE_IMAGES),
        'mt_video':  _in_clause.__func__(_MEDIA_TYPE_VIDEO),
        'mt_audio':  _in_clause.__func__(_MEDIA_TYPE_AUDIO),
        'mt_other':  "file_extension NOT IN (" + ",".join(
            f"'{e}'" for e in sorted(_MEDIA_TYPE_COMICS | _MEDIA_TYPE_EBOOKS
                                      | _MEDIA_TYPE_PDF | _MEDIA_TYPE_IMAGES
                                      | _MEDIA_TYPE_VIDEO | _MEDIA_TYPE_AUDIO)
        ) + ")",
    }

    def search(self, criteria: list[dict], order_by: str = 'series',
               order_asc: bool = True,
               progress_callback=None) -> list[sqlite3.Row]:
        """
        criteria : liste de dict {field, op, value, link}
            field  : nom de colonne (whitelist)
            op     : clé dans _OP_MAP
            value  : valeur(s) — pour 'between', tuple (v1, v2)
            link   : 'and' | 'or' (ignoré pour le 1er critère)

        Retourne tous les enregistrements si criteria est vide.
        progress_callback(percent: int) : appelé pendant fetchmany si fourni.
        """
        # Regrouper les critères par champ (ordre d'apparition conservé)
        # Chaque groupe = liste de (clause_sql, params_list, link_within_group)
        # Les groupes sont reliés entre eux par AND.
        # À l'intérieur d'un groupe, les clauses sont reliées par leur link (ET/OU).
        from collections import OrderedDict
        groups: OrderedDict[str, list] = OrderedDict()
        group_params: dict[str, list] = {}

        for crit in criteria:
            field = crit.get('field', '')
            op    = crit.get('op', 'contains')
            value = crit.get('value', '')
            # Whitelist stricte : link est inséré tel quel dans le SQL
            link  = 'OR' if crit.get('link', 'and').upper() == 'OR' else 'AND'

            if field == 'comicvine_format':
                clause = self._COMICVINE_FORMAT_CLAUSES.get(op)
                if clause is None:
                    continue
                if field not in groups:
                    groups[field] = []
                    group_params[field] = []
                groups[field].append((clause, [], link))
                continue

            if field == 'media_type':
                clause = self._MEDIA_TYPE_CLAUSES.get(op)
                if clause is None:
                    continue
                if field not in groups:
                    groups[field] = []
                    group_params[field] = []
                groups[field].append((clause, [], link))
                continue

            if field not in self._SEARCHABLE:
                continue
            if op not in self._OP_MAP:
                continue

            op_sql, transform = self._OP_MAP[op]
            p: list = []

            # Champs numériques stockés en TEXT : comparer via CAST pour éviter l'ordre lexicographique
            col_expr = f"CAST({field} AS INTEGER)" if field in self._INT_CAST_FIELDS else field

            if '{col}' in op_sql:
                clause = f"{field} {op_sql.format(col=field)}"
            elif transform is None and op == 'between':
                v1, v2 = (value if isinstance(value, (list, tuple)) and len(value) == 2
                          else (value, value))
                try:
                    v1, v2 = int(v1), int(v2)
                except (ValueError, TypeError):
                    pass
                clause = f"{col_expr} BETWEEN ? AND ?"
                p = [v1, v2]
            elif transform is None and op in ('true', 'false'):
                is_yesno = field in self._YESNO_TEXT_FIELDS
                if op == 'true':
                    p = ['Yes'] if is_yesno else [1]
                else:
                    p = ['No'] if is_yesno else [0]
                clause = f"{col_expr} {op_sql}"
            elif transform is None:
                clause = f"{col_expr} {op_sql}"
            else:
                clause = f"{col_expr} {op_sql}"
                if field in self._INT_CAST_FIELDS:
                    try:
                        p = [int(transform(value))]
                    except (ValueError, TypeError):
                        p = [transform(value)]
                else:
                    p = [transform(value)]

            if field not in groups:
                groups[field] = []
                group_params[field] = []
            groups[field].append((clause, p, link))
            group_params[field].extend(p)

        # Construire le WHERE : chaque groupe entre parenthèses, groupes reliés par AND
        params = []
        group_sqls = []
        for field, entries in groups.items():
            parts = []
            for j, (clause, p, link) in enumerate(entries):
                params.extend(p)
                if j == 0:
                    parts.append(clause)
                else:
                    parts.append(f"{link} {clause}")
            group_sqls.append(f"({' '.join(parts)})")

        where_sql = ' AND '.join(group_sqls)
        if where_sql:
            where_sql = 'WHERE ' + where_sql

        order_field = order_by if order_by in self._SEARCHABLE else 'series'
        order_col = f"CAST({order_field} AS INTEGER)" if order_field in self._INT_CAST_FIELDS else order_field
        direction = 'ASC' if order_asc else 'DESC'

        # NULL en dernier quelle que soit la direction
        null_order = 'NULLS LAST' if order_asc else 'NULLS FIRST'
        sql = f"SELECT * FROM comics {where_sql} ORDER BY {order_col} {direction} {null_order}"

        if progress_callback is None:
            return self._conn.execute(sql, params).fetchall()

        total = self._conn.execute(
            f"SELECT COUNT(*) FROM comics {where_sql}", params
        ).fetchone()[0]

        cursor = self._conn.execute(sql, params)
        rows = []
        chunk = 500
        while True:
            batch = cursor.fetchmany(chunk)
            if not batch:
                break
            rows.extend(batch)
            if total > 0:
                progress_callback(int(len(rows) * 100 / total))
        return rows

    def search_cursor(self, criteria: list[dict], order_by: str = 'series',
                      order_asc: bool = True):
        """Comme search() mais retourne (total, cursor) sans tout charger en mémoire."""
        # Réutilise la même logique de construction SQL que search()
        from collections import OrderedDict
        groups: OrderedDict[str, list] = OrderedDict()
        group_params: dict[str, list] = {}
        for crit in criteria:
            field = crit.get('field', '')
            op    = crit.get('op', 'contains')
            value = crit.get('value', '')
            # Whitelist stricte : link est inséré tel quel dans le SQL
            link  = 'OR' if crit.get('link', 'and').upper() == 'OR' else 'AND'
            if field not in self._SEARCHABLE or op not in self._OP_MAP:
                continue
            op_sql, transform = self._OP_MAP[op]
            p: list = []
            col_expr = f"CAST({field} AS INTEGER)" if field in self._INT_CAST_FIELDS else field
            if '{col}' in op_sql:
                clause = f"{field} {op_sql.format(col=field)}"
            elif transform is None and op == 'between':
                v1, v2 = (value if isinstance(value, (list, tuple)) and len(value) == 2 else (value, value))
                try: v1, v2 = int(v1), int(v2)
                except (ValueError, TypeError): pass
                clause = f"{col_expr} BETWEEN ? AND ?"
                p = [v1, v2]
            elif transform is None and op in ('true', 'false'):
                is_yesno = field in self._YESNO_TEXT_FIELDS
                if op == 'true':
                    p = ['Yes'] if is_yesno else [1]
                else:
                    p = ['No'] if is_yesno else [0]
                clause = f"{col_expr} {op_sql}"
            elif transform is None:
                clause = f"{col_expr} {op_sql}"
            else:
                clause = f"{col_expr} {op_sql}"
                if field in self._INT_CAST_FIELDS:
                    try:
                        p = [int(transform(value))]
                    except (ValueError, TypeError):
                        p = [transform(value)]
                else:
                    p = [transform(value)]
            if field not in groups:
                groups[field] = []
                group_params[field] = []
            groups[field].append((clause, p, link))
            group_params[field].extend(p)
        params = []
        group_sqls = []
        for field, entries in groups.items():
            parts = []
            for j, (clause, p, link) in enumerate(entries):
                params.extend(p)
                parts.append(clause if j == 0 else f"{link} {clause}")
            group_sqls.append(f"({' '.join(parts)})")
        where_sql = ('WHERE ' + ' AND '.join(group_sqls)) if group_sqls else ''
        order_field = order_by if order_by in self._SEARCHABLE else 'series'
        order_col = f"CAST({order_field} AS INTEGER)" if order_field in self._INT_CAST_FIELDS else order_field
        direction = 'ASC' if order_asc else 'DESC'
        null_order = 'NULLS LAST' if order_asc else 'NULLS FIRST'
        sql = f"SELECT * FROM comics {where_sql} ORDER BY {order_col} {direction} {null_order}"
        total = self._conn.execute(
            f"SELECT COUNT(*) FROM comics {where_sql}", params
        ).fetchone()[0]
        cursor = self._conn.execute(sql, params)
        return total, cursor

    # ── Configuration colonnes ────────────────────────────────────────────────

    def get_columns_config(self) -> list[str] | None:
        """Retourne la liste ordonnée des colonnes visibles, ou None si absent."""
        row = self._conn.execute(
            "SELECT value FROM meta WHERE key='columns_config'"
        ).fetchone()
        if row:
            import json
            try:
                return json.loads(row['value'])
            except Exception:
                return None
        return None

    def set_columns_config(self, fields: list[str]):
        """Sauvegarde la liste ordonnée des colonnes visibles."""
        import json
        self._conn.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES ('columns_config', ?)",
            (json.dumps(fields),)
        )
        self._conn.commit()

    # ── Accès direct ──────────────────────────────────────────────────────────

    def get_by_id(self, comic_id: int) -> sqlite3.Row | None:
        return self._conn.execute(
            "SELECT * FROM comics WHERE id=?", (comic_id,)
        ).fetchone()

    def get_by_filepath(self, abs_path: str) -> 'sqlite3.Row | None':
        """Retourne la row d'un comic par son chemin absolu."""
        master = self.get_master_dir()
        try:
            rel = os.path.relpath(abs_path, master) if master else abs_path
        except ValueError:
            rel = abs_path
        rel = rel.replace('\\', '/')
        return self._conn.execute(
            "SELECT * FROM comics WHERE relative_path=?", (rel,)
        ).fetchone()

    def get_absolute_path(self, comic_id: int) -> str | None:
        """Reconstitue le chemin absolu depuis relative_path + master_dir."""
        row = self.get_by_id(comic_id)
        if not row:
            return None
        master = self.get_master_dir()
        rel = row['relative_path']
        if master:
            safe = safe_join(master, rel)
            if safe is not None:
                return safe
            # Fichier d'un répertoire additionnel : chemin relatif au maître
            # en ../…, ou absolu s'il est sur un autre lecteur. Accepté
            # seulement s'il est bien dans l'un des répertoires de la base :
            # une ligne désignant un fichier quelconque du disque (base
            # abîmée ou reçue d'un tiers) le livrerait à la conversion, qui
            # supprime la source, ou à l'ouverture par l'application par défaut.
            path = os.path.normpath(os.path.join(master, rel))
            return path if self._is_in_library_dirs(path) else None
        return rel

    def count(self) -> int:
        row = self._conn.execute("SELECT COUNT(*) FROM comics").fetchone()
        return row[0] if row else 0
