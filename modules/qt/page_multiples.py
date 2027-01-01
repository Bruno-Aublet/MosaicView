"""
modules/qt/page_multiples.py — Nombre de pages simples que représente une image
(double page, triple…), et questions à poser quand il n'est pas certain.

Aucune dépendance Qt. Sert à la fenêtre de redimensionnement (resize_dialog_qt)
et au lot « Redimensionner les pages des BD » (batch_page_size_qt).

Une largeur ou une hauteur demandée vaut pour une page simple : une image qui en
représente n reçoit n fois cette dimension. Le multiplicateur se lit d'abord
dans la forme de l'image, comparée à celle d'une page simple de la BD (la
référence) : deux fois plus large et de même hauteur, c'est une double page ;
deux fois plus large et deux fois plus haute, une page simple scannée en plus
grand.

Seules une page simple et une double page de taille habituelle reçoivent leur
multiplicateur sans question. Pour toutes les autres, l'utilisateur est toujours
consulté : le multiplicateur détecté n'est qu'une proposition (Question.detected).

Référence elle-même plus large que haute (looks_double) : la BD est
probablement scannée en doubles pages, ce que seul l'utilisateur peut dire
(PagesCase.wide).

Fonctions et classes publiques :
  looks_double(ref), single_page(ref, doubles)
  multiple_of(size, ref, axis)
  offered_multiples(size, ref, axis, detected)
  Question, PagesCase
"""

from dataclasses import dataclass, field

WIDTH, HEIGHT = 0, 1

# Écart toléré autour d'un nombre entier de pages
_TOLERANCE = 0.25
# Référence prise pour une double page au-delà de ce rapport largeur / hauteur.
# Un peu plus de 1 : une BD au format carré ne pose pas la question.
_WIDE_RATIO = 1.1
# Multiplicateurs proposés d'office, au plus ; celui détecté s'y ajoute toujours
_MAX_LISTED = 8


def _near(value, count):
    return abs(value - count) <= _TOLERANCE


def looks_double(ref):
    """Vrai si la page de référence est nettement plus large que haute."""
    return bool(ref) and all(ref) and ref[0] > ref[1] * _WIDE_RATIO


def single_page(ref, doubles):
    """(largeur, hauteur) d'une page simple, la référence étant une double page
    si `doubles`."""
    return (ref[0] / 2, ref[1]) if doubles else tuple(ref)


def multiple_of(size, ref, axis):
    """(multiplicateur, certain) d'une image sur l'axe WIDTH ou HEIGHT, comparée
    à la page simple `ref`. certain : page simple ou double de taille
    habituelle, aucune question à poser. Multiplicateur None : ambigu."""
    along = size[axis] / ref[axis]
    across = size[1 - axis] / ref[1 - axis]
    shape = along / across      # indépendant de la définition du scan
    if _near(along, 1) and shape < 2 - _TOLERANCE:
        return 1, True
    if _near(along, 2) and _near(across, 1):
        return 2, True
    if shape >= 1:
        count = int(shape + 0.5)
        multiple = count if _near(shape, count) else None
    else:                       # pages empilées dans l'autre sens
        count = int(1 / shape + 0.5)
        multiple = 1 if _near(1 / shape, count) else None
    # De forme différente et plus petite que prévu : plusieurs pages scannées en
    # petit, ou un simple morceau de page ? Rien ne permet de le dire.
    if multiple is not None and count > 1 and along / multiple < 1 - _TOLERANCE:
        multiple = None
    return multiple, False


def offered_multiples(size, ref, axis, detected):
    """Multiplicateurs à proposer, dans l'ordre : de 1 jusqu'au rapport entre
    l'image et la page simple (2 au moins), et celui détecté."""
    top = max(2, int(size[axis] / ref[axis] + 0.5), detected or 0)
    offered = set(range(1, min(top, _MAX_LISTED) + 1))
    if detected:
        offered.add(detected)
    return sorted(offered)


@dataclass
class Question:
    """Question sur une dimension d'une page. axis : WIDTH ou HEIGHT ; current :
    dimension actuelle ; target : dimension demandée pour une page simple ;
    options : multiplicateurs proposés, 0 (« ne pas redimensionner ») s'y
    ajoutant toujours ; detected : choix coché d'avance, None s'il est ambigu."""
    axis: int
    current: int
    target: int
    options: list
    detected: int = None


@dataclass
class PagesCase:
    """Pages d'une BD (ou d'une sélection), questions qu'elles posent et réponses.

    sizes : {clé de page: (largeur, hauteur)}, sans les pages illisibles ;
    names : {clé: nom} ; ref : page la plus courante (target_size.reference_size) ;
    targets : (largeur, hauteur) demandées, None pour une dimension non saisie ;
    shrink_only : aucune page n'est jamais agrandie.

    Réponses, gardées ici pour pouvoir y revenir : doubles (la référence est une
    double page), given {(doubles, clé, axe): multiplicateur}, skip (BD laissée
    telle quelle) et seen (questions déjà affichées)."""
    sizes: dict
    names: dict
    ref: tuple
    targets: tuple
    shrink_only: bool = False
    thumbs: dict = field(default_factory=dict)
    skip: bool = False
    seen: bool = False

    def __post_init__(self):
        looks = looks_double(self.ref)
        self.wide = bool(looks and self.targets[WIDTH] and (
            not self.shrink_only
            or any(w > self.targets[WIDTH] for w, _h in self.sizes.values())))
        # Sans largeur demandée, la réponse ne changerait rien : seule la
        # hauteur compte, la même pour une page et pour une double page
        self.doubles = looks
        self.given = {}
        self._plans = {}

    def _plan(self, doubles):
        """({clé: {axe: multiplicateur certain}}, {clé: [Question]})."""
        if doubles in self._plans:
            return self._plans[doubles]
        ref = single_page(self.ref, doubles)
        fixed, questions = {}, {}
        for key, size in self.sizes.items():
            for axis, target in enumerate(self.targets):
                if not target:
                    continue
                multiple, certain = multiple_of(size, ref, axis)
                if certain:
                    fixed.setdefault(key, {})[axis] = multiple
                    continue
                question = self._question(size, ref, axis, target, multiple)
                if question is None:
                    fixed.setdefault(key, {})[axis] = 0
                    continue
                questions.setdefault(key, []).append(question)
                if question.detected is not None:
                    self.given.setdefault((doubles, key, axis), question.detected)
        self._plans[doubles] = fixed, questions
        return fixed, questions

    def _question(self, size, ref, axis, target, detected):
        """Question à poser, None s'il n'y a rien à choisir : dimension déjà
        égale à celle demandée, ou page que tous les choix agrandiraient."""
        current = size[axis]
        if current == target:
            return None
        options = offered_multiples(size, ref, axis, detected)
        if self.shrink_only:
            options = [m for m in options if target * m < current]
            if not options:
                return None
            if detected is not None and detected not in options:
                detected = 0    # déjà assez petite pour ce nombre de pages
        return Question(axis, current, target, options, detected)

    def questions(self):
        """{clé: [Question]} selon la réponse courante sur les doubles pages."""
        return self._plan(self.doubles)[1]

    def asks(self):
        """Vrai si l'utilisateur doit être consulté."""
        return self.wide or bool(self.questions())

    def pages_to_show(self):
        """Clés des pages dont une vignette peut être affichée, quelle que soit
        la réponse sur les doubles pages."""
        keys = set(self.questions())
        if self.wide:
            keys |= set(self._plan(not self.doubles)[1])
            keys.add(self.typical_page())
        return keys

    def typical_page(self):
        """Clé de la page la plus proche de la référence."""
        return min(self.sizes, key=lambda k: (abs(self.sizes[k][0] - self.ref[0])
                                              + abs(self.sizes[k][1] - self.ref[1])))

    def answer(self, key, axis):
        """Réponse courante à une question, None si elle n'en a pas."""
        return self.given.get((self.doubles, key, axis))

    def give(self, key, axis, multiple):
        self.given[(self.doubles, key, axis)] = multiple

    def complete(self):
        """Vrai si chaque question a une réponse (ou si la BD est laissée)."""
        return self.skip or all(self.answer(key, q.axis) is not None
                                for key, asked in self.questions().items() for q in asked)

    def multiples(self):
        """{clé: {axe: multiplicateur}} de toutes les pages ; 0 : ne pas
        redimensionner. À lire une fois complete()."""
        fixed, questions = self._plan(self.doubles)
        result = {key: dict(axes) for key, axes in fixed.items()}
        for key, asked in questions.items():
            for q in asked:
                result.setdefault(key, {})[q.axis] = self.answer(key, q.axis)
        return result
