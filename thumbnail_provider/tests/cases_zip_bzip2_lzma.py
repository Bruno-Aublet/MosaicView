"""CBZ et EPUB dont les membres sont compressés en bzip2 ou LZMA : compare la
page choisie par la DLL (MosaicViewTestCover) à celle de MosaicView
(archive_members.first_page). Arguments : racine de MosaicView, dossier de
sortie, chemin de la DLL."""
import ctypes
import hashlib
import io
import os
import shutil
import struct
import sys
import zipfile

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT, OUT, DLL = sys.argv[1:4]
sys.path.insert(0, ROOT)
from PIL import Image

from modules.qt.archive_members import first_page

if os.path.isdir(OUT):
    shutil.rmtree(OUT)
os.makedirs(OUT)

_counter = [0]
BZ, LZ, DF, ST = zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA, zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED


def img(name, big=False):
    _counter[0] += 1
    fmt = "PNG" if name.endswith(".png") else "JPEG"
    size = (900 + _counter[0], 1300) if big else (100 + _counter[0], 150)
    im = Image.effect_noise(size, 40).convert("RGB") if big else Image.new("RGB", size, ((_counter[0] * 37) % 256, 90, 160))
    buf = io.BytesIO()
    im.save(buf, fmt)
    return buf.getvalue()


def archive(case, files, ext=".cbz", post=None):
    """files : (nom, méthode, contenu) ; contenu None = image fabriquée,
    "big" = grande image de bruit"""
    path = os.path.join(OUT, case + ext)
    with zipfile.ZipFile(path, "w") as zf:
        for name, method, content in files:
            if content is None or content == "big":
                data = img(name, content == "big")
            else:
                data = content.encode() if isinstance(content, str) else content
            info = zipfile.ZipInfo(name)
            info.compress_type = method
            zf.writestr(info, data)
    if post:
        post(path)
    return path


def data_offset(path, name):
    with zipfile.ZipFile(path) as zf:
        info = zf.getinfo(name)
    with open(path, "rb") as f:
        f.seek(info.header_offset)
        h = f.read(30)
    n, m = struct.unpack("<HH", h[26:30])
    return info.header_offset + 30 + n + m, info.compress_size


def patch(name, rel, value):
    """Remplace l'octet `rel` des données compressées de `name` (négatif :
    depuis le milieu)"""
    def apply(path):
        off, size = data_offset(path, name)
        pos = off + (rel if rel >= 0 else size // 2)
        with open(path, "r+b") as f:
            f.seek(pos)
            old = f.read(1)[0]
            f.seek(pos)
            f.write(bytes([value if value is not None else old ^ 0xFF]))
    return apply


def truncate_member(name):
    """Coupe le fichier au milieu des données de `name` (dernier membre)"""
    def apply(path):
        off, size = data_offset(path, name)
        with open(path, "r+b") as f:
            data = f.read()
        # Sommaire recopié après la coupure pour que l'archive s'ouvre encore
        with zipfile.ZipFile(path) as zf:
            infos = zf.infolist()
        cut = off + size // 2
        with open(path, "wb") as f:
            f.write(data[:cut])
        with zipfile.ZipFile(path, "a") as zf:
            pass
    return apply


cases = []
# CBZ
cases.append(archive("z01_bzip2", [("2.jpg", BZ, None), ("1.jpg", BZ, None), ("10.jpg", BZ, None)]))
cases.append(archive("z02_lzma", [("2.jpg", LZ, None), ("1.jpg", LZ, None), ("10.jpg", LZ, None)]))
cases.append(archive("z03_melange", [("1.png", LZ, None), ("0.jpg", BZ, None), ("2.jpg", DF, None)]))
cases.append(archive("z04_grande_bzip2", [("b.jpg", BZ, "big"), ("a.png", BZ, "big")]))
cases.append(archive("z05_grande_lzma", [("b.jpg", LZ, "big"), ("a.png", LZ, "big")]))
cases.append(archive("z06_bzip2_abime", [("1.jpg", BZ, None), ("0.jpg", BZ, None)], post=patch("0.jpg", -1, None)))
cases.append(archive("z07_lzma_abime", [("1.jpg", LZ, None), ("0.jpg", LZ, None)], post=patch("0.jpg", -1, None)))
cases.append(archive("z08_lzma_taille_reglages", [("1.jpg", LZ, None), ("0.jpg", LZ, None)], post=patch("0.jpg", 2, 6)))
cases.append(archive("z09_lzma_lc_lp", [("1.jpg", LZ, None), ("0.jpg", LZ, None)], post=patch("0.jpg", 4, 4 + 9 * 1)))  # lc=4, lp=1
cases.append(archive("z10_lzma_lclppb_invalide", [("1.jpg", LZ, None), ("0.jpg", LZ, None)], post=patch("0.jpg", 4, 230)))
cases.append(archive("z11_lzma_lc4", [("1.jpg", LZ, None), ("0.jpg", LZ, None)], post=patch("0.jpg", 4, 4)))
cases.append(archive("z12_bzip2_signature", [("1.jpg", BZ, None), ("0.jpg", BZ, None)], post=patch("0.jpg", 0, ord("X"))))
cases.append(archive("z13_vide_bzip2", [("1.jpg", BZ, None), ("0.jpg", BZ, b"")]))

# EPUB : documents et images compressés en bzip2 / LZMA
C = "META-INF/container.xml"
CONT = '<container><rootfile full-path="o.opf"/></container>'
OPF = ('<package><manifest><item id="t" href="t.xhtml"/><item id="u" href="u.xhtml"/></manifest>'
       '<spine><itemref idref="t"/><itemref idref="u"/></spine></package>')
for tag, m in (("bzip2", BZ), ("lzma", LZ)):
    cases.append(archive(f"p01_epub_{tag}", [
        ("mimetype", ST, "application/epub+zip"), (C, m, CONT), ("o.opf", m, OPF),
        ("t.xhtml", m, '<html><img src="m.jpg"/></html>'), ("u.xhtml", m, '<html><img src="a.jpg"/></html>'),
        ("a.jpg", m, None), ("m.jpg", m, None)], ext=".epub"))
    cases.append(archive(f"p02_epub_{tag}_document_abime", [
        ("mimetype", ST, "application/epub+zip"), (C, DF, CONT), ("o.opf", DF, OPF),
        ("t.xhtml", DF, '<html><img src="m.jpg"/></html>'), ("u.xhtml", m, '<html>' + 'texte ' * 300 + '</html>'),
        ("a.jpg", DF, None), ("m.jpg", DF, None)], ext=".epub", post=patch("u.xhtml", -1, None)))

dll = ctypes.WinDLL(DLL)
test_cover = dll.MosaicViewTestCover
test_cover.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_ulonglong)]
test_cover.restype = ctypes.c_long
free = ctypes.windll.ole32.CoTaskMemFree
free.argtypes = [ctypes.c_void_p]


def h(b):
    return hashlib.sha1(b).hexdigest()[:10] if b is not None else "-"


ok = bad = 0
for path in cases:
    try:
        fp = first_page(path)
        expected = fp[1] if fp else None
        exp_txt = repr(fp[0]) if fp else "aucune"
    except Exception as e:
        expected = None
        exp_txt = f"erreur {type(e).__name__}"
    data = ctypes.c_void_p()
    size = ctypes.c_ulonglong()
    hr = test_cover(path, ctypes.byref(data), ctypes.byref(size)) & 0xFFFFFFFF
    got = ctypes.string_at(data, size.value) if hr == 0 else None
    if hr == 0:
        free(data)
    # Couverture vide : MosaicView la montre illisible (cadre rouge), la DLL
    # ne fait pas de vignette. Même page, rien à dessiner des deux côtés
    same = got == expected or (expected == b"" and got is None)
    ok += same
    bad += not same
    print(f"{'OK ' if same else 'ÉCART'} {os.path.basename(path):36} MosaicView: {exp_txt:34} {h(expected)}  DLL: {h(got)} hr={hr:#x}")
print(f"\n{ok} conformes, {bad} écarts")
