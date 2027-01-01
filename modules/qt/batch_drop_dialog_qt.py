"""
batch_drop_dialog_qt.py — Fenêtre de choix du traitement par lot d'un ou
plusieurs dossiers (dépôt d'un dossier, ou menu Fichier > Batch >
« Convertir les BD en CBZ » et « Nettoyer et alléger les BD »).
Règles UI Qt : thème, langue à la volée, police courante.
"""

import html
import os

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QButtonGroup, QRadioButton, QCheckBox, QFrame, QWidget,
    QApplication, QScrollArea, QStyle, QStyleOptionButton,
)
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QPainter

from modules.qt.app_window_qt import AppWindowMixin
from modules.qt.localization import _
from modules.qt.overlay_tooltip_qt import OverlayTooltip
from modules.qt.page_tags import list_tags
from modules.qt.state import get_current_theme
from modules.qt.font_manager_qt import get_current_font as _get_current_font
from modules.qt.utils import wrap_to_width


# Traitements du groupe « Convertir les BD en CBZ », affichés dans l'ordre où
# la conversion complète les enchaîne (batch_dialogs_qt._convert_all_steps) :
# type → clé de son libellé
STEPS = (("extensions", "buttons.batch_check_extensions"),
         ("cbr", "buttons.batch_cbr_to_cbz"), ("cb7", "buttons.batch_cb7_to_cbz"),
         ("cbt", "buttons.batch_cbt_to_cbz"), ("djvu", "buttons.batch_djvu_to_cbz"),
         ("pdf", "buttons.batch_pdf_to_cbz"), ("img", "buttons.batch_img_to_cbz"),
         ("recompress", "buttons.batch_recompress"))
STEP_KINDS = tuple(kind for kind, _key in STEPS)

# Traitements du groupe « Nettoyer et alléger les BD », dans l'ordre où
# page_cleaning les applique : un tag redimensionné ou recompressé n'est plus
# reconnu
CLEAN_STEPS = (("page_tags", "dialogs.batch_page_clean.step_tags"),
               ("page_size", "dialogs.batch_page_clean.step_size"),
               ("page_weight", "dialogs.batch_page_clean.step_weight"))
CLEAN_KINDS = tuple(kind for kind, _key in CLEAN_STEPS)

# Traitements cochés de chaque groupe, retenus jusqu'à la fermeture de
# l'application (jamais enregistrés) : tout est coché au lancement
_session_checked = {"all": set(STEP_KINDS), "clean": set(CLEAN_KINDS)}


def _label(key):
    return _(key).replace("\n", " ").replace("  ", " ").strip()


def _tip_html(text):
    return ('<table style="max-width:360px;white-space:normal;"><tr><td>'
            f'{html.escape(text)}</td></tr></table>') if text else ""


class _PartialRadio(QRadioButton):
    """Bouton radio qui montre une sélection partielle, comme une case à
    cocher à trois états : choisi alors que seule une partie de ses
    traitements est cochée, son rond porte un tiret au lieu du point.
    Qt n'a pas d'état partiel pour un bouton radio : le tiret est tracé en
    blanc sur le rond bleu du bouton choisi (toggle_theme_qt.apply_app_theme)."""

    def __init__(self):
        super().__init__()
        self._partial = False

    def set_partial(self, partial):
        if partial != self._partial:
            self._partial = partial
            self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if not (self._partial and self.isChecked()):
            return
        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        rect = QRectF(self.style().subElementRect(QStyle.SE_RadioButtonIndicator, opt, self))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        dash_h = max(2.0, rect.height() * 0.16)
        dash = QRectF(rect.center().x() - rect.width() * 0.24,
                      rect.center().y() - dash_h / 2,
                      rect.width() * 0.48, dash_h)
        painter.setBrush(Qt.white)
        painter.drawRoundedRect(dash, dash_h / 2, dash_h / 2)
        painter.end()


class _StepGroup:
    """Un choix qui contient plusieurs traitements : bouton radio, flèche qui
    déplie ou replie la liste, et une case par traitement.
    Les cases ne sont actives que si le groupe est choisi : grisées, elles
    gardent leur coche, et la ligne de tête reste cliquable pour le choisir.

    steps : ((type, clé de son libellé), ...) ; session : types cochés retenus
    jusqu'à la fermeture de l'application ; on_change() : une case ou le choix a
    changé ; on_expand() : la liste vient d'être dépliée ou repliée."""

    def __init__(self, title_key, steps, session, on_change, on_expand):
        self.title_key = title_key
        self.steps = steps
        self._session = session
        self._on_change = on_change
        self._on_expand = on_expand
        self.expanded = True
        self.radio = _PartialRadio()
        # Reclic sur le groupe déjà choisi : tous ses traitements recochés.
        # L'état d'avant le clic est relevé à l'appui (pressed), clicked
        # arrivant après le changement d'état
        self._was_chosen = False
        self.radio.pressed.connect(
            lambda: setattr(self, "_was_chosen", self.radio.isChecked()))
        self.radio.clicked.connect(lambda _on: self._on_clicked())
        self.arrow = QPushButton()
        self.arrow.setFixedSize(22, 22)
        self.arrow.setFlat(True)
        self.arrow.setCursor(Qt.PointingHandCursor)
        self.arrow.clicked.connect(lambda _checked=False: self._toggle_expanded())
        self._box = QWidget()
        self._unavailable = set()   # types impossibles pour l'instant
        self.checks = {}
        for kind, _key in steps:
            check = QCheckBox()
            check.setChecked(kind in session)
            check.toggled.connect(lambda on, k=kind: self._on_step_toggled(k, on))
            self.checks[kind] = check

    def add_to(self, layout):
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        row.addWidget(self.arrow)
        row.addWidget(self.radio)
        row.addStretch()
        layout.addLayout(row)
        box = QVBoxLayout(self._box)
        # Retrait au-delà de la flèche (22 + 4) et du rond de la ligne de
        # tête : les traitements se lisent comme contenus dans ce choix
        box.setContentsMargins(54, 0, 0, 0)
        box.setSpacing(4)
        for check in self.checks.values():
            box.addWidget(check)
        layout.addWidget(self._box)

    def retranslate(self, theme, width):
        """width : place d'un libellé de la ligne de tête."""
        font = _get_current_font(10)
        self.radio.setFont(font)
        self.radio.setText(wrap_to_width(_(self.title_key), self.radio.fontMetrics(), width - 26))
        self._show_arrow()
        self.arrow.setFont(_get_current_font(9))
        self.arrow.setStyleSheet(
            f"QPushButton {{ background: transparent; color: {theme['text']}; border: none; }} "
            f"QPushButton:hover {{ background: {theme['separator']}; }}")
        for kind, key in self.steps:
            check = self.checks[kind]
            check.setFont(font)
            check.setText(wrap_to_width(_label(key), check.fontMetrics(), width - 54))

    def _show_arrow(self):
        # ► (U+25BA) et non ▶ (U+25B6) : Windows dessine ▶ comme un emoji,
        # dans une autre police que ▼
        self.arrow.setText("▼" if self.expanded else "►")

    def _toggle_expanded(self):
        """Les cases gardent leur état : replié, le groupe lance toujours les
        traitements cochés."""
        self.expanded = not self.expanded
        self._box.setVisible(self.expanded)
        self._show_arrow()
        self._on_expand()

    def checked(self):
        """Types cochés, dans l'ordre où ils s'enchaînent."""
        return tuple(kind for kind, _key in self.steps if self.checks[kind].isChecked())

    def _on_step_toggled(self, kind, on):
        """Case cochée ou décochée par l'utilisateur : retenue pour la suite de
        la session."""
        if on:
            self._session.add(kind)
        else:
            self._session.discard(kind)
        self._on_change()

    def _on_clicked(self):
        """Clic sur le groupe alors qu'il était déjà choisi : tous ses
        traitements possibles sont recochés (premier clic depuis un autre
        choix : le groupe est seulement choisi, cases inchangées)."""
        if not self._was_chosen:
            return
        for kind, check in self.checks.items():
            if self.is_available(kind):
                check.setChecked(True)

    def is_available(self, kind):
        """Traitement possible, que sa case soit active ou grisée parce qu'un
        autre choix est fait."""
        return kind not in self._unavailable

    def set_available(self, kind, available):
        """Traitement impossible pour l'instant : case grisée et décochée, sans
        oublier le choix de l'utilisateur, repris dès qu'il redevient possible."""
        if available:
            self._unavailable.discard(kind)
        else:
            self._unavailable.add(kind)
        check = self.checks[kind]
        check.blockSignals(True)
        check.setChecked(available and kind in self._session)
        check.blockSignals(False)
        self._on_change()

    def update_enabled(self):
        """Cases grisées tant que le groupe n'est pas choisi : seuls les
        traitements qui seront lancés paraissent actifs."""
        for kind, check in self.checks.items():
            check.setEnabled(self.radio.isChecked() and self.is_available(kind))

    def update_radio(self):
        """Rond du groupe en sélection partielle quand une partie seulement de
        ses traitements est cochée."""
        self.radio.set_partial(0 < len(self.checked()) < len(self.steps))

    def is_empty_choice(self):
        """Groupe choisi sans aucune case cochée."""
        return self.radio.isChecked() and not self.checked()


class BatchDropDialog(AppWindowMixin, QDialog):
    """
    Fenêtre de choix du traitement par lot des dossiers `dirs`.
    Supporte : thème courant, changement de langue à la volée, police courante.

    Quatre choix exclusifs (boutons radio) : les groupes « Convertir les BD en
    CBZ » (STEPS) et « Nettoyer et alléger les BD » (CLEAN_STEPS), l'import de
    métadonnées et la Bibliothèque. Dans un groupe (_StepGroup), une seule case
    cochée lance ce traitement seul ; plusieurs les enchaînent (conversion
    complète), ou les font en une seule réécriture (batch_clean_qt).
    Cases retenues jusqu'à la fermeture de l'application (_session_checked),
    toutes cochées au lancement ; groupes dépliés à chaque ouverture. Les cases
    d'un groupe qui n'est pas choisi sont grisées. La suppression des tags l'est
    aussi tant qu'aucun tag n'est enregistré ; si elle n'est pas cochée dans le
    groupe choisi, l'info-bulle des deux traitements suivants rappelle de
    supprimer d'abord les tags.
    La hauteur de la fenêtre suit son contenu (_fit_height) ; sur un petit écran
    ou en grande police, les choix défilent, et OK et Annuler restent visibles.

    Résultat : chosen ('all', 'clean', 'metadata', 'library', None si annulé) et,
    pour un groupe, steps (types cochés, dans l'ordre où ils s'enchaînent).
    from_menu : ouverte depuis le menu (dossier choisi, pas déposé).
    preselect : groupe choisi à l'ouverture, 'all' ou 'clean'.
    """

    _WIDTH = 480
    _MAX_DIRS = 5       # chemins affichés ; au-delà, leur nombre seulement
    _MIN_CHOICES = 120  # hauteur laissée aux choix sur un très petit écran

    def __init__(self, parent, dirs: list[str], from_menu=False, preselect="all"):
        super().__init__(parent)
        self._setup_window()
        self.set_window_title("dialogs.batch_drop.window_title")
        self._dirs  = dirs
        self._count = len(dirs)
        self._from_menu = from_menu
        self.chosen = None
        self.steps = ()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 14)
        layout.setSpacing(4)

        # Label intro
        self._lbl_intro = QLabel()
        self._lbl_intro.setTextFormat(Qt.PlainText)
        self._lbl_intro.setWordWrap(True)
        self._lbl_intro.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._lbl_intro)

        # Chemins des dossiers (liens qui les ouvrent), et nombre des autres
        # au-delà de _MAX_DIRS : la fenêtre reste plus petite que l'écran.
        # Import ici : batch_dialogs_qt est lourd et importe d'autres fenêtres
        from modules.qt.batch_dialogs_qt import _add_dir_links
        dirs_layout = QVBoxLayout()
        dirs_layout.setContentsMargins(0, 0, 0, 0)
        dirs_layout.setSpacing(2)
        _add_dir_links(dirs_layout, {
            "directories": [os.path.normpath(d) for d in dirs[:self._MAX_DIRS]]})
        self._dir_links = [dirs_layout.itemAt(i).widget()
                           for i in range(dirs_layout.count())]
        layout.addLayout(dirs_layout)
        self._lbl_more = QLabel()
        self._lbl_more.setTextFormat(Qt.PlainText)
        self._lbl_more.setWordWrap(True)
        self._lbl_more.setAlignment(Qt.AlignCenter)
        self._lbl_more.setVisible(self._count > self._MAX_DIRS)
        layout.addWidget(self._lbl_more)

        # Note récursivité, sous les dossiers : elle vaut pour tous les choix
        self._lbl_note = QLabel()
        self._lbl_note.setTextFormat(Qt.PlainText)
        self._lbl_note.setWordWrap(True)
        self._lbl_note.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._lbl_note)

        # Question, juste au-dessus des choix
        self._lbl_question = QLabel()
        self._lbl_question.setTextFormat(Qt.PlainText)
        self._lbl_question.setWordWrap(True)
        self._lbl_question.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._lbl_question)

        layout.addSpacing(8)

        # Choix exclusifs, dans une zone qui défile quand l'écran est trop petit
        self._groups = {
            "all": _StepGroup("dialogs.batch_drop.all_to_cbz", STEPS, _session_checked["all"],
                              self._update_ok, self._fit_height),
            "clean": _StepGroup("menu.batch_page_clean", CLEAN_STEPS, _session_checked["clean"],
                                self._update_ok, self._fit_height),
        }
        self._radio_metadata = QRadioButton()
        self._radio_library  = QRadioButton()
        self._choices = {**{group.radio: name for name, group in self._groups.items()},
                         self._radio_metadata: "metadata",
                         self._radio_library: "library"}
        self._btn_group = QButtonGroup(self)
        for rb in self._choices:
            self._btn_group.addButton(rb)
        self._groups[preselect].radio.setChecked(True)
        self._btn_group.buttonToggled.connect(lambda _b, _c: self._update_ok())

        self._content = QWidget()
        self._content.setObjectName("batchChoices")
        choices = QVBoxLayout(self._content)
        choices.setContentsMargins(0, 0, 0, 0)
        choices.setSpacing(4)
        self._separators = []
        for group in self._groups.values():
            group.add_to(choices)
            choices.addSpacing(4)
            separator = QFrame()
            separator.setFrameShape(QFrame.HLine)
            separator.setFrameShadow(QFrame.Sunken)
            self._separators.append(separator)
            choices.addWidget(separator)
            choices.addSpacing(4)
        for rb in (self._radio_metadata, self._radio_library):
            choices.addWidget(rb)
        self._scroll = QScrollArea()
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setFocusPolicy(Qt.NoFocus)
        self._scroll.setWidget(self._content)
        layout.addWidget(self._scroll)

        layout.addSpacing(4)

        # Séparateur
        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        sep.setFrameShadow(QFrame.Sunken)
        layout.addWidget(sep)

        layout.addSpacing(4)

        # Boutons OK / Annuler
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self._btn_ok     = QPushButton()
        self._btn_ok.setMinimumWidth(110)
        self._btn_ok.setDefault(True)
        self._btn_ok.clicked.connect(self._on_ok)
        self._btn_cancel = QPushButton()
        self._btn_cancel.setMinimumWidth(110)
        self._btn_cancel.clicked.connect(self._on_cancel)
        btn_row.addWidget(self._btn_ok)
        btn_row.addSpacing(16)
        btn_row.addWidget(self._btn_cancel)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        self.rejected.connect(self._on_cancel)
        self._overlay_tip = OverlayTooltip(self)
        for check in self._groups["clean"].checks.values():
            self._overlay_tip.track(check)
        # Import ici : la fenêtre des tags en importe beaucoup d'autres.
        # Méthode de la fenêtre : Qt la débranche à sa destruction
        from modules.qt.page_tags_qt import tags_signal
        tags_signal.changed.connect(self._update_tags_choice)
        self._connect_language()
        # Les liens des dossiers prendraient sinon le clavier à l'ouverture
        self._groups[preselect].arrow.setFocus()

    # ── Traduction / thème / police ───────────────────────────────────────────

    def _retranslate(self):
        theme = get_current_theme()
        bg    = theme["bg"]
        fg    = theme["text"]
        tb_bg = theme["toolbar_bg"]
        sep   = theme["separator"]

        self.setStyleSheet(
            f"QDialog {{ background: {bg}; color: {fg}; }}"
            f"QRadioButton {{ background: {bg}; color: {fg}; }}"
            f"QRadioButton:disabled {{ color: {theme['disabled']}; }}"
            f"QCheckBox {{ background: {bg}; color: {fg}; }}"
            f"QCheckBox:disabled {{ color: {theme['disabled']}; }}"
            f"QScrollArea {{ background: {bg}; border: none; }}"
            f"QWidget#batchChoices {{ background: {bg}; }}"
            f"QFrame[frameShape='4'] {{ color: {sep}; }}"  # HLine = 4
        )
        for separator in self._separators:
            separator.setStyleSheet(f"color: {sep};")

        font10 = _get_current_font(10)
        font11 = _get_current_font(11)
        font9  = _get_current_font(9)
        btn_style = (
            f"QPushButton {{ background: {tb_bg}; color: {fg}; "
            f"border: 1px solid #aaaaaa; padding: 4px 8px; }} "
            f"QPushButton:hover {{ background: {sep}; }} "
            f"QPushButton:disabled {{ color: {sep}; }}"
        )

        if self._from_menu:
            intro = _("dialogs.batch_drop.intro_chosen")
        elif self._count == 1:
            intro = _("dialogs.batch_drop.intro_single")
        else:
            intro = _("dialogs.batch_drop.intro_multiple").format(count=self._count)
        self._lbl_intro.setText(intro)
        self._lbl_intro.setFont(font11)
        for link in self._dir_links:
            link.setFont(font10)
        others = self._count - self._MAX_DIRS
        if others == 1:
            self._lbl_more.setText(_("dialogs.batch_drop.more_dirs_single"))
        elif others > 1:
            self._lbl_more.setText(_("dialogs.batch_drop.more_dirs_multiple").format(count=others))
        self._lbl_more.setFont(font10)
        self._lbl_question.setText(_("dialogs.batch_drop.question"))
        self._lbl_question.setFont(font11)

        # Largeur laissée au texte : marges de la fenêtre (40), rond ou case (28),
        # et ascenseur, qu'il soit affiché ou non
        radio_width = (self._WIDTH - 68
                       - self._scroll.style().pixelMetric(QStyle.PM_ScrollBarExtent))
        for group in self._groups.values():
            group.retranslate(theme, radio_width)
        for radio, key in ((self._radio_metadata, "buttons.batch_metadata"),
                           (self._radio_library, "buttons.batch_library")):
            radio.setFont(font10)
            radio.setText(wrap_to_width(_label(key), radio.fontMetrics(), radio_width))

        self._lbl_note.setText(_("dialogs.batch_drop.recursive_note"))
        self._lbl_note.setFont(font9)

        self._btn_ok.setText(_("buttons.ok"))
        self._btn_ok.setFont(font10)
        self._btn_ok.setStyleSheet(btn_style)
        self._btn_cancel.setText(_("buttons.cancel"))
        self._btn_cancel.setFont(font10)
        self._btn_cancel.setStyleSheet(btn_style)
        self._overlay_tip.apply_theme()
        self._update_tags_choice()
        # Textes et police changés : hauteur recalculée
        self._fit_height()

    def _fit_height(self):
        """Hauteur fixe de la fenêtre, celle de son contenu à la largeur
        _WIDTH : elle suit le dépliage, la langue et la taille de police. Si
        l'écran est trop petit, ce sont les choix qui défilent.
        totalHeightForWidth compte les marges de la fenêtre (barre de titre
        comprise), que setFixedSize ajoute lui-même : elles sont retirées."""
        layout = self.layout()
        margins = self.contentsMargins()
        width = self._WIDTH + margins.left() + margins.right()

        def height_with(choices):
            self._scroll.setFixedHeight(choices)
            layout.activate()
            return (layout.totalHeightForWidth(width) if layout.hasHeightForWidth()
                    else layout.totalSizeHint().height())

        self._content.layout().activate()
        wanted = self._content.layout().totalSizeHint().height()
        height = height_with(wanted)
        screen = self.screen() or QApplication.primaryScreen()
        excess = height - screen.availableGeometry().height()
        if excess > 0:
            height = height_with(max(self._MIN_CHOICES, wanted - excess))
        self.setFixedSize(self._WIDTH, height - margins.top() - margins.bottom())

    # ── Actions ───────────────────────────────────────────────────────────────

    def _update_ok(self):
        """OK grisé quand un groupe est choisi sans aucune case cochée ; cases
        actives du seul groupe choisi ; rond des groupes et info-bulles d'après
        leurs cases."""
        for group in self._groups.values():
            group.update_radio()
            group.update_enabled()
        self._btn_ok.setEnabled(
            not any(group.is_empty_choice() for group in self._groups.values()))
        self._update_tips()

    def _update_tags_choice(self):
        """Suppression des tags grisée tant qu'aucun tag n'est enregistré.
        Rejoué dès qu'un tag est ajouté ou supprimé (tags_signal)."""
        self._groups["clean"].set_available("page_tags", bool(list_tags()))

    def _update_tips(self):
        """Info-bulles du groupe « Nettoyer et alléger les BD » : pourquoi la
        suppression des tags est impossible, et le rappel de la faire d'abord
        quand le groupe est choisi sans elle."""
        group = self._groups["clean"]
        checks = group.checks
        first = (_("tooltip.batch_tags_first")
                 if group.radio.isChecked() and not checks["page_tags"].isChecked() else "")
        for kind, text in (
                ("page_tags", "" if group.is_available("page_tags")
                 else _("dialogs.page_tags.no_tags")),
                ("page_size", first), ("page_weight", first)):
            self._overlay_tip.set_tracked_html(_tip_html(text), checks[kind])
            if text:
                self._overlay_tip.force_refresh_visible(checks[kind])
            elif self._overlay_tip.is_visible_for(checks[kind]):
                self._overlay_tip.hide_tooltip()

    def _on_ok(self):
        chosen = self._choices[self._btn_group.checkedButton()]
        group = self._groups.get(chosen)
        steps = group.checked() if group is not None else ()
        if group is not None and not steps:
            return
        self.chosen, self.steps = chosen, steps
        self.accept()

    def _on_cancel(self):
        self.chosen, self.steps = None, ()
        self.accept()


# ═══════════════════════════════════════════════════════════════════════════════
# Fonction publique
# ═══════════════════════════════════════════════════════════════════════════════

def show_batch_drop_dialog(parent, dirs: list[str], callbacks: dict, from_menu=False,
                           preselect="all"):
    """
    Affiche la fenêtre de choix du traitement par lot des dossiers `dirs`.

    callbacks : 'batch_all' et 'batch_clean' (appelés avec les types cochés),
    'batch_metadata', 'batch_library' (sans argument).
    """
    dlg = BatchDropDialog(parent, dirs, from_menu=from_menu, preselect=preselect)

    def _on_done():
        if dlg.steps:
            callbacks["batch_" + dlg.chosen](dlg.steps)
        elif dlg.chosen:
            callbacks["batch_" + dlg.chosen]()

    dlg.finished.connect(lambda _: _on_done())
    dlg.show_nonmodal()
