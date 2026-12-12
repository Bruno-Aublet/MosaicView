"""Fabrique de documents DjVu de synthèse pour les tests du lecteur
modules/qt/djvu_book.py et le fuzzing (fuzz/fuzz_files.py).

Un document est un fichier IFF : « AT&T », puis un bloc « FORM » de type
« DJVU » (une page) ou « DJVM » (plusieurs pages, regroupées dans le
fichier, annoncées par un bloc « DIRM »). Chaque page porte un bloc « INFO »
(dimensions, résolution) et, au besoin, un fond « BGjp » (image JPEG) :
- page sans fond : blanche ;
- fond JPEG en couleur : page en couleur ;
- fond JPEG en niveaux de gris fait de carrés noirs et blancs alignés sur
  les blocs de 8 pixels du JPEG : noir et blanc pur, sans nuance.

Le bloc DIRM est écrit sans sa partie compressée (tailles et noms des
pages, en BZZ, qu'aucun outil de Python n'écrit) : djvu-rs retrouve alors
les pages par leurs positions, seules données obligatoires ici.

Fonctions :
- chunk(kind, data)          : bloc IFF (taille paire) ;
- info(width, height, dpi)   : bloc INFO ;
- background(color, w, h)    : bloc BGjp de couleur unie ;
- black_and_white(w, h)      : bloc BGjp moitié noire, moitié blanche ;
- page(*chunks)              : bloc FORM:DJVU ;
- document(pages)            : octets du fichier, une page (DJVU) ou plusieurs (DJVM) ;
- write(path, pages)         : écrit le document.
"""
import io
import struct

from PIL import Image


def chunk(kind, data):
    """Bloc IFF `kind` (4 octets) : taille sur 4 octets puis données,
    complétées d'un octet nul si leur taille est impaire."""
    block = kind + struct.pack(">I", len(data)) + data
    return block + b"\x00" * (len(data) % 2)


def info(width, height, dpi=300, flags=1):
    """Bloc INFO : largeur et hauteur (gros-boutistes), version 24, résolution
    (petit-boutiste), gamma 2,2, drapeaux `flags` : orientation normale (1),
    tournée d'un demi-tour (2) ou d'un quart de tour (5, 6)."""
    return chunk(b"INFO", struct.pack(">HH", width, height) + bytes([24, 0])
                 + struct.pack("<H", dpi) + bytes([22, flags]))


def _jpeg(image):
    buf = io.BytesIO()
    image.save(buf, "JPEG", quality=100)
    return buf.getvalue()


def background(color, width, height):
    """Fond JPEG uni de couleur `color` (RGB)."""
    return chunk(b"BGjp", _jpeg(Image.new("RGB", (width, height), color)))


def black_and_white(width, height):
    """Fond JPEG en niveaux de gris : moitié gauche noire, moitié droite
    blanche, frontière sur un multiple de 8 pixels (aucune nuance au rendu)."""
    image = Image.new("L", (width, height), 255)
    image.paste(0, (0, 0, (width // 16) * 8, height))
    return chunk(b"BGjp", _jpeg(image))


def page(*chunks):
    """Bloc FORM:DJVU d'une page."""
    body = b"DJVU" + b"".join(chunks)
    return b"FORM" + struct.pack(">I", len(body)) + body


def document(pages):
    """Octets d'un document : une page seule (FORM:DJVU), ou plusieurs
    regroupées (FORM:DJVM, positions des pages dans le bloc DIRM, comptées
    depuis le début du fichier)."""
    if len(pages) == 1:
        return b"AT&T" + pages[0]
    padded = [p + b"\x00" * (len(p) % 2) for p in pages]
    dirm_data_len = 3 + 4 * len(pages)
    position = 4 + 12 + 8 + dirm_data_len + dirm_data_len % 2
    offsets = []
    for p in padded:
        offsets.append(position)
        position += len(p)
    dirm = chunk(b"DIRM", bytes([0x81]) + struct.pack(">H", len(pages))
                 + b"".join(struct.pack(">I", o) for o in offsets))
    body = b"DJVM" + dirm + b"".join(padded)
    return b"AT&T" + b"FORM" + struct.pack(">I", len(body)) + body


def write(path, pages):
    """Écrit le document fait de `pages` (blocs FORM:DJVU) dans `path`."""
    with open(path, "wb") as f:
        f.write(document(pages))
    return str(path)
