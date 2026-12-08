"""Raisons traduites d'une erreur de lecture (modules/qt/read_errors.py).

Le message brut d'une erreur (zipfile, rarfile, tarfile, 7z, Pillow,
entries.create_entry) est stocké tel quel et traduit à l'affichage. Ces tests
vérifient la clé de traduction choisie pour chaque message, pas le texte d'une
langue : la fonction de traduction est remplacée par une fonction qui rend la
clé et ses paramètres.
"""
import pytest

from modules.qt import read_errors
from modules.qt.read_errors import (files_ignored_line, member_name_forms,
                                    read_error_text, unreadable_member_names)


@pytest.fixture(autouse=True)
def keys_instead_of_text(monkeypatch):
    def fake(key, **kwargs):
        params = ",".join(f"{k}={v}" for k, v in sorted(kwargs.items()))
        return f"[{key.rsplit('.', 1)[-1]}{':' + params if params else ''}]"
    monkeypatch.setattr(read_errors, "_", fake)


@pytest.mark.parametrize("raw, expected", [
    ("Bad CRC-32 for file 'notes.txt'", "[crc]"),
    ("CRC error in member p.jpg", "[crc]"),
    ("Error -3 while decompressing data: invalid block type", "[crc]"),
    ("Invalid data stream", "[crc]"),
    ("Corrupt input data", "[crc]"),
    ("File page.jpg is encrypted, password required for extraction", "[encrypted]"),
    ("Wrong password ?", "[encrypted]"),
    ("That compression method is not supported", "[unsupported_compression]"),
    ("compression type 9 (deflate64)", "[unsupported_compression]"),
    ("image file is truncated (12 bytes not processed)", "[truncated]"),
    ("Unexpected end of data", "[truncated]"),
    ("cannot identify image file <_io.BytesIO object at 0x0>", "[unknown_format]"),
    ("Fichier image vide", "[empty]"),
    ("Dimensions invalides: 0x0", "[invalid_dimensions]"),
    ("not enough free space to extract: 1000 bytes needed, 10 free", "[disk_space]"),
    ("extraction stopped: only 10 bytes left on the disk", "[disk_space]"),
    ("extraction larger than announced: more than 1000 bytes", "[larger_than_announced]"),
    ("too many files in the archive: more than 100000", "[too_many_files]"),
    ("too many files in the archive: list larger than 268435456 bytes", "[too_many_files]"),
    ("name too long in the archive: more than 131072 bytes", "[name_too_long]"),
    ("DRM-protected book", "[drm]"),
    ("image stored in the .azw.res file", "[image_in_res_file]"),
    ("4.20 Go > 500.0 Mo", "[too_large:max=500.0 Mo,size=4.20 Go]"),
    ("1.0 Mo > 976.6 Ko", "[too_large:max=976.6 Ko,size=1.0 Mo]"),
])
def test_known_causes_are_recognised(raw, expected):
    assert read_error_text(raw) == expected


def test_too_large_in_bytes_is_written_in_the_current_language(monkeypatch):
    """Raison brute d'un membre trop gros (archive_names.MemberTooLargeError.
    raw_reason) : en octets, écrite à l'affichage par format_file_size."""
    monkeypatch.setattr(read_errors, "format_file_size", lambda size: f"<{size}>")
    assert read_error_text("4509715660 > 524288000") == \
        "[too_large:max=<524288000>,size=<4509715660>]"


def test_member_too_large_keeps_its_size_in_bytes_for_the_page():
    from modules.qt.archive_names import ArchiveRefusedError, MemberTooLargeError
    error = MemberTooLargeError(4509715660, 524288000)
    assert isinstance(error, ArchiveRefusedError) and error.expected_error
    assert error.raw_reason == "4509715660 > 524288000"


def test_member_too_large_text_never_fails_without_languages(monkeypatch):
    """Son texte est écrit dans le journal d'un lot (exception_text) : il ne
    doit jamais lever, même si les langues ne sont pas chargées (repli de
    decimal_separator, comme celui de localization._)."""
    from modules.qt import localization
    from modules.qt.archive_names import MemberTooLargeError
    monkeypatch.setattr(localization, "_localization_manager", None)
    # Sans langues, _() rend le nom de la clé (units.gb) : seul compte qu'aucune
    # exception ne soit levée, le lot écrivant ce texte dans son journal
    assert " > " in str(MemberTooLargeError(4509715660, 524288000))


def test_reason_parameter_is_translated_each_time_it_is_formatted(monkeypatch):
    """ReadErrorReason, paramètre d'un message recalculé à chaque changement
    de langue : la raison est traduite à chaque mise en forme, dans la langue
    du moment."""
    reason = read_errors.ReadErrorReason("too many files in the archive: more than 100000")
    assert "Cannot import: {error}".format(error=reason) == "Cannot import: [too_many_files]"
    monkeypatch.setattr(read_errors, "_", lambda key, **kw: "AUTRE " + key.rsplit(".", 1)[-1])
    assert "{error}".format(error=reason) == "AUTRE too_many_files"


def test_unknown_cause_keeps_the_technical_message():
    assert read_error_text("Bad magic number for file header") == \
        "[other:detail=Bad magic number for file header]"


def test_long_technical_message_is_shortened():
    text = read_error_text("x" * 300)
    detail = text[len("[other:detail="):-1]
    assert len(detail) == read_errors._MAX_DETAIL and detail.endswith("…")


def test_empty_message_does_not_crash():
    assert read_error_text(None) == "[other:detail=]"


def test_member_name_forms():
    assert member_name_forms("./sub/p.jpg") >= {"./sub/p.jpg", "NEW-./sub/p.jpg", "p.jpg", "sub/p.jpg"}


def test_unreadable_member_names_keep_only_entries_without_data():
    entries = [
        {"orig_name": "notes.txt", "bytes": None},
        {"orig_name": "0002_b.jpg", "bytes": None},
        {"orig_name": "ok.jpg", "bytes": b"x"},
        {"orig_name": "sub/", "bytes": None, "is_dir": True},
    ]
    names = unreadable_member_names(entries)
    assert {"notes.txt", "0002_b.jpg", "b.jpg"} <= names
    assert "ok.jpg" not in names and "sub/" not in names


def test_member_error_line_is_rewritten():
    names = unreadable_member_names([{"orig_name": "notes.txt", "bytes": None}])
    line = files_ignored_line("notes.txt: Bad CRC-32 for file 'notes.txt'", names)
    assert line == "[line:name=notes.txt,reason=[crc]]"


def test_epub_member_error_matches_its_ranked_page():
    names = unreadable_member_names([{"orig_name": "0002_b.jpg", "bytes": None}])
    assert files_ignored_line("OEBPS/img/b.jpg: Bad CRC-32", names).startswith("[line:")


def test_other_lines_are_left_untouched():
    names = unreadable_member_names([{"orig_name": "notes.txt", "bytes": None}])
    translated = "Le fichier « x.cbz » n'est pas une archive ZIP valide : abîmé"
    assert files_ignored_line(translated, names) == translated
    assert files_ignored_line("File is not a zip file", names) == "File is not a zip file"


def test_without_member_names_every_line_is_a_member_error():
    assert files_ignored_line("a/b.txt: Bad CRC-32") == "[line:name=a/b.txt,reason=[crc]]"


def test_translated_line_is_translated_when_shown(monkeypatch):
    """Archive refusée, archive illisible : traduites à chaque affichage, dans
    la langue du moment (fenêtres de l'ouverture groupée)."""
    invalid = read_errors.TranslatedLine("messages.errors.zip_invalid.message", file="x.cbz")
    unread = read_errors.TranslatedLine("messages.read_errors.line", name="y.cbz",
                                        raw_reason="Bad CRC-32 for file 'p.jpg'")
    names = unreadable_member_names([{"orig_name": "notes.txt", "bytes": None}])
    assert files_ignored_line(invalid, names) == "[message:file=x.cbz]"
    assert files_ignored_line(unread) == "[line:name=y.cbz,reason=[crc]]"
    # Changement de langue : le texte suit
    monkeypatch.setattr(read_errors, "_", lambda key, **kw: "autre " + key.rsplit(".", 1)[-1])
    assert files_ignored_line(invalid) == "autre message"
