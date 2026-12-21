//! Rendu du fond d'interface YourCut (Réglages ▸ Apparence ▸ Fond), peint
//! sur la couche arrière d'egui (`LayerId::background`) : il vit derrière
//! les panneaux, l'en-tête et la barre de statut, et ne touche jamais le
//! moniteur, qui peint son image sur un fond noir opaque par-dessus
//! (plein écran programme : rien n'est peint du tout).
//!
//! Trois fonds sont rendus ici : `royal` (le dégradé bleu royal Quantum et
//! ses cinq orbes du skill `quantum-royal-glass-style`, en dérive lente),
//! `color` (couleur unie ou dégradé diagonal, tel que choisi) et `photo`
//! (texture « cover », flou pré-calculé une fois, voile de lisibilité
//! par-dessus). `video` et `trend` ne sont pas encore rendus : ils
//! retombent sur `royal`, comme tout asset photo illisible ou absent.
//!
//! Mouvement réduit : animations coupées dans les préférences ou choix
//! `Reduced` de la suite ⇒ orbes figées à leur position de repos et aucun
//! repaint périodique. Le `System` de la suite n'est pas lu ici (aucune
//! signature vérifiée ne l'expose) ; le choix explicite et la préférence
//! `animations` couvrent les deux réglages que l'utilisateur peut poser.

use std::sync::Arc;

use craft::theme::{Mode, ModeChoice, MotionChoice};
use egui::{Color32, Rect, pos2};
use filmcraft_engine::settings::background_asset_path;

use super::defaults;
use crate::FilmcraftApp;

/// Côté maximal de la texture photo : le fond est flouté et voilé, une
/// texture de fenêtre entière n'apporterait rien qu'un coût mémoire.
const PHOTO_MAX_SIDE: u32 = 1024;
/// Pixels décodés acceptés au plus (une photo importée fait 25 Mio au
/// plus, mais un PNG très compressible peut déclarer bien davantage).
const PHOTO_MAX_PIXELS: u64 = 64 * 1024 * 1024;
/// Taille du fichier photo relue au plus, comme à l'import.
const PHOTO_MAX_BYTES: u64 = 25 * 1024 * 1024;

/// Peint le fond choisi derrière les panneaux, une fois par frame.
/// Appelé depuis [`super::follow_mode_pref`], le seul crochet par frame
/// de ce module, en tête de frame avant le shell : le `Ui` racine dessine
/// le shell et les panneaux sur cette même couche arrière, donc l'ordre
/// d'insertion décide — peint après eux, le fond opaque les recouvre.
pub fn paint(app: &FilmcraftApp, ctx: &egui::Context) {
    // Plein écran programme : le moniteur seul, fond neutre, rien derrière.
    if app.ui.fullscreen_program {
        return;
    }
    let appearance = &app.session.prefs.appearance;
    let prefs = appearance.background.clone().sanitized();
    let chosen = app.theme.accepted().suite.with_defaults(&defaults());
    let dark = match chosen.mode {
        ModeChoice::Light => false,
        ModeChoice::Dark => true,
        ModeChoice::System => craft::ui::runtime::env::system_appearance(ctx).appearance.mode.unwrap_or(Mode::Light) == Mode::Dark,
    };
    let reduced = !appearance.animations || chosen.motion == MotionChoice::Reduced;
    let rect = ctx.content_rect();
    if rect.width() < 1.0 || rect.height() < 1.0 {
        return;
    }
    let painter = ctx.layer_painter(egui::LayerId::background()).with_clip_rect(rect);
    match prefs.kind.as_str() {
        "color" => paint_color(&painter, rect, &prefs.color, &prefs.color_end),
        "photo" if paint_photo(app, ctx, &painter, rect, &prefs, dark) => {}
        // `royal`, et repli de `photo` illisible, `video` et `trend`
        // (pas encore rendus) : le fond royal de base, toujours là.
        _ => {
            let time = if reduced { None } else { Some(ctx.input(|i| i.time)) };
            paint_royal(&painter, rect, dark, time);
            if time.is_some() && ctx.input(|i| i.viewport().minimized) != Some(true) {
                // Dérive calme : 10 images par seconde suffisent, et
                // seulement tant que le fond royal animé est à l'écran.
                ctx.request_repaint_after(std::time::Duration::from_millis(100));
            }
        }
    }
}

/// Un orbe du fond royal : centre et rayon en fractions de la fenêtre,
/// couleur et opacité du skill (clair / sombre), période de dérive.
struct Orb {
    rgb: (u8, u8, u8),
    alpha_light: f32,
    alpha_dark: f32,
    center: (f32, f32),
    radius: f32,
    period: f64,
    phase: f64,
    drift: (f32, f32),
}

/// Les cinq orbes bleu royal du skill, positions et opacités reprises de
/// ses tokens `--orb-*` (rayons rapportés à la largeur de fenêtre).
const ORBS: [Orb; 5] = [
    Orb { rgb: (0x1d, 0x4e, 0xd8), alpha_light: 0.24, alpha_dark: 0.36, center: (0.10, 0.08), radius: 0.34, period: 36.0, phase: 0.0, drift: (0.09, 0.07) },
    Orb { rgb: (0x3b, 0x82, 0xf6), alpha_light: 0.20, alpha_dark: 0.28, center: (0.92, 0.30), radius: 0.30, period: 44.0, phase: 1.7, drift: (-0.08, 0.10) },
    Orb { rgb: (0x60, 0xa5, 0xfa), alpha_light: 0.18, alpha_dark: 0.24, center: (0.34, 0.94), radius: 0.29, period: 52.0, phase: 3.1, drift: (0.10, -0.08) },
    Orb { rgb: (0x25, 0x63, 0xeb), alpha_light: 0.15, alpha_dark: 0.20, center: (0.56, 0.52), radius: 0.22, period: 28.0, phase: 4.4, drift: (0.06, -0.05) },
    Orb { rgb: (0x1e, 0x40, 0xaf), alpha_light: 0.14, alpha_dark: 0.18, center: (0.88, 0.92), radius: 0.25, period: 40.0, phase: 5.6, drift: (-0.09, -0.07) },
];

/// Le centre d'un orbe à l'instant `time` (`None` : mouvement réduit,
/// position de repos), en coordonnées de fenêtre.
fn orb_center(orb: &Orb, rect: Rect, time: Option<f64>) -> egui::Pos2 {
    let (mut x, mut y) = orb.center;
    if let Some(t) = time {
        let angle = t * std::f64::consts::TAU / orb.period + orb.phase;
        x += orb.drift.0 * angle.sin() as f32;
        y += orb.drift.1 * angle.cos() as f32;
    }
    pos2(rect.min.x + x * rect.width(), rect.min.y + y * rect.height())
}

/// Un disque doux sans flou GPU : anneaux concentriques d'opacité
/// décroissante dont la somme au centre vaut `alpha`.
fn soft_orb(painter: &egui::Painter, center: egui::Pos2, radius: f32, rgb: (u8, u8, u8), alpha: f32) {
    const RINGS: usize = 14;
    for i in (1..=RINGS).rev() {
        let f = i as f32 / RINGS as f32;
        let a = alpha * 1.5 * (1.0 - f * f) / RINGS as f32;
        let color = Color32::from_rgba_unmultiplied(rgb.0, rgb.1, rgb.2, (a.clamp(0.0, 1.0) * 255.0) as u8);
        painter.circle_filled(center, radius * f, color);
    }
}

/// Un quadrilatère aux quatre coins colorés (dégradés diagonaux).
fn gradient_quad(painter: &egui::Painter, rect: Rect, corners: [Color32; 4]) {
    let mut mesh = egui::Mesh::default();
    for (point, color) in [(rect.left_top(), corners[0]), (rect.right_top(), corners[1]), (rect.left_bottom(), corners[2]), (rect.right_bottom(), corners[3])] {
        mesh.colored_vertex(point, color);
    }
    mesh.add_triangle(0, 1, 2);
    mesh.add_triangle(1, 2, 3);
    painter.add(mesh);
}

/// Le fond royal : dégradé de base du skill (`--bg-gradient`) et orbes.
fn paint_royal(painter: &egui::Painter, rect: Rect, dark: bool, time: Option<f64>) {
    let corners = if dark {
        [Color32::from_rgb(0x06, 0x0a, 0x14), Color32::from_rgb(0x0b, 0x12, 0x22), Color32::from_rgb(0x08, 0x0e, 0x1c), Color32::from_rgb(0x0b, 0x12, 0x22)]
    } else {
        [Color32::from_rgb(0xf1, 0xf5, 0xfc), Color32::from_rgb(0xe8, 0xef, 0xfc), Color32::from_rgb(0xf4, 0xf7, 0xfc), Color32::from_rgb(0xe8, 0xef, 0xfc)]
    };
    gradient_quad(painter, rect, corners);
    for orb in &ORBS {
        let alpha = if dark { orb.alpha_dark } else { orb.alpha_light };
        soft_orb(painter, orb_center(orb, rect, time), orb.radius * rect.width(), orb.rgb, alpha);
    }
}

/// `#rrggbb` en couleur, `None` pour toute autre forme.
fn parse_hex(s: &str) -> Option<Color32> {
    let hex = s.strip_prefix('#')?;
    if hex.len() != 6 || !hex.bytes().all(|b| b.is_ascii_hexdigit()) {
        return None;
    }
    let channel = |i: usize| u8::from_str_radix(hex.get(i..i + 2)?, 16).ok();
    Some(Color32::from_rgb(channel(0)?, channel(2)?, channel(4)?))
}

/// Le fond couleur : unie, ou dégradé diagonal vers `color_end`. Aucun
/// voile : la couleur choisie est celle montrée (le voile protège la
/// lisibilité sur photo, les panneaux restent opaques par-dessus).
fn paint_color(painter: &egui::Painter, rect: Rect, color: &str, color_end: &str) {
    let start = parse_hex(color).unwrap_or_else(|| Color32::from_rgb(0x1d, 0x4e, 0xd8));
    match parse_hex(color_end) {
        Some(end) => {
            let mid = start.lerp_to_gamma(end, 0.5);
            gradient_quad(painter, rect, [start, mid, mid, end]);
        }
        None => {
            painter.rect_filled(rect, 0.0, start);
        }
    }
}

/// La photo de fond en cache dans le contexte : sa clé (asset + flou) et
/// sa texture, `None` si le décodage a échoué (on ne réessaie pas à
/// chaque frame ; le nom par hash rend le contenu immuable).
#[derive(Clone)]
struct CachedPhoto {
    key: String,
    texture: Option<(egui::TextureHandle, [usize; 2])>,
}

fn photo_cache_id() -> egui::Id {
    egui::Id::unique("yourcut.background.photo")
}

/// Peint la photo « cover » et son voile ; `false` si elle est absente
/// ou illisible, l'appelant retombe alors sur le fond royal.
fn paint_photo(
    app: &FilmcraftApp,
    ctx: &egui::Context,
    painter: &egui::Painter,
    rect: Rect,
    prefs: &filmcraft_engine::settings::BackgroundPrefs,
    dark: bool,
) -> bool {
    let key = format!("{}|{}", prefs.asset, prefs.blur.round() as i32);
    let cached: Option<Arc<CachedPhoto>> = ctx.data(|d| d.get_temp(photo_cache_id()));
    let photo = match cached.filter(|c| c.key == key) {
        Some(c) => c,
        None => {
            let texture = load_photo(app, ctx, prefs);
            if texture.is_none() {
                log::warn!("the background photo could not be loaded; the royal background is shown instead");
            }
            let fresh = Arc::new(CachedPhoto { key, texture });
            ctx.data_mut(|d| d.insert_temp(photo_cache_id(), Arc::clone(&fresh)));
            fresh
        }
    };
    let Some((texture, size)) = &photo.texture else { return false };
    painter.image(texture.id(), rect, cover_uv(rect, size[0], size[1]), Color32::WHITE);
    // Voile de lisibilité : la surface de base du thème, à l'opacité
    // choisie (bornée 0.45..=0.85 par les préférences assainies).
    let (r, g, b) = if dark { (0x06, 0x0a, 0x14) } else { (0xe8, 0xef, 0xfc) };
    let veil = Color32::from_rgba_unmultiplied(r, g, b, (prefs.veil.clamp(0.0, 1.0) * 255.0) as u8);
    painter.rect_filled(rect, 0.0, veil);
    true
}

/// Décode la photo importée, la réduit, la floute (pré-calculé, jamais
/// par frame) et la téléverse en texture. Le décodage JPEG/WebP vient
/// des features `image` unifiées par `filmcraft-media`, dépendance
/// obligatoire de ce crate ; ce crate ne déclare que `png`.
fn load_photo(app: &FilmcraftApp, ctx: &egui::Context, prefs: &filmcraft_engine::settings::BackgroundPrefs) -> Option<(egui::TextureHandle, [usize; 2])> {
    let dir = app.session.backgrounds_dir()?;
    let path = background_asset_path(&dir, &prefs.asset)?;
    if std::fs::metadata(&path).map(|m| m.len()).unwrap_or(u64::MAX) > PHOTO_MAX_BYTES {
        return None;
    }
    let bytes = std::fs::read(&path).ok()?;
    if bytes.len() as u64 > PHOTO_MAX_BYTES {
        return None;
    }
    let rgba = image::load_from_memory(&bytes).ok()?.into_rgba8();
    let (w, h) = rgba.dimensions();
    if w == 0 || h == 0 || u64::from(w) * u64::from(h) > PHOTO_MAX_PIXELS {
        return None;
    }
    let (mut pixels, w, h) = downscale_rgba(&rgba.into_raw(), w, h, PHOTO_MAX_SIDE);
    // Le flou des préférences (0..=40) rapporté à la texture réduite.
    let radius = (prefs.blur * 0.6).round().clamp(0.0, 24.0) as usize;
    if radius > 0 {
        pixels = box_blur_rgba(&pixels, w, h, radius);
        pixels = box_blur_rgba(&pixels, w, h, radius);
    }
    let image = egui::ColorImage::from_rgba_unmultiplied([w as usize, h as usize], &pixels);
    let texture = ctx.load_texture("yourcut.background.photo", image, egui::TextureOptions::LINEAR);
    Some((texture, [w as usize, h as usize]))
}

/// Le rectangle UV qui remplit `rect` avec une image `w`×`h` sans la
/// déformer (« cover » : on rogne le côté en trop, centré).
fn cover_uv(rect: Rect, w: usize, h: usize) -> Rect {
    if w == 0 || h == 0 || rect.width() <= 0.0 || rect.height() <= 0.0 {
        return Rect::from_min_max(pos2(0.0, 0.0), pos2(1.0, 1.0));
    }
    let image_aspect = w as f32 / h as f32;
    let rect_aspect = rect.width() / rect.height();
    let (mut u, mut v) = (1.0f32, 1.0f32);
    if image_aspect > rect_aspect {
        u = rect_aspect / image_aspect;
    } else {
        v = image_aspect / rect_aspect;
    }
    Rect::from_min_max(pos2((1.0 - u) / 2.0, (1.0 - v) / 2.0), pos2((1.0 + u) / 2.0, (1.0 + v) / 2.0))
}

/// Réduit une image RGBA par moyenne de blocs pour que son plus grand
/// côté tienne dans `max_side` ; inchangée si elle y tient déjà.
fn downscale_rgba(pixels: &[u8], w: u32, h: u32, max_side: u32) -> (Vec<u8>, u32, u32) {
    if w <= max_side && h <= max_side {
        return (pixels.to_vec(), w, h);
    }
    let scale = f64::from(max_side) / f64::from(w.max(h));
    let dw = ((f64::from(w) * scale).round() as u32).max(1);
    let dh = ((f64::from(h) * scale).round() as u32).max(1);
    let mut out = vec![0u8; (dw * dh * 4) as usize];
    for dy in 0..dh {
        let y0 = (u64::from(dy) * u64::from(h) / u64::from(dh)) as u32;
        let y1 = (((u64::from(dy) + 1) * u64::from(h) / u64::from(dh)) as u32).max(y0 + 1).min(h);
        for dx in 0..dw {
            let x0 = (u64::from(dx) * u64::from(w) / u64::from(dw)) as u32;
            let x1 = (((u64::from(dx) + 1) * u64::from(w) / u64::from(dw)) as u32).max(x0 + 1).min(w);
            let mut sum = [0u64; 4];
            for y in y0..y1 {
                for x in x0..x1 {
                    let at = ((y * w + x) * 4) as usize;
                    for (c, s) in sum.iter_mut().enumerate() {
                        *s += u64::from(pixels.get(at + c).copied().unwrap_or(0));
                    }
                }
            }
            let n = u64::from(x1 - x0) * u64::from(y1 - y0);
            let at = ((dy * dw + dx) * 4) as usize;
            for (c, s) in sum.iter().enumerate() {
                out[at + c] = (s / n.max(1)) as u8;
            }
        }
    }
    (out, dw, dh)
}

/// Flou boîte séparable (sommes préfixes, bords clampés) sur RGBA.
fn box_blur_rgba(pixels: &[u8], w: u32, h: u32, radius: usize) -> Vec<u8> {
    if radius == 0 || w == 0 || h == 0 {
        return pixels.to_vec();
    }
    let (w, h) = (w as usize, h as usize);
    let mut tmp = vec![0u8; pixels.len()];
    // Horizontal.
    for y in 0..h {
        for c in 0..4 {
            let mut prefix = vec![0u32; w + 1];
            for x in 0..w {
                prefix[x + 1] = prefix[x] + u32::from(pixels.get((y * w + x) * 4 + c).copied().unwrap_or(0));
            }
            for x in 0..w {
                let x0 = x.saturating_sub(radius);
                let x1 = (x + radius + 1).min(w);
                tmp[(y * w + x) * 4 + c] = ((prefix[x1] - prefix[x0]) / (x1 - x0) as u32) as u8;
            }
        }
    }
    // Vertical, depuis le résultat horizontal.
    let mut out = vec![0u8; pixels.len()];
    for x in 0..w {
        for c in 0..4 {
            let mut prefix = vec![0u32; h + 1];
            for y in 0..h {
                prefix[y + 1] = prefix[y] + u32::from(tmp[(y * w + x) * 4 + c]);
            }
            for y in 0..h {
                let y0 = y.saturating_sub(radius);
                let y1 = (y + radius + 1).min(h);
                out[(y * w + x) * 4 + c] = ((prefix[y1] - prefix[y0]) / (y1 - y0) as u32) as u8;
            }
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hex_colours_parse_and_refuse_the_rest() {
        assert_eq!(parse_hex("#1D4ED8"), Some(Color32::from_rgb(0x1d, 0x4e, 0xd8)));
        assert_eq!(parse_hex("#60a5fa"), Some(Color32::from_rgb(0x60, 0xa5, 0xfa)));
        for bad in ["", "1D4ED8", "#1D4ED", "#1D4ED80", "#zzzzzz", "#12 456"] {
            assert_eq!(parse_hex(bad), None, "{bad}");
        }
    }

    #[test]
    fn cover_uv_crops_the_long_side_centred() {
        let wide = Rect::from_min_max(pos2(0.0, 0.0), pos2(1600.0, 900.0));
        // Image carrée dans une fenêtre 16:9 : on rogne haut et bas.
        let uv = cover_uv(wide, 1000, 1000);
        assert_eq!((uv.min.x, uv.max.x), (0.0, 1.0));
        assert!((uv.height() - 0.5625).abs() < 1e-6, "{uv:?}");
        assert!((uv.center().y - 0.5).abs() < 1e-6);
        // Image 21:9 dans la même fenêtre : on rogne les côtés.
        let uv = cover_uv(wide, 2100, 900);
        assert_eq!((uv.min.y, uv.max.y), (0.0, 1.0));
        assert!(uv.width() < 1.0 && (uv.center().x - 0.5).abs() < 1e-6, "{uv:?}");
        // Même format : aucun rognage.
        assert_eq!(cover_uv(wide, 1600, 900), Rect::from_min_max(pos2(0.0, 0.0), pos2(1.0, 1.0)));
    }

    #[test]
    fn downscale_averages_blocks_and_keeps_small_images() {
        // 4×1 noir, blanc, noir, blanc -> 2×1 gris moyen.
        let px: Vec<u8> = [0u8, 255, 0, 255].iter().flat_map(|v| [*v, *v, *v, 255]).collect();
        let (out, w, h) = downscale_rgba(&px, 4, 1, 2);
        assert_eq!((w, h), (2, 1));
        assert_eq!(out, vec![127, 127, 127, 255, 127, 127, 127, 255]);
        let (same, w, h) = downscale_rgba(&px, 4, 1, 1024);
        assert_eq!((same, w, h), (px, 4, 1));
    }

    #[test]
    fn blur_keeps_uniform_images_and_spreads_an_impulse() {
        let uniform = vec![200u8, 100, 50, 255].repeat(9 * 9);
        assert_eq!(box_blur_rgba(&uniform, 9, 9, 3), uniform);
        let mut impulse = vec![0u8; 9 * 9 * 4];
        impulse[(4 * 9 + 4) * 4] = 255;
        let blurred = box_blur_rgba(&impulse, 9, 9, 2);
        let centre = blurred[(4 * 9 + 4) * 4];
        assert!(centre > 0 && centre < 255, "centre {centre}");
        assert!(blurred[(4 * 9 + 5) * 4] > 0, "le voisin reçoit de la lumière");
        assert_eq!(box_blur_rgba(&impulse, 9, 9, 0), impulse);
    }

    #[test]
    fn reduced_motion_freezes_orbs_at_rest() {
        let rect = Rect::from_min_max(pos2(0.0, 0.0), pos2(1600.0, 900.0));
        for orb in &ORBS {
            let rest = orb_center(orb, rect, None);
            assert_eq!(rest, pos2(orb.center.0 * 1600.0, orb.center.1 * 900.0));
            // La dérive reste dans l'amplitude déclarée, jamais un saut.
            for t in [0.0, 7.0, 31.0, 123.0] {
                let moved = orb_center(orb, rect, Some(t));
                assert!((moved.x - rest.x).abs() <= orb.drift.0.abs() * 1600.0 + 0.01);
                assert!((moved.y - rest.y).abs() <= orb.drift.1.abs() * 900.0 + 0.01);
            }
        }
    }

    /// Les trois fonds peignent sans paniquer sur la couche arrière,
    /// clair et sombre, animé et figé.
    #[test]
    fn backgrounds_paint_headless() {
        let ctx = egui::Context::default();
        for dark in [true, false] {
            for time in [None, Some(12.5)] {
                ctx.run_ui(egui::RawInput::default(), |ui| {
                    let rect = ui.max_rect();
                    let painter = ui.ctx().layer_painter(egui::LayerId::background()).with_clip_rect(rect);
                    paint_royal(&painter, rect, dark, time);
                    paint_color(&painter, rect, "#3730A3", "#0369A1");
                    paint_color(&painter, rect, "#3730A3", "");
                })
                .textures_delta
                .clear();
            }
        }
    }
}
