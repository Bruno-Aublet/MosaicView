"""Recherche de balises en temps linéaire (modules/qt/tag_search.py), qui
remplace re.findall dans l'ordre de lecture des EPUB
(archive_names.epub_reading_order) et des livres MOBI et AZW3 (mobi_book) :

- résultats identiques à re.findall avec le motif d'origine, sur des textes
  tirés au hasard (graine fixe) faits de morceaux qui provoquent les cas
  délicats : balise jamais refermée, valeur qui contient « > », préfixe
  « mot: », attributs collés ou répétés, lettres et espaces Unicode, octets
  hors ASCII ; puis sur des balises presque correctes, abîmées au hasard ;
- un texte fait de débuts de balise jamais refermés ne bloque plus : un EPUB
  de quelques centaines d'octets ou un livre MOBI de 200 Ko, qui prenaient
  des minutes avec re.findall, s'ouvrent en une fraction de seconde.
"""
import io
import random
import re
import time
import zipfile

import pytest

import mobi_builder as mb
from modules.qt.archive_names import epub_reading_order
from modules.qt.mobi_book import MobiBook
from modules.qt.tag_search import IMAGE_SOURCE_ATTRIBUTE, TagSearch

# (recherche, motif d'origine, texte en octets)
SEARCHES = {
    "image_octets": (
        TagSearch("img|image", IMAGE_SOURCE_ATTRIBUTE, binary=True),
        re.compile(rb'<(?:\w+:)?(?:img|image)\b[^>]*?\b(?:src|xlink:href|href)\s*=\s*["\']([^"\']+)["\']'),
        True),
    "recindex": (
        TagSearch("img", r'\brecindex\s*=\s*["\']?(\d+)', prefix=False, binary=True),
        re.compile(rb'<img\b[^>]*?\brecindex\s*=\s*["\']?(\d+)'),
        True),
    "image_texte": (
        TagSearch("img|image", IMAGE_SOURCE_ATTRIBUTE),
        re.compile(r'<(?:\w+:)?(?:img|image)\b[^>]*?\b(?:src|xlink:href|href)\s*=\s*["\']([^"\']+)["\']'),
        False),
    "itemref": (
        TagSearch("itemref", r'\bidref\s*=\s*["\']([^"\']+)["\']', last=True),
        re.compile(r'<(?:\w+:)?itemref\b[^>]*\bidref\s*=\s*["\']([^"\']+)["\']'),
        False),
    "item": (
        TagSearch("item"),
        re.compile(r'<(?:\w+:)?item\b[^>]*>'),
        False),
}

TOKENS = ["<", "<", ">", ">", "img", "image", "imag", "item", "itemref", "svg:", "a:", "img:", ":",
          "src", "href", "xlink:href", "xlink", "recindex", "idref", "=", "=", '"', '"', "'", " ", " ",
          "\n", "\t", "x", "_", "5", "12", "é", " ", " ", "ß", "٣", "-", "/", "?",
          "́"]
RAW_BYTES = b'<>"\'= \t\nimgsrcehfx:\xa0\xc3\x85_09'
PARTS = ['<img src="a.png"/>', '<image xlink:href="b.jpg"/>', "<svg:image href='c'>",
         '<img alt="x>y" src="d">', '<img src = "e" src="f">', '<itemref idref="p1"/>',
         '<opf:itemref idref="p2" linear="no">', '<itemref idref="a" idref="b">',
         '<item id="i" href="h.xhtml"/>', '<opf:item id="j">', '<img recindex="00012">',
         '<img recindex=7>', "<img", "<item", "<itemref", ' src="', '"', ">", "texte ", "\n"]


def random_texts(binary, seed):
    rng = random.Random(seed)
    for _i in range(3000):
        if binary and rng.random() < 0.3:
            yield bytes(rng.choice(RAW_BYTES) for _j in range(rng.randint(0, 60)))
            continue
        text = "".join(rng.choice(TOKENS) for _j in range(rng.randint(0, 60)))
        yield text.encode("utf-8") if binary else text
    for _i in range(3000):
        text = "".join(rng.choice(PARTS) for _j in range(rng.randint(0, 20)))
        if text and rng.random() < 0.5:
            k = rng.randrange(len(text))
            text = text[:k] + rng.choice(TOKENS) + text[k + rng.randint(0, 3):]
        yield text.encode("utf-8") if binary else text


@pytest.mark.parametrize("name", sorted(SEARCHES))
def test_results_are_those_of_the_original_pattern(name):
    search, pattern, binary = SEARCHES[name]
    for text in random_texts(binary, seed=sorted(SEARCHES).index(name)):
        assert search.findall(text) == pattern.findall(text), repr(text)


def test_value_containing_a_closing_bracket_and_prefixed_names():
    search, pattern, _binary = SEARCHES["image_texte"]
    text = ('<img alt="a>b" src="p1.jpg"><svg:image xlink:href="p2.png"/>'
            '<img:x src="p3.jpg"><img src="p4>5.jpg">')
    # Comme le motif d'origine, la balise s'arrête au premier « > », même dans
    # une valeur entre guillemets : p1.jpg n'est pas trouvé (la DLL des
    # vignettes fait de même) ; un « > » après l'attribut ne gêne pas (p4>5.jpg)
    assert search.findall(text) == pattern.findall(text) == ["p2.png", "p3.jpg", "p4>5.jpg"]


def test_last_attribute_of_the_tag_with_last():
    search, pattern, _binary = SEARCHES["itemref"]
    text = '<itemref idref="a" idref="b"><opf:itemref idref="c">'
    assert search.findall(text) == pattern.findall(text) == ["b", "c"]


def test_epub_with_unclosed_tags_is_read_at_once():
    """Avec re.findall, cet EPUB d'environ 1 Ko prenait des minutes (durée
    multipliée par 4 quand le texte double)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("META-INF/container.xml", '<rootfile full-path="c.opf"/>')
        z.writestr("c.opf", '<item id="d" href="d.xhtml"/>' + "<item " * 50_000
                   + '<itemref idref="d"/>' + "<itemref " * 50_000)
        z.writestr("d.xhtml", '<img src="b.png"/>' + "<img " * 100_000)
        z.writestr("a.png", b"x")
        z.writestr("b.png", b"x")
    with zipfile.ZipFile(buf) as z:
        started = time.monotonic()
        order = epub_reading_order(z, ["a.png", "b.png"])
    assert order == ["b.png", "a.png"]
    assert time.monotonic() - started < 5


@pytest.mark.parametrize("kf8", [False, True])
def test_mobi_book_with_unclosed_tags_is_read_at_once(tmp_path, kf8):
    """Avec re.findall, ce livre de 200 Ko de texte prenait plus d'une
    minute (MOBI6 : recindex ; AZW3 : img et image)."""
    path = tmp_path / ("a.azw3" if kf8 else "a.mobi")
    text = b"<img " * 40_000
    if kf8:
        # Un seul document (squelette sans fragment), un seul flux
        recs = mb.text_records(text)
        n = len(recs)
        r0 = mb.record0(text_len=len(text), text_count=n, version=8, fdst=5 + n, fdst_count=1,
                        skeleton=1 + n, fragment=3 + n)
        mb.write_pdb(path, [r0] + recs + mb.skeleton_index([(0, 0, len(text))])
                     + mb.fragment_index([]) + [mb.fdst([(0, len(text))])])
    else:
        recs = mb.text_records(text)
        r0 = mb.record0(text_len=len(text), text_count=len(recs), first_image=len(recs) + 1)
        mb.write_pdb(path, [r0] + recs + [b"\x89PNG\r\n\x1a\n" + bytes(50)])
    started = time.monotonic()
    with MobiBook(path) as book:
        pages = len(book.pages)
    assert time.monotonic() - started < 5
    assert pages == (0 if kf8 else 1)
