//! Community and project links (shown in Help ▸, the About dialog, the start screen and the
//! header's Discord button).

pub const APP_NAME: &str = "YourCut AI — Effets";
pub const DISCORD: &str = "https://github.com/deathminecraftyt-a11y/YourCut-ai";
pub const WEBSITE: &str = "https://github.com/deathminecraftyt-a11y/YourCut-ai";
pub const APP_PAGE: &str = "https://github.com/deathminecraftyt-a11y/YourCut-ai";
pub const GITHUB: &str = "https://github.com/deathminecraftyt-a11y/YourCut-ai";
pub const ISSUES: &str = "https://github.com/deathminecraftyt-a11y/YourCut-ai/issues";

/// Sibling apps of the ArtCraft family: (name, what it is, GitHub repo, app page).
pub const SIBLINGS: &[(&str, &str)] = &[("Montage", "montage"), ("Audio", "audio")];

pub fn github_of(slug: &str) -> String {
    let _ = slug;
    GITHUB.to_string()
}
pub fn page_of(slug: &str) -> String {
    let _ = slug;
    APP_PAGE.to_string()
}
