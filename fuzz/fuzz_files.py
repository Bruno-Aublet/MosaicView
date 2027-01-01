"""Campagne de fuzzing des fichiers abîmés ou piégés : images, archives
CBZ/EPUB, CBT, CB7, CBR, livres MOBI/AZW3, documents DjVu, ComicInfo.xml et
PDF passés par les vrais lecteurs de MosaicView.

Lancement, depuis la racine du projet :
    python fuzz/fuzz_files.py [--secondes N] [--graine G] [--cibles images,zip,tar,7z,rar,mobi,djvu,xml,pdf,chaine]

Sans --graine, la graine est tirée au hasard : chaque lancement essaie des
fichiers différents. Elle est affichée au départ ; --graine la rejoue (même
suite d'entrées, numérotées). --secondes : durée par cible (60 par défaut).

Chaque cible tourne dans un process de travail séparé, sous une limite de
mémoire Windows qui porte sur le total du process et des 7z.exe, UnRAR.exe et
process PDF qu'il lance, réunis : 1 Go au-dessus de leur départ (mesuré une
fois le process prêt et, pour la cible pdf, ses process PDF démarrés). Une
entrée qui bloque plus de 20 s, plante le process (erreur native) ou fait
monter cet ensemble de plus de 600 Mo au-dessus du départ est signalée, son
fichier gardé, et la campagne reprend à l'entrée suivante. Tout se fait dans un dossier temporaire neuf, supprimé à
la fin (APPDATA y est redirigé ; celui d'une campagne tuée est supprimé au
lancement suivant s'il a plus de deux heures) ; aucun fichier de
l'utilisateur n'est lu ni écrit.

Résultats : une campagne sans constat ne laisse aucun fichier. Avec des
constats, le rapport (rapport.json) et les entrées en cause sont déplacés
dans fuzz/resultats/fichiers/ (hors du dépôt Git), et le terminal n'en
affiche que le nombre. Chaque campagne vide d'abord ce dossier : il ne
contient jamais que la dernière.

Pas de Qt : entries.py et image_ops.py sont importés avec un utils.py de
remplacement (fonctions sans Qt extraites par AST), les lecteurs d'archive_members.py et
create_page_entry d'archive_loader.py sont extraits par tests/ast_loader. Mêmes réglages de Pillow qu'au démarrage de
MosaicView.py (limite de pixels, formats restreints).

Contrôles, entrée par entrée, comme le fait le chargeur (LoadWorker) :
- images : create_entry ne lève jamais ; une page acceptée s'affiche
  (ensure_image_loaded), se réenregistre (save_image_to_bytes) et se
  convertit, par qualité (convert_image_data) et par poids maximum
  (convert_page_to_target), en une image lisible ;
- archives : detect_archive_type ne lève jamais ; liste des noms puis
  lecture de chaque page par le lecteur du format (create_page_entry) ; une
  page lue n'a jamais plus d'octets que sa taille annoncée, ni plus que
  MAX_MEMBER_SIZE ; aucun 7z.exe ni UnRAR.exe ne reste en vie après la
  lecture ; un livre MOBI/AZW3 (tests/mobi_builder, enregistrement 0 et
  table des enregistrements visés) : mobi_extension ne lève jamais ; un
  document DjVu (tests/djvu_builder, blocs INFO, DIRM et tailles visés) : la
  couverture de la Bibliothèque (DjvuBook.cover) ne lève qu'une erreur
  attendue et tient dans la taille demandée ;
- « Réduire le poids des pages des BD » (cible zip, trois CBZ sur dix) :
  compress_cbz_pages refuse l'archive en la laissant intacte, ou la réécrit
  avec tous ses fichiers, lisibles, sauf ses fichiers système ;
- « Redimensionner les pages des BD » (mêmes proportions) : de même
  pour resize_cbz_pages, qui ne touche pas non plus à une BD en attente de
  réponses, et ne propose jamais un choix qui agrandirait une page ;
- « Supprimer les tags dans toutes les BD d'un dossier » (mêmes proportions) : remove_tags laisse l'archive
  intacte, la réécrit sans les seules copies du tag et ses fichiers système, ou
  la supprime si toutes ses pages sont des copies du tag ;
- « Nettoyer et alléger les BD » (mêmes proportions) : clean_cbz_pages, avec des
  étapes tirées au hasard, suit les règles des trois lots précédents ;
- fichiers système (system_files, Thumbs.db…), dans toute archive de BD :
  jamais une erreur imprévue, jamais un autre fichier pris pour l'un d'eux ;
- archives mal nommées (cible chaine, une entrée sur trois) : archive abîmée
  sous une extension d'archive tirée au hasard ; détection
  (misnamed_real_kind, d'accord avec detect_archive_type), Bibliothèque
  (scan et find_misnamed signalent exactement ce fichier), renommage
  (rename_to_real_format : contenu intact, jamais un fichier écrasé, ligne
  de la base gardée par rename_file) ;
- ComicInfo.xml : parse_comic_info_xml ne lève jamais ; un fichier abîmé
  est lu dans sa version réparée (_comic_tree), sans DTD ni entité ; la
  réécriture (_serialize_comic_xml) ne lève jamais, se relit toujours et
  garde chaque balise, attribut et texte lus ;
- PDF : le vrai moteur (_pdf_persistent_process, dans un process séparé
  comme dans l'application, lu par read_pdf_message) et PdfProbe : chaque
  page rendue ou signalée en erreur, jamais manquante en silence ; une page
  rendue est lisible ; jamais plus de 15 s sans message ; un plantage natif
  de MuPDF est vu comme un process arrêté.
Une exception que error_log classerait « inattendue » (écrite dans le
journal des erreurs de l'utilisateur) est comptée à part.
"""
import argparse
import io
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import types
import zlib

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MEMORY_LIMIT_MB = 1024
MEMORY_ALERT_MB = 600
HANG_SECONDS = 20
PDF_HANG_SECONDS = 50     # une entrée PDF attend jusqu'à 15 s le moteur, puis PdfProbe
PDF_SILENCE_SECONDS = 15
TARGETS = ("images", "zip", "tar", "7z", "rar", "mobi", "djvu", "xml", "pdf", "chaine")


# --- process de travail : limite de mémoire ------------------------------------

def _job_api():
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class Io(ctypes.Structure):
        _fields_ = [(n, ctypes.c_ulonglong) for n in ("r", "w", "o", "rb", "wb", "ob")]

    class Extended(ctypes.Structure):
        _fields_ = [("Basic", Basic), ("Io", Io), ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    class Accounting(ctypes.Structure):
        _fields_ = [("a", ctypes.c_longlong), ("b", ctypes.c_longlong), ("c", ctypes.c_longlong),
                    ("d", ctypes.c_longlong), ("TotalPageFaultCount", wintypes.DWORD),
                    ("TotalProcesses", wintypes.DWORD), ("ActiveProcesses", wintypes.DWORD),
                    ("TotalTerminatedProcesses", wintypes.DWORD)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    k32.GetCurrentProcess.argtypes = ()
    k32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    k32.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    k32.QueryInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                              ctypes.c_void_p)
    return ctypes, k32, Extended, Accounting


class MemoryJob:
    """Le process courant (et ses enfants) dans un objet job de Windows : au-delà
    de la limite, une allocation échoue (MemoryError) au lieu d'épuiser la
    mémoire de l'ordinateur ; les enfants sont tués avec le process.

    La limite porte sur le total du job (JOB_MEMORY, JobMemoryLimit), pas sur
    chaque process (PROCESS_MEMORY) : avec une limite par process, le process
    de travail et chacun de ses 7z.exe, UnRAR.exe ou process PDF pourraient
    prendre 1 Go chacun."""

    def __init__(self, limit_mb):
        self.ctypes, self.k32, self.Extended, self.Accounting = _job_api()
        self.job = self.k32.CreateJobObjectW(None, None)
        self.set_limit(limit_mb)
        c = self.ctypes
        if not self.k32.AssignProcessToJobObject(self.job, self.k32.GetCurrentProcess()):
            raise OSError(c.get_last_error(), "AssignProcessToJobObject")

    def set_limit(self, limit_mb):
        """Pose (ou déplace, le job déjà actif) la limite du total du job."""
        info = self.Extended()
        info.Basic.LimitFlags = 0x200 | 0x2000  # JOB_MEMORY | KILL_ON_JOB_CLOSE
        info.JobMemoryLimit = int(limit_mb * 1024 * 1024)
        c = self.ctypes
        if not self.k32.SetInformationJobObject(self.job, 9, c.byref(info), c.sizeof(info)):
            raise OSError(c.get_last_error(), "SetInformationJobObject")

    def peak_mb(self):
        """Pic de mémoire de l'ensemble du job (process de travail et enfants
        réunis)."""
        info = self.Extended()
        c = self.ctypes
        self.k32.QueryInformationJobObject(self.job, 9, c.byref(info), c.sizeof(info), None)
        return info.PeakJobMemoryUsed / (1024 * 1024)

    def active_processes(self):
        info = self.Accounting()
        c = self.ctypes
        self.k32.QueryInformationJobObject(self.job, 1, c.byref(info), c.sizeof(info), None)
        return info.ActiveProcesses

    def leftover_children(self, wait=3.0):
        """Process du job autres que celui-ci, encore en vie après `wait`
        secondes (Windows met un instant à compter un process terminé) :
        [(pid, nom)]."""
        end = time.monotonic() + wait
        while self.active_processes() > 1 and time.monotonic() < end:
            time.sleep(0.05)
        if self.active_processes() <= 1:
            return []
        c = self.ctypes

        class Pids(c.Structure):
            _fields_ = [("Assigned", c.c_ulong), ("InList", c.c_ulong), ("Ids", c.c_size_t * 64)]
        pids = Pids()
        self.k32.QueryInformationJobObject(self.job, 3, c.byref(pids), c.sizeof(pids), None)
        out = []
        for pid in pids.Ids[:pids.InList]:
            if pid != os.getpid():
                try:
                    name = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                                          capture_output=True, text=True, timeout=10).stdout.split(",")[0]
                except Exception:  # noqa: BLE001
                    name = "?"
                out.append((pid, name.strip('"')))
        return out


# --- modules de MosaicView, sans Qt ---------------------------------------------

def load_app():
    sys.path.insert(0, REPO)
    sys.path.insert(0, os.path.join(REPO, "tests"))
    import ast_loader
    from PIL import Image
    import zipfile
    stub = types.ModuleType("modules.qt.utils")
    # Fonctions de utils.py (qui importe Qt) dont ont besoin les lecteurs et
    # l'écrivain commun des CBZ (converted_cbz.write_cbz), extraites par AST
    # format_file_size : message des membres trop gros (archive_names.MemberTooLargeError),
    # unités et séparateur décimal remplacés (traductions et QLocale hors du fuzzing)
    stub.__dict__.update(ast_loader.load(
        "utils.py",
        ["format_file_size", "_SIZE_UNITS", "decimal_text", "check_written_cbz_structure", "fsync_file", "is_kept_temp", "make_temp_path",
         "release_temp_path", "replace_file_retrying", "verify_written_cbz", "cbz_members",
         "MissingPageDataError", "unique_names", "windows_safe_relpath", "windows_safe_component",
         "_WINDOWS_RESERVED_NAMES", "_WINDOWS_FORBIDDEN_CHARS", "FileInUseError", "ReadOnlyFileError",
         "TEMP_FILE_PREFIX", "TEMP_FILE_SUFFIX", "WrittenFileCheckError", "_active_temp_files",
         "_active_temp_lock", "_kept_temp_files", "_replace_keeping_identity", "remove_stale_temp_files",
         "ReplacementPendingError", "STALE_TEMP_AGE", "_ERROR_UNABLE_TO_MOVE_REPLACEMENT",
         "_ERROR_UNABLE_TO_MOVE_REPLACEMENT_2", "_REPLACEFILE_IGNORE_MERGE_ERRORS",
         "check_free_space", "DiskSpaceError", "estimate_cbz_size", "file_signature",
         "replace_file_atomically", "estimate_archive_copy_size",
         # Bibliothèque (library_db) : cible chaine, archives mal nommées
         "safe_join", "walk_without_links", "_is_link_or_junction"],
        os=os, threading=threading, zipfile=zipfile, time=time,
        decimal_separator=lambda: ".",
        _units_text=lambda key, size: f"{size} {key.rsplit('.', 1)[-1]}"))
    sys.modules["modules.qt.utils"] = stub
    from modules.qt import archive_names, entries, error_log
    from modules.qt.archive_type_detector import detect_archive_type
    Image.MAX_IMAGE_PIXELS = 500_000_000  # comme MosaicView.py
    archive_names.restrict_pillow_formats()

    unexpected = []
    error_log.log_if_unexpected = (
        lambda exc, *a, **k: unexpected.append(exc) if exc is not None and not error_log.is_expected_error(exc)
        else None)
    import rarfile
    rarfile.UNRAR_TOOL = os.path.join(REPO, "unrar", "UnRAR.exe")
    import zipfile
    seven =os.path.join(REPO, "7zip", "7z.exe")
    # Lecteur d'archive commun : le vrai module (archive_members, sans Qt) ;
    # create_page_entry du chargeur (Qt) extraite par AST, avec son exception
    from modules.qt.archive_members import AlteredMemberError
    ns = ast_loader.load("archive_loader.py", {"create_page_entry"},
                         create_entry=entries.create_entry, IMAGE_EXTS=archive_names.IMAGE_EXTS,
                         AlteredMemberError=AlteredMemberError)
    ns.update(ast_loader.load("pdf_loading_qt.py",
                              {"read_pdf_message", "_stopped", "PDF_STOPPED_MESSAGE", "pdf_image_ext"}))
    app = types.SimpleNamespace(**ns)
    app.entries, app.names, app.detect = entries, archive_names, detect_archive_type
    app.unexpected, app.seven = unexpected, seven
    return app


# --- graines et mutations ----------------------------------------------------------

def image_seeds():
    from PIL import Image, ImageCms, ImageDraw, features
    base = Image.new("RGB", (24, 16), (200, 30, 30))
    ImageDraw.Draw(base).rectangle((4, 3, 15, 11), fill=(20, 160, 40))
    srgb = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    exif = Image.Exif()
    exif[274] = 6
    seeds = []

    def add(ext, img, fmt, **kw):
        buf = io.BytesIO()
        img.save(buf, fmt, **kw)
        seeds.append((ext, buf.getvalue()))

    frames = [base, base.rotate(90, expand=False), base.convert("L").convert("RGB")]
    add(".jpg", base, "JPEG", quality=80)
    add(".jpg", base, "JPEG", progressive=True, exif=exif.tobytes(), icc_profile=srgb)
    add(".jpg", base.convert("L"), "JPEG")
    add(".jpg", base.convert("CMYK"), "JPEG")
    add(".png", base, "PNG")
    add(".png", base.convert("RGBA"), "PNG", icc_profile=srgb, exif=exif.tobytes())
    add(".png", base.convert("P"), "PNG", transparency=0)
    add(".png", base.convert("1"), "PNG")
    add(".png", base.convert("I;16"), "PNG")
    add(".png", frames[0], "PNG", save_all=True, append_images=frames[1:], duration=50)
    add(".gif", base, "GIF")
    add(".gif", frames[0], "GIF", save_all=True, append_images=frames[1:], duration=[40, 60, 80], loop=0)
    add(".webp", base, "WEBP", quality=70)
    add(".webp", base.convert("RGBA"), "WEBP", lossless=True)
    add(".webp", frames[0], "WEBP", save_all=True, append_images=frames[1:], duration=50)
    add(".tif", base, "TIFF")
    add(".tif", base, "TIFF", compression="tiff_lzw", dpi=(300, 300))
    add(".tif", base.convert("CMYK"), "TIFF", compression="tiff_deflate")
    add(".tif", base.convert("I;16"), "TIFF")
    add(".tif", base.convert("1"), "TIFF", compression="group4")
    add(".tif", frames[0], "TIFF", save_all=True, append_images=frames[1:])
    add(".bmp", base, "BMP")
    add(".bmp", base.convert("P"), "BMP")
    add(".ico", base.resize((32, 32)), "ICO", sizes=[(16, 16), (32, 32)])
    if features.check("avif"):
        add(".avif", base, "AVIF", quality=60)
    return seeds


INTERESTING = [0, 1, 0x7F, 0x80, 0xFF, 0x7FFF, 0x8000, 0xFFFF, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, 0x10000]


def mutate(rng, data, keep=0):
    """Mutations aveugles : bits inversés, octets remplacés par des valeurs
    limites, champs de 2 ou 4 octets forcés (dimensions, tailles, positions),
    coupe, ajout, duplication ou suppression d'une tranche. Les `keep` premiers
    octets (signature) sont gardés."""
    b = bytearray(data)
    for _i in range(rng.choice((1, 1, 1, 2, 3, 6))):
        if len(b) <= keep + 4:
            break
        pos = rng.randrange(keep, len(b) - 4)
        op = rng.randrange(9)
        if op == 0:
            b[pos] ^= 1 << rng.randrange(8)
        elif op == 1:
            b[pos] = rng.choice((0, 0xFF, 0x7F, 0x80, rng.randrange(256)))
        elif op in (2, 3):
            width = 2 if op == 2 else 4
            value = rng.choice(INTERESTING) & ((1 << (8 * width)) - 1)
            b[pos:pos + width] = value.to_bytes(width, rng.choice(("little", "big")))
        elif op == 4:
            del b[rng.randrange(max(keep + 1, len(b) // 4), len(b)):]
        elif op == 5:
            b[pos:pos] = bytes(rng.randrange(256) for _j in range(rng.randint(1, 64)))
        elif op == 6:
            end = min(len(b), pos + rng.randint(1, 256))
            b[pos:pos] = b[pos:end] * rng.randint(1, 4)
        elif op == 7:
            del b[pos:pos + rng.randint(1, 64)]
        else:
            b[pos] = (b[pos] + rng.choice((-1, 1))) & 0xFF
    return bytes(b)


def _page(rng, seeds):
    return rng.choice(seeds)[1]


# Fichiers système que les lots retirent (system_files) ; « ._002.jpg » n'a pas
# la signature AppleDouble : il est gardé
SYSTEM_FILES = (("Thumbs.db", b"\xd0\xcf\x11\xe0Aaaa"), ("Bbbb/desktop.ini", b"[Aaaa]"),
                (".DS_Store", b"\0\0\0\1Bud1"), ("__MACOSX/._001.jpg", b"\0\5\x16\7Aaaa"),
                ("._001.jpg", b"\0\5\x16\7Aaaa"), ("._002.jpg", b"Aaaa"))


def zip_seed(rng, seeds, epub=False):
    import zipfile
    buf = io.BytesIO()
    methods = [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED, zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA]
    with zipfile.ZipFile(buf, "w") as zf:
        if epub:
            zf.writestr("mimetype", "application/epub+zip")
            zf.writestr("META-INF/container.xml",
                        '<container><rootfiles><rootfile full-path="OEBPS/c.opf"/></rootfiles></container>')
            zf.writestr("OEBPS/c.opf", '<package><manifest><item id="d1" href="t1.xhtml"/>'
                                       '<item id="i1" href="img/b.jpg" properties="cover-image"/></manifest>'
                                       '<spine><itemref idref="d1"/></spine></package>')
            zf.writestr("OEBPS/t1.xhtml", '<html><body><img src="img/a.png"/><img src="img/b.jpg"/></body></html>')
            prefix = "OEBPS/img/"
            names = ["a.png", "b.jpg"]
        else:
            prefix = rng.choice(("", "Aaaa/"))
            names = ["001.jpg", "002.png", "Bbbb/003.webp", "004.gif"]
            system = rng.sample(SYSTEM_FILES, rng.randint(1, 3)) if rng.random() < 0.4 else []
            pages = len(names) + sum(name.endswith(".jpg") for name, _content in system)
            zf.writestr("ComicInfo.xml", "<ComicInfo><Title>Aaaa</Title>"
                                         f"<PageCount>{pages}</PageCount></ComicInfo>",
                        compress_type=rng.choice(methods))
            for name, content in system:
                zf.writestr(name if name.startswith("__") else prefix + name, content,
                            compress_type=rng.choice(methods))
        for name in names:
            zf.writestr(prefix + name, _page(rng, seeds), compress_type=rng.choice(methods))
    return buf.getvalue()


def mutate_zip(rng, data):
    """Champs des en-têtes ZIP (méthode, drapeaux dont chiffrement, CRC,
    tailles, longueur du nom, position de l'en-tête local), puis mutations
    aveugles."""
    b = bytearray(data)
    spots = [(i, b"PK\x01\x02") for i in range(len(b)) if b[i:i + 4] == b"PK\x01\x02"]
    spots += [(i, b"PK\x03\x04") for i in range(len(b)) if b[i:i + 4] == b"PK\x03\x04"]
    fields_cd = [(8, 2), (10, 2), (16, 4), (20, 4), (24, 4), (28, 2), (42, 4)]
    fields_lh = [(6, 2), (8, 2), (14, 4), (18, 4), (22, 4), (26, 2)]
    for _i in range(rng.randint(0, 3)):
        if not spots:
            break
        pos, sig = rng.choice(spots)
        off, width = rng.choice(fields_cd if sig == b"PK\x01\x02" else fields_lh)
        if pos + off + width > len(b):
            continue
        if off in (8, 10) and width == 2 and rng.random() < 0.5:
            value = rng.choice((0, 1, 8, 9, 12, 14, 93, 98, 99, 0x0001, 0x0008, 0x0800, 0x0041))
        else:
            value = rng.choice(INTERESTING) & ((1 << (8 * width)) - 1)
        b[pos + off:pos + off + width] = value.to_bytes(width, "little")
    data = bytes(b)
    return mutate(rng, data, keep=4) if rng.random() < 0.6 else data


def tar_seed(rng, seeds):
    import tarfile
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=rng.choice((tarfile.GNU_FORMAT, tarfile.PAX_FORMAT,
                                                                 tarfile.USTAR_FORMAT))) as tf:
        for name in ("./001.jpg", "Aaaa/002.png", "Aaaa/", "ComicInfo.xml", "003.gif", "lien.jpg", "dur.jpg"):
            info = tarfile.TarInfo(name)
            if name.endswith("/"):
                info.type = tarfile.DIRTYPE
                tf.addfile(info)
            elif name == "lien.jpg":
                info.type, info.linkname = tarfile.SYMTYPE, "../../hors.jpg"
                tf.addfile(info)
            elif name == "dur.jpg":
                info.type, info.linkname = tarfile.LNKTYPE, "003.gif"
                tf.addfile(info)
            else:
                content = b"<ComicInfo/>" if name.endswith(".xml") else _page(rng, seeds)
                info.size = len(content)
                tf.addfile(info, io.BytesIO(content))
    return buf.getvalue()


def mutate_tar(rng, data):
    import bz2
    import gzip
    kind = rng.choice(("tar", "tar", "gz", "bz2"))
    if kind == "tar" or rng.random() < 0.7:
        data = mutate(rng, data)
    if kind == "gz":
        data = gzip.compress(data, mtime=0)
    elif kind == "bz2":
        data = bz2.compress(data)
    if kind != "tar" and rng.random() < 0.3:
        data = mutate(rng, data, keep=3)
    return data


def seven_seed(app, rng, seeds, work):
    src = os.path.join(work, "src7")
    shutil.rmtree(src, ignore_errors=True)
    os.makedirs(os.path.join(src, "Aaaa"))
    for name in ("001.jpg", "Aaaa/002.png", "ComicInfo.xml", "Aaaa/003.tif"):
        with open(os.path.join(src, name), "wb") as f:
            f.write(b"<ComicInfo/>" if name.endswith(".xml") else _page(rng, seeds))
    out = os.path.join(work, f"seed{rng.randrange(10 ** 6)}.cb7")
    level = rng.choice(("-mx0", "-mx1", "-mx5"))
    solid = rng.choice(("-ms=on", "-ms=off"))
    subprocess.run([app.seven, "a", "-t7z", level, solid, out, "*"], cwd=src, stdin=subprocess.DEVNULL,
                   capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW, check=True)
    with open(out, "rb") as f:
        data = f.read()
    os.remove(out)
    return data


def rar4_stored(files):
    """Archive RAR 4 dont chaque fichier est « stocké » (sans compression) :
    rarfile la lit sans programme externe."""
    import struct

    def block(htype, flags, body, add=b""):
        size = 7 + len(body)
        head = struct.pack("<BHH", htype, flags, size) + body
        return struct.pack("<H", zlib.crc32(head) & 0xFFFF) + head + add

    out = b"Rar!\x1a\x07\x00" + block(0x73, 0, b"\x00\x00\x00\x00\x00\x00")
    for name, data in files:
        raw = name.replace("/", "\\").encode("ascii")
        body = struct.pack("<IIBIIBBHI", len(data), len(data), 2, zlib.crc32(data), 0x5A000000, 20, 0x30,
                           len(raw), 0x20) + raw
        out += block(0x74, 0x8000, body, data)
    return out + block(0x7B, 0x4000, b"")


def rar_seed(rng, seeds):
    return rar4_stored([("001.jpg", _page(rng, seeds)), ("Aaaa/002.png", _page(rng, seeds)),
                        ("ComicInfo.xml", b"<ComicInfo/>"), ("Aaaa/002.png", _page(rng, seeds))])


def mobi_seed(rng, seeds, work):
    """Livre MOBI6 (<img recindex>) ou KF8 (squelettes, fragments insérés,
    dessin SVG à part, kindle:embed), texte compressé ou non, données annexes
    de fin, couverture et vignette déclarées une fois sur deux, image absente
    du livre (fichier .azw.res) parfois, fabriqué par tests/mobi_builder."""
    import mobi_builder as mb
    images = [_page(rng, seeds) for _i in range(4)]
    if rng.random() < 0.15:
        images[rng.randrange(4)] = mb.PLACEHOLDER
    compression = rng.choice((1, 2))
    extra_flags = rng.choice((0, 1, 2, 3))
    exth = {201: 3, 202: 2} if rng.random() < 0.5 else None
    if rng.random() < 0.5:
        text = b"<html><body>" + b"".join(b'<p><img recindex="%05d"/></p>' % n for n in (3, 1, 2)) + b"</body></html>"
        recs = mb.text_records(text, compression, extra_flags)
        r0 = mb.record0(text_len=len(text), text_count=len(recs), compression=compression,
                        version=6, first_image=1 + len(recs), exth=exth, extra_flags=extra_flags)
        records = [r0] + recs + images
    else:
        def tag(number):
            return b'<img src="kindle:embed:' + mb.embed(number) + b'?mime=image/jpeg"/>'
        head, tail = b"<html><body>", b"</body></html>"
        documents = [(head + tail, [(len(head), tag(2)), (len(head), tag(1))]),
                     (head + b'<img src="kindle:flow:0001?mime=image/svg+xml"/>' + tail, [])]
        flow0, skeletons, fragments = b"", [], []
        for number, (skeleton, inserts) in enumerate(documents):
            start = len(flow0)
            flow0 += skeleton
            for offset, fragment in inserts:
                fragments.append((start + offset, number, len(fragment)))
                flow0 += fragment
            skeletons.append((len(inserts), start, len(skeleton)))
        svg = b'<svg><image xlink:href="kindle:embed:' + mb.embed(4) + b'"/></svg>'
        text = flow0 + svg
        recs = mb.text_records(text, compression, extra_flags)
        n = len(recs)
        r0 = mb.record0(text_len=len(text), text_count=n, compression=compression, version=8,
                        first_image=6 + n, exth=exth, fdst=5 + n, fdst_count=2,
                        skeleton=1 + n, fragment=3 + n, extra_flags=extra_flags)
        records = ([r0] + recs + mb.skeleton_index(skeletons) + mb.fragment_index(fragments)
                   + [mb.fdst([(0, len(flow0)), (len(flow0), len(text))])] + images)
    path = os.path.join(work, "graine_mobi")
    mb.write_pdb(path, records)
    with open(path, "rb") as f:
        data = f.read()
    os.remove(path)
    return data


# Champs de l'enregistrement 0 (position, largeur) : compression, longueur et
# nombre d'enregistrements du texte, chiffrement, longueur de l'en-tête MOBI,
# version, première image, HUFF/CDIC, drapeaux EXTH, FDST, données de fin,
# index des fragments et des squelettes
_MOBI_RECORD0_FIELDS = [(0, 2), (4, 4), (8, 2), (12, 2), (20, 4), (36, 4), (0x6C, 4), (0x70, 4),
                        (0x74, 4), (0x80, 4), (0xC0, 4), (0xC4, 4), (0xF2, 2), (0xF8, 4), (0xFC, 4)]


def mutate_mobi(rng, data):
    """Champs de l'enregistrement 0 et positions de la table des
    enregistrements (valeurs limites, ou numéro d'enregistrement voisin pour
    viser une autre structure), puis mutations aveugles. Le type « BOOKMOBI »
    (octets 60 à 67) est gardé."""
    import struct
    b = bytearray(data)
    count = struct.unpack_from(">H", b, 76)[0]
    rec0 = struct.unpack_from(">L", b, 78)[0]
    for _i in range(rng.randint(0, 3)):
        if rng.random() < 0.7:
            off, width = rng.choice(_MOBI_RECORD0_FIELDS)
            pos = rec0 + off
        else:
            pos, width = 78 + 8 * rng.randrange(count), 4
        if pos + width > len(b):
            continue
        if rng.random() < 0.5:
            value = rng.randrange(count + 3)
        else:
            value = rng.choice(INTERESTING)
        b[pos:pos + width] = (value & ((1 << (8 * width)) - 1)).to_bytes(width, "big")
    data = bytes(b)
    return mutate(rng, data, keep=68) if rng.random() < 0.6 else data


# --- cibles -----------------------------------------------------------------------

class Finding(Exception):
    pass


CONVERSION_FORMATS = ("PNG", "JPEG", "WEBP", "AVIF", "BMP", "TIFF", "GIF")
QUALITY_FORMATS = ("JPEG", "WEBP", "AVIF")
# Au-delà, les essais successifs d'un encodage lent (AVIF, WebP) dépasseraient
# HANG_SECONDS sans que rien ne soit bloqué
CONVERSION_MAX_PIXELS = 300_000


def _check_conversion(app, rng, entry):
    """« Convertir ou compresser » une page acceptée, par qualité puis par
    poids maximum : jamais d'exception, une page convertie lisible, et un
    poids annoncé atteint qui l'est vraiment. Une image animée dont une image
    est abîmée peut échouer, comme une page trop grande pour le format :
    l'échec est annoncé à l'utilisateur."""
    from modules.qt.image_ops import convert_image_data
    from modules.qt.target_size import ABOVE, KEPT, REACHED, convert_page_to_target
    if entry["img_width"] * entry["img_height"] > CONVERSION_MAX_PIXELS:
        return
    animated = entry.get("is_animated_gif") or entry.get("is_animated_image")

    def check(what, new_entry, failure):
        if failure is not None:
            if failure["kind"] == "out_of_memory" or animated:
                return
            if failure["kind"] == "too_large" and max(failure["width"], failure["height"]) > failure["max"]:
                return
            raise Finding(f"{what} : page affichable non convertie, {failure}")
        again = app.entries.create_entry(new_entry["orig_name"], new_entry["bytes"], app.names.IMAGE_EXTS)
        if again["is_corrupted"]:
            raise Finding(f"{what} : page convertie illisible, {again['corruption_reason']}")

    fmt = rng.choice(CONVERSION_FORMATS)
    quality = rng.randint(1, 100)
    what = f"convert_image_data({fmt}, {quality})"
    try:
        new_entry, failure = convert_image_data(entry, fmt, quality, lossless=rng.random() < 0.2)
    except Exception as e:  # noqa: BLE001
        raise Finding(f"{what} lève {type(e).__name__}: {e}") from e
    check(what, new_entry, failure)

    fmt = rng.choice(QUALITY_FORMATS)
    limit = rng.choice((1, 300, 600, 1000, 5000, 10 ** 9))
    what = f"convert_page_to_target({fmt}, {limit})"
    try:
        new_entry, failure, outcome, _quality = convert_page_to_target(entry, fmt, limit)
    except Exception as e:  # noqa: BLE001
        raise Finding(f"{what} lève {type(e).__name__}: {e}") from e
    if new_entry is None and failure is None:
        fits = len(entry["bytes"]) <= limit
        if outcome != (KEPT if fits else ABOVE):
            raise Finding(f"{what} : page laissée telle quelle, issue {outcome}")
        return
    check(what, new_entry, failure)
    if new_entry is not None and outcome != (REACHED if len(new_entry["bytes"]) <= limit else ABOVE):
        raise Finding(f"{what} : {len(new_entry['bytes'])} octets, issue {outcome}")


def check_image(app, rng, seeds, work):
    ext, data = rng.choice(seeds)
    data = mutate(rng, data) if rng.random() < 0.95 else data
    name = "Aaaa/p" + (ext if rng.random() < 0.8 else rng.choice(app.names.IMAGE_EXTS))
    _write(work, ".bin", data)
    try:
        entry = app.entries.create_entry(name, data, app.names.IMAGE_EXTS)
    except BaseException as e:  # noqa: BLE001
        raise Finding(f"create_entry lève {type(e).__name__}: {e}") from e
    if entry["is_corrupted"]:
        return data, "illisible"
    if not entry.get("img_width") or not entry.get("img_height"):
        raise Finding(f"page acceptée sans dimensions {entry.get('img_width')}x{entry.get('img_height')}")
    img = app.entries.ensure_image_loaded(entry)
    if img is None:
        raise Finding("page acceptée à l'ouverture, refusée à l'affichage (ensure_image_loaded)")
    try:
        from modules.qt.gif_writer import build_gif
        gif, _left_out = build_gif([entry, entry], 100, 0, 2, False, "")
    except MemoryError:
        gif = None
    except Exception as e:  # noqa: BLE001
        raise Finding(f"build_gif lève {type(e).__name__}: {e}") from e
    if gif is not None and app.entries.create_entry("a.gif", gif, app.names.IMAGE_EXTS)["is_corrupted"]:
        raise Finding("GIF créé illisible")
    _check_conversion(app, rng, entry)
    several = entry.get("is_animated_gif") or entry.get("is_animated_image") or entry.get("is_multipage_tiff")
    if several:
        return data, "plusieurs images"
    try:
        out = app.entries.save_image_to_bytes(entry)
    except Exception as e:  # noqa: BLE001
        raise Finding(f"save_image_to_bytes lève {type(e).__name__}: {e}") from e
    again = app.entries.create_entry(entry["orig_name"], out, app.names.IMAGE_EXTS)
    if again["is_corrupted"]:
        raise Finding(f"page réenregistrée illisible : {again['corruption_reason']}")
    return data, "lisible"


def _write(work, ext, data):
    """L'entrée sur le disque, avant sa lecture : gardée par le superviseur si
    elle bloque, plante le process ou dépasse la mémoire."""
    for old in os.listdir(work):
        if old.startswith("entree"):
            os.remove(os.path.join(work, old))
    path = os.path.join(work, "entree" + ext)
    with open(path, "wb") as f:
        f.write(data)
    return path


def _detect(app, path):
    try:
        return app.detect(path)
    except BaseException as e:  # noqa: BLE001
        raise Finding(f"detect_archive_type lève {type(e).__name__}: {e}") from e



def _check_first_page(app, path):
    """archive_members.first_page (couverture de la Bibliothèque et de
    l'import de métadonnées, vignette de la recompression) : une archive
    abîmée donne une erreur attendue, jamais une erreur imprévue, et jamais
    une page au-delà de MAX_MEMBER_SIZE."""
    from modules.qt.archive_members import first_page
    try:
        page = first_page(path)
    except Exception as e:  # noqa: BLE001
        if not _expected(e):
            app.unexpected.append(e)
        return
    if page and len(page[1]) > app.names.MAX_MEMBER_SIZE:
        raise Finding(f"première page de {len(page[1])} octets, au-delà de MAX_MEMBER_SIZE")


def _read_like_the_loader(app, data, path, kind):
    """Lecture de LoadWorker (_get_namelist puis _read_members) par le lecteur
    commun (archive_members.open_archive), le même pour l'ajout, les lots,
    l'import de métadonnées et la Bibliothèque : liste des membres (EPUB :
    images dans l'ordre de lecture), puis chaque page par create_page_entry,
    qui ne lève jamais ; jamais plus que MAX_MEMBER_SIZE ni plus que la taille
    annoncée. Puis la recherche des fichiers système, comme les lots."""
    from modules.qt.archive_members import open_archive
    if kind != "EPUB":
        _check_system_files(app, path, kind)
    try:
        with open_archive(path, kind) as archive:
            pages = archive.epub_pages() if kind == "EPUB" else archive.files()
    except Exception as e:  # noqa: BLE001
        # LoadWorker._get_namelist : message « archive invalide »
        if not _expected(e):
            app.unexpected.append(e)
        return data, "liste refusée"
    try:
        with open_archive(path, kind) as archive:
            pages = archive.epub_pages() if kind == "EPUB" else archive.files()
            count = 0
            for member in pages:
                try:
                    entry, _msg = app.create_page_entry(member.name, lambda m=member: archive.read(m))
                except Exception as e:  # noqa: BLE001
                    raise Finding(f"create_page_entry lève {type(e).__name__}: {e}") from e
                page = entry.get("bytes")
                if page is None:
                    continue
                count += 1
                if len(page) > app.names.MAX_MEMBER_SIZE:
                    raise Finding(f"page de {len(page)} octets, au-delà de MAX_MEMBER_SIZE")
                if member.size is not None and len(page) > member.size:
                    raise Finding(f"page {member.name!a} : {len(page)} octets lus, {member.size} annoncés")
    except Finding:
        raise
    except Exception as e:  # noqa: BLE001
        # LoadWorker._emit_read_error : journal des erreurs si inattendue
        if not _expected(e):
            app.unexpected.append(e)
        return data, "archive refusée"
    return data, f"{count} pages lues"


def _check_page_preview(path, data, limit):
    """Aperçu de la compression : toute page montrée ou refusée proprement,
    archive intacte."""
    from modules.qt import error_log
    from modules.qt.page_preview import ComicPages
    source = ComicPages(path, lambda dims: (max(dims), {}), lambda: False)
    try:
        count, _first = source.open()
        for index in range(min(count, 3)):
            source.compress(source.read(index), limit, lambda: False)
    except MemoryError:
        return
    except Exception as e:  # noqa: BLE001
        if not error_log.is_expected_error(e):
            raise Finding(f"aperçu({limit}) lève {type(e).__name__}: {e}") from e
    with open(path, "rb") as f:
        if f.read() != data:
            raise Finding("aperçu : archive modifiée")


def _check_system_files(app, path, kind):
    """Recherche des fichiers système (system_files) : une archive abîmée donne
    au plus une erreur attendue, et seuls les noms prévus sont reconnus."""
    from modules.qt.archive_members import open_archive
    from modules.qt.system_files import system_files_of
    try:
        with open_archive(path, kind) as archive:
            names = system_files_of(archive).names
    except Exception as e:  # noqa: BLE001
        if not _expected(e):
            app.unexpected.append(e)
        return
    _check_system_names("system_files_of", names)


def _check_system_names(what, names):
    """Règle réécrite ici, sans celle de system_files : aucun autre fichier que
    ceux-là ne doit jamais être retiré d'une BD."""
    for name in names:
        *folders, last = name.replace("\\", "/").lower().split("/")
        if not (last in ("thumbs.db", "desktop.ini", ".ds_store") or last.startswith("._")
                or "__macosx" in folders):
            raise Finding(f"{what} : {name!a} pris pour un fichier système")


def _check_cleaned(what, path, names):
    """BD réécrite : seuls des fichiers système ont été retirés, et tous."""
    from modules.qt.archive_members import open_archive
    from modules.qt.system_files import system_files_of
    _check_system_names(what, names)
    with open_archive(path, "CBZ") as archive:
        left = system_files_of(archive).names
    if left:
        raise Finding(f"{what} : fichiers système restants : {left!a}")


def _check_page_weight(rng, work, data):
    """« Réduire le poids des pages des BD » une archive abîmée : refusée, elle reste
    intacte ; réécrite, elle ne perd que ses fichiers système et reste lisible."""
    from modules.qt import error_log
    from modules.qt.archive_names import open_zip
    from modules.qt.converted_cbz import write_cbz
    from modules.qt.page_weight import compress_cbz_pages
    path = _write(work, ".pages.cbz", data)
    limit = rng.choice((1, 300, 1000, 5000))
    what = f"compress_cbz_pages({limit})"
    try:
        result = compress_cbz_pages(path, limit, lambda dims: (max(dims), {}), write_cbz,
                                    permanent=True)
    except MemoryError:
        return
    except Exception as e:  # noqa: BLE001
        if not error_log.is_expected_error(e):
            raise Finding(f"{what} lève {type(e).__name__}: {e}") from e
        result = None
    with open(path, "rb") as f:
        after = f.read()
    if result is None or not (result.compressed or result.system_files):
        if after != data:
            raise Finding(f"{what} : archive modifiée sans page allégée ni fichier système")
        return
    _check_cleaned(what, path, result.system_files)
    with open_zip(path) as zf:
        files = sum(1 for i in zf.infolist() if not i.is_dir())
        if zf.testzip() is not None:
            raise Finding(f"{what} : CBZ écrit illisible")
    _write(work, ".pages.cbz", data)
    if result.compressed:
        _check_page_preview(path, data, limit)
    with open_zip(path) as zf:
        if files != sum(1 for i in zf.infolist() if not i.is_dir()) - len(result.system_files):
            raise Finding(f"{what} : fichiers perdus ou en trop")


def _check_page_dimensions(rng, work, data):
    """« Redimensionner les pages des BD » sur une archive abîmée :
    refusée, ou en attente de réponses, elle reste intacte ; réécrite, elle ne
    perd que ses fichiers système, reste lisible et aucune page n'a grandi."""
    from modules.qt import error_log
    from modules.qt.archive_names import open_zip
    from modules.qt.converted_cbz import write_cbz
    from modules.qt.page_dimensions import resize_cbz_pages
    path = _write(work, ".size.cbz", data)
    target, axis, detect = rng.choice((1, 5, 20, 300)), rng.randrange(2), rng.random() < 0.7
    what = f"resize_cbz_pages({target}, {axis}, {detect})"

    def resize(answered=None):
        return resize_cbz_pages(path, target, axis, detect, lambda dims: (max(dims), {}),
                                write_cbz, answered=answered, permanent=True)

    try:
        result = resize()
        if result.case is not None:
            with open(path, "rb") as f:
                if f.read() != data:
                    raise Finding(f"{what} : archive modifiée avant la réponse")
            case = result.case
            for key, asked in case.questions().items():
                for q in asked:
                    if any(m and m * q.target >= q.current for m in q.options):
                        raise Finding(f"{what} : choix qui agrandirait une page")
                    case.give(key, q.axis, rng.choice(q.options + [0]))
            result = resize(case)
    except Finding:
        raise
    except MemoryError:
        return
    except Exception as e:  # noqa: BLE001
        if not error_log.is_expected_error(e):
            raise Finding(f"{what} lève {type(e).__name__}: {e}") from e
        result = None
    with open(path, "rb") as f:
        after = f.read()
    if result is None or not (result.resized or result.system_files):
        if after != data:
            raise Finding(f"{what} : archive modifiée sans page réduite ni fichier système")
        return
    _check_cleaned(what, path, result.system_files)
    with open_zip(path) as zf:
        files = sum(1 for i in zf.infolist() if not i.is_dir())
        if zf.testzip() is not None:
            raise Finding(f"{what} : CBZ écrit illisible")
    _write(work, ".size.cbz", data)
    with open_zip(path) as zf:
        if files != sum(1 for i in zf.infolist() if not i.is_dir()) - len(result.system_files):
            raise Finding(f"{what} : fichiers perdus ou en trop")


def _check_tag_removal(rng, work, data):
    """« Supprimer les tags dans toutes les BD d'un dossier » sur une archive abîmée, dont une page tirée au
    hasard sert de tag : refusée, ou sans tag ni fichier système, elle reste
    intacte ; réécrite, elle ne perd que des copies de ce tag et ses fichiers
    système, et reste lisible ; supprimée, toutes ses pages étaient ce tag. Le tag
    réintégré rend à la BD toutes ses pages, dans l'ordre."""
    from modules.qt import error_log, removed_tags
    from modules.qt.archive_members import open_archive
    from modules.qt.converted_cbz import write_cbz
    from modules.qt.page_tag_removal import remove_tags
    from modules.qt.page_tags import (TagIndex, digest_of, image_digest_of, image_part,
                                      read_proposed_pages)
    from modules.qt.system_files import system_files_of
    from modules.qt.tag_restore import NameTakenError, restore_tags
    path = _write(work, ".tags.cbz", data)
    removed_tags.get_mosaicview_temp_dir = lambda: work
    store = removed_tags.RemovedTags()
    release = store.hold()

    def contents():
        """Pages, chacune avec son rang parmi les images, et nombre de fichiers.
        Un fichier système illisible n'empêche pas la BD d'être nettoyée."""
        with open_archive(path, "CBZ") as archive:
            system = system_files_of(archive)
            return ([(i, archive.read(m)) for i, m in enumerate(archive.images())
                     if system.keeps(m)], len(archive.files()))

    try:
        ranked, files = contents()
    except Exception:  # noqa: BLE001
        ranked, files = [], 0       # refusée par le lecteur, contrôlé ailleurs
    images = [d for _rank, d in ranked]
    # Import d'un fichier de tags : chaque page examinée se relit telle quelle
    if images and list(read_proposed_pages(
            path, [(i, digest_of(d)) for i, d in ranked])) != images:
        raise Finding("read_proposed_pages : pages relues différentes")
    tag = rng.choice(images) if images else b"Aaaa"

    def check_restored():
        """La BD retrouve toutes ses pages, ou reste telle quelle si un nom est
        déjà pris (deux fichiers du même nom)."""
        if not store.comics:
            return
        before = None
        if os.path.exists(path):
            with open(path, "rb") as f:
                before = f.read()
        try:
            restore_tags(store, store.comics[0], {image_digest_of(tag)}, None,
                         zip_kwargs={"compression": 0})
        except NameTakenError:
            with open(path, "rb") as f:
                if f.read() != before:
                    raise Finding("restore_tags : BD modifiée malgré un refus") from None
            return
        except MemoryError:
            return
        except Exception as e:  # noqa: BLE001
            raise Finding(f"restore_tags lève {type(e).__name__}: {e}") from e
        if [d for _rank, d in contents()[0]] != images:
            raise Finding("restore_tags : pages perdues, en trop ou déplacées")

    try:
        result = remove_tags(path, "CBZ", TagIndex([tag]), write_cbz, None, None,
                             permanent=True, zip_kwargs={"compression": 0},
                             record=store.comic(path))
    except MemoryError:
        return
    except Exception as e:  # noqa: BLE001
        if not error_log.is_expected_error(e):
            raise Finding(f"remove_tags lève {type(e).__name__}: {e}") from e
        result = None
    if result is not None and result.deleted:
        _check_deleted("remove_tags", path, images, tag)
        check_restored()
        release()
        return
    with open(path, "rb") as f:
        after = f.read()
    if result is None or not (result.removed or result.system_files):
        if after != data:
            raise Finding("remove_tags : archive modifiée sans tag ni fichier système supprimé")
        release()
        return
    _check_cleaned("remove_tags", path, result.system_files)
    ranked_after, files_after = contents()
    kept = [d for d in images if image_part(d) != image_part(tag)]
    if [d for _rank, d in ranked_after] != kept:
        raise Finding("remove_tags : pages perdues, ou tags restants")
    if files_after != files - (len(images) - len(kept)) - len(result.system_files):
        raise Finding("remove_tags : fichiers perdus ou en trop")
    check_restored()
    release()


def _check_deleted(what, path, images, tag):
    """BD supprimée entièrement : toutes ses pages étaient des copies du tag."""
    from modules.qt.page_tags import image_part
    if os.path.exists(path):
        raise Finding(f"{what} : BD annoncée supprimée, encore là")
    if not images or any(image_part(d) != image_part(tag) for d in images):
        raise Finding(f"{what} : BD supprimée alors qu'elle avait d'autres pages")


def _check_cleaning(rng, work, data):
    """« Nettoyer et alléger les BD » sur une archive abîmée : refusée, ou en
    attente de réponses, elle reste intacte ; réécrite, elle ne perd que les
    copies du tag et ses fichiers système, et reste lisible ; supprimée, toutes
    ses pages étaient ce tag."""
    from modules.qt import error_log
    from modules.qt.archive_members import open_archive
    from modules.qt.archive_names import open_zip
    from modules.qt.converted_cbz import write_cbz
    from modules.qt.page_cleaning import CleaningSteps, clean_cbz_pages
    from modules.qt.page_tag_removal import delete_if_only_tags
    from modules.qt.page_tags import TagIndex
    from modules.qt.system_files import system_files_of
    path = _write(work, ".clean.cbz", data)
    try:
        with open_archive(path, "CBZ") as archive:
            system = system_files_of(archive)
            images = [archive.read(m) for m in archive.images() if system.keeps(m)]
    except Exception:  # noqa: BLE001
        images = []         # refusée par le lecteur, contrôlé ailleurs
    tag = rng.choice(images) if images else b"Aaaa"
    steps = CleaningSteps(TagIndex([tag]) if rng.random() < 0.7 else None,
                          rng.choice((None, 1, 5, 20, 300)), rng.randrange(2),
                          rng.random() < 0.7, rng.choice((None, 1, 300, 1000)))
    what = f"clean_cbz_pages({steps.dimension}, {steps.axis}, {steps.detect}, {steps.weight})"

    def clean(answered=None):
        return clean_cbz_pages(path, steps, lambda dims: (max(dims), {}), write_cbz,
                               answered=answered, permanent=True)

    try:
        if steps.tags is not None and delete_if_only_tags(
                path, "CBZ", steps.tags, permanent=True).deleted:
            _check_deleted("delete_if_only_tags", path, images, tag)
            return
        result = clean()
        if result.case is not None:
            with open(path, "rb") as f:
                if f.read() != data:
                    raise Finding(f"{what} : archive modifiée avant la réponse")
            case = result.case
            for key, asked in case.questions().items():
                for q in asked:
                    case.give(key, q.axis, rng.choice(q.options + [0]))
            result = clean(case)
    except Finding:
        raise
    except MemoryError:
        return
    except Exception as e:  # noqa: BLE001
        if not error_log.is_expected_error(e):
            raise Finding(f"{what} lève {type(e).__name__}: {e}") from e
        result = None
    with open(path, "rb") as f:
        after = f.read()
    if result is None or not result.changed():
        if after != data:
            raise Finding(f"{what} : archive modifiée alors que rien n'est annoncé")
        return
    _check_cleaned(what, path, result.system_files)
    with open_zip(path) as zf:
        files = sum(1 for i in zf.infolist() if not i.is_dir())
        if zf.testzip() is not None:
            raise Finding(f"{what} : CBZ écrit illisible")
    _write(work, ".clean.cbz", data)
    with open_zip(path) as zf:
        before = sum(1 for i in zf.infolist() if not i.is_dir())
    if files != before - len(result.removed) - len(result.system_files):
        raise Finding(f"{what} : fichiers perdus ou en trop")


def check_zip(app, rng, seeds, work):
    epub = rng.random() < 0.3
    data = mutate_zip(rng, zip_seed(rng, seeds, epub))
    path = _write(work, ".epub" if epub else ".cbz", data)
    kind = _detect(app, path)
    if kind not in ("CBZ", "EPUB"):
        return data, f"type {kind}"
    _check_first_page(app, path)
    outcome = _read_like_the_loader(app, data, path, kind)
    # En dernier : réécrit l'entrée sur le disque
    if kind == "CBZ" and rng.random() < 0.3:
        _check_page_weight(rng, work, data)
    if kind == "CBZ" and rng.random() < 0.3:
        _check_page_dimensions(rng, work, data)
    if kind == "CBZ" and rng.random() < 0.3:
        _check_tag_removal(rng, work, data)
    if kind == "CBZ" and rng.random() < 0.3:
        _check_cleaning(rng, work, data)
    return outcome


def check_tar(app, rng, seeds, work):
    data = mutate_tar(rng, tar_seed(rng, seeds))
    path = _write(work, ".cbt", data)
    kind = _detect(app, path)
    if kind != "CBT":
        return data, f"type {kind}"
    _check_first_page(app, path)
    return _read_like_the_loader(app, data, path, kind)


def check_mobi(app, rng, seeds, work):
    """Livre MOBI ou AZW3 abîmé, sous l'une de ses quatre extensions : en plus
    de la lecture commune, mobi_book.mobi_extension (renommage d'un livre mal
    nommé) ne lève jamais et rend .mobi ou .azw3."""
    from modules.qt.mobi_book import mobi_extension
    data = mutate_mobi(rng, mobi_seed(rng, seeds, work))
    path = _write(work, rng.choice((".mobi", ".azw3", ".azw", ".prc")), data)
    kind = _detect(app, path)
    if kind != "MOBI":
        return data, f"type {kind}"
    try:
        ext = mobi_extension(path)
    except BaseException as e:  # noqa: BLE001
        raise Finding(f"mobi_extension lève {type(e).__name__}: {e}") from e
    if ext not in (".mobi", ".azw3"):
        raise Finding(f"mobi_extension rend {ext!a}")
    _check_first_page(app, path)
    return _read_like_the_loader(app, data, path, kind)


def djvu_seed(rng, seeds):
    """Document DjVu d'une page (FORM:DJVU) ou de plusieurs (FORM:DJVM), de
    dimensions et de résolution tirées au hasard ; pages blanches, en couleur,
    en noir et blanc pur, ou dont le fond JPEG est une image des graines (pas
    toujours un JPEG), fabriqué par tests/djvu_builder."""
    import djvu_builder as db
    pages = []
    for _i in range(rng.choice((1, 1, 2, 3))):
        width, height = rng.randint(8, 96), rng.randint(8, 96)
        chunks = [db.info(width, height, dpi=rng.choice((72, 150, 300, 600)))]
        kind = rng.randrange(4)
        if kind == 1:
            color = (rng.randrange(256), rng.randrange(256), rng.randrange(256))
            chunks.append(db.background(color, width, height))
        elif kind == 2:
            chunks.append(db.black_and_white(width, height))
        elif kind == 3:
            chunks.append(db.chunk(b"BGjp", _page(rng, seeds)))
        pages.append(db.page(*chunks))
    return db.document(pages)


# Champs visés (décalage depuis le nom du bloc, largeur) : dimensions et
# résolution d'INFO, nombre de pages et positions de DIRM, taille des blocs
_DJVU_FIELDS = {b"INFO": [(4, 4), (8, 2), (10, 2), (14, 2)],
                b"DIRM": [(4, 4), (9, 2), (11, 4), (15, 4)],
                b"BGjp": [(4, 4)],
                b"FORM": [(4, 4)]}


def mutate_djvu(rng, data):
    """Champs des blocs INFO, DIRM, BGjp et FORM (valeurs limites, ou petites
    valeurs), puis mutations aveugles. L'en-tête « AT&TFORM » et le type du
    document (octets 12 à 15) sont gardés, sauf la taille du bloc principal."""
    b = bytearray(data)
    fields = []
    for marker, offsets in _DJVU_FIELDS.items():
        pos = b.find(marker, 4)
        while pos >= 0:
            fields += [(pos + off, width) for off, width in offsets]
            pos = b.find(marker, pos + 1)
    for _i in range(rng.randint(0, 3)):
        if not fields:
            break
        pos, width = rng.choice(fields)
        if pos + width > len(b):
            continue
        value = rng.randrange(len(b) + 8) if rng.random() < 0.5 else rng.choice(INTERESTING)
        b[pos:pos + width] = (value & ((1 << (8 * width)) - 1)).to_bytes(width, "big")
    data = bytes(b)
    return mutate(rng, data, keep=16) if rng.random() < 0.6 else data


def check_djvu(app, rng, seeds, work):
    """Document DjVu abîmé, sous l'une de ses deux extensions : en plus de la
    lecture commune (pages rendues en PNG), la couverture de la Bibliothèque
    (DjvuBook.cover) ne lève qu'une erreur attendue et tient dans la taille
    demandée."""
    from modules.qt.djvu_book import DjvuBook
    data = mutate_djvu(rng, djvu_seed(rng, seeds))
    path = _write(work, rng.choice((".djvu", ".djv")), data)
    kind = _detect(app, path)
    if kind != "DJVU":
        return data, f"type {kind}"
    try:
        with DjvuBook(path) as book:
            cover = book.cover(120, 160)
    except Exception as e:  # noqa: BLE001
        # Aperçu de la Bibliothèque : pas de couverture, journal des erreurs
        # si inattendue
        if not _expected(e):
            app.unexpected.append(e)
        cover = None
    except BaseException as e:  # noqa: BLE001
        raise Finding(f"DjvuBook lève {type(e).__name__}: {e}") from e
    if cover is not None and (cover.width > 120 or cover.height > 160):
        raise Finding(f"couverture de {cover.width}x{cover.height} pour 120x160 demandés")
    _check_first_page(app, path)
    return _read_like_the_loader(app, data, path, kind)


def _expected(exc):
    from modules.qt import error_log
    return error_log.is_expected_error(exc)


def check_7z(app, rng, seeds, work, job, cache):
    if not cache or rng.random() < 0.05:
        cache.append(seven_seed(app, rng, seeds, work))
        del cache[:-6]
    data = mutate(rng, rng.choice(cache), keep=6 if rng.random() < 0.85 else 0)
    path = _write(work, ".cb7", data)
    kind = _detect(app, path)
    if kind != "CB7":
        return data, f"type {kind}"
    result = _read_like_the_loader(app, data, path, kind)
    left = job.leftover_children()
    if left:
        raise Finding(f"programmes encore en vie 3 s après la lecture : {left}")
    return result


def check_rar(app, rng, seeds, work, job):
    data = rar_seed(rng, seeds)
    data = mutate(rng, data, keep=7 if rng.random() < 0.85 else 0)
    path = _write(work, ".cbr", data)
    kind = _detect(app, path)
    if kind != "CBR":
        return data, f"type {kind}"
    result = _read_like_the_loader(app, data, path, kind)
    left = job.leftover_children()
    if left:
        raise Finding(f"programmes encore en vie 3 s après la lecture : {left}")
    return result


# --- Enchaînement ouverture -> enregistrement -> relecture ---------------------------

def check_chain(app, rng, seeds, work):
    """Archive abîmée lue comme à l'ouverture (create_page_entry, noms TAR
    par tar_entry_name), puis enregistrée comme un document
    (utils.cbz_members, converted_cbz.write_cbz avec taille prévue et
    relecture complète), et
    rouverte : une page sans données n'est jamais omise en silence
    (MissingPageDataError), le CBZ écrit rend les mêmes noms et les mêmes
    octets, aucun temporaire ne reste à côté."""
    from modules.qt import converted_cbz
    from modules.qt.archive_members import open_archive
    from modules.qt.utils import MissingPageDataError, cbz_members, estimate_cbz_size
    use_tar = rng.random() < 0.4
    if use_tar:
        data = mutate_tar(rng, tar_seed(rng, seeds))
    else:
        data = mutate_zip(rng, zip_seed(rng, seeds))
    path = _write(work, ".cbt" if use_tar else ".cbz", data)
    entries = []
    try:
        # Lecteur commun, comme LoadWorker._read_members
        with open_archive(path, "CBT" if use_tar else "CBZ") as archive:
            for member in archive.files():
                entry, _msg = app.create_page_entry(member.name, lambda m=member: archive.read(m))
                entries.append(entry)
    except Exception:  # noqa: BLE001
        return data, "archive refusée"
    if not entries:
        return data, "aucune page"
    out = os.path.join(work, "sortie.cbz")
    if os.path.exists(out):
        os.remove(out)
    before = set(os.listdir(work))
    try:
        members = cbz_members(entries)
    except MissingPageDataError:
        if all(e.get("bytes") is not None for e in entries):
            raise Finding("MissingPageDataError alors que toutes les pages ont des données")
        return data, "enregistrement refusé (page sans données)"
    if any(e.get("bytes") is None for e in entries):
        raise Finding("page sans données acceptée à l'enregistrement")
    try:
        # Taille prévue, comme les enregistrements des panneaux : place libre
        # vérifiée avant l'écriture (check_free_space)
        with converted_cbz.write_cbz(out, reread=True, needed=estimate_cbz_size(entries)) as cbz:
            for name, entry in members:
                cbz.writestr(name, entry["bytes"])
            cbz.expected_count = len(members)
    except Exception as e:  # noqa: BLE001
        raise Finding(f"enregistrement lève {type(e).__name__}: {e} ; noms {[n for n, _e in members]!a}") from e
    left = set(os.listdir(work)) - before - {"sortie.cbz"}
    if left:
        raise Finding(f"temporaire resté à côté du CBZ : {left!a}")
    with app.names.open_zip(out) as written:
        got = [(info.filename, written.read(info)) for info in written.infolist()]
    expected = [(name, entry["bytes"]) for name, entry in members]
    if got != expected:
        diff = [(a[0], b[0], a[1] == b[1]) for a, b in zip(expected, got) if a != b][:5]
        raise Finding(f"CBZ relu différent : {len(got)} membres pour {len(expected)}, {diff!a}")
    return data, f"{len(members)} fichiers enregistrés"


# --- Archives mal nommées (extension qui ne correspond pas au format réel) -----------

_ARCHIVE_EXTS = (".cbz", ".cbr", ".cb7", ".cbt", ".zip")


def check_misnamed(app, rng, seeds, work):
    """Archive abîmée (ZIP, TAR nu ou compressé, livre MOBI, document DjVu, RAR) sous une extension
    d'archive tirée au hasard, passée par la détection, la Bibliothèque et le
    renommage :
    - misnamed_archives.misnamed_real_kind ne lève jamais et rend le format de
      detect_archive_type quand il diffère de celui de l'extension, None sinon ;
    - misnamed_archives.check_extension (lot « Vérifier les extensions ») ne
      lève jamais et lit le même format que detect_archive_type quand celui-ci
      en reconnaît un ;
    - LibraryDB.scan et find_misnamed ne lèvent jamais et signalent exactement
      ce fichier quand il est mal nommé ;
    - rename_to_real_format ne lève jamais (hors refus du système) : le
      fichier prend l'extension de son format réel avec son contenu intact,
      un fichier déjà présent sous ce nom n'est jamais écrasé, et la ligne de
      la base (LibraryDB.rename_file) garde son identifiant."""
    import gzip
    from modules.qt import library_db, misnamed_archives
    from modules.qt.archive_members import kind_from_extension
    choice = rng.random()
    if choice < 0.4:
        data = mutate_zip(rng, zip_seed(rng, seeds))
    elif choice < 0.7:
        data = mutate_tar(rng, tar_seed(rng, seeds))
        if rng.random() < 0.5:
            data = gzip.compress(data)
    elif choice < 0.78:
        data = mutate_mobi(rng, mobi_seed(rng, seeds, work))
    elif choice < 0.85:
        data = mutate_djvu(rng, djvu_seed(rng, seeds))
    else:
        data = mutate(rng, rar_seed(rng, seeds), keep=7 if rng.random() < 0.85 else 0)
    ext = rng.choice(_ARCHIVE_EXTS)
    lib = os.path.join(work, "biblio")
    shutil.rmtree(lib, ignore_errors=True)
    os.makedirs(lib)
    # Entrée gardée par le superviseur si elle bloque ou plante le process
    _write(work, ext, data)
    path = os.path.join(lib, "Aaaa" + ext)
    with open(path, "wb") as f:
        f.write(data)

    try:
        real = misnamed_archives.misnamed_real_kind(path)
    except BaseException as e:  # noqa: BLE001
        raise Finding(f"misnamed_real_kind lève {type(e).__name__}: {e}") from e
    detected = _detect(app, path)
    expected = None if detected in (None, kind_from_extension(path)) else detected
    if real != expected:
        raise Finding(f"misnamed_real_kind rend {real} pour {ext} ({detected} détecté)")
    try:
        check = misnamed_archives.check_extension(path)
    except BaseException as e:  # noqa: BLE001
        raise Finding(f"check_extension lève {type(e).__name__}: {e}") from e
    if check is None or (detected is not None and check.real_kind != detected):
        raise Finding(f"check_extension rend {check!a} pour {ext} ({detected} détecté)")

    db_path = os.path.join(work, "biblio.mvdb")
    for old in (db_path, db_path + ".old"):
        if os.path.exists(old):
            os.remove(old)
    db = library_db.LibraryDB.create(db_path, lib)
    try:
        try:
            reported = [(os.path.basename(p), k) for p, k in db.scan()["misnamed"]]
            found = [(os.path.basename(p), k) for p, k in db.find_misnamed()]
        except Exception as e:  # noqa: BLE001
            raise Finding(f"Bibliothèque : {type(e).__name__}: {e}") from e
        wanted = [("Aaaa" + ext, real)] if real else []
        if reported != wanted or found != wanted:
            raise Finding(f"Bibliothèque : scan {reported!a}, vérification {found!a}, attendu {wanted!a}")
        if real is None:
            return data, f"bien nommée ou format inconnu ({detected})"

        # Extension du format réel (un livre MOBI : .azw3 ou .mobi selon son
        # contenu), lue avant le renommage
        real_ext = misnamed_archives.real_extension(path, real)
        # Fichier d'un autre programme déjà sous le nom corrigé, une fois sur deux
        target = os.path.join(lib, "Aaaa" + real_ext)
        other = b"autre BD"
        if rng.random() < 0.5:
            with open(target, "wb") as f:
                f.write(other)
        old_id = db.get_by_filepath(path)["id"]
        try:
            new_path = misnamed_archives.rename_to_real_format(path, real)
        except OSError:
            return data, "renommage refusé par le système"
        except Exception as e:  # noqa: BLE001
            raise Finding(f"rename_to_real_format lève {type(e).__name__}: {e}") from e
        if os.path.exists(path) or not os.path.exists(new_path):
            raise Finding(f"renommage incomplet : {os.listdir(lib)!a}")
        if not new_path.lower().endswith(real_ext):
            raise Finding(f"extension du nouveau nom {new_path!a} pour {real}")
        with open(new_path, "rb") as f:
            if f.read() != data:
                raise Finding("contenu changé par le renommage")
        if os.path.exists(target) and new_path != target:
            with open(target, "rb") as f:
                if f.read() != other:
                    raise Finding("fichier déjà présent sous le nom corrigé écrasé")
        if not db.rename_file(path, new_path):
            raise Finding("ligne de la base introuvable pour le fichier renommé")
        row = db.get_by_filepath(new_path)
        if row is None or row["id"] != old_id:
            raise Finding("ligne de la base recréée au lieu d'être gardée")
        if misnamed_archives.misnamed_real_kind(new_path) is not None:
            raise Finding(f"{os.path.basename(new_path)!a} toujours mal nommé après renommage")
        return data, f"{ext} renommé ({real})"
    finally:
        db.close()


# --- ComicInfo.xml ------------------------------------------------------------------

_XML_TEXTS = ["Aaaa", "", "  ", "Bbbb Cccc", "é à ç", "\U0001F600", "‮Aaaa", "é", "a&amp;b",
              "&lt;x&gt;", "&#233;", "&#x1F600;", "<![CDATA[<b>&]]>", "x]]&gt;y", "1.5", "-3",
              "ligne\nligne", "tab\there", "　", "&quot;'", "&#13;", "https://aaaa.example/?a=1&amp;b=2"]
_XML_TAGS = ["Title", "Series", "Number", "Summary", "Writer", "Web", "Notes", "PageCount", "Year",
             "Genre", "Tags", "LanguageISO", "Manga", "Inconnu", "x:Autre", "Aaaa_Bbbb"]
_XML_ATTRS = [('xmlns:xsi', 'http://www.w3.org/2001/XMLSchema-instance'),
              ('xmlns:xsd', 'http://www.w3.org/2001/XMLSchema'), ('xmlns', 'http://aaaa.example/ci'),
              ('note', 'a&gt;b'), ('note2', "c'd"), ('autre', '&lt;&amp;&quot;'), ('saut', 'x&#10;y'),
              ('uni', 'é\U0001F600'), ('xsi:nil', 'true')]


def _xml_attrs(rng, pool, count):
    picked = rng.sample(pool, min(count, len(pool)))
    quote = rng.choice(('"', "'"))
    escaped = "&quot;" if quote == '"' else "&apos;"
    return "".join(f" {k}={quote}{v.replace(quote, escaped)}{quote}" for k, v in picked)


def _xml_element(rng, depth):
    tag = rng.choice(_XML_TAGS)
    if tag.startswith("x:"):
        attrs = ' xmlns:x="http://aaaa.example/x"'
    else:
        attrs = _xml_attrs(rng, [("a", "1"), ("b", "&lt;2&gt;"), ("c", "é")], rng.randint(0, 2))
    if depth < 2 and rng.random() < 0.25:
        inner = "".join(_xml_element(rng, depth + 1) + rng.choice(("", " ", "\n", "queue"))
                        for _i in range(rng.randint(1, 3)))
        return f"<{tag}{attrs}>{rng.choice(('', 'texte', ' '))}{inner}</{tag}>"
    if rng.random() < 0.1:
        return f"<{tag}{attrs}/>"
    return f"<{tag}{attrs}>{rng.choice(_XML_TEXTS)}</{tag}>"


def xml_seed(rng):
    parts = []
    if rng.random() < 0.3:
        parts.append(f"<!-- <ComicInfo ancien='1'> {rng.choice(_XML_TEXTS)} -->")
    if rng.random() < 0.2:
        parts.append("<?outil version='1'?>")
    children = []
    for _i in range(rng.randint(0, 6)):
        children.append(_xml_element(rng, 0))
        if rng.random() < 0.15:
            children.append("<!-- note -->")
    if rng.random() < 0.5:
        extras = ("", ' Type="FrontCover"', ' DoublePage="True"', ' Bookmark="é&amp;"')
        pages = "".join(f'<Page Image="{i}" ImageSize="{rng.randrange(10 ** 6)}"{rng.choice(extras)}/>'
                        for i in range(rng.randint(0, 4)))
        children.append(f"<Pages>{pages}</Pages>")
    if rng.random() < 0.2:
        children.append('<MosaicViewTrace date="2026-01-01" url="https://aaaa.example/?a=1&amp;b=2"/>')
    sep = rng.choice(("", "\n", "\r\n", "\n  "))
    root_attrs = _xml_attrs(rng, _XML_ATTRS, rng.randint(0, 3))
    if not children and rng.random() < 0.5:
        root = f"<ComicInfo{root_attrs}/>"
    else:
        root = f"<ComicInfo{root_attrs}>{sep}{sep.join(children)}{sep}</ComicInfo>"
    text = "".join(parts) + root
    encoding = rng.choice(("utf-8", "utf-8", "utf-8-sig", "utf-16", "iso-8859-1", None))
    if encoding is None:
        return text.encode("utf-8")
    declared = {"utf-8-sig": "utf-8"}.get(encoding, encoding)
    try:
        return (f'<?xml version="1.0" encoding="{declared}"?>' + text).encode(encoding)
    except UnicodeEncodeError:
        return ('<?xml version="1.0" encoding="utf-8"?>' + text).encode("utf-8")


def _canonical(elem, top=False):
    """Contenu d'un élément tel que la réécriture doit le garder : balise,
    attributs, texte d'une feuille (fins de ligne normalisées comme le fait
    tout lecteur XML), texte non blanc d'un élément à sous-éléments, et
    sous-éléments avec leur texte de queue non blanc. Ne sont pas gardés
    (choix de la réécriture) : commentaires et instructions de traitement,
    texte direct de <ComicInfo> et queue de ses enfants, texte de <Pages> et
    de <MosaicViewTrace> (balises de MosaicView, réécrites à leur façon)."""
    def norm(text):
        return (text or "").replace("\r\n", "\n").replace("\r", "\n")
    children = [c for c in elem if isinstance(c.tag, str)]
    if elem.tag == "Pages":
        # Liste des pages, régénérée par MosaicView : seuls comptent les
        # attributs de chaque page (toute balise y est réécrite en <Page>)
        return ("Pages", sorted(elem.attrib.items()), [sorted(c.attrib.items()) for c in children])
    if top or elem.tag == "MosaicViewTrace":
        text = None
    elif children:
        text = norm(elem.text).strip()
    else:
        text = norm(elem.text)
    # Racine : toujours réécrite en <ComicInfo>, quel que soit son nom
    return ("ComicInfo" if top else elem.tag, sorted(elem.attrib.items()), text,
            [(_canonical(c), None if top else norm(c.tail).strip()) for c in children])


def check_xml(app, rng, work):
    from modules.qt import comic_info
    data = xml_seed(rng)
    if rng.random() < 0.25:
        data = mutate(rng, data)
    _write(work, ".xml", data)
    try:
        comic_info.parse_comic_info_xml(data)
    except BaseException as e:  # noqa: BLE001
        raise Finding(f"parse_comic_info_xml lève {type(e).__name__}: {e}") from e
    try:
        # Comme l'application : version réparée si le parseur durci le
        # refuse, et balise <ComicInfo> reprise des bytes réellement lus
        root, source = comic_info._comic_tree(data)
    except Exception:  # noqa: BLE001
        return data, "illisible"
    repaired = source is not comic_info._as_bytes(data)
    if repaired:
        bad = _repaired_xml_problem(source)
        if bad:
            raise Finding(f"version réparée dangereuse ({bad}) : {source[:300]!a}")
    try:
        out = comic_info._serialize_comic_xml(root, source)
    except Exception as e:  # noqa: BLE001
        raise Finding(f"réécriture lève {type(e).__name__}: {e}") from e
    try:
        back = comic_info._comic_fromstring(out)
    except Exception as e:  # noqa: BLE001
        raise Finding(f"ComicInfo.xml réécrit illisible ({e}) : {out[:300]!a}") from e
    if root.tag != "ComicInfo":
        # Racine d'un autre nom : réécrite en <ComicInfo> sans ses attributs
        # (_comic_info_open_tag ne reprend que ceux d'une vraie <ComicInfo>)
        root.attrib.clear()
    # Noms qu'UTF-8 ne peut pas porter (comic_info._writable_name) : omis
    for elem in list(root.iter()):
        for key in [k for k in elem.attrib if not comic_info._writable_name(k)]:
            del elem.attrib[key]
        for child in [c for c in elem if isinstance(c.tag, str) and not comic_info._writable_name(c.tag)]:
            elem.remove(child)
    if _canonical(back, top=True) != _canonical(root, top=True):
        raise Finding(f"contenu changé à la réécriture : {_canonical(root, top=True)!a} -> "
                      f"{_canonical(back, top=True)!a}")
    if comic_info._serialize_comic_xml(back, out) != out:
        raise Finding("seconde réécriture différente de la première")
    return data, "réparé puis réécrit" if repaired else "réécrit"


def _repaired_xml_problem(clean):
    """Ce que la version réparée d'un ComicInfo.xml (comic_info._repaired_comic_xml)
    ne doit jamais contenir : une DTD ou une déclaration d'entité (refusées
    par le parseur durci), une référence d'entité non prédéfinie."""
    if b"<!DOCTYPE" in clean or b"<!ENTITY" in clean:
        return "DTD"
    import re as _re
    for ref in _re.findall(rb"&([A-Za-z_][\w.-]*);", clean):
        if ref not in (b"amp", b"lt", b"gt", b"quot", b"apos"):
            return f"entité {ref!a}"
    return None


# --- PDF ----------------------------------------------------------------------------

def pdf_engine(in_q, out_send):
    """Process du moteur PDF : la vraie fonction _pdf_persistent_process de
    pdf_loading_qt.py (qui importe Qt), extraite par ast_loader, avec les
    réglages de Pillow de MosaicView.py, que le process de l'application
    reçoit aussi (spawn)."""
    sys.path[:0] = [REPO, os.path.join(REPO, "tests")]
    import ast_loader
    from PIL import Image
    from modules.qt import archive_names
    from modules.qt.error_log import logged_child_process
    from modules.qt.pdf_page_images import image_damage, original_images, page_resolution, raw_page_image
    Image.MAX_IMAGE_PIXELS = 500_000_000
    archive_names.restrict_pillow_formats()
    ns = ast_loader.load(
        "pdf_loading_qt.py",
        {"_pdf_persistent_process", "pdf_image_ext", "_send_page_error", "_send_request_error",
         "_CHANNEL_CLOSED", "_JPEG_TOO_LARGE_MARK"},
        logged_child_process=logged_child_process, page_resolution=page_resolution,
        image_damage=image_damage,
        original_images=original_images, raw_page_image=raw_page_image)
    ns["_pdf_persistent_process"](in_q, out_send)


def pdf_seed(rng, seeds):
    import pymupdf as fitz
    doc = fitz.open()
    pictures = [d for ext, d in seeds if ext in (".jpg", ".png")]
    for _i in range(rng.randint(1, 3)):
        width, height = rng.choice(((595, 842), (300, 500), (842, 595), (100, 100)))
        page = doc.new_page(width=width, height=height)
        kind = rng.randrange(4)
        if kind in (0, 2):
            page.insert_text((20, 40), "Aaaa Bbbb", fontsize=rng.choice((8, 12, 30)))
        if kind in (1, 2, 3):
            rect = page.rect if kind == 1 else fitz.Rect(10, 10, width / 2, height / 2)
            page.insert_image(rect, stream=rng.choice(pictures))
        if rng.random() < 0.2:
            page.set_rotation(rng.choice((90, 180, 270)))
    kwargs = {"garbage": rng.choice((0, 1, 3)), "deflate": rng.random() < 0.5}
    if rng.random() < 0.15:
        kwargs.update(encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw="Aaaa",
                      user_pw=rng.choice(("", "", "Bbbb")))
    data = doc.tobytes(**kwargs)
    doc.close()
    return data


class PdfEngine:
    """Process du moteur, lancé comme _spawn_pdf_process et gardé tant qu'il
    vit, comme le process préchauffé de l'application."""

    def __init__(self, app):
        self.app, self.proc = app, None

    def ensure(self):
        if self.proc is not None and self.proc.is_alive():
            return
        self.stop()
        import multiprocessing
        ctx = multiprocessing.get_context("spawn")
        self.in_q = ctx.Queue()
        self.recv, send = ctx.Pipe(duplex=False)
        self.proc = ctx.Process(target=pdf_engine, args=(self.in_q, send), daemon=True)
        self.proc.start()
        send.close()

    def read(self):
        return self.app.read_pdf_message(self.recv, self.proc, PDF_SILENCE_SECONDS)

    def stop(self):
        if self.proc is not None:
            if self.proc.is_alive():
                self.proc.kill()
            self.proc.join(5)
        self.proc = None


def _pdf_run(app, engine, request, complete):
    """Envoie `request` et lit la réponse jusqu'à son dernier message. Rend
    l'issue. complete : chaque page 0..n-1 doit être rendue ou signalée.

    Un constat levé au milieu de la réponse arrête le moteur : il continuerait
    sinon d'envoyer la fin de cette réponse, lue comme le début de celle de
    l'entrée suivante, et de garder ouvert le fichier de cette entrée, que
    _write ne pourrait plus remplacer (faux constats en cascade)."""
    engine.ensure()
    try:
        return _pdf_read(app, engine, request, complete)
    except Finding:
        engine.stop()
        raise


def _pdf_read(app, engine, request, complete):
    engine.in_q.put(request)
    first = engine.read()
    if first is None:
        engine.stop()
        raise Finding(f"moteur PDF muet {PDF_SILENCE_SECONDS} s après {request[0]}")
    if first[0] == "process_stopped":
        return "moteur arrêté (plantage natif)"
    if first[0] in ("error", "password_error", "empty_pdf", "no_images"):
        return first[0]
    if first[0] == "batch_ready":
        return first
    if first[0] != "total":
        raise Finding(f"premier message inattendu {first[0]!a}")
    total, seen = first[1], []
    while True:
        msg = engine.read()
        if msg is None:
            engine.stop()
            raise Finding(f"moteur PDF muet {PDF_SILENCE_SECONDS} s au milieu de {request[0]}")
        kind = msg[0]
        if kind == "process_stopped":
            return "moteur arrêté (plantage natif)"
        if kind in ("page", "page_error", "merge_page"):
            seen.append(msg)
            if kind != "page_error" and len(msg) > 2 and isinstance(msg[2], bytes):
                ext = app.pdf_image_ext(msg[2])
                entry = app.entries.create_entry("p" + ext, msg[2], app.names.IMAGE_EXTS)
                rendered = request[0] in ("run", "run_merge") and len(request) > 2 and request[2] > 0
                if entry["is_corrupted"] and rendered:
                    raise Finding(f"page rendue illisible : {entry['corruption_reason']}")
        elif kind in ("progress", "scan_progress"):
            continue
        elif kind == "page_damaged":
            # Annonce d'une page dont une image est abîmée mais rendue quand
            # même (ouverture, fusion) : la page elle-même suit
            continue
        elif kind in ("done", "no_images", "error"):
            if complete and kind == "done":
                # Numéro de page : celui du message, ou celui du nom de fichier
                # d'une page de fusion (« NEW-page_0001.jpg » : page 0)
                pages = sorted(m[1] if m[0] != "merge_page" else int(m[1].rsplit("_", 1)[1][:4]) - 1
                               for m in seen)
                if pages != list(range(total)):
                    raise Finding(f"pages reçues {pages} pour {total} pages, sans erreur signalée")
            return f"{kind} ({len(seen)} messages de page)"
        else:
            raise Finding(f"message inattendu {kind!a}")


def check_pdf(app, rng, seeds, work, engine, probe):
    from modules.qt import pdf_probe
    data = pdf_seed(rng, seeds)
    if rng.random() < 0.9:
        data = mutate(rng, data, keep=5 if rng.random() < 0.85 else 0)
    path = _write(work, ".pdf", data)
    # Accès courts (Bibliothèque, import de métadonnées en lot)
    for request in (("count", path), ("cover", path)):
        status, _result = probe.call(request, timeout=PDF_SILENCE_SECONDS)
        if status == pdf_probe.TIMEOUT:
            raise Finding(f"PdfProbe sans réponse en {PDF_SILENCE_SECONDS} s ({request[0]})")
    mode = rng.randrange(5)
    if mode == 0:
        outcome = _pdf_run(app, engine, ("run", path, rng.choice((0, 0, 72, 150))), True)
    elif mode == 1:
        outcome = _pdf_run(app, engine, ("run_images", path, rng.random() < 0.5), False)
    elif mode == 2:
        outcome = _pdf_run(app, engine, ("run_merge", path, rng.choice((0, 72)), "NEW-"), True)
    elif mode == 3:
        ready = _pdf_run(app, engine, ("batch_open", path), False)
        if isinstance(ready, tuple) and ready[1] is not None:
            names = [f"{i + 1:04d}.jpg" for i in range(ready[1])]
            engine.in_q.put(("batch_convert", names))
            total = ready[1]
            pages = []
            while True:
                msg = engine.read()
                if msg is None:
                    engine.stop()
                    raise Finding(f"moteur PDF muet {PDF_SILENCE_SECONDS} s pendant batch_convert")
                if msg[0] in ("batch_page", "page_error"):
                    pages.append(msg)
                elif msg[0] in ("done", "error", "process_stopped"):
                    if msg[0] == "done" and len(pages) != total:
                        raise Finding(f"{len(pages)} pages reçues pour {total} pages en lot")
                    outcome = msg[0]
                    break
        else:
            outcome = f"batch_open : {ready if isinstance(ready, str) else 'mot de passe'}"
    else:
        engine.ensure()
        engine.in_q.put(("preopen", path))
        first = engine.read()
        if first is None:
            engine.stop()
            raise Finding("moteur PDF muet après preopen")
        if first[0] == "preopen_ok":
            outcome = _pdf_run(app, engine, ("run_opened", rng.choice((0, 72))), True)
        else:
            outcome = f"preopen : {first[0]}"
    return data, outcome if isinstance(outcome, str) else str(outcome)[:40]


# --- process de travail -------------------------------------------------------------

def _warm_up_pdf(app, seeds, work, engine, probe, seed):
    """Démarre PdfProbe et le moteur PDF sur un PDF sain, rendu à la plus haute
    résolution des entrées, avant la mesure du départ de mémoire."""
    path = _write(work, ".pdf", pdf_seed(random.Random(f"{seed}:pdf:depart"), seeds))
    for request in (("count", path), ("cover", path)):
        probe.call(request, timeout=PDF_SILENCE_SECONDS)
    _pdf_run(app, engine, ("run", path, 150), True)


def worker(target, seed, start, seconds, outdir):
    job = MemoryJob(MEMORY_LIMIT_MB)
    app = load_app()
    # Dossier fixe, jamais vidé par le process de travail : l'entrée en cours
    # y reste quand il bloque ou plante, le superviseur la recopie
    work = os.path.join(outdir, f"w_{target}")
    os.makedirs(work, exist_ok=True)
    seeds = image_seeds()
    cache = []
    engine = probe = None
    if target == "pdf":
        from modules.qt.pdf_probe import PdfProbe
        engine, probe = PdfEngine(app), PdfProbe(timeout=PDF_SILENCE_SECONDS)
        _warm_up_pdf(app, seeds, work, engine, probe, seed)
    # Limite et alerte comptées au-dessus de ce départ : les process PDF
    # démarrés occupent à eux seuls environ 600 Mo, qu'une limite de 1 Go au
    # total ne laisserait presque plus aux entrées
    baseline = job.peak_mb()
    job.set_limit(baseline + MEMORY_LIMIT_MB)
    end = time.monotonic() + seconds
    index = start
    while time.monotonic() < end:
        rng = random.Random(f"{seed}:{target}:{index}")
        print(f"I {index}", flush=True)
        t0 = time.monotonic()
        del app.unexpected[:]
        try:
            if target == "images":
                _data, outcome = check_image(app, rng, seeds, work)
            elif target == "zip":
                _data, outcome = check_zip(app, rng, seeds, work)
            elif target == "tar":
                _data, outcome = check_tar(app, rng, seeds, work)
            elif target == "mobi":
                _data, outcome = check_mobi(app, rng, seeds, work)
            elif target == "djvu":
                _data, outcome = check_djvu(app, rng, seeds, work)
            elif target == "7z":
                _data, outcome = check_7z(app, rng, seeds, work, job, cache)
            elif target == "rar":
                _data, outcome = check_rar(app, rng, seeds, work, job)
            elif target == "xml":
                _data, outcome = check_xml(app, rng, work)
            elif target == "chaine":
                # Une entrée sur trois : archive mal nommée (détection,
                # Bibliothèque, renommage)
                if rng.random() < 1 / 3:
                    _data, outcome = check_misnamed(app, rng, seeds, work)
                else:
                    _data, outcome = check_chain(app, rng, seeds, work)
            else:
                _data, outcome = check_pdf(app, rng, seeds, work, engine, probe)
        except Finding as f:
            # Copie faite ici : l'entrée suivante remplacera celle-ci avant
            # que le superviseur lise ce constat
            kept = _keep_input(outdir, target, index)
            print("F " + json.dumps({"i": index, "msg": str(f), "tb": traceback.format_exc(limit=8),
                                     "file": kept}), flush=True)
            outcome = "échec"
        elapsed = time.monotonic() - t0
        print("R " + json.dumps({"i": index, "outcome": outcome, "s": round(elapsed, 2),
                                 "unexpected": [f"{type(e).__module__}.{type(e).__name__}: {str(e)[:120]}"
                                                for e in app.unexpected]}), flush=True)
        peak = job.peak_mb()
        if peak - baseline > MEMORY_ALERT_MB:
            print("M " + json.dumps({"i": index, "mb": round(peak - baseline), "base": round(baseline)}),
                  flush=True)
            return 3
        index += 1
    if engine is not None:
        engine.stop()
        probe.shutdown()
    return 0


# --- campagne -------------------------------------------------------------------------

def _keep_input(outdir, target, index):
    """Copie de l'entrée en cours du process de travail, sous son numéro."""
    work = os.path.join(outdir, f"w_{target}")
    for name in os.listdir(work) if os.path.isdir(work) else ():
        if name.startswith("entree"):
            kept = os.path.join(outdir, f"{target}_{index}{os.path.splitext(name)[1]}")
            shutil.copyfile(os.path.join(work, name), kept)
            return kept
    return None


RESULTS = os.path.join(REPO, "fuzz", "resultats", "fichiers")
WORK_PREFIX = "MosaicView_fuzz_fichiers_"
KILLED_RUN_AGE = 2 * 3600


def _remove_killed_runs_dirs():
    """Dossiers de travail de plus de deux heures laissés par une campagne
    tuée, dont la fin (qui les supprime) n'a pas été exécutée ; jamais un plus
    récent, qui peut être celui d'une campagne en cours."""
    root = tempfile.gettempdir()
    limit = time.time() - KILLED_RUN_AGE
    for name in os.listdir(root):
        path = os.path.join(root, name)
        try:
            if name.startswith(WORK_PREFIX) and os.path.isdir(path) and not os.path.islink(path) \
                    and os.path.getmtime(path) < limit:
                shutil.rmtree(path, ignore_errors=True)
        except OSError:
            continue  # dossier disparu ou illisible : repris au lancement suivant


def _clear_results():
    """Résultats de la campagne précédente supprimés, et fuzz/resultats/ avec
    eux s'il ne contient plus rien."""
    shutil.rmtree(RESULTS, ignore_errors=True)
    try:
        os.rmdir(os.path.dirname(RESULTS))
    except OSError:
        pass  # sans conséquence : dossier absent, ou résultats de fuzz_names.py encore présents


def campaign(targets, seed, seconds):
    """Campagne dans un dossier de travail neuf, toujours supprimé à la fin :
    seuls le rapport et les entrées en cause en sortent, s'il y a des constats."""
    _remove_killed_runs_dirs()
    _clear_results()
    outdir = tempfile.mkdtemp(prefix=WORK_PREFIX)
    try:
        return _campaign(targets, seed, seconds, outdir)
    finally:
        shutil.rmtree(outdir, ignore_errors=True)


def _campaign(targets, seed, seconds, outdir):
    env = dict(os.environ, APPDATA=os.path.join(outdir, "appdata"), PYTHONIOENCODING="utf-8")
    findings, totals = [], {}
    for target in targets:
        hang = PDF_HANG_SECONDS if target == "pdf" else HANG_SECONDS
        # Entrée lente : au-delà de ce délai (PDF : lancement du moteur compris)
        slow = 10 if target == "pdf" else 5
        start, deadline = 0, time.monotonic() + seconds
        stats = {"entrées": 0, "issues": {}, "inattendues": {}, "lentes": 0, "max_s": 0.0}
        totals[target] = stats
        while time.monotonic() < deadline - 1:
            cmd = [sys.executable, "-I", os.path.abspath(__file__), "--travail", target, str(seed), str(start),
                   str(deadline - time.monotonic()), outdir]
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
                                    creationflags=subprocess.CREATE_NO_WINDOW)
            lines = []
            stderr_tail = []
            threading.Thread(target=lambda: stderr_tail.extend(proc.stderr.read().decode("utf-8", "replace")
                                                               .splitlines()[-15:]), daemon=True).start()

            def pump():
                for raw in proc.stdout:
                    lines.append(raw.decode("utf-8", "replace").rstrip("\n"))
            reader = threading.Thread(target=pump, daemon=True)
            reader.start()
            current, seen, last_change = start, 0, time.monotonic()
            while proc.poll() is None:
                time.sleep(0.2)
                if len(lines) != seen:
                    seen, last_change = len(lines), time.monotonic()
                if time.monotonic() - last_change > hang:
                    proc.kill()
                    break
            proc.wait()
            reader.join(5)
            mem_alert = False
            for line in lines:
                kind, _sep, rest = line.partition(" ")
                if kind == "I":
                    current = int(rest)
                elif kind == "R":
                    r = json.loads(rest)
                    stats["entrées"] += 1
                    stats["issues"][r["outcome"]] = stats["issues"].get(r["outcome"], 0) + 1
                    for u in r["unexpected"]:
                        stats["inattendues"].setdefault(u.split(":")[0], (r["i"], u))
                    stats["max_s"] = max(stats["max_s"], r["s"])
                    if r["s"] > slow:
                        stats["lentes"] += 1
                        findings.append((target, r["i"], f"lente : {r['s']} s", None))
                    current = r["i"] + 1
                elif kind == "F":
                    f = json.loads(rest)
                    findings.append((target, f["i"], f["msg"] + "\n" + f["tb"], f["file"]))
                elif kind == "M":
                    m = json.loads(rest)
                    mem_alert = True
                    findings.append((target, m["i"], f"mémoire : pic de {m['mb']} Mo au-dessus du "
                                                     f"départ ({m['base']} Mo)",
                                     _keep_input(outdir, target, m["i"])))
            if proc.returncode == 0:
                break
            if not any(line.startswith("I ") for line in lines):
                print(f"le process de travail ne démarre pas : {' | '.join(stderr_tail)[-800:]}")
                return 2
            if not mem_alert:
                reason = f"bloquée plus de {hang} s" if time.monotonic() - last_change > hang else \
                    f"process arrêté (code {proc.returncode}) : {' | '.join(stderr_tail[-3:])[:300]}"
                findings.append((target, current, reason, _keep_input(outdir, target, current)))
            start = current + 1
        shutil.rmtree(os.path.join(outdir, f"w_{target}"), ignore_errors=True)
        print(f"{target} : {stats['entrées']} entrées, issues {stats['issues']}, "
              f"le plus long {stats['max_s']} s", flush=True)
        for kind, (i, text) in stats["inattendues"].items():
            print(f"  exception inattendue (journal des erreurs) {kind}, entrée {i} : {ascii(text)[:200]}")
    if not findings:
        print("0 constat")
        return 0
    os.makedirs(RESULTS)
    constats = []
    for t, i, m, k in findings:
        if k:
            # Entrée en cause sortie du dossier de travail, supprimé ensuite
            # (une même entrée peut être citée par deux constats)
            kept = os.path.join(RESULTS, os.path.basename(k))
            if os.path.exists(k):
                shutil.move(k, kept)
            k = kept
        constats.append({"cible": t, "entrée": i, "constat": m, "fichier": k})
    report = os.path.join(RESULTS, "rapport.json")
    with open(report, "w", encoding="utf-8") as f:
        json.dump({"graine": seed, "secondes": seconds, "totaux": totals, "constats": constats},
                  f, ensure_ascii=False, indent=1)
    print(f"{len(findings)} constats ; rapport et entrées en cause dans {RESULTS}")
    return 1


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--travail":
        target, seed, start, seconds, outdir = sys.argv[2:7]
        return worker(target, int(seed), int(start), float(seconds), outdir)
    parser = argparse.ArgumentParser(description="Fuzzing des images et archives abîmées de MosaicView")
    parser.add_argument("--secondes", type=float, default=60.0, help="durée par cible (60 par défaut)")
    parser.add_argument("--graine", type=int, default=None, help="rejouer une campagne (graine affichée)")
    parser.add_argument("--cibles", default=",".join(TARGETS), help="parmi " + ",".join(TARGETS))
    args = parser.parse_args()
    seed = args.graine if args.graine is not None else random.SystemRandom().randrange(10 ** 9)
    targets = [t for t in args.cibles.split(",") if t in TARGETS]
    print(f"graine {seed} (pour rejouer : --graine {seed})", flush=True)
    return campaign(targets, seed, args.secondes)


if __name__ == "__main__":
    sys.exit(main())
