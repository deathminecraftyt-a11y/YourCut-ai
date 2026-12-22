//! `automation.ducking`: generated volume automation that lowers a music
//! track under a target voice track (YourCut, skill video-sound-design:
//! about 10 dB under the voice, stems kept separate, measured not heard).
//!
//! SoundCraft has no sidechain input, so the ducking is computed from the
//! voice track's unmuted clips and written as ordinary, editable volume
//! breakpoints on the music track: attack ramp before each voice range,
//! a flat lowered plateau while the voice plays, release ramp after it.
//! Voice ranges closer than `merge_gap_ms` merge into one plateau so the
//! music does not pump between short phrases. Existing volume automation
//! outside the affected span is preserved (boundary anchors); inside the
//! span it is replaced by the generated curve around the track's current
//! fader level, which makes re-running the command idempotent.

use super::{Engine, Result, Value, bad, json, track_param};
use soundcraft_model::AutoParam;

const CMD: &str = "automation.ducking";

/// Default depth: the skill's rule of thumb, music about 10 dB under voice.
const DEFAULT_AMOUNT_DB: f32 = 10.0;
const DEFAULT_ATTACK_MS: f64 = 100.0;
const DEFAULT_RELEASE_MS: f64 = 400.0;
const DEFAULT_MERGE_GAP_MS: f64 = 250.0;

/// Merge sorted voice ranges that overlap or sit closer than `merge_gap`
/// samples, so short pauses do not make the music pump up and down.
fn merge_ranges(ranges: &[(i64, i64)], merge_gap: i64) -> Vec<(i64, i64)> {
    let mut sorted: Vec<(i64, i64)> = ranges.iter().copied().filter(|&(a, b)| b > a).collect();
    sorted.sort_unstable();
    let mut out: Vec<(i64, i64)> = Vec::new();
    for (start, end) in sorted {
        match out.last_mut() {
            Some(last) if start <= last.1.saturating_add(merge_gap.max(0)) => last.1 = last.1.max(end),
            _ => out.push((start, end)),
        }
    }
    out
}

/// The generated breakpoints: `base_db` outside the voice, `base_db -
/// amount_db` on each plateau, linear attack/release ramps between.
/// Positions are samples and never negative; a voice range starting at 0
/// starts already ducked instead of ramping before the session.
fn ducking_points(ranges: &[(i64, i64)], base_db: f32, amount_db: f32, attack: i64, release: i64, merge_gap: i64) -> Vec<(i64, f32)> {
    let ducked = base_db - amount_db.abs();
    let mut points: Vec<(i64, f32)> = Vec::new();
    let mut push = |at: i64, value: f32| {
        let at = at.max(0);
        match points.last_mut() {
            // Same position twice: the later value wins (a step), matching
            // how `set_point` replaces a breakpoint.
            Some(last) if last.0 == at => last.1 = value,
            Some(last) if last.0 > at => {}
            _ => points.push((at, value)),
        }
    };
    // Phrases closer than attack+release must merge, else the release ramp
    // would still be rising when the next phrase starts (music pumps up
    // under the voice).
    let effective_gap = merge_gap.max(attack.max(0).saturating_add(release.max(0)));
    for (start, end) in merge_ranges(ranges, effective_gap) {
        push(start.saturating_sub(attack.max(0)), base_db);
        push(start, ducked);
        push(end, ducked);
        push(end.saturating_add(release.max(0)), base_db);
    }
    points
}

fn number(p: &Value, key: &str, default: f64, range: std::ops::RangeInclusive<f64>) -> Result<f64> {
    match p.get(key) {
        None => Ok(default),
        Some(v) => v
            .as_f64()
            .filter(|x| x.is_finite() && range.contains(x))
            .ok_or_else(|| bad(CMD, format!("`{key}` must be a number in {}..={}", range.start(), range.end()))),
    }
}

pub(super) fn ducking(e: &mut Engine, p: &Value) -> Result<Value> {
    let voice = track_param(e, CMD, p, "voice_track")?.ok_or_else(|| bad(CMD, "`voice_track` (id or name) required"))?;
    let music = match track_param(e, CMD, p, "track")? {
        Some(t) => t,
        None => *e.target_tracks().first().ok_or_else(|| bad(CMD, "no music track: pass `track` or select one"))?,
    };
    if music == voice {
        return Err(bad(CMD, "the music track and the voice track must differ"));
    }
    let amount_db = number(p, "amount_db", f64::from(DEFAULT_AMOUNT_DB), 0.0..=24.0)? as f32;
    let attack_ms = number(p, "attack_ms", DEFAULT_ATTACK_MS, 0.0..=5_000.0)?;
    let release_ms = number(p, "release_ms", DEFAULT_RELEASE_MS, 0.0..=10_000.0)?;
    let merge_gap_ms = number(p, "merge_gap_ms", DEFAULT_MERGE_GAP_MS, 0.0..=10_000.0)?;

    let s = e.session();
    let voice_track = s.track(voice).ok_or_else(|| bad(CMD, "no voice track"))?;
    if voice_track.mixer.mute {
        return Err(bad(CMD, "the voice track is muted: unmute it or pick another `voice_track`"));
    }
    let ranges: Vec<(i64, i64)> = voice_track.clips().iter().filter(|c| !c.muted).map(|c| (c.start, c.end())).collect();
    if ranges.is_empty() {
        return Err(bad(CMD, "the voice track has no unmuted clips to duck under"));
    }
    let music_track = s.track(music).ok_or_else(|| bad(CMD, "no music track"))?;
    let base_db = music_track.mixer.volume_db;
    let rate = s.sample_rate;
    let to_samples = |ms: f64| rate.samples(ms / 1_000.0).max(0);
    let points = ducking_points(&ranges, base_db, amount_db, to_samples(attack_ms), to_samples(release_ms), to_samples(merge_gap_ms));
    let merged = merge_ranges(&ranges, to_samples(merge_gap_ms).max(to_samples(attack_ms).saturating_add(to_samples(release_ms))));
    let (span_start, span_end) = (points.first().map_or(0, |p| p.0), points.last().map_or(0, |p| p.0));
    // Anchors keep the pre-existing curve outside the span untouched.
    let old_lane = music_track.lane(&AutoParam::Volume).cloned();
    let anchor = |at: i64| old_lane.as_ref().map_or(base_db, |l| l.value_at(at, base_db));
    let (before, after) = (anchor(span_start.saturating_sub(1)), anchor(span_end.saturating_add(1)));

    let s = e.session_mut();
    let tr = s.track_mut(music).ok_or_else(|| bad(CMD, "no music track"))?;
    let lane = tr.lane_mut(&AutoParam::Volume);
    lane.clear_range(span_start, span_end.saturating_add(1));
    if span_start > 0 {
        lane.set_point(span_start - 1, before);
    }
    for (at, value) in &points {
        lane.set_point(*at, *value);
    }
    lane.set_point(span_end + 1, after);
    Ok(json!({
        "track": music.0,
        "voice_track": voice.0,
        "amount_db": amount_db,
        "base_db": base_db,
        "ranges": merged.iter().map(|&(a, b)| json!({"start": a, "end": b})).collect::<Vec<_>>(),
        "points": points.len(),
    }))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    use soundcraft_model::{ChannelFormat, Clip, Session, SourceId, TrackKind};

    #[test]
    fn plateaus_sit_about_ten_db_under_the_voice() {
        // Two phrases 100 samples apart merge (gap 250): one plateau, no pumping.
        let points = ducking_points(&[(1_000, 2_000), (2_100, 3_000), (10_000, 11_000)], -3.0, 10.0, 100, 400, 250);
        assert_eq!(
            points,
            [(900, -3.0), (1_000, -13.0), (3_000, -13.0), (3_400, -3.0), (9_900, -3.0), (10_000, -13.0), (11_000, -13.0), (11_400, -3.0)]
        );
        // The depth is the skill's ~10 dB, measured on the generated curve.
        let depth = points[0].1 - points[1].1;
        assert!((depth - 10.0).abs() < 1e-6, "depth {depth} dB");
    }

    #[test]
    fn phrases_closer_than_attack_plus_release_merge() {
        // Gap 300 > merge_gap 250 but < attack 100 + release 400: one plateau,
        // the music never rises back under the second phrase.
        let points = ducking_points(&[(1_000, 2_000), (2_300, 3_000)], 0.0, 10.0, 100, 400, 250);
        assert_eq!(points, [(900, 0.0), (1_000, -10.0), (3_000, -10.0), (3_400, 0.0)]);
    }

    #[test]
    fn voice_at_zero_starts_ducked_and_empty_voice_generates_nothing() {
        assert_eq!(ducking_points(&[(0, 500)], 0.0, 10.0, 100, 400, 250), [(0, -10.0), (500, -10.0), (900, 0.0)]);
        assert!(ducking_points(&[], 0.0, 10.0, 100, 400, 250).is_empty());
        assert!(ducking_points(&[(500, 500)], 0.0, 10.0, 100, 400, 250).is_empty());
    }

    #[test]
    fn command_writes_editable_volume_automation_on_the_music_track() {
        let mut s = Session::default();
        let music = s.add_track(TrackKind::Audio, ChannelFormat::Stereo, Some("Music"));
        let voice = s.add_track(TrackKind::Audio, ChannelFormat::Mono, Some("Voice"));
        s.track_mut(music).unwrap().mixer.volume_db = -3.0;
        // A pre-existing ride far outside the ducking span must survive. The base point
        // before it is what keeps the ride far away: a lane holds its first breakpoint's
        // value back to the start (that is what playback reads), so a lone point at
        // 200_000 would already put the whole track at -6 dB before the voice.
        let lane = s.track_mut(music).unwrap().lane_mut(&AutoParam::Volume);
        lane.set_point(160_000, -3.0);
        lane.set_point(200_000, -6.0);
        let rate = s.sample_rate.hz() as i64;
        let (id, muted) = (s.new_clip_id(), s.new_clip_id());
        let pl = s.track_mut(voice).unwrap().playlist_mut().unwrap();
        pl.clips.push(Clip::audio(id, "voice", SourceId(1), rate, rate, rate));
        let mut silent = Clip::audio(muted, "muted take", SourceId(1), rate * 5, rate * 5, rate);
        silent.muted = true;
        pl.clips.push(silent);
        let mut e = Engine::new(s);

        let r = e.execute(CMD, &json!({"track": "Music", "voice_track": "Voice"})).unwrap();
        assert_eq!(r["amount_db"], 10.0);
        assert_eq!(r["ranges"].as_array().unwrap().len(), 1, "muted clip ignored: {r}");
        let lane = e.session().track(music).unwrap().lane(&AutoParam::Volume).unwrap();
        let at = |t: i64| lane.value_at(t, 0.0);
        assert!((at(rate / 2) + 3.0).abs() < 1e-6, "before the voice: {}", at(rate / 2));
        assert!((at(rate + rate / 2) + 13.0).abs() < 1e-6, "under the voice: {}", at(rate + rate / 2));
        assert!((at(rate * 3) + 3.0).abs() < 1e-6, "after release: {}", at(rate * 3));
        assert!((at(200_000) + 6.0).abs() < 1e-6, "outside ride kept: {}", at(200_000));

        // Re-running replaces the generated span instead of stacking -10 dB.
        e.execute(CMD, &json!({"track": "Music", "voice_track": "Voice"})).unwrap();
        let lane = e.session().track(music).unwrap().lane(&AutoParam::Volume).unwrap();
        assert!((lane.value_at(rate + rate / 2, 0.0) + 13.0).abs() < 1e-6);
        // Refusals change nothing.
        assert!(e.execute(CMD, &json!({"track": "Voice", "voice_track": "Voice"})).is_err());
        assert!(e.execute(CMD, &json!({"track": "Music", "voice_track": "Music"})).is_err());
        assert!(e.execute(CMD, &json!({"track": "Music", "voice_track": "Voice", "amount_db": 99})).is_err());
    }
}
