//! Fond d'interface YourCut : import photo/vidéo copié par hash dans
//! `<data dir>/backgrounds/`, jamais de chemin libre dans les préférences.

use std::path::{Path, PathBuf};

use sha2::{Digest, Sha256};

use super::prefs::{BACKGROUND_PHOTO_EXTS, BACKGROUND_VIDEO_EXTS, valid_background_asset};
use crate::Session;

pub const BACKGROUNDS_DIR: &str = "backgrounds";
const PHOTO_MAX_BYTES: u64 = 25 * 1024 * 1024;
const VIDEO_MAX_BYTES: u64 = 200 * 1024 * 1024;

/// Le chemin d'un asset de fond dans `dir`, seulement si le nom est un
/// nom par hash valide (aucune traversée possible).
pub fn background_asset_path(dir: &Path, asset: &str) -> Option<PathBuf> {
    valid_background_asset(asset).then(|| dir.join(asset))
}

impl Session {
    /// Le dossier des fonds importés (None sans dossier de données).
    pub fn backgrounds_dir(&self) -> Option<PathBuf> {
        self.prefs_path.as_deref().and_then(Path::parent).map(|d| d.join(BACKGROUNDS_DIR))
    }

    /// Importe une photo ou une vidéo de fond : valide extension et
    /// taille, copie sous `<sha256>.<ext>` (même fichier = même nom,
    /// aucune copie en double) et rend le nom d'asset à stocker.
    /// Le fond actuel n'est pas touché en cas de refus.
    pub fn import_background(&self, path: &Path, kind: &str) -> Result<String, String> {
        let (exts, max, what) = match kind {
            "photo" => (BACKGROUND_PHOTO_EXTS, PHOTO_MAX_BYTES, "photo"),
            "video" => (BACKGROUND_VIDEO_EXTS, VIDEO_MAX_BYTES, "video"),
            _ => return Err(format!("unknown background kind `{kind}`")),
        };
        let ext = path.extension().and_then(|e| e.to_str()).map(|e| e.to_ascii_lowercase()).unwrap_or_default();
        if !exts.contains(&ext.as_str()) {
            return Err(format!("This file is not a {what} YourCut can use as a background ({}). The current background is kept.", exts.join(", ")));
        }
        // Size first via metadata, then a bounded read: a multi-GB file
        // chosen by mistake must be refused before any big allocation.
        let size = std::fs::metadata(path).map(|m| m.len()).unwrap_or(0);
        if size > max {
            return Err(format!(
                "This {what} is {} MB; choose a file of {} MB maximum. The current background is kept.",
                size / (1024 * 1024),
                max / (1024 * 1024)
            ));
        }
        let bytes = {
            use std::io::Read;
            let mut buf = Vec::with_capacity(size as usize);
            let file = std::fs::File::open(path).map_err(|e| format!("Could not read the chosen {what}: {e}. The current background is kept."))?;
            file.take(max + 1).read_to_end(&mut buf).map_err(|e| format!("Could not read the chosen {what}: {e}. The current background is kept."))?;
            buf
        };
        if bytes.len() as u64 > max {
            return Err(format!("This {what} is over {} MB; choose a smaller file. The current background is kept.", max / (1024 * 1024)));
        }
        if bytes.is_empty() {
            return Err(format!("This {what} file is empty. The current background is kept."));
        }
        let dir = self.backgrounds_dir().ok_or("there is no data folder in this session, so the background cannot be imported")?;
        std::fs::create_dir_all(&dir).map_err(|e| format!("Could not create the backgrounds folder: {e}"))?;
        let name = format!("{:x}.{ext}", Sha256::digest(&bytes));
        let dest = dir.join(&name);
        if !dest.exists() {
            filmcraft_format::atomic_write(&dest, &bytes).map_err(|e| format!("Could not copy the background: {e}"))?;
        }
        Ok(name)
    }

    /// Écrit l'asset de fond importé (seul chemin d'écriture de
    /// `appearance.background.asset`, refusé à `prefs.set`).
    pub fn set_background_asset(&mut self, asset: &str) -> std::io::Result<()> {
        // Defense in depth: only a hash-named asset (or empty = none) may
        // ever be persisted, whatever the caller passes.
        if !asset.is_empty() && !valid_background_asset(asset) {
            return Err(std::io::Error::new(std::io::ErrorKind::InvalidInput, "invalid background asset name"));
        }
        let before = self.prefs.appearance.background.asset.clone();
        let mut next = self.prefs.clone();
        next.appearance.background.asset = asset.to_string();
        let saved = self.set_prefs(next);
        if saved.is_err() {
            self.prefs.appearance.background.asset = before;
        }
        saved
    }
}
