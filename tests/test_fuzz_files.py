"""Fichiers abîmés ou piégés passés par les vrais lecteurs : images
(entries.create_entry), CBZ/EPUB, CBT, livres MOBI et documents DjVu
(lecteurs d'archive_members et create_page_entry d'archive_loader).

Régressions :
- detect_archive_type lit le membre « mimetype » d'un ZIP sans jamais le
  décompresser en entier (bombe de décompression : quelques Ko qui
  deviennent plusieurs Go, à chaque ouverture et dans chaque lot) ;
- epub_reading_order refuse un document de l'EPUB plus grand que
  MAX_MEMBER_SIZE (l'ordre des noms prend le relais) ;
- une résolution NaN ou infinie dans l'en-tête d'une image vaut absence de
  résolution (l'enregistrement de la page levait ValueError) ;
- un GIF plus grand que son format ne peut le décrire est une page
  illisible (affiché, il ne pouvait plus être retouché) ;
- la réécriture d'un ComicInfo.xml garde tout son contenu et se relit
  toujours (test_comic_info.py : cas qui donnaient un fichier illisible) ;
- une archive abîmée signalée par zipfile au moyen d'une exception de
  Python (zlib.error, LZMAError, NotImplementedError, RuntimeError,
  UnicodeDecodeError) est une erreur attendue, jamais écrite dans le journal
  des erreurs ; un appel incorrect du programme (TypeError, KeyError) l'est
  toujours.

Fuzzing reproductible, à graine fixe (`SEED`) : images et archives de
synthèse abîmées par des mutations aveugles. Une image dont l'en-tête annonce
plus de 4 millions de pixels est écartée avant tout décodage : la suite ne
réserve jamais de grosse mémoire. La campagne longue, à graine aléatoire et
sous limite de mémoire, est fuzz/fuzz_files.py.
"""
import io
import math
import os
import random
import tarfile
import tracemalloc
import zipfile

import pytest
from PIL import Image

import ast_loader
from modules.qt import archive_names, entries, error_log, removed_tags
from modules.qt.archive_members import open_archive
from modules.qt.archive_names import open_zip, read_zip_member
from modules.qt.archive_type_detector import detect_archive_type
from modules.qt.converted_cbz import write_cbz
from modules.qt.image_ops import convert_image_data
from modules.qt.page_cleaning import CleaningSteps, clean_cbz_pages
from modules.qt.page_dimensions import resize_cbz_pages
from modules.qt.page_tag_removal import delete_if_only_tags, remove_tags
from modules.qt.page_tags import TagIndex, image_digest_of, image_part
from modules.qt.page_weight import compress_cbz_pages
from modules.qt.system_files import system_files_of
from modules.qt.tag_restore import NameTakenError, restore_tags
from modules.qt.target_size import ABOVE, KEPT, REACHED, convert_page_to_target

SEED = 20261028
EXTS = archive_names.IMAGE_EXTS

# Avertissements de Pillow sur les images volontairement abîmées (EXIF
# tronqué, balise TIFF hors du fichier, taille d'image annoncée énorme) :
# attendus, ils ne signalent aucun défaut
pytestmark = [pytest.mark.filterwarnings("ignore::UserWarning"),
              pytest.mark.filterwarnings("ignore::PIL.Image.DecompressionBombWarning")]


# ---------------------------------------------------------------------------
# Membres annexes d'un ZIP : lecture bornée
# ---------------------------------------------------------------------------

def _zip_with_big_member(path, name, size, before=()):
    chunk = b"\0" * (1024 * 1024)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as zf:
        for member, data in before:
            zf.writestr(member, data)
        with zf.open(name, "w") as out:
            for _i in range(size // len(chunk)):
                out.write(chunk)
        zf.writestr("001.jpg", b"x")


def test_detect_archive_type_never_decompresses_a_whole_mimetype(tmp_path):
    """« mimetype » de 64 Mo (64 Ko dans le fichier) : lu sur quelques
    octets. Il était décompressé en entier en mémoire."""
    path = tmp_path / "a.cbz"
    _zip_with_big_member(path, "mimetype", 64 * 1024 * 1024)
    tracemalloc.start()
    try:
        assert detect_archive_type(str(path)) == "CBZ"
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 8 * 1024 * 1024, f"pic de {peak // 1024} Ko"


def test_detect_archive_type_still_recognises_an_epub(tmp_path):
    path = tmp_path / "a.epub"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("mimetype", "application/epub+zip")
        zf.writestr("001.jpg", b"x")
    assert detect_archive_type(str(path)) == "EPUB"


def _epub(path, padding=0):
    """EPUB dont l'ordre du livre (b puis a) n'est pas celui des noms."""
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("mimetype", "application/epub+zip")
        zf.writestr("META-INF/container.xml",
                    '<container><rootfile full-path="c.opf"/></container>' + " " * padding)
        zf.writestr("c.opf", '<package><manifest><item id="d" href="t.xhtml"/></manifest>'
                             '<spine><itemref idref="d"/></spine></package>')
        zf.writestr("t.xhtml", '<html><img src="b.jpg"/><img src="a.jpg"/></html>')
        zf.writestr("a.jpg", b"x")
        zf.writestr("b.jpg", b"y")


def test_epub_reading_order_refuses_an_oversized_document(tmp_path, monkeypatch):
    path = tmp_path / "a.epub"
    _epub(path, padding=500)
    with zipfile.ZipFile(path) as zf:
        assert archive_names.epub_reading_order(zf, ["a.jpg", "b.jpg"]) == ["b.jpg", "a.jpg"]
        monkeypatch.setattr(archive_names, "MAX_MEMBER_SIZE", 400)
        read = []
        original_read = zf.read
        monkeypatch.setattr(zf, "read", lambda info, *a: read.append(info.filename) or original_read(info, *a))
        assert archive_names.epub_reading_order(zf, ["a.jpg", "b.jpg"]) == ["a.jpg", "b.jpg"]
    assert "META-INF/container.xml" not in read


# ---------------------------------------------------------------------------
# Résolution NaN ou infinie
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("dpi", [(math.nan, math.nan), (math.inf, 300), (300, -math.inf), math.nan])
def test_nan_or_infinite_resolution_means_no_resolution(dpi):
    img = Image.new("RGB", (4, 4))
    img.info["dpi"] = dpi
    assert entries.image_dpi(img) is None


def test_page_with_a_nan_resolution_can_be_saved():
    buf = io.BytesIO()
    Image.new("RGB", (8, 6), (10, 20, 30)).save(buf, "PNG")
    entry = entries.create_entry("p.png", buf.getvalue(), EXTS)
    img = entries.ensure_image_loaded(entry)
    img.info["dpi"] = (math.nan, math.nan)
    out = entries.save_image_to_bytes(entry)
    assert not entries.create_entry("p.png", out, EXTS)["is_corrupted"]


def test_resolution_too_big_for_the_file_is_left_out_and_any_other_is_kept():
    """PNG et BMP (opaque et transparent) : une résolution qui ne tient pas
    dans le fichier n'empêche pas d'écrire la page ; toute autre est gardée,
    même invraisemblable."""
    for mode in ("RGB", "RGBA"):
        img = Image.new(mode, (8, 6))
        for fmt in ("PNG", "BMP"):
            for dpi in (300, 50_000, 109_000_000):
                with Image.open(io.BytesIO(entries.encode_page(img, fmt, dpi=(300, dpi)))) as out:
                    assert out.info["dpi"] == pytest.approx((300, dpi), rel=1e-4), (mode, fmt)
            for dpi in (2_130_706_732, 2 ** 40):
                with Image.open(io.BytesIO(entries.encode_page(img, fmt, dpi=(300, dpi)))) as out:
                    out.load()
                    assert out.size == (8, 6), (mode, fmt)


# ---------------------------------------------------------------------------
# GIF plus grand que son format ne peut le décrire
# ---------------------------------------------------------------------------

def _gif(left=0):
    buf = io.BytesIO()
    Image.new("P", (24, 16)).save(buf, "GIF")
    data = bytearray(buf.getvalue())
    pos = data.index(b"\x2c")  # descripteur de l'image : position x sur 2 octets
    data[pos + 1:pos + 3] = left.to_bytes(2, "little")
    return bytes(data)


def test_gif_wider_than_its_format_is_unreadable():
    """Image incluse placée à x = 65 535 : Pillow annonce 65 559 pixels de
    large, au-delà de ce qu'un GIF peut décrire. Elle était affichée, puis
    toute retouche échouait (réenregistrement impossible en GIF)."""
    entry = entries.create_entry("p.gif", _gif(left=65535), EXTS)
    assert entry["is_corrupted"]
    assert entry["corruption_reason"] == "Dimensions invalides: 65559x16"
    assert not entries.create_entry("p.gif", _gif(), EXTS)["is_corrupted"]


# ---------------------------------------------------------------------------
# Erreurs de zipfile : attendues ; appels incorrects : non
# ---------------------------------------------------------------------------

def _zip(member, data, method=zipfile.ZIP_STORED):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(member, data, compress_type=method)
    return bytearray(buf.getvalue())


def _patch(b, signature, offset, value, width=2):
    pos = bytes(b).index(signature)
    old = int.from_bytes(b[pos + offset:pos + offset + width], "little")
    b[pos + offset:pos + offset + width] = value(old).to_bytes(width, "little")
    return b


def _unknown_method():
    return _patch(_zip("a.jpg", b"abc"), b"PK\x01\x02", 10, lambda _v: 98)


def _encrypted():
    return _patch(_zip("a.jpg", b"abc"), b"PK\x01\x02", 8, lambda v: v | 1)


def _bad_deflate():
    b = _zip("a.jpg", bytes(range(256)) * 8, zipfile.ZIP_DEFLATED)
    pos = bytes(b).index(b"PK\x03\x04") + 30 + len("a.jpg")
    b[pos] = 0xFF  # bloc de type réservé : « invalid block type »
    return b


def _bad_lzma():
    b = _zip("a.jpg", bytes(range(256)) * 8, zipfile.ZIP_LZMA)
    pos = bytes(b).index(b"PK\x03\x04") + 30 + len("a.jpg") + 9
    b[pos:pos + 16] = b"\xff" * 16
    return b


def _bad_local_name():
    b = _patch(_zip("ab.jpg", b"abc"), b"PK\x03\x04", 6, lambda v: v | 0x800)
    b[bytes(b).index(b"PK\x03\x04") + 30 + 1] = 0xB3
    return b


@pytest.mark.parametrize("make, kind", [
    (_unknown_method, NotImplementedError), (_encrypted, RuntimeError), (_bad_deflate, Exception),
    (_bad_lzma, Exception), (_bad_local_name, UnicodeDecodeError)])
def test_damaged_zip_errors_are_expected(make, kind):
    with zipfile.ZipFile(io.BytesIO(bytes(make()))) as zf:
        with pytest.raises(kind) as raised:
            zf.read(zf.infolist()[0])
    assert not isinstance(raised.value, (OSError, zipfile.BadZipFile)), "cas déjà reconnu par sa classe"
    assert error_log.is_expected_error(raised.value)


def test_damaged_compressed_cbt_errors_are_expected():
    """CBT compressé (gzip) abîmé : la décompression, faite par gzip pour
    tarfile, lève zlib.error depuis le module gzip ; elle était écrite dans
    le journal des erreurs à la lecture de la page."""
    import gzip
    import zlib
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for k in range(3):
            data = bytes((i * 7919 + k) % 251 for i in range(20000))
            info = tarfile.TarInfo(f"00{k}.jpg")
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    damaged = bytearray(gzip.compress(buf.getvalue(), mtime=0))
    damaged[410] ^= 0xFF
    with pytest.raises(zlib.error) as raised:
        with tarfile.open(fileobj=io.BytesIO(bytes(damaged)), mode="r:*") as tf:
            for member in tf.getmembers():
                tf.extractfile(member).read()
    assert error_log.is_expected_error(raised.value)


def test_program_errors_raised_inside_zipfile_are_still_unexpected():
    with zipfile.ZipFile(io.BytesIO(bytes(_zip("a.jpg", b"abc")))) as zf:
        with pytest.raises(KeyError) as missing:
            zf.getinfo("absent.jpg")
        with pytest.raises(TypeError) as wrong:
            zf.setpassword("texte")  # bytes attendu
    assert not error_log.is_expected_error(missing.value)
    assert not error_log.is_expected_error(wrong.value)


# ---------------------------------------------------------------------------
# Fuzzing reproductible
# ---------------------------------------------------------------------------

def _image_seeds():
    base = Image.new("RGB", (24, 16), (200, 30, 30))
    seeds = []
    for ext, img, fmt, kw in [
            (".jpg", base, "JPEG", {}), (".jpg", base.convert("CMYK"), "JPEG", {}),
            (".png", base.convert("RGBA"), "PNG", {}), (".png", base.convert("P"), "PNG", {"transparency": 0}),
            (".png", base.convert("I;16"), "PNG", {}), (".gif", base, "GIF", {}),
            (".webp", base, "WEBP", {}), (".tif", base, "TIFF", {"compression": "tiff_lzw", "dpi": (300, 300)}),
            (".tif", base.convert("1"), "TIFF", {"compression": "group4"}), (".bmp", base, "BMP", {}),
            (".ico", base.resize((32, 32)), "ICO", {})]:
        buf = io.BytesIO()
        img.save(buf, fmt, **kw)
        seeds.append((ext, buf.getvalue()))
    return seeds


_LIMITS = [0, 1, 0x7F, 0x80, 0xFF, 0x7FFF, 0xFFFF, 0x7FFFFFFF, 0xFFFFFFFF]


def _mutate(rng, data, keep=0):
    b = bytearray(data)
    for _i in range(rng.choice((1, 1, 2, 4))):
        if len(b) <= keep + 4:
            break
        pos = rng.randrange(keep, len(b) - 4)
        op = rng.randrange(6)
        if op == 0:
            b[pos] ^= 1 << rng.randrange(8)
        elif op == 1:
            b[pos] = rng.choice((0, 0xFF, 0x80, rng.randrange(256)))
        elif op == 2:
            width = rng.choice((2, 4))
            value = rng.choice(_LIMITS) & ((1 << (8 * width)) - 1)
            b[pos:pos + width] = value.to_bytes(width, rng.choice(("little", "big")))
        elif op == 3:
            del b[rng.randrange(max(keep + 1, len(b) // 4), len(b)):]
        elif op == 4:
            b[pos:pos] = bytes(rng.randrange(256) for _j in range(rng.randint(1, 32)))
        else:
            del b[pos:pos + rng.randint(1, 32)]
    return bytes(b)


def _small_enough(data):
    """En-tête lisible et au plus 4 millions de pixels, ou illisible (rien à
    réserver) : sinon l'entrée est écartée avant tout décodage."""
    try:
        with Image.open(io.BytesIO(data)) as img:
            return img.size[0] * img.size[1] <= 4_000_000
    except Exception:  # noqa: BLE001
        return True


def test_damaged_images_never_break_page_creation():
    """create_entry ne lève jamais ; une page acceptée s'affiche et se
    réenregistre en une image lisible."""
    seeds = _image_seeds()
    rng = random.Random(SEED)
    tried = 0
    for _i in range(500):
        ext, data = rng.choice(seeds)
        data = _mutate(rng, data)
        if not _small_enough(data):
            continue
        tried += 1
        msg = f"graine {SEED}, entrée {_i}, {ext}"
        entry = entries.create_entry("Aaaa/p" + ext, data, EXTS)
        if entry["is_corrupted"]:
            continue
        assert entry["img_width"] > 0 and entry["img_height"] > 0, msg
        assert entries.ensure_image_loaded(entry) is not None, msg
        if entry.get("is_animated_gif") or entry.get("is_animated_image") or entry.get("is_multipage_tiff"):
            continue
        out = entries.save_image_to_bytes(entry)
        assert not entries.create_entry(entry["orig_name"], out, EXTS)["is_corrupted"], msg
    assert tried > 400


def test_damaged_images_are_converted_or_refused_cleanly():
    """« Convertir ou compresser » une page abîmée mais affichable, par
    qualité (convert_image_data) et par poids maximum (convert_page_to_target) :
    une page lisible, et une issue conforme à son poids réel."""
    seeds = _image_seeds()
    rng = random.Random(SEED)
    converted = 0
    for _i in range(400):
        ext, data = rng.choice(seeds)
        data = _mutate(rng, data)
        if not _small_enough(data):
            continue
        entry = entries.create_entry("Aaaa/p" + ext, data, EXTS)
        if entry["is_corrupted"] or entry["img_width"] * entry["img_height"] > 100_000:
            continue
        fmt = rng.choice(("PNG", "JPEG", "WEBP", "AVIF", "BMP", "TIFF", "GIF"))
        target_fmt = rng.choice(("JPEG", "WEBP", "AVIF"))
        limit = rng.choice((1, 300, 600, 1000, 10 ** 9))
        msg = f"graine {SEED}, entrée {_i}, {ext}, {fmt}, {target_fmt} {limit}"

        new_entry, failure = convert_image_data(entry, fmt, rng.randint(1, 100))
        assert failure is None, (msg, failure)
        assert not entries.create_entry(new_entry["orig_name"], new_entry["bytes"], EXTS)["is_corrupted"], msg

        new_entry, failure, outcome, _quality = convert_page_to_target(entry, target_fmt, limit)
        assert failure is None, (msg, failure)
        if new_entry is None:
            assert outcome == (KEPT if len(data) <= limit else ABOVE), msg
            continue
        converted += 1
        assert outcome == (REACHED if len(new_entry["bytes"]) <= limit else ABOVE), msg
        assert not entries.create_entry(new_entry["orig_name"], new_entry["bytes"], EXTS)["is_corrupted"], msg
    assert converted > 50


def _readers():
    """create_page_entry du chargeur (Qt : extraite par AST), avec l'exception
    du vrai lecteur commun (archive_members, sans Qt), qui lit les pages."""
    from modules.qt.archive_members import AlteredMemberError
    return ast_loader.load("archive_loader.py", {"create_page_entry"},
                           create_entry=entries.create_entry, IMAGE_EXTS=EXTS,
                           AlteredMemberError=AlteredMemberError)


@pytest.fixture
def logged(monkeypatch):
    """Erreurs que create_page_entry enverrait au journal des erreurs."""
    unexpected = []
    monkeypatch.setattr(error_log, "log_if_unexpected",
                        lambda exc, *a, **k: unexpected.append(exc) if not error_log.is_expected_error(exc)
                        else None)
    return unexpected


# Fichiers système que les lots retirent (system_files) ; « ._002.jpg » n'a pas
# la signature AppleDouble : il est gardé
_SYSTEM_FILES = (("Thumbs.db", b"Aaaa"), ("Bbbb/desktop.ini", b"Aaaa"),
                 ("__MACOSX/._001.jpg", b"\0\5\x16\7Aaaa"), ("._001.jpg", b"\0\5\x16\7Aaaa"),
                 ("._002.jpg", b"Aaaa"))


def _zip_seed(rng, seeds, system_files=()):
    buf = io.BytesIO()
    methods = (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED, zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA)
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("ComicInfo.xml", "<ComicInfo/>", compress_type=rng.choice(methods))
        for name in ("001.jpg", "Bbbb/002.png", "003.gif"):
            zf.writestr(name, rng.choice(seeds)[1], compress_type=rng.choice(methods))
        for name, content in system_files:
            zf.writestr(name, content, compress_type=rng.choice(methods))
    b = bytearray(buf.getvalue())
    # Champs d'en-tête : méthode, drapeaux (chiffrement, UTF-8), tailles
    for _i in range(rng.randint(0, 2)):
        spots = [i for i in range(len(b)) if b[i:i + 4] in (b"PK\x01\x02", b"PK\x03\x04")]
        pos = rng.choice(spots)
        off = rng.choice((6, 8, 10, 18, 20, 22, 24))
        value = rng.choice((0, 1, 8, 12, 14, 98, 0x0001, 0x0800, 0xFFFF))
        b[pos + off:pos + off + 2] = value.to_bytes(2, "little")
    return bytes(b)


def test_damaged_cbz_pages_are_read_like_the_loader(tmp_path, logged):
    """La lecture de LoadWorker.load_archive : detect_archive_type, liste
    des noms, puis chaque page par create_page_entry, qui ne lève jamais ;
    jamais plus d'octets que la taille annoncée ; aucune erreur d'une
    archive abîmée envoyée au journal des erreurs."""
    ns = _readers()
    seeds = _image_seeds()
    rng = random.Random(SEED + 1)
    path = tmp_path / "a.cbz"
    for i in range(300):
        data = _zip_seed(rng, seeds)
        path.write_bytes(_mutate(rng, data, keep=4) if rng.random() < 0.6 else data)
        msg = f"graine {SEED}, entrée {i}"
        assert detect_archive_type(str(path)) in ("CBZ", None), msg
        try:
            with open_archive(str(path), "CBZ") as archive:
                for member in archive.files():
                    if member.size >= 4 * 1024 * 1024:
                        continue
                    entry, _message = ns["create_page_entry"](
                        member.name, lambda m=member: archive.read(m))
                    if entry["bytes"] is not None:
                        assert len(entry["bytes"]) <= member.size, msg
        except Exception as e:  # noqa: BLE001
            # Archive refusée en entier (message « archive invalide ») : le
            # chargeur n'écrit au journal qu'une erreur inattendue
            assert error_log.is_expected_error(e), f"{msg} : {e!r}"
        assert not logged, f"{msg} : {logged!r}"


def _small_pages(data):
    """Aucune page de l'archive n'annonce de dimensions énormes."""
    try:
        with open_zip(io.BytesIO(data)) as zf:
            return all(_small_enough(read_zip_member(zf, m)) for m in zf.infolist()
                       if m.file_size < 4 * 1024 * 1024 and m.filename.lower().endswith(EXTS))
    except Exception:  # noqa: BLE001
        return True   # archive refusée à la lecture : aucune page décodée


def _some_system_files(rng):
    return rng.sample(_SYSTEM_FILES, rng.randint(1, 3)) if rng.random() < 0.4 else ()


def _check_only_system_files_removed(path, names, msg):
    """Seuls des fichiers système ont été retirés de la BD réécrite, et tous."""
    for name in names:
        *folders, last = name.lower().split("/")
        assert (last in ("thumbs.db", "desktop.ini") or last.startswith("._")
                or "__macosx" in folders), f"{msg} : {name!a}"
    with open_archive(str(path), "CBZ") as archive:
        assert not system_files_of(archive).names, msg


def test_damaged_cbz_pages_are_compressed_or_left_untouched(tmp_path):
    """« Réduire le poids des pages des BD » (page_weight.compress_cbz_pages) sur des
    archives abîmées : refusée, l'archive reste intacte ; réécrite, elle garde
    tous ses fichiers, lisibles, sauf ses fichiers système."""
    seeds = _image_seeds()
    rng = random.Random(SEED + 7)
    path = tmp_path / "a.cbz"
    rewritten = cleaned = 0
    for i in range(150):
        data = _zip_seed(rng, seeds, _some_system_files(rng))
        data = _mutate(rng, data, keep=4) if rng.random() < 0.5 else data
        if not _small_pages(data):
            continue
        path.write_bytes(data)
        msg = f"graine {SEED}, entrée {i}"
        result = None
        try:
            result = compress_cbz_pages(str(path), rng.choice((1, 300, 1000)),
                                        lambda dims: (max(dims), {}), write_cbz, permanent=True)
        except Exception as e:  # noqa: BLE001
            assert error_log.is_expected_error(e), f"{msg} : {e!r}"
        if result is None or not (result.compressed or result.system_files):
            assert path.read_bytes() == data, msg
            continue
        rewritten += bool(result.compressed)
        cleaned += bool(result.system_files)
        _check_only_system_files_removed(path, result.system_files, msg)
        with open_zip(str(path)) as after, open_zip(io.BytesIO(data)) as before:
            assert after.testzip() is None, msg
            assert (sum(not m.is_dir() for m in after.infolist())
                    == sum(not m.is_dir() for m in before.infolist()) - len(result.system_files)), msg
    assert rewritten > 20 and cleaned > 5


def test_damaged_cbz_pages_are_reduced_or_left_untouched(tmp_path):
    """« Redimensionner les pages des BD » (page_dimensions.resize_cbz_pages)
    sur des archives abîmées : refusée, l'archive reste intacte ; réécrite, elle
    garde tous ses fichiers, lisibles, sauf ses fichiers système."""
    seeds = _image_seeds()
    rng = random.Random(SEED + 9)
    path = tmp_path / "a.cbz"
    rewritten = cleaned = 0
    for i in range(150):
        data = _zip_seed(rng, seeds, _some_system_files(rng))
        data = _mutate(rng, data, keep=4) if rng.random() < 0.5 else data
        if not _small_pages(data):
            continue
        path.write_bytes(data)
        msg = f"graine {SEED}, entrée {i}"
        result = None
        try:
            result = resize_cbz_pages(str(path), rng.choice((1, 5, 20)), rng.randrange(2), False,
                                      None, write_cbz, permanent=True)
        except Exception as e:  # noqa: BLE001
            assert error_log.is_expected_error(e), f"{msg} : {e!r}"
        if result is None or not (result.resized or result.system_files):
            assert path.read_bytes() == data, msg
            continue
        rewritten += bool(result.resized)
        cleaned += bool(result.system_files)
        _check_only_system_files_removed(path, result.system_files, msg)
        with open_zip(str(path)) as after, open_zip(io.BytesIO(data)) as before:
            assert after.testzip() is None, msg
            assert (sum(not m.is_dir() for m in after.infolist())
                    == sum(not m.is_dir() for m in before.infolist()) - len(result.system_files)), msg
    assert rewritten > 20 and cleaned > 5


def test_damaged_cbz_loses_only_its_tags_or_is_left_untouched(tmp_path, monkeypatch):
    """« Supprimer les tags dans toutes les BD d'un dossier » (page_tag_removal.remove_tags) sur des archives
    abîmées, dont une page sert de tag : refusée, l'archive reste intacte ;
    réécrite, elle ne perd que les copies de ce tag et ses fichiers système, et
    les perd tous ; supprimée, toutes ses pages étaient des copies de ce tag. Le
    tag réintégré (tag_restore) lui rend toutes ses pages, dans l'ordre."""
    seeds = _image_seeds()
    rng = random.Random(SEED + 8)
    path = tmp_path / "a.cbz"
    (tmp_path / "temp").mkdir()
    monkeypatch.setattr(removed_tags, "get_mosaicview_temp_dir", lambda: str(tmp_path / "temp"))
    store = removed_tags.RemovedTags()
    restored = 0

    def pages():
        with open_archive(str(path), "CBZ") as archive:
            system = system_files_of(archive)
            return [archive.read(m) for m in archive.images() if system.keeps(m)]
    rewritten = cleaned = 0
    for i in range(150):
        data = _zip_seed(rng, seeds, _some_system_files(rng))
        data = _mutate(rng, data, keep=4) if rng.random() < 0.5 else data
        path.write_bytes(data)
        msg = f"graine {SEED}, entrée {i}"
        result = None
        try:
            before = pages()
            tag = rng.choice(before) if before else b"Aaaa"
            result = remove_tags(str(path), "CBZ", TagIndex([tag]), write_cbz, None, None,
                                 permanent=True, zip_kwargs={"compression": 0},
                                 record=store.comic(str(path)))
        except Exception as e:  # noqa: BLE001
            assert error_log.is_expected_error(e), f"{msg} : {e!r}"
        if result is None or not (result.removed or result.system_files):
            assert path.read_bytes() == data, msg
            continue
        rewritten += bool(result.removed)
        others = [page for page in before if image_part(page) != image_part(tag)]
        if result.deleted:
            assert before and not others and not path.exists(), msg
        else:
            cleaned += bool(result.system_files)
            _check_only_system_files_removed(path, result.system_files, msg)
            assert pages() == others, msg
        if not store.comics:
            continue
        try:
            restore_tags(store, store.comics[0], {image_digest_of(tag)}, None,
                         zip_kwargs={"compression": 0})
        except NameTakenError:      # deux fichiers du même nom : BD laissée telle quelle
            assert pages() == others, msg
            store.comics.clear()
        else:
            restored += 1
            assert pages() == before, msg
    assert rewritten > 20 and cleaned > 5 and restored > 20


def test_damaged_cbz_is_cleaned_or_left_untouched(tmp_path):
    """« Nettoyer et alléger les BD » (page_cleaning.clean_cbz_pages) sur des
    archives abîmées, dont une page sert de tag : refusée, l'archive reste
    intacte ; réécrite, elle garde tous ses fichiers, lisibles, sauf les copies de
    ce tag et ses fichiers système."""
    seeds = _image_seeds()
    rng = random.Random(SEED + 10)
    path = tmp_path / "a.cbz"
    rewritten = cleaned = 0
    for i in range(150):
        data = _zip_seed(rng, seeds, _some_system_files(rng))
        data = _mutate(rng, data, keep=4) if rng.random() < 0.5 else data
        if not _small_pages(data):
            continue
        path.write_bytes(data)
        msg = f"graine {SEED}, entrée {i}"
        result = None
        try:
            with open_archive(str(path), "CBZ") as archive:
                system = system_files_of(archive)
                before = [archive.read(m) for m in archive.images() if system.keeps(m)]
            tags = TagIndex([rng.choice(before)]) if before and rng.random() < 0.7 else None
            if tags is not None and delete_if_only_tags(
                    str(path), "CBZ", tags, permanent=True).deleted:
                assert all(tags.recognizes(page) for page in before) and not path.exists(), msg
                continue
            steps = CleaningSteps(tags, rng.choice((None, 1, 5, 20)), rng.randrange(2), False,
                                  rng.choice((None, 1, 300, 1000)))
            result = clean_cbz_pages(str(path), steps, lambda dims: (max(dims), {}), write_cbz,
                                     permanent=True)
        except AssertionError:
            raise
        except Exception as e:  # noqa: BLE001
            assert error_log.is_expected_error(e), f"{msg} : {e!r}"
        if result is None or not result.changed():
            assert path.read_bytes() == data, msg
            continue
        rewritten += bool(result.removed or result.resized or result.compressed)
        cleaned += bool(result.system_files)
        _check_only_system_files_removed(path, result.system_files, msg)
        with open_zip(str(path)) as after, open_zip(io.BytesIO(data)) as original:
            assert after.testzip() is None, msg
            assert (sum(not m.is_dir() for m in after.infolist())
                    == sum(not m.is_dir() for m in original.infolist())
                    - len(result.removed) - len(result.system_files)), msg
    assert rewritten > 20 and cleaned > 5


_XML_TEXTS = ["Aaaa", "", "  ", "é à", "\U0001F600", "a&amp;b", "&lt;x&gt;", "&#233;", "<![CDATA[<b>&]]>",
              "ligne\nligne", "x]]&gt;y"]
_XML_ROOT_ATTRS = ['xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"', "note='a>b'", 'autre="&lt;&amp;&quot;"',
                   'saut="x&#10;y"', 'uni="é"', 'xmlns="http://aaaa.example/ci"']


def _xml_document(rng):
    """ComicInfo.xml de synthèse : champs, balise inconnue à attributs et
    sous-balise, <Pages>, racine éventuellement vide (auto-fermante),
    commentaire trompeur avant la racine, codage variable."""
    children = []
    for _i in range(rng.randint(0, 5)):
        tag = rng.choice(("Title", "Series", "Summary", "Notes", "Inconnu"))
        attrs = rng.choice(("", ' a="1"', ' b="&lt;2&gt;"'))
        if tag == "Inconnu" and rng.random() < 0.5:
            children.append(f"<{tag}{attrs}><Sous c='é'>{rng.choice(_XML_TEXTS)}</Sous></{tag}>")
        else:
            children.append(f"<{tag}{attrs}>{rng.choice(_XML_TEXTS)}</{tag}>")
    if rng.random() < 0.4:
        children.append('<Pages><Page Image="0" Type="FrontCover"/><Page Image="1" Bookmark="é&amp;"/></Pages>')
    attrs = "".join(" " + a for a in rng.sample(_XML_ROOT_ATTRS, rng.randint(0, 3)))
    root = f"<ComicInfo{attrs}/>" if not children and rng.random() < 0.5 else \
        f"<ComicInfo{attrs}>{rng.choice(('', chr(10)))}{''.join(children)}</ComicInfo>"
    if rng.random() < 0.3:
        root = "<!-- <ComicInfo ancien='1'> -->" + root
    encoding = rng.choice(("utf-8", "utf-16", "iso-8859-1"))
    try:
        return f'<?xml version="1.0" encoding="{encoding}"?>{root}'.encode(encoding)
    except UnicodeEncodeError:
        return f'<?xml version="1.0" encoding="utf-8"?>{root}'.encode("utf-8")


def _xml_content(root):
    """Ce que la réécriture garde : attributs de la racine, puis chaque
    balise de premier niveau avec ses attributs, son texte et ses
    sous-balises (fins de ligne normalisées, comme le fait tout lecteur ;
    texte sans les blancs d'indentation pour une balise à sous-balises)."""
    def leaf(elem):
        children = [c for c in elem if isinstance(c.tag, str)]
        text = (elem.text or "").replace("\r", "\n")
        return (elem.tag, sorted(elem.attrib.items()), text.strip() if children else text,
                [leaf(c) for c in children])
    return (sorted(root.attrib.items()),
            [(c.tag, sorted(c.attrib.items()), [sorted(p.attrib.items()) for p in c]) if c.tag == "Pages"
             else leaf(c) for c in root if isinstance(c.tag, str)])


def test_rewritten_comicinfo_keeps_everything_and_stays_readable():
    """Réécriture de ComicInfo.xml (_serialize_comic_xml, appelée par
    l'éditeur, l'import ComicVine et la synchronisation de <Pages>) : ne lève
    jamais, se relit toujours, garde chaque attribut, balise et texte ; la
    lecture des métadonnées ne lève jamais, même abîmé."""
    from modules.qt import comic_info
    rng = random.Random(SEED + 3)
    for i in range(800):
        data = _xml_document(rng)
        msg = f"graine {SEED}, entrée {i} : {data!a}"
        if rng.random() < 0.2:
            data = _mutate(rng, data)
            comic_info.parse_comic_info_xml(data)
            continue
        root = comic_info._comic_fromstring(data)
        out = comic_info._serialize_comic_xml(root, data)
        back = comic_info._comic_fromstring(out)
        assert _xml_content(back) == _xml_content(root), msg
        assert comic_info.parse_comic_info_xml(out) is not None, msg


def test_damaged_cbt_pages_are_read_like_the_loader(tmp_path, logged):
    seeds = _image_seeds()
    rng = random.Random(SEED + 2)
    path = tmp_path / "a.cbt"
    for i in range(300):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w", format=tarfile.GNU_FORMAT) as tf:
            for name in ("./001.jpg", "Aaaa/002.png", "ComicInfo.xml"):
                content = rng.choice(seeds)[1]
                info = tarfile.TarInfo(name)
                info.size = len(content)
                tf.addfile(info, io.BytesIO(content))
        path.write_bytes(_mutate(rng, buf.getvalue()))
        msg = f"graine {SEED}, entrée {i}"
        if detect_archive_type(str(path)) != "CBT":
            continue
        try:
            with open_archive(str(path), "CBT") as archive:
                for member in archive.files():
                    if member.size > 4 * 1024 * 1024:
                        continue
                    try:
                        page = archive.read(member)
                    except Exception as e:  # noqa: BLE001
                        assert error_log.is_expected_error(e), f"{msg} : {e!r}"
                        continue
                    assert len(page) <= member.size, msg
                    entries.create_entry(member.name, page, EXTS)
        except Exception as e:  # noqa: BLE001
            assert error_log.is_expected_error(e), f"{msg} : {e!r}"
        assert not logged, f"{msg} : {logged!r}"


def _mobi_seed(rng, seeds, path):
    """Livre MOBI6 de synthèse (tests/mobi_builder), dont un champ de
    l'enregistrement 0 ou une position de la table des enregistrements est
    forcé : valeur limite ou numéro d'enregistrement voisin."""
    import struct

    import mobi_builder as mb
    text = b"<html>" + b"".join(b'<img recindex="%05d"/>' % n for n in (2, 1, 3)) + b"</html>"
    compression = rng.choice((1, 2))
    recs = mb.text_records(text, compression, rng.choice((0, 3)))
    r0 = mb.record0(text_len=len(text), text_count=len(recs), compression=compression,
                    first_image=1 + len(recs), exth={201: 2} if rng.random() < 0.5 else None)
    mb.write_pdb(path, [r0] + recs + [rng.choice(seeds)[1] for _i in range(3)])
    b = bytearray(path.read_bytes())
    count, rec0 = struct.unpack_from(">H", b, 76)[0], struct.unpack_from(">L", b, 78)[0]
    for _i in range(rng.randint(0, 2)):
        if rng.random() < 0.7:
            pos = rec0 + rng.choice((0, 4, 8, 12, 20, 0x6C, 0x70, 0x74, 0x80, 0xF2))
        else:
            pos = 78 + 8 * rng.randrange(count)
        value = rng.randrange(count + 3) if rng.random() < 0.5 else rng.choice(_LIMITS)
        b[pos:pos + 2] = (value & 0xFFFF).to_bytes(2, "big")
    return bytes(b)


def test_damaged_mobi_books_are_read_like_the_loader(tmp_path, logged):
    """Livre MOBI abîmé (cible mobi de fuzz/fuzz_files.py, version courte) :
    toujours détecté « MOBI » (type gardé), mobi_extension rend .mobi ou
    .azw3, la liste et chaque page passent par le lecteur commun et
    create_page_entry sans erreur inattendue ; jamais plus d'octets que la
    taille annoncée."""
    from modules.qt.mobi_book import mobi_extension
    ns = _readers()
    seeds = _image_seeds()
    rng = random.Random(SEED + 5)
    path = tmp_path / "a.mobi"
    for i in range(300):
        data = _mobi_seed(rng, seeds, path)
        path.write_bytes(_mutate(rng, data, keep=68) if rng.random() < 0.6 else data)
        msg = f"graine {SEED}, entrée {i}"
        assert detect_archive_type(str(path)) == "MOBI", msg
        assert mobi_extension(str(path)) in (".mobi", ".azw3"), msg
        try:
            with open_archive(str(path), "MOBI") as archive:
                for member in archive.files():
                    entry, _message = ns["create_page_entry"](
                        member.name, lambda m=member: archive.read(m))
                    if entry["bytes"] is not None:
                        assert len(entry["bytes"]) <= member.size, msg
        except Exception as e:  # noqa: BLE001
            assert error_log.is_expected_error(e), f"{msg} : {e!r}"
        assert not logged, f"{msg} : {logged!r}"


def _djvu_seed(rng):
    """Document DjVu de synthèse (tests/djvu_builder) d'une à trois pages
    (blanches, en couleur, en noir et blanc pur), dont un champ d'un bloc
    INFO ou DIRM, ou la taille d'un bloc, est forcé : valeur limite ou petite
    valeur."""
    import djvu_builder as db
    pages = []
    for _i in range(rng.choice((1, 2, 3))):
        width, height = rng.randint(8, 48), rng.randint(8, 48)
        chunks = [db.info(width, height)]
        kind = rng.randrange(3)
        if kind == 1:
            chunks.append(db.background((rng.randrange(256), 40, 40), width, height))
        elif kind == 2:
            chunks.append(db.black_and_white(width, height))
        pages.append(db.page(*chunks))
    b = bytearray(db.document(pages))
    fields = []
    for marker, offsets in ((b"INFO", (4, 8, 10)), (b"DIRM", (4, 9, 11)), (b"BGjp", (4,))):
        pos = b.find(marker, 4)
        while pos >= 0:
            fields += [pos + off for off in offsets]
            pos = b.find(marker, pos + 1)
    for _i in range(rng.randint(0, 2)):
        pos = rng.choice(fields)
        value = rng.randrange(len(b)) if rng.random() < 0.5 else rng.choice(_LIMITS)
        b[pos:pos + 2] = (value & 0xFFFF).to_bytes(2, "big")
    return bytes(b)


def test_damaged_djvu_documents_are_read_like_the_loader(tmp_path, logged, monkeypatch):
    """Document DjVu abîmé (cible djvu de fuzz/fuzz_files.py, version
    courte) : toujours détecté « DJVU » (en-tête gardé), la couverture de la
    Bibliothèque, la liste et chaque page passent par le lecteur commun et
    create_page_entry sans erreur inattendue ; jamais une page au-delà de
    MAX_MEMBER_SIZE. Limite de pixels abaissée le temps du test : une page
    aux dimensions forcées est refusée avant d'être rendue, la suite ne
    réserve jamais de grosse mémoire."""
    from modules.qt.djvu_book import DjvuBook
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 2_000_000)
    ns = _readers()
    rng = random.Random(SEED + 6)
    path = tmp_path / "a.djvu"
    for i in range(200):
        data = _djvu_seed(rng)
        path.write_bytes(_mutate(rng, data, keep=16) if rng.random() < 0.6 else data)
        msg = f"graine {SEED}, entrée {i}"
        assert detect_archive_type(str(path)) == "DJVU", msg
        try:
            with DjvuBook(str(path)) as book:
                cover = book.cover(30, 40)
            assert cover is None or (cover.width <= 30 and cover.height <= 40), msg
        except Exception as e:  # noqa: BLE001
            assert error_log.is_expected_error(e), f"{msg} : {e!r}"
        try:
            with open_archive(str(path), "DJVU") as archive:
                for member in archive.files():
                    entry, _message = ns["create_page_entry"](
                        member.name, lambda m=member: archive.read(m))
                    if entry["bytes"] is not None:
                        assert len(entry["bytes"]) <= archive_names.MAX_MEMBER_SIZE, msg
        except Exception as e:  # noqa: BLE001
            assert error_log.is_expected_error(e), f"{msg} : {e!r}"
        assert not logged, f"{msg} : {logged!r}"


def test_damaged_misnamed_archives_are_detected_and_renamed_safely(tmp_path):
    """Archive abîmée (ZIP, TAR nu ou compressé) sous une extension d'archive
    tirée au hasard (cible chaine de fuzz/fuzz_files.py, version courte) :
    misnamed_real_kind ne lève jamais et suit detect_archive_type ; la
    Bibliothèque (scan, find_misnamed) signale exactement ce fichier ; le
    renommage garde son contenu, n'écrase jamais un fichier déjà présent sous
    le nom corrigé et garde la ligne de la base."""
    import gzip
    from modules.qt import library_db, misnamed_archives
    from modules.qt.archive_members import kind_from_extension
    seeds = _image_seeds()
    rng = random.Random(SEED + 3)
    for i in range(60):
        msg = f"graine {SEED}, entrée {i}"
        if rng.random() < 0.5:
            data = _mutate(rng, _zip_seed(rng, seeds), keep=4)
        else:
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w") as tf:
                for name in ("001.jpg", "ComicInfo.xml"):
                    content = rng.choice(seeds)[1]
                    info = tarfile.TarInfo(name)
                    info.size = len(content)
                    tf.addfile(info, io.BytesIO(content))
            data = _mutate(rng, buf.getvalue())
            if rng.random() < 0.5:
                data = gzip.compress(data)
        ext = rng.choice((".cbz", ".cbr", ".cb7", ".cbt", ".zip"))
        lib = tmp_path / f"biblio{i}"
        lib.mkdir()
        path = lib / ("Aaaa" + ext)
        path.write_bytes(data)

        real = misnamed_archives.misnamed_real_kind(str(path))
        detected = detect_archive_type(str(path))
        assert real == (None if detected in (None, kind_from_extension(str(path))) else detected), msg

        db = library_db.LibraryDB.create(str(tmp_path / f"biblio{i}.mvdb"), str(lib))
        try:
            wanted = [("Aaaa" + ext, real)] if real else []
            assert [(os.path.basename(p), k) for p, k in db.scan()["misnamed"]] == wanted, msg
            assert [(os.path.basename(p), k) for p, k in db.find_misnamed()] == wanted, msg
            if real is None:
                continue
            target = lib / ("Aaaa" + misnamed_archives.EXTENSION_OF_KIND[real])
            occupied = rng.random() < 0.5
            if occupied:
                target.write_bytes(b"autre BD")
            old_id = db.get_by_filepath(str(path))["id"]
            new_path = misnamed_archives.rename_to_real_format(str(path), real)
            assert not path.exists(), msg
            with open(new_path, "rb") as f:
                assert f.read() == data, msg
            if occupied:
                assert new_path != str(target) and target.read_bytes() == b"autre BD", msg
            assert db.rename_file(str(path), new_path), msg
            assert db.get_by_filepath(new_path)["id"] == old_id, msg
            assert misnamed_archives.misnamed_real_kind(new_path) is None, msg
        finally:
            db.close()
