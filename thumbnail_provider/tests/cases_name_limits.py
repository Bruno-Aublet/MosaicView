"""Archives aux noms démesurés : limites communes à MosaicView et à la DLL
(archive_names.MAX_NAMES_SIZE, MAX_TAR_HEADER_DATA, MAX_TAR_HEADER_CHAIN ;
kMaxNamesSize, kMaxTarHeaderData, kMaxTarHeaderChain de mv_limits.h), et
limites propres à la DLL (kMaxZipDirectory ; chemin que 7z.dll ne rend pas).
Juste en dessous d'une limite, la DLL donne la même couverture que MosaicView
(first_page) ; au-dessus d'une limite commune, ni miniature ni ouverture par
MosaicView ; au-dessus d'une limite propre à la DLL, pas de miniature. Les
noms ne sont faits que de lettres répétées : un TAR compressé ou une liste
compressée de 7z en annonce des dizaines de Mo pour quelques Ko.

Arguments : racine de MosaicView, dossier de sortie (vidé), chemin de la DLL
d'essai (build\\Release\\MosaicViewThumbnailsTest.dll)."""
import ctypes
import gzip
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tarfile
import zipfile

ROOT, OUT, DLL = sys.argv[1:4]
sys.path.insert(0, ROOT)
from PIL import Image  # noqa: E402

from modules.qt.archive_members import first_page  # noqa: E402
from modules.qt.archive_names import ArchiveListRefusedError  # noqa: E402

if os.path.isdir(OUT):
    shutil.rmtree(OUT)
os.makedirs(OUT)

MB = 1024 * 1024
NAMES_LIMIT = 32 * MB      # kMaxNamesSize
DIRECTORY_LIMIT = 64 * MB  # kMaxZipDirectory


def jpg(color):
    buf = io.BytesIO()
    Image.new("RGB", (60, 90), color).save(buf, "JPEG")
    return buf.getvalue()


PAGE = jpg((200, 30, 30))
COVER = jpg((30, 30, 200))


def long_name(i, length):
    """Nom de `length` octets, trié après la couverture « 0000.jpg »"""
    tail = f"{i + 1:05}.jpg"
    return "a" * (length - len(tail)) + tail


# (nom, chemin, attendu) : SAME = couverture de MosaicView ; REFUSED = archive
# refusée par MosaicView et pas de miniature ; DLL_ONLY = pas de miniature,
# limite propre à la DLL
SAME, REFUSED, DLL_ONLY = "same", "refused", "dll_only"
cases = []


def zip_case(name, count, name_length, expected, comment_length=0):
    path = os.path.join(OUT, name + ".cbz")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
        z.writestr("0000.jpg", COVER)
        for i in range(count):
            info = zipfile.ZipInfo(long_name(i, name_length))
            info.comment = b"c" * comment_length
            z.writestr(info, PAGE)
    cases.append((name, path, expected))


def tar_members(count, name_length):
    members = [("0000.jpg", COVER)]
    members += [(long_name(i, name_length), PAGE) for i in range(count)]
    return members


def write_tar(fileobj, members, global_headers=(), member_headers=None):
    for headers in global_headers:
        fileobj.write(tarfile.TarInfo._create_pax_generic_header(headers, tarfile.XGLTYPE, "utf-8"))
    tar_format = tarfile.PAX_FORMAT if member_headers else tarfile.GNU_FORMAT
    with tarfile.open(fileobj=fileobj, mode="w", format=tar_format) as t:
        for member_name, data in members:
            info = tarfile.TarInfo(member_name)
            info.size = len(data)
            if member_headers:
                info.pax_headers = dict(member_headers)
            t.addfile(info, io.BytesIO(data))


def tar_case(name, members, expected, compressed, global_headers=(), member_headers=None):
    path = os.path.join(OUT, name + ".cbt")
    if compressed:
        with gzip.open(path, "wb", compresslevel=9) as f:
            write_tar(f, members, global_headers, member_headers)
    else:
        with open(path, "wb") as f:
            write_tar(f, members, global_headers, member_headers)
    cases.append((name, path, expected))


def tar_block(info):
    return info.tobuf(format=tarfile.GNU_FORMAT)


def chain_case(name, count, expected):
    """CBT dont la page est précédée de `count` noms longs GNU à la suite"""
    out = bytearray()
    cover = tarfile.TarInfo("0000.jpg")
    cover.size = len(COVER)
    out += tar_block(cover) + COVER.ljust((len(COVER) + 511) // 512 * 512, b"\0")
    for i in range(count):
        data = f"{i + 1:05}.jpg".encode() + b"\0"
        info = tarfile.TarInfo("././@LongLink")
        info.size = len(data)
        info.type = tarfile.GNUTYPE_LONGNAME
        out += tar_block(info) + data.ljust(512, b"\0")
    page = tarfile.TarInfo("x.jpg")
    page.size = len(PAGE)
    out += tar_block(page) + PAGE.ljust((len(PAGE) + 511) // 512 * 512, b"\0") + b"\0" * 1024
    path = os.path.join(OUT, name + ".cbt")
    with open(path, "wb") as f:
        f.write(out)
    cases.append((name, path, expected))


def seven_case(name, count, depth, expected):
    """CB7 dont les pages sont rangées sous `depth` dossiers imbriqués de 200
    caractères : chaque chemin de 7z.dll fait alors environ 200 × depth
    caractères (2 octets chacun)."""
    base = os.path.join(OUT, name + "_src")
    os.makedirs(base)
    with open(os.path.join(base, "0000.jpg"), "wb") as f:
        f.write(COVER)
    deep = "\\\\?\\" + os.path.abspath(base)
    for level in range(depth):
        deep = os.path.join(deep, "b" * 199 + f"{level % 10}")
    os.makedirs(deep)
    for i in range(count):
        with open(os.path.join(deep, f"{i + 1:05}.jpg"), "wb") as f:
            f.write(PAGE)
    path = os.path.join(OUT, name + ".cb7")
    seven = os.path.join(ROOT, "7zip", "7z.exe")
    subprocess.run([seven, "a", "-t7z", "-mx9", "-r", os.path.abspath(path), "*"], cwd=base,
                   check=True, stdout=subprocess.DEVNULL)
    shutil.rmtree("\\\\?\\" + os.path.abspath(base))
    cases.append((name, path, expected))


# CBZ : noms, puis sommaire (commentaires des membres, limite propre à la DLL)
zip_case("zip_noms_sous_limite", 400, 60000, SAME)           # 24 Mo de noms
zip_case("zip_noms_au_dela", 600, 60000, REFUSED)            # 36 Mo
zip_case("zip_sommaire_au_dela", 1100, 20, DLL_ONLY, 65535)  # 72 Mo de commentaires

# CBT : non compressé, compressé, en-têtes PAX globaux, puis par membre
tar_case("tar_noms_sous_limite", tar_members(400, 60000), SAME, compressed=False)
tar_case("tar_noms_au_dela", tar_members(600, 60000), REFUSED, compressed=False)
tar_case("tgz_noms_sous_limite", tar_members(20, MB), SAME, compressed=True)   # 20 Mo
tar_case("tgz_noms_au_dela", tar_members(40, MB), REFUSED, compressed=True)    # 40 Mo
tar_case("tgz_pax_globaux_sous_limite", tar_members(3, 20),
         SAME, compressed=True,
         global_headers=[{f"cle{k}": "v" * (8 * MB)} for k in range(3)])       # 24 Mo
tar_case("tgz_pax_globaux_au_dela", tar_members(3, 20),
         REFUSED, compressed=True,
         global_headers=[{f"cle{k}": "v" * (12 * MB)} for k in range(3)])      # 36 Mo
# Un en-tête PAX de 6 Mo par membre (4 membres) : total des en-têtes étendus
tar_case("tgz_pax_membres_sous_limite", tar_members(3, 20), SAME, compressed=True,
         member_headers={"comment": "v" * (6 * MB)})                           # 24 Mo
tar_case("tgz_pax_membres_au_dela", tar_members(3, 20), REFUSED, compressed=True,
         member_headers={"comment": "v" * (9 * MB)})                           # 36 Mo
# En-tête étendu de plus de 16 Mo
tar_case("tgz_pax_entete_au_dela", tar_members(3, 20), REFUSED, compressed=True,
         member_headers={"comment": "v" * (17 * MB)})
# Noms longs GNU à la suite devant une même page
chain_case("tar_suite_64_noms", 64, SAME)
chain_case("tar_suite_65_noms", 65, REFUSED)

# CB7 : chemins de 7z.dll (liste de fichiers compressée)
# 7z.dll ne rend aucun chemin au-delà d'environ 16 000 caractères : les pages
# sont rangées à 15 000. Chemins des pages : nombre × 15 000 car. × 2 octets ;
# chemins des 75 dossiers : environ 1,1 Mo de plus
seven_case("7z_noms_sous_limite", 900, 75, SAME)    # ~ 28 Mo
seven_case("7z_noms_au_dela", 1200, 75, REFUSED)    # ~ 37 Mo
# Un membre sans chemin rendu par 7z.dll (~ 18 000 caractères) : archive
# refusée par la DLL, MosaicView pouvant prendre cette page pour couverture
seven_case("7z_chemin_trop_long", 1, 90, DLL_ONLY)


# ── Comparaison ──────────────────────────────────────────────────────────────

dll = ctypes.WinDLL(DLL)
test_cover = dll.MosaicViewTestCover
test_cover.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_ulonglong)]
test_cover.restype = ctypes.c_long
free = ctypes.windll.ole32.CoTaskMemFree
free.argtypes = [ctypes.c_void_p]


def dll_cover(path):
    data = ctypes.c_void_p()
    size = ctypes.c_ulonglong()
    hr = test_cover(path, ctypes.byref(data), ctypes.byref(size))
    if hr != 0:
        return None, hr & 0xFFFFFFFF
    out = ctypes.string_at(data, size.value)
    free(data)
    return out, 0


def h(b):
    return hashlib.sha1(b).hexdigest()[:10] if b is not None else "-"


def mosaicview_cover(path):
    """Couverture de MosaicView, ou REFUSED si sa liste est refusée par une limite"""
    try:
        fp = first_page(path)
    except ArchiveListRefusedError:
        return REFUSED
    return fp[1] if fp else None


ok = bad = 0
for label, path, wanted in cases:
    got, hr = dll_cover(path)
    expected = mosaicview_cover(path)
    if wanted == SAME:
        same = isinstance(expected, bytes) and got == expected
        detail = f"attendu : couverture de MosaicView {h(expected if isinstance(expected, bytes) else None)}"
    elif wanted == REFUSED:
        # Refus dès le premier membre d'un TAR : fichier jugé « pas un TAR »
        # (detect_archive_type), first_page rend None, comme la DLL
        refused = expected == REFUSED or expected is None
        same = got is None and refused
        detail = f"attendu : aucune miniature, refus de MosaicView ({'oui' if refused else 'non'})"
    else:
        same = got is None
        detail = "attendu : aucune miniature"
    ok += same
    bad += not same
    size = os.path.getsize(path) / MB
    print(f"{'OK ' if same else 'ÉCART'} {label:30} {size:7.2f} Mo  {detail:50} DLL: {h(got)} hr={hr:#x}")
print(f"\n{ok} conformes, {bad} écarts")
