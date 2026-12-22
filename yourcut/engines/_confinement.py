"""Asset confinement shared by the media engines (HLS/manifest escape).

Resolving the asset path inside ``assets_root`` is not enough: an HLS
playlist (``.m3u8``) or DASH manifest (``.mpd``) stored *inside* the root
makes ffmpeg/ffprobe/PyAV/PySceneDetect open the segment files it
references, which may be relative (``../outside/seg.ts``), absolute, or
remote URLs -- escaping the root (and, for decoders without a protocol
whitelist such as PyAV in captions, the network). ``-protocol_whitelist
file`` does not stop this: the escaped segment is still a local file.

Manifest/playlist assets are therefore refused outright, by suffix and
by content sniffing (a playlist renamed ``.mp4`` must not slip through
a decoder that probes by content). Legitimate media containers never
start with these signatures.
"""
import re
from pathlib import Path

# Suffixes whose demuxer opens further referenced files/URLs.
NESTED_MANIFEST_SUFFIXES = frozenset({
    ".m3u", ".m3u8",          # HLS / M3U playlists
    ".mpd",                   # DASH manifest
    ".ism", ".ismc", ".f4m",  # Smooth Streaming / HDS manifests
    ".pls", ".xspf", ".asx", ".wax", ".wvx", ".wpl", ".smil",
    ".cue",                   # cue sheet: FILE "..." opens the audio
    ".sdp",                   # SDP: describes external streams
    ".strm",                  # Kodi stream file: one URL/path inside
    ".mlt", ".kdenlive",      # nested MLT projects
})

# 64 KiB: an XML manifest can hide <MPD behind a long comment/PI that
# a 512-byte sniff window would miss (probed: 5 KiB comment slipped).
_SNIFF_BYTES = 64 * 1024

# image2 demuxer: "frame_%03d.png" makes ffmpeg open the whole
# sequence, i.e. sibling assets that were never registered.
_SEQUENCE_PATTERN = re.compile(r"%0?\d*d")


def _looks_like_manifest(head: bytes) -> bool:
    text = head.decode("utf-8", "ignore").lstrip("\ufeff \t\r\n")
    if text.startswith("#EXTM3U") or "#EXT-X-" in text[:512]:
        return True                           # HLS, any extension
    # Concat demuxer script, also behind comment/blank lines.
    for line in text.splitlines()[:8]:
        stripped = line.strip()
        if stripped.startswith("ffconcat version"):
            return True
        if stripped and not stripped.startswith("#"):
            break
    # SDP: describes external RTP streams (ffmpeg probes it by
    # content; PyAV in captions has no protocol whitelist).
    if re.match(r"v=0\r?\n", text) and re.search(
            r"(?m)^m=(?:audio|video|application) ", text):
        return True
    if text.startswith("[playlist]"):         # PLS
        return True
    lowered = text.lower()
    if "<mpd" in lowered:                     # DASH manifest XML
        return True
    if "<smil" in lowered or "<asx" in lowered:
        return True
    # Other XML playlists/manifests referencing external media,
    # disguised under a media extension.
    if "<smoothstreamingmedia" in lowered:    # Smooth Streaming
        return True
    if "ns.adobe.com/f4m" in lowered:         # HDS manifest
        return True
    if "xspf.org/ns" in lowered:              # XSPF playlist
        return True
    # Cue sheet disguised as media: FILE "..." + TRACK lines.
    if re.search(r"(?im)^\s*FILE\s+\".+\"\s+\w+\s*$", text) \
            and re.search(r"(?im)^\s*TRACK\s+\d+\s+AUDIO\b", text):
        return True
    return False


def reject_nested_manifest(path: Path) -> None:
    """Raise ValueError if ``path`` is a playlist/manifest, not media."""
    if path.suffix.lower() in NESTED_MANIFEST_SUFFIXES:
        raise ValueError(
            "playlist/manifest assets are refused (nested references "
            f"would escape assets_root): {path.name}")
    if _SEQUENCE_PATTERN.search(path.name):
        raise ValueError(
            "image-sequence pattern assets are refused (the demuxer "
            f"would open unregistered siblings): {path.name}")
    try:
        with open(path, "rb") as fh:
            head = fh.read(_SNIFF_BYTES)
    except OSError:
        return  # existence is the caller's check, with its own error
    if _looks_like_manifest(head):
        raise ValueError(
            "playlist/manifest content disguised as media is refused "
            f"(nested references would escape assets_root): {path.name}")
