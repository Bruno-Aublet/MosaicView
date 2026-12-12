"""Livres MOBI et AZW3 lus comme des BD (modules/qt/mobi_book.py), sur des
livres de synthèse (tests/mobi_builder.py) :

- MOBI6 : pages dans l'ordre des <img recindex> du texte, pas dans celui des
  enregistrements ; KF8 : texte réassemblé (squelettes et fragments insérés à
  leur place, fragments vides ignorés, insertion trop coûteuse jugée abîmée),
  dessin SVG à part (kindle:flow) suivi, lu une seule fois ; combo : partie KF8 lue,
  images numérotées depuis la partie MOBI6 ;
- couverture déclarée (EXTH 201) en tête si le texte ne l'appelle pas,
  vignette (EXTH 202) écartée, images non appelées à la fin ;
- image absente du livre (fichier .azw.res) : page illisible, jamais perdue ;
- replis : index abîmés → ordre du texte brut ; texte illisible → ordre des
  enregistrements ;
- décompression PalmDOC (copies, espace + caractère), HUFF/CDIC (entrée
  compressée, renvoi sans fin refusé), données annexes de fin retirées ;
- refus : DRM (jamais contourné), fichier qui n'est pas un MOBI, table des
  enregistrements abîmée (fichier refermé), image au-delà de MAX_MEMBER_SIZE ;
- branchement : format réel « MOBI » (detect_archive_type), lecteur commun
  (open_archive, first_page), quatre extensions d'un même format jamais
  renommées entre elles, livre mal nommé renommé en .azw3 (KF8 seul) ou
  .mobi, refus DRM annoncé avec sa raison (ArchiveListRefusedError).
"""
import io
import os
import struct

import pytest
from PIL import Image

import mobi_builder as mb
from modules.qt import archive_members, mobi_book
from modules.qt.archive_members import first_page, kind_from_extension, open_archive
from modules.qt.archive_names import (ArchiveListRefusedError, ArchiveRefusedError,
                                      MemberTooLargeError)
from modules.qt.archive_type_detector import detect_archive_type
from modules.qt.misnamed_archives import (check_extension, misnamed_real_kind,
                                          rename_to_real_format)
from modules.qt.mobi_book import MissingImageError, MobiBook, ProtectedBookError, is_mobi


def picture(color, fmt="PNG"):
    buf = io.BytesIO()
    Image.new("RGB", (6, 4), color).save(buf, fmt)
    return buf.getvalue()


IMAGES = [picture((40 * i, 10, 10)) for i in range(1, 6)]


def mobi6(path, text, images, exth=None, compression=2, encryption=0, extra_flags=0):
    recs = mb.text_records(text, compression, extra_flags)
    first = 1 + len(recs)
    r0 = mb.record0(text_len=len(text), text_count=len(recs), compression=compression,
                    encryption=encryption, version=6, first_image=first, exth=exth,
                    extra_flags=extra_flags)
    mb.write_pdb(path, [r0] + recs + images)


def kf8_part(documents, extra_flows=(), first_image=mb.NO_INDEX, exth=None,
             encryption=0, broken_skeleton=False, image_count=0):
    """Enregistrements d'une partie KF8. `documents` : liste de (squelette,
    [(position d'insertion dans le document en cours, fragment)])."""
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


def img_tag(number):
    return b'<img src="kindle:embed:' + mb.embed(number) + b'?mime=image/png"/>'


def pages_of(path):
    with MobiBook(path) as book:
        return book, [(p.name, book.read(p)) for p in book.pages]


def order_of(path):
    """Rang (dans IMAGES) de chaque page du livre, dans l'ordre des pages."""
    book, pages = pages_of(path)
    return [IMAGES.index(data) for name, data in pages]


# ── Détection ────────────────────────────────────────────────────────────────

def test_is_mobi_reads_the_pdb_type(tmp_path):
    path = tmp_path / "a.mobi"
    mobi6(path, b"<html></html>", IMAGES[:1])
    assert is_mobi(path.read_bytes()[:68])
    assert not is_mobi(b"PK\x03\x04" + b"\x00" * 64)


# ── MOBI6 ────────────────────────────────────────────────────────────────────

def test_mobi6_pages_follow_the_text_not_the_records(tmp_path):
    path = tmp_path / "a.mobi"
    text = b'<html><img recindex="00003"><p>x</p><img recindex="00001"><img recindex="00002"></html>'
    mobi6(path, text, IMAGES[:3])
    book, pages = pages_of(path)
    assert [name for name, data in pages] == ["0001.png", "0002.png", "0003.png"]
    assert order_of(path) == [2, 0, 1]
    assert book.kf8 is False


def test_hirecindex_is_not_a_reference(tmp_path):
    path = tmp_path / "a.mobi"
    text = b'<img hirecindex="00002" recindex="00001"><img recindex="00002">'
    mobi6(path, text, IMAGES[:2])
    assert order_of(path) == [0, 1]


def test_cover_first_thumbnail_dropped_unreferenced_images_last(tmp_path):
    path = tmp_path / "a.mobi"
    # Images : 0 page, 1 page, 2 non appelée, 3 couverture, 4 vignette
    text = b'<img recindex="00002"><img recindex="00001">'
    mobi6(path, text, IMAGES[:5], exth={201: 3, 202: 4})
    assert order_of(path) == [3, 1, 0, 2]


def test_thumbnail_called_by_the_text_is_a_page(tmp_path):
    path = tmp_path / "a.mobi"
    mobi6(path, b'<img recindex="00002"><img recindex="00001">', IMAGES[:2], exth={202: 1})
    assert order_of(path) == [1, 0]


def test_jpeg_gif_and_bmp_pages_get_their_extension(tmp_path):
    path = tmp_path / "a.mobi"
    images = [picture((1, 2, 3), "JPEG"), picture((1, 2, 3), "GIF"), picture((1, 2, 3), "BMP")]
    mobi6(path, b"", images + [b"FONT" + b"\x00" * 20])
    book, pages = pages_of(path)
    assert [name for name, data in pages] == ["0001.jpg", "0002.gif", "0003.bmp"]


# ── KF8 ──────────────────────────────────────────────────────────────────────

def test_kf8_fragments_are_inserted_before_the_order_is_read(tmp_path):
    path = tmp_path / "a.azw3"
    head, tail = b"<html><body>", b"</body></html>"
    documents = [
        # Document 1 : fragment B inséré avant le fragment A dans le texte final
        (head + tail, [(len(head), img_tag(3)), (len(head), img_tag(1))]),
        (head + img_tag(2) + tail, []),
    ]
    records = kf8_part(documents, first_image="after")
    records += IMAGES[:3]
    mb.write_pdb(path, records)
    book, pages = pages_of(path)
    # Texte brut : 3 puis 1 ; réassemblé : 1 inséré devant 3
    assert order_of(path) == [0, 2, 1]
    assert book.kf8 is True


def test_kf8_svg_flow_images_are_followed(tmp_path):
    path = tmp_path / "a.azw3"
    svg = b'<svg><image xlink:href="kindle:embed:' + mb.embed(2) + b'"/></svg>'
    documents = [(b'<img src="kindle:flow:0001?mime=image/svg+xml"/>' + img_tag(1), [])]
    mb.write_pdb(path, kf8_part(documents, extra_flows=[svg], first_image="after") + IMAGES[:2])
    assert order_of(path) == [1, 0]


def test_kf8_broken_index_falls_back_to_the_raw_text_order(tmp_path):
    path = tmp_path / "a.azw3"
    head = b"<html>"
    documents = [(head + b"</html>", [(len(head), img_tag(3)), (len(head), img_tag(1))]),
                 (img_tag(2), [])]
    mb.write_pdb(path, kf8_part(documents, first_image="after", broken_skeleton=True) + IMAGES[:3])
    assert order_of(path) == [2, 0, 1]


def test_kf8_flow_called_many_times_is_read_once(tmp_path, monkeypatch):
    # Relu à chaque appel, un long flux appelé des milliers de fois occupait
    # MosaicView des secondes ; ses images sont dans l'ordre dès le premier appel
    path = tmp_path / "a.azw3"
    svg = b'<svg><image xlink:href="kindle:embed:' + mb.embed(2) + b'"/>' \
          b'<image xlink:href="kindle:embed:' + mb.embed(3) + b'"/></svg>'
    flow = b'<img src="kindle:flow:0001?mime=image/svg+xml"/>'
    documents = [(flow * 50 + img_tag(1) + flow * 50, [])]
    mb.write_pdb(path, kf8_part(documents, extra_flows=[svg], first_image="after") + IMAGES[:3])
    searched = []
    real = mobi_book._IMAGE_TAGS

    class CountingSearch:
        def findall(self, text):
            searched.append(len(text))
            return real.findall(text)

    monkeypatch.setattr(mobi_book, "_IMAGE_TAGS", CountingSearch())
    assert order_of(path) == [1, 2, 0]
    # Une recherche dans le document, une seule dans le flux
    assert searched == [len(documents[0][0]), len(svg)]


def test_kf8_fragments_too_costly_to_insert_fall_back_to_the_raw_text_order(tmp_path, monkeypatch):
    # Des milliers de fragments insérés en tête d'un long squelette déplaçaient
    # des dizaines de Go : au-delà de _MAX_ASSEMBLY_MOVES, index jugés abîmés
    path = tmp_path / "a.azw3"
    head, tail = b"<html><body>", b"</body></html>"
    inserts = [(len(head), img_tag(3)), (len(head), img_tag(1))]
    documents = [(head + tail, inserts), (head + img_tag(2) + tail, [])]
    mb.write_pdb(path, kf8_part(documents, first_image="after") + IMAGES[:3])
    monkeypatch.setattr(mobi_book, "_MAX_ASSEMBLY_MOVES", 10)
    assert order_of(path) == [2, 0, 1]


def test_kf8_empty_fragments_cost_nothing_to_insert(tmp_path, monkeypatch):
    # Un fragment vide ne change pas le document : jamais compté, jamais inséré
    path = tmp_path / "a.azw3"
    head, tail = b"<html><body>", b"</body></html>"
    inserts = [(len(head), img_tag(3)), (len(head), img_tag(1))] + [(0, b"")] * 1000
    documents = [(head + tail, inserts), (head + img_tag(2) + tail, [])]
    mb.write_pdb(path, kf8_part(documents, first_image="after") + IMAGES[:3])
    tag = len(img_tag(1))
    # Juste ce que coûtent les deux vrais fragments
    monkeypatch.setattr(mobi_book, "_MAX_ASSEMBLY_MOVES", 2 * len(tail) + 3 * tag)
    assert order_of(path) == [0, 2, 1]


def test_kf8_cover_declared_in_exth(tmp_path):
    path = tmp_path / "a.azw3"
    documents = [(img_tag(2) + img_tag(1), [])]
    mb.write_pdb(path, kf8_part(documents, first_image="after", exth={201: 2, 202: 3})
                 + IMAGES[:4])
    assert order_of(path) == [2, 1, 0]


def test_kf8_with_an_exth_121_entry_is_still_a_kf8_book(tmp_path):
    """AZW3 dont l'en-tête porte une entrée EXTH 121 (réservée en principe à
    la limite d'un combo, écrite par certains outils) sans enregistrement
    BOUNDARY : lu comme un livre KF8 seul, jamais refusé comme un combo
    abîmé ; un tel livre mal nommé prend .azw3."""
    path = tmp_path / "a.azw3"
    documents = [(img_tag(2) + img_tag(1), [])]
    mb.write_pdb(path, kf8_part(documents, first_image="after", exth={121: 3}) + IMAGES[:2])
    book, pages = pages_of(path)
    assert book.kf8 is True
    assert order_of(path) == [1, 0]
    assert mobi_book.mobi_extension(str(path)) == ".azw3"


def test_combo_reads_the_kf8_part_with_the_mobi6_images(tmp_path):
    path = tmp_path / "a.mobi"
    mobi_text = b'<img recindex="00001"><img recindex="00002"><img recindex="00003">'
    m_recs = mb.text_records(mobi_text)
    first = 1 + len(m_recs)
    boundary = first + 3 + 1
    m0 = mb.record0(text_len=len(mobi_text), text_count=len(m_recs), version=6,
                    first_image=first, exth={121: boundary})
    kf8 = kf8_part([(img_tag(3) + img_tag(2) + img_tag(1), [])], first_image=17)
    mb.write_pdb(path, [m0] + m_recs + IMAGES[:3] + [mb.BOUNDARY] + kf8)
    book, pages = pages_of(path)
    assert order_of(path) == [2, 1, 0]
    assert book.kf8 is False


def test_combo_with_a_wrong_boundary_is_refused(tmp_path):
    path = tmp_path / "a.mobi"
    m0 = mb.record0(text_len=0, text_count=0, version=6, first_image=1, exth={121: 2})
    mb.write_pdb(path, [m0] + IMAGES[:2])
    with pytest.raises(ArchiveRefusedError):
        MobiBook(path)


# ── Image absente, replis ────────────────────────────────────────────────────

def test_image_missing_from_the_book_stays_an_unreadable_page(tmp_path):
    path = tmp_path / "a.azw3"
    documents = [(img_tag(1) + img_tag(2), [])]
    mb.write_pdb(path, kf8_part(documents, first_image="after")
                 + [IMAGES[0], mb.PLACEHOLDER + b"\x00" * 8, mb.PLACEHOLDER])
    with MobiBook(path) as book:
        assert [p.name for p in book.pages] == ["0001.png", "0002.jpg"]
        assert book.pages[1].missing
        with pytest.raises(MissingImageError):
            book.read(book.pages[1])


def test_unknown_compression_falls_back_to_the_record_order(tmp_path):
    path = tmp_path / "a.mobi"
    text = b'<img recindex="00002"><img recindex="00001">'
    mobi6(path, text, IMAGES[:3], compression=1, exth={201: 2})
    assert order_of(path) == [2, 1, 0]
    data = bytearray(path.read_bytes())
    rec0 = struct.unpack_from(">L", data, 78)[0]
    struct.pack_into(">H", data, rec0, 99)
    path.write_bytes(bytes(data))
    assert order_of(path) == [2, 0, 1]


def test_text_larger_than_the_limit_falls_back_to_the_record_order(tmp_path, monkeypatch):
    path = tmp_path / "a.mobi"
    text = b'<img recindex="00002"><img recindex="00001">'
    mobi6(path, text, IMAGES[:2])
    monkeypatch.setattr(mobi_book, "MAX_BOOK_TEXT", len(text) - 1)
    assert order_of(path) == [0, 1]


# ── Décompression ────────────────────────────────────────────────────────────

def test_palmdoc_copies_and_space_pairs():
    # « ab » ; espace + « c » (0xE3) ; copie de 3 octets à distance 3
    data = b"ab" + bytes([0xE3]) + bytes([0x80, (3 << 3) | 0])
    assert mobi_book._palmdoc(data) == b"ab c" + b"b c"


def test_palmdoc_copy_before_the_start_is_refused():
    with pytest.raises(mobi_book._BrokenStructure):
        mobi_book._palmdoc(bytes([0x80, (5 << 3) | 0]))


def test_trailing_entries_are_removed_before_decompression(tmp_path):
    path = tmp_path / "a.mobi"
    text = b'<img recindex="00002"><img recindex="00001">' * 200
    mobi6(path, text, IMAGES[:2], extra_flags=3)
    assert order_of(path) == [1, 0]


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


def test_huffcdic_entries_and_compressed_entries():
    entries = [(b"x", False)] * 256
    entries[255 - ord("a")] = (b"<img ", False)
    entries[255 - ord("b")] = (b"ab", True)        # renvoie vers « a » puis « b »
    entries[255 - ord("c")] = (b"recindex", False)
    huff, cdic = huff_identity(entries)
    reader = mobi_book._HuffCdic(huff, [cdic])
    with pytest.raises(mobi_book._BrokenStructure):
        # « b » se désigne lui-même à travers sa propre entrée
        reader.unpack(b"b")
    entries[255 - ord("b")] = (b"a", True)
    huff, cdic = huff_identity(entries)
    reader = mobi_book._HuffCdic(huff, [cdic])
    assert reader.unpack(b"bc") == b"<img recindex"


def test_huffcdic_book(tmp_path):
    path = tmp_path / "a.mobi"
    entries = [(bytes([255 - i]), False) for i in range(256)]
    huff, cdic = huff_identity(entries)
    text = b'<img recindex="00002"><img recindex="00001">'
    r0 = mb.record0(text_len=len(text), text_count=1, compression=17480, version=6,
                    first_image=2, huff_first=4, huff_count=2)
    mb.write_pdb(path, [r0, text] + IMAGES[:2] + [huff, cdic])
    assert order_of(path) == [1, 0]


# ── Refus ────────────────────────────────────────────────────────────────────

def test_drm_protected_book_is_refused(tmp_path):
    path = tmp_path / "a.mobi"
    mobi6(path, b"", IMAGES[:1], encryption=2)
    with pytest.raises(ProtectedBookError):
        MobiBook(path)
    os.remove(path)


def test_drm_in_the_kf8_part_of_a_combo_is_refused(tmp_path):
    path = tmp_path / "a.mobi"
    m0 = mb.record0(text_len=0, text_count=0, version=6, first_image=1, exth={121: 3})
    kf8 = kf8_part([(img_tag(1), [])], encryption=1)
    mb.write_pdb(path, [m0, IMAGES[0], mb.BOUNDARY] + kf8)
    with pytest.raises(ProtectedBookError):
        MobiBook(path)


def test_file_that_is_not_a_mobi_is_refused(tmp_path):
    path = tmp_path / "a.mobi"
    path.write_bytes(b"PK\x03\x04" + b"\x00" * 200)
    with pytest.raises(ArchiveRefusedError):
        MobiBook(path)


def test_record_table_out_of_order_is_refused_and_the_file_closed(tmp_path):
    path = tmp_path / "a.mobi"
    mobi6(path, b"", IMAGES[:2])
    data = bytearray(path.read_bytes())
    struct.pack_into(">L", data, 78 + 8, len(data) + 10)
    path.write_bytes(bytes(data))
    with pytest.raises(ArchiveRefusedError):
        MobiBook(path)
    os.remove(path)


def test_image_larger_than_the_limit_is_refused_at_reading(tmp_path, monkeypatch):
    path = tmp_path / "a.mobi"
    mobi6(path, b'<img recindex="00001">', IMAGES[:1])
    monkeypatch.setattr(archive_members, "MAX_MEMBER_SIZE", 10)
    with MobiBook(path) as book:
        with pytest.raises(MemberTooLargeError):
            book.read(book.pages[0])


# ── Branchement dans le lecteur commun et les renommages ────────────────────

def kf8_book(path):
    mb.write_pdb(path, kf8_part([(img_tag(2) + img_tag(1), [])], first_image="after")
                 + IMAGES[:2])


def test_detected_as_mobi_whatever_its_extension(tmp_path):
    path = tmp_path / "a.cbz"
    mobi6(path, b"", IMAGES[:1])
    assert detect_archive_type(str(path)) == "MOBI"


@pytest.mark.parametrize("ext", [".mobi", ".azw", ".azw3", ".prc", ".AZW3"])
def test_four_extensions_announce_the_same_format(ext):
    assert kind_from_extension("a" + ext) == "MOBI"


def test_common_reader_lists_and_reads_the_pages_in_reading_order(tmp_path):
    path = tmp_path / "a.azw3"
    kf8_book(path)
    with open_archive(str(path), "MOBI") as archive:
        assert [m.name for m in archive.members] == ["0001.png", "0002.png"]
        assert archive.images() == archive.members
        assert [archive.read(m) for m in archive.members] == [IMAGES[1], IMAGES[0]]
        assert archive.comment() == b""
    os.remove(path)


def test_first_page_is_the_first_page_of_the_reading_order(tmp_path):
    path = tmp_path / "a.azw3"
    kf8_book(path)
    assert first_page(str(path)) == ("0001.png", IMAGES[1])


def test_drm_book_is_refused_with_its_reason(tmp_path):
    path = tmp_path / "a.azw3"
    mobi6(path, b"", IMAGES[:1], encryption=2)
    with pytest.raises(ArchiveListRefusedError, match="DRM-protected book"):
        open_archive(str(path), "MOBI")
    os.remove(path)


def test_book_is_never_renamed_between_its_own_extensions(tmp_path):
    path = tmp_path / "a.mobi"
    kf8_book(path)
    assert misnamed_real_kind(str(path)) is None
    assert check_extension(str(path)).new_extension is None


def test_misnamed_kf8_book_becomes_azw3(tmp_path):
    path = tmp_path / "a.cbz"
    kf8_book(path)
    assert misnamed_real_kind(str(path)) == "MOBI"
    assert check_extension(str(path)).new_extension == ".azw3"
    assert rename_to_real_format(str(path), "MOBI") == str(tmp_path / "a.azw3")


def test_misnamed_mobi6_book_becomes_mobi(tmp_path):
    path = tmp_path / "a.cbr"
    mobi6(path, b"", IMAGES[:1])
    assert rename_to_real_format(str(path), "MOBI") == str(tmp_path / "a.mobi")


def test_misnamed_protected_kf8_book_is_renamed_too(tmp_path):
    path = tmp_path / "a.cbz"
    mb.write_pdb(path, kf8_part([(img_tag(1), [])], first_image="after", encryption=2)
                 + IMAGES[:1])
    assert mobi_book.mobi_extension(str(path)) == ".azw3"
