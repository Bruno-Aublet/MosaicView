"""Fabrique de livres MOBI et AZW3 de synthèse pour les tests du lecteur
modules/qt/mobi_book.py (et les essais de la DLL des vignettes) : base PDB
« BOOKMOBI », enregistrement 0 (en-têtes PalmDOC, MOBI, EXTH), texte
compressé, index KF8 (squelettes et fragments), table des flux (FDST).

Fonctions de bas niveau, assemblées par chaque test :
- record0(...)           : en-têtes d'une partie ;
- text_records(...)      : texte découpé en enregistrements de 4096 octets,
                           compressés (1 : aucune, 2 : PalmDOC), données
                           annexes de fin ajoutées selon extra_flags ;
- skeleton_index / fragment_index : index KF8 (INDX + TAGX) ;
- fdst(...)              : table des flux ;
- write_pdb(path, records).
"""
import struct

NO_INDEX = 0xFFFFFFFF
BOUNDARY = b"BOUNDARY"
PLACEHOLDER = b"\xa0\xa0\xa0\xa0"


def write_pdb(path, records, name=b"Aaaa"):
    """Écrit la base PDB de type BOOKMOBI faite de `records` (octets)."""
    count = len(records)
    header = bytearray(78)
    header[:len(name)] = name
    header[60:68] = b"BOOKMOBI"
    struct.pack_into(">H", header, 76, count)
    table = bytearray()
    pos = 78 + 8 * count + 2
    for i, rec in enumerate(records):
        table += struct.pack(">LL", pos, 2 * i)
        pos += len(rec)
    with open(path, "wb") as f:
        f.write(bytes(header) + bytes(table) + b"\x00\x00" + b"".join(records))


def exth_block(values):
    """Bloc EXTH : `values` = {type: int (4 octets) ou octets}."""
    body = bytearray()
    for kind, value in values.items():
        data = struct.pack(">L", value) if isinstance(value, int) else value
        body += struct.pack(">LL", kind, 8 + len(data)) + data
    block = b"EXTH" + struct.pack(">LL", 12 + len(body), len(values)) + bytes(body)
    return block + b"\x00" * (-len(block) % 4)


def record0(*, text_len, text_count, compression=2, encryption=0, version=6,
            first_image=NO_INDEX, exth=None, fdst=NO_INDEX, fdst_count=0,
            skeleton=NO_INDEX, fragment=NO_INDEX, huff_first=0, huff_count=0,
            extra_flags=0):
    """Enregistrement 0 d'une partie (index relatifs au début de la partie)."""
    header_len = 264
    rec = bytearray(16 + header_len)
    struct.pack_into(">HHLHHHH", rec, 0, compression, 0, text_len, text_count, 4096, encryption, 0)
    rec[16:20] = b"MOBI"
    struct.pack_into(">LLLLL", rec, 20, header_len, 2, 65001, 0x12345678, version)
    for offset in range(0x28, 0x50, 4):
        struct.pack_into(">L", rec, offset, NO_INDEX)
    struct.pack_into(">L", rec, 0x50, NO_INDEX)
    struct.pack_into(">L", rec, 0x6C, first_image)
    struct.pack_into(">LL", rec, 0x70, huff_first, huff_count)
    struct.pack_into(">L", rec, 0x80, 0x40 if exth else 0)
    struct.pack_into(">L", rec, 0xA4, NO_INDEX)
    struct.pack_into(">LL", rec, 0xC0, fdst, fdst_count)
    struct.pack_into(">H", rec, 0xF2, extra_flags)
    struct.pack_into(">LLLLL", rec, 0xF4, NO_INDEX, fragment, skeleton, NO_INDEX, NO_INDEX)
    if exth:
        rec += exth_block(exth)
    return bytes(rec)


def palmdoc_literal(data):
    """Compression PalmDOC sans répétition : chaque octet tel quel, ou
    précédé de 0x01 s'il serait pris pour une instruction."""
    out = bytearray()
    for b in data:
        if b == 0 or 0x09 <= b <= 0x7F:
            out.append(b)
        else:
            out += bytes((1, b))
    return bytes(out)


def trailing_entry(size):
    """Donnée annexe de fin de `size` octets, taille comprise, écrite en
    nombre de longueur variable lu à l'envers (bit de poids fort sur le
    premier octet)."""
    filler = b"\x55" * (size - 1)
    return filler + bytes((0x80 | size,))


def text_records(text, compression=2, extra_flags=0):
    """Texte découpé en enregistrements de 4096 octets, compressés, suivis de
    leurs données annexes (bit 1 : une donnée de 3 octets ; bit 0 : un octet
    de caractère coupé, taille 0 + 1)."""
    records = []
    for start in range(0, len(text), 4096):
        chunk = text[start:start + 4096]
        data = palmdoc_literal(chunk) if compression == 2 else chunk
        if extra_flags & 1:
            data += b"\x00"
        if extra_flags & 2:
            data += trailing_entry(3)
        records.append(data)
    return records


def _varint(value):
    """Nombre de longueur variable des index (dernier octet marqué)."""
    groups = [value & 0x7F]
    value >>= 7
    while value:
        groups.append(value & 0x7F)
        value >>= 7
    groups.reverse()
    groups[-1] |= 0x80
    return bytes(groups)


def index_records(tags, entries, control_bytes=1):
    """[en-tête INDX, enregistrement de données] d'un index : `tags` liste
    de (étiquette, valeurs par élément, masque, fin) ; `entries` liste de
    (clé, octets de contrôle, [valeurs])."""
    header_len = 192
    tagx = b"TAGX" + struct.pack(">LL", 12 + 4 * len(tags), control_bytes)
    tagx += b"".join(bytes(t) for t in tags)
    header = bytearray(header_len)
    header[:4] = b"INDX"
    struct.pack_into(">L", header, 4, header_len)
    struct.pack_into(">L", header, 24, 1)
    header = bytes(header) + tagx

    body = bytearray()
    positions = []
    for key, control, values in entries:
        positions.append(header_len + len(body))
        body += bytes((len(key),)) + key + bytes(control) + b"".join(_varint(v) for v in values)
    idxt = header_len + len(body)
    data = bytearray(header_len)
    data[:4] = b"INDX"
    struct.pack_into(">L", data, 4, header_len)
    struct.pack_into(">LL", data, 20, idxt, len(entries))
    data = bytes(data) + bytes(body) + b"IDXT" + b"".join(struct.pack(">H", p) for p in positions)
    return [header, data]


def skeleton_index(skeletons):
    """Index des squelettes : `skeletons` liste de (nombre de fragments,
    début, longueur) dans le flux 0."""
    tags = [(1, 1, 0x03, 0), (6, 2, 0x0C, 0), (0, 0, 0, 1)]
    entries = [(b"SKEL%010d" % i, [0x05], [count, start, length])
               for i, (count, start, length) in enumerate(skeletons)]
    return index_records(tags, entries)


def fragment_index(fragments):
    """Index des fragments : `fragments` liste de (position d'insertion,
    numéro du document, longueur)."""
    tags = [(2, 1, 0x01, 0), (3, 1, 0x02, 0), (4, 1, 0x04, 0), (6, 2, 0x08, 0), (0, 0, 0, 1)]
    entries = [(b"%010d" % insert, [0x0F], [0, doc, i, 0, length])
               for i, (insert, doc, length) in enumerate(fragments)]
    return index_records(tags, entries)


def fdst(flows):
    """Table des flux : `flows` liste de (début, fin)."""
    return b"FDST" + struct.pack(">LL", 12, len(flows)) + b"".join(
        struct.pack(">LL", s, e) for s, e in flows)


def embed(number):
    """Référence KF8 à la `number`-ième ressource (base 32 sur 4 chiffres)."""
    digits = "0123456789ABCDEFGHIJKLMNOPQRSTUV"
    out = ""
    for k in range(4):
        out = digits[number % 32] + out
        number //= 32
    return out.encode()
