//! Fond d'interface Quantum Royal (page Effets) : dégradé bleu royal et cinq
//! orbes du skill `quantum-royal-glass-style`, peints sur la couche arrière
//! d'egui (`LayerId::background`), derrière les panneaux — même rendu que les
//! pages Montage (`filmcraft` `appearance::background_render`) et Audio
//! (`soundcraft` `theme::background`). L'en-tête et la barre de menus, en
//! verre translucide (`Tokens::glass_header`), laissent voir le fond ; les
//! panneaux restent opaques (egui n'a pas de flou d'arrière-plan) et le
//! moniteur peint son pasteboard neutre opaque par-dessus : le jugement des
//! couleurs n'est jamais teinté par le fond. Le rendu des fonds
//! modifiables (couleur/photo voilée, [`BackgroundChoice`]) est prêt et
//! testé ; Effets ne l'expose pas encore à l'utilisateur, faute de
//! préférence/import branchés (zone préférences), donc l'appelant peint
//! `Royal` — aucun fond n'est promis dans l'interface tant que ce n'est
//! pas branché.
//!
//! Mouvement réduit : `reduced` fige les orbes à leur position de repos et
//! coupe le repaint périodique. Effets n'a pas encore de préférence dédiée
//! (contrairement à l'Audio) : [`reduced_motion`] lit le levier egui
//! (`animation_time == 0`, posé par un futur réglage ou l'hôte) et la
//! variable d'environnement `YOURCUT_REDUCED_MOTION=1` ; l'appelant fige
//! aussi pendant la lecture, pour ne pas voler de CPU à la preview.
//!
//! Repaint gaté : le fond ne demande jamais de repaint quand la fenêtre est
//! occluded ou minimisée, ni pendant la lecture ([`paint_with_playback`]
//! fige alors les orbes sur place, sans saut ni rattrapage à la reprise).
//! Un état occluded/minimisé inconnu (`None`, plateforme qui ne le rapporte
//! pas) reste traité comme visible, sinon l'animation mourrait sur ces
//! plateformes.

use std::sync::OnceLock;

use egui::{Color32, Rect, pos2};

/// Le mouvement réduit demandé à l'interface : `animation_time` egui à zéro
/// ou `YOURCUT_REDUCED_MOTION` valant `1`/`true` (lu une fois). Un futur
/// réglage Apparence remplacera ces deux leviers sans toucher au rendu.
pub fn reduced_motion(ctx: &egui::Context) -> bool {
    static ENV: OnceLock<bool> = OnceLock::new();
    let env = *ENV.get_or_init(|| std::env::var("YOURCUT_REDUCED_MOTION").is_ok_and(|v| matches!(v.trim().to_ascii_lowercase().as_str(), "1" | "true")));
    env || ctx.global_style().animation_time <= 0.0
}

/// La dérive n'avance que si elle est visible et ne vole rien à la lecture :
/// mouvement réduit, lecture, fenêtre occluded ou minimisée la gèlent, et
/// sans dérive il n'y a aucun repaint périodique à demander.
fn should_animate(reduced: bool, playing: bool, occluded: Option<bool>, minimized: Option<bool>) -> bool {
    !reduced && !playing && occluded != Some(true) && minimized != Some(true)
}

/// Phase de dérive accumulée frame par frame, plutôt que l'horloge murale :
/// geler (lecture, fenêtre cachée) puis reprendre ne fait pas sauter les
/// orbes, et un long blocage d'interface ne se rattrape pas d'un coup.
#[derive(Clone, Copy)]
struct OrbClock {
    phase: f64,
    last_wall: f64,
}

impl OrbClock {
    /// Au plus un quart de seconde de dérive par frame : le repaint gaté
    /// vise 10 images par seconde, tout écart plus grand est un gel ou un
    /// blocage, pas du mouvement à rattraper.
    const MAX_STEP: f64 = 0.25;

    fn new(now: f64) -> Self {
        Self { phase: now, last_wall: now }
    }

    /// Avance la phase si la dérive est active, retient toujours l'instant
    /// courant (l'intervalle gelé ne sera jamais ajouté), et rend la phase
    /// à peindre.
    fn advance(&mut self, now: f64, animate: bool) -> f64 {
        if animate {
            self.phase += (now - self.last_wall).clamp(0.0, Self::MAX_STEP);
        }
        self.last_wall = now;
        self.phase
    }
}

/// Peint le fond royal derrière les panneaux, une fois par frame.
/// `light` suit le thème actif, `reduced` le mouvement réduit. Sans état de
/// lecture connu, les orbes dérivent dès que la fenêtre est visible : pour
/// le gel pendant la lecture, appeler [`paint_with_playback`], qui fige
/// les orbes sur place plutôt qu'à la position de repos.
pub fn paint(ctx: &egui::Context, light: bool, reduced: bool) {
    paint_with_playback(ctx, light, reduced, false);
}

/// Comme [`paint`], mais `playing` fige les orbes sur place et coupe le
/// repaint du fond pendant toute la lecture, par défaut et quelle que soit
/// la préférence de mouvement réduit : la preview garde le CPU, et la
/// reprise repart de la position gelée, sans saut.
pub fn paint_with_playback(ctx: &egui::Context, light: bool, reduced: bool, playing: bool) {
    paint_choice(ctx, &BackgroundChoice::Royal, light, reduced, playing);
}

/// Le fond d'interface choisi (fonds modifiables YourCut, même sémantique
/// que la page Montage) : `Royal` par défaut, `Color` unie ou dégradé
/// diagonal, `Photo` déjà décodée par l'appelant, voilée pour la
/// lisibilité. Le rendu ne lit aucun fichier et ne décode rien : l'import
/// (validation, copie par hash, décodage borné) appartient à la zone
/// préférences, qui fournira le choix ; tant qu'elle ne le fait pas,
/// l'appelant peint `Royal`, donc aucun comportement ne change.
/// `video`/`trend` ne sont pas rendus ici (comme au Montage, ils
/// retombent sur `Royal` côté préférences).
#[derive(Clone, Default)]
pub enum BackgroundChoice {
    /// Dégradé bleu royal Quantum et ses cinq orbes en dérive lente.
    #[default]
    Royal,
    /// Couleur unie (`#rrggbb`) ou dégradé diagonal vers `color_end`
    /// (vide ou invalide = unie ; couleur invalide = bleu royal).
    Color { color: String, color_end: String },
    /// Photo « cover », flou pré-calculé une fois, voile de lisibilité
    /// borné 0,45..=0,85 (minimum mesuré WCAG AA, cf. docs/qa-fond-royal.md :
    /// en dessous, le texte secondaire échoue sur photo blanche/noire).
    /// `key` doit identifier le contenu (nom d'asset par hash) : c'est la
    /// clé du cache de texture, une même clé ne doit jamais porter deux
    /// images différentes. Image incohérente ou démesurée = repli `Royal`.
    Photo { key: String, image: std::sync::Arc<egui::ColorImage>, blur: f32, veil: f32 },
}

/// Côté maximal de la texture photo : le fond est flouté et voilé, une
/// texture de fenêtre entière n'apporterait rien qu'un coût mémoire.
const PHOTO_MAX_SIDE: u32 = 1024;
/// Pixels décodés acceptés au plus, même borne qu'au Montage.
const PHOTO_MAX_PIXELS: u64 = 64 * 1024 * 1024;

/// Peint le fond choisi derrière les panneaux, une fois par frame.
/// Mêmes garanties que [`paint_with_playback`] : mouvement réduit = orbes
/// au repos, lecture/fenêtre cachée = gel sur place, repaint seulement
/// quand le fond royal dérive visiblement (couleur et photo sont fixes,
/// aucun repaint périodique).
pub fn paint_choice(ctx: &egui::Context, choice: &BackgroundChoice, light: bool, reduced: bool, playing: bool) {
    let rect = ctx.content_rect();
    if rect.width() < 1.0 || rect.height() < 1.0 {
        return;
    }
    let painter = ctx.layer_painter(egui::LayerId::background()).with_clip_rect(rect);
    match choice {
        BackgroundChoice::Color { color, color_end } => paint_color(&painter, rect, color, color_end),
        BackgroundChoice::Photo { .. } if paint_photo(ctx, &painter, rect, choice, !light) => {}
        // Repli d'une photo incohérente : royal figé, sans repaint — le
        // choix fixe de l'utilisateur ne doit pas relancer la dérive.
        BackgroundChoice::Photo { .. } => paint_royal(&painter, rect, !light, None),
        BackgroundChoice::Royal => {
            let (now, occluded, minimized) = ctx.input(|i| (i.time, i.viewport().occluded, i.viewport().minimized));
            let animate = should_animate(reduced, playing, occluded, minimized);
            // Une phase par viewport : une fenêtre séparée ne doit pas faire
            // avancer ni geler celle de la fenêtre principale.
            let clock_id = egui::Id::new(("quantum-royal-background-clock", ctx.viewport_id()));
            let phase = ctx.data_mut(|d| d.get_temp_mut_or_insert_with(clock_id, || OrbClock::new(now)).advance(now, animate));
            // Mouvement réduit : position de repos. Lecture ou fenêtre
            // cachée : phase gelée, donc position tenue telle quelle.
            let time = if reduced { None } else { Some(phase) };
            paint_royal(&painter, rect, !light, time);
            if animate {
                // Dérive calme : 10 images par seconde suffisent, et
                // seulement tant que le fond animé est à l'écran.
                ctx.request_repaint_after(std::time::Duration::from_millis(100));
            }
        }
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
/// voile, comme au Montage : la couleur choisie est celle montrée, les
/// panneaux opaques portent le texte par-dessus.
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

/// La photo de fond en cache dans le contexte : sa clé (contenu + flou)
/// et sa texture, `None` si l'image fournie est incohérente (on ne
/// réessaie pas à chaque frame ; la clé identifie le contenu).
#[derive(Clone)]
struct CachedPhoto {
    key: String,
    texture: Option<(egui::TextureHandle, [usize; 2])>,
}

/// Peint la photo « cover » et son voile ; `false` si l'image est
/// incohérente, l'appelant retombe alors sur le fond royal.
fn paint_photo(ctx: &egui::Context, painter: &egui::Painter, rect: Rect, choice: &BackgroundChoice, dark: bool) -> bool {
    let BackgroundChoice::Photo { key, image, blur, veil } = choice else { return false };
    let blur = if blur.is_finite() { blur.clamp(0.0, 40.0) } else { 18.0 };
    let cache_key = format!("{key}|{}", blur.round() as i32);
    let cache_id = egui::Id::unique("yourcut.background.photo");
    let cached: Option<std::sync::Arc<CachedPhoto>> = ctx.data(|d| d.get_temp(cache_id));
    let photo = match cached.filter(|c| c.key == cache_key) {
        Some(c) => c,
        None => {
            let texture = prepare_photo(ctx, image, blur);
            if texture.is_none() {
                log::warn!("the background photo is unusable; the royal background is shown instead");
            }
            let fresh = std::sync::Arc::new(CachedPhoto { key: cache_key, texture });
            ctx.data_mut(|d| d.insert_temp(cache_id, std::sync::Arc::clone(&fresh)));
            fresh
        }
    };
    let Some((texture, size)) = &photo.texture else { return false };
    painter.image(texture.id(), rect, cover_uv(rect, size[0], size[1]), Color32::WHITE);
    // Voile de lisibilité : la surface de base du thème, opacité bornée
    // 0,45..=0,85 quoi que demande l'appelant (pire moment design-premium :
    // photo blanche en sombre, noire en clair).
    let veil = if veil.is_finite() { veil.clamp(0.45, 0.85) } else { 0.45 };
    let (r, g, b) = if dark { (0x06, 0x0a, 0x14) } else { (0xe8, 0xef, 0xfc) };
    painter.rect_filled(rect, 0.0, Color32::from_rgba_unmultiplied(r, g, b, (veil * 255.0) as u8));
    true
}

/// Réduit la photo fournie, la floute (pré-calculé, jamais par frame) et
/// la téléverse en texture ; `None` si ses dimensions sont incohérentes
/// ou au-delà de la borne de pixels.
fn prepare_photo(ctx: &egui::Context, image: &egui::ColorImage, blur: f32) -> Option<(egui::TextureHandle, [usize; 2])> {
    let [w, h] = image.size;
    if w == 0 || h == 0 || image.pixels.len() != w.checked_mul(h)? || (w as u64) * (h as u64) > PHOTO_MAX_PIXELS {
        return None;
    }
    let raw: Vec<u8> = image.pixels.iter().flat_map(|c| [c.r(), c.g(), c.b(), c.a()]).collect();
    let (mut pixels, w, h) = downscale_rgba(&raw, w as u32, h as u32, PHOTO_MAX_SIDE);
    // Le flou demandé (0..=40) rapporté à la texture réduite.
    let radius = (blur * 0.6).round().clamp(0.0, 24.0) as usize;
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

/// Les coins du dégradé de base du skill (`--bg-gradient`), clair / sombre.
fn gradient_corners(dark: bool) -> [Color32; 4] {
    if dark {
        [Color32::from_rgb(0x06, 0x0a, 0x14), Color32::from_rgb(0x0b, 0x12, 0x22), Color32::from_rgb(0x08, 0x0e, 0x1c), Color32::from_rgb(0x0b, 0x12, 0x22)]
    } else {
        [Color32::from_rgb(0xf1, 0xf5, 0xfc), Color32::from_rgb(0xe8, 0xef, 0xfc), Color32::from_rgb(0xf4, 0xf7, 0xfc), Color32::from_rgb(0xe8, 0xef, 0xfc)]
    }
}

/// Le fond royal : dégradé de base du skill et orbes.
fn paint_royal(painter: &egui::Painter, rect: Rect, dark: bool, time: Option<f64>) {
    gradient_quad(painter, rect, gradient_corners(dark));
    for orb in &ORBS {
        let alpha = if dark { orb.alpha_dark } else { orb.alpha_light };
        soft_orb(painter, orb_center(orb, rect, time), orb.radius * rect.width(), orb.rgb, alpha);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::theme::{ThemeKind, Tokens};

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

    #[test]
    fn gradient_and_orbs_stay_royal_blue() {
        // Bleu dominant partout, sombre en dark et clair en light : le fond
        // ne doit jamais virer au violet/rose ni écraser le texte par-dessus.
        for (dark, corners) in [(true, gradient_corners(true)), (false, gradient_corners(false))] {
            for c in corners {
                assert!(c.b() > c.r() && c.b() >= c.g(), "{c:?} must stay blue-dominant");
                if dark {
                    assert!(c.b() < 0x40, "{c:?} too bright for the dark background");
                } else {
                    assert!(c.r() > 0xd0, "{c:?} too dark for the light background");
                }
            }
        }
        for orb in &ORBS {
            assert!(orb.rgb.2 > orb.rgb.0, "orb {:?} must stay blue-dominant", orb.rgb);
            assert!(orb.alpha_dark > orb.alpha_light && orb.alpha_dark < 0.5);
        }
    }

    /// Le moniteur reste neutre : le pasteboard de chaque thème est un gris
    /// opaque, jamais teinté par le fond royal peint derrière les panneaux.
    #[test]
    fn monitor_pasteboard_stays_neutral_opaque() {
        for kind in [ThemeKind::Dark, ThemeKind::Darker, ThemeKind::Light] {
            let pasteboard = Tokens::for_kind(kind).pasteboard;
            assert_eq!((pasteboard.r(), pasteboard.g(), pasteboard.b()), (pasteboard.r(), pasteboard.r(), pasteboard.r()), "{kind:?}");
            assert_eq!(pasteboard.a(), 255, "{kind:?} pasteboard must be opaque");
        }
    }

    #[test]
    fn drift_and_repaint_are_gated() {
        // Visible, hors lecture, mouvement plein : la dérive avance.
        assert!(should_animate(false, false, Some(false), Some(false)));
        // État inconnu (plateforme muette) : visible par défaut.
        assert!(should_animate(false, false, None, None));
        // Chaque gel suffit, seul.
        assert!(!should_animate(true, false, Some(false), Some(false)), "reduced motion");
        assert!(!should_animate(false, true, Some(false), Some(false)), "playback");
        assert!(!should_animate(false, false, Some(true), Some(false)), "occluded");
        assert!(!should_animate(false, false, Some(false), Some(true)), "minimized");
    }

    #[test]
    fn frozen_clock_resumes_without_a_jump() {
        let mut clock = OrbClock::new(10.0);
        assert!((clock.advance(10.1, true) - 10.1).abs() < 1e-9);
        // Long gel (lecture ou fenêtre cachée) : phase tenue telle quelle.
        let frozen = clock.advance(70.0, false);
        assert!((frozen - 10.1).abs() < 1e-9);
        assert_eq!(clock.advance(130.0, false), frozen);
        // Reprise : seul le pas courant compte, jamais l'intervalle gelé.
        assert!((clock.advance(130.1, true) - 10.2).abs() < 1e-6);
        // Long blocage visible : pas plafonné, pas de rattrapage d'un coup.
        let stalled = clock.advance(200.0, true);
        assert!(stalled > 10.2 && stalled <= 10.2 + OrbClock::MAX_STEP);
    }

    /// Le repaint périodique du fond n'est demandé que fenêtre visible et
    /// hors lecture : occluded, minimisée, lecture ou mouvement réduit le
    /// coupent, tout en peignant quand même la frame courante.
    #[test]
    fn background_repaint_is_gated_headless() {
        let run = |info: egui::ViewportInfo, reduced: bool, playing: bool| {
            let ctx = egui::Context::default();
            let raw = || egui::RawInput { viewports: [(egui::ViewportId::ROOT, info.clone())].into_iter().collect(), ..Default::default() };
            // egui's first passes ask for an immediate repaint while fonts and theme settle
            // (delay 0 whatever the background does); the gating is measured once settled,
            // as in soundcraft's background test.
            for _ in 0..3 {
                let mut warm = ctx.run_ui(raw(), |ui| paint_with_playback(ui.ctx(), false, reduced, playing));
                warm.textures_delta.clear();
            }
            let mut output = ctx.run_ui(raw(), |ui| paint_with_playback(ui.ctx(), false, reduced, playing));
            output.textures_delta.clear();
            assert!(!output.shapes.is_empty(), "the current frame must still paint");
            output.viewport_output[&egui::ViewportId::ROOT].repaint_delay
        };
        let visible = egui::ViewportInfo { occluded: Some(false), minimized: Some(false), ..Default::default() };
        let calm = std::time::Duration::from_millis(100);
        assert_eq!(run(visible.clone(), false, false), calm, "visible drift asks for its calm repaint");
        assert!(run(egui::ViewportInfo { occluded: Some(true), ..visible.clone() }, false, false) > calm, "occluded");
        assert!(run(egui::ViewportInfo { minimized: Some(true), ..visible.clone() }, false, false) > calm, "minimized");
        assert!(run(visible.clone(), false, true) > calm, "playback");
        assert!(run(visible, true, false) > calm, "reduced motion");
    }

    /// Le fond peint sans paniquer sur la couche arrière, clair et sombre,
    /// animé et figé (mouvement réduit).
    #[test]
    fn background_paints_headless() {
        let ctx = egui::Context::default();
        for light in [false, true] {
            for reduced in [false, true] {
                let mut output = ctx.run_ui(egui::RawInput::default(), |ui| {
                    paint(ui.ctx(), light, reduced);
                });
                output.textures_delta.clear();
                assert!(!output.shapes.is_empty(), "the royal background must paint shapes (light={light}, reduced={reduced})");
            }
        }
    }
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
        let uv = cover_uv(wide, 1000, 1000);
        assert_eq!((uv.min.x, uv.max.x), (0.0, 1.0));
        assert!((uv.height() - 0.5625).abs() < 1e-6, "{uv:?}");
        assert_eq!(cover_uv(wide, 1600, 900), Rect::from_min_max(pos2(0.0, 0.0), pos2(1.0, 1.0)));
    }

    /// Les fonds modifiables peignent sans paniquer, clair et sombre ;
    /// une photo incohérente retombe sur le royal au lieu d'un écran vide,
    /// et couleur/photo fixes ne demandent aucun repaint périodique.
    #[test]
    fn custom_backgrounds_paint_headless_and_fall_back() {
        let photo = |key: &str, size: [usize; 2], pixels: Vec<Color32>| BackgroundChoice::Photo {
            key: key.into(),
            image: std::sync::Arc::new(egui::ColorImage { size, source_size: egui::Vec2::ZERO, pixels }),
            blur: 18.0,
            veil: 0.0, // sous le minimum : le rendu borne à 0,45
        };
        let choices = [
            BackgroundChoice::Color { color: "#3730A3".into(), color_end: "#0369A1".into() },
            BackgroundChoice::Color { color: "pas-une-couleur".into(), color_end: String::new() },
            photo("blanche", [8, 8], vec![Color32::WHITE; 64]),
            photo("incoherente", [8, 8], vec![Color32::WHITE; 3]),
            photo("vide", [0, 0], Vec::new()),
        ];
        for choice in &choices {
            for light in [false, true] {
                let ctx = egui::Context::default();
                // Settle egui's first passes first (immediate repaint, photo texture upload):
                // a fixed background is judged on the steady frame, not the settling ones,
                // as in soundcraft's background test.
                for _ in 0..3 {
                    let mut warm = ctx.run_ui(egui::RawInput::default(), |ui| {
                        paint_choice(ui.ctx(), choice, light, false, false);
                    });
                    warm.textures_delta.clear();
                }
                let mut output = ctx.run_ui(egui::RawInput::default(), |ui| {
                    paint_choice(ui.ctx(), choice, light, false, false);
                });
                output.textures_delta.clear();
                assert!(!output.shapes.is_empty(), "le fond choisi doit peindre (light={light})");
                let delay = output.viewport_output[&egui::ViewportId::ROOT].repaint_delay;
                assert!(delay > std::time::Duration::from_millis(100), "un fond fixe ne demande pas de repaint périodique : {delay:?}");
            }
        }
    }
}
