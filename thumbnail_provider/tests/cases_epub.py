"""EPUB de test, puis vrais EPUB de dossiers donnés : compare la page choisie
par la DLL (MosaicViewTestCover) à celle de MosaicView
(archive_members.first_page). Les vrais fichiers ne sont désignés que par un
numéro. Arguments : racine de MosaicView, dossier de sortie, chemin de la
DLL, dossiers de vrais EPUB (facultatifs)."""
import ctypes
import hashlib
import io
import os
import shutil
import struct
import sys
import time
import zipfile

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT, OUT, DLL = sys.argv[1:4]
REAL = sys.argv[4:]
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
    fmt = {".png": "PNG", ".gif": "GIF", ".bmp": "BMP", ".webp": "WEBP"}.get(ext, "JPEG")
    im = Image.new("RGB", (100 + _counter[0], 150), ((_counter[0] * 37) % 256, 90, 160))
    buf = io.BytesIO()
    im.save(buf, fmt)
    return buf.getvalue()


CONTAINER = ('<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
             '<rootfiles><rootfile full-path="{}" media-type="application/oebps-package+xml"/></rootfiles></container>')


def opf(manifest, spine, extra=""):
    return ('<?xml version="1.0" encoding="utf-8"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
            f'<metadata>{extra}</metadata><manifest>{manifest}</manifest><spine>{spine}</spine></package>')


def xhtml(body):
    return f'<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml"><body>{body}</body></html>'


class RawNameInfo(zipfile.ZipInfo):
    def _encodeFilenameFlags(self):
        return self.raw_name, self.flag_bits


def epub(case, files, mimetype=b"application/epub+zip", ext=".epub", post=None, methods=None, raw=None):
    """files : liste de (nom, contenu) ; contenu str (texte UTF-8), bytes, ou
    None pour une image fabriquée. methods : nom → méthode de compression.
    raw : nom → octets bruts du nom, écrits sans le drapeau UTF-8."""
    path = os.path.join(OUT, case + ext)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        if mimetype is not None:
            zf.writestr(zipfile.ZipInfo("mimetype"), mimetype, compress_type=zipfile.ZIP_STORED)
        for name, content in files:
            data = img(name) if content is None else content.encode("utf-8") if isinstance(content, str) else content
            method = (methods or {}).get(name, zipfile.ZIP_DEFLATED)
            if raw and name in raw:
                info = RawNameInfo(name)
                info.raw_name = raw[name]
            else:
                info = zipfile.ZipInfo(name)
            info.compress_type = method
            zf.writestr(info, data)
    if post:
        post(path)
    return path


def corrupt_member(member_name):
    """Abîme un octet des données d'un membre stocké (somme de contrôle fausse)"""
    def apply(path):
        with zipfile.ZipFile(path) as zf:
            info = zf.getinfo(member_name)
        with open(path, "r+b") as f:
            f.seek(info.header_offset)
            header = f.read(30)
            n, m = struct.unpack("<HH", header[26:30])
            pos = info.header_offset + 30 + n + m + info.compress_size // 2
            f.seek(pos)
            b = f.read(1)
            f.seek(pos)
            f.write(bytes([b[0] ^ 0xFF]))
    return apply


def local_name_mismatch(member_name):
    """Change une lettre du nom dans l'en-tête local d'un membre"""
    def apply(path):
        with zipfile.ZipFile(path) as zf:
            info = zf.getinfo(member_name)
        with open(path, "r+b") as f:
            f.seek(info.header_offset + 30)
            first = f.read(1)
            f.seek(info.header_offset + 30)
            f.write(b"Q" if first != b"Q" else b"R")
    return apply


C = "META-INF/container.xml"
cases = []

# 1. EPUB 3 classique : la page de couverture d'abord, image au nom plus loin dans l'ordre des noms
cases.append(epub("e01_classique", [
    (C, CONTAINER.format("OEBPS/content.opf")),
    ("OEBPS/content.opf", opf(
        '<item id="cov" href="images/zcover.jpg" media-type="image/jpeg" properties="cover-image"/>'
        '<item id="p1" href="text/cover.xhtml" media-type="application/xhtml+xml"/>'
        '<item id="p2" href="text/ch1.xhtml" media-type="application/xhtml+xml"/>'
        '<item id="a" href="images/a.jpg" media-type="image/jpeg"/>',
        '<itemref idref="p1"/><itemref idref="p2"/>')),
    ("OEBPS/text/cover.xhtml", xhtml('<img src="../images/zcover.jpg" alt="c"/>')),
    ("OEBPS/text/ch1.xhtml", xhtml('<p>x</p><img src="../images/a.jpg"/>')),
    ("OEBPS/images/a.jpg", None), ("OEBPS/images/zcover.jpg", None)]))

# 2. Couverture déclarée mais affichée par aucun document : en tête
cases.append(epub("e02_couverture_non_affichee", [
    (C, CONTAINER.format("content.opf")),
    ("content.opf", opf(
        '<item id="cov" href="z.jpg" properties="cover-image"/><item id="p1" href="p1.xhtml"/>',
        '<itemref idref="p1"/>')),
    ("p1.xhtml", xhtml('<img src="m.jpg"/>')), ("a.jpg", None), ("m.jpg", None), ("z.jpg", None)]))

# 3. Couverture déclarée et affichée plus loin : l'ordre de lecture décide
cases.append(epub("e03_couverture_affichee_plus_loin", [
    (C, CONTAINER.format("content.opf")),
    ("content.opf", opf(
        '<item id="cov" href="z.jpg" properties="cover-image"/><item id="p1" href="p1.xhtml"/>'
        '<item id="p2" href="p2.xhtml"/>', '<itemref idref="p1"/><itemref idref="p2"/>')),
    ("p1.xhtml", xhtml('<img src="m.jpg"/>')), ("p2.xhtml", xhtml('<img src="z.jpg"/>')),
    ("a.jpg", None), ("m.jpg", None), ("z.jpg", None)]))

# 4. SVG : <svg:image xlink:href=…>, préfixes d'espace de noms partout
cases.append(epub("e04_svg_prefixes", [
    (C, CONTAINER.format("OPS/pkg.opf")),
    ("OPS/pkg.opf", '<opf:package xmlns:opf="x"><opf:manifest>'
                    "<opf:item id='t' href='t.xhtml'/></opf:manifest>"
                    "<opf:spine><opf:itemref idref='t'/></opf:spine></opf:package>"),
    ("OPS/t.xhtml", xhtml('<svg:svg><svg:image width="10" xlink:href="../img/c.png"/></svg:svg>')),
    ("img/a.png", None), ("img/c.png", None)]))

# 5. Adresses encodées, fragment, espaces autour
cases.append(epub("e05_adresses_encodees", [
    (C, CONTAINER.format("o.opf")),
    ("o.opf", opf('<item id="t" href=" t%20x.xhtml#debut "/>', '<itemref idref="t"/>')),
    ("t x.xhtml", xhtml('<img src="%C3%A9t%C3%A9%20b.jpg#x"/>')),
    ("a.jpg", None), ("été b.jpg", None)]))

# 6. ../ au-delà de la racine, chemins absolus
cases.append(epub("e06_chemins", [
    (C, CONTAINER.format("a/b/o.opf")),
    ("a/b/o.opf", opf('<item id="t" href="../../../c/./t.xhtml"/><item id="u" href="/u.xhtml"/>',
                      '<itemref idref="t"/><itemref idref="u"/>')),
    ("c/t.xhtml", xhtml('<img src="/x.jpg"/><img src="../../y.jpg"/>')),
    ("u.xhtml", xhtml('<img src="z.jpg"/>')),
    ("a.jpg", None), ("y.jpg", None), ("z.jpg", None), ("x.jpg", None)]))

# 7. Sans container.xml : ordre des noms
cases.append(epub("e07_sans_container", [("b.jpg", None), ("a2.jpg", None), ("a10.jpg", None)]))

# 8. OPF absent
cases.append(epub("e08_opf_absent", [(C, CONTAINER.format("rien.opf")), ("b.jpg", None), ("a.jpg", None)]))

# 9. Document de l'ordre de lecture qui est une image
cases.append(epub("e09_spine_image", [
    (C, CONTAINER.format("o.opf")),
    ("o.opf", opf('<item id="i" href="k.jpg"/><item id="t" href="t.xhtml"/>', '<itemref idref="i"/><itemref idref="t"/>')),
    ("t.xhtml", xhtml('<img src="a.jpg"/>')), ("a.jpg", None), ("k.jpg", None)]))

# 10. Document manquant puis document présent
cases.append(epub("e10_document_manquant", [
    (C, CONTAINER.format("o.opf")),
    ("o.opf", opf('<item id="x" href="absent.xhtml"/><item id="t" href="t.xhtml"/>',
                  '<itemref idref="x"/><itemref idref="nulle_part"/><itemref idref="t"/>')),
    ("t.xhtml", xhtml('<img src="m.jpg"/>')), ("a.jpg", None), ("m.jpg", None)]))

# 11. Document abîmé (somme de contrôle) plus loin : ordre des noms
cases.append(epub("e11_document_abime", [
    (C, CONTAINER.format("o.opf")),
    ("o.opf", opf('<item id="t" href="t.xhtml"/><item id="u" href="u.xhtml"/>',
                  '<itemref idref="t"/><itemref idref="u"/>')),
    ("t.xhtml", xhtml('<img src="m.jpg"/>')), ("u.xhtml", xhtml('<p>' + 'texte ' * 50 + '</p>')),
    ("a.jpg", None), ("m.jpg", None)],
    methods={"u.xhtml": zipfile.ZIP_STORED}, post=corrupt_member("u.xhtml")))

# 12. Document compressé en bzip2 : lu par MosaicView, pas par la DLL (pas de vignette attendue)
cases.append(epub("e12_bzip2", [
    (C, CONTAINER.format("o.opf")),
    ("o.opf", opf('<item id="t" href="t.xhtml"/>', '<itemref idref="t"/>')),
    ("t.xhtml", xhtml('<img src="m.jpg"/>')), ("a.jpg", None), ("m.jpg", None)],
    methods={"t.xhtml": zipfile.ZIP_BZIP2}))

# 13. EPUB 2 : <meta name="cover"> ignoré, ordre de lecture
cases.append(epub("e13_epub2_meta_cover", [
    (C, CONTAINER.format("o.opf")),
    ("o.opf", opf('<item id="c" href="c.jpg"/><item id="t" href="t.xhtml"/>', '<itemref idref="t"/>',
                  '<meta name="cover" content="c"/>')),
    ("t.xhtml", xhtml('<img src="m.jpg"/>')), ("a.jpg", None), ("c.jpg", None), ("m.jpg", None)]))

# 14. Balises en majuscules (non reconnues), itemref à plusieurs idref, idref contenant « > »
cases.append(epub("e14_balises_pieges", [
    (C, CONTAINER.format("o.opf")),
    ("o.opf", opf('<ITEM id="t" href="t.xhtml"/><item id="u" href="u.xhtml"/><item id="v>w" href="v.xhtml"/>',
                  '<itemref idref="t" linear="no" idref="u"/><itemref idref="v>w"/><itemrefx idref="t"/>')),
    ("t.xhtml", xhtml('<img src="t.jpg"/>')), ("u.xhtml", xhtml('<img src="u.jpg"/>')),
    ("v.xhtml", xhtml('<img src="v.jpg"/>')), ("a.jpg", None), ("t.jpg", None), ("u.jpg", None), ("v.jpg", None)]))

# 15. Attributs : alt avant src, data-src, srcset, href d'un lien
cases.append(epub("e15_attributs", [
    (C, CONTAINER.format("o.opf")),
    ("o.opf", opf('<item id="t" href="t.xhtml"/>', '<itemref idref="t"/>')),
    ("t.xhtml", xhtml('<a href="l.jpg">x</a><img data-src="d.jpg" alt="src=\'q.jpg\'" src="s.jpg"/>'
                      '<imgx src="n.jpg"/><image href="h.jpg"/>')),
    ("a.jpg", None), ("d.jpg", None), ("q.jpg", None), ("s.jpg", None), ("h.jpg", None), ("l.jpg", None)]))

# 16. Octets invalides dans le document, autour et dans le chemin
cases.append(epub("e16_octets_invalides", [
    (C, CONTAINER.format("o.opf")),
    ("o.opf", opf('<item id="t" href="t.xhtml"/>', '<itemref idref="t"/>')),
    ("t.xhtml", b'<html>\xff\xfe<img src="b\xe9.jpg"/><img src="c.jpg"/>\xc3</html>'),
    ("a.jpg", None), ("c.jpg", None), ("b�.jpg", None)]))

# 17. Images que rien n'affiche : ordre des noms
cases.append(epub("e17_rien_affiche", [
    (C, CONTAINER.format("o.opf")),
    ("o.opf", opf('<item id="t" href="t.xhtml"/>', '<itemref idref="t"/>')),
    ("t.xhtml", xhtml('<p>texte</p>')), ("b10.jpg", None), ("b9.jpg", None)]))

# 18. Sans image
cases.append(epub("e18_sans_image", [
    (C, CONTAINER.format("o.opf")), ("o.opf", opf('<item id="t" href="t.xhtml"/>', '<itemref idref="t"/>')),
    ("t.xhtml", xhtml('<img src="x.jpg"/>'))]))

# 19. « mimetype » avec un retour à la ligne, extension .cbz
cases.append(epub("e19_mimetype_espaces_cbz", [
    (C, CONTAINER.format("o.opf")), ("o.opf", opf('<item id="t" href="t.xhtml"/>', '<itemref idref="t"/>')),
    ("t.xhtml", xhtml('<img src="m.jpg"/>')), ("a.jpg", None), ("m.jpg", None)],
    mimetype=b"application/epub+zip\n", ext=".cbz"))

# 20. Homonymes : deux images du même nom
cases.append(epub("e20_homonymes", [
    (C, CONTAINER.format("o.opf")), ("o.opf", opf('<item id="t" href="t.xhtml"/>', '<itemref idref="t"/>')),
    ("t.xhtml", xhtml('<img src="m.jpg"/>')), ("m.jpg", None), ("a.jpg", None), ("m.jpg", None)]))

# 21. Nom sans drapeau UTF-8 écrit en cp850, adressé en UTF-8 encodé
cases.append(epub("e21_nom_cp850", [
    (C, CONTAINER.format("o.opf")), ("o.opf", opf('<item id="t" href="t.xhtml"/>', '<itemref idref="t"/>')),
    ("t.xhtml", xhtml('<img src="%C3%89b%C3%A8ne.jpg"/>')), ("a.jpg", None), ("Ébène.jpg", None)],
    raw={"Ébène.jpg": "Ébène.jpg".encode("cp850")}))

# 22. En-tête local de la couverture différent du sommaire : illisible pour MosaicView
cases.append(epub("e22_entete_local_couverture", [
    (C, CONTAINER.format("o.opf")), ("o.opf", opf('<item id="t" href="t.xhtml"/>', '<itemref idref="t"/>')),
    ("t.xhtml", xhtml('<img src="m.jpg"/>')), ("a.jpg", None), ("m.jpg", None)],
    post=local_name_mismatch("m.jpg")))

# 23. En-tête local d'un document différent : ordre des noms
cases.append(epub("e23_entete_local_document", [
    (C, CONTAINER.format("o.opf")), ("o.opf", opf('<item id="t" href="t.xhtml"/>', '<itemref idref="t"/>')),
    ("t.xhtml", xhtml('<img src="m.jpg"/>')), ("a.jpg", None), ("m.jpg", None)],
    post=local_name_mismatch("t.xhtml")))

# 24. Même document cité de nombreuses fois, couverture déclarée deux fois (la dernière compte)
cases.append(epub("e24_repetitions", [
    (C, CONTAINER.format("o.opf")),
    ("o.opf", opf('<item id="c1" href="c1.jpg" properties="cover-image"/>'
                  '<item id="c2" href="c2.jpg" properties="nav cover-image"/><item id="t" href="t.xhtml"/>',
                  '<itemref idref="t"/>' * 2000)),
    ("t.xhtml", xhtml('<img src="m.jpg"/>')), ("a.jpg", None), ("c1.jpg", None), ("c2.jpg", None), ("m.jpg", None)]))

# 25. full-path entre apostrophes, deux rootfile, espaces autour du « = »
cases.append(epub("e25_container_variantes", [
    (C, "<container><rootfile full-path = 'x/o.opf'/><rootfile full-path=\"y.opf\"/></container>"),
    ("x/o.opf", opf('<item id = "t" href = "t.xhtml" />', '<itemref idref = "t" />')),
    ("y.opf", opf('<item id="t" href="b.jpg"/>', '<itemref idref="t"/>')),
    ("x/t.xhtml", xhtml('<img src="../m.jpg"/>')), ("a.jpg", None), ("b.jpg", None), ("m.jpg", None)]))

# 26. Balise ouverte sans fin dans l'OPF
cases.append(epub("e26_balise_sans_fin", [
    (C, CONTAINER.format("o.opf")),
    ("o.opf", opf('<item id="t" href="t.xhtml"/>', '<itemref idref="t"/><itemref ' + 'x ' * 2000)),
    ("t.xhtml", xhtml('<img src="m.jpg"/>')), ("a.jpg", None), ("m.jpg", None)]))

# 27. Propriété cover-image dans un autre attribut ou entre apostrophes
cases.append(epub("e27_proprietes", [
    (C, CONTAINER.format("o.opf")),
    ("o.opf", opf("<item id='c' href='c.jpg' properties='cover-image svg'/>"
                  '<item id="d" href="d.jpg" data-properties="cover-image"/><item id="t" href="t.xhtml"/>',
                  '<itemref idref="t"/>')),
    ("t.xhtml", xhtml('<img src="m.jpg"/>')), ("a.jpg", None), ("c.jpg", None), ("d.jpg", None), ("m.jpg", None)]))

# 28. Sans « mimetype » : un CBZ, ordre des noms
cases.append(epub("e28_sans_mimetype", [
    (C, CONTAINER.format("o.opf")), ("o.opf", opf('<item id="t" href="t.xhtml"/>', '<itemref idref="t"/>')),
    ("t.xhtml", xhtml('<img src="m.jpg"/>')), ("a.jpg", None), ("m.jpg", None)], mimetype=None))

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


EXPECTED_UNSUPPORTED = {"e12_bzip2.epub"}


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
    tag = "OK " if same else ("NON LU" if got is None and os.path.basename(path) in EXPECTED_UNSUPPORTED else "ÉCART")
    print(f"{tag:6} {label:36} MosaicView: {exp_txt:30} {h(expected)}  DLL: {h(got)} hr={hr:#x} {dt*1000:.0f} ms")
    return tag


counts = {}
for path in cases:
    tag = compare(path, os.path.basename(path), True)
    counts[tag] = counts.get(tag, 0) + 1
print(f"\nEPUB fabriqués : {counts}")

if REAL:
    real = []
    for root in REAL:
        for dirpath, _dirs, files in os.walk(root):
            real += [os.path.join(dirpath, f) for f in files if f.lower().endswith(".epub")]
    counts = {}
    for i, path in enumerate(sorted(real), 1):
        tag = compare(path, f"réel #{i}", False)
        counts[tag] = counts.get(tag, 0) + 1
    print(f"\nVrais EPUB ({len(real)}) : {counts}")
