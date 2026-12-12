//! Première page d'un document DjVu, réduite pour une miniature de
//! l'Explorateur, avec les mêmes refus que MosaicView
//! (modules/qt/djvu_book.py, DjvuBook) : la vignette ne montre jamais une page
//! que MosaicView refuserait d'ouvrir.
//!
//! Appelée par djvu_cover.cpp (fonctions `mv_djvu_cover` et
//! `mv_djvu_cover_free`). Aucun arrêt interne de djvu-rs (panic) ne passe la
//! frontière avec le C++ : il devient « pas de vignette ».
//!
//! Lecture partielle : MosaicView donne le fichier entier à djvu-rs. La DLL
//! lui donne un tampon de la taille du fichier où seuls sont lus les octets
//! que djvu-rs consulte pour ouvrir le document et rendre sa première page
//! (`load_for_first_page`) ; le reste reste à zéro, jamais lu sur le disque.
//! djvu-rs voit donc exactement les mêmes octets que dans MosaicView partout
//! où il regarde. Ce qu'il consulte (djvu-rs 0.46.0) :
//! - à l'ouverture (`Document::from_bytes`) : l'en-tête, les en-têtes des
//!   blocs du document, ses blocs hors pages (DIRM, NAVM…), 8 octets à chaque
//!   position du sommaire DIRM, et pour chaque élément du document : le type
//!   et les en-têtes des blocs d'une page, ses blocs INFO et INCL ; un élément
//!   partagé (dictionnaire, annotations) en entier ;
//! - au rendu de la première page : cette page en entier, et les éléments
//!   partagés qu'elle appelle (déjà lus).
//! Un document d'une seule page, sans sommaire ou indirect est lu en entier.
//! À revérifier à chaque mise à jour de djvu-rs (skill check-embedded-versions) ;
//! thumbnail_provider/tests/cases_djvu.py compare le résultat à MosaicView.

use std::ffi::c_void;
use std::panic::{AssertUnwindSafe, catch_unwind};

/// Image rendue, remplie par `mv_djvu_cover` : `width` × `height` pixels
/// BGRA (ordre d'un bitmap de Windows), lignes de haut en bas, opaques.
#[repr(C)]
pub struct MvDjvuCover {
    pub width: u32,
    pub height: u32,
    pub bgra: *mut u8,
    pub len: usize,
}

/// Limites de MosaicView, passées par la DLL (mv_limits.h).
#[repr(C)]
pub struct MvDjvuLimits {
    /// archive_names.MAX_ARCHIVE_MEMBERS : nombre de pages au plus
    pub max_pages: u64,
    /// Refus de Pillow (double de Image.MAX_IMAGE_PIXELS)
    pub max_pixels: u64,
    /// archive_names.MAX_MEMBER_SIZE : taille au plus du PNG d'une page
    pub max_member_size: u64,
}

/// Lecture de `len` octets du fichier à la position `offset` dans `buffer` ;
/// rend le nombre d'octets lus (moins à la fin du fichier ou en cas d'erreur).
pub type MvReadAt = unsafe extern "C" fn(context: *mut c_void, offset: u64, buffer: *mut u8, len: usize) -> usize;

/// Rend 1 et remplit `out` si le document de `file_size` octets, lu par
/// `read_at`, a une première page que MosaicView ouvrirait, rendue dans un
/// carré de `max_side` pixels (proportions gardées, jamais agrandie) ; 0
/// sinon (`out` vide).
///
/// # Safety
/// `read_at` lit le fichier désigné par `context` ; `limits` et `out` sont
/// des structures valides ; `out` est libéré par `mv_djvu_cover_free`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn mv_djvu_cover(
    read_at: Option<MvReadAt>,
    context: *mut c_void,
    file_size: u64,
    max_side: u32,
    limits: *const MvDjvuLimits,
    out: *mut MvDjvuCover,
) -> i32 {
    let Some(read_at) = read_at else { return 0 };
    if limits.is_null() || out.is_null() {
        return 0;
    }
    // SAFETY : pointeurs vérifiés non nuls, validité garantie par l'appelant
    let (limits, out) = unsafe { (&*limits, &mut *out) };
    *out = MvDjvuCover { width: 0, height: 0, bgra: std::ptr::null_mut(), len: 0 };
    let rendered = catch_unwind(AssertUnwindSafe(|| {
        let mut file = SparseFile::new(read_at, context, file_size)?;
        cover(&mut file, max_side, limits)
    }));
    match rendered {
        Ok(Some((width, height, pixels))) => {
            let mut pixels = pixels.into_boxed_slice();
            out.width = width;
            out.height = height;
            out.len = pixels.len();
            out.bgra = pixels.as_mut_ptr();
            std::mem::forget(pixels);
            1
        }
        _ => 0,
    }
}

/// Libère l'image remplie par `mv_djvu_cover`.
///
/// # Safety
/// `out` est nul, ou a été rempli par `mv_djvu_cover` et pas encore libéré.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn mv_djvu_cover_free(out: *mut MvDjvuCover) {
    if out.is_null() {
        return;
    }
    // SAFETY : `out` a été rempli par mv_djvu_cover (garanti par l'appelant)
    let out = unsafe { &mut *out };
    if !out.bgra.is_null() {
        // SAFETY : tampon créé par into_boxed_slice dans mv_djvu_cover
        drop(unsafe { Box::from_raw(std::ptr::slice_from_raw_parts_mut(out.bgra, out.len)) });
    }
    *out = MvDjvuCover { width: 0, height: 0, bgra: std::ptr::null_mut(), len: 0 };
}

// ---------------------------------------------------------------------------
// Fichier lu en partie

/// Tampon de la taille du fichier, rempli seulement aux endroits lus (`load`).
/// Alloué à zéro d'un coup : Windows ne fournit la mémoire d'une page qu'une
/// fois écrite, les parties jamais lues ne coûtent rien.
struct SparseFile {
    data: Vec<u8>,
    read_at: MvReadAt,
    context: *mut c_void,
}

impl SparseFile {
    fn new(read_at: MvReadAt, context: *mut c_void, file_size: u64) -> Option<Self> {
        let size = usize::try_from(file_size).ok()?;
        if size == 0 {
            return None;
        }
        // Allocation refusée (fichier trop grand pour la mémoire) : pas de
        // vignette, jamais l'arrêt de dllhost.exe
        let layout = std::alloc::Layout::array::<u8>(size).ok()?;
        // SAFETY : taille non nulle ; le bloc est rendu à Vec, qui le libère
        // avec le même allocateur et la même disposition
        let data = unsafe {
            let ptr = std::alloc::alloc_zeroed(layout);
            if ptr.is_null() {
                return None;
            }
            Vec::from_raw_parts(ptr, size, size)
        };
        Some(SparseFile { data, read_at, context })
    }

    /// Lit sur le disque les octets `start` .. `start + len` (coupés à la fin
    /// du fichier). Un fichier raccourci entre-temps laisse des zéros, comme
    /// le reste du tampon.
    fn load(&mut self, start: usize, len: usize) {
        let end = self.data.len().min(start.saturating_add(len));
        let mut pos = start;
        while pos < end {
            let want = (end - pos).min(16 * 1024 * 1024);
            // SAFETY : `pos .. pos + want` est dans le tampon
            let got = unsafe { (self.read_at)(self.context, pos as u64, self.data.as_mut_ptr().add(pos), want) };
            if got == 0 {
                break;
            }
            pos += got.min(want);
        }
    }

    /// Jusqu'à `n` octets lus à `pos` (coupés à la fin du fichier, comme un
    /// `f.read(n)` de Python)
    fn bytes(&mut self, pos: usize, n: usize) -> Vec<u8> {
        if pos >= self.data.len() {
            return Vec::new();
        }
        self.load(pos, n);
        self.data[pos..self.data.len().min(pos.saturating_add(n))].to_vec()
    }
}

/// En-têtes des blocs d'un corps de FORM entre `start` et `end`, lus comme
/// iff::parse_form_body de djvu-rs : (type, position des données, taille),
/// jusqu'au premier bloc qui dépasse (djvu-rs refuse alors le corps entier et
/// n'en lit pas plus).
fn walk_body(file: &mut SparseFile, start: usize, end: usize) -> Vec<([u8; 4], usize, usize)> {
    let mut found = Vec::new();
    let mut pos = start;
    while end.saturating_sub(pos) >= 8 {
        let head = file.bytes(pos, 8);
        if head.len() < 8 {
            break;
        }
        let size = be32(&head[4..8]);
        let data_start = pos + 8;
        let Some(data_end) = data_start.checked_add(size) else { break };
        if data_end > end {
            break;
        }
        found.push(([head[0], head[1], head[2], head[3]], data_start, size));
        pos = data_end.saturating_add(size & 1).min(end);
    }
    found
}

/// Kinds des éléments du sommaire DIRM, comme dirm::DirmPayload::components
/// de djvu-rs : vrai pour une page. Sommaire illisible : toutes des pages.
fn dirm_page_flags(dirm: &[u8]) -> Option<(Vec<bool>, Vec<u32>)> {
    if dirm.len() < 3 {
        return None;
    }
    let bundled = dirm[0] & 0x80 != 0;
    let n = usize::from(u16::from_be_bytes([dirm[1], dirm[2]]));
    let mut pos = 3usize;
    let mut offsets = Vec::new();
    if bundled {
        let end = pos.checked_add(n * 4)?;
        if end > dirm.len() {
            return None;
        }
        offsets = dirm[pos..end].chunks_exact(4).map(|b| u32::from_be_bytes([b[0], b[1], b[2], b[3]])).collect();
        pos = end;
    }
    let meta = djvu_rs::bzz::bzz_decode(&dirm[pos..]).unwrap_or_default();
    let flags_start = n * 3;
    let pages = if flags_start + n > meta.len() {
        vec![true; n]
    } else {
        meta[flags_start..flags_start + n].iter().map(|f| f & 0x3f == 1).collect()
    };
    Some((pages, offsets))
}

/// Lit dans `file` tout ce que djvu-rs consulte pour ouvrir le document et
/// rendre sa première page (voir l'en-tête du module).
fn load_for_first_page(file: &mut SparseFile) {
    let size = file.data.len();
    let head = file.bytes(0, 16);
    if head.len() < 16 {
        return;
    }
    let form_end = 12usize.saturating_add(be32(&head[8..12]));
    if form_end > size {
        // djvu-rs refuse le document sans rien lire d'autre
        return;
    }
    // Document d'une seule page : tout est la première page
    if &head[12..16] != b"DJVM" {
        file.load(16, form_end - 16);
        return;
    }
    let top = walk_body(file, 16, form_end);
    let mut forms = Vec::new();
    let mut dirm = None;
    for &(kind, data_start, len) in &top {
        if &kind == b"FORM" {
            // Type de l'élément (4 premiers octets)
            file.load(data_start, 4);
            forms.push((data_start, len));
        } else {
            // Blocs hors pages, gardés par djvu-rs (DIRM, NAVM…)
            file.load(data_start, len);
            if &kind == b"DIRM" && dirm.is_none() {
                dirm = Some(file.data[data_start..data_start + len].to_vec());
            }
        }
    }
    // Sans sommaire, ou document indirect : djvu-rs lit tout
    let Some((pages, offsets)) = dirm.as_deref().and_then(dirm_page_flags) else {
        file.load(16, form_end - 16);
        return;
    };
    if dirm.as_deref().is_some_and(|d| d[0] & 0x80 == 0) {
        file.load(16, form_end - 16);
        return;
    }
    // Positions des pages, relues par djvu-rs (bundled_page_byte_ranges)
    for (&offset, &is_page) in offsets.iter().zip(&pages) {
        if is_page {
            file.load(offset as usize, 8);
        }
    }
    let first_page = pages.iter().position(|&p| p);
    for (index, &(data_start, len)) in forms.iter().enumerate() {
        let Some(&is_page) = pages.get(index) else { break };
        if !is_page || Some(index) == first_page {
            // Élément partagé, ou première page : en entier
            file.load(data_start, len);
            continue;
        }
        // Autre page : en-têtes de ses blocs, blocs INFO et INCL
        if len < 4 {
            continue;
        }
        for (kind, chunk_start, chunk_len) in walk_body(file, data_start + 4, data_start + len) {
            if &kind == b"INFO" || &kind == b"INCL" {
                file.load(chunk_start, chunk_len);
            }
        }
    }
}

/// (largeur, hauteur, pixels BGRA) de la première page, ou None.
fn cover(file: &mut SparseFile, max_side: u32, limits: &MvDjvuLimits) -> Option<(u32, u32, Vec<u8>)> {
    load_for_first_page(file);
    // Contrôle des blocs plus grands que leur page, qui lit lui-même ce qu'il
    // lui faut, avant de confier le tampon à djvu-rs
    let oversized = first_page_oversized(file);
    // DjvuBook.__init__ : document ouvert par djvu-rs, nombre de pages
    // contrôlé, puis pages dont un bloc est plus grand qu'elles
    let data = std::mem::take(&mut file.data);
    let doc = djvu_rs::Document::from_bytes(data).ok()?;
    let count = doc.page_count();
    if count as u64 > limits.max_pages || count == 0 {
        return None;
    }
    if oversized.refuses_first_page(count) {
        return None;
    }
    // DjvuBook._checked_page
    let page = doc.page(0).ok()?;
    let (width, height) = (page.width(), page.height());
    if width == 0 || height == 0 {
        return None;
    }
    let pixels = u64::from(width) * u64::from(height);
    if pixels > limits.max_pixels {
        return None;
    }
    // DjvuBook._render refuse aussi une page dont le PNG dépasse
    // MAX_MEMBER_SIZE, ce qui ne se sait qu'après l'avoir encodée en entier.
    // Dans le doute, pas de vignette : page dont le PNG le moins compressé
    // possible (RGB, un octet de filtre par ligne, plus l'enveloppe des blocs
    // non compressés de deflate) pourrait dépasser cette taille
    let raw = pixels * 3 + u64::from(height);
    if raw + raw / 100 + 65_536 > limits.max_member_size {
        return None;
    }
    // Rendu direct à la taille de la miniature, comme DjvuBook._render_cover,
    // dans l'orientation d'affichage (largeur et hauteur échangées pour une
    // page tournée d'un quart de tour) : options_for_size l'attend ainsi
    let (shown_w, shown_h) = (page.display_width(), page.display_height());
    let side = f64::from(max_side.max(1));
    let scale = 1.0_f64.min(side / f64::from(shown_w)).min(side / f64::from(shown_h));
    let out_w = ((f64::from(shown_w) * scale).round_ties_even() as u32).max(1);
    let out_h = ((f64::from(shown_h) * scale).round_ties_even() as u32).max(1);
    let request = djvu_rs::djvu_render::RenderRequest::new(page.options_for_size(out_w, out_h))
        .quality(djvu_rs::djvu_render::Quality::Full);
    let pixmap = page.render_request(&request).ok()?;
    let expected = (pixmap.width as usize).checked_mul(pixmap.height as usize)?.checked_mul(4)?;
    if pixmap.width == 0 || pixmap.height == 0 || pixmap.data.len() != expected {
        return None;
    }
    // RGBA de djvu-rs vers BGRA opaque ; djvu_book.py convertit en RGB, sans
    // tenir compte de la transparence
    let mut bgra = pixmap.data;
    for px in bgra.chunks_exact_mut(4) {
        px.swap(0, 2);
        px[3] = 0xFF;
    }
    Some((pixmap.width, pixmap.height, bgra))
}

// ---------------------------------------------------------------------------
// Blocs plus grands que leur page : copie de djvu_book._oversized_pages,
// lue dans le fichier comme le fait MosaicView (en-têtes des blocs, et
// seulement les quelques octets qui annoncent une taille).

/// Blocs examinés au plus dans tout le document (djvu_book._MAX_CHUNKS)
const MAX_CHUNKS: u64 = 1_000_000;

struct TooManyChunks;

/// Résultat de l'examen : un drapeau par page lue dans l'ordre du fichier
/// (vrai : un bloc plus grand que la page), ou trop de blocs
enum Oversized {
    Pages(Vec<bool>),
    TooManyChunks,
}

impl Oversized {
    /// Vrai si djvu_book._oversized_pages refuse la première page d'un
    /// document de `page_count` pages
    fn refuses_first_page(&self, page_count: usize) -> bool {
        match self {
            Oversized::TooManyChunks => true,
            Oversized::Pages(found) => {
                if !found.iter().any(|&bad| bad) {
                    false
                } else if found.len() != page_count {
                    true
                } else {
                    found[0]
                }
            }
        }
    }
}

fn be16(b: &[u8]) -> u32 {
    (u32::from(b[0]) << 8) | u32::from(b[1])
}

fn be32(b: &[u8]) -> usize {
    u32::from_be_bytes([b[0], b[1], b[2], b[3]]) as usize
}

/// (type, position des données, taille) des blocs IFF entre `start` et
/// `end` (djvu_book._chunks)
fn chunks(
    file: &mut SparseFile,
    start: usize,
    end: usize,
    counter: &mut u64,
) -> Result<Vec<([u8; 4], usize, usize)>, TooManyChunks> {
    let mut found = Vec::new();
    let mut pos = start;
    while pos.saturating_add(8) <= end {
        *counter += 1;
        if *counter > MAX_CHUNKS {
            return Err(TooManyChunks);
        }
        let head = file.bytes(pos, 8);
        if head.len() < 8 {
            break;
        }
        let size = be32(&head[4..8]);
        if pos + 8 + size > end {
            break;
        }
        found.push(([head[0], head[1], head[2], head[3]], pos + 8, size));
        pos += 8 + size + (size % 2);
    }
    Ok(found)
}

/// djvu_book._jpeg_size
fn jpeg_size(file: &mut SparseFile, start: usize, size: usize) -> Option<(u32, u32)> {
    let end = start + size;
    if file.bytes(start, 2) != [0xFF, 0xD8] {
        return None;
    }
    let mut pos = start + 2;
    while pos + 4 <= end {
        let head = file.bytes(pos, 4);
        if head.len() < 4 || head[0] != 0xFF {
            return None;
        }
        let marker = head[1];
        if marker == 0xFF {
            pos += 1;
            continue;
        }
        if marker == 0x01 || (0xD0..0xD8).contains(&marker) {
            pos += 2;
            continue;
        }
        if marker == 0xDA {
            return None;
        }
        let length = be16(&head[2..4]) as usize;
        if (0xC0..0xD0).contains(&marker) && marker != 0xC4 && marker != 0xC8 && marker != 0xCC {
            let sof = file.bytes(pos + 4, 5);
            if sof.len() < 5 {
                return None;
            }
            return Some((be16(&sof[3..5]), be16(&sof[1..3])));
        }
        pos += 2 + length;
    }
    None
}

/// djvu_book._declared_size
fn declared_size(file: &mut SparseFile, kind: &[u8; 4], start: usize, size: usize) -> Option<(u32, u32)> {
    if kind == b"BGjp" || kind == b"FGjp" {
        return jpeg_size(file, start, size);
    }
    let head = file.bytes(start, 9);
    if kind == b"BG44" || kind == b"FG44" {
        if head.len() >= 8 && head[0] == 0 {
            return Some((be16(&head[4..6]), be16(&head[6..8])));
        }
        return None;
    }
    if head.len() >= 8 && &head[..3] == b"MMR" {
        return Some((be16(&head[4..6]), be16(&head[6..8])));
    }
    None
}

/// djvu_book._oversized_page : vrai si un bloc de la page est plus grand
/// qu'elle
fn oversized_page(file: &mut SparseFile, start: usize, end: usize, counter: &mut u64) -> Result<bool, TooManyChunks> {
    let mut page: Option<(u32, u32)> = None;
    for (kind, data_start, size) in chunks(file, start, end, counter)? {
        if &kind == b"INFO" {
            let info = file.bytes(data_start, 4);
            if info.len() == 4 {
                page = Some((be16(&info[..2]), be16(&info[2..4])));
            }
        } else if matches!(&kind, b"BGjp" | b"FGjp" | b"BG44" | b"FG44" | b"Smmr") {
            if let Some((w, h)) = declared_size(file, &kind, data_start, size) {
                match page {
                    Some((pw, ph)) if w <= pw && h <= ph => {}
                    _ => return Ok(true),
                }
            }
        }
    }
    Ok(false)
}

/// djvu_book._oversized_pages, pages prises dans l'ordre du fichier
fn first_page_oversized(file: &mut SparseFile) -> Oversized {
    let mut counter = 0u64;
    let found = (|| -> Result<Vec<bool>, TooManyChunks> {
        let head = file.bytes(0, 16);
        if head.len() < 16 {
            return Ok(Vec::new());
        }
        let form_end = file.data.len().min(12usize.saturating_add(be32(&head[8..12])));
        if &head[12..16] == b"DJVU" {
            return Ok(vec![oversized_page(file, 16, form_end, &mut counter)?]);
        }
        let mut found = Vec::new();
        for (kind, data_start, size) in chunks(file, 16, form_end, &mut counter)? {
            if &kind == b"FORM" && file.bytes(data_start, 4) == b"DJVU" {
                found.push(oversized_page(file, data_start + 4, data_start + size, &mut counter)?);
            }
        }
        Ok(found)
    })();
    match found {
        Err(TooManyChunks) => Oversized::TooManyChunks,
        Ok(found) => Oversized::Pages(found),
    }
}
