"""Conversion en visant un poids par page (modules/qt/target_size.py).

Vérifié :
- nombre de pages d'une image d'après sa forme, comparée à celle de la page
  normale trouvée par la détection du redimensionnement, quelle que soit sa
  définition ;
- la qualité retenue est exactement la plus haute qui tient dans la limite, entre MIN_QUALITY et MAX_QUALITY, en peu d'essais, et la recherche
  s'arrête à l'annulation ;
- une page déjà assez légère dans ce format, ou que la réencoder n'allège pas,
  est laissée telle quelle ; dans un autre format, tout le poids est permis ;
- _ConversionWorker._run : chaque page reçoit le poids de son nombre de pages ;
- nombres saisis avec une virgule ou un point.
"""
import io
import random
import sys
import threading
import types
from collections import Counter

import pytest
from PIL import Image, ImageFilter
from PIL.JpegImagePlugin import get_sampling

from modules.qt.archive_names import IMAGE_EXTS
from modules.qt.entries import (
    STRONGEST_JPEG_QUALITY, _strong_jpeg_table, create_entry, free_image_memory, page_size,
)
from modules.qt.image_ops import convert_image_data
from modules.qt.target_size import (
    ABOVE, KEPT, MAX_QUALITY, MIN_QUALITY, REACHED, START_QUALITY,
    convert_page_to_target, page_count, parse_weight, reference_size, search_quality,
)

import ast_loader
from fakes import Signal

find_reference = ast_loader.load(
    "resize_dialog_qt.py", {"cluster_and_find_reference"}, Counter=Counter)["cluster_and_find_reference"]


def noisy(size, seed_blur=1.0):
    """Image dont le poids varie nettement avec la qualité. Bruit à graine fixe :
    Image.effect_noise change à chaque lancement, et les poids avec lui."""
    pixels = random.Random(1).randbytes(size[0] * size[1])
    noise = Image.frombytes("L", size, pixels).filter(ImageFilter.GaussianBlur(seed_blur))
    return Image.merge("RGB", (noise, noise, noise))


def encoded(img, fmt, **options):
    buf = io.BytesIO()
    img.save(buf, fmt, **options)
    return buf.getvalue()


def page(name, data):
    return create_entry(name, data, IMAGE_EXTS)


# BD mélangeant trois définitions : pages courantes, petites et grandes
MIXED = ([(1988, 3056)] * 20 + [(1440, 2216)] * 11 + [(2324, 3528)] * 4
         + [(3975, 3056)] * 2 + [(4648, 3528)])


@pytest.mark.parametrize("size, pages", [
    ((1988, 3056), 1), ((1440, 2189), 1), ((1440, 2242), 1), ((2324, 3528), 1), ((500, 768), 1),
    ((3975, 3056), 2), ((4648, 3528), 2), ((2880, 2216), 2),
    ((5964, 3056), 3), ((7952, 3056), 4),
    ((1988, 6112), 2), ((1440, 6648), 3),                      # pages empilées
    ((2783, 3056), 1), ((3180, 3056), 2),                      # 1,4 et 1,6 fois plus large
])
def test_page_count_follows_the_shape_whatever_the_definition(size, pages):
    assert page_count(size, reference_size(MIXED, find_reference)) == pages


def test_unknown_dimensions_count_as_one_page():
    assert reference_size([], find_reference) is None
    assert page_count((4000, 3000), None) == 1
    assert page_count(None, (2000, 3000)) == 1


class Encoder:
    """Encodeur simulé : size_of(qualité) octets."""

    def __init__(self, size_of):
        self.size_of, self.tried = size_of, []

    def __call__(self, quality):
        self.tried.append(quality)
        return b"x" * int(self.size_of(quality))


CURVES = {
    "linear": lambda q: 1000 * q,
    "exponential": lambda q: 1000 * 1.06 ** q,
    "steep": lambda q: 1000 * 1.02 ** q + (200000 if q > 80 else 0),
}


@pytest.mark.parametrize("curve", sorted(CURVES))
@pytest.mark.parametrize("start", [MIN_QUALITY, START_QUALITY, MAX_QUALITY])
@pytest.mark.parametrize("wanted", [MIN_QUALITY, 25, 50, 58, 66, 80, 81, 94, 95, MAX_QUALITY])
def test_best_quality_that_fits_is_found_in_few_tries(curve, start, wanted):
    size_of = CURVES[curve]
    limit = int(size_of(wanted))
    encoder = Encoder(size_of)
    quality, data = search_quality(encoder, limit, start)
    assert len(data) <= limit
    # Jamais d'arrêt avant : la qualité suivante ne tiendrait plus
    assert quality == MAX_QUALITY or int(size_of(quality + 1)) > limit
    assert len(encoder.tried) <= 11 and len(set(encoder.tried)) == len(encoder.tried)


def test_no_quality_is_refused():
    assert (MIN_QUALITY, MAX_QUALITY) == (1, 100)              # comme le curseur de qualité


def test_quality_never_leaves_its_bounds():
    quality, data = search_quality(Encoder(CURVES["linear"]), 10)
    assert quality == MIN_QUALITY and len(data) > 10           # limite impossible à tenir
    assert search_quality(Encoder(CURVES["linear"]), 10 ** 9)[0] == MAX_QUALITY


def test_search_survives_a_size_that_does_not_depend_on_the_quality():
    assert search_quality(Encoder(lambda q: 500), 1000)[0] == MAX_QUALITY
    assert search_quality(Encoder(lambda q: 500), 100)[0] == MIN_QUALITY


def test_cancel_stops_the_search_after_the_current_try():
    encoder = Encoder(CURVES["linear"])
    assert search_quality(encoder, 10, should_stop=lambda: True)
    assert len(encoder.tried) == 1


@pytest.mark.parametrize("fmt, ext", [("JPEG", ".jpg"), ("WEBP", ".webp"), ("AVIF", ".avif")])
def test_real_page_comes_close_to_the_target(fmt, ext):
    data = encoded(noisy((400, 600)), "PNG")
    middle = len(convert_image_data(page("p.png", data), fmt, 75)[0]["bytes"])
    new_entry, failure, outcome, quality = convert_page_to_target(page("p.png", data), fmt, middle)
    assert failure is None and outcome == REACHED
    assert len(new_entry["bytes"]) == middle                   # qualité 75 retrouvée exactement
    assert new_entry["extension"] == ext and MIN_QUALITY <= quality <= MAX_QUALITY


def test_page_light_enough_in_this_format_is_left_alone():
    data = encoded(noisy((200, 300)), "JPEG", quality=60)
    assert convert_page_to_target(page("p.jpg", data), "JPEG", len(data)) == (
        None, None, KEPT, START_QUALITY)


def test_page_that_reencoding_does_not_lighten_is_left_alone():
    # Image unie : réencodée à la même qualité, elle garde exactement son poids
    data = encoded(Image.new("RGB", (200, 300), (128, 128, 128)), "JPEG", quality=1, optimize=True)
    new_entry, failure, outcome, _quality = convert_page_to_target(
        page("p.jpg", data), "JPEG", len(data) // 2)
    assert new_entry is None and failure is None and outcome == ABOVE


def test_page_already_compressed_still_reaches_half_its_weight():
    data = encoded(noisy((400, 600)), "JPEG", quality=55, optimize=True)
    new_entry, _failure, outcome, quality = convert_page_to_target(
        page("p.jpg", data), "JPEG", len(data) // 2)
    assert outcome == REACHED and len(new_entry["bytes"]) <= len(data) // 2
    assert quality < 50


def test_page_too_detailed_is_converted_and_counted_above():
    data = encoded(noisy((200, 300)), "PNG")
    new_entry, _failure, outcome, quality = convert_page_to_target(page("p.png", data), "JPEG", 100)
    assert new_entry is not None and outcome == ABOVE and quality <= MIN_QUALITY


def test_jpeg_page_goes_below_quality_1_to_reach_its_weight():
    """Même qualité 1 insuffisante : compression plus forte, dimensions et
    finesse des couleurs inchangées, page relisible."""
    # Traits noirs et blancs : la qualité 1 garde encore beaucoup de détails
    img = noisy((400, 600)).point(lambda v: 255 if v > 127 else 0)
    data = encoded(img, "JPEG", quality=95, subsampling=0)
    at_1 = len(convert_image_data(page("p.jpg", data), "JPEG", 1)[0]["bytes"])
    limit = at_1 * 7 // 10
    new_entry, failure, outcome, quality = convert_page_to_target(page("p.jpg", data), "JPEG", limit)
    assert failure is None and outcome == REACHED and len(new_entry["bytes"]) <= limit
    assert STRONGEST_JPEG_QUALITY <= quality < MIN_QUALITY
    with Image.open(io.BytesIO(new_entry["bytes"])) as again:
        again.load()
        assert again.size == img.size and get_sampling(again) == 0
        assert max(again.quantization[0]) > 255


def test_quality_1_and_above_are_enough_for_a_reachable_weight():
    data = encoded(noisy((400, 600)), "PNG")
    at_1 = len(convert_image_data(page("p.png", data), "JPEG", 1)[0]["bytes"])
    assert convert_page_to_target(page("p.png", data), "JPEG", at_1)[3] >= MIN_QUALITY


def test_stronger_jpeg_tables_spare_the_average_colour_first():
    assert _strong_jpeg_table(0)[0] == 255 < _strong_jpeg_table(0)[1]
    sizes = [_strong_jpeg_table(q) for q in range(0, STRONGEST_JPEG_QUALITY - 1, -1)]
    assert sizes == sorted(sizes) and max(max(t) for t in sizes) < 32768


def test_page_uses_the_weight_allowed_in_another_format():
    data = encoded(noisy((400, 600)), "JPEG", quality=40)
    new_entry, _failure, outcome, quality = convert_page_to_target(
        page("p.jpg", data), "WEBP", 10 * len(data))
    assert outcome == REACHED and quality == MAX_QUALITY
    assert len(new_entry["bytes"]) > len(data)


def test_animated_page_already_in_this_format_keeps_its_animation():
    frames = [Image.new("RGB", (20, 20), c) for c in ("red", "green", "blue")]
    data = encoded(frames[0], "WEBP", save_all=True, append_images=frames[1:], duration=100)
    assert convert_page_to_target(page("p.webp", data), "WEBP", 1)[:3] == (None, None, ABOVE)


def test_animated_gif_becomes_an_animated_webp():
    frames = [Image.new("RGB", (20, 20), c) for c in ("red", "green", "blue")]
    data = encoded(frames[0], "GIF", save_all=True, append_images=frames[1:], duration=100)
    new_entry, failure, _outcome, _quality = convert_page_to_target(page("p.gif", data), "WEBP", 10 ** 6)
    assert failure is None and new_entry["gif_frame_count"] == 3


def test_unreadable_page_gives_its_cause():
    new_entry, failure, outcome, _quality = convert_page_to_target(
        page("p.png", b"illisible"), "JPEG", 1000)
    assert new_entry is None and outcome is None and failure["name"] == "p.png"


def test_worker_gives_each_page_the_weight_of_its_page_count(monkeypatch):
    mosaic = types.ModuleType("modules.qt.mosaic_canvas")
    mosaic.build_qimage_for_entry = lambda entry: None
    monkeypatch.setitem(sys.modules, "modules.qt.mosaic_canvas", mosaic)
    asked = []

    def convert(entry, fmt, target_bytes, start, should_stop):
        asked.append((target_bytes, start))
        return convert_page_to_target(entry, fmt, target_bytes, start, should_stop)

    sizes = ast_loader.load("conversion_dialogs_qt.py", {"_page_size"}, page_size=page_size)
    Base = ast_loader.load_methods(
        "conversion_dialogs_qt.py", "_ConversionWorker", {"_run"},
        convert_image_data=convert_image_data, convert_page_to_target=convert,
        page_count=page_count, free_image_memory=free_image_memory,
        START_QUALITY=START_QUALITY, _page_size=sizes["_page_size"])

    class Worker(Base):
        def __init__(self, entries):
            self._target_format, self._quality, self._lossless = "JPEG", 95, False
            self._target_bytes, self._ref_size, self.target_pages = 6000, (100, 150), {}
            self._selected_entries = entries
            self._cancelled = threading.Event()
            self.converted_sources, self.failures = [], []
            for name in ("progress", "entry_ready", "finished", "cancelled"):
                setattr(self, name, Signal())

    single = page("a.png", encoded(noisy((100, 150)), "PNG"))
    double = page("b.png", encoded(noisy((200, 150)), "PNG"))
    light = page("c.jpg", encoded(Image.new("RGB", (100, 150), "white"), "JPEG"))
    worker = Worker([single, double, light])
    worker._run()
    assert [target for target, _start in asked] == [6000, 12000, 6000]
    assert worker.converted_sources == [single, double] and worker.failures == []
    assert worker.target_pages[KEPT] == ["c.jpg"]
    assert sum(len(names) for names in worker.target_pages.values()) == 3


class FakeSpin:
    """Champ du poids : arrondi à trois décimales, comme le vrai."""

    def __init__(self, on_change):
        self.on_change, self.number, self.blocked = on_change, 1.0, False

    def blockSignals(self, blocked):
        self.blocked = blocked

    def setRange(self, low, high):
        self.low, self.high = low, high

    def setSingleStep(self, step):
        pass

    def setValue(self, value):
        self.number = min(self.high, max(self.low, round(value, 3)))
        if not self.blocked:
            self.on_change(self.number)

    def interpretText(self):
        pass


def test_unit_change_keeps_exactly_the_same_weight():
    ns = ast_loader.load("page_weight_field_qt.py", {"_WEIGHT_UNITS"})
    Base = ast_loader.load_methods(
        "page_weight_field_qt.py", "PageWeightField",
        {"_on_weight_changed", "_on_unit_changed", "weight"},
        _WEIGHT_UNITS=ns["_WEIGHT_UNITS"])

    class Window(Base):
        def __init__(self):
            self.unit = 1                                      # Mo
            self._unit = types.SimpleNamespace(currentIndex=lambda: self.unit)
            self._spin = FakeSpin(self._on_weight_changed)
            self._weight = 1024 * 1024

        def choose(self, unit):
            self.unit = unit
            self._on_unit_changed()

    window = Window()
    window.choose(0)
    assert window._spin.number == 1024 and window.weight() == 1024 * 1024
    window._spin.setValue(100)                          # 100 Ko saisis
    assert window.weight() == 100 * 1024
    window.choose(1)
    assert window._spin.number == 0.098                 # affichage arrondi seulement
    assert window.weight() == 100 * 1024
    window.choose(0)
    assert window._spin.number == 100


@pytest.mark.parametrize("text, value", [
    ("1", 1.0), ("1,5", 1.5), ("1.5", 1.5), (" 0,25 ", 0.25), ("2,", 2.0),
    ("", None), ("abc", None), ("1,234", 1.234), (",5", 0.5), ("2500", 2500.0), ("1,2,3", None), ("-1", None), ("1 Mo", None),
])
def test_typed_number(text, value):
    assert parse_weight(text) == value
