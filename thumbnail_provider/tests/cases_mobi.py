"""Livres MOBI et AZW3 de test : compare la page choisie par la DLL
(MosaicViewTestCover) à celle de MosaicView (archive_members.first_page), par
empreinte des octets.

1. Cas fabriqués (tests/mobi_builder.py) : ordre du texte MOBI6 et KF8,
   couverture et vignette déclarées, combo, image absente du livre, replis,
   décompressions, refus (DRM, livre abîmé).
2. Livres abîmés au hasard (graine fixe), à partir de quelques cas.
3. Facultatif : vrais livres, tirés au hasard dans les dossiers donnés
   (au plus 50 en tout, désignés par un numéro).

Arguments : racine de MosaicView, dossier de sortie (vidé), chemin de la DLL
d'essai, puis les dossiers de vrais livres (facultatif)."""
import ctypes
import hashlib
import io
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

import mobi_builder as mb
from modules.qt.archive_members import first_page

if os.path.isdir(OUT):
    shutil.rmtree(OUT)
os.makedirs(OUT)

_counter = [0]


def picture(fmt="PNG"):
    """Image unique (taille différente à chaque appel)"""
    _counter[0] += 1
    buf = io.BytesIO()
    Image.new("RGB", (20 + _counter[0], 30), ((_counter[0] * 37) % 256, 90, 160)).save(buf, fmt)
    return buf.getvalue()


def images(count):
    return [picture() for _i in range(count)]


def write(case, records):
    path = os.path.join(OUT, case + ".mobi")
    mb.write_pdb(path, records)
    return path


def mobi6_records(text, pictures, exth=None, compression=2, encryption=0, extra_flags=0):
    recs = mb.text_records(text, compression, extra_flags)
    r0 = mb.record0(text_len=len(text), text_count=len(recs), compression=compression,
                    encryption=encryption, version=6, first_image=1 + len(recs), exth=exth,
                    extra_flags=extra_flags)
    return [r0] + recs + pictures


def kf8_part(documents, extra_flows=(), first_image=mb.NO_INDEX, exth=None,
             encryption=0, broken_skeleton=False):
    """Enregistrements d'une partie KF8 (comme tests/test_mobi_book.py).
    `documents` : liste de (squelette, [(position d'insertion, fragment)])."""
    flow0 = b""
    skeletons, fragments = [], []
    for number, (skeleton, inserts) in enumerate(documents):
        start = len(flow0)
        flow0 += skeleton
        for offset, fragment in inserts:
            fragments.append((start + offset, number, len(fragment)))
            flow0 += fragment
        skeletons.append((len(inserts), start, len(skeleton)))
    flows = [(0, len(flow0))]
    text = flow0
    for flow in extra_flows:
        flows.append((len(text), len(text) + len(flow)))
        text += flow
    recs = mb.text_records(text)
    n = len(recs)
    skel = mb.skeleton_index(skeletons)
    frag = mb.fragment_index(fragments)
    if broken_skeleton:
        skel = [b"XXXX" + skel[0][4:], skel[1]]
    if first_image == "after":
        first_image = 6 + n
    r0 = mb.record0(text_len=len(text), text_count=n, version=8, first_image=first_image,
                    exth=exth, encryption=encryption, fdst=5 + n, fdst_count=len(flows),
                    skeleton=1 + n, fragment=3 + n)
    return [r0] + recs + skel + frag + [mb.fdst(flows)]


def embed_tag(number):
    return b'<img src="kindle:embed:' + mb.embed(number) + b'?mime=image/png"/>'


def huff_identity(entries):
    """HUFF où chaque octet b du texte compressé désigne l'entrée 255 - b
    (codes de 8 bits), et CDIC de ces entrées (octets, compressée ?)."""
    table1 = struct.pack(">256L", *[(255 << 8) | 0x80 | 8] * 256)
    table2 = struct.pack(">64L", *[0] * 64)
    huff = (b"HUFF\x00\x00\x00\x18" + struct.pack(">LL", 24, 24 + 1024) + b"\x00" * 8
            + table1 + table2)
    body = bytearray()
    offsets = []
    for data, compressed in entries:
        offsets.append(2 * len(entries) + len(body))
        body += struct.pack(">H", len(data) | (0 if compressed else 0x8000)) + data
    cdic = (b"CDIC\x00\x00\x00\x10" + struct.pack(">LL", len(entries), 8)
            + b"".join(struct.pack(">H", o) for o in offsets) + bytes(body))
    return huff, cdic


# ── Cas fabriqués ────────────────────────────────────────────────────────────

cases = []
R = b'<img recindex="%05d">'


def refs(*numbers):
    return b"".join(R % n for n in numbers)


cases.append(write("m01_ordre_texte", mobi6_records(b"<html>" + refs(3, 1, 2) + b"</html>", images(3))))
cases.append(write("m02_hirecindex", mobi6_records(b'<img hirecindex="00002" recindex="00001">' + refs(2), images(2))))
cases.append(write("m03_couverture_non_appelee", mobi6_records(refs(2, 1), images(5), exth={201: 3, 202: 4})))
cases.append(write("m04_couverture_appelee", mobi6_records(refs(2, 4, 1), images(5), exth={201: 3})))
cases.append(write("m05_vignette_sans_texte", mobi6_records(b"", images(3), exth={202: 0})))
cases.append(write("m06_formats", mobi6_records(
    b"", [b"FONT" + b"\x00" * 20, picture("JPEG"), picture("GIF"), picture("BMP")])))
cases.append(write("m07_couverture_egale_vignette", mobi6_records(refs(2), images(3), exth={201: 0, 202: 0})))
cases.append(write("m08_couverture_hors_livre", mobi6_records(refs(2, 1), images(2), exth={201: 40})))
cases.append(write("m09_recindex_hors_livre", mobi6_records(
    b'<img recindex="0"><img recindex="99999999999999999999999"><img recindex="00009">', images(3))))
cases.append(write("m10_recindex_variantes", mobi6_records(
    b"<img recindex='00003'><img recindex = 2><img recindex=\"x1\">", images(3))))
cases.append(write("m11_balises_refusees", mobi6_records(
    b'<IMG recindex="00001"><imgx recindex="00002"><img alt="a>" recindex="00003"><img src=x>recindex="00001"'
    + refs(4), images(4))))
cases.append(write("m12_recindex_mot_colle", mobi6_records(b'<img xrecindex="00002" recindex="00003">', images(3))))
cases.append(write("m13_espaces_octets", mobi6_records(
    b'<img recindex\x1c="00002"><img\x0brecindex\t=\x0c"00003">', images(3))))
cases.append(write("m14_sans_image", mobi6_records(b"<html></html>", [b"FONT" + b"\x00" * 20])))
cases.append(write("m15_drm", mobi6_records(refs(1), images(2), encryption=2)))
cases.append(write("m16_donnees_fin", mobi6_records(refs(2, 1) * 300, images(2), extra_flags=3)))

# Compression inconnue : repli sur l'ordre des enregistrements
recs = mobi6_records(refs(2, 1), images(3), compression=1, exth={201: 2})
cases.append(write("m17_sans_compression_couverture", recs))
r0 = bytearray(recs[0])
struct.pack_into(">H", r0, 0, 99)
cases.append(write("m18_compression_inconnue", [bytes(r0)] + recs[1:]))
recs = mobi6_records(refs(2, 1), images(3), compression=1)
r0 = bytearray(recs[0])
struct.pack_into(">H", r0, 0, 99)
cases.append(write("m19_compression_inconnue_sans_couverture", [bytes(r0)] + recs[1:]))

# HUFF/CDIC
entries = [(bytes([255 - i]), False) for i in range(256)]
huff, cdic = huff_identity(entries)
text = refs(2, 1)
r0 = mb.record0(text_len=len(text), text_count=1, compression=17480, version=6,
                first_image=2, huff_first=4, huff_count=2)
cases.append(write("m20_huffcdic", [r0, text] + images(2) + [huff, cdic]))
entries = [(b"x", False)] * 256
entries[255 - ord("a")] = (b"<img ", False)
entries[255 - ord("b")] = (b"a", True)
entries[255 - ord("c")] = (b'recindex="00002">', False)
huff, cdic = huff_identity(entries)
r0 = mb.record0(text_len=40, text_count=1, compression=17480, version=6,
                first_image=2, huff_first=4, huff_count=2)
cases.append(write("m21_huffcdic_entree_compressee", [r0, b"bc"] + images(2) + [huff, cdic]))
entries[255 - ord("b")] = (b"b", True)
huff, cdic = huff_identity(entries)
cases.append(write("m22_huffcdic_boucle", [r0, b"bc"] + images(2) + [huff, cdic]))

# KF8
head, tail = b"<html><body>", b"</body></html>"
cases.append(write("k01_fragments", kf8_part(
    [(head + tail, [(len(head), embed_tag(3)), (len(head), embed_tag(1))]),
     (head + embed_tag(2) + tail, [])], first_image="after") + images(3)))
svg = b'<svg><image xlink:href="kindle:embed:' + mb.embed(2) + b'"/></svg>'
cases.append(write("k02_flux_svg", kf8_part(
    [(b'<img src="kindle:flow:0001?mime=image/svg+xml"/>' + embed_tag(1), [])],
    extra_flows=[svg], first_image="after") + images(2)))
cases.append(write("k03_index_abime", kf8_part(
    [(b"<html></html>", [(6, embed_tag(3)), (6, embed_tag(1))]), (embed_tag(2), [])],
    first_image="after", broken_skeleton=True) + images(3)))
cases.append(write("k04_couverture_exth", kf8_part(
    [(embed_tag(2) + embed_tag(1), [])], first_image="after", exth={201: 2, 202: 3}) + images(4)))
cases.append(write("k05_exth_121_sans_boundary", kf8_part(
    [(embed_tag(2) + embed_tag(1), [])], first_image="after", exth={121: 3}) + images(2)))
cases.append(write("k06_image_absente_en_tete", kf8_part(
    [(embed_tag(1) + embed_tag(2), [])], first_image="after") + [mb.PLACEHOLDER + b"\x00" * 8] + images(1)))
cases.append(write("k07_image_absente_ensuite", kf8_part(
    [(embed_tag(1) + embed_tag(2), [])], first_image="after") + images(1) + [mb.PLACEHOLDER]))
cases.append(write("k08_balises_image", kf8_part(
    [(b'<svg:image xlink:href="kindle:embed:' + mb.embed(3) + b'"/>' + embed_tag(1), [])],
    first_image="after") + images(3)))
cases.append(write("k09_octets_non_ascii", kf8_part(
    [("<img data-é='x' src=\"kindle:embed:".encode() + mb.embed(2) + b'">'
      + b'<img src\x1c="kindle:embed:' + mb.embed(3) + b'">' + embed_tag(1), [])],
    first_image="after") + images(3)))
cases.append(write("k10_embed_invalide", kf8_part(
    [(b'<img src="kindle:embed:0000"><img src="kindle:embed:00w1"><img src="xkindle:embed:0001">'
      + embed_tag(2), [])], first_image="after") + images(2)))
cases.append(write("k11_couverture_absente", kf8_part(
    [(embed_tag(2), [])], first_image="after", exth={201: 0}) + [mb.PLACEHOLDER] + images(1)))
cases.append(write("k12_drm", kf8_part([(embed_tag(1), [])], first_image="after", encryption=1) + images(1)))

# Combo
mobi_text = refs(1, 2, 3)
m_recs = mb.text_records(mobi_text)
first = 1 + len(m_recs)
boundary = first + 3 + 1
m0 = mb.record0(text_len=len(mobi_text), text_count=len(m_recs), version=6,
                first_image=first, exth={121: boundary})
pics = images(3)
cases.append(write("c01_combo", [m0] + m_recs + pics + [mb.BOUNDARY]
                   + kf8_part([(embed_tag(3) + embed_tag(2) + embed_tag(1), [])], first_image=17)))
m0c = mb.record0(text_len=len(mobi_text), text_count=len(m_recs), version=6,
                 first_image=first, exth={121: boundary, 201: 1})
cases.append(write("c02_combo_couverture_partie_mobi6", [m0c] + m_recs + images(3) + [mb.BOUNDARY]
                   + kf8_part([(embed_tag(3), [])], first_image=17)))
cases.append(write("c03_combo_drm_kf8", [m0] + m_recs + images(3) + [mb.BOUNDARY]
                   + kf8_part([(embed_tag(3), [])], first_image=17, encryption=1)))
m0b = mb.record0(text_len=0, text_count=0, version=6, first_image=1, exth={121: 2})
cases.append(write("c04_combo_boundary_faux", [m0b] + images(2)))

# Fichiers abîmés
p = write("x01_table_desordre", mobi6_records(refs(1), images(2)))
data = bytearray(open(p, "rb").read())
struct.pack_into(">L", data, 78 + 8, struct.unpack_from(">L", data, 78 + 16)[0] + 5)
open(p, "wb").write(bytes(data))
cases.append(p)
p = write("x02_tronque", mobi6_records(refs(2, 1), images(3)))
with open(p, "r+b") as f:
    f.truncate(os.path.getsize(p) - 40)
cases.append(p)
p = os.path.join(OUT, "x03_en_tete_seul.mobi")
open(p, "wb").write(b"\x00" * 60 + b"BOOKMOBI" + b"\x00" * 10)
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


def expected_cover(path):
    try:
        fp = first_page(path)
        return (fp[1] if fp else None), (repr(fp[0]) if fp else "aucune")
    except Exception as e:  # erreur de lecture : pas de couverture attendue
        return None, f"erreur {type(e).__name__}"


def h(b):
    return hashlib.sha1(b).hexdigest()[:10] if b is not None else "-"


def compare(path, label, quiet=False):
    expected, exp_txt = expected_cover(path)
    got, hr = dll_cover(path)
    same = got == expected
    if not quiet or not same:
        print(f"{'OK ' if same else 'ECART'} {label:42} MosaicView: {exp_txt:28} {h(expected)}  DLL: {h(got)} hr={hr:#x}")
    return same


ok = bad = 0
for path in cases:
    same = compare(path, os.path.basename(path))
    ok += same
    bad += not same
print(f"\nCas fabriqués : {ok} conformes, {bad} écarts")


# ── Livres abîmés au hasard ──────────────────────────────────────────────────

SEEDS = ["m01_ordre_texte", "m03_couverture_non_appelee", "m16_donnees_fin", "m20_huffcdic",
         "m21_huffcdic_entree_compressee", "k01_fragments", "k02_flux_svg", "k04_couverture_exth",
         "k07_image_absente_ensuite", "c01_combo"]
rng = random.Random(20261208)
fuzz_dir = os.path.join(OUT, "abimes")
os.makedirs(fuzz_dir)
fz_ok = fz_bad = 0
with_cover = 0
for seed in SEEDS:
    original = open(os.path.join(OUT, seed + ".mobi"), "rb").read()
    count = struct.unpack_from(">H", original, 76)[0]
    starts = [struct.unpack_from(">L", original, 78 + 8 * i)[0] for i in range(count)] + [len(original)]
    for k in range(250):
        data = bytearray(original)
        # Un enregistrement visé (en-têtes et index le plus souvent), ou la table
        rec = rng.randrange(count)
        lo, hi = (starts[rec], starts[rec + 1]) if rng.random() < 0.9 else (60, 78 + 8 * count)
        for _i in range(rng.randint(1, 6)):
            if hi > lo:
                pos = rng.randrange(lo, hi)
                data[pos] = rng.choice([0, 0xFF, 0x80, rng.randrange(256), data[pos] ^ (1 << rng.randrange(8))])
        if rng.random() < 0.05:
            del data[rng.randrange(len(data)):]
        path = os.path.join(fuzz_dir, f"{seed}_{k:03d}.mobi")
        open(path, "wb").write(bytes(data))
        same = compare(path, os.path.basename(path), quiet=True)
        fz_ok += same
        fz_bad += not same
        if same and expected_cover(path)[0] is not None:
            with_cover += 1
        if same:
            os.remove(path)
print(f"Livres abîmés : {fz_ok} conformes ({with_cover} avec une couverture), {fz_bad} écarts (gardés dans {fuzz_dir})")


# ── Vrais livres (facultatif) ────────────────────────────────────────────────

if REAL:
    found = []
    for folder in REAL:
        for dirpath, dirnames, filenames in os.walk(folder):
            found.extend(os.path.join(dirpath, f) for f in filenames
                         if os.path.splitext(f)[1].lower() in (".mobi", ".azw", ".azw3", ".prc"))
    found.sort()
    sample = random.Random(7).sample(found, min(50, len(found)))
    re_ok = re_bad = re_none = 0
    for number, path in enumerate(sample, 1):
        same = compare(path, f"livre {number}")
        re_ok += same
        re_bad += not same
        re_none += same and expected_cover(path)[0] is None
    print(f"Vrais livres : {re_ok} conformes (dont {re_none} sans couverture), {re_bad} écarts, sur {len(found)} trouvés")
