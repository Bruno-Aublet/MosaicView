"""
Convertit sjn-tengwar.json et qya-tengwar.json :
texte latin → codepoints CSUR Tengwar via Glaemscribe (Node.js).

Les valeurs non-linguistiques (acronymes CBZ/PDF, symboles, clés {param},
chiffres) sont préservées telles quelles.
"""
import json
import re
import subprocess
import os
import unicodedata

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODE_SCRIPT = os.path.join(BASE, 'glaemscribe_js', 'transcribe.js')
CHARSET = 'tengwar_freemono'

# Mots/tokens à ne pas transcrire (acronymes, symboles, etc.)
# On découpe le texte en segments : {param}, acronymes connus, et texte linguistique
PRESERVE_RE = re.compile(
    r'(\{[^}]+\}'                                      # {param}
    r'|https?://\S+'                                    # URLs
    # Module des vignettes de l'Explorateur : dossier d'installation, fichiers et chiffrement
    # cités par le mode d'emploi. Avant MosaicView et 7z, qui l'emporteraient dans l'alternative.
    r'|C:\\Program Files\\MosaicView\\Thumbnails|MosaicViewThumbnails\.dll|7z\.dll|AES-256'
    r'|Thumbs\.db|desktop\.ini|\.DS_Store|__MACOSX|\bmacOS\b|\.nfo\b|\._'  # fichiers système retirés des BD ; .nfo
    r'|MosaicView|mosaicview'                          # nom de l'appli
    r'|Log_[A-Za-z0-9_]*'                              # noms des fichiers journaux (Log_scan.txt), ou leur début seul (Log_…)
    r'|config|json'                                    # mots techniques dans noms de fichiers
    r'|CBZ|CBR|CB7|CBT|PDF|GIF|MP|DPI'                # acronymes formats/tech
    r'|cbz|cbr|cb7|cbt|pdf|gif|epub|EPUB'             # idem minuscules (+ EPUB majuscule, extension isolée)
    r'|\.azw\.res|\bMOBI\b|\bAZW3\b|\bAZW\b|\bPRC\b|\bDRM\b'  # livres MOBI/AZW3 : fichier annexe, formats, protection
    r'|\bmobi\b|\bazw3\b|\bazw\b|\bprc\b'             # idem extensions en minuscules
    r'|\bmvtags\b'                                     # fichier des tags exportés
    r'|\bdjvu-rs\b|\bDjVu\b|\bDJVU\b|\bDJV\b|\bdjvu\b|\bdjv\b'  # documents DjVu : décodeur (avant le format, qu'il contient), format, sigles, extensions
    r'|ZIP|RARlab|RAR|7Z|7z|XLSX|\bTAR\b|\bTGZ\b|\bGZ\b|\bzip\b'  # acronymes archives/fichiers (RARlab avant RAR, qui l'emporterait)
    r'|comicvine\.gamespot\.com|comicvine\.com'        # domaines ComicVine (sans schéma)
    r'|\bclipboard_'                                    # fichiers du presse-papiers (clipboard_XXXXX)
    r'|TrueType'                                       # format de police
    r'|\bAI\b'                                         # sigle IA (bornes de mot : ne pas couper ÚVAIN, ÚNAVAITË...)
    r'|7-Zip|7-zip|UnRAR|\bminiz\b'                    # noms applications 7-Zip et UnRAR, bibliothèque ZIP miniz
    r'|JPEG|jpeg|JPG|jpg|PNG|png|WEBP|webp'           # formats image courants
    r'|[Ii]con'                                         # terme technique "icône" (avant ICO|ico : "icon" ⊃ "ico")
    r'|BMP|bmp|TIFF|tiff|tif|ICO|ico'                 # formats image suite
    r'|AVIF|avif'                                      # format image AVIF
    r'|jfif|pjpeg|pjp|JFIF|PJPEG|PJP'               # variantes JPEG
    r'|Windows|DPAPI'                                  # termes techniques Windows
    r'|%APPDATA%'                                      # dossier Windows cité dans un chemin
    r'|PyMuPDF|fitz'                                   # bibliothèque PDF
    r'|Python|PySide6|Pillow|\bQt\b'                   # langage et bibliothèques (journal des erreurs)
    r'|YACReader'                                      # nom application
    r'|pIqaD|piqad|qaSpu|qolqoS'                      # termes klingon
    r'|CDisplayEx|Excel|Explorer'                      # noms d'applications
    r'|ComicVine|ComicBookInfo|ComicInfo'              # noms techniques ComicVine/ComicBookInfo/ComicInfo
    r'|Assets|Releases'                                 # sections page GitHub releases
    r'|Claude Code|mvdb'                                # produit IA, extension des bases de la bibliothèque
    r'|\bgamma\b|\bbitmap\b|\bbit\b'                    # termes techniques (correction gamma, BMP bitmap, 64-bit)
    r'|Distillat|Gemini|Flash'                          # nom application tierce, modèle IA et son suffixe (fenêtre "Publicité éhontée")
    r'|Webtoon|webtoon'                                 # mode de lecture visionneuse
    r'|GNU|LGPL|GPL'                                    # licences logicielles
    r'|extension|ext|pixels?|px|txt|xml|\bms\b'        # extensions/termes techniques
    # Unités de taille internationales après un nombre ou un paramètre ({size} B, 500 MB, 5 MB)
    r'|(?<=[}\d] )[KMGT]?B\b'
    r'|\b[KM]B\b'                                      # unités citées seules, sans nombre
    r'|\bRGBA?\b|\bCMYK\b'                             # modes de couleur
    r'|XXXXX'                                          # placeholder
    # Raccourcis clavier : touche = lettre seule ou chiffre, préservée avec
    # Ctrl+. Suivi d'un mot elfique (Ctrl+Apho), seul Ctrl+ est préservé : sa
    # première lettre resterait sinon latine et le reste serait transcrit
    r'|Ctrl\+(?:Alt\+|Shift\+)?[A-Za-z0-9](?![A-Za-z])'
    r'|Ctrl|Alt|Shift'                                 # modificateurs clavier (Ctrl seul : nom de touche keys.ctrl)
    r'|(?<![A-Za-z])X(?![A-Za-z])'                    # X isolé (X18+)
    r'|\*'                                              # astérisque (filtres fichiers)
    r'|[↷↶⇄⇅⤺⤻↻↺←→►▼☀🌙«»©×•⚠️✓…–—−≠≥≤☠°]'            # symboles UI (· exclu : géré par Glaemscribe)
    r'|️'                                         # sélecteur variation emoji
    r'|[/\-_.,;:!()\[\]{}@#%&*+=<>?|\\]'              # ponctuation ASCII
    r'|\n'                                             # sauts de ligne
    r'|\d+'                                            # chiffres
    r')'
)


# Caractère que Glaemscribe met à la place d'une lettre inconnue du mode
UNKNOWN = '☠'


def _strip_accents(word):
    return ''.join(c for c in unicodedata.normalize('NFD', word)
                   if not unicodedata.combining(c))


def _nearest_letters(word):
    """Lettres absentes d'un des modes elfiques (z en sindarin, j et yy en
    quenya) remplacées par les plus proches."""
    word = _strip_accents(word).translate(str.maketrans('jJzZ', 'yYsS'))
    return re.sub(r'([yY])[yY]', r'\1', word)


def transcribe_batch(texts, mode):
    """Transcrit une liste de textes. Un mot étranger que le mode ne sait pas
    écrire (nom de langue accentué…) est réécrit avec des lettres plus
    simples, sans ses accents puis avec les lettres les plus proches : sans
    cela, Glaemscribe mettrait une tête de mort à la place de ses lettres."""
    texts = list(texts)
    results = _run_glaemscribe(texts, mode)
    for simplify in (_strip_accents, _nearest_letters):
        failed = [i for i, r in enumerate(results) if UNKNOWN in r]
        if not failed:
            break
        words = sorted({w for i in failed for w in texts[i].split()})
        bad = {w for w, r in zip(words, _run_glaemscribe(words, mode)) if UNKNOWN in r}
        for i in failed:
            texts[i] = ''.join(simplify(p) if p in bad else p
                               for p in re.split(r'(\s+)', texts[i]))
        for i, r in zip(failed, _run_glaemscribe([texts[i] for i in failed], mode)):
            results[i] = r
    remaining = [t for t, r in zip(texts, results) if UNKNOWN in r]
    if remaining:
        print(f"Caractères inconnus de Glaemscribe ({mode}) : {ascii(remaining)}")
    return results


def _run_glaemscribe(texts, mode):
    """Appelle Node.js pour transcrire une liste de textes."""
    result = subprocess.run(
        ['node', NODE_SCRIPT, mode, CHARSET],
        input=json.dumps(texts),
        capture_output=True,
        text=True,
        encoding='utf-8',
        cwd=BASE
    )
    if result.returncode != 0:
        raise RuntimeError(f"Node.js error: {result.stderr}")
    return json.loads(result.stdout)


def split_preserve(text):
    """
    Découpe un texte en segments : (segment, is_preserved).
    Les segments préservés passent tels quels, les autres sont transcrits.
    Le guillemet droit " est retiré de la sortie Tengwar : la police
    embarquée (AlcarinTengwarVF.ttf) a un glyphe quotedbl mal calibré,
    disproportionné à l'affichage — le texte source en romanisation latine
    (sjn.json/qya.json) n'est jamais concerné, il garde ses guillemets
    normalement.
    """
    text = text.replace('"', '')
    # Un seul groupe capturant : les segments préservés sont aux positions
    # impaires. Jamais PRESERVE_RE.fullmatch(segment) : un motif qui dépend de
    # ce qui le précède ({size} Mo) ne se reconnaît plus une fois isolé.
    parts = PRESERVE_RE.split(text)
    result = []
    for index, part in enumerate(parts):
        if not part:
            continue
        if index % 2 == 1:
            result.append((part, True))
        else:
            result.append((part, False))
    return result


def convert_json(src_path, dest_path, mode):
    with open(src_path, encoding='utf-8') as f:
        data = json.load(f)

    # Collecte tous les textes à transcrire
    # On garde la structure (chemins) pour réinjecter après transcription
    texts_to_transcribe = []  # [(chemin, segment_index, texte)]

    # Toutes les clés sont transcrites, titres de fenêtres (window_title…) et
    # app_baseline compris : les barres de titre sont dessinées par Qt avec la
    # police de la langue ; ce que Windows affiche (barre des tâches, Alt+Tab)
    # est lu dans sjn.json/qya.json par _wt(). Le nom de l'appli reste en
    # latin par PRESERVE_RE.

    def collect(obj, path):
        if isinstance(obj, str):
            segments = split_preserve(obj)
            for i, (seg, preserved) in enumerate(segments):
                if not preserved and seg.strip():
                    texts_to_transcribe.append((path, i, seg))
        elif isinstance(obj, dict):
            for k, v in obj.items():
                collect(v, path + [k])
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                collect(v, path + [i])

    collect(data, [])

    # Transcrit tous les segments en une seule passe Node.js
    raw_texts = [t for _, _, t in texts_to_transcribe]
    if raw_texts:
        transcribed = transcribe_batch(raw_texts, mode)
    else:
        transcribed = []

    # Map chemin+index → texte transcrit
    trans_map = {}
    for (path, seg_idx, _), result in zip(texts_to_transcribe, transcribed):
        key = (tuple(path), seg_idx)
        trans_map[key] = result

    # Reconstruit le JSON avec les segments transcrits
    def reconstruct(obj, path):
        if isinstance(obj, str):
            segments = split_preserve(obj)
            parts = []
            for i, (seg, preserved) in enumerate(segments):
                if preserved or not seg.strip():
                    parts.append(seg)
                else:
                    key = (tuple(path), i)
                    parts.append(trans_map.get(key, seg))
            return ''.join(parts)
        elif isinstance(obj, dict):
            return {k: reconstruct(v, path + [k]) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [reconstruct(v, path + [i]) for i, v in enumerate(obj)]
        return obj

    converted = reconstruct(data, [])

    with open(dest_path, 'w', encoding='utf-8') as f:
        json.dump(converted, f, ensure_ascii=False, indent=2)

    print(f"Converti : {dest_path} ({len(raw_texts)} segments transcrits)")


# --- Conversion ---
locales = os.path.join(BASE, 'locales')

convert_json(
    os.path.join(locales, 'sjn.json'),
    os.path.join(locales, 'sjn-tengwar.json'),
    'sindarin-tengwar-general_use'
)

convert_json(
    os.path.join(locales, 'qya.json'),
    os.path.join(locales, 'qya-tengwar.json'),
    'quenya-tengwar-classical'
)
