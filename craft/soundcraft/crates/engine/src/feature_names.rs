//! Display-only terminology. Catalog paths, command ids, processor ids and saved values are stable.
//! Never use the returned label for command dispatch or persistence. Labels for features we do not
//! have describe a placeholder, which the menu draws disabled ("Not available yet.") until the
//! behaviour exists: `catalog::PLACEHOLDERS` lists them.
//!
//! YourCut display names are neutral: no incumbent product vocabulary reaches the interface.
//! Catalog paths and command ids keep their historical spelling (stable keys).

pub fn display_label(label: &str) -> &str {
    match label {
        "Beat Detective" => "Beat Analysis",
        "x-form" => "Rendered (High Quality)",
        "QuickPunch" => "Punch Recording",
        "Ableton Link" => "Tempo Sync",
        "Pro Tools Search" => "Search",
        "Pro Tools Projects" => "Shared Projects",
        "Melodyne" => "No ARA plug-ins",
        "HEAT" => "Analog Saturation",
        "Activate HEAT" => "Activate Analog Saturation",
        "Sibelius" => "MusicXML",
        "Sibelius..." => "MusicXML...",
        "AudioSuite" => "Offline Processing",
        "AudioSuite Process" => "Offline Process",
        "Elastic Audio" => "Time Stretch",
        "Elastic Properties" => "Time Stretch Settings",
        "Enable Elastic Audio on New Tracks" => "Enable Time Stretch on New Tracks",
        "TrackPunch" => "Track Punch Recording",
        "Clip List" => "Clip Browser",
        "Workspace" => "Layout",
        "Workspaces" => "Layouts",
        "Workspaces to Front" => "Layouts to Front",
        "Close All Workspaces" => "Close All Layouts",
        "New Workspace" => "New Layout",
        "Soundbase" => "Sound Library",
        _ => label,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn feature_labels_are_descriptive_without_changing_unknown_text() {
        for (old, new) in [
            ("Beat Detective", "Beat Analysis"),
            ("x-form", "Rendered (High Quality)"),
            ("QuickPunch", "Punch Recording"),
            ("Ableton Link", "Tempo Sync"),
            ("Pro Tools Search", "Search"),
            ("Pro Tools Projects", "Shared Projects"),
            ("Melodyne", "No ARA plug-ins"),
            ("HEAT", "Analog Saturation"),
            ("Activate HEAT", "Activate Analog Saturation"),
            ("Sibelius...", "MusicXML..."),
            ("AudioSuite", "Offline Processing"),
            ("AudioSuite Process", "Offline Process"),
            ("Elastic Audio", "Time Stretch"),
            ("Elastic Properties", "Time Stretch Settings"),
            ("Enable Elastic Audio on New Tracks", "Enable Time Stretch on New Tracks"),
            ("TrackPunch", "Track Punch Recording"),
            ("Clip List", "Clip Browser"),
            ("Workspace", "Layout"),
            ("Workspaces", "Layouts"),
            ("Soundbase", "Sound Library"),
        ] {
            assert_eq!(display_label(old), new);
        }
        assert_eq!(display_label("My session"), "My session");
    }

}
