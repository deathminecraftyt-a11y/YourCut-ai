<p align="center">
  <img src="assets/logo/yourcut-logo-256.png" alt="YourCut AI by Quantum logo — Y Nova Cut, white on black" width="160">
</p>

# YourCut AI by Quantum

**YourCut AI by Quantum** is an AI-first video editor created by **Nlox**.
It orchestrates open-source engines into one editing studio, designed to be
driven by AI agents through MCP and a CLI, with a visual timeline interface
for humans.

> Status: early development. Architecture and license are defined; the MVP
> engine is being built.

## Vision

One project format, one AI agent interface, every page of a professional
editor:

| Studio page | Open-source engine |
|---|---|
| Editing & color | Kdenlive / MLT, FFmpeg |
| Visual effects | Natron, Blender |
| Audio | Ardour |
| Motion design | Remotion, Manim |
| AI agent editing | OpenChatCut |
| Subtitles | Whisper |

The engines run as separate processes under their own licenses. YourCut AI
by Quantum is the orchestrator: a single JSON project format, MCP/CLI tools
for every editing action, automatic render QA (ffprobe, frame extraction,
audio levels), and a Quantum-styled interface usable on tablet and phone.

## License — permanent, no sale

YourCut AI by Quantum is **source-available** under a permanent license
(see [LICENSE](LICENSE)):

- ✅ Use it for free, including commercially.
- ✅ Monetize the videos you produce — they are yours, with no watermark
  and no required credit in exported videos.
- ✅ Study, modify and redistribute the software for free.
- ✅ Modified and redistributed versions must keep the credit
  **"Based on YourCut AI by Quantum, created by Nlox"** inside the software
  (README, NOTICE, license notices and About screen).
- ❌ **Selling the software is permanently forbidden** — including modified
  versions, forks, renamed versions, and any paid product or service that
  uses this code in whole or in part. Modifying it never grants a right
  to sell it.

Third-party engines keep their own licenses.

## Attribution

Based on **YourCut AI by Quantum, created by Nlox**.
Original project: https://github.com/deathminecraftyt-a11y/YourCut-ai
