"""
modules/qt/resize_dialog_qt.py — Redimensionnement d'images.

Deux fenêtres :
  - ResizeDialog      : fenêtre principale (dimensions custom + pourcentages prédéfinis)
  - OutlierDialog     : fenêtre secondaire pour les pages aux dimensions aberrantes
"""

import io
import os
import threading
from collections import Counter

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QRadioButton, QButtonGroup, QCheckBox, QLineEdit,
    QScrollArea, QWidget, QFrame,
)
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QPixmap, QImage, QIcon, QCursor, QIntValidator

from modules.qt.app_window_qt import AppWindowMixin, QuestionWindowMixin
from modules.qt.localization import _
from modules.qt.state import get_current_theme
from modules.qt import state as _state_module
from modules.qt.font_loader import resource_path
from modules.qt.font_manager_qt import get_current_font as _get_current_font
from modules.qt.canvas_overlay_qt import show_canvas_text as _show_canvas_text, hide_canvas_text as _hide_canvas_text
from modules.qt.entries import (
    free_image_memory,
    open_page_image,
    page_size,
    save_image_to_bytes,
)
from modules.qt.image_ops import has_several_frames, resize_keeping_mode, transform_animated_entry
from modules.qt.mosaic_canvas import build_qimage_for_entry
from modules.qt.dialogs_qt import MsgDialog
from modules.qt.undo_redo import entry_key
from modules.qt.utils import format_file_size


def _size_text(size_mb):
    """Poids donné en Mo, écrit avec l'unité la plus adaptée et le séparateur
    décimal de la langue (format_file_size ; le texte traduit
    dialogs.reduce_size.*_size ne contient pas d'unité)."""
    return format_file_size(round(size_mb * 1024 * 1024))


# ─────────────────────────────────────────────────────────────────────────────
# Texte de progression sur le canvas (même pattern que conversion_dialogs_qt.py)
# ─────────────────────────────────────────────────────────────────────────────

def _show_resizing_text(canvas, percent: int, item_holder: list):
    _show_canvas_text(canvas, _("labels.resizing", percent=percent), item_holder)


def _hide_resizing_text(canvas, item_holder: list):
    _hide_canvas_text(canvas, item_holder)


# ─────────────────────────────────────────────────────────────────────────────
# Algorithme de clustering (logique pure, port direct depuis resize_dialog.py)
# ─────────────────────────────────────────────────────────────────────────────

def cluster_and_find_reference(dimensions, tolerance=0.10):
    """
    Regroupe les dimensions similaires (±tolérance%) et retourne :
    - La dimension de référence (moyenne du cluster principal)
    - Un mapping dimension→multiplicateur entier
    - La liste des outliers (dimensions aberrantes)

    Une dimension est aberrante si elle n'est proche ni d'une page simple (de
    0,75 à 1,25 fois la référence) ni d'une page double (de 1,75 à 2,25 fois) :
    arrondie en silence, une page 1,49 fois plus large serait traitée en simple
    et une page 1,51 fois plus large en double, avec des tailles très différentes
    et, largeur et hauteur dissociées, une déformation au-delà de celle demandée.
    L'utilisateur choisit alors dans OutlierDialog.
    """
    if not dimensions:
        return 0, {}, set()

    dim_counts = Counter(dimensions)
    sorted_dims = sorted(set(dimensions))
    clusters = []
    for dim in sorted_dims:
        added = False
        for cluster in clusters:
            cluster_avg = sum(cluster) / len(cluster)
            if abs(dim - cluster_avg) / cluster_avg <= tolerance:
                cluster.append(dim)
                added = True
                break
        if not added:
            clusters.append([dim])

    def cluster_total_count(cluster):
        return sum(dim_counts[d] for d in cluster)

    main_cluster = max(clusters, key=cluster_total_count)
    reference = sum(main_cluster) / len(main_cluster)

    outliers = set()
    for cluster in clusters:
        cluster_avg = sum(cluster) / len(cluster)
        ratio = cluster_avg / reference
        if cluster is not main_cluster and (ratio < 0.75 or 1.25 < ratio < 1.75 or ratio > 2.25):
            outliers.update(cluster)

    dim_to_multiplier = {}
    for cluster in clusters:
        cluster_avg = sum(cluster) / len(cluster)
        raw_ratio = cluster_avg / reference
        multiplier = round(raw_ratio)
        for dim in cluster:
            if dim not in outliers:
                dim_to_multiplier[dim] = multiplier

    return reference, dim_to_multiplier, outliers


# ─────────────────────────────────────────────────────────────────────────────
# Dialogue outliers
# ─────────────────────────────────────────────────────────────────────────────

class OutlierDialog(QuestionWindowMixin, QDialog):
    """Dialogue secondaire pour traiter les pages aux dimensions aberrantes."""

    result_signal = Signal(object)   # dict = choix utilisateur, None = annulé

    def __init__(self, parent, outlier_pages, target_width, target_height,
                 reference_width, reference_height, use_custom_dimensions):
        super().__init__(parent)
        self._setup_window(close_answer=None)
        self.set_window_title("dialogs.outliers.title")
        self.setWindowFlags(Qt.Window)

        ico_path = resource_path("icons/MosaicView.ico")
        if os.path.exists(ico_path):
            self.setWindowIcon(QIcon(ico_path))

        self._outlier_pages       = outlier_pages
        self._target_width        = target_width
        self._target_height       = target_height
        self._reference_width     = reference_width
        self._reference_height    = reference_height
        self._use_custom_dim      = use_custom_dimensions

        h = min(500, 150 + len(outlier_pages) * 120)
        self.resize(600, h)

        # ── Layout principal ──────────────────────────────────────────────────
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(12, 10, 12, 10)
        main_layout.setSpacing(6)

        self._msg_lbl = QLabel()
        self._msg_lbl.setWordWrap(True)
        self._msg_lbl.setAlignment(Qt.AlignLeft)
        main_layout.addWidget(self._msg_lbl)

        # Zone scrollable
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        self._scroll_content = QWidget()
        self._scroll_layout  = QVBoxLayout(self._scroll_content)
        self._scroll_layout.setContentsMargins(0, 0, 0, 0)
        self._scroll_layout.setSpacing(6)
        scroll.setWidget(self._scroll_content)
        main_layout.addWidget(scroll, stretch=1)

        # Boutons
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self._btn_continue = QPushButton()
        self._btn_continue.setFixedWidth(120)
        self._btn_continue.setEnabled(False)
        self._btn_continue.setDefault(True)
        self._btn_continue.clicked.connect(self._on_continue)
        btn_row.addWidget(self._btn_continue)
        self._btn_cancel = QPushButton()
        self._btn_cancel.setFixedWidth(120)
        self._btn_cancel.clicked.connect(self._on_cancel)
        btn_row.addWidget(self._btn_cancel)
        btn_row.addStretch()
        main_layout.addLayout(btn_row)

        # Construit les widgets pour chaque page outlier
        # _choice_groups[entry_key(page)] = {'width': QButtonGroup, 'height': QButtonGroup}.
        # Jamais par nom : deux pages de même nom auraient une seule réponse.
        self._choice_groups: dict[int, dict] = {}
        self._build_page_widgets()

        self._connect_language()

    # ── Construction des widgets pages ────────────────────────────────────────

    def _build_page_widgets(self):
        from PIL import Image

        # Liste de fonctions () -> None qui ré-appliquent le texte traduit des
        # widgets dynamiques (labels/radios par page). Rejouées dans _retranslate()
        # pour que ces textes suivent le changement de langue à la volée.
        self._retranslators = []

        for page_info in self._outlier_pages:
            entry               = page_info["entry"]
            has_width_outlier   = page_info["has_width_outlier"]
            has_height_outlier  = page_info["has_height_outlier"]

            try:
                img_w, img_h = page_size(entry["bytes"])
            except Exception:
                continue

            # Cadre par page
            frame = QFrame()
            frame.setFrameShape(QFrame.StyledPanel)
            frame.setLineWidth(1)
            frame_layout = QHBoxLayout(frame)
            frame_layout.setContentsMargins(8, 6, 8, 6)
            frame_layout.setSpacing(8)

            # Colonne gauche : texte + radio buttons
            left_w = QWidget()
            left_layout = QVBoxLayout(left_w)
            left_layout.setContentsMargins(0, 0, 0, 0)
            left_layout.setSpacing(2)

            # Nom de membre d'archive : texte brut, jamais interprété en HTML
            # (une balise <img> ferait contacter un serveur à l'affichage)
            name_lbl = QLabel()
            name_lbl.setTextFormat(Qt.PlainText)
            name_lbl.setText(f"• {entry['orig_name']}")
            name_font = _get_current_font(10)
            name_font.setBold(True)
            name_lbl.setFont(name_font)
            name_lbl.setWordWrap(True)
            left_layout.addWidget(name_lbl)

            page_key = entry_key(entry)
            self._choice_groups[page_key] = {}

            # Largeur outlier
            if has_width_outlier:
                info_lbl = QLabel()
                left_layout.addWidget(info_lbl)
                def _tr_info_w(lbl=info_lbl, w=img_w):
                    lbl.setText(f"    {_('dialogs.outliers.width')}: {w}px ({_('dialogs.outliers.unusual')})")
                    lbl.setFont(_get_current_font(9))
                self._retranslators.append(_tr_info_w)
                _tr_info_w()

                grp = QButtonGroup(self)
                self._choice_groups[page_key]["width"] = grp

                ratio = img_w / self._reference_width if self._reference_width else 1
                possible_mults = [1, 2]
                if ratio > 2.5: possible_mults.append(4)
                if ratio > 5:   possible_mults.append(8)

                for mult in possible_mults:
                    final_size = self._target_width * mult
                    rb = QRadioButton(f"×{mult} ({img_w} → {final_size}px)")
                    rb.setFont(_get_current_font(9))
                    rb.setProperty("mult_value", mult)
                    rb.toggled.connect(self._check_all_selected)
                    grp.addButton(rb)
                    left_layout.addWidget(rb)

                rb_skip = QRadioButton()
                rb_skip.setProperty("mult_value", 0)
                rb_skip.toggled.connect(self._check_all_selected)
                grp.addButton(rb_skip)
                left_layout.addWidget(rb_skip)
                def _tr_skip_w(rb=rb_skip, w=img_w):
                    rb.setText(f"{_('dialogs.outliers.skip')} ({_('dialogs.outliers.keep')} {w}px)")
                    rb.setFont(_get_current_font(9))
                self._retranslators.append(_tr_skip_w)
                _tr_skip_w()

            # Hauteur outlier
            if has_height_outlier:
                info_lbl = QLabel()
                left_layout.addWidget(info_lbl)
                def _tr_info_h(lbl=info_lbl, h=img_h):
                    lbl.setText(f"    {_('dialogs.outliers.height')}: {h}px ({_('dialogs.outliers.unusual')})")
                    lbl.setFont(_get_current_font(9))
                self._retranslators.append(_tr_info_h)
                _tr_info_h()

                grp = QButtonGroup(self)
                self._choice_groups[page_key]["height"] = grp

                ratio = img_h / self._reference_height if self._reference_height else 1
                possible_mults = [1, 2]
                if ratio > 2.5: possible_mults.append(4)
                if ratio > 5:   possible_mults.append(8)

                for mult in possible_mults:
                    final_size = self._target_height * mult
                    rb = QRadioButton(f"×{mult} ({img_h} → {final_size}px)")
                    rb.setFont(_get_current_font(9))
                    rb.setProperty("mult_value", mult)
                    rb.toggled.connect(self._check_all_selected)
                    grp.addButton(rb)
                    left_layout.addWidget(rb)

                rb_skip = QRadioButton()
                rb_skip.setProperty("mult_value", 0)
                rb_skip.toggled.connect(self._check_all_selected)
                grp.addButton(rb_skip)
                left_layout.addWidget(rb_skip)
                def _tr_skip_h(rb=rb_skip, h=img_h):
                    rb.setText(f"{_('dialogs.outliers.skip')} ({_('dialogs.outliers.keep')} {h}px)")
                    rb.setFont(_get_current_font(9))
                self._retranslators.append(_tr_skip_h)
                _tr_skip_h()

            left_layout.addStretch()
            frame_layout.addWidget(left_w, stretch=1)

            # Vignette droite
            try:
                from PIL import Image as _PILImage
                if entry.get("large_thumb_pil") is not None:
                    thumb = entry["large_thumb_pil"].copy()
                else:
                    thumb = open_page_image(entry["bytes"])
                thumb.thumbnail((150, 150), _PILImage.Resampling.LANCZOS)
                buf = io.BytesIO()
                thumb.save(buf, format="PNG")
                buf.seek(0)
                qpix = QPixmap.fromImage(QImage.fromData(buf.read()))
                thumb_lbl = QLabel()
                thumb_lbl.setPixmap(qpix)
                thumb_lbl.setAlignment(Qt.AlignCenter)
                thumb_lbl.setFixedWidth(160)
                frame_layout.addWidget(thumb_lbl, stretch=0)
            except Exception:
                pass  # repli : page présentée sans vignette

            self._scroll_layout.addWidget(frame)

        self._scroll_layout.addStretch()

    # ── Vérification que tout est sélectionné ─────────────────────────────────

    def _check_all_selected(self):
        all_ok = True
        for dims in self._choice_groups.values():
            for grp in dims.values():
                if grp.checkedButton() is None:
                    all_ok = False
                    break
            if not all_ok:
                break
        self._btn_continue.setEnabled(all_ok)

    # ── Retranslate ───────────────────────────────────────────────────────────

    def _retranslate(self):
        theme = get_current_theme()
        self.setStyleSheet(
            f"QDialog {{ background: {theme['bg']}; color: {theme['text']}; }}"
            f"QFrame  {{ background: {theme['toolbar_bg']}; color: {theme['text']}; }}"
        )
        self._msg_lbl.setText(_("dialogs.outliers.message"))
        self._msg_lbl.setFont(_get_current_font(12))
        self._msg_lbl.setStyleSheet(f"color: {theme['text']};")

        btn_style = (
            f"QPushButton {{ background: {theme['toolbar_bg']}; color: {theme['text']}; "
            f"border: 1px solid #aaaaaa; padding: 4px 8px; }} "
            f"QPushButton:hover {{ background: {theme['separator']}; }} "
            f"QPushButton:disabled {{ color: {theme.get('disabled', '#aaaaaa')}; }}"
        )
        self._btn_continue.setText(_("buttons.continue"))
        self._btn_continue.setFont(_get_current_font(10))
        self._btn_continue.setStyleSheet(btn_style)
        self._btn_cancel.setText(_("buttons.cancel"))
        self._btn_cancel.setFont(_get_current_font(10))
        self._btn_cancel.setStyleSheet(btn_style)

        # Retraduit les labels/radios dynamiques par page (suivent la langue)
        for _tr in getattr(self, "_retranslators", []):
            _tr()

    # ── Actions ───────────────────────────────────────────────────────────────

    def _on_continue(self):
        choices = {}
        for page_key, dims in self._choice_groups.items():
            choices[page_key] = {}
            w_grp = dims.get("width")
            h_grp = dims.get("height")
            if w_grp and w_grp.checkedButton():
                choices[page_key]["width_mult"] = w_grp.checkedButton().property("mult_value")
            else:
                choices[page_key]["width_mult"] = None
            if h_grp and h_grp.checkedButton():
                choices[page_key]["height_mult"] = h_grp.checkedButton().property("mult_value")
            else:
                choices[page_key]["height_mult"] = None
        self._answer(choices)

    def _on_cancel(self):
        self._answer(None)


# ─────────────────────────────────────────────────────────────────────────────
# Dialogue principal de redimensionnement
# ─────────────────────────────────────────────────────────────────────────────

# État global mémorisé entre ouvertures
_multi_page_checkbox_state = True


def _outlier_pages_to_ask(entries, width_outliers, height_outliers, target_width, target_height):
    """Pages à présenter dans OutlierDialog : celles dont une dimension est à la
    fois aberrante et saisie. Une dimension non saisie suit les proportions ou
    garde sa valeur, et une dimension normale reçoit son multiplicateur
    automatique : il n'y a rien à demander pour elles. Une dimension aberrante
    qui vaut déjà la cible (page redimensionnée seule auparavant) n'est pas
    demandée non plus : elle est gardée telle quelle (_outlier_dims_at_target)."""
    pages = []
    for entry in entries:
        if not entry.get("bytes"):
            continue
        try:
            page_w, page_h = page_size(entry["bytes"])
        except Exception:
            pass  # repli : page aux dimensions illisibles, signalée ensuite par le worker
        else:
            has_width = (bool(target_width) and page_w in width_outliers
                         and page_w != target_width)
            has_height = (bool(target_height) and page_h in height_outliers
                          and page_h != target_height)
            if has_width or has_height:
                pages.append({"entry": entry,
                              "has_width_outlier": has_width,
                              "has_height_outlier": has_height})
    return pages


def _outlier_dims_at_target(entries, width_outliers, height_outliers, target_width, target_height):
    """Choix « ne pas redimensionner » (0, comme dans OutlierDialog) pour chaque
    dimension aberrante qui vaut déjà la cible : sans lui, le worker lui
    donnerait le multiplicateur 1, et la page serait réencodée à sa propre
    taille (perte de qualité d'un JPEG). {entry_key: {"width_mult": 0, …}}."""
    choices = {}
    for entry in entries:
        if not entry.get("bytes"):
            continue
        try:
            page_w, page_h = page_size(entry["bytes"])
        except Exception:
            pass  # repli : page aux dimensions illisibles, signalée ensuite par le worker
        else:
            choice = {}
            if target_width and page_w in width_outliers and page_w == target_width:
                choice["width_mult"] = 0
            if target_height and page_h in height_outliers and page_h == target_height:
                choice["height_mult"] = 0
            if choice:
                choices[entry_key(entry)] = choice
    return choices


def _merged_outlier_choices(at_target, answers):
    """Réponses d'OutlierDialog complétées par les dimensions déjà à la cible ;
    une dimension non demandée vaut None dans les réponses et ne remplace rien."""
    merged = {key: dict(choice) for key, choice in at_target.items()}
    for key, choice in answers.items():
        target = merged.setdefault(key, {})
        for dim, mult in choice.items():
            if mult is not None:
                target[dim] = mult
    return merged


def _page_current_size(entry):
    """(largeur, hauteur) actuelles d'une page, None si elles sont illisibles
    (le worker signalera alors cette page)."""
    try:
        return tuple(page_size(entry["bytes"]))
    except Exception:
        return None


def _selection_summary(entries):
    """(poids total en Mo, toutes de même taille, largeur, hauteur) des pages,
    largeur et hauteur à 0 si leurs tailles diffèrent. Une page aux dimensions
    illisibles reste hors de la comparaison."""
    total_mb = 0.0
    sizes = set()
    for entry in entries:
        if entry.get("bytes"):
            total_mb += len(entry["bytes"]) / (1024 * 1024)
            size = _page_current_size(entry)
            if size is not None:
                sizes.add(size)
    if len(sizes) == 1:
        width, height = next(iter(sizes))
        return total_mb, True, width, height
    return total_mb, False, 0, 0


def _pages_changed_since(entries, width, height):
    """Une page ne mesure plus width × height : la largeur et la hauteur
    calculées d'après ses anciennes proportions la déformeraient."""
    for entry in entries:
        size = _page_current_size(entry) if entry.get("bytes") else None
        if size is not None and size != (width, height):
            return True
    return False


class ResizeDialog(AppWindowMixin, QDialog):
    """
    Fenêtre principale de redimensionnement d'images.
    Reproduit rigoureusement reduce_selected_images_size() de resize_dialog.py.
    """

    def __init__(self, parent, selected_entries, callbacks):
        super().__init__(parent)
        self._setup_window()
        self.set_window_title("dialogs.reduce_size.window_title")
        global _multi_page_checkbox_state

        from modules.qt.overlay_tooltip_qt import OverlayTooltip
        self._overlay_tip = OverlayTooltip(self)

        self._selected_entries = selected_entries
        self._callbacks        = callbacks
        self._state            = callbacks.get('state') or _state_module.state
        # Pages sélectionnées, par jeton d'historique : une page supprimée
        # puis rétablie par Annuler est un nouvel objet portant le même jeton
        self._page_keys        = [entry_key(e) for e in selected_entries]
        self._updating         = False
        self._multi_page_state = _multi_page_checkbox_state

        self.setWindowFlags(Qt.Window)
        self.resize(700, 560)

        ico_path = resource_path("icons/MosaicView.ico")
        if os.path.exists(ico_path):
            self.setWindowIcon(QIcon(ico_path))

        # ── Pré-calculs ───────────────────────────────────────────────────────
        self._total_size_mb, self._same_dim, self._cur_w, self._cur_h = (
            _selection_summary(selected_entries))
        self._aspect = self._cur_w / self._cur_h if self._same_dim else 1.0

        self._nb_files = len(selected_entries)

        # ── Construction de l'UI ──────────────────────────────────────────────
        self._build_ui()
        # Textes posés par _retranslate, qui suit la langue
        self._overlay_tip.track(self._free_ratio_cb)
        if self._multi_page_cb is not None:
            self._overlay_tip.track(self._multi_page_cb)
        self._connect_language()

        # Fenêtre non modale : les pages peuvent changer tant qu'elle est ouverte
        state = self._state
        listener = self._refresh_from_pages
        state.add_document_listener(listener)
        self.finished.connect(lambda *_args: state.remove_document_listener(listener))
        self.destroyed.connect(lambda *_args: state.remove_document_listener(listener))

    def _current_selection(self):
        """Pages de la sélection d'origine encore dans le document, à l'instant
        présent : une page supprimée ou déplacée vers l'autre panneau en sort,
        une page rétablie par Annuler y revient."""
        by_key = {entry_key(e): e for e in self._state.images_data}
        return [by_key[key] for key in self._page_keys if key in by_key]

    def _refresh_from_pages(self):
        """Une page sélectionnée a changé (rotation, recadrage, Annuler,
        suppression…) : nombre de pages, poids, dimensions, proportions et
        estimations suivent. Si leur taille a changé, les champs reprennent la
        nouvelle taille, une valeur saisie ne valant plus ; un pourcentage
        coché reste valable."""
        self._selected_entries = self._current_selection()
        nb_files = len(self._selected_entries)
        total_mb, same_dim, cur_w, cur_h = _selection_summary(self._selected_entries)
        dims_changed = (same_dim, cur_w, cur_h) != (self._same_dim, self._cur_w, self._cur_h)
        if (not dims_changed and total_mb == self._total_size_mb
                and nb_files == self._nb_files):
            return
        self._nb_files = nb_files
        self._total_size_mb, self._same_dim = total_mb, same_dim
        self._cur_w, self._cur_h = cur_w, cur_h
        self._aspect = cur_w / cur_h if same_dim else 1.0
        self._update_pct_estimates()
        if self._multi_page_cb is not None:
            self._multi_page_cb.setVisible(nb_files > 1)

        checked = self._pct_group.checkedButton()
        if dims_changed and checked is None:
            self._rb_zero.setChecked(True)
            checked = self._rb_zero
        if checked is not None:
            self._on_pct_selected(checked)
        else:
            self._update_custom_estimate()

        self._custom_estimated_lbl.setVisible(same_dim)
        self._update_diff_dim_visibility()
        self._update_ok_state()
        self._retranslate()

    def _update_pct_estimates(self):
        for rb in self._reduc_rbs:
            factor = (100 - rb.property("pct_value")) / 100
            rb.setProperty("pct_est", self._total_size_mb * (factor ** 2))
        for rb in self._enlarg_rbs:
            factor = (100 + rb.property("pct_value")) / 100
            rb.setProperty("pct_est", self._total_size_mb * (factor ** 2))

    @staticmethod
    def _tip_html(key):
        import html as _html
        text = _(key)
        escaped = _html.escape(text).replace("\n", "<br>")
        return (
            f'<table style="max-width:360px;white-space:normal;">'
            f'<tr><td>{escaped}</td></tr>'
            f'</table>'
        )

    # ── Construction UI ───────────────────────────────────────────────────────

    def _build_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(20, 15, 20, 15)
        main_layout.setSpacing(8)

        # Titre
        self._title_lbl = QLabel()
        self._title_lbl.setTextFormat(Qt.PlainText)
        self._title_lbl.setAlignment(Qt.AlignCenter)
        main_layout.addWidget(self._title_lbl)

        # Infos actuelles
        self._info_lbl = QLabel()
        self._info_lbl.setTextFormat(Qt.PlainText)
        self._info_lbl.setAlignment(Qt.AlignCenter)
        self._info_lbl.setWordWrap(True)
        main_layout.addWidget(self._info_lbl)

        # ── Section dimensions personnalisées ─────────────────────────────────
        self._custom_title_lbl = QLabel()
        self._custom_title_lbl.setAlignment(Qt.AlignCenter)
        main_layout.addWidget(self._custom_title_lbl)

        self._page_width_info_lbl = QLabel()
        self._page_width_info_lbl.setAlignment(Qt.AlignCenter)
        self._page_width_info_lbl.setWordWrap(True)
        main_layout.addWidget(self._page_width_info_lbl)

        # Warning dimensions différentes (caché par défaut, ne prend pas d'espace)
        self._diff_dim_lbl = QLabel()
        self._diff_dim_lbl.setAlignment(Qt.AlignCenter)
        self._diff_dim_lbl.setWordWrap(True)
        self._diff_dim_lbl.setStyleSheet("color: red;")
        self._diff_dim_lbl.setVisible(False)
        from PySide6.QtWidgets import QSizePolicy
        sp = self._diff_dim_lbl.sizePolicy()
        sp.setRetainSizeWhenHidden(False)
        self._diff_dim_lbl.setSizePolicy(sp)
        main_layout.addWidget(self._diff_dim_lbl)

        main_layout.addSpacing(16)

        # Ligne largeur / hauteur — deux groupes collés, centrés via stretch
        dim_row = QHBoxLayout()
        dim_row.setSpacing(0)
        dim_row.setContentsMargins(0, 0, 0, 0)
        dim_row.addStretch()

        # Groupe Largeur
        self._width_lbl = QLabel()
        self._width_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self._width_lbl.setFixedWidth(80)
        dim_row.addWidget(self._width_lbl)
        dim_row.addSpacing(4)

        self._width_edit = QLineEdit()
        self._width_edit.setFixedWidth(80)
        self._width_edit.setValidator(QIntValidator(1, 99999, self))
        self._width_edit.setText(str(self._cur_w) if self._same_dim else "")
        from modules.qt.utils import setup_lineedit_context_menu
        setup_lineedit_context_menu(self._width_edit)
        dim_row.addWidget(self._width_edit)
        dim_row.addSpacing(3)

        self._width_px_lbl = QLabel("px")
        dim_row.addWidget(self._width_px_lbl)

        # Séparateur minimal entre les deux groupes
        dim_row.addSpacing(12)

        # Groupe Hauteur
        self._height_lbl = QLabel()
        self._height_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self._height_lbl.setFixedWidth(80)
        dim_row.addWidget(self._height_lbl)
        dim_row.addSpacing(4)

        self._height_edit = QLineEdit()
        self._height_edit.setFixedWidth(80)
        self._height_edit.setValidator(QIntValidator(1, 99999, self))
        self._height_edit.setText(str(self._cur_h) if self._same_dim else "")
        setup_lineedit_context_menu(self._height_edit)
        dim_row.addWidget(self._height_edit)
        dim_row.addSpacing(3)

        self._height_px_lbl = QLabel("px")
        dim_row.addWidget(self._height_px_lbl)

        # Décochée à chaque ouverture : les proportions des pages ne sont
        # abandonnées que sur demande, le temps de cette fenêtre.
        dim_row.addSpacing(16)
        self._free_ratio_cb = QCheckBox()
        self._free_ratio_cb.setChecked(False)
        self._free_ratio_cb.toggled.connect(self._on_free_ratio_toggled)
        dim_row.addWidget(self._free_ratio_cb)

        dim_row.addStretch()
        main_layout.addLayout(dim_row)

        # Label poids estimé (custom)
        self._custom_estimated_lbl = QLabel("")
        self._custom_estimated_lbl.setTextFormat(Qt.PlainText)
        self._custom_estimated_lbl.setAlignment(Qt.AlignCenter)
        main_layout.addWidget(self._custom_estimated_lbl)
        self._custom_estimated_lbl.setVisible(self._same_dim)

        # Checkbox multi-page
        self._multi_page_cb = None
        if self._nb_files > 1:
            self._multi_page_cb = QCheckBox()
            self._multi_page_cb.setChecked(self._multi_page_state)
            self._multi_page_cb.stateChanged.connect(self._on_multi_page_toggled)
            main_layout.addWidget(self._multi_page_cb, alignment=Qt.AlignCenter)

        # Visibilité du warning dimensions différentes
        self._update_diff_dim_visibility()

        # Bindings édition
        self._width_edit.textChanged.connect(self._on_width_changed)
        self._height_edit.textChanged.connect(self._on_height_changed)
        self._width_edit.textChanged.connect(lambda _: self._update_ok_state())
        self._height_edit.textChanged.connect(lambda _: self._update_ok_state())

        # Estimation initiale
        if self._same_dim:
            self._update_custom_estimate()

        main_layout.addSpacing(20)

        # ── Section pourcentages ──────────────────────────────────────────────
        titles_row = QHBoxLayout()

        self._reduc_title_lbl = QLabel()
        self._reduc_title_lbl.setAlignment(Qt.AlignCenter)
        titles_row.addWidget(self._reduc_title_lbl, stretch=1)

        self._enlarg_title_lbl = QLabel()
        self._enlarg_title_lbl.setAlignment(Qt.AlignCenter)
        titles_row.addWidget(self._enlarg_title_lbl, stretch=1)

        main_layout.addLayout(titles_row)

        # Option 0% centrée
        self._rb_zero = QRadioButton()
        self._rb_zero.setChecked(True)
        main_layout.addWidget(self._rb_zero, alignment=Qt.AlignCenter)

        # Deux colonnes
        self._pct_group = QButtonGroup(self)
        self._pct_group.addButton(self._rb_zero)
        self._rb_zero.setProperty("pct_type", "zero")
        self._rb_zero.setProperty("pct_value", 0)
        self._rb_zero.toggled.connect(lambda checked: self._on_pct_selected(self._rb_zero) if checked else None)
        self._rb_zero.toggled.connect(lambda _: self._update_ok_state())

        cols_row = QHBoxLayout()
        cols_row.setSpacing(20)

        left_col_w  = QWidget()
        right_col_w = QWidget()
        left_col_layout  = QVBoxLayout(left_col_w)
        right_col_layout = QVBoxLayout(right_col_w)
        left_col_layout.setContentsMargins(10, 0, 10, 0)
        right_col_layout.setContentsMargins(10, 0, 10, 0)
        left_col_layout.setSpacing(10)
        right_col_layout.setSpacing(10)

        self._reduc_rbs  = []
        self._enlarg_rbs = []

        reduction_options = [
            ("reduce_10", 10), ("reduce_20", 20), ("reduce_25", 25),
            ("reduce_33", 33), ("reduce_50", 50), ("reduce_75", 75),
            ("reduce_90", 90),
        ]
        enlargement_options = [
            ("enlarge_10", 10), ("enlarge_20", 20), ("enlarge_25", 25),
            ("enlarge_33", 33), ("enlarge_50", 50), ("enlarge_75", 75),
            ("enlarge_100", 100),
        ]

        for key, pct in reduction_options:
            rb = QRadioButton()
            rb.setProperty("pct_type", "reduce")
            rb.setProperty("pct_value", pct)
            rb.setProperty("pct_key", key)
            rb.toggled.connect(lambda checked, r=rb: self._on_pct_selected(r) if checked else None)
            rb.toggled.connect(lambda _: self._update_ok_state())
            self._pct_group.addButton(rb)
            self._reduc_rbs.append(rb)
            left_col_layout.addWidget(rb)

        for key, pct in enlargement_options:
            rb = QRadioButton()
            rb.setProperty("pct_type", "enlarge")
            rb.setProperty("pct_value", pct)
            rb.setProperty("pct_key", key)
            rb.toggled.connect(lambda checked, r=rb: self._on_pct_selected(r) if checked else None)
            rb.toggled.connect(lambda _: self._update_ok_state())
            self._pct_group.addButton(rb)
            self._enlarg_rbs.append(rb)
            right_col_layout.addWidget(rb)

        self._update_pct_estimates()

        left_col_layout.addStretch()
        right_col_layout.addStretch()
        cols_row.addWidget(left_col_w,  stretch=1)
        cols_row.addWidget(right_col_w, stretch=1)
        main_layout.addLayout(cols_row, stretch=1)

        # ── Boutons OK / Annuler ──────────────────────────────────────────────
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self._ok_btn = QPushButton()
        self._ok_btn.setFixedWidth(120)
        self._ok_btn.setDefault(True)
        self._ok_btn.setEnabled(False)
        self._ok_btn.clicked.connect(self._on_ok)
        btn_row.addWidget(self._ok_btn)
        btn_row.addSpacing(10)
        self._cancel_btn = QPushButton()
        self._cancel_btn.setFixedWidth(120)
        self._cancel_btn.clicked.connect(self.close)
        btn_row.addWidget(self._cancel_btn)
        btn_row.addStretch()
        main_layout.addLayout(btn_row)

    # ── Activation du bouton OK ───────────────────────────────────────────────

    def _update_ok_state(self):
        """OK actif seulement si un % non-nul est coché OU une dimension différente de l'originale est saisie."""
        # Plus aucune page sélectionnée dans le document : rien à redimensionner
        if not self._selected_entries:
            self._ok_btn.setEnabled(False)
            return
        # Un % significatif coché ?
        checked = self._pct_group.checkedButton()
        if checked is not None and checked.property("pct_type") != "zero":
            self._ok_btn.setEnabled(True)
            return
        # Une dimension valide et différente de l'originale saisie ?
        w_str = self._width_edit.text().strip()
        h_str = self._height_edit.text().strip()
        try:
            w = int(w_str) if w_str else None
            h = int(h_str) if h_str else None
            # Au moins une dimension saisie, valide, et différente de l'originale
            if w is not None and w > 0 and w != self._cur_w:
                self._ok_btn.setEnabled(True)
                return
            if h is not None and h > 0 and h != self._cur_h:
                self._ok_btn.setEnabled(True)
                return
            # Cas dimensions inconnues (images différentes) : toute saisie valide suffit
            if not self._same_dim:
                if (w is not None and w > 0) or (h is not None and h > 0):
                    self._ok_btn.setEnabled(True)
                    return
        except ValueError:
            pass
        self._ok_btn.setEnabled(False)

    # ── Logique édition dimensions ────────────────────────────────────────────

    def _on_width_changed(self, text):
        if self._updating:
            return
        # Toute saisie dans les champs → décocher les radios
        if text.strip():
            self._pct_group.setExclusive(False)
            for btn in self._pct_group.buttons():
                btn.setChecked(False)
            self._pct_group.setExclusive(True)
        if self._free_ratio_cb.isChecked():
            self._update_custom_estimate()
            return
        if not self._same_dim:
            # Pages de tailles différentes : une seule dimension saisie, chaque
            # page garde ses proportions (largeur et hauteur ensemble les
            # déformeraient).
            if text.strip():
                self._updating = True
                self._height_edit.clear()
                self._updating = False
            return
        try:
            self._updating = True
            new_w = int(text)
            new_h = int(new_w / self._aspect)
            self._height_edit.setText(str(new_h))
            self._update_custom_estimate_from_width(new_w)
        except ValueError:
            pass
        finally:
            self._updating = False

    def _on_height_changed(self, text):
        if self._updating:
            return
        # Toute saisie dans les champs → décocher les radios
        if text.strip():
            self._pct_group.setExclusive(False)
            for btn in self._pct_group.buttons():
                btn.setChecked(False)
            self._pct_group.setExclusive(True)
        if self._free_ratio_cb.isChecked():
            self._update_custom_estimate()
            return
        if not self._same_dim:
            if text.strip():
                self._updating = True
                self._width_edit.clear()
                self._updating = False
            return
        try:
            self._updating = True
            new_h = int(text)
            new_w = int(new_h * self._aspect)
            self._width_edit.setText(str(new_w))
            self._update_custom_estimate_from_height(new_h)
        except ValueError:
            pass
        finally:
            self._updating = False

    def _update_custom_estimate(self):
        if not self._same_dim:
            return
        if self._free_ratio_cb.isChecked():
            # Largeur et hauteur indépendantes : le poids suit la surface
            try:
                w = int(self._width_edit.text())
                h = int(self._height_edit.text())
            except ValueError:
                return
            if self._cur_w <= 0 or self._cur_h <= 0:
                return
            est = self._total_size_mb * (w / self._cur_w) * (h / self._cur_h)
            self._custom_estimated_lbl.setText(
                _("dialogs.reduce_size.estimated_size", size=_size_text(est))
            )
            return
        try:
            w = int(self._width_edit.text())
            self._update_custom_estimate_from_width(w)
        except ValueError:
            pass

    def _update_custom_estimate_from_width(self, new_w):
        if self._cur_w <= 0:
            return
        scale = new_w / self._cur_w
        est = self._total_size_mb * (scale ** 2)
        self._custom_estimated_lbl.setText(
            _("dialogs.reduce_size.estimated_size", size=_size_text(est))
        )

    def _update_custom_estimate_from_height(self, new_h):
        if self._cur_h <= 0:
            return
        scale = new_h / self._cur_h
        est = self._total_size_mb * (scale ** 2)
        self._custom_estimated_lbl.setText(
            _("dialogs.reduce_size.estimated_size", size=_size_text(est))
        )

    def _on_pct_selected(self, rb):
        pct_type  = rb.property("pct_type")
        pct_value = rb.property("pct_value")
        if pct_type == "zero":
            if self._same_dim:
                self._updating = True
                self._width_edit.setText(str(self._cur_w))
                self._height_edit.setText(str(self._cur_h))
                self._custom_estimated_lbl.setText(
                    _("dialogs.reduce_size.estimated_size", size=_size_text(self._total_size_mb))
                )
                self._updating = False
            else:
                self._updating = True
                self._width_edit.clear()
                self._height_edit.clear()
                self._updating = False
        elif pct_type == "reduce":
            # Vider les champs customs
            self._updating = True
            self._width_edit.clear()
            self._height_edit.clear()
            self._updating = False
            if self._same_dim:
                scale = (100 - pct_value) / 100
                est = self._total_size_mb * (scale ** 2)
                self._custom_estimated_lbl.setText(
                    _("dialogs.reduce_size.estimated_size", size=_size_text(est))
                )
        elif pct_type == "enlarge":
            # Vider les champs customs
            self._updating = True
            self._width_edit.clear()
            self._height_edit.clear()
            self._updating = False
            if self._same_dim:
                scale = (100 + pct_value) / 100
                est = self._total_size_mb * (scale ** 2)
                self._custom_estimated_lbl.setText(
                    _("dialogs.reduce_size.estimated_size", size=_size_text(est))
                )

    def _on_free_ratio_toggled(self, checked):
        # Un pourcentage coché : champs vides ou aux dimensions actuelles,
        # rien à recalculer (et le recalcul décocherait ce pourcentage).
        if not checked and self._pct_group.checkedButton() is None:
            # Retour aux proportions : les valeurs affichées ne doivent plus
            # déformer les pages. La largeur saisie l'emporte.
            if self._width_edit.text().strip():
                self._on_width_changed(self._width_edit.text())
            elif self._height_edit.text().strip():
                self._on_height_changed(self._height_edit.text())
        else:
            self._update_custom_estimate()
        self._update_diff_dim_text()
        self._update_diff_dim_visibility()
        self._update_ok_state()

    def _update_diff_dim_visibility(self):
        # Proportions gardées : le message conseille la détection des pages
        # multiples, inutile une fois cochée. Proportions libres : affiché
        # dans tous les cas, les pages pouvant être déformées.
        if self._same_dim or self._nb_files <= 1:
            self._diff_dim_lbl.setVisible(False)
            return
        self._diff_dim_lbl.setVisible(
            self._free_ratio_cb.isChecked() or not self._multi_page_state)

    def _update_diff_dim_text(self):
        if self._same_dim or self._nb_files <= 1:
            return
        key = ("dialogs.reduce_size.different_dimensions_free_ratio"
               if self._free_ratio_cb.isChecked()
               else "dialogs.reduce_size.different_dimensions_keep_ratio")
        self._diff_dim_lbl.setText(_(key))
        self._diff_dim_lbl.setFont(_get_current_font(10))

    def _on_multi_page_toggled(self, state):
        global _multi_page_checkbox_state
        _multi_page_checkbox_state = bool(state)
        self._multi_page_state = bool(state)
        self._update_diff_dim_visibility()

    # ── Retranslate ───────────────────────────────────────────────────────────

    def _retranslate(self):
        theme = get_current_theme()
        self.setStyleSheet(
            f"QDialog {{ background: {theme['bg']}; color: {theme['text']}; }}"
            f"QRadioButton {{ background: {theme['bg']}; color: {theme['text']}; }}"
        )
        checkbox_style = f"QCheckBox {{ background: {theme['bg']}; color: {theme['text']}; }}"
        self._free_ratio_cb.setStyleSheet(checkbox_style)
        if self._multi_page_cb is not None:
            self._multi_page_cb.setStyleSheet(checkbox_style)

        font_title  = _get_current_font(14)
        font_title.setBold(True)
        font_normal = _get_current_font(11)
        font_small  = _get_current_font(10)
        font_tiny   = _get_current_font(8)
        font_tiny_i = _get_current_font(8)
        font_tiny_i.setItalic(True)
        warn_color  = "#666666" if not (self._callbacks.get('state') or _state_module.state).dark_mode else "#999999"

        entry_style = (
            f"QLineEdit {{ background: {theme['toolbar_bg']}; color: {theme['text']}; "
            f"border: 1px solid #aaaaaa; padding: 2px; }}"
        )
        btn_style = (
            f"QPushButton {{ background: {theme['toolbar_bg']}; color: {theme['text']}; "
            f"border: 1px solid #aaaaaa; padding: 4px 8px; }} "
            f"QPushButton:hover {{ background: {theme['separator']}; }} "
            f"QPushButton:disabled {{ color: {theme.get('disabled', '#aaaaaa')}; }}"
        )

        # Titre
        file_word = (
            _("dialogs.reduce_size.word_image") if self._nb_files == 1
            else _("dialogs.reduce_size.word_images")
        )
        self._title_lbl.setText(
            _("dialogs.reduce_size.title", count=self._nb_files, word=file_word)
        )
        self._title_lbl.setFont(font_title)
        self._title_lbl.setStyleSheet(f"color: {theme['text']};")

        # Infos
        size_text = _("dialogs.reduce_size.current_size", size=_size_text(self._total_size_mb))
        if self._same_dim:
            dim_text  = _("dialogs.reduce_size.current_dimensions",
                          width=self._cur_w, height=self._cur_h)
            self._info_lbl.setText(f"{size_text}\n{dim_text}")
        else:
            self._info_lbl.setText(size_text)
        self._info_lbl.setFont(font_small)
        self._info_lbl.setStyleSheet(f"color: {theme['text']};")

        # Section custom
        custom_title_font = _get_current_font(11)
        custom_title_font.setBold(True)
        self._custom_title_lbl.setText(_("dialogs.reduce_size.custom_dimensions"))
        self._custom_title_lbl.setFont(custom_title_font)
        self._custom_title_lbl.setStyleSheet(f"color: {theme['text']};")

        self._page_width_info_lbl.setText(_("dialogs.reduce_size.page_width_info"))
        self._page_width_info_lbl.setFont(font_tiny_i)
        self._page_width_info_lbl.setStyleSheet(f"color: {warn_color};")

        self._update_diff_dim_text()

        self._width_lbl.setText(_("dialogs.reduce_size.width_label"))
        self._width_lbl.setFont(font_small)
        self._width_lbl.setStyleSheet(f"color: {theme['text']};")
        self._width_edit.setFont(font_small)
        self._width_edit.setStyleSheet(entry_style)
        self._width_px_lbl.setFont(font_small)
        self._width_px_lbl.setStyleSheet(f"color: {theme['text']};")

        self._height_lbl.setText(_("dialogs.reduce_size.height_label"))
        self._height_lbl.setFont(font_small)
        self._height_lbl.setStyleSheet(f"color: {theme['text']};")
        self._height_edit.setFont(font_small)
        self._height_edit.setStyleSheet(entry_style)
        self._height_px_lbl.setFont(font_small)
        self._height_px_lbl.setStyleSheet(f"color: {theme['text']};")

        self._free_ratio_cb.setText(_("dialogs.reduce_size.free_ratio"))
        self._free_ratio_cb.setFont(font_small)
        self._overlay_tip.set_tracked_html(
            self._tip_html("dialogs.reduce_size.free_ratio_tooltip"), self._free_ratio_cb)
        self._overlay_tip.force_refresh_visible(self._free_ratio_cb)

        self._custom_estimated_lbl.setFont(font_small)
        self._custom_estimated_lbl.setStyleSheet(f"color: {warn_color};")

        if self._multi_page_cb is not None:
            self._multi_page_cb.setText(_("dialogs.reduce_size.multi_page_width"))
            self._multi_page_cb.setFont(font_small)
            self._overlay_tip.set_tracked_html(
                self._tip_html("dialogs.reduce_size.multi_page_width_tooltip"), self._multi_page_cb)
            self._overlay_tip.force_refresh_visible(self._multi_page_cb)

        # Titres colonnes pourcentages
        pct_title_font = _get_current_font(11)
        pct_title_font.setBold(True)
        self._reduc_title_lbl.setText(_("dialogs.reduce_size.percentage_reduction"))
        self._reduc_title_lbl.setFont(pct_title_font)
        self._reduc_title_lbl.setStyleSheet(f"color: {theme['text']};")
        self._enlarg_title_lbl.setText(_("dialogs.reduce_size.percentage_enlargement"))
        self._enlarg_title_lbl.setFont(pct_title_font)
        self._enlarg_title_lbl.setStyleSheet(f"color: {theme['text']};")

        # Radio 0%
        self._rb_zero.setText(_("dialogs.reduce_size.reduce_0"))
        self._rb_zero.setFont(font_small)

        # Radios réduction
        for rb in self._reduc_rbs:
            key = rb.property("pct_key")
            est = rb.property("pct_est")
            est_text = _("dialogs.reduce_size.estimated_size", size=_size_text(est))
            rb.setText(f"{_('dialogs.reduce_size.' + key)} ({est_text})")
            rb.setFont(font_small)

        # Radios agrandissement
        for rb in self._enlarg_rbs:
            key = rb.property("pct_key")
            est = rb.property("pct_est")
            est_text = _("dialogs.reduce_size.estimated_size", size=_size_text(est))
            rb.setText(f"{_('dialogs.reduce_size.' + key)} ({est_text})")
            rb.setFont(font_small)

        # Boutons
        self._ok_btn.setText(_("buttons.ok"))
        self._ok_btn.setFont(font_small)
        self._ok_btn.setStyleSheet(btn_style)
        self._cancel_btn.setText(_("buttons.cancel"))
        self._cancel_btn.setFont(font_small)
        self._cancel_btn.setStyleSheet(btn_style)

        self._overlay_tip.apply_theme()

    # ── Action OK ─────────────────────────────────────────────────────────────

    def _on_ok(self):
        from PIL import Image

        callbacks          = self._callbacks
        selected_entries   = self._current_selection()
        state              = self._state
        save_state_fn      = callbacks.get("save_state",         lambda: None)
        render_mosaic_fn   = callbacks.get("render_mosaic",      lambda: None)
        update_button_text = callbacks.get("update_button_text", lambda: None)
        refresh_status_fn  = callbacks.get("refresh_status",     lambda: None)
        canvas             = callbacks.get("canvas")
        item_holder        = [None]

        # Fenêtre non modale : une opération (rotation…) a pu être lancée sur
        # le document depuis son ouverture. Un second worker modifierait les
        # mêmes pages en même temps. Sans effet, la fenêtre reste ouverte.
        if state.operation_running():
            return
        if not selected_entries:
            return
        from modules.qt.viewer_busy import pending_page_work_refused
        if pending_page_work_refused(self, state, selected_entries):
            return

        # ── Détermination du mode ─────────────────────────────────────────────
        use_custom_dim = False
        target_width   = None
        target_height  = None

        width_str  = self._width_edit.text().strip()
        height_str = self._height_edit.text().strip()
        # Lu ici : _finish_resize s'exécute après la fermeture de la fenêtre
        free_ratio = self._free_ratio_cb.isChecked()

        if width_str or height_str:
            use_custom_dim = True
            try:
                if width_str:
                    target_width = int(width_str)
                    if target_width <= 0:
                        raise ValueError
                if height_str:
                    target_height = int(height_str)
                    if target_height <= 0:
                        raise ValueError
            except ValueError:
                dlg = MsgDialog(
                    self,
                    "messages.warnings.invalid_dimensions.title",
                    "messages.warnings.invalid_dimensions.message",
                )
                dlg.show_nonmodal()
                return

            # Proportions gardées sur des pages de tailles différentes : une
            # seule dimension imposée (la fenêtre n'en laisse saisir qu'une).
            # Pages relues ici : si une modification n'a pas prévenu la fenêtre
            # (_refresh_from_pages), les deux champs liés déformeraient la page.
            if (not free_ratio and target_width and target_height
                    and (not self._same_dim
                         or _pages_changed_since(selected_entries, self._cur_w, self._cur_h))):
                target_height = None

            if (self._same_dim and target_width and target_height
                    and target_width == self._cur_w and target_height == self._cur_h):
                self.close()
                return

        scale_factor = 1.0
        if not use_custom_dim:
            checked = self._pct_group.checkedButton()
            if checked is None or checked.property("pct_type") == "zero":
                self.close()
                return
            pct_type  = checked.property("pct_type")
            pct_value = checked.property("pct_value")
            if pct_type == "reduce":
                scale_factor = (100 - pct_value) / 100
            else:
                scale_factor = (100 + pct_value) / 100

        # ── Clustering / outliers (dimensions custom uniquement) ──────────────
        multi_page = (
            self._multi_page_cb.isChecked()
            if self._multi_page_cb is not None
            else False
        )

        all_widths  = []
        all_heights = []
        if use_custom_dim and multi_page and len(selected_entries) > 1:
            for entry in selected_entries:
                if entry.get("bytes"):
                    try:
                        page_w, page_h = page_size(entry["bytes"])
                        all_widths.append(page_w)
                        all_heights.append(page_h)
                    except Exception:
                        pass  # repli : page aux dimensions illisibles hors du calcul de référence

        reference_width  = None
        reference_height = None
        width_mapping    = {}
        height_mapping   = {}
        width_outliers   = set()
        height_outliers  = set()
        has_diff_widths  = False
        has_diff_heights = False

        if use_custom_dim and all_widths:
            reference_width,  width_mapping,  width_outliers  = cluster_and_find_reference(all_widths)
            reference_height, height_mapping, height_outliers = cluster_and_find_reference(all_heights)
            has_diff_widths  = len(set(all_widths))  > 1
            has_diff_heights = len(set(all_heights)) > 1

        # ── Dialogue outliers si nécessaire ───────────────────────────────────
        outlier_pages = []
        at_target = {}
        if use_custom_dim and multi_page and (width_outliers or height_outliers):
            outlier_pages = _outlier_pages_to_ask(
                selected_entries, width_outliers, height_outliers, target_width, target_height)
            at_target = _outlier_dims_at_target(
                selected_entries, width_outliers, height_outliers, target_width, target_height)

        def _finish_resize(outlier_choices):
            # Réponse différée de la fenêtre des dimensions aberrantes : même
            # garde qu'à l'entrée de _on_ok.
            if state.operation_running():
                return
            # La fenêtre des dimensions aberrantes est non modale : pages
            # relues au moment de lancer, avant la fermeture de cette fenêtre.
            pages = self._current_selection()
            if not pages:
                return
            if pending_page_work_refused(self, state, pages):
                return
            # ── Ferme la fenêtre et lance le worker ───────────────────────────
            self.close()

            # save_state() n'ajoute rien quand le sommet de l'historique décrit
            # déjà l'état courant (cas normal : chaque action sauve après
            # elle-même) — l'annulation ne doit alors rien dépiler, sous peine
            # de retirer le dernier état légitime de l'utilisateur.
            from modules.qt.undo_redo import history_top
            top_before = history_top(state)
            save_state_fn()
            pushed_before = history_top(state) is not top_before

            # Sauvegarde des bytes originaux pour restauration en cas d'annulation
            original_bytes = {id(e): e["bytes"] for e in pages if e.get("bytes")}

            _start_resize_worker(
                canvas, pages, state,
                use_custom_dim, target_width, target_height, scale_factor,
                multi_page, len(pages),
                has_diff_widths, has_diff_heights,
                reference_width, reference_height,
                width_mapping, height_mapping,
                outlier_choices,
                original_bytes,
                save_state_fn, render_mosaic_fn, update_button_text, refresh_status_fn,
                pushed_before=pushed_before,
                free_ratio=free_ratio,
            )

        if use_custom_dim and multi_page and (width_outliers or height_outliers) and outlier_pages:
            odlg = OutlierDialog(
                self,
                outlier_pages,
                target_width, target_height,
                reference_width, reference_height,
                use_custom_dim,
            )

            def _on_outlier(result):
                if result is None:
                    return   # annulé → on reste dans ResizeDialog
                _finish_resize(_merged_outlier_choices(at_target, result))

            odlg.ask_async(_on_outlier)
        else:
            _finish_resize(at_target)


# ─────────────────────────────────────────────────────────────────────────────
# Worker thread de resize
# ─────────────────────────────────────────────────────────────────────────────

class _ResizeWorker(QThread):
    progress  = Signal(int)
    finished  = Signal()
    cancelled = Signal()

    def __init__(self, selected_entries, state,
                 use_custom_dim, target_width, target_height, scale_factor,
                 multi_page, nb_files,
                 has_diff_widths, has_diff_heights,
                 reference_width, reference_height,
                 width_mapping, height_mapping,
                 outlier_choices, free_ratio=False):
        super().__init__()
        self._selected_entries = selected_entries
        self._state            = state
        self._use_custom_dim   = use_custom_dim
        self._target_width     = target_width
        self._target_height    = target_height
        self._scale_factor     = scale_factor
        self._multi_page       = multi_page
        self._nb_files         = nb_files
        self._has_diff_widths  = has_diff_widths
        self._has_diff_heights = has_diff_heights
        self._reference_width  = reference_width
        self._reference_height = reference_height
        self._width_mapping    = width_mapping
        self._height_mapping   = height_mapping
        self._outlier_choices  = outlier_choices
        # Case « Dissocier largeur et hauteur » : une dimension non saisie
        # garde la valeur d'origine de chaque page au lieu de suivre ses proportions
        self._free_ratio       = free_ratio
        self._cancelled        = threading.Event()
        self.resized           = []   # pages réellement redimensionnées, par identité
        # Noms des pages restées inchangées (image illisible, mémoire
        # insuffisante…), signalées à la fin comme pour la rotation.
        self.failures          = []

    def run(self):
        # Erreur imprévue hors de la boucle protégée : `cancelled` est émis
        # (pages restaurées), sinon le finished natif de la fin du thread
        # serait pris pour un redimensionnement réussi. Relancée pour le
        # journal des erreurs.
        try:
            self._run()
        except Exception:
            self.cancelled.emit()
            raise

    def _run(self):
        from PIL import Image
        state             = self._state
        selected_entries  = self._selected_entries
        use_custom_dim    = self._use_custom_dim
        target_width      = self._target_width
        target_height     = self._target_height
        scale_factor      = self._scale_factor
        multi_page        = self._multi_page
        nb_files          = self._nb_files
        has_diff_widths   = self._has_diff_widths
        has_diff_heights  = self._has_diff_heights
        reference_width   = self._reference_width
        reference_height  = self._reference_height
        width_mapping     = self._width_mapping
        height_mapping    = self._height_mapping
        outlier_choices   = self._outlier_choices
        free_ratio        = self._free_ratio
        total             = len(selected_entries)

        for idx, entry in enumerate(selected_entries):
            if self._cancelled.is_set():
                self.cancelled.emit()
                return
            try:
                if not entry.get("bytes"):
                    self.failures.append(entry.get("orig_name", "?"))
                    continue

                # Dans le sens d'affichage : save_image_to_bytes réécrit
                # l'EXIF sans l'orientation
                img = open_page_image(entry["bytes"])

                if use_custom_dim:
                    width_multiplier  = 1.0
                    height_multiplier = 1.0
                    user_choice       = outlier_choices.get(entry_key(entry))

                    if multi_page and nb_files > 1 and has_diff_widths and reference_width:
                        if user_choice and user_choice.get("width_mult") is not None:
                            um = user_choice["width_mult"]
                            width_multiplier = None if um == 0 else um
                        else:
                            width_multiplier = width_mapping.get(img.width, 1.0)

                    if multi_page and nb_files > 1 and has_diff_heights and reference_height:
                        if user_choice and user_choice.get("height_mult") is not None:
                            um = user_choice["height_mult"]
                            height_multiplier = None if um == 0 else um
                        else:
                            height_multiplier = height_mapping.get(img.height, 1.0)

                    if target_width and target_height:
                        if width_multiplier is None and height_multiplier is None:
                            img.close(); continue
                        elif width_multiplier is None:
                            new_w = img.width
                            new_h = int(target_height * height_multiplier)
                        elif height_multiplier is None:
                            new_w = int(target_width * width_multiplier)
                            new_h = img.height
                        else:
                            new_w = int(target_width  * width_multiplier)
                            new_h = int(target_height * height_multiplier)
                    elif target_width:
                        if width_multiplier is None:
                            img.close(); continue
                        new_w = int(target_width * width_multiplier)
                        new_h = img.height if free_ratio else int(img.height * (new_w / img.width))
                    elif target_height:
                        if height_multiplier is None:
                            img.close(); continue
                        new_h = int(target_height * height_multiplier)
                        new_w = img.width if free_ratio else int(img.width * (new_h / img.height))
                    else:
                        img.close(); continue
                else:
                    new_w = int(img.width  * scale_factor)
                    new_h = int(img.height * scale_factor)

                # Page déjà à la taille demandée : laissée telle quelle, sans
                # réencodage (un JPEG perdrait de la qualité pour rien).
                if (new_w, new_h) == img.size:
                    img.close(); continue

                img_resized = resize_keeping_mode(img, (new_w, new_h))

                # Format de sortie déterminé par save_image_to_bytes (extension
                # d'origine), comme toutes les autres opérations : un format
                # absent d'une liste locale ne doit jamais retomber sur JPEG.
                if has_several_frames(entry):
                    entry["bytes"] = transform_animated_entry(
                        entry, lambda f: f.resize((new_w, new_h), Image.Resampling.LANCZOS))
                else:
                    entry["img"] = img_resized
                    entry["bytes"] = save_image_to_bytes(entry)
                entry["img"]   = None
                entry["_hash"] = None
                # <Pages> de ComicInfo.xml : mis à jour à la fin, sur le thread
                # Qt (_start_resize_worker.on_finished), jamais depuis ce thread.
                self.resized.append(entry)

                img.close()
                img_resized.close()
                del img, img_resized

                if entry.get("large_thumb_pil") is not None:
                    entry["large_thumb_pil"].close()
                    entry["large_thumb_pil"] = None

                entry.pop("qt_pixmap_large", None)
                entry.pop("qt_qimage_large", None)
                build_qimage_for_entry(entry)   # pré-calcule la miniature dans le thread bg
                free_image_memory(entry)

            except Exception:
                # Jamais en silence : la page passerait pour redimensionnée.
                self.failures.append(entry.get("orig_name", "?"))

            self.progress.emit(int((idx + 1) / total * 100))

        self.finished.emit()


def _start_resize_worker(canvas, selected_entries, state,
                         use_custom_dim, target_width, target_height, scale_factor,
                         multi_page, nb_files,
                         has_diff_widths, has_diff_heights,
                         reference_width, reference_height,
                         width_mapping, height_mapping,
                         outlier_choices,
                         original_bytes,
                         save_state_fn, render_mosaic_fn, update_button_text, refresh_status_fn,
                         pushed_before, free_ratio=False):
    from modules.qt.canvas_overlay_qt import show_canvas_text as _show_ct, hide_canvas_text as _hide_ct
    from modules.qt.web_import_qt import _show_cancel_item

    item_holder        = [None]
    cancel_holder      = [None]
    worker_ref         = [None]
    modified_before    = state.modified   # sauvegarde pour restauration si annulation
    # Sommet de l'historique au lancement (après le save_state "avant") : à
    # l'annulation, modified et l'historique ne sont remis en l'état que si
    # rien d'autre n'a poussé d'état entre-temps — sinon pop_last_state
    # retirerait cet autre état, et modified_before effacerait sa modification.
    from modules.qt.undo_redo import history_top
    top_at_start       = history_top(state)
    # _ResizeWorker déclare `finished = Signal()`, même signature que le
    # QThread.finished natif : on_finished est donc appelé DEUX fois (émission
    # du worker, puis fin réelle du thread), et on_cancelled peut lui aussi
    # être suivi du finished natif. La fin n'est traitée qu'une fois (settled),
    # et l'annulation se lit sur cancel_requested, jamais sur worker_ref[0] is
    # None — sinon le second appel prendrait un redimensionnement réussi pour
    # une annulation et le déferait.
    cancel_requested   = [False]
    settled            = [False]
    cleaned            = [False]

    def _show(pct):
        if worker_ref[0] is None:
            return
        _show_ct(canvas, _("labels.resizing", percent=pct), item_holder)
        _show_cancel_item(canvas, f"[ {_('buttons.cancel')} ]", cancel_holder, _cancel,
                          anchor_lbl=item_holder[0])

    def _hide():
        _hide_ct(canvas, item_holder)
        _hide_ct(canvas, cancel_holder)

    def _cancel():
        w = worker_ref[0]
        if w is None:
            return
        w._cancelled.set()
        cancel_requested[0] = True
        worker_ref[0] = None
        _hide()
        # Pas de restauration ici : le worker peut être en train d'encoder une
        # page et écrirait ses bytes redimensionnés APRÈS la restauration. Elle
        # est faite dans _restore_after_cancel, une fois le worker sorti de sa boucle.

    def _document_changed():
        # Document fermé ou remplacé pendant le traitement : l'état et
        # l'historique du panneau sont ceux d'un autre document, à ne pas
        # toucher (voir AppState.doc_generation).
        if state.doc_generation != doc_generation:
            return True
        return False

    def _restore_after_cancel():
        if _document_changed():
            return
        # Restaure les bytes originaux pour toutes les entrées déjà modifiées
        for entry in selected_entries:
            orig = original_bytes.get(id(entry))
            if orig is not None:
                entry["bytes"] = orig
                entry["img"] = None
                entry["_hash"] = None
                # Dimensions mémorisées par le worker : retirées, leurs lecteurs
                # (renumérotation, double page, <Pages>) relisent alors l'image
                # restaurée au lieu de la croire encore redimensionnée.
                entry.pop("img_width", None)
                entry.pop("img_height", None)
                if entry.get("large_thumb_pil") is not None:
                    entry["large_thumb_pil"].close()
                    entry["large_thumb_pil"] = None
                entry.pop("qt_pixmap_large", None)
                entry.pop("qt_qimage_large", None)
                free_image_memory(entry)
        untouched = history_top(state) is top_at_start
        # Dépile l'état undo poussé avant le lancement du worker, seulement
        # s'il a réellement été poussé (voir _finish_resize).
        if pushed_before and untouched:
            from modules.qt.undo_redo import pop_last_state
            pop_last_state(state)
        # Restaure l'état modifié d'avant le resize
        if untouched:
            state.modified = modified_before
        update_button_text()

    def on_progress(pct):
        _show(pct)

    def on_finished():
        if settled[0]:
            return
        settled[0] = True
        if cancel_requested[0]:
            # Annulé pendant le traitement de la dernière page : finished est
            # émis au lieu de cancelled, la restauration reste à faire.
            _restore_after_cancel()
            return
        worker_ref[0] = None
        _hide()
        if _document_changed():
            return
        state.modified = True
        # Dimensions des pages redimensionnées dans <Pages> de ComicInfo.xml,
        # avant le save_state de fin pour que l'état enregistré les contienne.
        # Jamais par le worker : une annulation (_restore_after_cancel) ne
        # rétablit que les pages, pas ComicInfo.xml.
        from modules.qt.comic_info import get_page_image_index, update_page_entries_in_xml_data
        pairs = [(get_page_image_index(state, e), e) for e in worker.resized]
        pairs = [(i, e) for i, e in pairs if i is not None]
        if pairs:
            update_page_entries_in_xml_data(state, pairs, emit_signal=False)
        from modules.qt.metadata_signal import metadata_pages_signal
        metadata_pages_signal.emit(state)
        # Vignettes retrouvées par identité dans images_data au moment de la
        # fin : la position des pages a pu changer pendant le traitement.
        positions = {id(e): i for i, e in enumerate(state.images_data)}
        for entry in selected_entries:
            real_idx = positions.get(id(entry))
            if real_idx is not None:
                canvas.refresh_thumbnail(real_idx)
        canvas.refresh_duplicate_overlay()
        update_button_text()
        refresh_status_fn()
        save_state_fn()
        # Visionneuse ouverte sur ce panneau : elle afficherait encore l'image
        # d'avant le redimensionnement
        from modules.qt.image_viewer_qt import refresh_image_viewers_after_external_undo_redo
        refresh_image_viewers_after_external_undo_redo(state)
        if worker.failures:
            # Même fenêtre que la rotation ; texte recalculé à chaque
            # affichage (changement de langue).
            from modules.qt.archive_loader import _MessageDialog
            _MessageDialog(
                canvas,
                "messages.warnings.files_ignored.title",
                lambda names=list(worker.failures[:20]): "\n".join(
                    _("messages.warnings.files_ignored.not_transformed", name=n) for n in names),
            ).show_nonmodal()

    def on_cancelled():
        if settled[0]:
            return
        settled[0] = True
        # Sans clic sur Annuler (erreur imprévue du worker) : le texte de
        # progression est encore affiché
        worker_ref[0] = None
        _hide()
        _restore_after_cancel()

    from modules.qt.utils import (dispose_qthread, register_cancel_on_close,
                                  unregister_cancel_on_close)

    def _cleanup():
        if cleaned[0]:
            return
        cleaned[0] = True
        unregister_cancel_on_close(canvas, _cancel)
        state.end_operation(worker)
        update_button_text()
        dispose_qthread(worker)

    doc_generation = state.doc_generation
    # Fermeture du fichier pendant le traitement : même effet qu'Annuler (la
    # restauration de _restore_after_cancel est alors sautée, le document
    # ayant changé)
    register_cancel_on_close(canvas, _cancel)
    worker = _ResizeWorker(
        selected_entries, state,
        use_custom_dim, target_width, target_height, scale_factor,
        multi_page, nb_files,
        has_diff_widths, has_diff_heights,
        reference_width, reference_height,
        width_mapping, height_mapping,
        outlier_choices, free_ratio=free_ratio,
    )
    worker_ref[0] = worker
    # Annuler/Refaire sans effet tant que le worker modifie les pages
    state.begin_operation(worker)
    update_button_text()
    worker.progress.connect(on_progress)
    worker.finished.connect(on_finished)
    worker.cancelled.connect(on_cancelled)
    worker.finished.connect(_cleanup)
    worker.cancelled.connect(_cleanup)
    _show(0)
    worker.start()


# ─────────────────────────────────────────────────────────────────────────────
# Point d'entrée public
# ─────────────────────────────────────────────────────────────────────────────

def reduce_selected_images_size_qt(parent, callbacks: dict):
    """
    Ouvre le dialogue de redimensionnement.

    callbacks attendus :
        save_state        : callable
        render_mosaic     : callable
        update_button_text: callable
        canvas            : MosaicCanvas  — pour afficher le texte de progression rouge
    """
    from modules.qt.dialogs_qt import MsgDialog as _MsgDialog

    state = callbacks.get('state') or _state_module.state

    if not state.selected_indices:
        dlg = _MsgDialog(
            parent,
            "messages.warnings.no_selection_reduce.title",
            "messages.warnings.no_selection_reduce.message",
        )
        dlg.show_nonmodal()
        return

    selected_entries = [
        state.images_data[idx]
        for idx in sorted(state.selected_indices)
        if idx < len(state.images_data) and state.images_data[idx].get("is_image")
    ]
    if not selected_entries:
        dlg = _MsgDialog(
            parent,
            "messages.warnings.invalid_selection_reduce.title",
            "messages.warnings.invalid_selection_reduce.message",
        )
        dlg.show_nonmodal()
        return

    ResizeDialog(parent, selected_entries, callbacks).show_nonmodal()
