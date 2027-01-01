"""Contrôle à l'écran : ouvre les vraies fenêtres de MosaicView, dans toutes les
langues et en grande police, et signale les textes coupés, superposés ou sortis
de leur fenêtre. Hors de la suite de tests, qui n'instancie jamais Qt.

QUAND
Après avoir créé ou modifié une fenêtre, un menu, une info-bulle ou un texte
affiché.

AVANT DE LANCER (Claude)
Accord FORMEL de l'utilisateur, à chaque fois (CLAUDE.md, « Tests faits par
Claude ») : dire quel contrôle, quelles fenêtres, et que des fenêtres
s'ouvriront à l'écran ; puis attendre un oui clair. L'accord ne vaut que pour
ce qui a été décrit.

LANCEMENT, depuis la racine du projet :
    python qt_checks/drive.py <contrôle> [options]

Contrôles (checks.py) :
    fenetres    chaque fenêtre, chaque langue, police normale et grande, puis
                thème sombre
    ouverture   chaque fenêtre ouverte dans chaque langue et police : placée
                dans l'écran, centrée sur le panneau, rien de coupé
    infobulles  toutes les info-bulles de chaque fenêtre, grande police
    menus       toute la barre de menus, sous-menus compris
Options :
    --fenetres a,b    seulement ces fenêtres (noms de WINDOWS, dans checks.py)
    --langues fr,de   seulement ces langues (toutes par défaut)
    --part 1/3        une langue sur trois : lancer 1/3, 2/3 et 3/3 en même
                      temps (quatre lancements à la fois au plus)
    --ajout f.py      fichier Python qui ajoute ses propres WINDOWS et
                      SCENARIOS, pour un essai ponctuel
    --limite N        arrêt forcé au bout de N secondes (300 par défaut)

CONTRÔLER UNE AUTRE FENÊTRE
Une fenêtre appelée à durer s'ajoute à WINDOWS, dans checks.py. Un essai propre
à un seul travail (clics, lot complet, mesure) s'écrit dans un fichier du
scratchpad passé par --ajout, jamais ici. Modèles : les fonctions de checks.py,
qui reçoivent toutes le même objet `c` (classe Context, plus bas).

LIRE LES RÉSULTATS
Une ligne ECHEC par défaut, les erreurs Python et Qt captées, puis FIN. Code de
sortie 0 seulement si tout est bon. Les captures vont dans
%TEMP%\\mosaicview_qt_checks\\<contrôle>, vidé à chaque lancement : en regarder
toujours quelques-unes, un texte peut être faux ou laid sans être coupé. Les
supprimer une fois regardées.

CE QUI EST PROTÉGÉ
- Réglages, journaux et fichiers temporaires : dossier neuf, effacé à la fin
  (celui d'un lancement tué l'est au lancement suivant, après deux heures).
- Aucune BD de l'utilisateur : make_comics en fabrique de petites, de couleur
  unie. Ne jamais en copier une de sa collection.
- Corbeille interdite : tout envoi lève une erreur.
- MosaicView.main n'est pas appelé : ni registre Windows, ni instance unique,
  ni recherche de mise à jour. Un MosaicView déjà ouvert n'est pas touché.

PIÈGES
- Un contrôle est un générateur : `yield 0.2` attend 0,2 s en laissant Qt
  travailler, `yield c.wait("Classe")` attend cette fenêtre et la renvoie.
  Jamais time.sleep, qui fige Qt.
- Lire une taille juste après un changement de langue ou de police : attendre
  d'abord, la mise en page est faite au tour suivant.
- La souris et le clavier de l'utilisateur ne sont ni lus ni déplacés : clics
  par c.click ou QTest, position de la souris remplacée pour les info-bulles.
- Un titre très long raccourci par « … » dans la barre de titre est normal.
- Un échec peut venir du contrôle lui-même : regarder la capture avant de
  corriger l'application.
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PREFIX = "mosaicview_qt_base_"
STALE_AFTER = 2 * 3600      # secondes
STEP_TIMEOUT = 45           # attente maximale d'une fenêtre, en secondes
# Fenêtre dont les textes prennent plus de lignes que Qt ne l'avait prévu : sa
# demande de taille est refusée, puis AppWindowMixin lui donne la bonne
HARMLESS_QT_MESSAGE = "QWindowsWindow::setGeometry: Unable to set geometry"


def _arguments():
    parser = argparse.ArgumentParser(description="Contrôle à l'écran des fenêtres de MosaicView.")
    parser.add_argument("controle")
    parser.add_argument("--fenetres", default="")
    parser.add_argument("--langues", default="")
    parser.add_argument("--part", default="1/1")
    parser.add_argument("--ajout", default="")
    parser.add_argument("--limite", type=int, default=300)
    return parser.parse_args()


# ── Process de départ : dossier isolé, lancement, nettoyage ─────────────────

def _remove_stale_bases(temp):
    for name in os.listdir(temp):
        path = os.path.join(temp, name)
        if name.startswith(PREFIX) and time.time() - os.path.getmtime(path) > STALE_AFTER:
            shutil.rmtree(path, ignore_errors=True)


def launch(args):
    temp = tempfile.gettempdir()
    _remove_stale_bases(temp)
    shots = os.path.join(temp, "mosaicview_qt_checks",
                         f"{args.controle}_{args.part.replace('/', '-')}")
    shutil.rmtree(shots, ignore_errors=True)
    os.makedirs(shots)
    base = tempfile.mkdtemp(prefix=PREFIX)
    env = dict(os.environ, QT_CHECKS_BASE=base, QT_CHECKS_SHOTS=shots,
               PYTHONIOENCODING="utf-8", QT_LOGGING_RULES="qt.text.font.db=false")
    for name in ("APPDATA", "LOCALAPPDATA", "TEMP", "TMP"):
        env[name] = os.path.join(base, name)
        os.mkdir(env[name])
    child = subprocess.Popen([sys.executable, os.path.abspath(__file__)] + sys.argv[1:],
                             cwd=ROOT, env=env)
    try:
        code = child.wait(timeout=args.limite)
    except subprocess.TimeoutExpired:
        print(f"ECHEC arrêt forcé après {args.limite} s")
        code = 1
    finally:
        if child.poll() is None:
            # /T : avec les process qu'il a lancés (moteur PDF, 7z)
            taskkill = os.path.join(os.environ["SystemRoot"], "System32", "taskkill.exe")
            subprocess.run([taskkill, "/PID", str(child.pid), "/T", "/F"], capture_output=True)
            child.wait()
        shutil.rmtree(base, ignore_errors=True)
    if os.path.isdir(base):
        print("Dossier temporaire encore occupé, effacé à un prochain lancement :", base)
    print("Captures :", shots)
    return code


# ── Process de contrôle : la vraie application ──────────────────────────────

class Context:
    """Ce que reçoit chaque contrôle : application, panneau et aides."""

    def __init__(self, args, base, shots):
        self.args, self.base, self.shots = args, base, shots
        self.failures, self.errors, self.count = [], [], 0
        self.app = self.win = self.panel = None

    # Langues et apparence
    def languages(self):
        if self.args.langues:
            return self.args.langues.split(",")
        part, total = (int(n) for n in self.args.part.split("/"))
        codes = sorted(name[:-5] for name in os.listdir(os.path.join(ROOT, "locales"))
                       if name.endswith(".json") and name != "language_names.json")
        return codes[part - 1::total]

    def language(self, code):
        self.win._on_language_change(code)

    def font(self, offset):
        """Taille de police : 0 normale, 4 la plus grande contrôlée."""
        from modules.qt.config_manager import get_config_manager
        from modules.qt.language_signal import language_signal
        get_config_manager().set_font_size_offset(offset)
        language_signal.emit(self.win._loc.get_current_language())

    def toggle_theme(self):
        self.win._toggle_theme()

    # Fenêtres
    def find(self, class_name):
        found = [w for w in self.app.topLevelWidgets()
                 if type(w).__name__ == class_name and w.isVisible()]
        return found[-1] if found else None

    def wait(self, class_name):
        return lambda: self.find(class_name)

    def click(self, widget):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        QTest.mouseClick(widget, Qt.LeftButton)

    def shot(self, widget, name):
        self.app.processEvents()
        widget.grab().save(os.path.join(self.shots, name + ".png"))

    # Résultats
    def check(self, label, ok, detail=""):
        self.count += 1
        if not ok:
            self.failures.append(label)
            print("ECHEC", label, detail, flush=True)

    # BD fabriquées
    def make_comics(self, count=3, pages=4, size=(600, 900)):
        """Dossier neuf de petites BD de pages unies ; renvoie son chemin."""
        import io
        from PIL import Image
        folder = tempfile.mkdtemp(prefix="bd_", dir=self.base)
        for number in range(count):
            with zipfile.ZipFile(os.path.join(folder, f"Aaaa {number + 1:03}.cbz"), "w") as z:
                for page in range(pages):
                    data = io.BytesIO()
                    color = (60 * number % 256, 50 * page % 256, 140)
                    Image.new("RGB", size, color).save(data, "JPEG")
                    z.writestr(f"{page + 1:03}.jpg", data.getvalue())
        return folder


def _forbid_trash():
    def no_trash(*_args, **_kwargs):
        raise RuntimeError("Corbeille interdite pendant un contrôle")
    for module in list(sys.modules.values()):
        if getattr(module, "__name__", "").startswith("modules.") and hasattr(module, "send_to_trash"):
            module.send_to_trash = no_trash


def _end_process(code):
    """Sortie immédiate : os._exit décharge les DLL de Qt alors que ses fenêtres
    existent encore, ce qui finit en violation d'accès."""
    import ctypes
    sys.stdout.flush()
    sys.stderr.flush()
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    kernel32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    kernel32.TerminateProcess(kernel32.GetCurrentProcess(), code)


def run(args, base, shots):
    os.chdir(ROOT)
    sys.path[:0] = [ROOT, HERE]
    sys.argv = ["MosaicView.py"]

    import MosaicView
    from PySide6.QtCore import QTimer, qInstallMessageHandler
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication
    from modules.qt import utils
    import modules.qt.converted_cbz  # noqa: F401  (chargé avant _forbid_trash)
    import checks

    if not os.environ["APPDATA"].startswith(base):
        raise RuntimeError("Configuration non isolée : contrôle refusé")
    _forbid_trash()

    c = Context(args, base, shots)
    sys.excepthook = lambda *e: c.errors.append("".join(traceback.format_exception(*e)))
    qInstallMessageHandler(lambda _kind, _context, text: None if HARMLESS_QT_MESSAGE in text
                           else c.errors.append("Qt : " + text))

    c.app = app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setQuitOnLastWindowClosed(False)
    utils.install_qt_menu_replacer(app)
    app.setWindowIcon(QIcon(os.path.join(ROOT, "icons", "MosaicView.ico")))
    c.win = win = MosaicView.MainWindow()
    c.panel = win._panel
    win._app_ref = win._panel._app_ref = app
    win.setGeometry(150, 60, 1300, 900)
    win.show()
    c.language("fr")

    windows, scenarios = dict(checks.WINDOWS), dict(checks.SCENARIOS)
    if args.ajout:
        import runpy
        added = runpy.run_path(args.ajout)
        windows.update(added.get("WINDOWS", {}))
        scenarios.update(added.get("SCENARIOS", {}))
    wanted = args.fenetres.split(",") if args.fenetres else list(windows)
    unknown = [name for name in wanted if name not in windows]
    if args.controle not in scenarios or unknown:
        print("Inconnu :", unknown or args.controle)
        print("Contrôles :", ", ".join(scenarios), "\nFenêtres :", ", ".join(windows))
        _end_process(2)
    c.windows = {name: windows[name] for name in wanted}

    scenario = scenarios[args.controle](c)
    step = {"wait": None, "since": time.time()}

    def finish():
        for error in c.errors[:6]:
            print("ERREUR", error[:900])
        bad = bool(c.failures or c.errors or not c.count)
        print(f"FIN {args.controle} {args.part} : {c.count} vérifications, "
              f"{len(c.failures)} échecs, {len(c.errors)} erreurs")
        _end_process(1 if bad else 0)

    def tick():
        waited, answer = step["wait"], None
        elapsed = time.time() - step["since"]
        try:
            if callable(waited):
                answer = waited()
                if not answer:
                    if elapsed > STEP_TIMEOUT:
                        raise TimeoutError("fenêtre attendue jamais affichée")
                    return
            elif waited is not None and elapsed < waited:
                return
            step["wait"] = scenario.send(answer)
            step["since"] = time.time()
        except StopIteration:
            finish()
        except Exception:
            c.errors.append(traceback.format_exc())
            finish()

    timer = QTimer()
    timer.timeout.connect(tick)
    timer.start(20)
    app.exec()
    finish()


if __name__ == "__main__":
    arguments = _arguments()
    if "QT_CHECKS_BASE" in os.environ:
        run(arguments, os.environ["QT_CHECKS_BASE"], os.environ["QT_CHECKS_SHOTS"])
    else:
        sys.exit(launch(arguments))
