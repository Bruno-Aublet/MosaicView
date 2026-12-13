"""
Règles de nommage des membres d'archives, communes à tous les lecteurs :
ouverture (archive_loader), ajout (import_merge_qt), conversions par lot
(batch_dialogs_qt) et import de métadonnées en lot (batch_metadata_dialog_qt).

Bibliothèque standard seule, aucun import Qt : les traitements par lot et les
tests l'importent sans charger le chargeur d'archives. Une règle de nommage
appliquée par un seul lecteur fait diverger le fichier produit selon le
chemin emprunté (ouverture puis enregistrement, ou conversion en lot) : elle
se place ici.
"""


import lzma
import os
import posixpath
import re
import struct
import tarfile
import unicodedata
import zipfile
from urllib.parse import unquote

from modules.qt.tag_search import IMAGE_SOURCE_ATTRIBUTE, TagSearch


# Drapeau « nom en UTF-8 » d'un membre ZIP (bit 11 des drapeaux généraux)
_ZIP_UTF8_FLAG = 0x800

# Caractères non latins tolérés dans un nom lu correctement
_NAME_SYMBOLS = "°«»–—’‘“”€½¼¾·"


def windows_text(raw):
    """Texte d'octets en codage Windows : cp1252, sinon latin-1 pour les quelques
    octets que cp1252 ne définit pas. Lu directement en latin-1, l'apostrophe
    typographique, l'euro, le tiret et les guillemets deviendraient des caractères
    de contrôle invisibles."""
    try:
        return raw.decode("cp1252")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def _looks_misread(name):
    """True si `name` contient des caractères qu'un nom de fichier ne contient
    pratiquement jamais (traits de cadre, lettres grecques, symboles
    mathématiques) : signe d'un nom lu avec le mauvais codage."""
    for char in name:
        if char.isascii() or char in _NAME_SYMBOLS:
            continue
        if not unicodedata.name(char, "").startswith("LATIN"):
            return True
    return False


def _mixed_case(name):
    """True si une majuscule non ASCII suit directement une minuscule
    (`cafÚ`, `crÞme`) : forme qu'un vrai nom n'a pratiquement jamais, et que
    produit un nom cp1252 lu en cp850."""
    return any(name[i].isupper() and not name[i].isascii() and name[i - 1].islower()
               for i in range(1, len(name)))


def _plausible_name(name):
    return "�" not in name and not _looks_misread(name) and not _mixed_case(name)


def zip_member_name(name):
    """Nom réel d'un membre ZIP écrit sans le drapeau UTF-8, que Python a lu
    en cp437 (`name`) comme le veut la norme ZIP.

    Beaucoup de logiciels écrivent pourtant ces noms autrement : en UTF-8
    sans le drapeau (outils Mac et Linux, scripts), en cp850 (dossier
    compressé de Windows en Europe de l'Ouest : les majuscules accentuées y
    diffèrent du cp437) ou en cp1252 (Windows « ANSI »). Lus en cp437, `Été`
    devenait `├ët├⌐`, `L'Île` `L'╫le`, `café` `cafΘ` ; l'ordre des pages en
    était faussé, et le premier enregistrement écrivait définitivement le
    nom abîmé.
    - UTF-8 valide avec des caractères non ASCII : UTF-8 (une telle suite
      d'octets n'apparaît pratiquement jamais par hasard dans un nom cp437) ;
    - nom cp437 peu plausible (traits de cadre, lettres grecques, majuscule
      accentuée au milieu d'un mot) : cp850 s'il donne un nom plausible,
      sinon cp1252 s'il en donne un ;
    - sinon `name` inchangé.
    Limite connue : un nom cp1252 dont la lettre accentuée commence un mot
    (`épisode`, `Ça`) est plausible en cp850 et lu ainsi (`Úpisode`) ;
    aucun critère sûr ne départage ces deux codages dans ce cas."""
    try:
        raw = name.encode("cp437")
    except UnicodeEncodeError:
        return name
    if raw.isascii():
        return name
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    if _looks_misread(name) or _mixed_case(name):
        for encoding in ("cp850", "cp1252"):
            candidate = raw.decode(encoding, errors="replace")
            if _plausible_name(candidate):
                return candidate
    return name


def fix_zip_names(zf):
    """Corrige sur place, dans le ZipFile ouvert en lecture `zf`, le nom des
    membres écrits sans le drapeau UTF-8 (zip_member_name) : `filename` de
    chaque ZipInfo et table des noms (NameToInfo, utilisée par read(nom)),
    de sorte que namelist(), infolist() et la lecture par nom donnent tous
    le nom réel. `orig_filename` reste celui lu par Python : zipfile le
    compare à l'en-tête local du membre à chaque lecture. Rend `zf`."""
    changed = False
    for info in zf.infolist():
        if info.flag_bits & _ZIP_UTF8_FLAG:
            continue
        fixed = zip_member_name(info.filename)
        if fixed != info.filename:
            info.filename = fixed
            changed = True
    if changed:
        # Même règle que zipfile : le dernier homonyme l'emporte
        zf.NameToInfo = {info.filename: info for info in zf.infolist()}
    return zf


def open_zip(file):
    """ZipFile ouvert en lecture sur `file` (chemin ou fichier), noms des
    membres corrigés (fix_zip_names). À utiliser pour toute archive dont les
    noms sont affichés, deviennent des noms de pages ou sont réécrits dans
    un CBZ : tous les lecteurs donnent ainsi les mêmes noms."""
    zf = zipfile.ZipFile(file, "r")
    try:
        return fix_zip_names(zf)
    except BaseException:
        zf.close()
        raise


def check_zip_member_in_file(zf, info):
    """Lève zipfile.BadZipFile si les données compressées annoncées par le
    membre `info` du ZipFile `zf` dépassent la fin du fichier. À appeler avant
    toute lecture entière d'un membre (zf.read).

    zipfile réserve d'un coup la taille compressée annoncée avant de lire un
    membre : un fichier de quelques Ko qui annonce 2 Go en ferait réserver
    autant. Il refuse lui-même un membre qui déborde sur le suivant
    (« Overlapped entries »), mais d'après la position des autres membres :
    une seule position absurde ailleurs dans l'archive désactive ce contrôle.
    Données au-delà de la fin du fichier : membre tronqué (raison
    « truncated » de read_errors), refusé aussi par la DLL des vignettes
    (miniz, read_packed_member). Taille du fichier inconnue (ZipFile ouvert
    sur un objet sans descripteur) : pas de contrôle."""
    try:
        file_size = os.fstat(zf.fp.fileno()).st_size
    except (AttributeError, OSError, ValueError):
        return
    # En-tête local : au moins sizeFileHeader (30) octets avant les données
    if info.header_offset + zipfile.sizeFileHeader + info.compress_size > file_size:
        raise zipfile.BadZipFile("Truncated member: compressed data beyond the end of the file")


# Dictionnaire LZMA gardé tel quel jusqu'à cette taille : 7-Zip n'en annonce
# pas plus par défaut, zipfile 8 Mo
_LZMA_DICTIONARY_KEPT = 64 * 1024 * 1024


class _BoundedLZMADecompressor(zipfile.LZMADecompressor):
    """zipfile.LZMADecompressor dont le dictionnaire, au-delà de
    _LZMA_DICTIONARY_KEPT, est ramené à la taille du membre (au moins
    _LZMA_DICTIONARY_KEPT).

    Les réglages LZMA d'un membre annoncent la taille du dictionnaire (jusqu'à
    4 Go), que liblzma réserve en entier avant de décompresser : un CBZ piégé
    de quelques Ko en faisait réserver autant. Une référence ne remonte jamais
    avant le début du membre : un membre intact donne les mêmes octets avec un
    dictionnaire de sa taille. Un membre abîmé, lui, peut se décoder au-delà
    de sa taille, où zipfile ne garde rien mais où un dictionnaire réduit
    refuserait une référence lointaine : la page deviendrait illisible au lieu
    d'altérée. D'où le seuil, sous lequel la lecture est celle de zipfile, et
    la sortie jamais arrêtée à la taille du membre. Copie de
    zipfile.LZMADecompressor (Python 3.11) pour le reste."""

    def __init__(self, size):
        super().__init__()
        self._size = size

    def decompress(self, data):
        try:
            return self._decompress(data)
        except lzma.LZMAError as e:
            # Données ou réglages abîmés : même message, en erreur de
            # zipfile, que le journal des erreurs reconnaît comme attendue
            # (levée ici, et non plus dans zipfile, elle passerait pour un
            # défaut du programme)
            raise zipfile.BadZipFile(str(e)) from e

    def _decompress(self, data):
        if self._decomp is None:
            self._unconsumed += data
            if len(self._unconsumed) <= 4:
                return b''
            psize, = struct.unpack('<H', self._unconsumed[2:4])
            if len(self._unconsumed) <= 4 + psize:
                return b''
            filters = lzma._decode_filter_properties(lzma.FILTER_LZMA1,
                                                     self._unconsumed[4:4 + psize])
            filters["dict_size"] = min(filters["dict_size"],
                                       max(self._size, _LZMA_DICTIONARY_KEPT))
            self._decomp = lzma.LZMADecompressor(lzma.FORMAT_RAW, filters=[filters])
            data = self._unconsumed[4 + psize:]
            del self._unconsumed
        result = self._decomp.decompress(data)
        self.eof = self._decomp.eof
        return result


def open_zip_member(zf, info):
    """zf.open(info) (ZipInfo, jamais un nom), avec, pour un membre compressé
    en LZMA, un dictionnaire démesuré ramené à la taille du membre
    (_BoundedLZMADecompressor). À utiliser pour toute lecture du contenu d'un
    membre d'une archive de l'utilisateur. Le flux rendu ne doit pas revenir en
    arrière (seek) : zipfile y recréerait son propre décompresseur."""
    src = zf.open(info)
    if info.compress_type == zipfile.ZIP_LZMA:
        src._decompressor = _BoundedLZMADecompressor(info.file_size)
    return src


def read_zip_member(zf, info):
    """Contenu entier du membre `info` (ZipInfo) : zf.read(info), après
    check_zip_member_in_file, par open_zip_member. Exceptions de zipfile
    inchangées (BadZipFile « Bad CRC-32 » une fois tout lu, etc.)."""
    check_zip_member_in_file(zf, info)
    with open_zip_member(zf, info) as src:
        return src.read()


def copy_zip_member_as_stored(archive_path, header_offset, dest_path):
    """Écrit dans `dest_path` les octets d'un membre du ZIP `archive_path`,
    désigné par la position de son en-tête (ZipInfo.header_offset : unique,
    même entre homonymes), tels qu'ils sont dans l'archive : CRC non contrôlé,
    aucune limite de taille (copie par blocs, rien n'est gardé en mémoire).

    Sert à copier la page réelle d'un membre illisible à l'ouverture (CRC
    faux, taille au-delà de MAX_MEMBER_SIZE) : la page n'a pas de données en
    mémoire, son contenu n'existe que dans l'archive. Lève une exception si
    le membre ne peut pas être décompressé (chiffré, compression non prise en
    charge, données tronquées) ou n'est plus à cette place."""
    import shutil
    with open_zip(archive_path) as zf:
        info = next((i for i in zf.infolist() if i.header_offset == header_offset), None)
        if info is None:
            raise KeyError(header_offset)
        with open_zip_member(zf, info) as src, open(dest_path, "wb") as out:
            # zipfile lève BadZipFile à la fin de la lecture si le CRC est
            # faux ; sans contrôle, les octets lus sont ceux de l'archive.
            src._expected_crc = None
            shutil.copyfileobj(src, out, 1024 * 1024)


def natural_key(name):
    """Clé de tri naturel des noms de pages, la seule du projet : ouverture et
    ajout d'une archive, lots, couvertures, enregistrement, tri de la
    mosaïque. Les nombres se comparent par leur valeur (« 2 » avant « 10 »),
    sans tenir compte de la casse ; le nom sans son extension décide d'abord,
    l'extension ne départage que deux noms identiques (« 01.jpg » avant
    « 01.png »).

    Seuls les chiffres décimaux reconnus par \\d deviennent des nombres :
    « ² » ou « ³ », que str.isdigit() accepte mais que int() refuse, restent
    du texte (sinon une page nommée « p1².jpg » faisait refuser l'archive
    entière à l'ouverture)."""
    stem, ext = os.path.splitext(name)
    parts = re.split(r'(\d+)', stem)
    # re.split avec un groupe : les morceaux de rang impair sont les nombres
    return ([int(p) if i % 2 else p.lower() for i, p in enumerate(parts)], ext.lower())


# Recherches de l'ordre de lecture d'un EPUB, en temps linéaire (tag_search :
# avec re.findall, un texte fait de débuts de balise jamais refermés bloquait
# l'ouverture, 22 s pour un EPUB de 619 octets). Résultats identiques à
# re.findall avec, dans l'ordre :
#   <(?:\w+:)?item\b[^>]*>   (entrées du manifeste)
#   <(?:\w+:)?itemref\b[^>]*\bidref\s*=\s*["\']([^"\']+)["\']   (sommaire)
#   <(?:\w+:)?(?:img|image)\b[^>]*?\b(?:src|xlink:href|href)\s*=\s*["\']([^"\']+)["\']
_EPUB_ITEMS = TagSearch("item")
_EPUB_ITEMREFS = TagSearch("itemref", r'\bidref\s*=\s*["\']([^"\']+)["\']', last=True)
_EPUB_IMAGE_TAGS = TagSearch("img|image", IMAGE_SOURCE_ATTRIBUTE)


def epub_reading_order(zf, image_names):
    """Les images `image_names` (noms de membres du ZIP `zf`) d'un EPUB, dans
    l'ordre de lecture du livre : ordre des documents de la « spine » de
    l'OPF, puis ordre d'apparition des images dans chaque document. Les
    images qu'aucun document n'affiche suivent, par nom (l'image de
    couverture déclarée dans l'OPF passe en tête). Ordre des noms seul si
    l'EPUB est incomplet ou illisible.

    Le tri par nom ne suit pas le livre : les images d'un EPUB portent des
    noms arbitraires (cover.jpg, image_12.png, img-a.jpg…).

    Analyse par expressions régulières, sans parseur XML : aucune entité
    externe d'un EPUB téléchargé n'est résolue. Membres lus par leur ZipInfo
    (le premier de chaque nom), jamais par nom."""
    by_name = sorted(image_names, key=natural_key)
    infos = {}
    for info in zf.infolist():
        infos.setdefault(info.filename, info)

    def _read(path):
        info = infos.get(path)
        if not info:
            return ""
        # Taille annoncée contrôlée avant lecture (zipfile ne rend jamais
        # plus) : un document piégé se décompresserait sinon en entier en
        # mémoire. Refusé, l'ordre des noms prend le relais.
        if info.file_size > MAX_MEMBER_SIZE:
            raise ArchiveRefusedError(info.filename)
        return read_zip_member(zf, info).decode("utf-8", errors="replace")

    def _resolve(base_dir, href):
        href = unquote(href.split("#", 1)[0].strip())
        return posixpath.normpath(posixpath.join(base_dir, href)) if href else ""

    try:
        match = re.search(r'full-path\s*=\s*["\']([^"\']+)["\']', _read("META-INF/container.xml"))
        if not match:
            return by_name
        opf_path = match.group(1)
        opf = _read(opf_path)
        opf_dir = posixpath.dirname(opf_path)
        manifest, cover = {}, None
        for item in _EPUB_ITEMS.findall(opf):
            ident = re.search(r'\bid\s*=\s*["\']([^"\']+)["\']', item)
            href = re.search(r'\bhref\s*=\s*["\']([^"\']+)["\']', item)
            if ident and href:
                manifest[ident.group(1)] = _resolve(opf_dir, href.group(1))
                if re.search(r'properties\s*=\s*["\'][^"\']*cover-image', item):
                    cover = manifest[ident.group(1)]
        images = set(image_names)
        order = []
        for idref in _EPUB_ITEMREFS.findall(opf):
            doc_path = manifest.get(idref)
            if not doc_path:
                continue
            if doc_path in images:
                found = [doc_path]
            else:
                doc_dir = posixpath.dirname(doc_path)
                found = [_resolve(doc_dir, src)
                         for src in _EPUB_IMAGE_TAGS.findall(_read(doc_path))]
            for path in found:
                if path in images and path not in order:
                    order.append(path)
    except Exception:
        return by_name
    rest = [n for n in by_name if n not in order]
    if cover in rest:
        rest.remove(cover)
        order.insert(0, cover)
    return order + rest


def epub_page_name(position, member_name):
    """Nom d'une page lue dans un EPUB : son rang dans l'ordre de lecture
    (epub_reading_order, à partir de 1) devant son nom de base. Sans ce rang,
    l'ordre de lecture serait perdu dès que les pages sont triées par nom
    (ouverture de plusieurs archives, ajout à un comic, et tout lecteur du
    CBZ enregistré)."""
    return f"{position:04d}_{posixpath.basename(member_name)}"


# Taille maximale d'un membre d'archive lu en mémoire (500 Mo, la limite déjà
# appliquée à une image ouverte seule). Source unique pour tous les lecteurs :
# archive_loader._check_member_size (ouverture, ajout, lots, import de
# métadonnées) et la Bibliothèque (library_db), testée sans Qt. La taille
# annoncée par l'archive est contrôlée avant la lecture (ZIP, RAR, TAR), la
# taille reçue pendant l'extraction pour un CB7 : un membre de quelques Ko qui
# se décompresse en plusieurs Go (« bombe de décompression »), ou un membre
# TAR « creux » de taille annoncée énorme, épuiseraient la mémoire.
MAX_MEMBER_SIZE = 500 * 1024 * 1024

# Nombre maximal de membres (fichiers et dossiers) d'une archive, appliqué par
# le lecteur commun (archive_members._check_member_count) à tous les formats.
# La liste des membres d'un 7z ou d'un TAR compressé est elle-même compressée :
# un fichier de quelques Mo peut en annoncer des millions et épuiser la
# mémoire avant toute lecture. Une BD compte quelques centaines de pages, une
# intégrale quelques milliers. Au-delà, l'archive entière est refusée, jamais
# ouverte en partie : un enregistrement ou une conversion perdrait les pages
# manquantes, puis supprimerait la source.
MAX_ARCHIVE_MEMBERS = 100_000

# Taille totale des noms des membres d'une archive, appliquée par le lecteur
# commun (archive_members._check_names_size) : octets du nom écrit dans
# l'archive pour un ZIP ou un TAR (fichiers seuls pour un TAR), deux octets
# par caractère pour un RAR ou un 7z (unités de la DLL des vignettes, qui
# applique la même limite : jamais de vignette pour une archive refusée ici).
# La liste d'un 7z ou d'un TAR compressé l'est aussi : des noms démesurés y
# tiennent en quelques Ko et occuperaient des centaines de Mo de mémoire. Une
# vraie BD en est très loin (100 000 noms de 335 caractères en moyenne).
# Même limite pour le total des en-têtes étendus d'un TAR (open_tar).
MAX_NAMES_SIZE = 32 * 1024 * 1024

# En-têtes étendus d'un TAR (nom long GNU, en-tête PAX) : taille d'un en-tête
# et nombre d'en-têtes à la suite devant un même membre (open_tar). Mêmes
# valeurs dans la DLL des vignettes (mv_limits.h).
MAX_TAR_HEADER_DATA = 16 * 1024 * 1024
MAX_TAR_HEADER_CHAIN = 64


class ArchiveRefusedError(ValueError):
    """Membre ou archive refusé par un lecteur pour une raison connue : taille
    annoncée au-delà de MAX_MEMBER_SIZE, nom que l'outil d'extraction
    prendrait pour un joker, archive 7z invalide. Hérite de ValueError, levée
    à sa place par les lecteurs d'archive_loader. Fichier refusé, pas un défaut
    du programme : jamais écrite dans le journal des erreurs
    (error_log.is_expected_error), comme la suivante. Les lecteurs l'importent
    au point où ils la lèvent : des tests les exécutent hors de leur module."""

    expected_error = True


class ArchiveListRefusedError(ArchiveRefusedError):
    """Archive valide dont la liste des membres est refusée par une limite :
    plus de MAX_ARCHIVE_MEMBERS membres, liste d'un 7z démesurée, noms trop
    longs ou en-têtes TAR démesurés (archive_members._check_member_count,
    _check_names_size, _list_7z_members, open_tar), ou livre protégé par
    DRM (mobi_book.ProtectedBookError). Le message brut dit pourquoi
    (read_errors : too_many_files, name_too_long, drm) :
    l'ouverture l'affiche avec cette raison, jamais comme une archive
    invalide ou abîmée (LoadWorker._get_namelist)."""


class MemberTooLargeError(ArchiveRefusedError):
    """Membre dont la taille dépasse MAX_MEMBER_SIZE (archive_loader._check_member_size).

    Deux textes : str() pour une fenêtre ou un journal, écrit sur le moment
    dans la langue de l'application (« 4,20 Go > 500,0 Mo ») ; raw_reason,
    en octets (« 4509715660 > 524288000 »), pour la raison gardée d'une page
    illisible, mise en forme à l'affichage par read_errors.read_error_text :
    écrite sur le moment, elle ne suivrait pas un changement de langue."""

    def __init__(self, size, limit):
        super().__init__(size, limit)
        self.size = size
        self.limit = limit

    @property
    def raw_reason(self):
        return f"{self.size} > {self.limit}"

    def __str__(self):
        from modules.qt.utils import format_file_size
        return f"{format_file_size(self.size)} > {format_file_size(self.limit)}"


class ArchiveToolError(RuntimeError):
    """Échec rapporté par 7-Zip ou UnRAR (membre abîmé, chiffré…), avec leur
    message. Hérite de RuntimeError, levée à sa place."""

    expected_error = True


# Types d'en-têtes étendus de tarfile : nom long et lien long GNU, en-tête PAX
# d'un membre, global, ou de Solaris
_TAR_EXTENSION_TYPES = (tarfile.GNUTYPE_LONGNAME, tarfile.GNUTYPE_LONGLINK,
                        tarfile.XHDTYPE, tarfile.XGLTYPE, tarfile.SOLARIS_XHDTYPE)


def _refuse_sparse_tar(*_args):
    raise ArchiveListRefusedError("sparse file in the archive: not read")


class _CheckedTarInfo(tarfile.TarInfo):
    """En-têtes d'un TAR lus par tarfile, chacun contrôlé avant que tarfile ne
    lise ses données. tarfile lit en mémoire, sans limite, la taille annoncée
    par un en-tête étendu (nom long GNU, en-tête PAX), et les garde tous :
    quelques Ko d'un TAR compressé y occupaient des centaines de Mo, avant
    même la liste des membres (detect_archive_type). Refus
    (ArchiveListRefusedError) d'un en-tête étendu de taille négative ou de
    plus de MAX_TAR_HEADER_DATA, de plus de MAX_TAR_HEADER_CHAIN en-têtes
    étendus à la suite (tarfile les garde tous jusqu'au membre qui les suit),
    et au-delà de MAX_NAMES_SIZE pour l'ensemble des en-têtes étendus de
    l'archive. Un fichier « creux » (sparse) GNU est refusé avant la lecture
    de sa carte, que tarfile lit aussi sans limite ; une BD n'en contient pas.
    Mêmes refus dans la DLL des vignettes (tar_reader.cpp).

    _proc_member est le point d'entrée que tarfile documente pour une
    sous-classe ; les méthodes de lecture des fichiers creux sont internes à
    tarfile (vérifié par tests/test_archive_reader.py après une mise à jour de
    Python)."""

    def _proc_member(self, archive):
        if self.type in _TAR_EXTENSION_TYPES:
            chain = getattr(archive, "_mv_header_chain", 0) + 1
            total = getattr(archive, "_mv_header_total", 0) + max(self.size, 0)
            if self.size < 0 or (self.size + 511) // 512 * 512 > MAX_TAR_HEADER_DATA:
                raise ArchiveListRefusedError(
                    f"name too long in the archive: header larger than {MAX_TAR_HEADER_DATA} bytes")
            if chain > MAX_TAR_HEADER_CHAIN:
                raise ArchiveListRefusedError(
                    f"name too long in the archive: more than {MAX_TAR_HEADER_CHAIN} extended headers")
            if total > MAX_NAMES_SIZE:
                raise ArchiveListRefusedError(
                    f"name too long in the archive: headers larger than {MAX_NAMES_SIZE} bytes in total")
            archive._mv_header_chain = chain
            archive._mv_header_total = total
        elif self.type == tarfile.GNUTYPE_SPARSE:
            _refuse_sparse_tar()
        else:
            archive._mv_header_chain = 0
        return super()._proc_member(archive)

    # Fichier creux décrit par un en-tête PAX (formats GNU 0.0, 0.1, 1.0)
    _proc_gnusparse_00 = _refuse_sparse_tar
    _proc_gnusparse_01 = _refuse_sparse_tar
    _proc_gnusparse_10 = _refuse_sparse_tar

    def _apply_pax_info(self, pax_headers, encoding, errors):
        if any(key.startswith("GNU.sparse.") for key in pax_headers):
            _refuse_sparse_tar()
        super()._apply_pax_info(pax_headers, encoding, errors)


def open_tar(path):
    """TAR (nu, gzip, bzip2 ou xz) ouvert en lecture, en-têtes contrôlés par
    _CheckedTarInfo. Toute ouverture d'un TAR passe par elle, détection du
    format comprise (archive_type_detector) : tarfile.open lit déjà le premier
    membre."""
    return tarfile.open(path, "r:*", tarinfo=_CheckedTarInfo)


# Extensions des fichiers traités comme des images (pages) par toute
# l'application : source unique, importée par chaque module qui en a besoin.
# Une copie locale oubliée lors de l'ajout d'un format le ferait traiter comme
# un fichier ordinaire à cet endroit seulement.
IMAGE_EXTS = ('.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp',
              '.tiff', '.tif', '.ico', '.jfif', '.pjpeg', '.pjp', '.avif')

COMIC_EXTS = ('.cbz', '.cbr', '.cb7', '.cbt', '.epub', '.mobi', '.azw', '.azw3', '.prc',
              '.djvu', '.djv')
ANNEX_EXTS = ('.nfo', '.txt', '.xml')
# BD ouvertes que « Convertir en CBZ » réécrit dans un nouveau CBZ : règle
# d'activation de la commande (menu Fichier, icône d'enregistrement) et formats
# qu'elle convertit (file_operations_qt._write_apply_new_names).
CBZ_CONVERTIBLE_EXTS = tuple(e for e in COMIC_EXTS if e != '.cbz') + ('.pdf',)
# Types acceptés à l'arrivée dans un document (PanelWidget._load_files). Tout
# autre fichier, présent dans une archive, reste affiché, mais ne se coupe pas :
# il ne pourrait pas être recollé (clipboard_qt.cut_selected).
ACCEPTED_FILE_EXTS = IMAGE_EXTS + COMIC_EXTS + ('.pdf',) + ANNEX_EXTS

# Synonymes de JPEG (JFIF, JPEG progressif) : mêmes règles d'encodage que .jpg
JPEG_EXTS = (".jpg", ".jpeg", ".jfif", ".pjpeg", ".pjp")

# Extensions acceptées pour chaque format d'image réel (Image.format de
# Pillow) ; la première est celle donnée à une page mal nommée.
_FORMAT_EXTENSIONS = {
    "JPEG": JPEG_EXTS,
    "MPO": JPEG_EXTS,            # JPEG d'appareil photo avec une image annexe
    "PNG": (".png",),
    "WEBP": (".webp",),
    "GIF": (".gif",),
    "BMP": (".bmp",),
    "DIB": (".bmp",),
    "TIFF": (".tif", ".tiff"),
    "AVIF": (".avif",),
    "ICO": (".ico",),
}


def restrict_pillow_formats():
    """Limite les formats que Pillow reconnaît à l'ouverture d'une image à ceux
    que MosaicView gère (_FORMAT_EXTENSIONS ; MPO passe par le décodeur JPEG).

    Image.open choisit le décodeur d'après le contenu, parmi plus de 40
    formats : une page nommée .jpg qui contient en réalité un EPS serait
    rendue par Ghostscript, s'il est installé (programme externe aux failles
    connues), et les décodeurs de formats rares élargissent la surface
    d'attaque des fichiers téléchargés. Une telle page devient illisible
    (cadre rouge). À appeler une fois au démarrage, avant toute ouverture
    d'image ; l'enregistrement dans les autres formats n'est pas concerné.
    Image.ID est modifiée sur place : Image.open la compare par identité."""
    from PIL import Image
    Image.init()
    Image.ID[:] = [fmt for fmt in Image.ID if fmt in _FORMAT_EXTENSIONS]


def name_for_real_format(name, pil_format):
    """`name` avec l'extension du format réel de l'image (`pil_format` :
    Image.format de Pillow), quand son extension en annonce un autre (PNG
    nommé .jpg, WebP nommé .png…) ; inchangé si l'extension correspond déjà,
    ou si le format n'est pas un format d'image géré. Une page mal nommée
    serait réenregistrée dans le format de son extension à la première
    retouche (un PNG transparent devenait un JPEG, transparence et qualité
    perdues), et les lecteurs se fient à l'extension."""
    extensions = _FORMAT_EXTENSIONS.get(pil_format)
    stem, ext = posixpath.splitext(name)
    if not extensions or ext.lower() in extensions:
        return name
    return stem + extensions[0]


def same_image_format(ext_a, ext_b):
    """True si les extensions ext_a et ext_b (avec le point) désignent le même
    format d'image (.jpg et .jpeg, .tif et .tiff…), ou sont identiques."""
    a, b = ext_a.lower(), ext_b.lower()
    if a == b:
        return True
    return any(a in exts and b in exts for exts in _FORMAT_EXTENSIONS.values())


_EPUB_RANK_PREFIX = re.compile(r"^(?:NEW-)?\d{4,}_")


def without_epub_rank(page_name):
    """Nom de base d'une page d'EPUB sans son rang de lecture
    (epub_page_name), ni le préfixe NEW- d'une archive ajoutée ; page_name
    inchangé s'il n'en porte pas."""
    return _EPUB_RANK_PREFIX.sub("", page_name, count=1)


def tar_entry_name(member_name):
    """Nom d'une page lue dans un CBT : chemin complet dans l'archive, comme
    pour CBZ/CBR/CB7, sans le préfixe "./" ou "/" que certains outils ajoutent.
    Jamais le seul nom de base : deux pages homonymes de dossiers différents
    porteraient le même nom, et la structure de l'archive serait perdue à sa
    conversion en CBZ. Sans normalisation, le CBZ produit contiendrait un faux
    sous-dossier « . » à aplatir avant tout enregistrement.

    Un nom qui n'est pas en UTF-8 (archive créée sous un Windows ou un Linux
    en latin-1) est lu par tarfile avec des caractères de substitution
    (« caf\\udce9.jpg ») : relu ici en cp1252, sinon latin-1. Tel quel, il
    ne peut être écrit ni dans un ZIP ni sur le disque : le CBT ne pouvait
    être ni converti ni enregistré en CBZ."""
    name = member_name.replace("\\", "/")
    if any("\udc80" <= c <= "\udcff" for c in name):
        try:
            name = windows_text(name.encode("utf-8", "surrogateescape"))
        except UnicodeEncodeError:
            pass  # repli : autre substitution que celle de tarfile, nom gardé tel quel
    while name.startswith(("/", "./")):
        name = name[1:] if name.startswith("/") else name[2:]
    return name


def without_control_chars(name):
    """`name` dont chaque caractère de contrôle (retour à la ligne, tabulation…)
    devient « _ », comme dans un nom écrit sur le disque
    (utils.windows_safe_component). Un tel caractère n'a rien à faire dans un
    nom de page : Windows le refuse dans un nom de fichier, et d'autres
    lecteurs de BD échoueraient à extraire la page."""
    return "".join("_" if ord(c) < 32 else c for c in name)


def contained_member_name(member_name):
    """Nom d'un membre d'archive à écrire dans un CBZ produit par conversion,
    sans rien qui le ferait sortir du dossier où un lecteur extrait l'archive :
    segments « .. » et « . », barre initiale, lettre de lecteur (« C: ») et
    chemin réseau (« //serveur ») retirés ; sous-dossiers conservés, « \\ »
    lu comme « / », caractères de contrôle remplacés (without_control_chars).
    Un nom ordinaire est rendu inchangé. "" s'il ne reste rien.

    Un nom piégé (« ../x.jpg ») venu d'une archive téléchargée ne gêne pas
    MosaicView, qui n'extrait jamais d'archive sur le disque, mais d'autres
    lecteurs de BD l'écriraient hors de leur dossier."""
    parts = [p for p in without_control_chars(member_name).replace("\\", "/").split("/")
             if p not in ("", ".", "..")]
    # « C:x.jpg » (relatif au lecteur, sans barre) comme « C:/x.jpg ». Répété
    # sur le premier segment restant : « C:C:/x » ou « /C:/D:/x » laisseraient
    # sinon un chemin absolu en tête.
    while parts and re.match(r"[A-Za-z]:", parts[0]):
        rest = parts[0][2:]
        parts[0:1] = [rest] if rest not in ("", ".", "..") else []
    return "/".join(parts)
