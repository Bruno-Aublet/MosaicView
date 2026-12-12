"""Recherche de balises dans un texte HTML ou XML (pages d'un EPUB, texte d'un
livre MOBI ou AZW3), en temps proportionnel à la taille du texte. Sans Qt.

Rend exactement ce que rendrait re.findall avec un motif de la forme :
    <(?:\\w+:)?NOM\\b[^>]*?ATTRIBUT   premier attribut trouvé dans la balise
    <(?:\\w+:)?NOM\\b[^>]*ATTRIBUT    dernier attribut (last=True)
    <(?:\\w+:)?NOM\\b[^>]*>           balise entière (sans ATTRIBUT)
où ATTRIBUT commence par \\b et un mot, et a un seul groupe (la valeur).

Pourquoi pas re.findall : pour chaque « < » suivi du nom, re parcourt le texte
jusqu'au « > » suivant en essayant l'attribut à chaque position. Dans un texte
fait de débuts de balise jamais refermés, chacun parcourt donc tout le reste du
texte, et la durée grandit comme le carré de la taille : un EPUB piégé de 619
octets bloquait 22 s, quelques Ko des jours. Ici, la fin de chaque balise et
les positions où l'attribut se lit ne sont cherchées qu'une fois.

Comment le résultat reste celui de re.findall (tests/test_tag_search.py le
compare au motif d'origine sur des dizaines de milliers de textes tirés au
hasard) :
- débuts de balise essayés de gauche à droite ; après une balise trouvée, la
  recherche reprend à la fin de ce qu'elle a lu (fin de l'attribut, dont la
  valeur peut contenir « > », ou « > » final), comme re.findall ;
- préfixe « mot: » essayé d'abord, puis le nom seul (ordre du « ? » de re) ;
- attribut cherché entre la fin du nom et le premier « > » qui suit : le
  premier (« *? ») ou le dernier (« * ») qui se lit en entier ;
- \\w, \\s et \\b gardent le sens de re pour le type du texte (ASCII pour des
  octets, Unicode pour du texte) : ce sont les mêmes expressions, appliquées
  à une position.

Mêmes résultats que les recherches des vignettes de l'Explorateur
(thumbnail_provider/src/epub_order.cpp, mobi_reader.cpp), qui reproduisent les
motifs d'origine.
"""
import re

# Attribut qui désigne l'image d'une balise <img> ou <image> (EPUB, livre
# MOBI ou AZW3)
IMAGE_SOURCE_ATTRIBUTE = r'\b(?:src|xlink:href|href)\s*=\s*["\']([^"\']+)["\']'


class TagSearch:
    """Recherche des balises `names` (alternative de noms, comme dans un
    motif re : « img|image ») et de la valeur de leur `attribute` (motif re à
    un groupe), ou des balises entières sans `attribute`. `prefix` : nom
    précédé d'un préfixe « mot: » facultatif ; `binary` : texte en octets."""

    def __init__(self, names, attribute=None, *, prefix=True, last=False, binary=False):
        def typed(pattern):
            return pattern.encode("ascii") if binary else pattern

        self._close = typed(">")
        self._prefix = re.compile(typed(r"\w+:")) if prefix else None
        self._name = re.compile(typed(r"(?:%s)\b" % names))
        # Débuts de balise possibles : « < » suivi du nom, avec ou sans
        # préfixe (les autres « < » du texte ne sont jamais examinés)
        self._starts = re.compile(typed(r"<(?=%s(?:%s)\b)" % (r"(?:\w+:)?" if prefix else "", names)))
        # Attribut lu à une position, sans rien consommer : deux attributs qui
        # se chevauchent restent trouvables (groupe 1 : l'attribut entier ;
        # groupe 2 : sa valeur)
        self._attribute = re.compile(typed(r"(?=(%s))" % attribute)) if attribute else None
        self._last = last

    def findall(self, text):
        """Valeurs de l'attribut (ou balises entières), dans l'ordre du
        texte : le résultat de re.findall avec le motif équivalent."""
        found = []
        size = len(text)
        find = text.find
        close = self._close
        # Aucun « > » entre lo et hi ; hi : premier « > » à partir de lo
        # (size s'il n'y en a plus)
        lo = hi = -1
        # attr : premier attribut (début, fin, valeur) qui commence à partir
        # de attr_lo, None s'il n'y en a plus jusqu'à la fin du texte
        attr_lo, attr = -1, None
        search = self._attribute.search if self._attribute else None

        def first_close(start):
            nonlocal lo, hi
            if lo <= start <= hi:
                return hi
            if start < lo:
                k = find(close, start, lo)
                if k >= 0:
                    lo, hi = start, k
                else:
                    lo = start
                return hi
            k = find(close, start)
            lo, hi = start, k if k >= 0 else size
            return hi

        def next_attribute(start):
            """Premier attribut qui commence à partir de `start`, None s'il
            n'y en a plus. Un passage du texte déjà parcouru sans attribut
            n'est jamais relu : la recherche s'arrête au plus à l'attribut
            déjà connu."""
            nonlocal attr_lo, attr
            if 0 <= attr_lo <= start and (attr is None or start <= attr[0]):
                return attr
            m = search(text, start)
            attr_lo, attr = start, (m.start(), m.end(1), m.group(2)) if m else None
            return attr

        pos = 0
        for opening in self._starts.finditer(text):
            start = opening.start()
            if start < pos:
                # Dans ce qu'a lu la balise précédente
                continue
            match = None
            for end_of_name in self._name_ends(text, start):
                end_of_tag = first_close(end_of_name)
                if search is None:
                    if end_of_tag < size:
                        match = (end_of_tag + 1, text[start:end_of_tag + 1])
                        break
                    continue
                chosen = None
                item = next_attribute(end_of_name)
                while item is not None and item[0] < end_of_tag:
                    chosen = item
                    if not self._last:
                        break
                    item = next_attribute(item[0] + 1)
                if chosen is not None:
                    match = (chosen[1], chosen[2])
                    break
            if match is None:
                pos = start + 1
            else:
                pos = match[0]
                found.append(match[1])
        return found

    def _name_ends(self, text, start):
        """Fins possibles du nom de la balise qui commence à `start`, dans
        l'ordre où re les essaie : avec le préfixe « mot: », puis sans."""
        ends = []
        if self._prefix is not None:
            prefix = self._prefix.match(text, start + 1)
            if prefix:
                name = self._name.match(text, prefix.end())
                if name:
                    ends.append(name.end())
        name = self._name.match(text, start + 1)
        if name:
            ends.append(name.end())
        return ends
