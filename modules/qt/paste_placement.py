"""
paste_placement.py — Place des pages collées (Ctrl+V) dans le document, sans Qt.

Une page collée qui est la copie d'une page encore présente dans le document
où l'on colle (copiée par MosaicView : clipboard_qt.copied_page_token) se place
juste après sa source, et après les copies de cette source qui la suivent
déjà : 3, 3-COPY, 3-COPY2. Toute autre page collée (Explorateur, autre
panneau, autre instance, source supprimée ou coupée) va à la fin du document,
rangée par nom avec les autres pages collées en même temps. L'ordre des pages
existantes ne change jamais : rien n'est retrié.
"""

import os
import re

from modules.qt.undo_redo import has_entry_key


def page_folder(name):
    """Dossier de l'archive qui contient la page `name` (« A/B/ »), "" à la racine."""
    head, sep, _tail = name.rpartition("/")
    return head + sep


def index_of_page(images_data, token):
    """Position de la page qui porte le jeton `token` (undo_redo.entry_key),
    None si elle n'est plus dans le document."""
    if token is None:
        return None
    for i, entry in enumerate(images_data):
        if has_entry_key(entry, token):
            return i
    return None


def is_copy_name(name, source_name):
    """True si `name` est le nom d'une copie collée de la page `source_name`
    (PanelWidget._ImageLoadWorker._copy_suffixed_name : « base-COPY.ext »,
    « base-COPY2.ext »…), quelle que soit son extension, qui a pu être corrigée
    d'après le vrai format de l'image."""
    base = os.path.splitext(source_name)[0]
    return re.fullmatch(re.escape(base) + r"-COPY\d*(\.[^./]*)?", name) is not None


def place_pasted_pages(images_data, new_entries, source_token_of, sort_key):
    """Ajoute `new_entries` (dans l'ordre du presse-papiers) à `images_data`.

    source_token_of(entry) : jeton de la page dont `entry` est la copie, ou
    None. Une page dont la source est dans `images_data` est insérée après
    elle et après les copies qui la suivent (is_copy_name) ; les autres vont à
    la fin, rangées entre elles par `sort_key` appliquée à leur nom. Les pages
    déjà présentes gardent leur ordre."""
    at_end = []
    for entry in new_entries:
        idx = index_of_page(images_data, source_token_of(entry))
        if idx is None:
            at_end.append(entry)
            continue
        source_name = images_data[idx].get("orig_name", "")
        pos = idx + 1
        while pos < len(images_data) and is_copy_name(
                images_data[pos].get("orig_name", ""), source_name):
            pos += 1
        images_data.insert(pos, entry)
    images_data.extend(sorted(at_end, key=lambda e: sort_key(e["orig_name"])))
