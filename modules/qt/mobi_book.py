"""Livres MOBI et AZW3 (format des liseuses d'Amazon) lus comme des BD : leurs
images deviennent les pages, dans l'ordre de lecture du livre. Sans Qt.

Un livre protégé par DRM est refusé (ProtectedBookError) : jamais de
contournement. Le format KFX, organisé autrement, n'est pas un MOBI.

Structure du fichier (base Palm « PDB » de type BOOKMOBI) :
- en-tête de 78 octets, puis la table des enregistrements (position de chacun
  dans le fichier) ;
- enregistrement 0 : en-tête PalmDOC (compression du texte, longueur du texte,
  nombre d'enregistrements de texte, chiffrement), en-tête MOBI (version,
  index de la première image, index du texte réassemblé…), bloc EXTH
  (couverture : 201, vignette : 202, début de la partie KF8 : 121) ;
- enregistrements du texte (HTML compressé), index, puis les images, rangées
  telles quelles (JPEG, PNG, GIF, BMP), sans compression à défaire.

Trois variantes :
- MOBI6, l'ancien format : les images sont appelées par <img recindex="00012">
  (rang de l'image à partir de 1) ;
- KF8 (AZW3) : texte découpé en « squelettes » (un par document du livre) et
  « fragments » insérés dans ces squelettes, réassemblés d'après deux index ;
  images appelées par « kindle:embed:XXXX » (rang en base 32, à partir de 1),
  un dessin SVG à part par « kindle:flow:XXXX » (numéro du flux, table FDST) ;
- « combo » : une partie MOBI6 suivie d'une partie KF8 (EXTH 121 : premier
  enregistrement de la partie KF8, précédé d'un enregistrement « BOUNDARY »).
  La partie KF8 est lue ; elle n'a pas d'images à elle : elle désigne celles de
  la partie MOBI6, numérotées depuis la première image de cette partie.

Ordre des pages (MobiBook.pages) :
1. les images appelées par le texte, dans l'ordre où il les appelle (chacune à
   sa première apparition), dans les balises <img> et <image> (même motif que
   archive_names.epub_reading_order). KF8 : documents dans l'ordre des
   squelettes. Réassemblage impossible (index abîmés) : ordre d'apparition dans
   le texte brut ; texte illisible : aucune image appelée ;
2. puis les images que le texte n'appelle pas, dans l'ordre des
   enregistrements. La couverture déclarée (EXTH 201) passe en tête si le
   texte ne l'appelle pas ; la vignette (EXTH 202), copie réduite de la
   couverture, est écartée si le texte ne l'appelle pas.
Une image appelée par le texte mais absente du livre (enregistrement
« \\xa0\\xa0\\xa0\\xa0 » : image haute définition rangée seulement dans le
fichier .azw.res voisin) reste une page, illisible (MissingImageError) : jamais
une page perdue en silence.

Nom d'une page : son rang dans l'ordre de lecture, sur 4 chiffres, et
l'extension de son format (« 0001.jpg ») ; l'ordre des noms est celui du livre.

Mêmes règles dans la DLL des vignettes de l'Explorateur
(thumbnail_provider/src/mobi_reader.cpp) : toute modification s'y reporte.
"""

import os
import re
import struct

from modules.qt.archive_names import ArchiveListRefusedError, ArchiveRefusedError
from modules.qt.tag_search import IMAGE_SOURCE_ATTRIBUTE, TagSearch

MOBI_TYPE = b"BOOKMOBI"
_TYPE_OFFSET = 60

# Texte du livre gardé pour en tirer l'ordre des pages : au-delà, l'ordre des
# enregistrements prend le relais. Un roman tient en quelques Mo.
MAX_BOOK_TEXT = 64 * 1024 * 1024
# Enregistrement de structure (texte compressé, index, tables) : au-delà, il
# est jugé abîmé. Les vrais font au plus quelques dizaines de Ko.
MAX_STRUCTURE_RECORD = 1024 * 1024
# Octets déplacés pour insérer les fragments KF8 dans leurs squelettes : au-delà,
# les index sont jugés abîmés (ordre du texte brut). Un vrai livre en déplace
# quelques Mo ; des milliers de fragments insérés en tête d'un long squelette en
# déplaceraient des dizaines de Go. Jamais en dessous de kMaxMobiWork
# (thumbnail_provider/src/mv_limits.h) : la DLL des vignettes compte au moins
# autant d'étapes pour la même insertion, et ne fait alors aucune vignette.
_MAX_ASSEMBLY_MOVES = 1024 * 1024 * 1024
# Profondeur des renvois entre entrées du dictionnaire HUFF/CDIC
_MAX_HUFF_DEPTH = 32
# Octets d'un nombre de longueur variable des index (35 bits)
_MAX_VARINT_BYTES = 5

_NO_INDEX = 0xFFFFFFFF
_PLACEHOLDER = b"\xa0\xa0\xa0\xa0"

# Formats d'image d'un livre, reconnus à leurs premiers octets
_IMAGE_MAGIC = (
    (b"\xff\xd8\xff", ".jpg"),
    (b"\x89PNG\r\n\x1a\n", ".png"),
    (b"GIF87a", ".gif"),
    (b"GIF89a", ".gif"),
    (b"BM", ".bmp"),
)
_MAGIC_LEN = 8

# Balise qui affiche une image : même recherche qu'archive_names.epub_reading_order,
# c'est-à-dire re.findall(rb'<(?:\w+:)?(?:img|image)\b[^>]*?\b(?:src|xlink:href|href)
# \s*=\s*["\']([^"\']+)["\']'), en temps linéaire (tag_search : avec re, un
# texte fait de débuts de balise jamais refermés bloquait l'ouverture des heures)
_IMAGE_TAGS = TagSearch("img|image", IMAGE_SOURCE_ATTRIBUTE, binary=True)
_EMBED_RE = re.compile(rb'kindle:embed:([0-9A-V]{4})')
_FLOW_RE = re.compile(rb'kindle:flow:([0-9A-V]{4})')
# re.findall(rb'<img\b[^>]*?\brecindex\s*=\s*["\']?(\d+)'), en temps linéaire
_RECINDEX_TAGS = TagSearch("img", r'\brecindex\s*=\s*["\']?(\d+)', prefix=False, binary=True)


class ProtectedBookError(ArchiveListRefusedError):
    """Livre protégé par DRM : refusé, jamais contourné. L'ouverture
    l'annonce avec sa raison (read_errors, clé drm), comme une archive
    refusée par une limite, jamais comme un fichier invalide."""

    expected_error = True


class MissingImageError(ArchiveRefusedError):
    """Page appelée par le texte dont l'image n'est pas dans le livre (image
    haute définition rangée seulement dans le fichier .azw.res voisin)."""

    expected_error = True


class _BrokenStructure(Exception):
    """Texte ou index illisible : l'ordre se replie sur la règle suivante."""


def is_mobi(head):
    """Vrai si `head` (au moins les 68 premiers octets d'un fichier) est
    l'en-tête d'un livre MOBI ou AZW3."""
    return head[_TYPE_OFFSET:_TYPE_OFFSET + len(MOBI_TYPE)] == MOBI_TYPE


def mobi_extension(path):
    """Extension qui convient au livre `path` : « .azw3 » pour un livre KF8
    seul, « .mobi » pour un MOBI6 ou un combo (et si l'en-tête ne se lit
    pas). Lit le seul enregistrement 0, chiffré ou non : un livre protégé mal
    nommé se renomme aussi."""
    try:
        with open(path, "rb") as f:
            head = f.read(86)
            if len(head) < 86 or not is_mobi(head):
                return ".mobi"
            f.seek(struct.unpack_from(">L", head, 78)[0])
            rec0 = f.read(MAX_STRUCTURE_RECORD)
    except OSError:
        return ".mobi"   # repli : extension du format le plus répandu
    if len(rec0) < 0x84 or rec0[16:20] != b"MOBI":
        return ".mobi"
    version = struct.unpack_from(">L", rec0, 36)[0]
    # Version 8 dans l'enregistrement 0 : livre KF8 seul, même avec une entrée
    # EXTH 121 ; un combo commence par sa partie MOBI6 (version 6)
    return ".azw3" if version == 8 else ".mobi"


def _exth(rec):
    """Bloc EXTH de l'enregistrement 0 d'une partie : {type: [octets…]}
    (vide sans bloc, entrées abîmées ignorées à partir de la première)."""
    exth = {}
    header_len = struct.unpack_from(">L", rec, 20)[0]
    flags = struct.unpack_from(">L", rec, 0x80)[0]
    pos = 16 + header_len
    if flags & 0x40 and rec[pos:pos + 4] == b"EXTH" and pos + 12 <= len(rec):
        count = struct.unpack_from(">L", rec, pos + 8)[0]
        pos += 12
        for i in range(count):
            if pos + 8 > len(rec):
                break
            kind, length = struct.unpack_from(">LL", rec, pos)
            if length < 8 or pos + length > len(rec):
                break
            exth.setdefault(kind, []).append(rec[pos + 8:pos + length])
            pos += length
    return exth


def image_extension(head):
    """Extension du format d'image de ces premiers octets, None sinon."""
    for magic, ext in _IMAGE_MAGIC:
        if head.startswith(magic):
            return ext
    return None


class MobiPage:
    """Une page du livre : `name` (« 0001.jpg »), `record` (numéro de son
    enregistrement), `size` (octets), `missing` (image absente du livre)."""

    __slots__ = ("name", "record", "size", "missing")

    def __init__(self, name, record, size, missing):
        self.name = name
        self.record = record
        self.size = size
        self.missing = missing

    def __repr__(self):
        return f"MobiPage({self.name!r}, {self.record})"


class MobiBook:
    """Livre MOBI ou AZW3 ouvert : ses pages dans l'ordre de lecture (pages)
    et leur lecture (read). Fichier gardé ouvert jusqu'à close().

    Lève ArchiveRefusedError si le fichier n'est pas un livre lisible (en-tête
    ou table des enregistrements abîmés), ProtectedBookError s'il est protégé
    par DRM. kf8 : vrai pour un livre KF8 seul (extension .azw3), faux pour un
    MOBI6 ou un combo (extension .mobi)."""

    def __init__(self, path):
        self.path = path
        self._file = open(path, "rb")
        try:
            self._offsets = self._read_record_table()
            self._load()
        except BaseException:
            self.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def close(self):
        handle, self._file = self._file, None
        if handle is not None:
            handle.close()

    # ── Enregistrements ──────────────────────────────────────────────────────

    def _read_record_table(self):
        """Positions de début des enregistrements, plus la fin du fichier.
        Refus si elles ne se suivent pas dans le fichier."""
        f = self._file
        f.seek(0, os.SEEK_END)
        file_size = f.tell()
        f.seek(0)
        head = f.read(78)
        if len(head) < 78 or not is_mobi(head):
            raise ArchiveRefusedError("not a MOBI book")
        count = struct.unpack_from(">H", head, 76)[0]
        if count == 0:
            raise ArchiveRefusedError("damaged MOBI book")
        table = f.read(8 * count)
        if len(table) < 8 * count:
            raise ArchiveRefusedError("damaged MOBI book")
        offsets = [struct.unpack_from(">L", table, 8 * i)[0] for i in range(count)]
        offsets.append(file_size)
        start = 78 + 8 * count
        for i in range(count):
            if offsets[i] < start or offsets[i] > offsets[i + 1]:
                raise ArchiveRefusedError("damaged MOBI book")
        return offsets

    def _count(self):
        return len(self._offsets) - 1

    def _size(self, index):
        return self._offsets[index + 1] - self._offsets[index]

    def _record(self, index, limit=MAX_STRUCTURE_RECORD):
        """Octets de l'enregistrement `index`, s'il ne dépasse pas `limit`."""
        if not 0 <= index < self._count():
            raise _BrokenStructure(f"record {index}")
        size = self._size(index)
        if size > limit:
            raise _BrokenStructure(f"record {index} too large")
        self._file.seek(self._offsets[index])
        return self._file.read(size)

    def _head(self, index):
        """Premiers octets de l'enregistrement `index` (type de contenu)."""
        self._file.seek(self._offsets[index])
        return self._file.read(min(_MAGIC_LEN, self._size(index)))

    # ── En-têtes ─────────────────────────────────────────────────────────────

    def _header(self, index):
        """(enregistrement 0 d'une partie, dict EXTH {type: [octets…]})."""
        try:
            rec = self._record(index)
        except _BrokenStructure:
            raise ArchiveRefusedError("damaged MOBI book") from None
        if len(rec) < 0x84 or rec[16:20] != b"MOBI":
            raise ArchiveRefusedError("damaged MOBI book")
        if struct.unpack_from(">H", rec, 12)[0] != 0:
            raise ProtectedBookError("DRM-protected book")
        return rec, _exth(rec)

    @staticmethod
    def _u32(rec, offset):
        if offset + 4 > len(rec):
            return _NO_INDEX
        return struct.unpack_from(">L", rec, offset)[0]

    @staticmethod
    def _exth_number(exth, kind):
        values = exth.get(kind)
        if not values or len(values[0]) != 4:
            return None
        return struct.unpack(">L", values[0])[0]

    def _load(self):
        rec0, exth0 = self._header(0)
        version = self._u32(rec0, 36)
        boundary = self._exth_number(exth0, 121)
        image_base = self._u32(rec0, 0x6C)
        resource_end = self._count()
        if version != 8 and boundary is not None and boundary != _NO_INDEX:
            # Combo : partie KF8 après l'enregistrement BOUNDARY, images de la
            # partie MOBI6. Un enregistrement 0 en version 8 est toujours un
            # livre KF8 seul, même avec une entrée EXTH 121 (écrite par
            # certains outils dans un AZW3)
            if not 1 <= boundary < self._count() or self._head(boundary - 1) != b"BOUNDARY":
                raise ArchiveRefusedError("damaged MOBI book")
            part, (rec, exth) = boundary, self._header(boundary)
            resource_end = boundary - 1
            self.kf8 = False
            is_kf8 = True
        else:
            part, rec, exth = 0, rec0, exth0
            is_kf8 = version == 8
            self.kf8 = is_kf8
        cover = self._exth_number(exth, 201)
        thumb = self._exth_number(exth, 202)
        if cover is None and exth is not exth0:
            cover = self._exth_number(exth0, 201)
        if thumb is None and exth is not exth0:
            thumb = self._exth_number(exth0, 202)

        try:
            text = self._text(part, rec)
        except _BrokenStructure:
            text = None
        refs = []
        if text is not None:
            if is_kf8:
                refs = self._kf8_references(part, rec, text, image_base)
            else:
                refs = [image_base + int(n) - 1 for n in _RECINDEX_TAGS.findall(text)]
        self.pages = self._pages(refs, image_base, resource_end, cover, thumb)

    # ── Texte ────────────────────────────────────────────────────────────────

    def _text(self, part, rec):
        """Texte décompressé de la partie (octets), ou _BrokenStructure."""
        compression = struct.unpack_from(">H", rec, 0)[0]
        text_len = self._u32(rec, 4)
        count = struct.unpack_from(">H", rec, 8)[0]
        if text_len > MAX_BOOK_TEXT:
            raise _BrokenStructure("text too large")
        header_len = self._u32(rec, 20)
        extra_flags = struct.unpack_from(">H", rec, 0xF2)[0] if header_len >= 0xE4 and len(rec) >= 0xF4 else 0
        if compression == 1:
            decode = bytes
        elif compression == 2:
            decode = _palmdoc
        elif compression == 17480:
            decode = self._huffcdic(part, rec)
        else:
            raise _BrokenStructure(f"compression {compression}")
        out = bytearray()
        for i in range(count):
            data = _strip_trailing_entries(self._record(part + 1 + i), extra_flags)
            out += decode(data)
            if len(out) > text_len + MAX_STRUCTURE_RECORD:
                raise _BrokenStructure("text larger than announced")
        return bytes(out[:text_len])

    def _huffcdic(self, part, rec):
        """Fonction de décompression HUFF/CDIC du texte de la partie."""
        first = self._u32(rec, 0x70)
        count = self._u32(rec, 0x74)
        if first == _NO_INDEX or count < 2 or count > self._count():
            raise _BrokenStructure("huffman records")
        return _HuffCdic(self._record(part + first),
                         [self._record(part + first + i) for i in range(1, count)]).unpack

    # ── KF8 : texte réassemblé et images appelées ────────────────────────────

    def _kf8_references(self, part, rec, text, image_base):
        """Enregistrements des images appelées par le texte KF8, dans l'ordre."""
        flows = [(0, len(text))]
        fdst = self._u32(rec, 0xC0)
        if fdst != _NO_INDEX:
            try:
                flows = _fdst_flows(self._record(part + fdst), len(text))
            except _BrokenStructure:
                pass  # repli : texte entier comme seul flux, aucun dessin SVG à part
        flow0 = text[flows[0][0]:flows[0][1]]
        try:
            documents = self._assemble(part, rec, flow0)
        except (_BrokenStructure, struct.error, IndexError, ValueError, KeyError):
            documents = [flow0]
        refs = []
        flows_read = set()
        for doc in documents:
            for url in _IMAGE_TAGS.findall(doc):
                refs.extend(self._url_references(url, text, flows, image_base, flows_read))
        return refs

    def _url_references(self, url, text, flows, image_base, flows_read=None):
        """Enregistrements des images appelées par `url`. Un flux à part
        (kindle:flow) n'est suivi que si `flows_read` est donné, et une seule
        fois : ses images sont déjà dans l'ordre depuis son premier appel
        (_pages ne garde que la première apparition d'une image), alors que le
        relire à chaque appel occupait MosaicView des secondes sur un livre
        piégé qui appelle des milliers de fois un long flux."""
        embed = _EMBED_RE.match(url)
        if embed:
            return [image_base + int(embed.group(1), 32) - 1]
        flow = _FLOW_RE.match(url)
        if flow and flows_read is not None:
            number = int(flow.group(1), 32)
            if number in flows_read:
                return []
            if 0 < number < len(flows):
                flows_read.add(number)
                start, end = flows[number]
                refs = []
                for inner in _IMAGE_TAGS.findall(text[start:end]):
                    refs.extend(self._url_references(inner, text, flows, image_base))
                return refs
        return []

    def _assemble(self, part, rec, flow0):
        """Documents du livre KF8, dans l'ordre des squelettes : chaque
        squelette avec ses fragments insérés à leur place.

        Le document est complété en place (bytearray) : reconstruit à chaque
        fragment, il était recopié en entier autant de fois qu'il a de
        fragments. Un fragment vide ne change rien et n'est pas inséré."""
        skeletons = self._index(part, self._u32(rec, 0xFC))
        fragments = self._index(part, self._u32(rec, 0xF8))
        documents = []
        next_fragment = 0
        used = 0
        moved = 0
        for key, tags in skeletons:
            frag_count = tags[1][0]
            start, length = tags[6][0], tags[6][1]
            if start + length > len(flow0):
                raise _BrokenStructure("skeleton")
            doc = bytearray(flow0[start:start + length])
            used += length
            base = start + length
            for i in range(frag_count):
                fkey, ftags = fragments[next_fragment]
                next_fragment += 1
                if not fkey.isdigit():
                    raise _BrokenStructure("fragment key")
                insert = int(fkey) - start
                flen = ftags[6][1]
                if not 0 <= insert <= len(doc) or base + flen > len(flow0):
                    raise _BrokenStructure("fragment")
                if flen:
                    moved += len(doc) - insert + flen
                    if moved > _MAX_ASSEMBLY_MOVES:
                        raise _BrokenStructure("fragments too costly to insert")
                    doc[insert:insert] = flow0[base:base + flen]
                base += flen
                used += flen
            # Squelettes et fragments se partagent le texte : jamais plus
            if used > len(flow0):
                raise _BrokenStructure("assembled text larger than the text")
            documents.append(bytes(doc))
        return documents

    def _index(self, part, first):
        """Entrées d'un index (INDX) : [(clé, {étiquette: [valeurs…]})]."""
        if first == _NO_INDEX:
            raise _BrokenStructure("no index")
        header = self._record(part + first)
        if header[:4] != b"INDX":
            raise _BrokenStructure("index header")
        header_len = self._u32(header, 4)
        code = self._u32(header, 28)
        records = self._u32(header, 24)
        ordt_count, ordt_entries = self._u32(header, 0xA4), self._u32(header, 0xA8)
        if code == 0xFDEA or ordt_count not in (0, _NO_INDEX) or ordt_entries not in (0, _NO_INDEX):
            # Clés écrites dans une table de caractères à part (ORDT)
            raise _BrokenStructure("ORDT index")
        tagx = header[header_len:]
        if tagx[:4] != b"TAGX":
            raise _BrokenStructure("TAGX")
        tagx_len = self._u32(tagx, 4)
        control_bytes = self._u32(tagx, 8)
        if tagx_len > len(tagx):
            raise _BrokenStructure("TAGX")
        tags = [tuple(tagx[i:i + 4]) for i in range(12, tagx_len - 3, 4)]
        entries = []
        for r in range(1, records + 1):
            data = self._record(part + first + r)
            if data[:4] != b"INDX":
                raise _BrokenStructure("index record")
            idxt = self._u32(data, 20)
            count = self._u32(data, 24)
            if data[idxt:idxt + 4] != b"IDXT" or idxt + 4 + 2 * count > len(data):
                raise _BrokenStructure("IDXT")
            positions = [struct.unpack_from(">H", data, idxt + 4 + 2 * j)[0] for j in range(count)]
            positions.append(idxt)
            for j in range(count):
                pos, end = positions[j], positions[j + 1]
                if not pos < end <= idxt:
                    raise _BrokenStructure("index entry")
                key_len = data[pos]
                key = data[pos + 1:pos + 1 + key_len]
                entries.append((key, _tag_values(data, pos + 1 + key_len, end, tags, control_bytes)))
        return entries

    # ── Pages ────────────────────────────────────────────────────────────────

    def _pages(self, refs, image_base, resource_end, cover, thumb):
        kinds = {}

        def kind_of(index):
            """Extension de l'image de l'enregistrement, « missing » pour une
            image absente du livre, None pour autre chose."""
            if index not in kinds:
                kinds[index] = None
                if image_base <= index < resource_end:
                    head = self._head(index)
                    if head[:4] == _PLACEHOLDER:
                        kinds[index] = "missing"
                    else:
                        kinds[index] = image_extension(head)
            return kinds[index]

        order = []
        seen = set()
        for index in refs:
            if index not in seen and kind_of(index):
                seen.add(index)
                order.append(index)
        cover_rec = image_base + cover if cover is not None and image_base != _NO_INDEX else None
        thumb_rec = image_base + thumb if thumb is not None and image_base != _NO_INDEX else None
        rest = []
        if image_base != _NO_INDEX:
            for index in range(image_base, min(resource_end, self._count())):
                if index in seen or index == thumb_rec and thumb_rec != cover_rec:
                    continue
                ext = kind_of(index)
                if ext and ext != "missing":
                    rest.append(index)
        if cover_rec in rest:
            rest.remove(cover_rec)
            order.insert(0, cover_rec)
        pages = []
        for position, index in enumerate(order + rest, 1):
            ext = kind_of(index)
            missing = ext == "missing"
            pages.append(MobiPage(f"{position:04d}{'.jpg' if missing else ext}", index,
                                  0 if missing else self._size(index), missing))
        return pages

    def read(self, page):
        """Octets de l'image de `page` (taille limitée à MAX_MEMBER_SIZE)."""
        if page.missing:
            raise MissingImageError("image stored in the .azw.res file")
        from modules.qt.archive_members import _check_member_size
        _check_member_size(page.size)
        self._file.seek(self._offsets[page.record])
        return self._file.read(page.size)


# ═══════════════════════════════════════════════════════════════════════════════
# Décompression et index
# ═══════════════════════════════════════════════════════════════════════════════

def _strip_trailing_entries(data, flags):
    """Enregistrement de texte sans ses données annexes de fin (indiquées par
    les bits de `flags`) : à retirer avant la décompression. Bits 1 et
    suivants : une donnée chacun, dont la taille est écrite à la fin, en
    nombre de longueur variable lu à l'envers ; bit 0 (retiré en dernier) :
    octets d'un caractère coupé entre deux enregistrements."""
    size = len(data)
    bits = flags >> 1
    while bits:
        if bits & 1:
            value, shift, pos = 0, 0, size
            while pos > 0:
                byte = data[pos - 1]
                value |= (byte & 0x7F) << shift
                shift += 7
                pos -= 1
                if byte & 0x80 or shift >= 28:
                    break
            if value > size:
                raise _BrokenStructure("trailing entry")
            size -= value
        bits >>= 1
    if flags & 1 and size > 0:
        size -= (data[size - 1] & 0x3) + 1
        if size < 0:
            raise _BrokenStructure("trailing entry")
    return data[:size]


def _palmdoc(data):
    """Décompression PalmDOC (LZ77 simple) d'un enregistrement de texte."""
    out = bytearray()
    i = 0
    n = len(data)
    while i < n:
        c = data[i]
        i += 1
        if c == 0 or 0x09 <= c <= 0x7F:
            out.append(c)
        elif c <= 0x08:
            if i + c > n:
                raise _BrokenStructure("palmdoc literal")
            out += data[i:i + c]
            i += c
        elif c >= 0xC0:
            out.append(0x20)
            out.append(c ^ 0x80)
        else:
            if i >= n:
                raise _BrokenStructure("palmdoc copy")
            pair = (c << 8) | data[i]
            i += 1
            distance = (pair >> 3) & 0x7FF
            length = (pair & 0x7) + 3
            if distance == 0 or distance > len(out):
                raise _BrokenStructure("palmdoc distance")
            for k in range(length):
                out.append(out[-distance])
    return bytes(out)


class _HuffCdic:
    """Décompression HUFF/CDIC : code de Huffman canonique (enregistrement
    HUFF) qui désigne des entrées d'un dictionnaire (enregistrements CDIC) ;
    une entrée est du texte, ou elle-même compressée (décompressée une fois,
    à sa première utilisation)."""

    def __init__(self, huff, cdics):
        if huff[:8] != b"HUFF\x00\x00\x00\x18" or len(huff) < 24:
            raise _BrokenStructure("HUFF")
        off1, off2 = struct.unpack_from(">LL", huff, 8)
        if off1 + 1024 > len(huff) or off2 + 256 > len(huff):
            raise _BrokenStructure("HUFF")
        self.table1 = []
        for value in struct.unpack_from(">256L", huff, off1):
            code_len = value & 0x1F
            terminal = value & 0x80
            if code_len == 0 or (code_len <= 8 and not terminal):
                raise _BrokenStructure("HUFF code")
            max_code = (((value >> 8) + 1) << (32 - code_len)) - 1
            self.table1.append((code_len, terminal, max_code))
        limits = struct.unpack_from(">64L", huff, off2)
        self.min_codes = [0] + [limits[2 * k] << (32 - (k + 1)) for k in range(32)]
        self.max_codes = [0] + [((limits[2 * k + 1] + 1) << (32 - (k + 1))) - 1 for k in range(32)]
        self.entries = []
        for cdic in cdics:
            if cdic[:8] != b"CDIC\x00\x00\x00\x10" or len(cdic) < 16:
                raise _BrokenStructure("CDIC")
            phrases, bits = struct.unpack_from(">LL", cdic, 8)
            if bits > 31:
                raise _BrokenStructure("CDIC")
            n = min(1 << bits, phrases - len(self.entries))
            if n < 0 or 16 + 2 * n > len(cdic):
                raise _BrokenStructure("CDIC")
            for offset in struct.unpack_from(f">{n}H", cdic, 16):
                start = 16 + offset
                if start + 2 > len(cdic):
                    raise _BrokenStructure("CDIC entry")
                length = struct.unpack_from(">H", cdic, start)[0]
                data = cdic[start + 2:start + 2 + (length & 0x7FFF)]
                if len(data) != length & 0x7FFF:
                    raise _BrokenStructure("CDIC entry")
                self.entries.append([data, bool(length & 0x8000)])
        self._depth = 0

    def unpack(self, data):
        if self._depth >= _MAX_HUFF_DEPTH:
            raise _BrokenStructure("HUFF depth")
        self._depth += 1
        try:
            return self._unpack(data)
        finally:
            self._depth -= 1

    def _unpack(self, data):
        bits_left = len(data) * 8
        padded = data + b"\x00" * 8
        pos = 0
        word = struct.unpack_from(">Q", padded, pos)[0]
        n = 32
        out = bytearray()
        while True:
            if n <= 0:
                pos += 4
                word = struct.unpack_from(">Q", padded, pos)[0]
                n += 32
            code = (word >> n) & 0xFFFFFFFF
            code_len, terminal, max_code = self.table1[code >> 24]
            if not terminal:
                while code_len < 32 and code < self.min_codes[code_len]:
                    code_len += 1
                if code < self.min_codes[code_len]:
                    raise _BrokenStructure("HUFF code")
                max_code = self.max_codes[code_len]
            n -= code_len
            bits_left -= code_len
            if bits_left < 0:
                break
            r = (max_code - code) >> (32 - code_len)
            if not 0 <= r < len(self.entries):
                raise _BrokenStructure("HUFF entry")
            entry = self.entries[r]
            if entry[1] is None:
                raise _BrokenStructure("HUFF loop")
            if not entry[1]:
                # Entrée compressée : marquée en cours pendant sa
                # décompression (un renvoi vers elle-même serait sans fin)
                entry[1] = None
                entry[0] = self.unpack(entry[0])
                entry[1] = True
            out += entry[0]
            if len(out) > MAX_STRUCTURE_RECORD:
                raise _BrokenStructure("HUFF output")
        return bytes(out)


def _fdst_flows(fdst, text_len):
    """[(début, fin)] des flux du texte KF8 (table FDST) ; le flux 0 est le
    texte des documents, les suivants des feuilles de style ou des dessins."""
    if fdst[:4] != b"FDST" or len(fdst) < 12:
        raise _BrokenStructure("FDST")
    offset, count = struct.unpack_from(">LL", fdst, 4)
    if count == 0 or offset + 8 * count > len(fdst):
        raise _BrokenStructure("FDST")
    flows = [struct.unpack_from(">LL", fdst, offset + 8 * i) for i in range(count)]
    for start, end in flows:
        if not start <= end <= text_len:
            raise _BrokenStructure("FDST")
    return flows


def _varint(data, pos, end):
    """(octets lus, valeur) d'un nombre de longueur variable des index : 7
    bits par octet, le dernier marqué par son bit de poids fort."""
    value = 0
    for count in range(1, _MAX_VARINT_BYTES + 1):
        if pos + count > end:
            raise _BrokenStructure("index value")
        byte = data[pos + count - 1]
        value = (value << 7) | (byte & 0x7F)
        if byte & 0x80:
            return count, value
    raise _BrokenStructure("index value")


def _tag_values(data, start, end, tags, control_bytes):
    """{étiquette: [valeurs…]} d'une entrée d'index (table TAGX : étiquette,
    valeurs par élément, masque, fin d'octet de contrôle)."""
    if start + control_bytes > end:
        raise _BrokenStructure("index entry")
    found = []
    control = 0
    for tag, per_entry, mask, end_flag in tags:
        if end_flag & 0x01:
            control += 1
            continue
        if control >= control_bytes:
            raise _BrokenStructure("index entry")
        value = data[start + control] & mask
        if value == 0:
            continue
        if value == mask and bin(mask).count("1") > 1:
            found.append((tag, None, per_entry, True))
        else:
            while mask and not mask & 1:
                mask >>= 1
                value >>= 1
            found.append((tag, value, per_entry, False))
    pos = start + control_bytes
    result = {}
    resolved = []
    # Les longueurs en octets suivent les octets de contrôle, avant les valeurs
    for tag, value, per_entry, by_bytes in found:
        if by_bytes:
            used, value = _varint(data, pos, end)
            pos += used
        resolved.append((tag, value, per_entry, by_bytes))
    for tag, value, per_entry, by_bytes in resolved:
        values = []
        if by_bytes:
            consumed = 0
            while consumed < value:
                used, v = _varint(data, pos, end)
                pos += used
                consumed += used
                values.append(v)
        else:
            for k in range(value * per_entry):
                used, v = _varint(data, pos, end)
                pos += used
                values.append(v)
        result[tag] = values
    return result
