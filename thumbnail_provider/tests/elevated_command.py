"""Active ou désactive les vignettes comme MosaicView relancé en
administrateur, depuis une console administrateur.
Arguments : racine de MosaicView, « install » ou « uninstall », fichier de
résultat (JSON écrit par explorer_thumbnails.run_elevated_command)."""
import os, sys
root, action, result = sys.argv[1:4]
os.chdir(root)
sys.path.insert(0, root)
from modules.qt import explorer_thumbnails as t
sys.exit(t.run_elevated_command([action, result]))
