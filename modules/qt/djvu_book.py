"""Documents DjVu (.djvu, .djv) lus comme des BD : chaque page du document
devient une page, à sa résolution d'origine. Sans Qt.

Le décodage est fait par djvu-rs (bibliothèque Rust, licence MIT, paquet
Python « djvu-rs »), écrit d'après la spécification publique du DjVu, sans
DjVuLibre.

Une page DjVu n'est ni un JPEG ni un PNG : elle est faite de couches
superposées (masque noir et blanc JB2, fond et couleurs IW44 par ondelettes),
qu'aucun lecteur de BD ne connaît. Chaque page est donc rendue en image, puis
écrite en PNG, sans perte :
- en PNG 1 bit si la page rendue n'a que du noir et du blanc pur (pages de
  texte : masque seul), image identique, plusieurs fois plus légère ;
- en PNG couleur (RGB) sinon. Le fond IW44 est déjà compressé avec perte
  dans le DjVu : le PNG garde exactement l'image décodée, là où un JPEG
  ajouterait une seconde perte.

Structure du fichier : « AT&T » puis un bloc IFF « FORM », de type « DJVU »
(document d'une page) ou « DJVM » (document de plusieurs pages, regroupées
dans le fichier ; un document « indirect », dont les pages sont des fichiers
voisins, a ses pages illisibles). Un fichier « DJVI » seul (dictionnaire
partagé) n'est pas un document.

Pages nommées par leur rang (« 0001.png »…), dans l'ordre du document, que
l'ordre des noms reproduit (archive_names.natural_key).

Très grandes pages : djvu-rs ne rend pas plus de 8192 × 8192 pixels en une
fois. Au-delà, la page est rendue par bandes horizontales, dans son
orientation d'affichage (largeur et hauteur échangées pour une page tournée
d'un quart de tour, lue dans son bloc INFO), puis assemblée.

Blocs plus grands que leur page : un fond ou un premier plan (JPEG « BGjp »,
« FGjp », IW44 « BG44 », « FG44 ») et un masque « Smmr » annoncent leurs
propres dimensions, et djvu-rs les décode à cette taille, quelle que soit
celle de la page. Un document piégé de quelques centaines d'octets ferait
ainsi réserver des gigaoctets. Dans un DjVu, ces images ne sont jamais plus
grandes que leur page (elles le sont souvent moins, sous-échantillonnées) :
une page dont un bloc annonce plus est refusée avant son rendu
(_oversized_pages, qui lit seulement les en-têtes des blocs).

Toute erreur du décodeur, y compris un arrêt interne de la bibliothèque Rust
(« PanicException », qui ne dérive pas d'Exception), devient une
ArchiveRefusedError : document ou page refusé pour une raison connue, jamais
un défaut du programme écrit dans le journal des erreurs, et jamais une
exception qui échapperait aux `except Exception` des workers.
"""
import os

DJVU_SIGNATURE = b"AT&TFORM"
# Types de bloc FORM d'un document : une page, ou plusieurs regroupées
_DOCUMENT_FORMS = (b"DJVU", b"DJVM")
# En-tête lu pour la détection : « AT&T », « FORM », taille (4 octets), type
HEADER_SIZE = 16

# Couleurs d'une page en noir et blanc pur, écrite en PNG 1 bit
_BLACK_AND_WHITE = ((0, 0, 0), (255, 255, 255))

# Plus grande image que djvu-rs rend en une fois (RGBA de 256 Mo) : au-delà,
# il s'arrête (« range end index … out of range »), et la page est rendue par
# bandes horizontales (render(region=…)), aux pixels identiques
_MAX_RENDER_PIXELS = 8192 * 8192

# Taille d'un fichier DjVu : djvu-rs le lit en entier en mémoire. Les tailles
# d'un DjVu tiennent sur 4 octets : aucun vrai document ne dépasse 4 Go, et un
# fichier plus gros (octets en trop au bout, fichier fabriqué) est refusé avant
# d'être chargé. Même limite que la DLL des vignettes (kMaxDjvuFile,
# thumbnail_provider/src/mv_limits.h).
MAX_DOCUMENT_SIZE = 4 * 1024 * 1024 * 1024


def is_djvu(head):
    """Vrai si `head` (au moins les HEADER_SIZE premiers octets d'un fichier)
    est l'en-tête d'un document DjVu (une page ou plusieurs)."""
    return (head[:len(DJVU_SIGNATURE)] == DJVU_SIGNATURE
            and head[12:16] in _DOCUMENT_FORMS)


# Blocs d'une page qui annoncent leurs propres dimensions
_JPEG_CHUNKS = (b"BGjp", b"FGjp")
_IW44_CHUNKS = (b"BG44", b"FG44")
_MMR_CHUNK = b"Smmr"
# Marqueurs JPEG de début d'image (SOF) qui portent hauteur et largeur
_JPEG_SOF = frozenset(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}
# Blocs examinés au plus dans tout le document : au-delà (document piégé fait
# de blocs minuscules), toutes ses pages sont refusées
_MAX_CHUNKS = 1_000_000


class _TooManyChunks(Exception):
    pass


def _chunks(f, start, end, counter):
    """(type, position des données, taille) des blocs IFF entre `start` et
    `end`, lus par leurs en-têtes seulement ; s'arrête au premier en-tête
    incomplet ou qui déborde."""
    pos = start
    while pos + 8 <= end:
        counter[0] += 1
        if counter[0] > _MAX_CHUNKS:
            raise _TooManyChunks()
        f.seek(pos)
        head = f.read(8)
        if len(head) < 8:
            return
        size = int.from_bytes(head[4:8], "big")
        if pos + 8 + size > end:
            return
        yield head[:4], pos + 8, size
        pos += 8 + size + (size % 2)


def _jpeg_size(f, start, size):
    """(largeur, hauteur) annoncées par le JPEG de `size` octets à `start`,
    lues dans son marqueur de début d'image, None s'il n'en a pas."""
    end = start + size
    f.seek(start)
    if f.read(2) != b"\xff\xd8":
        return None
    pos = start + 2
    while pos + 4 <= end:
        f.seek(pos)
        head = f.read(4)
        if len(head) < 4 or head[0] != 0xFF:
            return None
        marker = head[1]
        if marker == 0xFF:    # octet de remplissage
            pos += 1
            continue
        if marker in (0x01, *range(0xD0, 0xD8)):    # marqueurs sans longueur
            pos += 2
            continue
        if marker == 0xDA:    # début des données : aucun SOF avant
            return None
        length = int.from_bytes(head[2:4], "big")
        if marker in _JPEG_SOF:
            data = f.read(5)
            if len(data) < 5:
                return None
            return int.from_bytes(data[3:5], "big"), int.from_bytes(data[1:3], "big")
        pos += 2 + length
    return None


def _declared_size(f, kind, start, size):
    """(largeur, hauteur) annoncées par le bloc `kind`, None s'il n'en
    annonce pas (bloc IW44 qui n'est pas le premier de son image)."""
    if kind in _JPEG_CHUNKS:
        return _jpeg_size(f, start, size)
    f.seek(start)
    head = f.read(9)
    if kind in _IW44_CHUNKS:
        # Premier bloc (numéro 0) : numéro, tranches, version (2 octets),
        # largeur, hauteur
        if len(head) >= 8 and head[0] == 0:
            return int.from_bytes(head[4:6], "big"), int.from_bytes(head[6:8], "big")
        return None
    # Smmr : « MMR » et un octet de drapeaux, largeur, hauteur
    if len(head) >= 8 and head[:3] == b"MMR":
        return int.from_bytes(head[4:6], "big"), int.from_bytes(head[6:8], "big")
    return None


def _oversized_page(f, start, end, counter):
    """((largeur, hauteur) du premier bloc de la page FORM:DJVU (données entre
    `start` et `end`) plus grand que la page, None sinon ; (largeur, hauteur,
    drapeaux) du premier bloc INFO, celui que lit djvu-rs, None s'il n'y en a
    pas avant le bloc trop grand)."""
    width = height = None
    first_info = None
    for kind, data_start, size in _chunks(f, start, end, counter):
        if kind == b"INFO":
            f.seek(data_start)
            info = f.read(min(size, 10))
            if len(info) >= 4:
                width, height = int.from_bytes(info[:2], "big"), int.from_bytes(info[2:4], "big")
                if first_info is None:
                    # Drapeaux absents (bloc court) : orientation normale
                    first_info = (width, height, info[9] if len(info) >= 10 else 0)
        elif kind in _JPEG_CHUNKS or kind in _IW44_CHUNKS or kind == _MMR_CHUNK:
            declared = _declared_size(f, kind, data_start, size)
            if declared and (width is None or declared[0] > width or declared[1] > height):
                return declared, first_info
    return None, first_info


def _oversized_pages(path, page_count):
    """({indice de page : (largeur, hauteur) annoncées} des pages dont un bloc
    est plus grand que la page ; liste, par page, de (largeur, hauteur,
    drapeaux) de son premier bloc INFO, ou None si les pages trouvées ne
    sont pas celles du document). Pages d'un document de plusieurs pages
    (FORM:DJVM) prises dans l'ordre du fichier ; si leur nombre n'est pas
    celui des pages du document, ou au-delà de _MAX_CHUNKS blocs, toutes
    les pages sont refusées dès qu'un bloc l'est."""
    counter = [0]
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            file_end = f.tell()
            f.seek(0)
            head = f.read(16)
            form_end = min(file_end, 12 + int.from_bytes(head[8:12], "big"))
            if head[12:16] == b"DJVU":
                found = [_oversized_page(f, 16, form_end, counter)]
            else:
                found = []
                for kind, data_start, size in _chunks(f, 16, form_end, counter):
                    if kind == b"FORM":
                        f.seek(data_start)
                        if f.read(4) == b"DJVU":
                            found.append(_oversized_page(f, data_start + 4, data_start + size,
                                                         counter))
    except _TooManyChunks:
        return {i: (0, 0) for i in range(page_count)}, None
    infos = [info for _declared, info in found] if len(found) == page_count else None
    bad = [d for d, _info in found if d]
    if not bad:
        return {}, infos
    if len(found) != page_count:
        return {i: bad[0] for i in range(page_count)}, infos
    return {i: d for i, (d, _info) in enumerate(found) if d}, infos


def _probe_shape(djvu_page):
    """Orientation de la page telle que djvu-rs la rend, lue sur un rendu
    d'environ 512 pixels de côté : 1 en largeur, -1 en hauteur, 0 si elle
    paraît carrée ou que sa résolution est inconnue."""
    dpi = djvu_page.dpi
    if not dpi or dpi <= 0:
        return 0
    probe_dpi = dpi * 512 // max(djvu_page.width, djvu_page.height)
    if probe_dpi < 1:
        # Résolution trop basse pour un rendu réduit (il serait à la taille
        # de la page)
        return 0
    width, height = djvu_page.render(dpi=probe_dpi).to_pil().size
    return (width > height) - (width < height)


def _refused(error):
    """ArchiveRefusedError qui remplace l'erreur `error` du décodeur."""
    from modules.qt.archive_names import ArchiveRefusedError
    message = str(error) or type(error).__name__
    return ArchiveRefusedError(f"DjVu: {message}")


def _is_decoder_panic(error):
    """Vrai pour l'arrêt interne de la bibliothèque Rust (PanicException de
    pyo3), qui dérive de BaseException : un `except Exception` ne l'attrape
    pas. Reconnu par son nom : sa classe n'est importable d'aucun module."""
    return type(error).__name__ == "PanicException"


class DjvuPage:
    """Une page du document : `name` (« 0001.png ») et `index` (rang à partir
    de 0). Sa taille n'est connue qu'une fois la page rendue (size : None,
    comme un membre de CB7)."""

    __slots__ = ("name", "index", "size")

    def __init__(self, name, index):
        self.name = name
        self.index = index
        self.size = None

    def __repr__(self):
        return f"DjvuPage({self.name!r})"


class DjvuBook:
    """Document DjVu ouvert : ses pages dans l'ordre du document (pages) et
    leur lecture (read), en PNG. djvu-rs lit le fichier entier à l'ouverture :
    aucun fichier ne reste ouvert, Windows peut le renommer ou le supprimer.

    Lève ArchiveRefusedError si le fichier n'est pas un document lisible,
    ArchiveListRefusedError s'il annonce plus de MAX_ARCHIVE_MEMBERS pages ou
    dépasse MAX_DOCUMENT_SIZE (raison « taille > limite » en octets, traduite à
    l'affichage par read_errors.read_error_text)."""

    def __init__(self, path):
        import djvu_rs
        self.path = path
        try:
            size = os.path.getsize(path)
        except OSError:
            size = 0    # fichier introuvable : l'ouverture ci-dessous le refuse
        if size > MAX_DOCUMENT_SIZE:
            from modules.qt.archive_names import ArchiveListRefusedError
            raise ArchiveListRefusedError(f"{size} > {MAX_DOCUMENT_SIZE}")
        try:
            self._doc = djvu_rs.Document.open(os.fspath(path))
            count = self._doc.page_count()
        except Exception as e:
            if isinstance(e, djvu_rs.Error):
                raise _refused(e) from e
            raise
        except BaseException as e:
            if _is_decoder_panic(e):
                raise _refused(e) from e
            raise
        from modules.qt.archive_members import _check_member_count
        _check_member_count(count)
        try:
            self._oversized, self._infos = _oversized_pages(path, count)
        except OSError as e:
            raise _refused(e) from e
        width = max(4, len(str(count)))
        self.pages = [DjvuPage(f"{i + 1:0{width}d}.png", i) for i in range(count)]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def close(self):
        self._doc = None

    def read(self, page):
        """Octets PNG de `page`, rendue à sa résolution d'origine (PNG 1 bit
        pour une page en noir et blanc pur, RGB sinon), résolution de la page
        écrite dans le PNG. Refus (ArchiveRefusedError) : page illisible,
        dimensions impossibles ou au-delà de la limite de pixels de Pillow
        (vérifiées avant le rendu, qui réserve 4 octets par pixel), PNG de
        plus de MAX_MEMBER_SIZE."""
        return self._guarded(self._render, page)

    def cover(self, max_width, max_height):
        """Image PIL (RGB) de la première page, rendue directement à la taille
        qui tient dans max_width × max_height, proportions gardées, jamais
        agrandie. Aperçu de la Bibliothèque : la page entière encodée en PNG
        puis relue prenait plusieurs secondes pour une page en couleur à
        600 dpi, son seul rendu réduit une fraction de seconde. None si le
        document n'a aucune page ; mêmes refus que read."""
        if not self.pages:
            return None
        return self._guarded(self._render_cover, max_width, max_height)

    def _guarded(self, function, *args):
        """Appel de `function` dont les erreurs du décodeur deviennent un refus
        (ArchiveRefusedError), arrêt interne de djvu-rs compris."""
        import djvu_rs
        try:
            return function(*args)
        except Exception as e:
            if isinstance(e, djvu_rs.Error):
                raise _refused(e) from e
            raise
        except BaseException as e:
            if _is_decoder_panic(e):
                raise _refused(e) from e
            raise

    def _checked_page(self, index):
        """Page djvu-rs d'indice `index`, refusée si ses dimensions sont
        impossibles ou au-delà de la limite de pixels de Pillow, ou si l'un de
        ses blocs annonce une image plus grande qu'elle (_oversized_pages)."""
        from PIL import Image
        from modules.qt.archive_names import ArchiveRefusedError

        if index in self._oversized:
            width, height = self._oversized[index]
            raise ArchiveRefusedError(f"Dimensions invalides: {width}x{height}")
        djvu_page = self._doc.page(index)
        width, height = djvu_page.width, djvu_page.height
        if width <= 0 or height <= 0:
            raise ArchiveRefusedError(f"Dimensions invalides: {width}x{height}")
        # Même seuil de refus que Pillow (Image.open lève DecompressionBombError
        # au-delà du double de MAX_IMAGE_PIXELS) ; la limite n'est jamais
        # modifiée ici, seulement lue
        limit = Image.MAX_IMAGE_PIXELS
        if limit and width * height > 2 * limit:
            raise ArchiveRefusedError(
                f"Image size ({width * height} pixels) exceeds limit of {2 * limit} pixels")
        return djvu_page

    def _render_cover(self, max_width, max_height):
        djvu_page = self._checked_page(self.pages[0].index)
        # Taille demandée dans l'orientation d'affichage, comme la page lue :
        # calculée sur les dimensions non tournées, une page tournée d'un
        # quart de tour serait écrasée dans un cadre à l'autre orientation
        size = self._info_display_size(self.pages[0].index, djvu_page)
        if size is None:
            width, height = djvu_page.width, djvu_page.height
            if _probe_shape(djvu_page) * (width - height) < 0:
                width, height = height, width
        else:
            width, height = size
        scale = min(1.0, max(1, max_width) / width, max(1, max_height) / height)
        size = (max(1, round(width * scale)), max(1, round(height * scale)))
        return djvu_page.render(size=size).to_pil().convert("RGB")

    def _info_display_size(self, index, djvu_page):
        """(largeur, hauteur) de la page `index` telle que djvu-rs la rend :
        échangées pour une page tournée d'un quart de tour (drapeaux 5 ou 6
        de son premier bloc INFO, comme djvu-rs, qui ne donne pas cette
        orientation en Python). None si le bloc INFO lu ne correspond pas à la
        page de djvu-rs (pages du fichier dans un autre ordre que celui du
        document)."""
        info = self._infos[index] if self._infos is not None else None
        width, height = djvu_page.width, djvu_page.height
        if info is None or info[:2] != (width, height):
            return None
        return (height, width) if info[2] & 0x07 in (5, 6) else (width, height)

    def _displayed_size(self, index, djvu_page):
        """Dimensions de _info_display_size, None aussi si un rendu réduit de
        la page contredit leur orientation."""
        size = self._info_display_size(index, djvu_page)
        if size is None or _probe_shape(djvu_page) * (size[0] - size[1]) < 0:
            return None
        return size

    def _render_rgb(self, page, djvu_page):
        """Image PIL (RGB) de la page à sa résolution d'origine. Au-delà de
        _MAX_RENDER_PIXELS, rendue par bandes horizontales collées l'une sous
        l'autre (pixels identiques à un rendu entier)."""
        from PIL import Image
        from modules.qt.archive_names import ArchiveRefusedError

        # Rendu RGBA ; un DjVu n'a pas de transparence, le canal alpha est
        # toujours opaque
        width, height = djvu_page.width, djvu_page.height
        if width * height <= _MAX_RENDER_PIXELS:
            return djvu_page.render().to_pil().convert("RGB")
        size = self._displayed_size(page.index, djvu_page)
        if size is None:
            raise ArchiveRefusedError(f"Dimensions invalides: {width}x{height}")
        width, height = size
        image = Image.new("RGB", size)
        rows = max(1, _MAX_RENDER_PIXELS // width)
        for top in range(0, height, rows):
            band = djvu_page.render(region=(0, top, width, min(rows, height - top)))
            image.paste(band.to_pil().convert("RGB"), (0, top))
        return image

    def _render(self, page):
        from PIL import Image
        from modules.qt.archive_members import _check_member_size
        from modules.qt.entries import encode_page

        djvu_page = self._checked_page(page.index)
        image = self._render_rgb(page, djvu_page)
        colors = image.getcolors(len(_BLACK_AND_WHITE))
        if colors is not None and all(color in _BLACK_AND_WHITE for _count, color in colors):
            image = image.convert("1", dither=Image.Dither.NONE)
        dpi = djvu_page.dpi
        # Recherche de la meilleure compression PNG (optimize) : quasi gratuite
        # et 30 à 40 % plus légère pour une page 1 bit ; pour une page en
        # couleur, 5 à 7 fois plus lente (près de 9 s pour une page de 16
        # millions de pixels) pour moins de 10 % gagnés
        data = encode_page(image, "PNG", dpi=(dpi, dpi) if dpi and dpi > 0 else None,
                           optimize=image.mode == "1")
        _check_member_size(len(data))
        page.size = len(data)
        return data
