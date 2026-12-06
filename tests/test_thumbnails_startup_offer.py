"""Proposition de mise à jour des vignettes de l'Explorateur au démarrage :
`MosaicView.main()` doit appeler `explorer_thumbnails_qt.offer_update_on_startup`
avec la fenêtre principale, après la vérification des mises à jour. Sans cet
appel, des vignettes installées par une version précédente ne sont jamais
proposées à la mise à jour, sans aucun message.

Vérifié par lecture du code (AST), sans importer Qt :
- `offer_update_on_startup` existe dans `explorer_thumbnails_qt.py` ;
- `main()` l'importe de ce module et l'appelle avec `win` ;
- l'appel suit celui de `check_for_updates_on_startup(win)`.
"""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _tree(relpath):
    return ast.parse((ROOT / relpath).read_text(encoding="utf-8"))


def _main_function():
    for node in _tree("MosaicView.py").body:
        if isinstance(node, ast.FunctionDef) and node.name == "main":
            return node
    raise AssertionError("MosaicView.main() introuvable")


def _calls(func, name):
    """Appels de `name(...)` dans `func`, dans l'ordre du fichier."""
    found = [n for n in ast.walk(func)
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == name]
    return sorted(found, key=lambda n: (n.lineno, n.col_offset))


def test_offer_function_exists():
    names = {n.name for n in _tree("modules/qt/explorer_thumbnails_qt.py").body
             if isinstance(n, ast.FunctionDef)}
    assert "offer_update_on_startup" in names


def test_main_imports_offer_from_thumbnails_module():
    imports = [n for n in ast.walk(_main_function())
               if isinstance(n, ast.ImportFrom)
               and n.module == "modules.qt.explorer_thumbnails_qt"
               and any(a.name == "offer_update_on_startup" and a.asname is None for a in n.names)]
    assert imports, "main() n'importe pas offer_update_on_startup"


def test_main_calls_offer_with_main_window():
    calls = _calls(_main_function(), "offer_update_on_startup")
    assert len(calls) == 1, "main() doit appeler offer_update_on_startup une fois"
    args = calls[0].args
    assert len(args) == 1 and isinstance(args[0], ast.Name) and args[0].id == "win"


def test_offer_comes_after_update_check():
    main = _main_function()
    check = _calls(main, "check_for_updates_on_startup")
    offer = _calls(main, "offer_update_on_startup")
    assert check and offer
    assert offer[0].lineno > check[0].lineno
