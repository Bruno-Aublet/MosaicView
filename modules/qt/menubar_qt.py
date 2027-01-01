"""
modules/qt/menubar_qt.py
Barre de menus de MosaicView.

5 menus : Fichier, Édition, Images, Archives, Système.
Les items désactivés sont grisés. Les menus sont reconstruits à chaque ouverture
(aboutToShow) pour refléter l'état courant.
"""

import json
import os

from PySide6.QtWidgets import QMenuBar, QMenu, QToolButton, QStyle
from PySide6.QtGui import QAction, QIcon
from PySide6.QtCore import Qt, QObject, QEvent

from modules.qt.localization import _ as _translate
from modules.qt import state as _state_module
from modules.qt.image_ops import animations_joinable
from modules.qt.archive_names import CBZ_CONVERTIBLE_EXTS
from modules.qt.font_manager_qt import get_current_font as _get_current_font


def _(key):
    """Wrapper : remplace les \\n par espace pour l'affichage en menu."""
    return _translate(key).replace("\n", " ")


def _load_language_names():
    try:
        import sys
        base = getattr(sys, "_MEIPASS", os.path.abspath("."))
        path = os.path.join(base, "locales", "language_names.json")
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}

_LANGUAGE_NAMES = _load_language_names()


# ═══════════════════════════════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════════════════════════════
# Touches dont le nom change d'une langue à l'autre (« Suppr », « Entf ») ;
# lettres, chiffres et touches F s'écrivent partout de la même façon
_KEY_NAME_KEYS = {
    "Ctrl": "keys.ctrl", "Shift": "keys.shift", "Del": "keys.delete", "Escape": "keys.escape",
}


def shortcut_text(shortcut):
    """Raccourci affiché dans un menu, noms des touches traduits :
    « Ctrl+Shift+S » → « Ctrl+Maj+S » en français."""
    return "+".join(_translate(_KEY_NAME_KEYS[part]) if part in _KEY_NAME_KEYS else part
                    for part in shortcut.split("+"))


def _add_action(menu: QMenu, label: str, callback=None, shortcut: str = None,
                enabled: bool = True) -> QAction:
    # Raccourci seulement affiché, après une tabulation (colonne de droite du
    # menu), nom des touches traduit (shortcut_text). La touche est traitée
    # par le raccourci global de la fenêtre (MosaicView.__init__) ou par le
    # canvas, jamais par l'entrée : QAction.setShortcut écrirait les noms en
    # anglais (Qt ne charge aucune traduction) et, actif, concurrencerait le
    # raccourci global dans la même fenêtre — Qt n'en déclencherait alors
    # aucun (« Ambiguous shortcut overload »).
    action = QAction(label + ("\t" + shortcut_text(shortcut) if shortcut else ""), menu)
    action.setFont(_get_current_font(9))
    # Commande qui modifie le document, pendant une opération en arrière-plan
    # sur ce document : grisée (panel_widget.BUSY_BLOCKED_COMMANDS).
    busy = getattr(callback, "mv_blocked", None)
    if busy is not None and busy():
        enabled = False
    action.setEnabled(enabled)
    if callback and enabled:
        action.triggered.connect(callback)
    menu.addAction(action)
    return action


def _delete_submenus(widget):
    """Détruit les menus enfants directs de `widget` (QMenuBar ou QMenu), et
    avec eux leurs propres sous-menus. QMenu.clear() et QMenuBar.clear()
    retirent les entrées mais laissent ces menus vivants et cachés : ils
    s'accumulent à chaque reconstruction, et chacun alourdit les changements
    de thème (Qt restyle tous les widgets existants).

    Le menu du bouton d'extension « … » d'une QMenuBar est aussi un enfant
    direct de la barre, mais il appartient à Qt, qui le crée une seule fois et
    le réutilise : détruit, le bouton reste affiché sans menu et un clic ne
    fait plus rien jusqu'au prochain redimensionnement. Il est donc épargné."""
    kept = None
    if isinstance(widget, QMenuBar):
        ext = widget.findChild(QToolButton, "qt_menubar_ext_button")
        if ext is not None:
            kept = ext.menu()
    for sub in widget.findChildren(QMenu, "", Qt.FindDirectChildrenOnly):
        if sub is kept:
            continue
        sub.deleteLater()


def _add_submenu(menu: QMenu, label: str, enabled: bool = True) -> QMenu:
    font = _get_current_font(9)
    sub = QMenu(label, menu)
    sub.setFont(font)
    sub.setStyleSheet(f'QMenu {{ font-family: "{font.family()}"; font-size: {font.pointSize()}pt; }}')
    sub.setEnabled(enabled)
    menu.addMenu(sub)
    return sub


# ═══════════════════════════════════════════════════════════════════════════════
# Construction des menus
# ═══════════════════════════════════════════════════════════════════════════════

# Ctrl+S : la commande d'enregistrement possible, dans cet ordre (une seule
# l'est à la fois) ; nom de la commande -> nom du callback
SAVE_COMMANDS = (("apply_save_cbz", "apply_new_names"),
                 ("apply_create_cbz", "apply_new_names"),
                 ("create_cbz", "create_cbz_from_images"))


def file_command_states(st, print_available):
    """Commandes du menu Fichier possibles pour le document `st` : règle
    unique du grisage des entrées et des raccourcis clavier (MainWindow.
    _file_shortcut), pour qu'un raccourci ne fasse jamais ce que le menu
    refuse."""
    has_file = bool(st.current_file)
    has_images = bool(st.images_data)
    has_sel = bool(st.selected_indices)
    current_ext = os.path.splitext(st.current_file or "")[1].lower()
    return {
        "close_file": has_file or has_images,
        "save_as": has_file,
        "save_selection": has_images and has_sel,
        "create_cbz": not has_file and has_images,
        "apply_save_cbz": has_file and st.modified and current_ext == ".cbz",
        # Convertir en CBZ : toute BD ouverte dans un autre format, modifiée ou non
        "apply_create_cbz": has_file and current_ext in CBZ_CONVERTIBLE_EXTS,
        "print_all": bool(print_available and has_images),
        "print_selection": bool(print_available and has_sel),
    }


def _populate_file_menu(menu: QMenu, callbacks: dict):
    menu.clear()
    st = callbacks.get('state') or _state_module.state

    states = file_command_states(st, callbacks.get("PRINT_AVAILABLE", False))

    _add_action(menu, _("menu.file_open"), callbacks.get("open_file"), "Ctrl+O")

    # Fichiers récents
    recent_files = callbacks["get_recent_files"]() if "get_recent_files" in callbacks else []
    recent_menu = _add_submenu(menu, _("context_menu.canvas_no_file.recent_files"),
                               enabled=bool(recent_files))
    if recent_files:
        for fp in recent_files:
            _add_action(recent_menu, os.path.basename(fp),
                        lambda checked=False, f=fp: callbacks["open_recent_file"](f))
        recent_menu.addSeparator()
        _add_action(recent_menu, _("context_menu.canvas_no_file.clear_history"),
                    callbacks.get("clear_recent_files"))

    _add_action(menu, _("menu.file_close"), callbacks.get("close_file"), "Ctrl+W",
                enabled=states["close_file"])
    menu.addSeparator()

    # Ctrl+S sur les trois premières commandes : une seule est possible à la
    # fois (SAVE_COMMANDS)
    _add_action(menu, _("labels.apply_save_cbz"), callbacks.get("apply_new_names"), "Ctrl+S",
                enabled=states["apply_save_cbz"])
    _add_action(menu, _("labels.apply_create_cbz"), callbacks.get("apply_new_names"), "Ctrl+S",
                enabled=states["apply_create_cbz"])
    _add_action(menu, _("buttons.create_cbz"), callbacks.get("create_cbz_from_images"), "Ctrl+S",
                enabled=states["create_cbz"])
    _add_action(menu, _("buttons.save_as"), callbacks.get("save_as_cbz"), "Ctrl+Shift+S",
                enabled=states["save_as"])
    menu.addSeparator()

    _add_action(menu, _("buttons.save_selection"), callbacks.get("save_selection_as_cbz"),
                enabled=states["save_selection"])
    _add_action(menu, _("buttons.save_to_folder"), callbacks.get("save_selection_to_folder"),
                enabled=states["save_selection"])
    menu.addSeparator()

    _add_action(menu, _("web.import_web_button"), callbacks.get("show_web_import_dialog"))
    scan_available = callbacks.get("scan_available", lambda: True)()
    _add_action(menu, _("scan.button"), callbacks.get("show_scan_dialog"), enabled=scan_available)
    scan_log_exists = callbacks.get("scan_log_exists", lambda: False)()
    _add_action(menu, _("scan.open_log"), callbacks.get("open_scan_log"), enabled=scan_log_exists)
    _add_action(menu, _("scan.reveal_log"), callbacks.get("reveal_scan_log"), enabled=scan_log_exists)
    menu.addSeparator()
    _add_action(menu, _("nfo.menu_item"), callbacks.get("show_nfo_dialog"),
                enabled=bool(st.images_data))
    # .nfo à modifier : le seul sélectionné, sinon le seul du document
    from modules.qt.entries import is_unreadable_file
    nfo_entries = [e for e in st.images_data
                   if not e.get("is_dir") and e.get("orig_name", "").lower().endswith(".nfo")]
    selected_nfos = [st.images_data[i] for i in sorted(st.selected_indices)
                     if i < len(st.images_data) and not st.images_data[i].get("is_dir")
                     and st.images_data[i].get("orig_name", "").lower().endswith(".nfo")]
    nfo_entry = (selected_nfos[0] if len(selected_nfos) == 1
                 else nfo_entries[0] if len(nfo_entries) == 1 else None)
    edit_nfo = callbacks.get("edit_nfo")
    nfo_busy = getattr(edit_nfo, "mv_blocked", None)
    can_edit_nfo = (nfo_entry is not None and edit_nfo is not None
                    and not is_unreadable_file(nfo_entry)
                    and not (nfo_busy is not None and nfo_busy()))
    _add_action(menu, _("nfo.menu_item_edit"),
                (lambda checked=False, e=nfo_entry: edit_nfo(e)) if can_edit_nfo else None,
                enabled=can_edit_nfo)
    menu.addSeparator()

    # Conversion en lot — actif seulement si canvas vide
    canvas_empty = not st.current_file and not st.images_data
    batch_menu = _add_submenu(menu, _("menu.batch_convert"), enabled=canvas_empty)
    # Groupages en tête et en gras : chacun enchaîne plusieurs des commandes
    # listées dessous
    for group in (
            _add_action(batch_menu, _("menu.batch_all_to_cbz"),
                        callbacks.get("batch_convert_all_to_cbz")),
            _add_action(batch_menu, _("menu.batch_page_clean"),
                        callbacks.get("batch_clean_comics"))):
        group.setFont(_get_current_font(9, bold=True))
    batch_menu.addSeparator()
    # Même ordre que la fenêtre des traitements par lot (batch_drop_dialog_qt)
    _add_action(batch_menu, _("menu.batch_check_extensions"), callbacks.get("batch_check_extensions"))
    batch_menu.addSeparator()
    _add_action(batch_menu, _("menu.batch_cbr_to_cbz"), callbacks.get("batch_convert_cbr_to_cbz"))
    _add_action(batch_menu, _("menu.batch_cb7_to_cbz"), callbacks.get("batch_convert_cb7_to_cbz"))
    _add_action(batch_menu, _("menu.batch_cbt_to_cbz"), callbacks.get("batch_convert_cbt_to_cbz"))
    _add_action(batch_menu, _("menu.batch_djvu_to_cbz"), callbacks.get("batch_convert_djvu_to_cbz"))
    _add_action(batch_menu, _("menu.batch_pdf_to_cbz"), callbacks.get("batch_convert_pdf_to_cbz"))
    _add_action(batch_menu, _("menu.batch_img_to_cbz"), callbacks.get("batch_convert_img_to_cbz"))
    batch_menu.addSeparator()
    _add_action(batch_menu, _("menu.batch_recompress"), callbacks.get("batch_recompress_cbz"))
    batch_menu.addSeparator()
    _add_action(batch_menu, _("menu.batch_page_tags"), callbacks.get("batch_remove_tags"))
    _add_action(batch_menu, _("menu.batch_page_size"), callbacks.get("batch_resize_pages"))
    _add_action(batch_menu, _("menu.batch_page_weight"), callbacks.get("batch_compress_pages"))
    menu.addSeparator()

    _add_action(menu, _("buttons.print_all"), callbacks.get("print_all"), "Ctrl+P",
                enabled=states["print_all"])
    _add_action(menu, _("buttons.print_selection"), callbacks.get("print_selection"),
                enabled=states["print_selection"])
    menu.addSeparator()

    _add_action(menu, _("context_menu.canvas.quit"), callbacks.get("on_window_close"), "Ctrl+Q")


def _populate_edit_menu(menu: QMenu, callbacks: dict):
    menu.clear()
    st = callbacks.get('state') or _state_module.state

    has_images = bool(st.images_data)
    has_sel    = bool(st.selected_indices)
    can_undo   = "can_undo" in callbacks and callbacks["can_undo"]()
    can_redo   = "can_redo" in callbacks and callbacks["can_redo"]()

    _add_action(menu, _("menu.undo"), callbacks.get("undo_action"), "Ctrl+Z", enabled=can_undo)
    _add_action(menu, _("menu.redo"), callbacks.get("redo_action"), "Ctrl+Y", enabled=can_redo)
    menu.addSeparator()

    _add_action(menu, _("buttons.cut"),  callbacks.get("cut_selected"),  "Ctrl+X", enabled=has_sel)
    _add_action(menu, _("buttons.copy"), callbacks.get("copy_selected"), "Ctrl+C", enabled=has_sel)
    _add_action(menu, _("menu.paste"), callbacks.get("paste_ctrl_v"), "Ctrl+V")
    _add_action(menu, _("context_menu.canvas_with_file.copy_archive"),
                callbacks.get("copy_archive_to_clipboard"), enabled=bool(st.current_file))
    _add_action(menu, _("menu.delete"), callbacks.get("delete_selected"), "Del", enabled=has_sel)
    menu.addSeparator()

    _add_action(menu, _("menu.select_all"), callbacks.get("select_all"), "Ctrl+A",
                enabled=has_images)
    _add_action(menu, _("menu.deselect"), callbacks.get("clear_selection"), "Escape",
                enabled=has_sel)
    _add_action(menu, _("menu.invert_selection"), callbacks.get("invert_selection"), "Ctrl+I",
                enabled=has_sel)
    menu.addSeparator()

    _add_action(menu, _("menu.refresh_mosaic"), callbacks.get("render_mosaic"), "F5",
                enabled=has_images)

    from modules.qt.duplicate_detection_qt import has_any_duplicate
    _add_action(menu, _("menu.show_duplicates"), callbacks.get("show_duplicates_window"),
                enabled=has_images and has_any_duplicate(st))


def _populate_images_menu(menu: QMenu, callbacks: dict):
    menu.clear()
    st = callbacks.get('state') or _state_module.state

    has_img_sel = bool(st.selected_indices) and any(
        st.images_data[i].get("is_image", False)
        for i in st.selected_indices if i < len(st.images_data)
    )
    single_sel = (len(st.selected_indices) == 1 and has_img_sel)
    multi_sel  = has_img_sel and len(st.selected_indices) >= 2
    can_join   = multi_sel and animations_joinable([
        st.images_data[i] for i in st.selected_indices
        if i < len(st.images_data) and st.images_data[i].get("is_image", False)
    ])
    single_entry = (st.images_data[next(iter(st.selected_indices))]
                    if single_sel and next(iter(st.selected_indices)) < len(st.images_data)
                    else None)
    is_corrupted = bool(single_entry and single_entry.get("is_corrupted"))
    is_animated  = bool(single_entry and single_entry.get("is_animated_gif")
                        and single_entry.get("extension", "").lower() == ".gif"
                        and not is_corrupted)
    gif_entries = [st.images_data[i] for i in sorted(st.selected_indices)
                   if i < len(st.images_data) and st.images_data[i].get("is_image", False)]
    can_create_gif = len(gif_entries) >= 2

    rot_menu = _add_submenu(menu, _("menu.rotation"), enabled=has_img_sel)
    _add_action(rot_menu, _("context_menu.image.rotate_right"),  callbacks.get("rotate_selected_right"))
    _add_action(rot_menu, _("context_menu.image.rotate_left"),   callbacks.get("rotate_selected_left"))
    _add_action(rot_menu, _("context_menu.image.mirror"),        callbacks.get("flip_selected_horizontal"))
    _add_action(rot_menu, _("context_menu.image.mirror_vertical"), callbacks.get("flip_selected_vertical"))

    _add_action(menu, _("context_menu.image.reduce_size"), callbacks.get("reduce_selected_images_size"),
                enabled=has_img_sel)
    _add_action(menu, _("context_menu.image.straighten_auto"), callbacks.get("deskew_selected"),
                enabled=has_img_sel)
    _add_action(menu, _("context_menu.image.read_macro"), callbacks.get("read_macro_selected"),
                enabled=has_img_sel)
    menu.addSeparator()

    _add_action(menu, _("context_menu.image.convert"), callbacks.get("convert_selected_images"),
                enabled=has_img_sel)
    menu.addSeparator()

    # Type de page (attributs Type et DoublePage de <Page> du ComicInfo.xml)
    from modules.qt.comic_info import page_types_editable, selected_page_entries
    set_marks = callbacks.get("set_page_marks")
    marked_pages = selected_page_entries(st)
    marks_busy = getattr(set_marks, "mv_blocked", None)
    can_mark = (set_marks is not None and bool(marked_pages) and page_types_editable(st)
                and not (marks_busy is not None and marks_busy()))
    type_menu = _add_submenu(menu, _("menu.page_type"), enabled=can_mark)
    if can_mark:
        populate_page_type_menu(type_menu, st, marked_pages, set_marks)
    menu.addSeparator()

    # Tag : page que le lot de suppression des tags cherchera dans d'autres BD.
    # Sans rapport avec le type de page, qu'elle ne change pas
    _add_action(menu, _("menu.add_page_tags"), callbacks.get("add_page_tags"),
                enabled=any(e.get("bytes") and not e.get("is_corrupted") for e in marked_pages))
    menu.addSeparator()

    _add_action(menu, _("context_menu.image.join"),  callbacks.get("open_merge_window"),
                enabled=can_join)
    _add_action(menu, _("context_menu.image.split"), callbacks.get("split_page"),
                enabled=single_sel and not is_corrupted)
    menu.addSeparator()

    _add_action(menu, _("context_menu.image.create_animated_gif"),
                (lambda checked=False, e=gif_entries: callbacks["show_animated_gif_dialog"](e))
                if can_create_gif else None,
                enabled=can_create_gif)
    _add_action(menu, _("context_menu.image.edit_animated_gif"),
                (lambda checked=False, e=single_entry: callbacks["show_animated_gif_dialog"](e))
                if is_animated else None,
                enabled=is_animated)
    # Pas d'icône tant que la BD a des dossiers (comme la renumérotation)
    has_subdir = callbacks.get("has_subdirectory_structure", lambda: False)()
    _add_action(menu, _("context_menu.image.create_ico"), callbacks.get("create_ico_from_selected"),
                enabled=single_sel and not is_corrupted and not has_subdir)
    menu.addSeparator()

    _add_action(menu, _("context_menu.image.corrupted_replace"),
                (lambda checked=False, idx=next(iter(st.selected_indices))
                 if st.selected_indices else 0:
                 callbacks["replace_corrupted_image"](idx))
                if is_corrupted else None,
                enabled=is_corrupted)
    _add_action(menu, _("context_menu.image.corrupted_delete"),
                callbacks.get("delete_selected"), enabled=is_corrupted)


_ALL_PAGES_MARK = "✓ "            # coche, comme la langue courante (menu des langues)
_NO_MARK = "   "


def _page_mark_label(label, count, total):
    """Libellé d'un type ou de la double page selon les pages sélectionnées :
    coché si toutes l'ont, suivi de « (2 sur 5) » si une partie seulement
    l'a, sans marque sinon."""
    if count and count == total:
        return _ALL_PAGES_MARK + label
    if count:
        return _NO_MARK + _translate("menu.page_type_some", label=label, count=count, total=total)
    return _NO_MARK + label


def populate_page_type_menu(menu: QMenu, state, entries, apply_fn, enabled: bool = True):
    """Contenu du menu « Type de page » pour les pages `entries` : les types
    de la norme ComicInfo (✓ toutes les pages l'ont, « (2 sur 5) » une
    partie), la double page, puis l'effacement. apply_fn(page_type=…,
    double_page=…) applique le choix à toutes ces pages. Un type que toutes
    ont déjà leur est retiré. Utilisé par le menu Images (sélection de la
    mosaïque) et par le tableau Pages de l'onglet Métadonnées (lignes
    sélectionnées)."""
    from modules.qt.comic_info import PAGE_TYPES, page_marks_summary
    types, doubles = page_marks_summary(state, entries)
    total = len(entries)
    for page_type in PAGE_TYPES:
        count = types.get(page_type, 0)
        _add_action(menu, _page_mark_label(_(f"metadata.page_types.{page_type}"), count, total),
                    lambda checked=False, t=page_type, off=(count == total):
                        apply_fn(page_type="" if off else t),
                    enabled=enabled)
    menu.addSeparator()
    _add_action(menu, _page_mark_label(_("menu.page_type_double"), doubles, total),
                lambda checked=False, on=(doubles != total): apply_fn(double_page=on),
                enabled=enabled)
    menu.addSeparator()
    _add_action(menu, _NO_MARK + _("menu.page_type_clear"),
                lambda checked=False: apply_fn(page_type="", double_page=False),
                enabled=enabled and (bool(types) or doubles > 0))


def _populate_archives_menu(menu: QMenu, callbacks: dict):
    menu.clear()
    st = callbacks.get('state') or _state_module.state

    has_images = bool(st.images_data)
    has_subdir = has_images and "has_subdirectory_structure" in callbacks and callbacks["has_subdirectory_structure"]()
    can_renumber = st.needs_renumbering and not has_subdir

    _add_action(menu, _("context_menu.image.renumber_auto"),   callbacks.get("renumber_pages_auto"),   enabled=can_renumber)
    _add_action(menu, _("context_menu.image.renumber_simple"), callbacks.get("renumber_pages"),        enabled=can_renumber)
    menu.addSeparator()

    menu.addSeparator()

    # images_data est toujours la liste complète du document (la navigation
    # dans les sous-dossiers ne filtre que l'affichage)
    all_data = st.images_data
    can_flatten = (any(e.get("is_dir") for e in all_data)
                   or any("/" in e.get("orig_name", "") and not e.get("is_dir") for e in all_data))
    _add_action(menu, _("context_menu.canvas_with_file.flatten"),
                callbacks.get("flatten_directories"), enabled=can_flatten)
    menu.addSeparator()

    sort_menu = _add_submenu(menu, _("menu.sort"), enabled=has_images)
    for key, label_key in [
        ("name",       "sort_menu.sort_name"),
        ("type",       "sort_menu.sort_type"),
        ("weight",     "sort_menu.sort_size"),
        ("width",      "sort_menu.sort_width"),
        ("height",     "sort_menu.sort_height"),
        ("resolution", "sort_menu.sort_resolution"),
        ("dpi",        "sort_menu.sort_dpi"),
    ]:
        _add_action(sort_menu, _(label_key),
                    lambda checked=False, k=key: callbacks["sort_images"](k)
                    if "sort_images" in callbacks else None)
    menu.addSeparator()

    # Active même sans tag enregistré : la commande dit alors comment en ajouter
    _add_action(menu, _("menu.find_page_tags"), callbacks.get("find_page_tags"),
                enabled=has_images)
    menu.addSeparator()

    from modules.qt.config_manager import get_config_manager
    cfg = get_config_manager()
    has_bookmark_for_current = bool(
        st.current_file and cfg and cfg.get_bookmark(st.current_file) is not None
    )
    has_any_bookmark = bool(cfg and cfg.has_any_bookmark())
    bookmarks_on = bool(callbacks.get("get_bookmarks_enabled", lambda: False)())
    _add_action(menu, _("context_menu.canvas_with_file.bookmarks_disable" if bookmarks_on
                        else "context_menu.canvas_with_file.bookmarks_enable"),
                callbacks.get("toggle_bookmarks_enabled"))
    _add_action(menu, _("context_menu.canvas_with_file.delete_bookmark"),
                callbacks.get("delete_bookmark"), enabled=has_bookmark_for_current)
    _add_action(menu, _("context_menu.canvas_with_file.delete_all_bookmarks"),
                callbacks.get("delete_all_bookmarks"), enabled=has_any_bookmark)
    menu.addSeparator()

    # Mêmes cas que PanelWidget._zip_indicator_clicked : rien à faire sans page,
    # ni pour un CBZ non compressé quand le taux par défaut est 0
    is_cbz = bool(st.current_file) and os.path.splitext(st.current_file)[1].lower() == ".cbz"
    zip_level = callbacks.get("get_zip_compression_level", lambda: 0)()
    can_recompress = has_images and not (
        is_cbz and st.zip_compression_state == "stored" and zip_level <= 0)
    _add_action(menu, _("menu.zip_recompress_default"), callbacks.get("recompress_to_default"),
                enabled=can_recompress)
    _add_action(menu, _("menu.zip_compression"), callbacks.get("open_zip_compression_dialog"))


def _populate_language_menu(menu: QMenu, callbacks: dict):
    """Reproduit _build_language_menu de menubar.py."""
    menu.clear()

    piqad_codes    = {'tlh-piqad'}
    tengwar_codes  = {'sjn-tengwar', 'qya-tengwar'}
    fictional_codes = {'tlh', 'tlh-piqad', 'sjn', 'sjn-tengwar', 'qya', 'qya-tengwar'}

    languages    = callbacks['get_languages']() if 'get_languages' in callbacks else []
    current_lang = callbacks['get_current_language']() if 'get_current_language' in callbacks else ''
    change_fn    = callbacks.get('change_language')

    fm = callbacks['get_font_manager']() if 'get_font_manager' in callbacks else None
    piqad_font   = fm.get_piqad_font(9)   if fm else None
    tengwar_font = fm.get_tengwar_font(9) if fm else None

    translated = _LANGUAGE_NAMES.get(current_lang, _LANGUAGE_NAMES.get("en", {}))

    # En-tête "Langues réelles" (non cliquable)
    hdr_real = QAction(_("menu.language_real"), menu)
    hdr_real.setFont(_get_current_font(9))
    hdr_real.setEnabled(False)
    menu.addAction(hdr_real)

    from PySide6.QtGui import QFont as _QFont

    def _make_lang_action(code, display, base_font, is_current, parent_menu):
        label = ("\u2713\u00a0" if is_current else "\u00a0\u00a0\u00a0") + display
        act = QAction(label, parent_menu)
        act.setFont(base_font)
        if change_fn and code:
            act.triggered.connect(lambda checked=False, c=code: change_fn(c))
        return act

    for code, name, _font_family in languages:
        if code not in fictional_codes:
            display = translated.get(code, name)
            menu.addAction(_make_lang_action(code, display, _get_current_font(9),
                                             code == current_lang, menu))

    menu.addSeparator()

    # En-tête "Langues fictives" (non cliquable)
    hdr_fic = QAction(_("menu.language_fictional"), menu)
    hdr_fic.setFont(_get_current_font(9))
    hdr_fic.setEnabled(False)
    menu.addAction(hdr_fic)

    for code, name, _font_family in languages:
        if code in fictional_codes:
            display = translated.get(code, name)
            if code in piqad_codes and piqad_font:
                base_font = piqad_font
            elif code in tengwar_codes and tengwar_font:
                base_font = tengwar_font
            else:
                base_font = _get_current_font(9)
            menu.addAction(_make_lang_action(code, display, base_font,
                                             code == current_lang, menu))


def _populate_metadata_menu(menu: QMenu, callbacks: dict):
    menu.clear()
    st = callbacks.get('state') or _state_module.state
    has_file = bool(st.current_file)
    canvas_empty = not st.current_file and not st.images_data
    _add_action(menu, _("comicvine.tooltip"), callbacks.get("fetch_metadata"), enabled=has_file)
    _add_action(menu, _("buttons.batch_metadata"), callbacks.get("batch_metadata"), enabled=canvas_empty)
    menu.addSeparator()
    # Créer / Modifier ComicInfo.xml
    if not has_file:
        _add_action(menu, _("comicvine.create_comicinfo"), None, enabled=False)
    else:
        from modules.qt.comic_info import has_comic_info_entry
        if not has_comic_info_entry(st):
            _add_action(menu, _("comicvine.create_comicinfo"), callbacks.get("edit_comicinfo"), enabled=True)
        else:
            _add_action(menu, _("comicvine.edit_comicinfo"), callbacks.get("edit_comicinfo"), enabled=True)
    menu.addSeparator()
    _add_action(menu, _("comicvine.change_api_key"), callbacks.get("change_apikey"))
    menu.addSeparator()
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtCore import QUrl
    _add_action(menu, "ComicVine",
                lambda: QDesktopServices.openUrl(QUrl("https://comicvine.gamespot.com/")))
    _add_action(menu, "ComicVine Scraper",
                lambda: QDesktopServices.openUrl(QUrl("https://github.com/cbanack/comic-vine-scraper")))


def _populate_library_menu(menu: QMenu, callbacks: dict):
    menu.clear()
    open_lib = callbacks.get("open_library")

    # Ouvrir la fenêtre bibliothèque
    from modules.qt.localization import _ as _loc
    act_open = QAction(_loc("library.menu_label"), menu)
    if open_lib:
        act_open.triggered.connect(open_lib)
    menu.addAction(act_open)
    menu.addSeparator()

    # Bases de données récentes
    from modules.qt.recent_dbs import get_recent_dbs, clear_recent_dbs
    recent_dbs = get_recent_dbs()
    recent_db_menu = QMenu(_loc("library.db_recent"), menu)
    recent_db_menu.setEnabled(bool(recent_dbs))
    if recent_dbs:
        import os as _os
        for fp in recent_dbs:
            act = QAction(_os.path.basename(fp), recent_db_menu)
            if not _os.path.exists(fp):
                act.setEnabled(False)
            else:
                def _open_db(checked=False, p=fp):
                    from modules.qt.library_window import open_library_window, _library_window as _lw
                    lib = open_library_window()
                    if lib:
                        lib._action_open_db(p)
                act.triggered.connect(_open_db)
            recent_db_menu.addAction(act)
        recent_db_menu.addSeparator()
        def _clear_recent():
            clear_recent_dbs()
            from modules.qt.library_window import _library_window as _lw
            if _lw:
                _lw._update_toolbar_visibility()
        recent_db_menu.addAction(_loc("library.db_recent_clear"), _clear_recent)
    menu.addMenu(recent_db_menu)
    menu.addSeparator()

    # Actions de gestion de la base de données, directement dans ce menu
    from modules.qt.library_window import _library_window
    if _library_window is not None:
        # build_db_menu reflète l'état réel (self._db, self._is_loading()),
        # indépendant de la visibilité de la fenêtre — y compris quand elle a
        # été cachée par la croix (_prewarmed=True dans ce cas aussi, mais la
        # DB peut très bien être encore ouverte en arrière-plan).
        _library_window.build_db_menu(menu, callbacks.get("get_panel", lambda: None)())
    else:
        def _open_then(action_name):
            from modules.qt.library_window import open_library_window
            open_library_window()
            from modules.qt.library_window import _library_window as lw
            if lw:
                QTimer = __import__('PySide6.QtCore', fromlist=['QTimer']).QTimer
                QTimer.singleShot(0, getattr(lw, action_name))

        def _open_db():
            # Fenêtre créée sans être affichée : _menu_open_db ne l'affiche
            # qu'une fois le fichier choisi.
            from modules.qt.library_window import open_library_window
            open_library_window(prewarm=True)
            from modules.qt.library_window import _library_window as lw
            if lw:
                lw._menu_open_db()

        for key in ('library.db_new', 'library.db_open'):
            act = QAction(_loc(key), menu)
            if key == 'library.db_new':
                act.triggered.connect(lambda: _open_then('_action_new_db'))
            elif key == 'library.db_open':
                act.triggered.connect(_open_db)
            menu.addAction(act)
        # Même disposition que build_db_menu, actions grisées faute de base ouverte
        for key in ('library.db_close', None, 'library.db_rename', 'library.db_add_directory',
                    'library.db_edit_master', None, 'library.db_scan',
                    'library.db_open_explorer', None, 'library.db_delete'):
            if key is None:
                menu.addSeparator()
                continue
            act = QAction(_loc(key), menu)
            act.setEnabled(False)
            menu.addAction(act)


def _populate_system_menu(menu: QMenu, callbacks: dict):
    menu.clear()

    # Langues (sous-menu, reproduit _build_language_menu de menubar.py)
    lang_menu = _add_submenu(menu, _("menu.language"))
    _populate_language_menu(lang_menu, callbacks)
    menu.addSeparator()

    thumb_size = callbacks["get_thumb_size"]() if "get_thumb_size" in callbacks else 1
    min_font   = callbacks.get("MIN_FONT_SIZE_OFFSET", -3)
    max_font   = callbacks.get("MAX_FONT_SIZE_OFFSET", 5)
    font_off   = callbacks["get_font_size_offset"]() if "get_font_size_offset" in callbacks else 0
    is_fs      = callbacks["get_is_fullscreen"]() if "get_is_fullscreen" in callbacks else False
    dark_mode  = callbacks["get_dark_mode"]() if "get_dark_mode" in callbacks else False

    _add_action(menu, _("context_menu.canvas_with_file.decrease_thumbs"),
                callbacks.get("decrease_thumb_size"), enabled=thumb_size > 0)
    _add_action(menu, _("context_menu.canvas_with_file.increase_thumbs"),
                callbacks.get("increase_thumb_size"), enabled=thumb_size < 2)
    menu.addSeparator()

    theme_label = (_("context_menu.canvas_with_file.theme_light") if dark_mode
                   else _("context_menu.canvas_with_file.theme_dark"))
    _add_action(menu, theme_label, callbacks.get("toggle_theme"))
    menu.addSeparator()

    _add_action(menu, _("menu.decrease_font"), callbacks.get("decrease_font_size"),
                enabled=font_off > min_font)
    _add_action(menu, _("menu.increase_font"), callbacks.get("increase_font_size"),
                enabled=font_off < max_font)
    menu.addSeparator()

    fs_label = (_("context_menu.canvas_with_file.fullscreen_exit") if is_fs
                else _("context_menu.canvas_with_file.fullscreen"))
    _add_action(menu, fs_label, callbacks.get("toggle_fullscreen"), "F11")
    split_active = callbacks.get("get_split_active", lambda: False)()
    split_label = (_("buttons.unsplit_ui") if split_active else _("buttons.split_ui"))
    _add_action(menu, split_label, callbacks.get("toggle_split_ui"))
    menu.addSeparator()

    _add_action(menu, _("menu.page_tags"), callbacks.get("show_page_tags"))
    menu.addSeparator()

    # Vignettes de BD dans l'Explorateur : entrées selon leur état
    # (explorer_thumbnails_qt.menu_entries), grisées pendant une commande
    thumbnail_entries = callbacks.get("get_explorer_thumbnail_entries", lambda: [])()
    if thumbnail_entries:
        thumbnails_busy = callbacks.get("get_explorer_thumbnails_running", lambda: False)()
        run_thumbnails = callbacks.get("run_explorer_thumbnails")
        for label_key, action in thumbnail_entries:
            _add_action(menu, _(label_key),
                        (lambda checked=False, a=action: run_thumbnails(a)) if run_thumbnails else None,
                        enabled=not thumbnails_busy)
        menu.addSeparator()

    maintenance_menu = _add_submenu(menu, _("menu.maintenance"))
    _add_action(maintenance_menu, _("help.config_clear_config"), callbacks.get("clear_config_file"))
    _add_action(maintenance_menu, _("help.config_open_config_folder"), callbacks.get("open_config_folder"))
    maintenance_menu.addSeparator()
    _add_action(maintenance_menu, _("help.config_clear_temp"), callbacks.get("clear_temp_files"))
    _add_action(maintenance_menu, _("help.config_clear_recent"), callbacks.get("clear_recent_files_about"))
    _add_action(maintenance_menu, _("help.config_clear_clipboard"), callbacks.get("clear_clipboard_files"))
    _add_action(maintenance_menu, _("help.config_open_temp_folder"), callbacks.get("open_temp_folder"))
    maintenance_menu.addSeparator()
    _add_action(maintenance_menu, _("menu.export_piqad_font"), callbacks.get("export_piqad_font"))
    _add_action(maintenance_menu, _("menu.export_tengwar_fonts"), callbacks.get("export_tengwar_fonts"))
    _add_action(maintenance_menu, _("help.icons_save_all"), callbacks.get("save_all_icons"))
    _add_action(menu, _("context_menu.canvas.reset_label"), callbacks.get("reset_settings"))


def _populate_about_menu(menu: QMenu, callbacks: dict):
    menu.clear()

    _add_action(menu, _("context_menu.canvas_with_file.help"), callbacks.get("show_user_guide"),
                "F1")
    menu.addSeparator()

    _add_action(menu, _("menu.webpage"),              callbacks.get("open_webpage"))
    _add_action(menu, _("menu.view_on_github"),       callbacks.get("open_github"))

    latest = callbacks.get("_update_latest")
    if latest:
        label = _("updates.menu_update_available").replace("{latest}", latest)
        action = _add_action(menu, label, callbacks.get("check_for_updates"))
        if action:
            font = _get_current_font(9, bold=True)
            action.setFont(font)
    else:
        _add_action(menu, _("menu.check_for_updates"), callbacks.get("check_for_updates"))
    _add_action(menu, _("menu.show_changelog"), callbacks.get("show_changelog"))
    _add_action(menu, _("menu.show_error_log"), callbacks.get("show_error_log"))
    menu.addSeparator()

    _add_action(menu, _("donation.menu_label"),    callbacks.get("show_donation_dialog"))
    _add_action(menu, _("mail.menu_label"),         callbacks.get("open_mail"))
    _add_action(menu, _("mail.copy_address"),       callbacks.get("copy_mail_address"))
    _add_action(menu, _("menu.show_distillat"),    callbacks.get("show_distillat_dialog"))
    menu.addSeparator()

    _add_action(menu, "\u00a9 Bruno Aublet 2025-2026", callbacks.get("show_license_dialog"))

    lic_menu = _add_submenu(menu, _("labels.licenses_button"))
    _add_action(lic_menu, _("labels.license_gpl_full"),   callbacks.get("show_full_gpl_license"))
    lic_menu.addSeparator()
    _add_action(lic_menu, _("labels.license_unrar_full"), callbacks.get("show_full_unrar_license"))
    _add_action(lic_menu, _("labels.license_7zip_full"),  callbacks.get("show_full_7zip_license"))
    _add_action(lic_menu, _("labels.license_miniz_full"), callbacks.get("show_full_miniz_license"))
    _add_action(lic_menu, _("labels.license_djvu_rs_full"), callbacks.get("show_full_djvu_rs_license"))
    lic_menu.addSeparator()
    _add_action(lic_menu, _("labels.license_piqad_full"),   callbacks.get("show_full_piqad_license"))
    _add_action(lic_menu, _("labels.license_tengwar_full"), callbacks.get("show_full_tengwar_license"))


class _MenuBarExtButtonRepositioner(QObject):
    """Recolle le bouton d'extension natif (…) juste après le dernier menu
    visible, au lieu du bord droit où Qt le replace en dur à chaque
    updateGeometries() — d'où l'event filter : chaque déplacement imposé par
    Qt est immédiatement corrigé (le move() correctif redéclenche le filtre,
    qui recalcule la même position et ne bouge plus : pas de récursion)."""

    def __init__(self, menubar: QMenuBar, ext_btn: QToolButton):
        super().__init__(menubar)
        self._mb = menubar
        self._btn = ext_btn

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Move, QEvent.Resize, QEvent.Show):
            self._reposition()
        return False

    def _reposition(self):
        mb, btn = self._mb, self._btn
        if not btn.isVisible():
            return
        # Réplique le calcul de visibilité de QMenuBarPrivate::updateGeometries :
        # un menu est replié si son rect dépasse la zone utile (largeur de la
        # barre moins la marge de panneau et la largeur du bouton d'extension).
        hmargin = mb.style().pixelMetric(QStyle.PM_MenuBarPanelWidth, None, mb)
        limit = mb.width() - 1 - hmargin - btn.width()
        last_right = -1
        for act in mb.actions():
            r = mb.actionGeometry(act)
            if r.isValid() and r.right() <= limit:
                last_right = max(last_right, r.right())
        if last_right < 0:
            return  # aucun menu visible : laisser la position choisie par Qt
        x = min(last_right + 2, limit + 1)
        if btn.x() != x:
            btn.move(x, btn.y())


# ═══════════════════════════════════════════════════════════════════════════════
# Point d'entrée
# ═══════════════════════════════════════════════════════════════════════════════
def bar_menus():
    """Les 8 menus de la barre, dans leur ordre : (titre traduit, fonction qui
    le peuple). Repris tels quels en sous-menus par le clic droit sur une zone
    vide de la mosaïque (context_menus_qt.show_canvas_context_menu)."""
    return [
        (_("menu.file"),     _populate_file_menu),
        (_("menu.edit"),     _populate_edit_menu),
        (_("menu.images"),   _populate_images_menu),
        (_("menu.archives"),   _populate_archives_menu),
        (_("comicvine.menu_label"), _populate_metadata_menu),
        (_("library.menu_title"),  _populate_library_menu),
        (_("menu.system"),   _populate_system_menu),
        (_("menu.about"),    _populate_about_menu),
    ]


def build_menubar(window, callbacks: dict, menubar: "QMenuBar | None" = None) -> "QMenuBar":
    """
    Peuple la QMenuBar fournie (ou window.menuBar() par défaut).
    Les menus se reconstruisent à chaque ouverture via aboutToShow.
    """
    mb = menubar if menubar is not None else window.menuBar()
    # clear() retire les entrées sans détruire les menus : chaque
    # reconstruction (changement de langue, fermeture d'un comic…) laisserait
    # vivants les menus précédents, que Qt doit ensuite restyler à chaque
    # changement de thème.
    _delete_submenus(mb)
    mb.clear()

    menus = bar_menus()

    font = _get_current_font(9)
    mb.setFont(font)
    mb.setStyleSheet(f'QMenuBar {{ font-family: "{font.family()}"; font-size: {font.pointSize()}pt; }}')
    mb.update()

    # ── Entrée chevron : rabat/déploie la colonne d'icônes ────────────────────
    toggle_toolbar = callbacks.get("toggle_toolbar")
    get_toolbar_visible = callbacks.get("get_toolbar_visible", lambda: True)
    sidebar_action = QAction("«" if get_toolbar_visible() else "»", mb)
    sidebar_action.setFont(font)
    def _on_sidebar_toggle():
        if toggle_toolbar:
            toggle_toolbar()
        sidebar_action.setText("«" if get_toolbar_visible() else "»")
    sidebar_action.triggered.connect(_on_sidebar_toggle)
    mb.addAction(sidebar_action)
    # Expose un callable pour mettre à jour le chevron sans passer par triggered
    mb._update_sidebar_chevron = lambda: sidebar_action.setText("«" if get_toolbar_visible() else "»")

    for title, populate_fn in menus:
        menu = mb.addMenu(title)
        menu.setFont(font)
        menu.setStyleSheet(f'QMenu {{ font-family: "{font.family()}"; font-size: {font.pointSize()}pt; }}')
        menu.menuAction().setFont(font)
        def make_handler(m, fn):
            def handler():
                # Le menu est repeuplé à chaque ouverture : ses sous-menus de
                # l'ouverture précédente sont détruits, menu.clear() ne le
                # fait pas.
                _delete_submenus(m)
                fn(m, callbacks)
            return handler
        menu.aboutToShow.connect(make_handler(menu, populate_fn))

    # ── Entrée chevron : affiche/masque la minimap (extrême droite, sens inversé) ──
    toggle_minimap = callbacks.get("toggle_minimap")
    get_minimap_visible = callbacks.get("get_minimap_visible", lambda: False)
    minimap_action = QAction("»" if get_minimap_visible() else "«", mb)
    minimap_action.setFont(font)
    def _on_minimap_toggle():
        if toggle_minimap:
            toggle_minimap()
        minimap_action.setText("»" if get_minimap_visible() else "«")
    minimap_action.triggered.connect(_on_minimap_toggle)
    mb.addAction(minimap_action)
    # Expose un callable pour mettre à jour le chevron sans passer par triggered
    mb._update_minimap_chevron = lambda: minimap_action.setText("»" if get_minimap_visible() else "«")

    # ── Bouton d'extension natif de la QMenuBar (repli des menus quand la barre
    # est trop étroite) : Qt y dessine une flèche « » » qui se confond avec les
    # chevrons colonne d'icônes / minimap ci-dessus → on la remplace par « … ».
    ext_btn = mb.findChild(QToolButton, "qt_menubar_ext_button")
    if ext_btn is not None:
        ext_btn.setIcon(QIcon())
        ext_btn.setToolButtonStyle(Qt.ToolButtonTextOnly)
        ext_btn.setText("…")
        ext_btn.setFont(font)
        # build_menubar est rejouée à chaque changement de langue sur la même
        # QMenuBar : n'installer le repositionneur qu'une seule fois.
        if getattr(mb, "_ext_btn_repositioner", None) is None:
            mb._ext_btn_repositioner = _MenuBarExtButtonRepositioner(mb, ext_btn)
            ext_btn.installEventFilter(mb._ext_btn_repositioner)

    return mb
