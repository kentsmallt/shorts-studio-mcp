"""Core FFmpeg/ffprobe operations for Shorts Studio MCP."""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .presets import CAPTION_STYLES, SAFE_ZONES, load_preset


class FFmpegError(RuntimeError):
    """Raised when an ffmpeg or ffprobe command fails."""


def _require_binary(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise FFmpegError(
            f"Required binary '{name}' not found on PATH. Install FFmpeg (https://ffmpeg.org/download.html)."
        )
    return path


def _run(cmd: list[str], timeout_sec: int = 600) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=timeout_sec,
        check=False,
    )
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout)[-1200:]
        raise FFmpegError(f"Command failed (exit {proc.returncode}): {' '.join(cmd[:6])} ...\n{tail}")
    return proc


def _parse_fps(rate_str: str | None) -> float:
    if not rate_str or rate_str in ("0/0", "N/A"):
        return 0.0
    if "/" in rate_str:
        num, den = rate_str.split("/", 1)
        try:
            d = float(den)
            return round(float(num) / d, 3) if d != 0 else 0.0
        except ValueError:
            return 0.0
    try:
        return round(float(rate_str), 3)
    except ValueError:
        return 0.0


def _parse_loudnorm_json(stderr: str) -> dict[str, Any] | None:
    matches = re.findall(r"\{[\s\S]*?\}", stderr)
    for block in reversed(matches):
        if '"input_i"' in block:
            try:
                return json.loads(block)
            except json.JSONDecodeError:
                continue
    return None


def _safe_float(val: Any) -> float | None:
    if val is None:
        return None
    try:
        f = float(val)
        return None if (math.isnan(f) or math.isinf(f)) else round(f, 3)
    except (TypeError, ValueError):
        return None


ALLOWED_X264_PRESETS = {
    "ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow"
}


def _validate_encode_params(preset: str, crf: int) -> tuple[str, int]:
    if preset not in ALLOWED_X264_PRESETS:
        raise ValueError(f"Unsupported x264 preset: {preset!r}. Allowed: {sorted(ALLOWED_X264_PRESETS)}")
    crf_int = int(crf)
    if not (0 <= crf_int <= 51):
        raise ValueError(f"CRF must be between 0 and 51, got {crf_int}")
    return preset, crf_int


def _escape_ffmpeg_filter_path(path: Path) -> str:
    """Escape a filesystem path for use inside FFmpeg filtergraph single quotes."""
    s = str(path.resolve())
    s = s.replace("\\", "\\\\")
    s = s.replace(":", "\\:")
    s = s.replace("'", "\\'")
    return s


def probe_video(input_path: str, measure_loudness: bool = True) -> dict[str, Any]:
    """Inspect video/audio metadata with ffprobe and optionally measure EBU R128 loudness."""
    ffprobe = _require_binary("ffprobe")
    in_path = Path(input_path)
    if not in_path.is_file():
        raise FileNotFoundError(f"Input video not found: {input_path}")

    proc = _run(
        [
            ffprobe,
            "-v",
            "quiet",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(in_path),
        ]
    )
    data = json.loads(proc.stdout)
    streams = data.get("streams", [])
    fmt = data.get("format", {})

    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    width = int(v_stream.get("width", 0)) if v_stream else 0
    height = int(v_stream.get("height", 0)) if v_stream else 0
    duration_sec = _safe_float(fmt.get("duration")) or (
        _safe_float(v_stream.get("duration")) if v_stream else 0.0
    ) or 0.0
    fps = _parse_fps(v_stream.get("avg_frame_rate") or v_stream.get("r_frame_rate")) if v_stream else 0.0
    bitrate_bps = _safe_float(fmt.get("bit_rate"))

    result: dict[str, Any] = {
        "path": str(in_path.resolve()),
        "file_size_bytes": in_path.stat().st_size,
        "duration_sec": round(duration_sec, 3),
        "width": width,
        "height": height,
        "aspect_ratio": round(width / height, 4) if height else 0.0,
        "is_vertical_9_16": (width == 1080 and height == 1920)
        or (height > 0 and abs((width / height) - (9 / 16)) < 0.02),
        "fps": fps,
        "video_codec": v_stream.get("codec_name") if v_stream else None,
        "has_audio": a_stream is not None,
        "audio_codec": a_stream.get("codec_name") if a_stream else None,
        "audio_sample_rate": int(a_stream.get("sample_rate", 0)) if a_stream and a_stream.get("sample_rate") else None,
        "audio_channels": int(a_stream.get("channels", 0)) if a_stream and a_stream.get("channels") else None,
        "bitrate_kbps": round(bitrate_bps / 1000.0, 1) if bitrate_bps else None,
        "loudness_lufs": None,
        "true_peak_dbtp": None,
        "lra_lu": None,
    }

    if measure_loudness and a_stream is not None:
        ffmpeg = _require_binary("ffmpeg")
        ln = _run(
            [
                ffmpeg,
                "-hide_banner",
                "-i",
                str(in_path),
                "-af",
                "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json",
                "-f",
                "null",
                "-",
            ]
        )
        parsed = _parse_loudnorm_json(ln.stderr)
        if parsed:
            result["loudness_lufs"] = _safe_float(parsed.get("input_i"))
            result["true_peak_dbtp"] = _safe_float(parsed.get("input_tp"))
            result["lra_lu"] = _safe_float(parsed.get("input_lra"))

    return result


def auto_reframe_vertical(
    input_path: str,
    output_path: str,
    mode: str = "blur_pad",
    width: int = 1080,
    height: int = 1920,
    blur_sigma: int = 24,
    crf: int = 20,
    preset: str = "fast",
) -> dict[str, Any]:
    """Convert any landscape or square clip into a 9:16 vertical Shorts/Reels/TikTok video."""
    ffmpeg = _require_binary("ffmpeg")
    in_path = Path(input_path)
    out_path = Path(output_path)
    if not in_path.is_file():
        raise FileNotFoundError(f"Input video not found: {input_path}")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if mode not in ("blur_pad", "center_crop", "fit_pad"):
        raise ValueError(f"Invalid reframe mode '{mode}'. Use 'blur_pad', 'center_crop', or 'fit_pad'.")

    cmd = [ffmpeg, "-y", "-hide_banner", "-i", str(in_path)]
    if mode == "center_crop":
        vf = (
            f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},setsar=1"
        )
        cmd += ["-vf", vf]
    elif mode == "fit_pad":
        vf = (
            f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black,setsar=1"
        )
        cmd += ["-vf", vf]
    else:  # blur_pad
        fc = (
            f"[0:v]split=2[bg][fg];"
            f"[bg]scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},gblur=sigma={blur_sigma},eq=brightness=-0.08[bgb];"
            f"[fg]scale={width}:{height}:force_original_aspect_ratio=decrease[fgf];"
            f"[bgb][fgf]overlay=(W-w)/2:(H-h)/2,setsar=1[outv]"
        )
        cmd += ["-filter_complex", fc, "-map", "[outv]", "-map", "0:a?"]

    cmd += [
        "-c:v",
        "libx264",
        "-preset",
        preset,
        "-crf",
        str(crf),
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        str(out_path),
    ]
    _run(cmd)
    out_probe = probe_video(str(out_path), measure_loudness=False)
    return {
        "output_path": str(out_path.resolve()),
        "mode": mode,
        "width": out_probe["width"],
        "height": out_probe["height"],
        "duration_sec": out_probe["duration_sec"],
        "is_vertical_9_16": out_probe["is_vertical_9_16"],
    }


def silence_trim(
    input_path: str,
    output_path: str,
    noise_db: float = -32.0,
    min_silence_sec: float = 0.45,
    pad_sec: float = 0.08,
    crf: int = 20,
    preset: str = "fast",
) -> dict[str, Any]:
    """Detect and remove dead silence using FFmpeg silencedetect for tight jump-cut pacing."""
    ffmpeg = _require_binary("ffmpeg")
    in_path = Path(input_path)
    out_path = Path(output_path)
    if not in_path.is_file():
        raise FileNotFoundError(f"Input video not found: {input_path}")
    preset, crf = _validate_encode_params(preset, crf)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    meta = probe_video(str(in_path), measure_loudness=False)
    duration = float(meta["duration_sec"])
    if not meta["has_audio"] or duration <= 0:
        shutil.copy2(in_path, out_path)
        return {
            "output_path": str(out_path.resolve()),
            "original_duration_sec": duration,
            "trimmed_duration_sec": duration,
            "removed_sec": 0.0,
            "segments_kept": 1,
            "silence_intervals": [],
            "note": "No audio stream detected; copied input unchanged.",
        }

    det = _run(
        [
            ffmpeg,
            "-hide_banner",
            "-i",
            str(in_path.resolve()),
            "-af",
            f"silencedetect=noise={noise_db}dB:d={min_silence_sec}",
            "-f",
            "null",
            "-",
        ]
    )

    silences: list[tuple[float, float]] = []
    cur_start: float | None = None
    for line in det.stderr.splitlines():
        m_start = re.search(r"silence_start:\s*([0-9.]+)", line)
        if m_start:
            cur_start = float(m_start.group(1))
        m_end = re.search(r"silence_end:\s*([0-9.]+)", line)
        if m_end and cur_start is not None:
            silences.append((cur_start, float(m_end.group(1))))
            cur_start = None
    if cur_start is not None:
        silences.append((cur_start, duration))

    # Build non-silent keep intervals
    keep: list[tuple[float, float]] = []
    cursor = 0.0
    for s_start, s_end in silences:
        if s_start > cursor:
            keep.append((max(0.0, cursor - pad_sec), min(duration, s_start + pad_sec)))
        cursor = max(cursor, s_end)
    if cursor < duration:
        keep.append((max(0.0, cursor - pad_sec), duration))

    # Merge overlapping keep intervals & drop tiny fragments
    merged: list[tuple[float, float]] = []
    for seg_s, seg_e in keep:
        if seg_e - seg_s < 0.05:
            continue
        if merged and seg_s <= merged[-1][1] + 0.02:
            merged[-1] = (merged[-1][0], max(merged[-1][1], seg_e))
        else:
            merged.append((seg_s, seg_e))

    if not silences or not merged or (len(merged) == 1 and merged[0][0] <= 0.02 and merged[0][1] >= duration - 0.02):
        shutil.copy2(in_path, out_path)
        return {
            "output_path": str(out_path.resolve()),
            "original_duration_sec": round(duration, 3),
            "trimmed_duration_sec": round(duration, 3),
            "removed_sec": 0.0,
            "segments_kept": 1,
            "silence_intervals": [{"start": round(a, 3), "end": round(b, 3)} for a, b in silences],
        }

    parts: list[str] = []
    concat_inputs: list[str] = []
    for idx, (seg_s, seg_e) in enumerate(merged):
        parts.append(
            f"[0:v]trim=start={seg_s:.3f}:end={seg_e:.3f},setpts=PTS-STARTPTS[v{idx}];"
            f"[0:a]atrim=start={seg_s:.3f}:end={seg_e:.3f},asetpts=PTS-STARTPTS[a{idx}];"
        )
        concat_inputs.append(f"[v{idx}][a{idx}]")
    fc = "".join(parts) + "".join(concat_inputs) + f"concat=n={len(merged)}:v=1:a=1[outv][outa]"

    _run(
        [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-i",
            str(in_path.resolve()),
            "-filter_complex",
            fc,
            "-map",
            "[outv]",
            "-map",
            "[outa]",
            "-c:v",
            "libx264",
            "-preset",
            preset,
            "-crf",
            str(crf),
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            str(out_path),
        ]
    )

    out_meta = probe_video(str(out_path), measure_loudness=False)
    trimmed_dur = float(out_meta["duration_sec"])
    return {
        "output_path": str(out_path.resolve()),
        "original_duration_sec": round(duration, 3),
        "trimmed_duration_sec": round(trimmed_dur, 3),
        "removed_sec": round(max(0.0, duration - trimmed_dur), 3),
        "segments_kept": len(merged),
        "silence_intervals": [{"start": round(a, 3), "end": round(b, 3)} for a, b in silences],
    }


def master_audio(
    input_path: str,
    output_path: str,
    target_lufs: float = -14.0,
    true_peak_dbtp: float = -1.5,
    lra: float = 11.0,
    highpass_hz: int = 80,
    two_pass: bool = True,
) -> dict[str, Any]:
    """Normalize audio to EBU R128 broadcast loudness (-14 LUFS, -1.5 dBTP) with optional high-pass filter."""
    ffmpeg = _require_binary("ffmpeg")
    in_path = Path(input_path)
    out_path = Path(output_path)
    if not in_path.is_file():
        raise FileNotFoundError(f"Input video not found: {input_path}")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    hp_prefix = f"highpass=f={highpass_hz}," if highpass_hz and highpass_hz > 0 else ""
    pass1_filter = f"{hp_prefix}loudnorm=I={target_lufs}:TP={true_peak_dbtp}:LRA={lra}:print_format=json"

    before_lufs: float | None = None
    before_tp: float | None = None
    final_filter = f"{hp_prefix}loudnorm=I={target_lufs}:TP={true_peak_dbtp}:LRA={lra}"

    if two_pass:
        p1 = _run([ffmpeg, "-hide_banner", "-i", str(in_path.resolve()), "-af", pass1_filter, "-f", "null", "-"])
        stats = _parse_loudnorm_json(p1.stderr)
        if stats:
            before_lufs = _safe_float(stats.get("input_i"))
            before_tp = _safe_float(stats.get("input_tp"))
            mi = _safe_float(stats.get("input_i"))
            mtp = _safe_float(stats.get("input_tp"))
            mlra = _safe_float(stats.get("input_lra"))
            mthresh = _safe_float(stats.get("input_thresh"))
            offset = _safe_float(stats.get("target_offset"))
            if all(v is not None for v in (mi, mtp, mlra, mthresh, offset)):
                final_filter = (
                    f"{hp_prefix}loudnorm=I={target_lufs}:TP={true_peak_dbtp}:LRA={lra}:"
                    f"measured_I={mi}:measured_TP={mtp}:measured_LRA={mlra}:"
                    f"measured_thresh={mthresh}:offset={offset}:linear=true"
                )

    _run(
        [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-i",
            str(in_path.resolve()),
            "-c:v",
            "copy",
            "-af",
            final_filter,
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "48000",
            "-movflags",
            "+faststart",
            str(out_path),
        ]
    )

    after_probe = probe_video(str(out_path), measure_loudness=True)
    return {
        "output_path": str(out_path.resolve()),
        "target_lufs": target_lufs,
        "target_true_peak_dbtp": true_peak_dbtp,
        "before_lufs": before_lufs,
        "before_true_peak_dbtp": before_tp,
        "after_lufs": after_probe["loudness_lufs"],
        "after_true_peak_dbtp": after_probe["true_peak_dbtp"],
        "highpass_hz": highpass_hz,
    }


def _srt_time_to_ass(ts: str) -> str:
    # 00:00:01,500 -> 0:00:01.50
    ts = ts.strip().replace(",", ".")
    parts = ts.split(":")
    h = int(parts[0])
    m = int(parts[1])
    sec_parts = parts[2].split(".")
    s = int(sec_parts[0])
    cs = int((sec_parts[1] + "00")[:2]) if len(sec_parts) > 1 else 0
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _convert_srt_to_ass(
    srt_path: Path,
    ass_path: Path,
    style_name: str = "clean_minimal",
    safe_zone: str = "shorts",
    font_size: int | None = None,
) -> int:
    style = dict(CAPTION_STYLES.get(style_name, CAPTION_STYLES["clean_minimal"]))
    if font_size is not None:
        style["fontsize"] = int(font_size)
    sz = SAFE_ZONES.get(safe_zone, SAFE_ZONES["shorts"])

    raw = srt_path.read_text(encoding="utf-8-sig")
    blocks = re.split(r"\r?\n\r?\n+", raw.strip())
    dialogues: list[str] = []
    for blk in blocks:
        lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
        if len(lines) < 2:
            continue
        time_idx = 1 if "-->" in lines[1] else (0 if "-->" in lines[0] else -1)
        if time_idx == -1:
            continue
        m = re.match(r"([0-9:,\.]+)\s*-->\s*([0-9:,\.]+)", lines[time_idx])
        if not m:
            continue
        start_ass = _srt_time_to_ass(m.group(1))
        end_ass = _srt_time_to_ass(m.group(2))
        text = r"\N".join(lines[time_idx + 1 :])
        dialogues.append(f"Dialogue: 0,{start_ass},{end_ass},Default,,0,0,0,,{text}")

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{style['fontname']},{style['fontsize']},{style['primary']},&H000000FF,{style['outline_color']},{style['back_color']},{style['bold']},0,0,0,100,100,0,0,{style['border_style']},{style['outline']},{style['shadow']},{sz['alignment']},{sz['margin_l']},{sz['margin_r']},{sz['margin_v']},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ass_path.write_text(header + "\n".join(dialogues) + "\n", encoding="utf-8")
    return len(dialogues)


def burn_subtitles(
    input_path: str,
    subtitles_path: str,
    output_path: str,
    style: str = "hormozi_yellow",
    safe_zone: str = "shorts",
    font_size: int | None = None,
    crf: int = 20,
    preset: str = "fast",
) -> dict[str, Any]:
    """Burn SRT or ASS captions into a 9:16 safe-zone avoiding TikTok/Shorts/Reels UI overlays."""
    ffmpeg = _require_binary("ffmpeg")
    in_path = Path(input_path)
    sub_path = Path(subtitles_path)
    out_path = Path(output_path)
    if not in_path.is_file():
        raise FileNotFoundError(f"Input video not found: {input_path}")
    if not sub_path.is_file():
        raise FileNotFoundError(f"Subtitle file not found: {subtitles_path}")
    preset, crf = _validate_encode_params(preset, crf)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    cue_count = 0
    with tempfile.TemporaryDirectory(prefix="shorts_sub_") as tmpdir:
        if sub_path.suffix.lower() == ".srt":
            ass_file = Path(tmpdir) / "styled.ass"
            cue_count = _convert_srt_to_ass(
                sub_path, ass_file, style_name=style, safe_zone=safe_zone, font_size=font_size
            )
        else:
            ass_file = sub_path
            cue_count = sum(1 for ln in sub_path.read_text(encoding="utf-8-sig").splitlines() if ln.startswith("Dialogue:"))

        escaped = _escape_ffmpeg_filter_path(ass_file)
        _run(
            [
                ffmpeg,
                "-y",
                "-hide_banner",
                "-i",
                str(in_path),
                "-vf",
                f"ass='{escaped}'",
                "-c:v",
                "libx264",
                "-preset",
                preset,
                "-crf",
                str(crf),
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "copy",
                "-movflags",
                "+faststart",
                str(out_path),
            ]
        )

    out_probe = probe_video(str(out_path), measure_loudness=False)
    return {
        "output_path": str(out_path.resolve()),
        "subtitle_cues": cue_count,
        "style": style,
        "safe_zone": safe_zone,
        "width": out_probe["width"],
        "height": out_probe["height"],
        "duration_sec": out_probe["duration_sec"],
    }


def batch_pipeline(
    input_path: str,
    output_dir: str,
    preset_name: str = "yt_shorts_standard",
    subtitles_path: str | None = None,
    reframe_mode: str | None = None,
    trim_silence: bool | None = None,
    target_lufs: float | None = None,
    true_peak_dbtp: float | None = None,
    subtitle_style: str | None = None,
    keep_intermediates: bool = False,
) -> dict[str, Any]:
    """End-to-end 1-command Shorts pipeline: probe -> silence trim -> 9:16 reframe -> captions -> -14 LUFS master -> QA JSON."""
    in_path = Path(input_path)
    out_dir = Path(output_dir)
    if not in_path.is_file():
        raise FileNotFoundError(f"Input video not found: {input_path}")
    out_dir.mkdir(parents=True, exist_ok=True)

    cfg = load_preset(preset_name)
    if reframe_mode is not None:
        cfg["reframe_mode"] = reframe_mode
    if trim_silence is not None:
        cfg["trim_silence"] = trim_silence
    if target_lufs is not None:
        cfg["target_lufs"] = target_lufs
    if true_peak_dbtp is not None:
        cfg["true_peak_dbtp"] = true_peak_dbtp
    if subtitle_style is not None:
        cfg["subtitle_style"] = subtitle_style

    stem = in_path.stem
    final_video = out_dir / f"{stem}_shorts_master.mp4"
    qa_json_path = out_dir / f"{stem}_qa_report.json"

    raw_probe = probe_video(str(in_path), measure_loudness=True)
    steps: dict[str, Any] = {"raw_probe": raw_probe}

    work_dir_ctx = tempfile.TemporaryDirectory(prefix="shorts_pipe_")
    work_dir = out_dir if keep_intermediates else Path(work_dir_ctx.name)
    try:
        current = str(in_path)

        if cfg.get("trim_silence", True):
            trimmed_path = work_dir / f"{stem}_01_trimmed.mp4"
            steps["silence_trim"] = silence_trim(
                current,
                str(trimmed_path),
                noise_db=float(cfg.get("noise_db", -32.0)),
                min_silence_sec=float(cfg.get("min_silence_sec", 0.45)),
                pad_sec=float(cfg.get("pad_sec", 0.08)),
            )
            current = str(trimmed_path)

        reframed_path = work_dir / f"{stem}_02_reframed.mp4"
        steps["auto_reframe_vertical"] = auto_reframe_vertical(
            current,
            str(reframed_path),
            mode=str(cfg.get("reframe_mode", "blur_pad")),
            width=int(cfg.get("width", 1080)),
            height=int(cfg.get("height", 1920)),
            blur_sigma=int(cfg.get("blur_sigma", 24)),
        )
        current = str(reframed_path)

        if subtitles_path:
            subbed_path = work_dir / f"{stem}_03_subtitled.mp4"
            steps["burn_subtitles"] = burn_subtitles(
                current,
                subtitles_path,
                str(subbed_path),
                style=str(cfg.get("subtitle_style", "hormozi_yellow")),
                safe_zone=str(cfg.get("safe_zone", "shorts")),
            )
            current = str(subbed_path)

        steps["master_audio"] = master_audio(
            current,
            str(final_video),
            target_lufs=float(cfg.get("target_lufs", -14.0)),
            true_peak_dbtp=float(cfg.get("true_peak_dbtp", -1.5)),
            highpass_hz=int(cfg.get("highpass_hz", 80)),
            two_pass=True,
        )
    finally:
        work_dir_ctx.cleanup()

    final_probe = probe_video(str(final_video), measure_loudness=True)
    max_dur = float(cfg.get("max_duration_sec", 60.0))
    tgt_lufs = float(cfg.get("target_lufs", -14.0))
    tgt_tp = float(cfg.get("true_peak_dbtp", -1.5))

    lufs_ok = final_probe["loudness_lufs"] is not None and abs(final_probe["loudness_lufs"] - tgt_lufs) <= 2.5
    tp_ok = final_probe["true_peak_dbtp"] is not None and final_probe["true_peak_dbtp"] <= (tgt_tp + 0.6)
    dims_ok = final_probe["width"] == int(cfg.get("width", 1080)) and final_probe["height"] == int(cfg.get("height", 1920))
    dur_ok = 0 < final_probe["duration_sec"] <= (max_dur + 0.5)

    qa = {
        "pass": all([dims_ok, dur_ok, lufs_ok, tp_ok, final_probe["has_audio"]]),
        "checks": {
            "resolution_9_16": dims_ok,
            "duration_within_limit": dur_ok,
            "loudness_within_tolerance": lufs_ok,
            "true_peak_safe": tp_ok,
            "has_audio": final_probe["has_audio"],
        },
        "final_probe": final_probe,
        "preset": cfg.get("name", preset_name),
        "output_video": str(final_video.resolve()),
        "steps": steps,
    }
    qa_json_path.write_text(json.dumps(qa, indent=2), encoding="utf-8")

    return {
        "output_video": str(final_video.resolve()),
        "qa_report_path": str(qa_json_path.resolve()),
        "qa_pass": qa["pass"],
        "checks": qa["checks"],
        "final_probe": final_probe,
    }
