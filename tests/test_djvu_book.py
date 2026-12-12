"""Documents DjVu lus comme des BD (modules/qt/djvu_book.py), sur des
documents de synthèse (tests/djvu_builder.py) :

- détection : « AT&TFORM » puis « DJVU » ou « DJVM » ; un dictionnaire
  « DJVI » seul n'est pas un document ;
- pages dans l'ordre du document, nommées par leur rang (« 0001.png ») ;
- format des pages : PNG 1 bit pour une page en noir et blanc pur (page
  blanche comprise), PNG RGB sinon, jamais de canal alpha ni de JPEG ;
  résolution de la page écrite dans le PNG ; page de plus de 8192 × 8192
  pixels rendue par bandes, aux pixels identiques, orientation comprise ;
- couverture (aperçu de la Bibliothèque) : première page rendue à la taille
  demandée, proportions gardées, jamais agrandie, dans l'orientation de la
  page (page tournée d'un quart de tour) ;
- refus (ArchiveRefusedError, jamais une autre exception) : fichier qui
  n'est pas un DjVu, page illisible, dimensions au-delà de la limite de
  pixels de Pillow (avant le rendu), fond, premier plan ou masque qui
  annonce une image plus grande que sa page (avant le rendu, seule cette
  page refusée), PNG au-delà de MAX_MEMBER_SIZE, trop de
  pages ou fichier au-delà de MAX_DOCUMENT_SIZE, même limite que la DLL des
  vignettes (ArchiveListRefusedError), arrêt interne de la bibliothèque Rust
  (PanicException, qui ne dérive pas d'Exception) ;
- branchement : format réel « DJVU » (detect_archive_type), lecteur commun
  (open_archive, first_page), nombre de pages de la Bibliothèque, document
  mal nommé renommé en .djvu, .djvu et .djv jamais renommés entre eux.
"""
import io
import os
import random
import types

import pytest
from PIL import Image

import djvu_builder as db
from modules.qt import archive_members, djvu_book, library_db
from modules.qt.archive_members import first_page, kind_from_extension, open_archive
from modules.qt.archive_names import (ArchiveListRefusedError, ArchiveRefusedError,
                                      MemberTooLargeError)
from modules.qt.archive_type_detector import detect_archive_type
from modules.qt.djvu_book import DjvuBook, is_djvu
from modules.qt.misnamed_archives import (check_extension, misnamed_real_kind,
                                          rename_to_real_format)

RED = (200, 30, 30)


def three_pages(path):
    """Document de trois pages : couleur (40×60), noir et blanc (32×48,
    600 dpi), blanche (24×36)."""
    return db.write(path, [db.page(db.info(40, 60), db.background(RED, 40, 60)),
                           db.page(db.info(32, 48, dpi=600), db.black_and_white(32, 48)),
                           db.page(db.info(24, 36))])


def png(data):
    image = Image.open(io.BytesIO(data))
    assert image.format == "PNG"
    image.load()
    return image


# ---------------------------------------------------------------------------
# Détection
# ---------------------------------------------------------------------------

def test_document_header_is_recognized(tmp_path):
    one = db.document([db.page(db.info(8, 8))])
    several = db.document([db.page(db.info(8, 8)), db.page(db.info(8, 8))])
    assert is_djvu(one[:djvu_book.HEADER_SIZE]) and one[12:16] == b"DJVU"
    assert is_djvu(several[:djvu_book.HEADER_SIZE]) and several[12:16] == b"DJVM"
    assert not is_djvu(b"AT&TFORM\x00\x00\x00\x04DJVI")
    assert not is_djvu(b"PK\x03\x04" + b"\x00" * 12)
    path = tmp_path / "a.djvu"
    path.write_bytes(several)
    assert detect_archive_type(str(path)) == "DJVU"


def test_both_extensions_announce_the_same_format():
    assert kind_from_extension("a.djvu") == kind_from_extension("b.DJV") == "DJVU"


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------

def test_pages_are_read_in_document_order_with_their_rank_as_name(tmp_path):
    with DjvuBook(three_pages(tmp_path / "a.djvu")) as book:
        assert [p.name for p in book.pages] == ["0001.png", "0002.png", "0003.png"]
        sizes = [png(book.read(p)).size for p in book.pages]
    assert sizes == [(40, 60), (32, 48), (24, 36)]


def test_black_and_white_pages_are_1_bit_and_color_pages_rgb(tmp_path):
    with DjvuBook(three_pages(tmp_path / "a.djvu")) as book:
        color, bw, blank = (png(book.read(p)) for p in book.pages)
    assert color.mode == "RGB"
    assert color.getpixel((5, 5))[0] > 150
    assert bw.mode == "1"
    assert bw.getpixel((0, 0)) == 0 and bw.getpixel((31, 0)) == 255
    assert blank.mode == "1"
    assert blank.getcolors() == [(24 * 36, 255)]


def test_page_resolution_is_written_in_the_png(tmp_path):
    with DjvuBook(three_pages(tmp_path / "a.djvu")) as book:
        dpi = png(book.read(book.pages[1])).info.get("dpi")
    assert dpi is not None and round(dpi[0]) == 600


def test_page_size_is_known_once_read(tmp_path):
    with DjvuBook(three_pages(tmp_path / "a.djvu")) as book:
        page = book.pages[0]
        assert page.size is None
        data = book.read(page)
    assert page.size == len(data)


def noisy_background(width, height):
    """Fond JPEG de pixels tirés au hasard (graine fixe) : chaque bande d'un
    rendu par bandes a des pixels différents."""
    rnd = random.Random(1)
    image = Image.frombytes("RGB", (width, height),
                            bytes(rnd.randrange(256) for _i in range(width * height * 3)))
    buf = io.BytesIO()
    image.save(buf, "JPEG", quality=90)
    return db.chunk(b"BGjp", buf.getvalue())


@pytest.mark.parametrize("flags, size", [(1, (60, 37)), (2, (60, 37)),
                                         (5, (37, 60)), (6, (37, 60))])
def test_page_beyond_the_single_render_limit_is_rendered_in_bands(tmp_path, monkeypatch,
                                                                  flags, size):
    """djvu-rs s'arrête au-delà de 8192 × 8192 pixels : la page est rendue
    par bandes, en pixels identiques à son rendu entier, orientation de la
    page comprise (largeur et hauteur échangées pour un quart de tour)."""
    path = db.write(tmp_path / "a.djvu",
                    [db.page(db.info(60, 37, flags=flags), noisy_background(60, 37)),
                     db.page(db.info(32, 48), db.black_and_white(32, 48))])
    with DjvuBook(path) as book:
        whole = [book.read(p) for p in book.pages]
    monkeypatch.setattr(djvu_book, "_MAX_RENDER_PIXELS", 7 * 60)
    with DjvuBook(path) as book:
        banded = [book.read(p) for p in book.pages]
    assert banded == whole
    assert png(banded[0]).size == size and png(banded[1]).mode == "1"


def test_page_in_bands_whose_orientation_is_unknown_is_refused(tmp_path, monkeypatch):
    """Pages du fichier qui ne sont pas celles que lit djvu-rs : leur
    orientation est inconnue, la page est refusée plutôt que rendue de
    travers."""
    monkeypatch.setattr(djvu_book, "_MAX_RENDER_PIXELS", 100)
    path = db.write(tmp_path / "a.djvu", [db.page(db.info(16, 16), noisy_background(16, 16))])
    with DjvuBook(path) as book:
        book._infos = None
        with pytest.raises(ArchiveRefusedError, match="Dimensions invalides"):
            book.read(book.pages[0])


def test_document_file_is_not_kept_open(tmp_path):
    """djvu-rs lit tout le fichier à l'ouverture : Windows peut le renommer
    pendant que le document est ouvert."""
    path = three_pages(tmp_path / "a.djvu")
    with DjvuBook(path) as book:
        os.rename(path, tmp_path / "b.djvu")
        assert png(book.read(book.pages[2])).size == (24, 36)


# ---------------------------------------------------------------------------
# Couverture
# ---------------------------------------------------------------------------

def test_cover_is_the_first_page_reduced_to_the_requested_size(tmp_path):
    with DjvuBook(three_pages(tmp_path / "a.djvu")) as book:
        cover = book.cover(20, 20)
    assert cover.mode == "RGB"
    assert cover.size == (13, 20)
    assert cover.getpixel((6, 10))[0] > 150


@pytest.mark.parametrize("flags, size", [(2, (60, 37)), (5, (37, 60)), (6, (37, 60))])
def test_cover_of_a_rotated_page_keeps_the_orientation_of_the_page(tmp_path, flags, size):
    """Taille demandée dans l'orientation d'affichage : à sa taille réelle,
    la couverture d'une page tournée est la page lue, jamais écrasée dans un
    cadre à l'autre orientation."""
    path = db.write(tmp_path / "a.djvu",
                    [db.page(db.info(60, 37, flags=flags), noisy_background(60, 37))])
    with DjvuBook(path) as book:
        page = png(book.read(book.pages[0])).convert("RGB")
        cover = book.cover(400, 400)
        assert page.size == cover.size == size
        assert cover.tobytes() == page.tobytes()
        assert book.cover(30, 30).size == ((30, 18) if size[0] > size[1] else (18, 30))


def test_cover_orientation_without_the_info_block_comes_from_a_reduced_render(tmp_path):
    """Bloc INFO introuvable pour la page : l'orientation vient d'un rendu
    réduit de djvu-rs."""
    path = db.write(tmp_path / "a.djvu",
                    [db.page(db.info(60, 37, flags=5), noisy_background(60, 37))])
    with DjvuBook(path) as book:
        expected = book.cover(30, 30)
        book._infos = None
        cover = book.cover(30, 30)
    assert cover.size == expected.size == (18, 30)
    assert cover.tobytes() == expected.tobytes()


def test_cover_is_never_enlarged(tmp_path):
    with DjvuBook(three_pages(tmp_path / "a.djvu")) as book:
        assert book.cover(400, 400).size == (40, 60)


# ---------------------------------------------------------------------------
# Refus
# ---------------------------------------------------------------------------

def test_file_that_is_not_a_djvu_is_refused(tmp_path):
    path = tmp_path / "a.djvu"
    path.write_bytes(b"AT&TFORM\x00\x00\x00\x10DJVUINFO" + b"\xff" * 5)
    with pytest.raises(ArchiveRefusedError):
        DjvuBook(path)


def test_unreadable_page_is_refused_without_stopping_the_others(tmp_path):
    path = db.write(tmp_path / "a.djvu",
                    [db.page(db.info(16, 16), db.chunk(b"BGjp", b"\xff\xd8 pas un JPEG")),
                     db.page(db.info(16, 16))])
    with DjvuBook(path) as book:
        with pytest.raises(ArchiveRefusedError):
            book.read(book.pages[0])
        assert png(book.read(book.pages[1])).size == (16, 16)


def test_page_beyond_the_pixel_limit_is_refused_before_its_rendering(tmp_path, monkeypatch):
    """Le rendu réserverait 4 octets par pixel : la page est refusée d'après
    ses dimensions, avec le seuil de Pillow (double de MAX_IMAGE_PIXELS),
    seulement lu."""
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 100)
    path = db.write(tmp_path / "a.djvu", [db.page(db.info(15, 15))])
    with DjvuBook(path) as book:
        with pytest.raises(ArchiveRefusedError, match="exceeds limit"):
            book.read(book.pages[0])
        with pytest.raises(ArchiveRefusedError, match="exceeds limit"):
            book.cover(10, 10)
    assert Image.MAX_IMAGE_PIXELS == 100


def jpeg_announcing(width, height):
    """JPEG de 16×16 pixels dont le marqueur de début d'image annonce
    `width` × `height`."""
    buf = io.BytesIO()
    Image.new("RGB", (16, 16), RED).save(buf, "JPEG")
    data = bytearray(buf.getvalue())
    sof = data.find(b"\xff\xc0")
    data[sof + 5:sof + 9] = height.to_bytes(2, "big") + width.to_bytes(2, "big")
    return bytes(data)


def iw44_announcing(width, height):
    return bytes([0, 1, 1, 2]) + width.to_bytes(2, "big") + height.to_bytes(2, "big") + bytes(9)


@pytest.mark.parametrize("kind, data", [
    (b"BGjp", jpeg_announcing(8000, 8000)),
    (b"FGjp", jpeg_announcing(17, 16)),
    (b"BG44", iw44_announcing(16, 8000)),
    (b"FG44", iw44_announcing(8000, 8000)),
    (b"Smmr", b"MMR\x00" + (8000).to_bytes(2, "big") * 2 + bytes(8)),
])
def test_page_with_an_image_larger_than_itself_is_refused_before_its_rendering(
        tmp_path, monkeypatch, kind, data):
    """djvu-rs décode un fond, un premier plan ou un masque à la taille qu'il
    annonce : quelques centaines d'octets feraient réserver des gigaoctets.
    Seule la page en cause est refusée, avant tout rendu."""
    path = db.write(tmp_path / "a.djvu", [db.page(db.info(16, 16)),
                                          db.page(db.info(16, 16), db.chunk(kind, data))])
    with DjvuBook(path) as book:
        assert png(book.read(book.pages[0])).size == (16, 16)
        monkeypatch.setattr(book, "_doc",
                            types.SimpleNamespace(page=lambda i: pytest.fail("page décodée")))
        with pytest.raises(ArchiveRefusedError, match="Dimensions invalides"):
            book.read(book.pages[1])


def test_images_smaller_than_their_page_are_read(tmp_path):
    """Fond sous-échantillonné (le cas courant : un tiers de la page) et
    premier plan de la taille de la page."""
    path = db.write(tmp_path / "a.djvu", [db.page(db.info(48, 48),
                                                  db.background(RED, 16, 16),
                                                  db.chunk(b"FGjp", jpeg_announcing(48, 48)))])
    with DjvuBook(path) as book:
        assert book._oversized == {}


def test_single_page_document_with_an_oversized_image_is_refused(tmp_path):
    path = db.write(tmp_path / "a.djvu",
                    [db.page(db.info(16, 16), db.chunk(b"BGjp", jpeg_announcing(16, 17)))])
    with DjvuBook(path) as book:
        with pytest.raises(ArchiveRefusedError, match="Dimensions invalides: 16x17"):
            book.read(book.pages[0])
        with pytest.raises(ArchiveRefusedError, match="Dimensions invalides"):
            book.cover(10, 10)


def test_png_larger_than_the_member_limit_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(archive_members, "MAX_MEMBER_SIZE", 10)
    path = db.write(tmp_path / "a.djvu", [db.page(db.info(16, 16))])
    with DjvuBook(path) as book:
        with pytest.raises(MemberTooLargeError):
            book.read(book.pages[0])


def test_document_with_too_many_pages_is_refused_at_opening(tmp_path, monkeypatch):
    monkeypatch.setattr(archive_members, "MAX_ARCHIVE_MEMBERS", 2)
    path = three_pages(tmp_path / "a.djvu")
    with pytest.raises(ArchiveListRefusedError):
        DjvuBook(path)


def test_document_beyond_the_size_limit_is_refused_at_opening(tmp_path, monkeypatch):
    """djvu-rs lit le fichier entier en mémoire : un fichier au-delà de
    MAX_DOCUMENT_SIZE est refusé avant, avec sa taille et la limite en octets
    (raison « fichier trop volumineux », traduite à l'affichage)."""
    from modules.qt import read_errors
    path = three_pages(tmp_path / "a.djvu")
    size = os.path.getsize(path)
    monkeypatch.setattr(djvu_book, "MAX_DOCUMENT_SIZE", size)
    with DjvuBook(path) as book:
        assert len(book.pages) == 3
    monkeypatch.setattr(djvu_book, "MAX_DOCUMENT_SIZE", size - 1)
    with pytest.raises(ArchiveListRefusedError) as refused:
        DjvuBook(path)
    assert str(refused.value) == f"{size} > {size - 1}"
    monkeypatch.setattr(read_errors, "_", lambda key, **kwargs: (key, kwargs))
    monkeypatch.setattr(read_errors, "format_file_size", str)
    assert read_errors.read_error_text(str(refused.value)) == \
        ("messages.read_errors.too_large", {"size": str(size), "max": str(size - 1)})


def test_document_size_limit_is_that_of_the_explorer_thumbnails():
    """Même limite que la DLL des vignettes (kMaxDjvuFile) : au-delà, ni
    vignette ni ouverture ; 4 Go, la plus grande taille qu'un DjVu annonce."""
    import re
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, "thumbnail_provider", "src", "mv_limits.h"), encoding="utf-8") as f:
        value = re.search(r"kMaxDjvuFile\s*=\s*([^;]+);", f.read()).group(1)
    factors = [int(n.strip().rstrip("uUlL")) for n in value.split("*")]
    limit = 1
    for factor in factors:
        limit *= factor
    assert djvu_book.MAX_DOCUMENT_SIZE == limit == 4 * 1024 ** 3


def test_internal_stop_of_the_decoder_becomes_a_refusal(tmp_path):
    """L'arrêt interne de la bibliothèque Rust (PanicException) dérive de
    BaseException et échapperait aux `except Exception` des workers."""
    PanicException = type("PanicException", (BaseException,), {})

    def panic(*args):
        raise PanicException("décodeur arrêté")

    with DjvuBook(three_pages(tmp_path / "a.djvu")) as book:
        with pytest.raises(ArchiveRefusedError, match="décodeur arrêté"):
            book._guarded(panic)
        with pytest.raises(KeyboardInterrupt):
            book._guarded(lambda: (_ for _ in ()).throw(KeyboardInterrupt()))


# ---------------------------------------------------------------------------
# Branchement
# ---------------------------------------------------------------------------

def test_common_reader_lists_and_reads_the_pages(tmp_path):
    path = three_pages(tmp_path / "a.djv")
    with open_archive(path, "DJVU") as archive:
        assert [m.name for m in archive.images()] == ["0001.png", "0002.png", "0003.png"]
        assert archive.dirs() == []
        assert archive.comment() == b""
        assert png(archive.read(archive.files()[1])).mode == "1"


def test_first_page_is_the_first_page_of_the_document(tmp_path):
    name, data = first_page(three_pages(tmp_path / "a.djvu"))
    assert name == "0001.png"
    assert png(data).size == (40, 60)


def test_library_counts_the_pages_without_rendering_them(tmp_path, monkeypatch):
    path = three_pages(tmp_path / "a.djvu")
    monkeypatch.setattr(DjvuBook, "_render", lambda *a: pytest.fail("page rendue"))
    assert library_db._count_pages(path) == 3


def test_library_leaves_an_unreadable_document_without_page_count(tmp_path):
    path = tmp_path / "a.djvu"
    path.write_bytes(b"AT&TFORM\x00\x00\x00\x04DJVU")
    assert library_db._count_pages(str(path)) is None


def test_misnamed_document_is_renamed_to_djvu(tmp_path):
    path = three_pages(tmp_path / "Aaaa.cbz")
    assert misnamed_real_kind(path) == "DJVU"
    assert check_extension(path).new_extension == ".djvu"
    new_path = rename_to_real_format(path, "DJVU")
    assert os.path.basename(new_path) == "Aaaa.djvu"


@pytest.mark.parametrize("name", ["Aaaa.djvu", "Aaaa.djv"])
def test_both_extensions_are_well_named(tmp_path, name):
    path = three_pages(tmp_path / name)
    assert misnamed_real_kind(path) is None
    assert check_extension(path).new_extension is None


def test_zip_named_djvu_is_reported_with_its_real_format(tmp_path):
    import zipfile
    path = tmp_path / "Aaaa.djvu"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("p01.png", b"x")
    assert misnamed_real_kind(str(path)) == "CBZ"
    assert check_extension(str(path)).new_extension == ".cbz"
