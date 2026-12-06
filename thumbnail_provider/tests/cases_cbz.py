"""Fabrique des CBZ de test et la page de couverture attendue (first_page de
MosaicView). Chaque page est d'une couleur unique : la couleur du centre de
la miniature dit quelle page la DLL a choisie."""
import io
import json
import os
import struct
import sys
import zipfile
import zlib

sys.path.insert(0, sys.argv[1])  # racine de MosaicView
from PIL import Image

from modules.qt.archive_members import first_page

OUT = sys.argv[2]
os.makedirs(OUT, exist_ok=True)

palette = [(200, 30, 30), (30, 200, 30), (30, 30, 200), (200, 200, 30), (200, 30, 200),
           (30, 200, 200), (120, 60, 0), (0, 120, 60), (60, 0, 120), (250, 140, 0)]


def img_bytes(color, fmt="JPEG", size=(120, 180), **kw):
    im = Image.new("RGB", size, color)
    buf = io.BytesIO()
    im.save(buf, fmt, **kw)
    return buf.getvalue()


def ext_fmt(name):
    ext = os.path.splitext(name)[1].lower()
    return {".png": "PNG", ".gif": "GIF", ".bmp": "BMP", ".webp": "WEBP",
            ".tif": "TIFF", ".tiff": "TIFF"}.get(ext, "JPEG")


cases = {}


class RawNameInfo(zipfile.ZipInfo):
    """Membre dont le nom est écrit tel quel, sans le drapeau UTF-8"""

    def _encodeFilenameFlags(self):
        return self.raw_name, self.flag_bits


def write_case(case, names, raw_names=None, dirs=()):
    """names : noms des pages ; raw_names : octets bruts écrits sans le
    drapeau UTF-8 (même ordre que names)"""
    from modules.qt.archive_names import open_zip
    path = os.path.join(OUT, case + ".cbz")
    order = []
    with zipfile.ZipFile(path, "w") as zf:
        for d in dirs:
            zf.writestr(d, b"")
        for i, name in enumerate(names):
            color = palette[i % len(palette)]
            data = img_bytes(color, ext_fmt(name)) if os.path.splitext(name)[1].lower() in (
                ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tif", ".tiff") else b"text"
            if raw_names is not None:
                info = RawNameInfo(name)
                info.raw_name = raw_names[i]
            else:
                info = zipfile.ZipInfo(name)
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, data)
            order.append(color)
    # Noms tels que MosaicView les lit, dans l'ordre d'écriture
    with open_zip(path) as zf:
        read_names = [i.filename for i in zf.infolist() if not i.is_dir()]
    colors = dict(zip(read_names, order))
    expected = first_page(path)
    exp_name = expected[0] if expected else None
    cases[case] = {"expected": exp_name, "color": list(colors.get(exp_name, ())) if exp_name else None,
                   "colors": {k: list(v) for k, v in colors.items()}}


write_case("ordre_nombres", ["10.jpg", "2.jpg", "1b.jpg", "01.jpg", "notes.txt"])
write_case("ordre_dossiers", ["b/1.jpg", "a/2.jpg", "A/1.jpg", "1.txt"], dirs=["a/", "b/", "A/"])
write_case("extension_departage", ["01.png", "01.jpg"])
write_case("chiffres_arabes", ["page٣.jpg", "page10.jpg", "page2.jpg", "page١x.jpg"])
write_case("exposant_pas_chiffre", ["p².jpg", "p1.jpg", "p.jpg"])
write_case("casse", ["B.jpg", "a.jpg", "É.jpg", "e.jpg"])
write_case("cp850_sans_drapeau", ["X.jpg", "Y.jpg"], raw_names=[b"\xb7.jpg", b"\x81.jpg"])
write_case("utf8_sans_drapeau", ["X.jpg", "Y.jpg"], raw_names=["ö.jpg".encode(), "é.jpg".encode()])
write_case("point_initial", [".jpg", "z.jpg"])
write_case("grand_nombre", ["p" + "9" * 40 + ".jpg", "p" + "1" + "0" * 40 + ".jpg"])

# Formats de page
for fmt_case, name, kw in [("format_png", "1.png", {}), ("format_gif", "1.gif", {}),
                           ("format_bmp", "1.bmp", {}), ("format_webp", "1.webp", {}),
                           ("format_tiff", "1.tif", {})]:
    write_case(fmt_case, [name])

# PNG nommé .jpg
path = os.path.join(OUT, "png_nomme_jpg.cbz")
with zipfile.ZipFile(path, "w") as zf:
    zf.writestr("1.jpg", img_bytes(palette[0], "PNG"))
cases["png_nomme_jpg"] = {"expected": "1.jpg", "color": list(palette[0])}

# Orientation EXIF 6 : stockée 200 x 100, moitié gauche rouge, droite bleue ;
# affichée 100 x 200, haut rouge, bas bleu
im = Image.new("RGB", (200, 100), (0, 0, 220))
im.paste((220, 0, 0), (0, 0, 100, 100))
exif = Image.Exif()
exif[0x0112] = 6
buf = io.BytesIO()
im.save(buf, "JPEG", exif=exif.tobytes())
with zipfile.ZipFile(os.path.join(OUT, "exif_orientation_6.cbz"), "w") as zf:
    zf.writestr("1.jpg", buf.getvalue())
cases["exif_orientation_6"] = {"expected": "1.jpg", "note": "attendu 100x200 (ou proportionnel), haut rouge, bas bleu"}

# Transparence
im = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
im.paste((0, 200, 0, 255), (25, 25, 75, 75))
buf = io.BytesIO(); im.save(buf, "PNG")
with zipfile.ZipFile(os.path.join(OUT, "png_transparent.cbz"), "w") as zf:
    zf.writestr("1.png", buf.getvalue())
cases["png_transparent"] = {"expected": "1.png", "note": "carre vert sur fond transparent"}

# Cas refusés : pas de miniature attendue
with zipfile.ZipFile(os.path.join(OUT, "epub_deguise.cbz"), "w") as zf:
    zf.writestr("mimetype", b"application/epub+zip")
    zf.writestr("1.jpg", img_bytes(palette[0]))
cases["epub_deguise"] = {"expected": None}

with open(os.path.join(OUT, "pas_un_zip.cbz"), "wb") as f:
    f.write(b"Rar!\x1a\x07\x01\x00" + os.urandom(2000))
cases["pas_un_zip"] = {"expected": None}

with zipfile.ZipFile(os.path.join(OUT, "sans_image.cbz"), "w") as zf:
    zf.writestr("lisez-moi.txt", b"texte")
cases["sans_image"] = {"expected": None}

data = open(os.path.join(OUT, "ordre_nombres.cbz"), "rb").read()
with open(os.path.join(OUT, "tronque.cbz"), "wb") as f:
    f.write(data[: len(data) // 2])
cases["tronque"] = {"expected": None}

# Bombe : 600 Mo de zéros compressés, au-delà de MAX_MEMBER_SIZE
path = os.path.join(OUT, "bombe_600mo.cbz")
with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
    with zf.open("0.png", "w", force_zip64=True) as member:
        chunk = b"\0" * (16 * 1024 * 1024)
        for _i in range(600 // 16 + 1):
            member.write(chunk)
cases["bombe_600mo"] = {"expected": None}

# Trop de membres
path = os.path.join(OUT, "trop_de_membres.cbz")
with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as zf:
    zf.writestr("0.jpg", img_bytes(palette[0]))
    for i in range(100000):
        zf.writestr(f"f{i}.txt", b"")
cases["trop_de_membres"] = {"expected": None}

# Image qui annonce 40000 x 40000 pixels (1,6 milliard) dans son en-tête
def png_chunk(kind, body):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
fake = b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR", struct.pack(">IIBBBBB", 40000, 40000, 8, 2, 0, 0, 0)) \
    + png_chunk(b"IDAT", zlib.compress(b"\0" * 100)) + png_chunk(b"IEND", b"")
with zipfile.ZipFile(os.path.join(OUT, "pixels_geants.cbz"), "w") as zf:
    zf.writestr("1.png", fake)
cases["pixels_geants"] = {"expected": None}

json.dump(cases, open(os.path.join(OUT, "attendu.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
for k, v in cases.items():
    print(k, "->", v["expected"])
