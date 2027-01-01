<img src="Screenshots/social_preview.png" alt="MosaicView" width="100%">

![Version](https://img.shields.io/github/v/tag/Bruno-Aublet/MosaicView?label=version) ![License](https://img.shields.io/badge/license-GPLv3-green) ![Platform](https://img.shields.io/badge/platform-Windows-lightgrey)

🌐 [https://bruno-aublet.github.io/MosaicView/](https://bruno-aublet.github.io/MosaicView/)

**MosaicView** is a Windows desktop application for preparing, organizing, and processing image collections, with a particular focus on digital comics (CBZ, CBR, CB7, CBT, PDF, EPUB, MOBI, AZW3, DjVu).

Its visual mosaic workspace lets you work directly with the pages contained in comic archives and other image-based documents: organize them, edit them, convert them, extract or assemble pages, manage metadata, and process multiple files at once. No manual extraction required.

> **MosaicView is not a comic reading app.** It is a tool for easily managing your digital comic files, with an integrated viewer to inspect and edit their pages.

It is designed for comic, manga, and BD readers who want to organize, clean up, modify, and prepare their files quickly and intuitively.

This is my first application, and I hope you’ll like it. I have absolutely no programming knowledge. None, zero, nada. I built MosaicView with the help of Claude Code. Yes, I used an AI to write this program. You can hate me if it makes you feel better.

<a href="Screenshots/001.png"><img src="Screenshots/001.png" width="100%"></a>

---

## What makes MosaicView different?

Most archive-based comic tools hide the pages inside the archive. MosaicView puts the pages themselves at the center of the interface.

Open an archive and its pages fill the window as thumbnails. You can see the entire comic at a glance and manipulate the pages directly:

- Drag pages to reorder them.
- Drop files into the mosaic to add them.
- Rename pages directly.
- Delete unwanted pages.
- Move pages between two archives.
- Select and modify multiple pages at once.

There is no need to manually extract an archive before working on it.

---

> ⚠️ **Active development** — features are being added regularly.

## 💬 Feedback wanted

I'd love to hear from you: what works, what doesn't, what's missing, what's confusing. This project only gets better with real feedback from real users.

Translations were done by AI and are naturally error-prone, so any help spotting and fixing mistakes is very welcome. Don't hesitate to tell me what's wrong.

I obviously haven't been able to test the scan feature with every scanner out there. If it fails with yours, please get in touch and/or send me the logs. The app will guide you through sending them.

- **Bug reports** → [GitHub Issues](https://github.com/Bruno-Aublet/MosaicView/issues)
- **Ideas, suggestions, general feedback** → [GitHub Discussions](https://github.com/Bruno-Aublet/MosaicView/discussions)
- **Anything else** <img src="icons/mail.png" width="16"> → <a href="&#109;&#97;&#105;&#108;&#116;&#111;&#58;&#109;&#111;&#115;&#97;&#105;&#99;&#118;&#105;&#101;&#119;&#49;&#57;&#54;&#57;&#64;&#103;&#109;&#97;&#105;&#108;&#46;&#99;&#111;&#109;&#63;&#115;&#117;&#98;&#106;&#101;&#99;&#116;&#61;&#77;&#111;&#115;&#97;&#105;&#99;&#86;&#105;&#101;&#119;">Contact</a>

---

## The Mosaic View

Everything is designed to be handled directly in the mosaic. The goal was to make it feel like something you can figure out without reading the docs.

Thumbnail size is adjustable (3 sizes), via the slider or Ctrl+scroll wheel directly on the mosaic. The interface comes in light and dark themes. A fullscreen mode is also available. All operations are performed **directly on the archive**: no manual extraction required.

### Two-panel workspace

The window can be split into two independent panels side by side.

Each panel has:

- its own archive;
- its own undo/redo history;
- its own toolbar.

The divider between the panels can be resized freely.

Pages can also be dragged directly from one panel to the other, making it possible to move pages from one archive to another.

<p>
  <a href="Screenshots/010.png"><img src="Screenshots/010.png" width="48%"></a>
  <a href="Screenshots/011.png"><img src="Screenshots/011.png" width="48%"></a>
</p>

### Icon panel

The icon panel on the left is entirely optional. It can be hidden if you prefer a cleaner interface. When visible, it is fully customizable: you can adjust its width, choose which icons appear in it, change their size, and rearrange them freely within the column.

[![Icon panel](Screenshots/005.png)](Screenshots/005.png)

---

## Supported formats

| Format | Read | Write |
|--------|------|-------|
| CBZ (ZIP) | ✅ | ✅ |
| CBR (RAR) | ✅ | — |
| CB7 (7-Zip) | ✅ | — |
| CBT (TAR) | ✅ | — |
| PDF | ✅ | — |
| EPUB | ✅ (images only) | — |
| MOBI / AZW3 (.mobi, .azw, .azw3, .prc) | ✅ (images only, not DRM-protected) | — |
| DjVu (.djvu, .djv) | ✅ (pages converted to lossless PNG: 1-bit for black-and-white pages) | — |

CBR, CB7, CBT, PDF, MOBI, AZW3 and DjVu files are always exported as CBZ after editing. This is a deliberate choice: the ZIP engine is free and open, while RAR is proprietary, and 7-Zip and TAR are rarely used in practice for comics.

MosaicView also detects misnamed archives (e.g. a CBZ file saved with a CBR extension) and offers to rename them automatically.

MosaicView also accepts loose image files (dragged individually or as a folder), in the following formats: JPG, PNG, GIF, WebP, AVIF, BMP, TIFF, ICO, JFIF.

Pages selected in the mosaic can be converted to another image format (PNG, JPEG, WebP, AVIF, BMP, TIFF, still or animated GIF), with adjustable quality for JPEG, WebP and AVIF, or a maximum file size per page (in KB or MB; double pages get twice that size, triple pages three times, and so on); the converted images are added next to the originals, which you can then keep or delete. For JPEG, WebP and AVIF, a preview shows a page before and after compression, side by side.

---

## Languages

MosaicView is fully translated into **40 languages**, including English, French, German, Spanish, Japanese, Chinese, Arabic, and many more.

The interface language is detected automatically from your system settings.

For the adventurous, the interface is also available in **Klingon** and **Elvish** (Quenya and Sindarin) — each in two versions: Latin transliteration and native script.

<p>
  <a href="Screenshots/002.png"><img src="Screenshots/002.png" width="32%"></a>
  <a href="Screenshots/003.png"><img src="Screenshots/003.png" width="32%"></a>
  <a href="Screenshots/004.png"><img src="Screenshots/004.png" width="32%"></a>
</p>

---

## Features

### Page management

- **Mosaic view** — browse all pages of an archive at a glance, as thumbnails
- **Undo / Redo** — every operation is reversible
- **Reorder pages** — drag and drop pages into the right order directly in the mosaic
- **Rename pages** — edit filenames inline, without extracting anything
- **Delete pages** — remove unwanted pages in one click
- **Sort pages** — sort all pages by name, file type, file size, width, height, resolution, or DPI
- **Renumber pages** — three modes: simple sequential renumbering (01, 02, 03…), smart renumbering that detects double-page spreads by their aspect ratio and generates compound names (01-02, 03, 04-05…), or OFF to keep original filenames untouched. The active mode is shown in a clickable status bar indicator and is remembered between sessions.
- **Flatten subdirectories** — some archives store pages in a subfolder structure; this flattens everything to the root level in one click, with automatic conflict resolution if two files share the same name
- **Corrupted page detection** — unreadable or damaged pages are flagged visually in the mosaic
- **Duplicate page detection** — pages with strictly identical content (a common side effect of scanning or merging errors) are flagged with a badge in the mosaic. "Manage duplicates" (menu bar, right-click on the mosaic, or right-click on a thumbnail) opens a window listing every group of identical pages with a thumbnail and a checkbox per page, letting you review and delete the extras in one go.
- **Minimap** — an optional side panel showing a miniature overview of the whole mosaic, with a rectangle marking the currently visible area. Drag the rectangle or click anywhere on the minimap to jump straight to that spot; the mosaic and the minimap scroll together in both directions. Hidden by default, toggle it from the menu bar or the right-click context menu.
- **Fullscreen mode** — toggle fullscreen at any time from the toolbar or with F11

### Image viewer

Double-click any page to open a full viewer, used both for reading and for editing: navigate with arrow keys or mouse wheel, zoom with Ctrl+scroll, pan with right-click drag, toggle fullscreen with F11 or double-click. Four reading modes: single page, double-page spread, continuous scroll, and webtoon (for tall vertical images). Animated images (GIF, WebP, PNG and AVIF) are played back with a Play/Pause button. Every editing tool below (crop, straighten, rotate/flip, clone zone, blur stamp, text, shapes, paste an image, macros, and all image adjustments) lives directly in the viewer's own toolbar.

**Bookmarks** are off by default and can be switched on or off for each panel, with a left-click on the ribbon icon of the status bar, from the Archives menu, or from the mosaic's right-click menu. When they are on, a bookmark is automatically saved when closing the viewer (except on the first and last page), and reopening the comic offers to resume reading from that page. A bookmarked page shows a red ribbon icon on its thumbnail in the mosaic. A bookmark is removed automatically once the last page is reached, and bookmarks can also be cleared by hand, for the current comic or all at once, from the same menus.

### Editing tools

- **Image adjustments** — sharpness (simple or adaptive/unsharp mask), brightness/contrast, saturation, color removal, JPEG compression quality, black/white levels (with eyedroppers and an auto button), transparency (click a color to make it transparent), color depth (32/24/8/1-bit), effects (grayscale, sepia, color inversion), and image mode (RGB, RGBA, grayscale, CMYK, palette…) — all available from the image viewer's toolbar. Each of these tools shows the page before and after, side by side, with its dimensions and file size; the page is changed only when you click "Apply"
- **Rotate / flip** — rotate pages 90° left or right, or flip them horizontally or vertically, from the mosaic (icon column, menu, or right-click on a selection) or directly from the image viewer's toolbar for the page currently being read
- **Manual crop** — crop any page by drawing a selection directly on the image. A crop mask mode (right-click the toolbar icon to switch) lets you memorize a crop rectangle and reapply it as-is on other pages, handy for cropping the same area across many pages without redrawing it every time.
- **Straighten** — correct a slightly tilted scan, manually or automatically (right-click the toolbar icon to switch mode). Manual mode: draw a reference line on what should be horizontal or vertical; the exact correction angle is calculated automatically and applied to the image, with draggable endpoints for fine-tuning. Automatic mode: detects the skew angle on its own (via OpenCV's Hough line transform) and straightens the image immediately, no line to draw — works on a multi-image selection at once, with a final summary of successes and failures (an image is left untouched if no reliable skew could be detected).
- **Clone Zone** — paint over unwanted elements (logos, watermarks, stray marks) by cloning a nearby area of the image. Ctrl+click sets the source; left-click paints. Two modes: Fixed (each stroke restarts from the same source point) and Relative (the source advances with the brush). Adjustable brush size from 1 to 200 px.
- **Blur stamp** — paint over any part of a page to permanently blur it, with independent controls for the brush's size and its strength (how strong the blur itself is), meant chiefly for reliably hiding text or other content beyond recognition. Each stroke commits immediately; passing over the same spot again stacks more blur on top rather than resetting it.
- **Text insertion** — add rich-text overlays directly onto a page. Multiple independent text blocks can be placed simultaneously by clicking on the image. Each block supports per-selection bold, italic, and underline formatting, a freely chosen font family and size, and a custom color with alpha channel. Blocks can be moved pixel-by-pixel with Ctrl+arrow keys or dragged freely. Applying flattens all blocks onto the image at once.
- **Draw shapes** — add ellipses, rectangles, rounded rectangles, lines, and arrows directly onto a page by dragging with the mouse. Choose the outline thickness and a single color for both the outline and an optional fill, with an eyedropper to pick a color straight from the page. Shapes can be resized from their corner/edge handles, dragged to a new position, rotated from a dedicated handle, or nudged with the arrow keys; several shapes can be drawn before applying them all at once.
- **Paste an image** — paste an image from the system clipboard (a screenshot, or a single file copied from Windows Explorer) directly onto the page being viewed, or simply drag a page from either panel's mosaic (or an image file straight from Windows Explorer) onto the viewer. The pasted image can be moved, resized (corner handles keep its proportions, edge handles resize freely), and freely rotated, the same way as shapes above; several images can be pasted before applying them all at once. Ctrl+C/Ctrl+V also work directly in the viewer for copying and pasting a page.
- **Macros** — record a sequence of actions performed on a page (crop, levels, clone stamp, color adjustments, and any other viewer tool) and replay it identically on one or several other pages, like a small batch job. Recording happens in the viewer; playback is available from the viewer (current page) or, for a whole selection at once, from the mosaic. A page a recorded step doesn't apply to (a crop rectangle too large, an incompatible format...) simply fails on its own, without stopping the rest of the run — a final report lists what succeeded, partially succeeded, or failed, and why.
### Page transformations

- **Resize pages** — batch-resize all pages of an archive to a target resolution. Double pages are recognized and get twice the width; for a page with unusual dimensions (triple page, page scanned larger than the others…), MosaicView suggests the number of pages it detected and lets you decide
- **Split** — cut a page into N equal parts, horizontally or vertically
- **Join** — combine multiple selected pages into a single image by positioning them freely, with a live preview

### Archive operations

- **Merge archives** — combine multiple CBZ/CBR/CB7/CBT/PDF files into one (especially useful for variant covers)
- **Convert formats** — batch-convert CBR → CBZ, CB7 → CBZ, CBT → CBZ, DjVu → CBZ, PDF → CBZ, or image folders → CBZ
- **ZIP compression** — a configurable default compression level (0-9, defaulting to no compression) is applied whenever a CBZ is saved, since comic images are already compressed by their own format and ZIP compression on top brings no real space savings while slowing down saving and reading. A status bar indicator shows the compression state of the currently open file and offers to resave it at the default level when relevant.
- **ComicInfo.xml editor** — create or edit the ComicInfo.xml metadata file embedded in an archive directly from MosaicView. See the Metadata section below.
- **NFO file editor** — create `.nfo` files directly inside an archive from the toolbar, the File menu, or the right-click context menu. The dialog lets you enter a filename and write free-form text content; the file is injected into the mosaic immediately. Double-clicking an existing `.nfo` file in the mosaic opens it in the same integrated editor for editing. Both creation and editing are recorded in the undo/redo history.

### Import and export

- **Scan images** — scan a page directly from a connected scanner (via Windows' WIA system) and add it straight to the mosaic, with resolution and color mode selection. No third-party scanning software needed. Tested and working on an HP ENVY 4520; other scanner models may run into errors, since WIA driver behavior varies significantly between manufacturers.
- **Animated image creation** — generate an animated GIF from selected pages, or edit the frames of an existing one; any animated GIF, WebP, PNG or AVIF image can also be converted to an animated WebP, PNG or AVIF, keeping all its frames and their timing
- **ICO export** — create an icon file from a page

### Other

- **Automatic update check** — on startup, MosaicView silently checks GitHub Releases in the background; if a newer version is available, a banner appears in the window and the menu is updated. No notification if already up to date or if there is no network. A manual check is also available from the menu.

<p>
  <a href="Screenshots/006.png"><img src="Screenshots/006.png" width="32%"></a>
  <a href="Screenshots/007.png"><img src="Screenshots/007.png" width="32%"></a>
  <a href="Screenshots/008.png"><img src="Screenshots/008.png" width="32%"></a>
</p>

---

## Batch conversions

Batch conversions can be launched from the toolbar, the menu bar, the right-click context menu, or by dropping a folder directly onto the window. All batch operations scan the folder recursively and show a confirmation dialog before starting, with a progress bar and a summary at the end.

The batches that handle CBZ, CBR, CB7 and CBT comics also remove the useless system files that Windows and macOS leave inside them (`Thumbs.db`, `desktop.ini`, `.DS_Store`, the `__MACOSX` folder and macOS `._` files). A comic that contains one is saved as a clean CBZ, even if the batch has nothing else to change in it; the metadata import only cleans the comics you save. All other files are kept, and the summary and the log report what was removed.

- **Convert comics to CBZ** — first in the batch menu and in the window shown when a folder is dropped. It chains the extension check (misnamed files are renamed without asking), the CBR, CB7, CBT, DjVu, PDF and image conversions to CBZ, then the recompression of the CBZ files that were already in the folder (the ones it has just created are already at the default level). Images grouping is asked first, then a single confirmation, a single summary and a single log for all the steps. Cancelling a step stops the rest; any other problem lets the next steps run and is reported at the end. The batches it groups are listed as boxes to tick, and its arrow hides or shows them: a single ticked batch runs on its own, several are chained (for example CB7 + CBT conversions only); the ticks are kept until the application is closed. The menu entry asks for the folder, then opens the same window.
- **Extension check** — reads the real format of every comic, e-book and archive in a folder and lists the misnamed ones; they are renamed only after your confirmation, a comic keeping a comic extension and an archive an archive extension
- **CBR → CBZ** — converts all CBR files in a folder to CBZ. Misnamed CBR files that are actually ZIP, 7z, or TAR archives are automatically renamed to the correct extension (.cbz, .cb7, .cbt).
- **CB7 → CBZ** — converts all CB7 files in a folder to CBZ. Misnamed CB7 files that are actually ZIP, RAR, or TAR archives are automatically renamed to the correct extension (.cbz, .cbr, .cbt).
- **CBT → CBZ** — converts all CBT files in a folder to CBZ. Misnamed CBT files that are actually ZIP, RAR, or 7z archives are automatically renamed to the correct extension (.cbz, .cbr, .cb7).
- **DjVu → CBZ** — converts all DjVu documents (.djvu, .djv) in a folder to CBZ, each page becoming a lossless PNG image. Misnamed DjVu files that are actually another supported format are automatically renamed to the correct extension.
- **PDF → CBZ** — converts all PDF files in a folder to CBZ, extracting each page as an image
- **Images → CBZ** — packages loose image files into CBZ archives, with two modes: one CBZ per image, or all images grouped into a single CBZ
- **Resave CBZ files at default ZIP level** — scans a folder for CBZ/CBR/CB7/CBT files, detects the real format of each by magic bytes (catching files saved with the wrong extension in either direction), renames misnamed CBZ files to the correct extension, and recompresses every CBZ that is not already at the configured default ZIP compression level or that contains useless system files. Available from the batch menu and from the window shown when a folder is dropped. See the ZIP compression entry above.
- **Clean and lighten comics** — groups the three batches below: tags are removed, then the pages are resized and their file size is reduced, in a single pass: one settings window, one summary, one log, and each comic is saved only once (so its JPEG pages are recompressed only once). The three batches are listed as boxes to tick, all ticked by default; a single ticked batch runs on its own. Comics that contain pages with unusual dimensions are left untouched until you have answered the questions asked at the end, then they get the whole treatment. The preview shows the dimensions and the file size of a page before and after. Available from the batch menu and from the window shown when a folder is dropped.
- **Remove tags from all comics in a folder** — removes from every CBZ, CBR, CB7 and CBT comic in a folder the pages that scanners add to sign their work. You first give these pages to MosaicView ("Manage the list of tags" in the System menu, or "Add to tags to remove" on a page of an open comic); a page is removed only if it is strictly identical to a saved tag, whatever its name or position (for a JPEG, only the image counts: the date and other information stored in the file may differ). Comics with tags or useless system files are saved as CBZ; the others are not modified. A comic that contains only tags is deleted entirely (Recycle Bin, or permanently if you choose so) and listed in the log. Saved tags can be exported to a `.mvtags` file and imported. For the comic that is open, "Search for tags in this comic" (Archives menu) finds its tags and offers to remove them. Run it before any operation that changes the pages: a modified tag is no longer recognized. The summary lets you view the removed tags and put them back in the comics you choose, with their original name and position, until you close it and the window that shows the removed tags. Available from the batch menu and from the window shown when a folder is dropped.
- **Resize comic pages** — resizes the pages of every CBZ, CBR, CB7 and CBT comic in a folder to a given width or height, keeping their proportions and their image format. A page is never enlarged: those that are already small enough are not modified. Double pages are recognized and get twice the width. Comics that contain pages with unusual dimensions are set aside untouched, and you are asked about them at the end of the batch, comic by comic: the detected number of pages is suggested, you can go back to change an answer, and nothing is modified until you apply your choices. The comics made smaller, or cleaned of useless system files, are saved as CBZ; PDF, DjVu and e-book files are not processed. Run it after removing the tags. Available from the batch menu and from the window shown when a folder is dropped.
- **Reduce the file size of comic pages** — applies a maximum file size per page (in KB or MB; double pages get twice that size, triple pages three times, and so on) to every CBZ, CBR, CB7 and CBT comic in a folder. PDF and DjVu files are not processed: convert them to CBZ first. Only the compression changes, never the page dimensions. A preview shows a page before and after compression, side by side. Pages above the maximum stay in WebP or AVIF if they already are, and become JPEG otherwise; the others are not modified. The comics made smaller, or cleaned of useless system files, are saved as CBZ. A few pages may remain above the maximum even with the strongest compression: they are listed in a log. Available from the batch menu and from the window shown when a folder is dropped.
- **Metadata import** — automatically retrieves metadata (title, series, authors…) from ComicVine for all compatible files in a folder. A wizard opens successively for each file. See the Metadata section below.
- **Create library** — indexes all compatible files in a folder into a new MosaicView library (*.mvdb). See the Library section below.

When renamed files or errors occur, a log file is created and a link to it is shown in the summary dialog.

[![Batch conversions](Screenshots/009.png)](Screenshots/009.png)

---

## Metadata

MosaicView can automatically retrieve metadata (title, series, issue number, authors, publisher, summary…) from [ComicVine](https://comicvine.gamespot.com/), a community-maintained comics database.

A free ComicVine API key is required. The application will guide you through obtaining one. The key is never stored in plain text; it is encrypted using Windows DPAPI and can only be read by the same Windows user account.

This feature is entirely based on the open source project [cbanack/comic-vine-scraper](https://github.com/cbanack/comic-vine-scraper).

- **Single file** — open a file, then use the toolbar button or the Metadata menu. A two-step wizard lets you pick the series, then the matching issue. Metadata is written as a `ComicInfo.xml` file inside the archive.
- **Batch mode** — drop one or more folders onto the mosaic and choose "Metadata import", or use the dedicated toolbar button. The wizard opens for each compatible file (CBZ, CBR, CB7, CBT, PDF) found in the folder and its subfolders. Non-CBZ files are automatically converted to CBZ after writing.
- **Source traceability** — every metadata import records the source page URL in the `Web` field and adds a dated line ("MosaicView: metadata retrieved on...") to the `Notes` field, both fully editable like any other field. A newer import updates that line in place rather than stacking up.

---

## Library

The library lets you catalog and search your entire digital comics collection. It works by reading the metadata already present in each file (title, series, authors, publisher…) and gathering it into a single library file (`*.mvdb`).

- **Create** — use the Library menu → New database, or drop one or more folders onto the mosaic and choose "Create a library from the folder(s)". MosaicView scans the folders and indexes all compatible files automatically.
- **Search** — filter by series, author, year, publisher, and more, combining as many criteria as needed (AND/OR).
- **Open** — double-click any entry to open the file directly in MosaicView. An "Open in MosaicView" button is also available in the preview panel. The right-click menu also offers "Open with default application" to launch the file with whatever program Windows has associated with it.
- **Drag and drop into the mosaic** — selected entries can be dragged straight from the library table onto a panel: a single file opens it, multiple files merge them, exactly like dropping files from Windows Explorer.
- **Edit metadata** — comics that already have a ComicInfo.xml can be edited directly from the library without opening the file first.
- **Export** — the "Export results" button saves the current table to an Excel file (*.xlsx).

---

## Windows integration

MosaicView only ever runs as a single instance. If you double-click a comic file or a MosaicView library while the app is already open, it won't launch a second window. The file simply opens in the instance that's already running, which is brought to the front.

MosaicView also registers itself with Windows so it shows up in the "Open with" list for comic archives and images, under the name "MosaicView". This just makes it available as a choice; setting it as the default application for a file type is still done the usual Windows way (right-click a file → "Open with" → "Choose another app" → check "Always use this app").

MosaicView can also show the cover of your comics as their thumbnail in Windows Explorer, instead of the file icon, for CBZ, CBR, CB7, CBT, EPUB, PDF, MOBI, AZW3 and DjVu files. Turn it on or off from the System menu (administrator rights needed). It then works for every account on the computer, even when MosaicView is closed. Before deleting MosaicView, turn the thumbnails off: they are installed in `C:\Program Files\MosaicView\Thumbnails`, not in the MosaicView folder.

---

## Download

Pre-built executables for Windows are available on the [Releases page](https://github.com/Bruno-Aublet/MosaicView/releases/latest). Each release provides two versions:

- **ONE DIR** — starts faster, distributed as a ZIP archive containing a folder
- **ONE FILE** — single `.exe` file, no need to unzip, more compact, slower startup

---

## Installation from source

### Requirements

*The pre-built executables already include UnRAR and 7-Zip.*

- Python 3.11+
- Dependencies (install with `pip install -r requirements.txt`):

```
PySide6, Pillow, numpy, opencv-python, rarfile, PyMuPDF, packaging, openpyxl, pywin32, send2trash, defusedxml, lxml, requests, tifffile, djvu-rs
```

- **UnRAR** (for CBR support): place `UnRAR.exe` in the `unrar/` folder
  → Download from [rarlab.com](https://www.rarlab.com/rar_add.htm)

- **7-Zip** (for CB7 support): place `7z.exe` and `7z.dll` in the `7zip/` folder
  → Download from [7-zip.org](https://www.7-zip.org/)

- Development-only dependencies (install with `pip install -r requirements-dev.txt`): `pytest` and `psutil`, used to run the test suite (see [Tests](#tests) below), and `pyinstaller`, used to build the executables from `MosaicView_ONE_DIR.spec` and `MosaicView_ONE_FILE.spec`. Not required to run the application itself, and never bundled into the compiled executables.

### Build and run

```bash
git clone https://github.com/Bruno-Aublet/MosaicView.git
cd MosaicView
pip install -r requirements.txt
python MosaicView.py
```

Two PyInstaller spec files are included for building a standalone executable (see the ONE DIR / ONE FILE difference above): build with `pyinstaller MosaicView_ONE_DIR.spec` or `pyinstaller MosaicView_ONE_FILE.spec`.

The Explorer thumbnail DLL (`thumbnail_provider/bin/MosaicViewThumbnails.dll`) is included prebuilt; rebuilding it needs the Visual Studio Build Tools and Rust ([rustup](https://rustup.rs), for the DjVu reader) (`thumbnail_provider/build.ps1`).

---

## Tests

The [tests/](tests/) folder contains a [pytest](https://pytest.org/) suite covering the logic that runs without a Qt window: ComicInfo.xml metadata, page detection and renumbering, sorting, image operations and format preservation (animated images, multi-page TIFF, unusual color modes, conversion failures), undo/redo, macros, the isolation of the two panels in split view, file writing that never damages an existing file (atomic replacement, locked files, page resolution), batch processes (page copying, CBZ never left truncated, batch metadata import), CB7 extraction, the library database, batch logs and temporary files, and configuration persistence.

It also includes static checks that scan the source code to enforce the project's hard architectural rules (see [CLAUDE.md](CLAUDE.md)): no window is ever modal; no PDF loading process is ever shared between the two panels or between a panel and a batch task; files are always written through an atomic replacement; no deferred operation reads the active panel instead of its own; and no error is silently swallowed inside a loop (a page lost without warning).

Run the full suite with:

```bash
pip install -r requirements-dev.txt
python -m pytest tests
```

Or open [run_tests.py](run_tests.py) in VS Code and click ▶️ Run.

The [qt_checks/](qt_checks/) folder contains a separate on-screen check, which is not part of this suite. It opens the application's real windows, menus and tooltips in every language, with normal and large fonts, and reports any text that is cut off, overlaps or falls outside its window. It works with temporary settings and generated comics, so your own files and settings are never touched. Example (the instructions are at the top of [qt_checks/drive.py](qt_checks/drive.py)):

```bash
python qt_checks/drive.py fenetres
```

---

## Developer documentation (Claude Code skills)

This repository ships its own living documentation: **90 [Claude Code](https://claude.com/claude-code) skills** in [.claude/skills/](.claude/skills/), plus the project instructions in [CLAUDE.md](CLAUDE.md). Each skill is a per-feature development guide: where the feature's code lives, what it does, when it runs, how to modify it without breaking the project's mandatory patterns (non-modal dialogs everywhere, live language switching, theming, undo/redo...), and the pitfalls already encountered and solved. `CLAUDE.md` is the index that ties the skills together and states the non-negotiable architecture and UI rules. Skill content only loads on demand, so this count doesn't add context overhead to a session — only each skill's short description is kept in context until it's actually invoked.

If you clone or fork this project and open it with Claude Code, all of this is picked up automatically. Without Claude, the skills are still worth reading as plain architecture documentation, organized by feature.

⚠️ **This documentation is written in French.** Claude Code uses it regardless of the language you use to interact with it; human readers can run it through any machine translator.

---

## License

MosaicView is released under the **GNU General Public License v3.0**.
See [LICENSE](LICENSE) for details.

---

## Third-party components

| Component | Use | License |
|-----------|-----|---------|
| [UnRAR](https://www.rarlab.com/rar_add.htm) (RARlab) | CBR/RAR extraction | Freeware, non-commercial use |
| [7-Zip](https://www.7-zip.org/) (Igor Pavlov) | CB7 extraction, Explorer thumbnails (CBR, CB7, CBT) | GNU LGPL |
| [miniz](https://github.com/richgel999/miniz) | ZIP reading for Explorer thumbnails | MIT |
| [djvu-rs](https://github.com/matyushkin/djvu-rs) (Lev Matyushkin) | DjVu decoding | MIT (Rust libraries it includes: see its license file) |

License files are included in the `unrar/`, `7zip/`, `thumbnail_provider/third_party/miniz/` and `licenses/djvu-rs/` folders. All third-party licenses are also available directly within the application.

---

## Contact

**Bruno Aublet** — [GitHub](https://github.com/Bruno-Aublet) — <img src="icons/mail.png" width="16"> <a href="&#109;&#97;&#105;&#108;&#116;&#111;&#58;&#109;&#111;&#115;&#97;&#105;&#99;&#118;&#105;&#101;&#119;&#49;&#57;&#54;&#57;&#64;&#103;&#109;&#97;&#105;&#108;&#46;&#99;&#111;&#109;">Contact</a>
