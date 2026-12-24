"""Preset profiles and ASS caption styles for Shorts Studio MCP."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

LITE_PRESETS: dict[str, dict[str, Any]] = {
    "yt_shorts_standard": {
        "name": "yt_shorts_standard",
        "platform": "YouTube Shorts",
        "width": 1080,
        "height": 1920,
        "reframe_mode": "blur_pad",
        "blur_sigma": 24,
        "trim_silence": True,
        "noise_db": -32.0,
        "min_silence_sec": 0.45,
        "pad_sec": 0.08,
        "target_lufs": -14.0,
        "true_peak_dbtp": -1.5,
        "highpass_hz": 80,
        "safe_zone": "shorts",
        "subtitle_style": "hormozi_yellow",
        "max_duration_sec": 60.0,
    },
    "tiktok_viral": {
        "name": "tiktok_viral",
        "platform": "TikTok",
        "width": 1080,
        "height": 1920,
        "reframe_mode": "center_crop",
        "blur_sigma": 20,
        "trim_silence": True,
        "noise_db": -30.0,
        "min_silence_sec": 0.35,
        "pad_sec": 0.06,
        "target_lufs": -14.0,
        "true_peak_dbtp": -1.5,
        "highpass_hz": 90,
        "safe_zone": "tiktok",
        "subtitle_style": "neon_cyan",
        "max_duration_sec": 60.0,
    },
    "ig_reels_clean": {
        "name": "ig_reels_clean",
        "platform": "Instagram Reels",
        "width": 1080,
        "height": 1920,
        "reframe_mode": "blur_pad",
        "blur_sigma": 28,
        "trim_silence": True,
        "noise_db": -33.0,
        "min_silence_sec": 0.50,
        "pad_sec": 0.10,
        "target_lufs": -14.0,
        "true_peak_dbtp": -1.5,
        "highpass_hz": 80,
        "safe_zone": "reels",
        "subtitle_style": "clean_minimal",
        "max_duration_sec": 90.0,
    },
}

SAFE_ZONES: dict[str, dict[str, int]] = {
    # 1080x1920 PlayRes coordinates: keep clear of bottom captions/buttons & right-side action rail
    "shorts": {"margin_l": 80, "margin_r": 160, "margin_v": 430, "alignment": 2},
    "tiktok": {"margin_l": 80, "margin_r": 180, "margin_v": 480, "alignment": 2},
    "reels": {"margin_l": 80, "margin_r": 160, "margin_v": 450, "alignment": 2},
    "center": {"margin_l": 90, "margin_r": 90, "margin_v": 860, "alignment": 2},
}

# ASS colors are &HAABBGGRR
CAPTION_STYLES: dict[str, dict[str, Any]] = {
    "clean_minimal": {
        "fontname": "Sans",
        "fontsize": 62,
        "primary": "&H00FFFFFF",
        "outline_color": "&H00121212",
        "back_color": "&H80000000",
        "bold": -1,
        "border_style": 1,
        "outline": 4,
        "shadow": 2,
    },
    "hormozi_yellow": {
        "fontname": "Sans",
        "fontsize": 74,
        "primary": "&H0000E5FF",  # vivid yellow in BGR
        "outline_color": "&H00000000",
        "back_color": "&H90000000",
        "bold": -1,
        "border_style": 1,
        "outline": 6,
        "shadow": 3,
    },
    "neon_cyan": {
        "fontname": "Sans",
        "fontsize": 70,
        "primary": "&H00FFF200",  # electric cyan in BGR
        "outline_color": "&H00180828",
        "back_color": "&H80000000",
        "bold": -1,
        "border_style": 1,
        "outline": 5,
        "shadow": 3,
    },
    "podcast_box": {
        "fontname": "Sans",
        "fontsize": 58,
        "primary": "&H00FFFFFF",
        "outline_color": "&H00000000",
        "back_color": "&HC8101018",
        "bold": -1,
        "border_style": 3,
        "outline": 12,
        "shadow": 0,
    },
}


def load_preset(preset_name_or_path: str) -> dict[str, Any]:
    """Load a built-in preset by name or a custom Pro JSON preset file by path."""
    if preset_name_or_path in LITE_PRESETS:
        return dict(LITE_PRESETS[preset_name_or_path])
    candidate = Path(preset_name_or_path)
    if candidate.is_file():
        data = json.loads(candidate.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"Preset file must contain a JSON object: {candidate}")
        merged = dict(LITE_PRESETS["yt_shorts_standard"])
        merged.update(data)
        return merged
    available = ", ".join(sorted(LITE_PRESETS))
    raise ValueError(
        f"Unknown preset '{preset_name_or_path}'. Available built-in presets: {available} (or pass a .json file path)."
    )
