"""
modules/qt/archive_type_detector.py
Détection du format réel d'une archive par magic bytes.

Formats supportés : CBZ (ZIP), EPUB (ZIP+mimetype), CBR (RAR), CB7 (7z),
MOBI (livre MOBI ou AZW3), DJVU (document DjVu), CBT (TAR)
Retourne : "CBZ", "EPUB", "CBR", "CB7", "MOBI", "DJVU", "CBT", ou None si format inconnu.
"""

import zipfile

from modules.qt.archive_names import open_tar
from modules.qt.djvu_book import is_djvu
from modules.qt.mobi_book import is_mobi


# Magic bytes des formats supportés
_MAGIC_ZIP        = b'PK\x03\x04'  # ZIP avec entrées
_MAGIC_ZIP_EMPTY  = b'PK\x05\x06'  # ZIP vide (End of Central Directory uniquement)
_MAGIC_RAR4  = b'Rar!\x1a\x07\x00'
_MAGIC_RAR5  = b'Rar!\x1a\x07\x01\x00'
_MAGIC_7Z    = b'7z\xbc\xaf\x27\x1c'
_EPUB_MIMETYPE = b'application/epub+zip'


def detect_archive_type(filepath: str) -> str | None:
    """
    Détecte le format réel d'une archive par magic bytes.
    Retourne "CBZ", "EPUB", "CBR", "CB7", "MOBI", "DJVU", "CBT", ou None.

    - CBZ  : ZIP sans fichier mimetype EPUB
    - EPUB : ZIP contenant mimetype = "application/epub+zip"
    - CBR  : RAR (v4 ou v5)
    - CB7  : 7z
    - MOBI : base Palm de type « BOOKMOBI » (octets 60 à 67) : MOBI, AZW3, AZW, PRC
    - DJVU : « AT&TFORM » puis un bloc de type « DJVU » ou « DJVM » (octets 12 à 15)
    - CBT  : TAR (nu, gzip, bzip2) — détecté en dernier recours car pas de magic bytes fiables
    """
    try:
        with open(filepath, 'rb') as f:
            head = f.read(68)
    except OSError:
        return None
    magic = head[:8]

    if magic[:4] == _MAGIC_ZIP or magic[:4] == _MAGIC_ZIP_EMPTY:
        # ZIP — distinguer CBZ et EPUB
        try:
            with zipfile.ZipFile(filepath, 'r') as zf:
                # Premier membre de ce nom, par son ZipInfo, et lecture bornée :
                # un « mimetype » piégé (quelques Ko qui se décompressent en
                # plusieurs Go) serait sinon décompressé en entier en mémoire,
                # à chaque ouverture et dans chaque lot
                info = next((i for i in zf.infolist() if i.filename == 'mimetype'), None)
                if info is not None:
                    from modules.qt.archive_names import open_zip_member
                    with open_zip_member(zf, info) as member:
                        mime = member.read(len(_EPUB_MIMETYPE) + 64).strip()
                    if mime == _EPUB_MIMETYPE:
                        return "EPUB"
        except Exception:
            pass  # repli : traité comme un CBZ, dont la lecture signalera l'erreur
        return "CBZ"

    if magic[:7] == _MAGIC_RAR4 or magic[:8] == _MAGIC_RAR5:
        return "CBR"

    if magic[:6] == _MAGIC_7Z:
        return "CB7"

    if is_mobi(head):
        return "MOBI"

    if is_djvu(head):
        return "DJVU"

    # TAR — pas de magic bytes fixes en tête : reconnu si tarfile lit son
    # premier membre (comme tarfile.is_tarfile), par open_tar, qui contrôle
    # ses en-têtes. Un premier membre refusé par ses limites fait juger le
    # fichier « pas un TAR », comme la DLL des vignettes
    try:
        with open_tar(filepath):
            return "CBT"
    except Exception:
        pass  # repli : type non reconnu (None)

    return None
