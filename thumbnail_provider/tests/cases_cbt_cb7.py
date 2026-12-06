"""CBT et CB7 de test : compare la page choisie par la DLL (MosaicViewTestCover)
à celle de MosaicView (archive_members.first_page), par empreinte des octets.
Arguments : racine de MosaicView, dossier de sortie, chemin de la DLL."""
import ctypes
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tarfile

ROOT, OUT, DLL = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, ROOT)
from PIL import Image

from modules.qt.archive_members import first_page

SEVEN = os.path.join(ROOT, "7zip", "7z.exe")
if os.path.isdir(OUT):
    shutil.rmtree(OUT)
os.makedirs(OUT)

_counter = [0]


def img(name):
    """Image unique (taille différente à chaque appel), au format de l'extension"""
    _counter[0] += 1
    ext = os.path.splitext(name)[1].lower()
    fmt = {".png": "PNG", ".gif": "GIF", ".bmp": "BMP", ".webp": "WEBP",
           ".tif": "TIFF", ".tiff": "TIFF"}.get(ext, "JPEG")
    im = Image.new("RGB", (100 + _counter[0], 150), ((_counter[0] * 37) % 256, 90, 160))
    buf = io.BytesIO()
    im.save(buf, fmt)
    return buf.getvalue()


def is_img(name):
    return os.path.splitext(name)[1].lower() in (".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tif", ".tiff")


# ── CBT ──────────────────────────────────────────────────────────────────────

def tar_case(case, members, mode="w", fmt=tarfile.GNU_FORMAT, encoding="utf-8", post=None):
    """members : liste de (nom, type) ; type « f » fichier, « d » dossier,
    « l:cible » lien symbolique, « h:cible » lien physique"""
    path = os.path.join(OUT, case + ".cbt")
    with tarfile.open(path, mode, format=fmt, encoding=encoding) as tf:
        for name, kind in members:
            info = tarfile.TarInfo(name)
            if kind == "d":
                info.type = tarfile.DIRTYPE
                tf.addfile(info)
            elif kind.startswith("l:") or kind.startswith("h:"):
                info.type = tarfile.SYMTYPE if kind[0] == "l" else tarfile.LNKTYPE
                info.linkname = kind[2:]
                tf.addfile(info)
            else:
                data = img(name) if is_img(name) else b"texte"
                info.size = len(data)
                tf.addfile(info, io.BytesIO(data))
    if post:
        post(path)
    return path


def truncate(at_fraction):
    def apply(path):
        size = os.path.getsize(path)
        with open(path, "r+b") as f:
            f.truncate(int(size * at_fraction))
    return apply


def damage_header(index_from_end):
    """Abîme un octet de la somme de contrôle d'un en-tête"""
    def apply(path):
        with open(path, "r+b") as f:
            data = bytearray(f.read())
            offsets = []
            pos = 0
            while pos + 512 <= len(data) and any(data[pos:pos + 512]):
                offsets.append(pos)
                size = int(data[pos + 124:pos + 136].strip(b"\0 ") or b"0", 8)
                pos += 512 + ((size + 511) // 512) * 512
            target = offsets[-index_from_end]
            data[target + 148] = ord("9")
            f.seek(0)
            f.write(data)
    return apply


F = "f"
cases = []
cases.append(tar_case("t01_ordre", [("10.jpg", F), ("2.jpg", F), ("1b.jpg", F), ("readme.txt", F)]))
cases.append(tar_case("t02_dossiers", [("b", "d"), ("b/01.jpg", F), ("a", "d"), ("a/02.jpg", F)]))
cases.append(tar_case("t03_gnu_long", [("x" * 150 + "/2.jpg", F), ("y" * 120 + "/1.jpg", F), ("z/3.jpg", F)]))
cases.append(tar_case("t04_pax_unicode", [("été/2.png", F), ("Ébène/1.png", F), ("zz.png", F)], fmt=tarfile.PAX_FORMAT))
cases.append(tar_case("t05_ustar_prefix", [("d" * 90 + "/" + "e" * 60 + "/2.jpg", F), ("q/9.jpg", F)], fmt=tarfile.USTAR_FORMAT))
cases.append(tar_case("t06_latin1", [("é1.jpg", F), ("e2.jpg", F), ("É0.jpg", F)], encoding="latin-1"))
cases.append(tar_case("t07_point_barre", [("./b.jpg", F), ("./a.jpg", F), ("c.jpg", F)]))
cases.append(tar_case("t08_lien_symbolique", [("1.jpg", F), ("0.jpg", "l:1.jpg"), ("2.jpg", F)]))
cases.append(tar_case("t09_lien_physique", [("1.jpg", F), ("0.jpg", "h:1.jpg"), ("2.jpg", F)]))
cases.append(tar_case("t10_gz", [("10.jpg", F), ("3.jpg", F), ("dossier/1.jpg", F)], mode="w:gz"))
cases.append(tar_case("t11_bz2", [("10.png", F), ("3.png", F), ("dossier/1.png", F)], mode="w:bz2"))
cases.append(tar_case("t12_xz", [("10.gif", F), ("3.gif", F), ("dossier/1.gif", F)], mode="w:xz"))
cases.append(tar_case("t13_tronque", [("5.jpg", F), ("4.jpg", F), ("3.jpg", F), ("2.jpg", F), ("1.jpg", F)], post=truncate(0.6)))
cases.append(tar_case("t14_entete_abime_fin", [("5.jpg", F), ("4.jpg", F), ("1.jpg", F)], post=damage_header(1)))
cases.append(tar_case("t15_entete_abime_milieu", [("5.jpg", F), ("1.jpg", F), ("4.jpg", F)], post=damage_header(2)))
cases.append(tar_case("t16_sans_image", [("a.txt", F), ("b.nfo", F)]))
cases.append(tar_case("t17_dossier_nom_image", [("0.jpg", "d"), ("0.jpg/5.jpg", F), ("3.jpg", F)]))
cases.append(tar_case("t18_majuscules", [("B.JPG", F), ("a.Png", F), ("c.webp", F)]))
cases.append(tar_case("t19_doublons", [("1.jpg", F), ("0.jpg", F), ("0.jpg", F)]))
cases.append(tar_case("t20_antislash", [("b\\1.jpg", F), ("a\\2.jpg", F)]))
cases.append(tar_case("t21_gz_tronque", [("5.jpg", F), ("4.jpg", F), ("1.jpg", F), ("0.jpg", F)], mode="w:gz", post=truncate(0.7)))
cases.append(tar_case("t22_formats", [("3.bmp", F), ("2.tif", F), ("1.webp", F)]))
cases.append(tar_case("t23_pax_ustar_mix", [("été.jpg", F), ("ete.jpg", F)], fmt=tarfile.PAX_FORMAT, mode="w:gz"))


# ── CB7 ──────────────────────────────────────────────────────────────────────

def seven_case(case, files, dirs=(), switches=()):
    src = os.path.join(OUT, "_src_" + case)
    os.makedirs(src)
    for d in dirs:
        os.makedirs(os.path.join(src, d), exist_ok=True)
    for name in files:
        p = os.path.join(src, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(img(name) if is_img(name) else b"texte")
    path = os.path.join(OUT, case + ".cb7")
    subprocess.run([SEVEN, "a", "-t7z", *switches, path, "*"], cwd=src, check=True,
                   stdout=subprocess.DEVNULL)
    shutil.rmtree(src)
    return path


cases.append(seven_case("s01_ordre", ["10.jpg", "2.jpg", "1b.jpg", "readme.txt"]))
cases.append(seven_case("s02_dossiers", ["b/01.jpg", "a/02.jpg", "c.jpg"]))
cases.append(seven_case("s03_unicode", ["été/2.png", "Ébène/1.png", "zz.png"]))
cases.append(seven_case("s04_non_solide", ["10.jpg", "3.jpg", "1.jpg"], switches=["-ms=off"]))
cases.append(seven_case("s05_stocke", ["10.jpg", "3.jpg", "1.jpg"], switches=["-mx0"]))
cases.append(seven_case("s06_chiffre", ["2.jpg", "1.jpg"], switches=["-pmotdepasse"]))
cases.append(seven_case("s07_entetes_chiffres", ["2.jpg", "1.jpg"], switches=["-pmotdepasse", "-mhe=on"]))
cases.append(seven_case("s08_dossier_nom_image", ["0.jpg/5.jpg", "3.jpg"], dirs=["0.jpg"]))
cases.append(seven_case("s09_dossier_vide_image", ["3.jpg"], dirs=["0.jpg"]))
cases.append(seven_case("s10_majuscules", ["B.JPG", "a.Png", "c.webp"]))
cases.append(seven_case("s11_sans_image", ["a.txt"]))
cases.append(seven_case("s12_profond", ["x/y/z/2.jpg", "x/y/1.jpg", "x/3.jpg"]))
cases.append(seven_case("s13_lzma2_bcj", ["5.jpg", "4.jpg"], switches=["-m0=LZMA2", "-mx9"]))

# Tronqué : un CB7 coupé en deux
p = seven_case("s14_tronque", ["2.jpg", "1.jpg", "0.jpg"], switches=["-mx0"])
with open(p, "r+b") as f:
    f.truncate(os.path.getsize(p) // 2)
cases.append(p)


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


ok = bad = 0
for path in cases:
    try:
        fp = first_page(path)
        expected = fp[1] if fp else None
        exp_txt = f"{fp[0]!r}" if fp else "aucune"
    except Exception as e:  # erreur de lecture : pas de couverture attendue
        expected = None
        exp_txt = f"erreur {type(e).__name__}"
    got, hr = dll_cover(path)
    same = (got is None and expected is None) or (got is not None and expected is not None and got == expected)
    ok += same
    bad += not same
    print(f"{'OK ' if same else 'ÉCART'} {os.path.basename(path):30} MosaicView: {exp_txt:40} {h(expected)}  DLL: {h(got)} hr={hr:#x}")
print(f"\n{ok} conformes, {bad} écarts")
