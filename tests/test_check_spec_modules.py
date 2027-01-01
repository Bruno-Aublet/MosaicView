"""
test_check_spec_modules.py — Garde-fou : les deux fichiers de compilation
(MosaicView_ONE_DIR.spec et MosaicView_ONE_FILE.spec) citent dans leur liste
`hiddenimports` tous les modules de modules/qt/, et eux seuls.

PyInstaller trouve de lui-même un module importé normalement, mais pas un
module importé par son nom pendant l'exécution : absent de la liste, celui-là
ne manquerait que dans l'exe. Un module ajouté, renommé ou supprimé se reporte
donc dans les deux fichiers.

Fait partie de la suite pytest normale :  python -m pytest tests/
"""
import ast
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QT_DIR = os.path.join(ROOT, "modules", "qt")
PREFIX = "modules.qt."
SPECS = ("MosaicView_ONE_DIR.spec", "MosaicView_ONE_FILE.spec")


def _listed(source):
    """Modules du projet cités dans la liste `hiddenimports = [...]` (un nom
    écrit ailleurs, dans un commentaire par exemple, ne compte pas)."""
    for node in ast.parse(source).body:
        if (isinstance(node, ast.Assign) and isinstance(node.value, ast.List)
                and any(getattr(t, "id", None) == "hiddenimports" for t in node.targets)):
            return {e.value for e in node.value.elts
                    if isinstance(e, ast.Constant) and e.value.startswith(PREFIX)}
    raise AssertionError("liste hiddenimports introuvable")


def _existing():
    return {PREFIX + name[:-3] for name in os.listdir(QT_DIR)
            if name.endswith(".py") and name != "__init__.py"}


def test_a_name_outside_the_list_does_not_count():
    """Le scan doit voir un oubli : sinon le test ci-dessous passerait sans
    rien vérifier."""
    source = ("# modules.qt.aaaa\n"
              "datas = ['modules.qt.bbbb']\n"
              "hiddenimports = ['PIL', 'modules.qt', 'modules.qt.cccc']\n")
    assert _listed(source) == {"modules.qt.cccc"}


@pytest.mark.parametrize("spec", SPECS)
def test_spec_lists_every_module(spec):
    with open(os.path.join(ROOT, spec), encoding="utf-8") as f:
        listed = _listed(f.read())
    existing = _existing()
    missing, stale = sorted(existing - listed), sorted(listed - existing)
    assert not missing, f"{spec} : modules à ajouter à hiddenimports : {missing}"
    assert not stale, f"{spec} : modules qui n'existent plus, à retirer : {stale}"
