//! The Duck Under Voice dialog: a form over the engine's `automation.ducking` command, which
//! writes editable volume automation lowering a music track under a voice track's clips
//! (about 10 dB by default). There is no sidechain in SoundCraft yet, so the form says plainly
//! that the curve follows the voice clips, not the voice signal.

use serde_json::{Value, json};
use soundcraft_engine::Engine;
use soundcraft_model::{Session, Track, TrackId, TrackKind};

/// The dialog's values, kept from one use to the next like Strip Silence's.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct DuckingValues {
    pub amount_db: f64,
    pub attack_ms: f64,
    pub release_ms: f64,
    pub merge_gap_ms: f64,
}

impl Default for DuckingValues {
    /// The engine command's defaults (skill rule: music about 10 dB under the voice).
    fn default() -> Self {
        Self { amount_db: 10.0, attack_ms: 100.0, release_ms: 400.0, merge_gap_ms: 250.0 }
    }
}

/// The open dialog: which track is lowered, under which voice, and by how much.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Ducking {
    pub music: Option<TrackId>,
    pub voice: Option<TrackId>,
    pub values: DuckingValues,
}

/// A track the music side can be: it carries volume automation and is not the master, a VCA
/// or a folder (lowering those would duck the voice too, or nothing at all).
fn is_music(t: &Track) -> bool {
    matches!(t.kind, TrackKind::Audio | TrackKind::Instrument | TrackKind::Aux) && !t.inactive
}

/// A track the voice side can be: audio clips are what the curve is computed from.
fn is_voice(t: &Track) -> bool {
    t.kind == TrackKind::Audio && !t.inactive
}

fn has_unmuted_clips(t: &Track) -> bool {
    t.clips().iter().any(|c| !c.muted)
}

impl Ducking {
    /// Open with the selected track as the music (the command's own default) and the first
    /// other audio track with unmuted clips as the voice.
    pub fn open(e: &Engine, values: DuckingValues) -> Self {
        let s = e.session();
        let music = e
            .target_tracks()
            .into_iter()
            .find(|id| s.track(*id).is_some_and(is_music))
            .or_else(|| s.tracks.iter().find(|t| is_music(t)).map(|t| t.id));
        let voice = s
            .tracks
            .iter()
            .filter(|t| is_voice(t) && Some(t.id) != music)
            .find(|t| has_unmuted_clips(t) && !t.mixer.mute)
            .or_else(|| s.tracks.iter().find(|t| is_voice(t) && Some(t.id) != music))
            .map(|t| t.id);
        Self { music, voice, values }
    }

    /// Why the form cannot run yet, in English for the dialog to translate; `None` when it can.
    /// Mirrors the refusals of `automation.ducking` so OK is never offered for a sure failure.
    pub fn problem(&self, s: &Session) -> Option<&'static str> {
        let (Some(music), Some(voice)) = (self.music, self.voice) else {
            return Some("Pick a music track and a different voice track.");
        };
        if music == voice {
            return Some("Pick a music track and a different voice track.");
        }
        let Some(voice_track) = s.track(voice).filter(|t| is_voice(t)) else {
            return Some("Pick a music track and a different voice track.");
        };
        if s.track(music).is_none_or(|t| !is_music(t)) {
            return Some("Pick a music track and a different voice track.");
        }
        if voice_track.mixer.mute {
            return Some("The voice track is muted: unmute it or pick another voice track.");
        }
        if !has_unmuted_clips(voice_track) {
            return Some("The voice track has no unmuted clips to duck under.");
        }
        None
    }

    /// The command the dialog's OK runs.
    pub fn action(&self) -> Option<(String, Value)> {
        let (music, voice) = (self.music?, self.voice?);
        Some((
            "automation.ducking".into(),
            json!({
                "track": music.0,
                "voice_track": voice.0,
                "amount_db": self.values.amount_db,
                "attack_ms": self.values.attack_ms,
                "release_ms": self.values.release_ms,
                "merge_gap_ms": self.values.merge_gap_ms,
            }),
        ))
    }
}

/// One track picker: a combo box of the tracks `eligible` accepts, showing the chosen name.
fn track_picker(ui: &mut egui::Ui, s: &Session, label: &str, chosen: &mut Option<TrackId>, eligible: fn(&Track) -> bool) {
    let selected = chosen.and_then(|id| s.track(id)).filter(|t| eligible(t)).map_or("", |t| t.name.as_str());
    egui::ComboBox::from_label(crate::localization::text(label)).selected_text(selected).show_ui(ui, |ui| {
        for t in s.tracks.iter().filter(|t| eligible(t)) {
            ui.selectable_value(chosen, Some(t.id), &t.name);
        }
    });
}

/// Draw the form; true when its OK button (or Enter) was pressed and the form can run.
pub(super) fn ducking_form(app: &crate::SoundApp, ui: &mut egui::Ui, d: &mut Ducking, enter: bool) -> bool {
    let s = app.engine.session();
    ui.set_max_width(380.0);
    ui.label(crate::localization::text(
        "Writes editable volume automation on the music track, lowered under the voice track's clips. Running it again replaces the curve it wrote.",
    ));
    track_picker(ui, s, "Music track", &mut d.music, is_music);
    track_picker(ui, s, "Voice track", &mut d.voice, is_voice);
    crate::widgets::FineSlider::new(&mut d.values.amount_db, 0.0..=24.0)
        .text(crate::localization::text("Ducking amount"))
        .suffix(" dB")
        .default_value(10.0)
        .show(ui);
    crate::widgets::FineSlider::new(&mut d.values.attack_ms, 0.0..=1_000.0)
        .text(crate::localization::text("Attack"))
        .suffix(" ms")
        .default_value(100.0)
        .show(ui);
    crate::widgets::FineSlider::new(&mut d.values.release_ms, 0.0..=2_000.0)
        .text(crate::localization::text("Release"))
        .suffix(" ms")
        .default_value(400.0)
        .show(ui);
    crate::widgets::FineSlider::new(&mut d.values.merge_gap_ms, 0.0..=2_000.0)
        .text(crate::localization::text("Merge phrases closer than"))
        .suffix(" ms")
        .default_value(250.0)
        .show(ui);
    let problem = d.problem(s);
    if let Some(problem) = problem {
        ui.label(egui::RichText::new(crate::localization::text(problem)).small().color(crate::theme::Tokens::current().text_dim));
    }
    super::buttons_enabled(ui, "Duck Under Voice", enter, problem.is_none())
}

#[cfg(test)]
mod tests {
    use super::*;
    use soundcraft_model::{ChannelFormat, Clip, SourceId};

    fn session() -> (Engine, TrackId, TrackId) {
        let mut s = Session::default();
        let music = s.add_track(TrackKind::Audio, ChannelFormat::Stereo, Some("Music"));
        let voice = s.add_track(TrackKind::Audio, ChannelFormat::Mono, Some("Voice"));
        let id = s.new_clip_id();
        // `Clip::audio` takes (offset, start, length): the voice sits at 48_000..96_000, so the
        // music is at its base level before it and ducked under it.
        s.track_mut(voice).unwrap().playlist_mut().unwrap().clips.push(Clip::audio(id, "vo", SourceId(1), 0, 48_000, 48_000));
        s.edit.selected_tracks = vec![music];
        (Engine::new(s), music, voice)
    }

    #[test]
    fn opens_on_the_selected_music_and_the_voice_with_clips() {
        let (e, music, voice) = session();
        let d = Ducking::open(&e, DuckingValues::default());
        assert_eq!((d.music, d.voice), (Some(music), Some(voice)));
        assert_eq!(d.problem(e.session()), None);
        let (cmd, params) = d.action().unwrap();
        assert_eq!(cmd, "automation.ducking");
        assert_eq!(params["track"], music.0);
        assert_eq!(params["voice_track"], voice.0);
        assert_eq!(params["amount_db"], 10.0, "the skill's ~10 dB under the voice");
        // The action the dialog sends is one the engine accepts, and it ducks the music.
        let mut e = e;
        e.execute(&cmd, &params).unwrap();
        let lane = e.session().track(music).unwrap().lane(&soundcraft_model::AutoParam::Volume).unwrap();
        assert!(lane.value_at(24_000, 0.0).abs() < 1e-6, "before the voice: {}", lane.value_at(24_000, 0.0));
        assert!((lane.value_at(72_000, 0.0) + 10.0).abs() < 1e-6, "under the voice: {}", lane.value_at(72_000, 0.0));
    }

    #[test]
    fn a_form_that_would_be_refused_says_why() {
        let (mut e, music, voice) = session();
        let mut d = Ducking::open(&e, DuckingValues::default());
        d.voice = Some(music);
        assert!(d.problem(e.session()).is_some(), "same track both sides");
        d.voice = Some(voice);
        e.session_mut().track_mut(voice).unwrap().mixer.mute = true;
        assert_eq!(d.problem(e.session()), Some("The voice track is muted: unmute it or pick another voice track."));
        e.session_mut().track_mut(voice).unwrap().mixer.mute = false;
        for clip in e.session_mut().track_mut(voice).unwrap().playlist_mut().unwrap().clips.iter_mut() {
            clip.muted = true;
        }
        assert_eq!(d.problem(e.session()), Some("The voice track has no unmuted clips to duck under."));
        d.music = None;
        assert!(d.problem(e.session()).is_some(), "no music track picked");
        assert!(Ducking { music: None, voice: None, values: DuckingValues::default() }.action().is_none());
    }
}
