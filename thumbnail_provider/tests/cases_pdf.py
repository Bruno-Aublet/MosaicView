"""PDF de test, puis vrais PDF de dossiers donnés : compare la miniature de
la DLL (MosaicViewTestPdf, moteur PDF de Windows) au rendu de la page 0 par
MosaicView (pdf_probe, commande « cover » : PyMuPDF, matrice 1, sans
transparence), ramené à la même taille. Les vrais fichiers ne sont désignés
que par un numéro. Arguments : racine de MosaicView, dossier de sortie,
chemin de la DLL, dossiers de vrais PDF (facultatifs)."""
import ctypes
import io
import os
import shutil
import sys
import tarfile
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT, OUT, DLL = sys.argv[1:4]
REAL = sys.argv[4:]
sys.path.insert(0, ROOT)
import pymupdf as fitz
from PIL import Image, ImageChops, ImageStat

SIZE = 256
if os.path.isdir(OUT):
    shutil.rmtree(OUT)
os.makedirs(OUT)


def page_content(page, color, label):
    r = page.rect
    page.draw_rect(r, color=None, fill=(1, 1, 1))
    page.draw_rect(fitz.Rect(r.x0 + 20, r.y0 + 20, r.x1 - 20, r.y0 + r.height / 2), color=(0, 0, 0), fill=color)
    page.draw_circle(fitz.Point(r.x0 + r.width / 2, r.y0 + r.height * 0.75), r.width / 6, color=(0, 0, 0), fill=(0.1, 0.1, 0.8))
    page.insert_text(fitz.Point(r.x0 + 30, r.y1 - 30), label, fontsize=24)


def make_pdf(case, pages, post=None, save_kwargs=None, prefix=b""):
    """pages : liste de (largeur, hauteur, couleur, rotation, cropbox)"""
    doc = fitz.open()
    for i, (w, h, color, rotation, crop) in enumerate(pages):
        page = doc.new_page(width=w, height=h)
        page_content(page, color, f"Page {i + 1}")
        if crop:
            page.set_cropbox(fitz.Rect(*crop))
        if rotation:
            page.set_rotation(rotation)
    path = os.path.join(OUT, case + ".pdf")
    data = doc.tobytes(**(save_kwargs or {}))
    doc.close()
    with open(path, "wb") as f:
        f.write(prefix + data)
    if post:
        post(path)
    return path


def add_image_page(case):
    doc = fitz.open()
    page = doc.new_page(width=600, height=900)
    im = Image.effect_noise((600, 900), 60).convert("RGB")
    buf = io.BytesIO()
    im.save(buf, "JPEG")
    page.insert_image(page.rect, stream=buf.getvalue())
    path = os.path.join(OUT, case + ".pdf")
    doc.save(path)
    doc.close()
    return path


def truncate(frac):
    def apply(path):
        size = os.path.getsize(path)
        with open(path, "r+b") as f:
            f.truncate(int(size * frac))
    return apply


cases = []
cases.append(make_pdf("f01_portrait", [(595, 842, (1, 0, 0), 0, None), (595, 842, (0, 1, 0), 0, None)]))
cases.append(make_pdf("f02_paysage", [(842, 595, (0, 0.6, 0), 0, None)]))
cases.append(make_pdf("f03_rotation_90", [(595, 842, (1, 0.5, 0), 90, None)]))
cases.append(make_pdf("f04_rotation_180", [(595, 842, (0.5, 0, 1), 180, None)]))
cases.append(make_pdf("f05_cropbox", [(595, 842, (0, 0.5, 0.5), 0, (100, 100, 400, 600))]))
cases.append(make_pdf("f06_tres_petite", [(50, 80, (0.8, 0.8, 0), 0, None)]))
cases.append(make_pdf("f07_tres_grande", [(5000, 7000, (0.2, 0.4, 0.9), 0, None)]))
cases.append(add_image_page("f08_image"))
cases.append(make_pdf("f09_droits_limites", [(595, 842, (1, 0, 0.5), 0, None)],
                      save_kwargs=dict(encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw="proprietaire",
                                       permissions=fitz.PDF_PERM_ACCESSIBILITY)))
cases.append(make_pdf("f10_mot_de_passe", [(595, 842, (1, 0, 0.5), 0, None)],
                      save_kwargs=dict(encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw="a", user_pw="b")))
cases.append(make_pdf("f11_octets_avant_entete", [(595, 842, (0.3, 0.3, 0.3), 0, None)], prefix=b"x" * 300))
cases.append(make_pdf("f12_tronque", [(595, 842, (0.6, 0.2, 0.2), 0, None)] * 3, post=truncate(0.5)))
# Pas un PDF : « %PDF- » après le premier Ko
p = os.path.join(OUT, "f13_entete_trop_loin.pdf")
with open(p, "wb") as f:
    f.write(b"y" * 2000 + open(cases[0], "rb").read())
cases.append(p)
# TAR qui contient un PDF (et aucune image) : un CBT sans couverture, pas un PDF
p = os.path.join(OUT, "f14_tar_avec_pdf.cbt")
with tarfile.open(p, "w") as tf:
    tf.add(cases[0], arcname="livre.pdf")
cases.append(p)

dll = ctypes.WinDLL(DLL)
test_pdf = dll.MosaicViewTestPdf
test_pdf.argtypes = [ctypes.c_wchar_p, ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_ulonglong)]
test_pdf.restype = ctypes.c_long
test_cover = dll.MosaicViewTestCover
test_cover.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_ulonglong)]
test_cover.restype = ctypes.c_long
free = ctypes.windll.ole32.CoTaskMemFree
free.argtypes = [ctypes.c_void_p]


def dll_png(path):
    data = ctypes.c_void_p()
    size = ctypes.c_ulonglong()
    hr = test_pdf(path, SIZE, ctypes.byref(data), ctypes.byref(size)) & 0xFFFFFFFF
    if hr != 0:
        return None, hr
    out = ctypes.string_at(data, size.value)
    free(data)
    return out, 0


def fit(im):
    """Plus grand côté ramené à SIZE, comme make_thumbnail"""
    w, h = im.size
    longest = max(w, h)
    if longest > SIZE:
        im = im.resize((max(1, round(w * SIZE / longest)), max(1, round(h * SIZE / longest))), Image.LANCZOS)
    return im


def mosaicview_cover(path):
    """pdf_probe, commande « cover »"""
    doc = fitz.open(path)
    try:
        pix = doc[0].get_pixmap(matrix=fitz.Matrix(1, 1), alpha=False)
        return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    finally:
        doc.close()


def compare(path, label):
    try:
        expected = fit(mosaicview_cover(path))
    except Exception as e:
        expected = None
        exp_txt = f"erreur {type(e).__name__}"
    t = time.perf_counter()
    png, hr = dll_png(path)
    dt = time.perf_counter() - t
    got = fit(Image.open(io.BytesIO(png)).convert("RGB")) if png else None
    if expected is None or got is None:
        verdict = "OK " if expected is None and got is None else "ÉCART"
        detail = (exp_txt if expected is None else f"MosaicView {expected.size}") + f", DLL {'rien' if got is None else got.size}"
        try:
            d = fitz.open(path)
            detail += f" [chiffrement {d.metadata.get('encryption')}, réparé {d.is_repaired}, en-tête à {open(path, 'rb').read(1024).find(b'%PDF-')}]"
            d.close()
        except Exception:
            pass
        return verdict, f"{label:32} {detail} hr={hr:#x} {dt*1000:.0f} ms"
    dw, dh = abs(got.size[0] - expected.size[0]), abs(got.size[1] - expected.size[1])
    same_size = dw <= 2 and dh <= 2
    diff = None
    if same_size:
        g = got.resize(expected.size, Image.LANCZOS)
        diff = sum(ImageStat.Stat(ImageChops.difference(g, expected)).mean) / 3
    ok = same_size and diff < 12
    if not ok and REAL and label.startswith("réel"):
        g.save(os.path.join(OUT, f"{label.replace(' ', '_').replace('#', '')}_dll.png")) if same_size else None
    return ("OK " if ok else "ÉCART"), (f"{label:32} MosaicView {expected.size} DLL {got.size} "
                                        f"écart moyen {diff if diff is None else round(diff, 1)} {dt*1000:.0f} ms")


counts = {}
for path in cases:
    verdict, line = compare(path, os.path.basename(path))
    counts[verdict] = counts.get(verdict, 0) + 1
    print(verdict, line)
print(f"\nPDF fabriqués : {counts}")

# Aiguillage : f14 (TAR) ne doit pas être pris pour un PDF
data = ctypes.c_void_p()
size = ctypes.c_ulonglong()
print("f14 aiguillage (1 = CBT sans couverture, 2 = PDF) :",
      test_cover(os.path.join(OUT, "f14_tar_avec_pdf.cbt"), ctypes.byref(data), ctypes.byref(size)))

if REAL:
    real = []
    for root in REAL:
        for dirpath, _dirs, files in os.walk(root):
            real += [os.path.join(dirpath, f) for f in files if f.lower().endswith(".pdf")]
    import random
    real = sorted(random.Random(1).sample(sorted(real), min(300, len(real))))
    counts = {}
    for i, path in enumerate(real, 1):
        verdict, line = compare(path, f"réel #{i}")
        counts[verdict] = counts.get(verdict, 0) + 1
        if verdict != "OK ":
            print(verdict, line, flush=True)
    print(f"\nVrais PDF ({len(real)}) : {counts}")
