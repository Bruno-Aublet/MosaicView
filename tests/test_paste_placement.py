"""Place des pages collées (modules/qt/paste_placement.py) : la copie d'une
page encore présente dans le document va juste après elle et après ses
copies précédentes ; toute autre page collée va à la fin, rangée par nom
avec les autres. Les pages déjà présentes gardent leur ordre."""
from modules.qt.archive_names import natural_key
from modules.qt.paste_placement import (
    index_of_page,
    is_copy_name,
    page_folder,
    place_pasted_pages,
)
from modules.qt.undo_redo import entry_key


def page(name):
    return {"orig_name": name, "bytes": b"x", "extension": name.rsplit(".", 1)[-1],
            "is_image": True}


def names(pages):
    return [p["orig_name"] for p in pages]


def paste(document, copies):
    """copies : [(page collée, page source ou None)], dans l'ordre du presse-papiers."""
    source = {id(c): (entry_key(s) if s is not None else None) for c, s in copies}
    place_pasted_pages(document, [c for c, _s in copies], lambda e: source[id(e)], natural_key)


def test_copy_goes_right_after_its_source():
    p1, p2, p3 = page("p1.jpg"), page("p2.jpg"), page("p3.jpg")
    document = [p1, p2, p3]
    paste(document, [(page("p2-COPY.jpg"), p2)])
    assert names(document) == ["p1.jpg", "p2.jpg", "p2-COPY.jpg", "p3.jpg"]


def test_each_copy_goes_after_its_own_source():
    """Plusieurs pages copiées, non contiguës : chaque copie après sa source."""
    p1, p2, p3, p4 = page("p1.jpg"), page("p2.jpg"), page("p3.jpg"), page("p4.jpg")
    document = [p1, p2, p3, p4]
    paste(document, [(page("p1-COPY.jpg"), p1), (page("p3-COPY.jpg"), p3)])
    assert names(document) == ["p1.jpg", "p1-COPY.jpg", "p2.jpg", "p3.jpg", "p3-COPY.jpg",
                               "p4.jpg"]


def test_contiguous_copied_pages_each_follow_their_source():
    p1, p2 = page("p1.jpg"), page("p2.jpg")
    document = [p1, p2]
    paste(document, [(page("p1-COPY.jpg"), p1), (page("p2-COPY.jpg"), p2)])
    assert names(document) == ["p1.jpg", "p1-COPY.jpg", "p2.jpg", "p2-COPY.jpg"]


def test_next_copy_goes_after_the_previous_copies():
    """Même page collée plusieurs fois : 3, 3-COPY, 3-COPY2, 3-COPY3."""
    p3, p4 = page("p3.jpg"), page("p4.jpg")
    document = [p3, p4]
    paste(document, [(page("p3-COPY.jpg"), p3)])
    paste(document, [(page("p3-COPY2.jpg"), p3)])
    paste(document, [(page("p3-COPY3.png"), p3)])   # extension corrigée (vrai format)
    assert names(document) == ["p3.jpg", "p3-COPY.jpg", "p3-COPY2.jpg", "p3-COPY3.png",
                               "p4.jpg"]


def test_page_from_elsewhere_goes_at_the_end_sorted_by_name():
    """Explorateur, autre panneau, autre instance : aucune source dans le
    document, ajout à la fin, rangé par nom ; l'ordre choisi du document reste."""
    p1, p2 = page("p1.jpg"), page("p2.jpg")
    document = [p2, p1]   # ordre choisi par l'utilisateur
    paste(document, [(page("b.jpg"), None), (page("a.jpg"), None)])
    assert names(document) == ["p2.jpg", "p1.jpg", "a.jpg", "b.jpg"]


def test_page_of_the_other_panel_goes_at_the_end():
    other_panel_page = page("p1.jpg")
    document = [page("p1.jpg"), page("p2.jpg")]   # même nom, autre page
    paste(document, [(page("p1-COPY.jpg"), other_panel_page)])
    assert names(document) == ["p1.jpg", "p2.jpg", "p1-COPY.jpg"]


def test_cut_page_goes_at_the_end():
    """Source coupée (retirée du document) avant le collage."""
    p1, p2, p3 = page("p1.jpg"), page("p2.jpg"), page("p3.jpg")
    entry_key(p2)
    document = [p1, p3]
    paste(document, [(page("p2.jpg"), p2)])
    assert names(document) == ["p1.jpg", "p3.jpg", "p2.jpg"]


def test_copy_of_the_source_entry_is_not_the_source():
    """Une copie de l'entrée (dict(entry)) n'est pas la page : jeton différent."""
    p1 = page("p1.jpg")
    token = entry_key(p1)
    assert index_of_page([dict(p1)], token) is None
    assert index_of_page([p1], token) == 0
    assert index_of_page([p1], None) is None


def test_mixed_paste():
    p1, p2 = page("p1.jpg"), page("p2.jpg")
    document = [p1, p2]
    paste(document, [(page("z.jpg"), None), (page("p1-COPY.jpg"), p1)])
    assert names(document) == ["p1.jpg", "p1-COPY.jpg", "p2.jpg", "z.jpg"]


def test_copy_in_a_folder_follows_its_source():
    a1, a2, b1 = page("A/01.jpg"), page("A/02.jpg"), page("B/01.jpg")
    document = [a1, a2, b1]
    paste(document, [(page("A/01-COPY.jpg"), a1)])
    assert names(document) == ["A/01.jpg", "A/01-COPY.jpg", "A/02.jpg", "B/01.jpg"]


def test_page_folder():
    assert page_folder("01.jpg") == ""
    assert page_folder("A/01.jpg") == "A/"
    assert page_folder("A/B/01.jpg") == "A/B/"


def test_copy_names():
    assert is_copy_name("p3-COPY.jpg", "p3.jpg")
    assert is_copy_name("p3-COPY12.jpg", "p3.jpg")
    assert is_copy_name("p3-COPY2.png", "p3.jpg")
    assert is_copy_name("A/p3-COPY.jpg", "A/p3.jpg")
    assert not is_copy_name("p3-COPY.jpg", "A/p3.jpg")
    assert not is_copy_name("p4.jpg", "p3.jpg")
    assert not is_copy_name("p3-COPYx.jpg", "p3.jpg")
    assert not is_copy_name("p3-COPY-COPY.jpg", "p3.jpg")
    assert not is_copy_name("p3.5-COPY.jpg", "p3.jpg")
    assert is_copy_name("p(1)-COPY.jpg", "p(1).jpg")   # caractères spéciaux du nom
