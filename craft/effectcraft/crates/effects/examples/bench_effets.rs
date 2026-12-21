//! Benchmark local fidélité/perf des effets EffectCraft (YourCut).
//!
//! Zone : `docs/parite/effets.md`, chantier « preuve réelle fidélité/perf ».
//! Aucun commit associé : script de mesure local, reproductible via
//! `scripts/bench-effets.sh` à la racine du dépôt YourCut.
//!
//! Ce que ça mesure, sur une frame synthétique déterministe (dégradé,
//! damier, formes à bords nets, patch vert pour le keying, point chaud
//! pour le glow, bord alpha prémultiplié) :
//! - perf CPU : temps médian/p95 par frame (`apply`, chemin CPU f32),
//!   à 640×360 et 1920×1080, warmup exclu, itérations adaptatives ;
//! - déterminisme : deux rendus identiques comparés par
//!   `fidelity::compare_frames` (MAE/max) — un MAE ≠ 0 signale un effet
//!   non déterministe à seed/temps égaux ;
//! - activité : MAE sortie vs entrée (recadrée sur le rectangle d'entrée)
//!   — un MAE = 0 signale un probable no-op aux paramètres choisis ;
//! - santé : échantillons non finis (NaN/∞) dans la sortie.
//!
//! Ce que ça ne mesure PAS : la fidélité pixel vs After Effects (aucun
//! corpus de référence AE dans le dépôt), le chemin GPU, la GUI, ni le
//! tracking/roto sur vidéo réelle. Déterminisme ≠ fidélité AE.
//!
//! Usage : `bench_effets [--json] [--dump-params] [id-effet ...]`

use std::collections::HashMap;
use std::time::Instant;

use effectcraft_effects::fidelity::compare_frames;
use effectcraft_effects::{Buf, EffectCtx, EffectEnv, Params, apply, default_value, find};
use effectcraft_keyframe::Value;
use effectcraft_raster::Image;

/// Échantillon représentatif : catégories du motion design premium
/// (blur, glow, couleur, distorsion, grain, transition, ombre) + les
/// lourds connus (keying, particules — le seul « Partial » du registre,
/// fractal CPU-only). Overrides validés contre le registre au runtime :
/// un id de paramètre inconnu est signalé, jamais appliqué en silence.
const SAMPLE: &[(&str, &[(&str, f64)])] = &[
    ("ec.blur.gaussian", &[("blurriness", 24.0)]),
    ("ec.stylize.glow", &[("glowThreshold", 40.0), ("glowRadius", 40.0), ("glowIntensity", 2.0)]),
    ("ec.color.huesaturation", &[("masterHue", 30.0), ("masterSaturation", 40.0)]),
    ("ec.color.levels", &[("gamma", 1.4)]),
    ("ec.distort.turbulentdisplace", &[("amount", 30.0), ("size", 60.0)]),
    ("ec.distort.transform", &[("scale", 110.0), ("rotation", 8.0)]),
    ("ec.noise.addgrain", &[("intensity", 0.5)]),
    ("ec.generate.fractal", &[("contrast", 140.0)]),
    ("ec.keying.keylight", &[]),
    ("ec.sim.ccparticleworld", &[("birthRate", 4.0)]),
    ("ec.transition.linearwipe", &[("completion", 50.0)]),
    ("ec.perspective.dropshadow", &[("distance", 24.0), ("softness", 18.0)]),
];

/// Frame synthétique déterministe, alpha prémultiplié.
fn synthetic(w: u32, h: u32) -> Image {
    let mut img = Image::new(w, h);
    let (wf, hf) = (w as f32, h as f32);
    for y in 0..h {
        for x in 0..w {
            let (u, v) = (x as f32 / wf, y as f32 / hf);
            // Fond : dégradé bleu royal -> noir violacé.
            let mut px = [0.11 + 0.25 * u, 0.10 + 0.18 * v, 0.35 + 0.45 * (1.0 - v), 1.0];
            // Damier fin (hautes fréquences : blur/grain/distorsion).
            if ((x / 8) + (y / 8)) % 2 == 0 {
                px = [px[0] * 0.55, px[1] * 0.55, px[2] * 0.55, 1.0];
            }
            // Rectangle crème à bord net (titre/lower-third).
            if (0.18..0.82).contains(&u) && (0.38..0.62).contains(&v) {
                px = [0.95, 0.92, 0.85, 1.0];
            }
            // Patch vert pur (keying).
            if u > 0.78 && v < 0.30 {
                px = [0.0, 0.85, 0.0, 1.0];
            }
            // Point chaud (glow).
            let d2 = (u - 0.30).powi(2) + (v - 0.25).powi(2);
            if d2 < 0.004 {
                px = [1.6, 1.5, 1.3, 1.0];
            }
            // Bord alpha à gauche, prémultiplié.
            if u < 0.06 {
                let a = u / 0.06;
                px = [px[0] * a, px[1] * a, px[2] * a, a];
            }
            img.data[(y * w + x) as usize] = px;
        }
    }
    img
}

fn params_for(id: &str, overrides: &[(&str, f64)], size: [f64; 2]) -> (Params, Vec<String>) {
    let spec = match find(id) {
        Some(s) => s,
        None => return (Params { values: HashMap::new() }, vec![format!("effet inconnu: {id}")]),
    };
    let mut values: HashMap<String, Value> =
        spec.params.iter().map(|p| (p.id.to_string(), default_value(p, size))).collect();
    let mut warnings = Vec::new();
    for (k, v) in overrides {
        if values.contains_key(*k) {
            values.insert((*k).to_string(), Value::Scalar(*v));
        } else {
            warnings.push(format!("paramètre inconnu ignoré: {id}.{k}"));
        }
    }
    (Params { values }, warnings)
}

fn run_once(id: &str, overrides: &[(&str, f64)], img: &Image, time: f64) -> Buf {
    let spec = find(id).expect("effet du sample présent au registre");
    let size = [img.width as f64, img.height as f64];
    let (params, _) = params_for(id, overrides, size);
    let env = EffectEnv { frame_rate: 30.0, comp_time: time, ..Default::default() };
    let ctx = EffectCtx { params: &params, time, layer_size: size, seed: 1, adjustment: false, env };
    apply(spec, &ctx, Buf { img: img.clone(), offset: [0.0, 0.0], scale: 1.0 })
}

/// MAE sortie vs entrée, sortie recadrée sur le rectangle d'entrée
/// (l'origine d'entrée est à `offset` dans la sortie). `None` si le
/// recadrage est impossible (sortie plus petite / décalée hors cadre).
fn changed_mae(input: &Image, out: &Buf) -> Option<f64> {
    let (ox, oy) = (out.offset[0].round() as i64, out.offset[1].round() as i64);
    let (w, h) = (input.width as i64, input.height as i64);
    if ox < 0 || oy < 0 || ox + w > out.img.width as i64 || oy + h > out.img.height as i64 {
        return None;
    }
    let mut crop = Image::new(input.width, input.height);
    for y in 0..h {
        let src = ((oy + y) * out.img.width as i64 + ox) as usize;
        let dst = (y * w) as usize;
        crop.data[dst..dst + w as usize].copy_from_slice(&out.img.data[src..src + w as usize]);
    }
    compare_frames(&crop, input).ok().map(|s| s.mean_absolute_error)
}

fn non_finite(img: &Image) -> usize {
    img.data.iter().flat_map(|px| px.iter()).filter(|v| !v.is_finite()).count()
}

fn median_p95(mut ms: Vec<f64>) -> (f64, f64) {
    ms.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    let n = ms.len();
    let median = if n % 2 == 1 { ms[n / 2] } else { (ms[n / 2 - 1] + ms[n / 2]) / 2.0 };
    let p95 = ms[((n as f64 * 0.95).ceil() as usize).clamp(1, n) - 1];
    (median, p95)
}

struct Row {
    id: String,
    name: String,
    gpu: bool,
    out_size: String,
    determinism_mae: Option<f64>,
    determinism_max: Option<f32>,
    changed: Option<f64>,
    non_finite: usize,
    ms_640: (f64, f64),
    ms_1080: (f64, f64),
    warnings: Vec<String>,
}

fn bench(id: &str, overrides: &[(&str, f64)]) -> Row {
    let spec = find(id).expect("effet du sample présent au registre");
    let (_, warnings) = params_for(id, overrides, [640.0, 360.0]);
    // Temps 1 s : les simulations ont émis, les effets temporels bougent.
    let time = 1.0;

    let small = synthetic(640, 360);
    let a = run_once(id, overrides, &small, time);
    let b = run_once(id, overrides, &small, time);
    let (det_mae, det_max) = match compare_frames(&a.img, &b.img) {
        Ok(s) => (Some(s.mean_absolute_error), Some(s.max_error)),
        Err(_) => (None, None),
    };
    let changed = changed_mae(&small, &a);
    let nf = non_finite(&a.img);
    let out_size = format!("{}x{}", a.img.width, a.img.height);

    let time_at = |w: u32, h: u32| -> (f64, f64) {
        let img = synthetic(w, h);
        // Warmup (caches d'analyse, allocations) hors mesure.
        let _ = run_once(id, overrides, &img, time);
        let t0 = Instant::now();
        let _ = run_once(id, overrides, &img, time);
        let first_ms = t0.elapsed().as_secs_f64() * 1000.0;
        // Itérations adaptatives : viser ~1,2 s de mesure, borné [3, 25].
        let iters = ((1200.0 / first_ms.max(0.05)).ceil() as usize).clamp(3, 25);
        let mut samples = Vec::with_capacity(iters);
        for _ in 0..iters {
            let t = Instant::now();
            let out = run_once(id, overrides, &img, time);
            std::hint::black_box(&out.img.data);
            samples.push(t.elapsed().as_secs_f64() * 1000.0);
        }
        median_p95(samples)
    };

    Row {
        id: id.to_string(),
        name: spec.name.to_string(),
        gpu: spec.gpu,
        out_size,
        determinism_mae: det_mae,
        determinism_max: det_max,
        changed,
        non_finite: nf,
        ms_640: time_at(640, 360),
        ms_1080: time_at(1920, 1080),
        warnings,
    }
}

fn fmt_opt(v: Option<f64>) -> String {
    match v {
        Some(x) => format!("{x:.6}"),
        None => "n/a".to_string(),
    }
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let json = args.iter().any(|a| a == "--json");
    let dump = args.iter().any(|a| a == "--dump-params");
    let wanted: Vec<&str> = args.iter().filter(|a| !a.starts_with("--")).map(String::as_str).collect();

    let sample: Vec<(&str, &[(&str, f64)])> = SAMPLE
        .iter()
        .copied()
        .filter(|(id, _)| wanted.is_empty() || wanted.contains(id))
        .collect();
    if sample.is_empty() {
        eprintln!("aucun effet du sample ne correspond à {wanted:?}");
        std::process::exit(2);
    }

    if dump {
        for (id, _) in &sample {
            if let Some(spec) = find(id) {
                println!("== {id} ({}) gpu={} params={}", spec.name, spec.gpu, spec.params.len());
                for p in &spec.params {
                    println!("   {} = {:?}", p.id, p.default);
                }
            }
        }
        return;
    }

    let rows: Vec<Row> = sample.iter().map(|(id, ov)| bench(id, ov)).collect();

    if json {
        println!("{{");
        println!("  \"benchmark\": \"bench-effets\", \"path\": \"cpu-f32\", \"time_s\": 1.0,");
        println!("  \"sizes\": [[640, 360], [1920, 1080]], \"rows\": [");
        for (i, r) in rows.iter().enumerate() {
            let comma = if i + 1 < rows.len() { "," } else { "" };
            println!(
                "    {{\"id\": {:?}, \"name\": {:?}, \"gpu_badge\": {}, \"out_640\": {:?}, \
                 \"determinism_mae\": {}, \"determinism_max\": {}, \"changed_mae\": {}, \
                 \"non_finite\": {}, \"ms_640_median\": {:.3}, \"ms_640_p95\": {:.3}, \
                 \"ms_1080_median\": {:.3}, \"ms_1080_p95\": {:.3}, \"warnings\": {:?}}}{}",
                r.id,
                r.name,
                r.gpu,
                r.out_size,
                r.determinism_mae.map(|v| v.to_string()).unwrap_or_else(|| "null".into()),
                r.determinism_max.map(|v| v.to_string()).unwrap_or_else(|| "null".into()),
                r.changed.map(|v| v.to_string()).unwrap_or_else(|| "null".into()),
                r.non_finite,
                r.ms_640.0,
                r.ms_640.1,
                r.ms_1080.0,
                r.ms_1080.1,
                r.warnings,
                comma
            );
        }
        println!("  ]\n}}");
        return;
    }

    println!("Benchmark effets EffectCraft — chemin CPU f32, frame synthétique, t=1s");
    println!("(déterminisme = 2 rendus identiques ; changed = MAE vs entrée ; GPU non mesuré)\n");
    println!(
        "{:<38} {:>10} {:>12} {:>12} {:>10} {:>18} {:>18}",
        "effet", "sortie", "déterm. MAE", "changed MAE", "non-finis", "640x360 ms méd/p95", "1920x1080 ms méd/p95"
    );
    for r in &rows {
        println!(
            "{:<38} {:>10} {:>12} {:>12} {:>10} {:>8.2}/{:<8.2} {:>8.2}/{:<8.2}",
            r.id,
            r.out_size,
            fmt_opt(r.determinism_mae),
            fmt_opt(r.changed),
            r.non_finite,
            r.ms_640.0,
            r.ms_640.1,
            r.ms_1080.0,
            r.ms_1080.1
        );
        for w in &r.warnings {
            println!("    ⚠ {w}");
        }
        if r.changed == Some(0.0) {
            println!("    ⚠ changed MAE = 0 : probable no-op aux paramètres choisis");
        }
        if r.determinism_mae.is_some_and(|m| m > 0.0) {
            println!("    ⚠ non déterministe à seed/temps égaux (max {})", fmt_opt(r.determinism_max.map(f64::from)));
        }
    }
}
