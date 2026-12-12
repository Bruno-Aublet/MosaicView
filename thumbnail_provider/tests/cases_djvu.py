"""Documents DjVu de test : compare la miniature de la DLL
(MosaicViewTestDjvu) à la première page de MosaicView
(archive_members.first_page, qui passe par djvu_book.DjvuBook).

Pour chaque document : la DLL fait une miniature si et seulement si MosaicView
ouvre sa première page ; quand elle en fait une, ses pixels sont comparés à
la couverture de MosaicView à la même taille (DjvuBook.cover).

1. Cas fabriqués (tests/djvu_builder.py) : page blanche, en couleur, en noir
   et blanc pur ; pages tournées (bloc INFO) ; document de plusieurs pages ; blocs plus grands que leur
   page (sur la première page, sur une autre) ; documents abîmés.
2. Documents abîmés au hasard (graine fixe) ; seuls les écarts restent dans
   le dossier de sortie.
3. Facultatif : vrais documents, tirés au hasard dans les dossiers donnés
   (au plus 50 en tout, désignés par un numéro).
4. Facultatif : 30 copies abîmées de chacun des 10 premiers de ces vrais
   documents (dictionnaires partagés, sommaire compressé), gardées dans le
   dossier de sortie seulement en cas d'écart.

La DLL ne lit que les parties du document utiles à la première page
(djvu_cover/src/lib.rs), MosaicView le lit en entier : tout écart vient
d'une partie que la DLL aurait dû lire.

Arguments : racine de MosaicView, dossier de sortie (vidé), chemin de la DLL
d'essai, puis les dossiers de vrais documents (facultatif)."""
import ctypes
import os
import random
import shutil
import struct
import sys

ROOT, OUT, DLL = sys.argv[1:4]
REAL = sys.argv[4:]
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
from PIL import Image

import djvu_builder as db
from modules.qt.archive_members import first_page
from modules.qt.djvu_book import DjvuBook

# Limite de pixels de MosaicView.py
Image.MAX_IMAGE_PIXELS = 500_000_000
THUMB = 256

if os.path.isdir(OUT):
    shutil.rmtree(OUT)
os.makedirs(OUT)

dll = ctypes.WinDLL(DLL)
ole32 = ctypes.WinDLL("ole32")
ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
test_djvu = dll.MosaicViewTestDjvu
test_djvu.argtypes = [ctypes.c_wchar_p, ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p),
                      ctypes.POINTER(ctypes.c_ulonglong), ctypes.POINTER(ctypes.c_uint),
                      ctypes.POINTER(ctypes.c_uint), ctypes.POINTER(ctypes.c_ulonglong)]
test_djvu.restype = ctypes.c_long

# Octets du fichier lus par la DLL lors du dernier appel de dll_cover
last_read = [0]


def dll_cover(path):
    """(largeur, hauteur, pixels RGBA) de la miniature de la DLL, ou None."""
    data, size = ctypes.c_void_p(), ctypes.c_ulonglong()
    width, height = ctypes.c_uint(), ctypes.c_uint()
    read = ctypes.c_ulonglong()
    hr = test_djvu(path, THUMB, ctypes.byref(data), ctypes.byref(size), ctypes.byref(width),
                   ctypes.byref(height), ctypes.byref(read))
    last_read[0] = read.value
    if hr != 0:
        if hr < 0:
            raise OSError(f"MosaicViewTestDjvu: {hr & 0xFFFFFFFF:#x}")
        return None
    try:
        bgra = bytearray(ctypes.string_at(data, size.value))
    finally:
        ole32.CoTaskMemFree(data)
    bgra[0::4], bgra[2::4] = bgra[2::4], bgra[0::4]
    return width.value, height.value, bytes(bgra)


def mosaic_opens(path):
    """Vrai si MosaicView ouvre la première page du document."""
    try:
        return first_page(path) is not None
    except Exception:
        return False


def python_cover(path):
    """Couverture de MosaicView à la taille de la miniature
    (DjvuBook.cover, rendu de djvu-rs dans l'orientation d'affichage) :
    (largeur, hauteur, pixels RGBA opaques)."""
    with DjvuBook(path) as book:
        image = book.cover(THUMB, THUMB).convert("RGBA")
    return image.width, image.height, image.tobytes()


results = {"identiques": 0, "sans vignette (attendu)": 0, "ecarts": 0}


def check(label, path, keep=True):
    """Compare la DLL à MosaicView pour `path` ; rend vrai si tout concorde."""
    expected = mosaic_opens(path)
    got = dll_cover(path)
    if not expected and got is None:
        results["sans vignette (attendu)"] += 1
        ok = True
    elif expected and got is not None:
        ref = python_cover(path)
        ok = ref[:2] == got[:2] and ref[2] == got[2]
        if ok:
            results["identiques"] += 1
        else:
            diff = "dimensions" if ref[:2] != got[:2] else max(
                abs(a - b) for a, b in zip(ref[2], got[2]))
            print(f"ECART {label} : pixels differents ({diff})")
    else:
        ok = False
        print(f"ECART {label} : MosaicView ouvre={expected}, vignette={got is not None}")
    if not ok:
        results["ecarts"] += 1
    elif not keep:
        os.remove(path)
    return ok


def write(name, pages):
    return db.write(os.path.join(OUT, name + ".djvu"), pages)


def iw44_header(width, height):
    """Bloc BG44 dont le premier en-tête annonce `width` × `height`"""
    return db.chunk(b"BG44", bytes([0, 1, 1, 2]) + struct.pack(">HH", width, height) + b"\x00")


# 1. Cas fabriqués
color = db.page(db.info(60, 90), db.background((200, 40, 90), 60, 90))
bw = db.page(db.info(64, 96), db.black_and_white(64, 96))
blank = db.page(db.info(50, 70))
big = db.page(db.info(2000, 3000, dpi=600), db.background((10, 120, 200), 2000, 3000))
oversized = db.page(db.info(16, 16), db.background((0, 0, 0), 64, 64))
cases = {
    "couleur": [color],
    "noir_et_blanc": [bw],
    "blanche": [blank],
    "grande_page": [big],
    # Orientation du bloc INFO : demi-tour (2), quart de tour (5, 6), valeur
    # sans effet (3) ; page en largeur et page en hauteur
    **{f"tournee_{flags}_{w}x{h}": [db.page(db.info(w, h, dpi=600, flags=flags),
                                            db.black_and_white(w, h))]
       for flags in (2, 3, 5, 6) for w, h in ((2000, 1200), (900, 1500))},
    "tournee_plusieurs_pages": [db.page(db.info(1500, 900, flags=5),
                                        db.background((200, 40, 90), 1500, 900)), bw],
    "plusieurs_pages": [bw, color, blank],
    "premiere_page_trop_grand_bloc": [oversized, color],
    "autre_page_trop_grand_bloc": [color, oversized],
    "bloc_iw44_trop_grand": [db.page(db.info(16, 16), iw44_header(5000, 5000))],
    "page_sans_info": [db.page(db.background((1, 2, 3), 8, 8))],
    "dimensions_nulles": [db.page(db.info(0, 0))],
}
for name, pages in cases.items():
    check(name, write(name, pages))

truncated = os.path.join(OUT, "tronque.djvu")
with open(truncated, "wb") as f:
    f.write(db.document([color, bw])[:300])
check("tronque", truncated)
not_djvu = os.path.join(OUT, "dictionnaire_seul.djvu")
with open(not_djvu, "wb") as f:
    f.write(b"AT&TFORM" + struct.pack(">I", 4) + b"DJVI")
check("dictionnaire_seul", not_djvu)

# 2. Documents abîmés au hasard
rng = random.Random(20261209)
seeds = [db.document([color]), db.document([bw, color]), db.document([blank, bw, color])]
for i in range(1500):
    data = bytearray(rng.choice(seeds))
    for _j in range(rng.randint(1, 6)):
        pos = rng.randrange(16, len(data))
        op = rng.randrange(3)
        if op == 0:
            data[pos] = rng.randrange(256)
        elif op == 1:
            data[pos:pos + 2] = rng.choice((b"\x00\x00", b"\xff\xff", b"\x7f\xff"))
        else:
            del data[pos:]
            break
    path = os.path.join(OUT, f"abime_{i:04d}.djvu")
    with open(path, "wb") as f:
        f.write(data)
    check(f"abime_{i:04d}", path, keep=False)

# 3. Vrais documents
real = []
for folder in REAL:
    for top, _dirs, files in os.walk(folder):
        real += [os.path.join(top, n) for n in files if n.lower().endswith((".djvu", ".djv"))]
random.Random(7).shuffle(real)
real = real[:50]
for number, path in enumerate(real, 1):
    check(f"vrai document {number}", path, keep=True)
    print(f"vrai document {number} : {last_read[0] // 1024} Ko lus par la DLL"
          f" sur {os.path.getsize(path) // 1024} Ko")

# 4. Copies abîmées des vrais documents (dictionnaires partagés, sommaire
# compressé) : la DLL ne lit que les parties utiles à la première page, et
# doit rester d'accord avec MosaicView, qui lit tout. Copies dans le dossier
# de sortie seulement, gardées en cas d'écart
for number, source in enumerate(real[:10], 1):
    with open(source, "rb") as f:
        original = f.read()
    for i in range(30):
        data = bytearray(original)
        for _j in range(rng.randint(1, 4)):
            pos = rng.randrange(16, min(len(data), 1 << 16)) if rng.random() < 0.7 \
                else rng.randrange(16, len(data))
            if rng.random() < 0.8:
                data[pos] = rng.randrange(256)
            else:
                data[pos:pos + 4] = rng.choice((b"\x00\x00\x00\x00", b"\xff\xff\xff\xff",
                                                b"\x7f\xff\xff\xff"))
        path = os.path.join(OUT, f"vrai_{number:02d}_abime_{i:02d}.djvu")
        with open(path, "wb") as f:
            f.write(data)
        check(f"vrai document {number} abime {i}", path, keep=False)

print(results)
