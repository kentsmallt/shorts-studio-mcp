# Shorts Studio MCP (`shorts-studio-mcp`)

[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-kentsmallt-shorts-studio-mcp-d8f7d75e/badge.svg)](https://www.tensorblock.co/mcp/servers/github-kentsmallt-shorts-studio-mcp-d8f7d75e)

**Local, zero-cloud FFmpeg auto-editing MCP server & CLI for YouTube Shorts, TikTok, and Instagram Reels.**

Give **Claude Desktop, Cursor, Windsurf, Cline**, or any MCP-compatible AI agent 6 deterministic, local FFmpeg video editing tools: metadata + LUFS probing, 9:16 vertical reframing, dead-silence jump-cut trimming, broadcast -14 LUFS audio mastering, safe-zone subtitle burning, and a 1-command batch pipeline with JSON QA reports.

- **Zero cloud uploads** — 100% local FFmpeg processing on your own machine
- **Zero Python runtime dependencies** — pure Python 3.10+ stdlib + FFmpeg/ffprobe
- **Dual interface** — use via MCP JSON-RPC 2.0 stdio server OR standalone CLI
- **Live Landing Page & Docs:** [https://kentsmallt.github.io/shorts-studio-mcp/](https://kentsmallt.github.io/shorts-studio-mcp/)
- **Pro Bundle ($29 One-Time License — 12 Presets, 6 Viral Caption Styles, n8n/Cron Automation & QA Validator):** [Get Shorts Studio MCP Pro on Gumroad](https://nutty230.gumroad.com/?utm_source=github&utm_medium=readme&utm_campaign=shorts_studio_mcp_pro)

---

## Included MCP Tools (6 Tools)

| Tool | What it does |
| --- | --- |
| `probe_video` | Extracts resolution, fps, codec, duration, and EBU R128 loudness (LUFS / dBTP). |
| `auto_reframe_vertical` | Converts 16:9 / 1:1 clips to `1080x1920` (9:16) with `blur_pad`, `center_crop`, or `fit_pad`. |
| `silence_trim` | Runs FFmpeg `silencedetect` and removes dead air for crisp jump-cut pacing. |
| `master_audio` | Two-pass EBU R128 normalization to `-14 LUFS` / `-1.5 dBTP` + 80 Hz high-pass rumble filter. |
| `burn_subtitles` | Converts SRT/ASS captions into 9:16 safe-zone overlays that clear Shorts/TikTok/Reels UI buttons. |
| `batch_pipeline` | 1-command raw clip → jump-cut → 9:16 reframe → safe-zone captions → -14 LUFS master + QA JSON. |

---

## Quick Install

Requires **Python 3.10+** and **FFmpeg / ffprobe** on `PATH`.

```bash
git clone https://github.com/kentsmallt/shorts-studio-mcp.git
cd shorts-studio-mcp
pip install -e .
```

---

## MCP Configuration (Claude Desktop / Cursor / Windsurf / Cline)

Add this block to your `claude_desktop_config.json` or Cursor `.cursor/mcp.json`:

```json
{
  "mcpServers": {
    "shorts-studio": {
      "command": "python3",
      "args": ["-m", "shorts_studio_mcp"],
      "env": {
        "PYTHONPATH": "/path/to/shorts-studio-mcp/src"
      }
    }
  }
}
```

*(If installed globally via `pip install -e .`, you can omit `env.PYTHONPATH` or set `"command": "shorts-studio-mcp"`, `"args": ["serve"]`.)*

---

## CLI Examples

```bash
# 1. Inspect metadata + integrated loudness (LUFS)
python3 -m shorts_studio_mcp probe raw_clip.mp4

# 2. Convert 16:9 landscape clip to 9:16 blurred-background vertical
python3 -m shorts_studio_mcp reframe raw_clip.mp4 vertical.mp4 --mode blur_pad

# 3. Remove dead silence (>0.45s below -32 dB)
python3 -m shorts_studio_mcp trim raw_clip.mp4 tight_cut.mp4 --noise-db -32 --min-silence 0.45

# 4. Master audio to -14 LUFS / -1.5 dBTP (two-pass EBU R128)
python3 -m shorts_studio_mcp master tight_cut.mp4 mastered.mp4 --lufs -14 --tp -1.5

# 5. Burn safe-zone subtitles (avoids TikTok / Shorts / Reels UI overlap)
python3 -m shorts_studio_mcp subtitles vertical.mp4 captions.srt subbed.mp4 --style hormozi_yellow --safe-zone shorts

# 6. Full 1-command batch pipeline + QA JSON report
python3 -m shorts_studio_mcp batch raw_clip.mp4 ./exports --preset yt_shorts_standard --subtitles captions.srt
```

---

## Lite (Free MIT) vs Pro Bundle ($29 One-Time)

| Feature | Lite (Open Source) | Pro Bundle ($29 One-Time) |
| --- | :---: | :---: |
| 6 Core FFmpeg MCP Tools + CLI | ✅ | ✅ |
| 3 Starter Presets (Shorts / TikTok / Reels) | ✅ | ✅ |
| 4 Built-in Subtitle Styles | ✅ | ✅ |
| **12 Production Preset JSON Profiles** (Podcast, Talking Head, Gaming, Faceless Physics, Product Demo, Finance, Fitness, Documentary…) | — | ✅ |
| **6 Viral ASS Caption Style Templates** (Hormozi Yellow, Neon Cyan Pop, MrBeast Stroke, Podcast Box, Editorial Serif, Clean Minimal) | — | ✅ |
| **Watch-Folder Cron & n8n Automation Workflow** (drop raw MP4s → auto-rendered Shorts + QA JSON) | — | ✅ |
| **Batch QA Validator & Multi-Platform Metadata Generator** | — | ✅ |
| **Commercial License + Lifetime Local Updates** | MIT | Pro Commercial |

👉 **[Upgrade to Shorts Studio MCP Pro ($29 one-time, no subscription)](https://nutty230.gumroad.com/?utm_source=github&utm_medium=readme&utm_campaign=shorts_studio_mcp_pro)**

---

## Run Tests

The included `pytest` suite synthesizes a real 1280×720 MP4 with a 1.5s silence gap, executes every FFmpeg tool end-to-end, verifies `1080x1920` dimensions, jump-cut duration, `-14 LUFS` mastering, QA JSON output, and the MCP stdio JSON-RPC 2.0 protocol:

```bash
PYTHONPATH=src pytest -v
```

## License

MIT License (Lite Edition). See [LICENSE](LICENSE).

<!-- mcp-name: io.github.kentsmallt/shorts-studio-mcp -->
