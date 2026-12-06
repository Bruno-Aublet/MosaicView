"""CBR de test (Rar.exe, RAR5 et RAR4) et vrais CBR d'un dossier : compare la
page choisie par la DLL (MosaicViewTestCover) à celle de MosaicView
(archive_members.first_page). Les vrais fichiers ne sont désignés que par un
numéro. Arguments : racine de MosaicView, dossier de sortie, chemin de la
DLL, Rar.exe, dossier de vrais CBR (facultatif)."""
import ctypes
import hashlib
import io
import os
import shutil
import subprocess
import sys
import time

ROOT, OUT, DLL, RAR = sys.argv[1:5]
REAL = sys.argv[5] if len(sys.argv) > 5 else None
sys.path.insert(0, ROOT)
from PIL import Image

from modules.qt.archive_members import first_page

if os.path.isdir(OUT):
    shutil.rmtree(OUT)
os.makedirs(OUT)

_counter = [0]


def img(name):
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


def rar_case(case, files, dirs=(), switches=()):
    src = os.path.join(OUT, "_src_" + case)
    os.makedirs(src)
    for d in dirs:
        os.makedirs(os.path.join(src, d), exist_ok=True)
    for name in files:
        p = os.path.join(src, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(img(name) if is_img(name) else b"texte")
    path = os.path.join(OUT, case + ".cbr")
    subprocess.run([RAR, "a", "-r", "-idq", "-y", *switches, path, "*"], cwd=src, check=True,
                   stdout=subprocess.DEVNULL)
    shutil.rmtree(src)
    return path


cases = []
for fmt, sw in (("r5", []),):
    cases.append(rar_case(f"{fmt}_01_ordre", ["10.jpg", "2.jpg", "1b.jpg", "readme.txt"], switches=sw))
    cases.append(rar_case(f"{fmt}_02_dossiers", ["b/01.jpg", "a/02.jpg", "c.jpg"], switches=sw))
    cases.append(rar_case(f"{fmt}_03_unicode", ["été/2.png", "Ébène/1.png", "zz.png"], switches=sw))
    cases.append(rar_case(f"{fmt}_04_solide", ["10.jpg", "3.jpg", "1.jpg"], switches=sw + ["-s"]))
    cases.append(rar_case(f"{fmt}_05_stocke", ["10.jpg", "3.jpg", "1.jpg"], switches=sw + ["-m0"]))
    cases.append(rar_case(f"{fmt}_06_chiffre", ["2.jpg", "1.jpg"], switches=sw + ["-pmotdepasse"]))
    cases.append(rar_case(f"{fmt}_07_entetes_chiffres", ["2.jpg", "1.jpg"], switches=sw + ["-hpmotdepasse"]))
    cases.append(rar_case(f"{fmt}_08_dossier_nom_image", ["0.jpg/5.jpg", "3.jpg"], dirs=["0.jpg"], switches=sw))
    cases.append(rar_case(f"{fmt}_09_dossier_vide_image", ["3.jpg"], dirs=["0.jpg"], switches=sw))
    cases.append(rar_case(f"{fmt}_10_majuscules", ["B.JPG", "a.Png", "c.webp"], switches=sw))
    cases.append(rar_case(f"{fmt}_11_sans_image", ["a.txt"], switches=sw))
    cases.append(rar_case(f"{fmt}_12_profond", ["x/y/z/2.jpg", "x/y/1.jpg", "x/3.jpg"], switches=sw))
    cases.append(rar_case(f"{fmt}_13_formats", ["3.bmp", "2.tif", "1.webp"], switches=sw))
    p = rar_case(f"{fmt}_14_tronque", ["2.jpg", "1.jpg", "0.jpg"], switches=sw + ["-m0"])
    with open(p, "r+b") as f:
        f.truncate(os.path.getsize(p) // 2)
    cases.append(p)
    cases.append(rar_case(f"{fmt}_15_record_recuperation", ["2.jpg", "1.jpg"], switches=sw + ["-rr5%"]))
    for frac in (0.15, 0.3, 0.45, 0.6, 0.75, 0.9):
        p = rar_case(f"{fmt}_16_tronque_{int(frac*100)}", ["3.jpg", "1.jpg", "0.jpg", "2.jpg"], switches=sw + ["-m0"])
        with open(p, "r+b") as f:
            f.truncate(int(os.path.getsize(p) * frac))
        cases.append(p)
    for victim in ("0.jpg", "1.jpg", "3.jpg"):
        p = rar_case(f"{fmt}_17_entete_abime_{victim[0]}", ["3.jpg", "1.jpg", "0.jpg", "2.jpg"], switches=sw + ["-m0"])
        with open(p, "r+b") as f:
            data = bytearray(f.read())
            pos = data.find(victim.encode())
            data[pos] = ord("9")
            f.seek(0)
            f.write(data)
        cases.append(p)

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


def compare(path, label, show_name):
    try:
        fp = first_page(path)
        expected = fp[1] if fp else None
        exp_txt = (repr(fp[0]) if show_name else "page") if fp else "aucune"
    except Exception as e:
        expected = None
        exp_txt = f"erreur {type(e).__name__}"
    t = time.perf_counter()
    got, hr = dll_cover(path)
    dt = time.perf_counter() - t
    same = (got is None and expected is None) or (got is not None and got == expected)
    print(f"{'OK ' if same else 'ÉCART'} {label:34} MosaicView: {exp_txt:28} {h(expected)}  DLL: {h(got)} hr={hr:#x} {dt*1000:.0f} ms")
    return same


ok = bad = 0
for path in cases:
    if compare(path, os.path.basename(path), True):
        ok += 1
    else:
        bad += 1
print(f"\nCBR fabriqués : {ok} conformes, {bad} écarts")

if REAL:
    real = []
    for dirpath, _dirs, files in os.walk(REAL):
        real += [os.path.join(dirpath, f) for f in files if f.lower().endswith((".cbr", ".cbz", ".cb7", ".cbt"))]
    ok = bad = 0
    for i, path in enumerate(sorted(real), 1):
        with open(path, "rb") as f:
            magic = f.read(8)
        kind = {b"Rar!\x1a\x07\x00": "RAR4", b"Rar!\x1a\x07\x01": "RAR5"}.get(magic[:7], magic[:2].decode("latin-1"))
        if compare(path, f"réel #{i} ({os.path.splitext(path)[1].lower()} {kind})", False):
            ok += 1
        else:
            bad += 1
    print(f"\nVrais fichiers : {ok} conformes, {bad} écarts")
