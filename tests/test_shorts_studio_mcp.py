"""End-to-end automated test suite for shorts-studio-mcp (FFmpeg + CLI + MCP JSON-RPC 2.0)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from shorts_studio_mcp.ffmpeg_ops import (
    auto_reframe_vertical,
    batch_pipeline,
    burn_subtitles,
    master_audio,
    probe_video,
    silence_trim,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"


def _env_with_src() -> dict[str, str]:
    env = dict(os.environ)
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{SRC_DIR}{os.pathsep}{existing}" if existing else str(SRC_DIR)
    return env


@pytest.fixture(scope="module")
def sample_media(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """Synthesize a real 1280x720 MP4 with a deliberate 1.5s silence gap + matching SRT file."""
    work = tmp_path_factory.mktemp("shorts_fixtures")
    raw_mp4 = work / "raw_landscape.mp4"
    srt_file = work / "captions.srt"

    # 2.0s sine @ 440Hz (-24dB) + 1.5s silence + 2.0s sine @ 660Hz (-24dB) = 5.5s total
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=1280x720:rate=30:duration=5.5",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:sample_rate=48000:duration=2.0",
        "-f",
        "lavfi",
        "-i",
        "anullsrc=r=48000:cl=stereo:d=1.5",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=660:sample_rate=48000:duration=2.0",
        "-filter_complex",
        "[1:a]volume=0.6,aformat=channel_layouts=stereo[a1];"
        "[2:a]aformat=channel_layouts=stereo[a2];"
        "[3:a]volume=0.6,aformat=channel_layouts=stereo[a3];"
        "[a1][a2][a3]concat=n=3:v=0:a=1[aout]",
        "-map",
        "0:v",
        "-map",
        "[aout]",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        str(raw_mp4),
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    assert proc.returncode == 0, f"FFmpeg fixture synthesis failed: {proc.stderr[-800:]}"

    srt_file.write_text(
        "1\n00:00:00,200 --> 00:00:01,800\nShorts Studio MCP\nAuto-Edit Pipeline\n\n"
        "2\n00:00:02,000 --> 00:00:03,800\nZero Cloud Upload.\n100% Local FFmpeg.\n",
        encoding="utf-8",
    )
    return {"raw_mp4": raw_mp4, "srt": srt_file, "work": work}


def test_probe_video(sample_media: dict[str, Path]) -> None:
    meta = probe_video(str(sample_media["raw_mp4"]), measure_loudness=True)
    assert meta["width"] == 1280
    assert meta["height"] == 720
    assert meta["is_vertical_9_16"] is False
    assert 5.0 <= meta["duration_sec"] <= 6.0
    assert meta["fps"] == pytest.approx(30.0, abs=0.5)
    assert meta["has_audio"] is True
    assert meta["loudness_lufs"] is not None
    assert meta["loudness_lufs"] < -18.0


def test_auto_reframe_vertical_blur_pad(sample_media: dict[str, Path], tmp_path: Path) -> None:
    out = tmp_path / "reframed_blur.mp4"
    res = auto_reframe_vertical(str(sample_media["raw_mp4"]), str(out), mode="blur_pad")
    assert out.is_file()
    assert res["width"] == 1080
    assert res["height"] == 1920
    assert res["is_vertical_9_16"] is True


def test_auto_reframe_vertical_center_crop(sample_media: dict[str, Path], tmp_path: Path) -> None:
    out = tmp_path / "reframed_crop.mp4"
    res = auto_reframe_vertical(str(sample_media["raw_mp4"]), str(out), mode="center_crop")
    assert out.is_file()
    assert res["width"] == 1080
    assert res["height"] == 1920
    assert res["is_vertical_9_16"] is True


def test_silence_trim_removes_dead_air(sample_media: dict[str, Path], tmp_path: Path) -> None:
    out = tmp_path / "trimmed.mp4"
    res = silence_trim(
        str(sample_media["raw_mp4"]),
        str(out),
        noise_db=-32.0,
        min_silence_sec=0.45,
        pad_sec=0.08,
    )
    assert out.is_file()
    assert res["segments_kept"] == 2
    assert res["removed_sec"] >= 0.9
    assert res["trimmed_duration_sec"] < res["original_duration_sec"] - 0.9


def test_master_audio_loudnorm(sample_media: dict[str, Path], tmp_path: Path) -> None:
    out = tmp_path / "mastered.mp4"
    res = master_audio(
        str(sample_media["raw_mp4"]),
        str(out),
        target_lufs=-14.0,
        true_peak_dbtp=-1.5,
        highpass_hz=80,
        two_pass=True,
    )
    assert out.is_file()
    assert res["after_lufs"] is not None
    assert abs(res["after_lufs"] - (-14.0)) <= 2.0
    assert res["after_true_peak_dbtp"] is not None
    assert res["after_true_peak_dbtp"] <= -0.9


def test_burn_subtitles_safe_zone(sample_media: dict[str, Path], tmp_path: Path) -> None:
    reframed = tmp_path / "vert.mp4"
    auto_reframe_vertical(str(sample_media["raw_mp4"]), str(reframed), mode="blur_pad")
    subbed = tmp_path / "subbed.mp4"
    res = burn_subtitles(
        str(reframed),
        str(sample_media["srt"]),
        str(subbed),
        style="hormozi_yellow",
        safe_zone="shorts",
    )
    assert subbed.is_file()
    assert res["subtitle_cues"] == 2
    assert res["width"] == 1080
    assert res["height"] == 1920


def test_batch_pipeline_end_to_end(sample_media: dict[str, Path], tmp_path: Path) -> None:
    out_dir = tmp_path / "batch_out"
    res = batch_pipeline(
        str(sample_media["raw_mp4"]),
        str(out_dir),
        preset_name="yt_shorts_standard",
        subtitles_path=str(sample_media["srt"]),
    )
    assert Path(res["output_video"]).is_file()
    assert Path(res["qa_report_path"]).is_file()
    assert res["qa_pass"] is True
    assert all(res["checks"].values())
    qa_data = json.loads(Path(res["qa_report_path"]).read_text(encoding="utf-8"))
    assert qa_data["final_probe"]["width"] == 1080
    assert qa_data["final_probe"]["height"] == 1920
    assert qa_data["steps"]["silence_trim"]["removed_sec"] >= 0.9


def test_cli_probe_subcommand(sample_media: dict[str, Path]) -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "shorts_studio_mcp", "probe", str(sample_media["raw_mp4"]), "--no-loudness"],
        env=_env_with_src(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=True,
    )
    data = json.loads(proc.stdout)
    assert data["width"] == 1280
    assert data["height"] == 720


def test_mcp_stdio_jsonrpc_protocol(sample_media: dict[str, Path], tmp_path: Path) -> None:
    """Verify full MCP stdio JSON-RPC 2.0 lifecycle: initialize -> tools/list -> tools/call."""
    reframed_out = tmp_path / "mcp_reframed.mp4"
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "ping"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "probe_video",
                "arguments": {"input_path": str(sample_media["raw_mp4"]), "measure_loudness": False},
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {
                "name": "auto_reframe_vertical",
                "arguments": {
                    "input_path": str(sample_media["raw_mp4"]),
                    "output_path": str(reframed_out),
                    "mode": "center_crop",
                },
            },
        },
    ]
    stdin_payload = "\n".join(json.dumps(m) for m in messages) + "\n"
    proc = subprocess.run(
        [sys.executable, "-m", "shorts_studio_mcp"],
        input=stdin_payload,
        env=_env_with_src(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=120,
        check=True,
    )
    lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    assert len(lines) == 5, f"Expected 5 responses (notification produces none), got {len(lines)}: {lines}"
    resps = [json.loads(ln) for ln in lines]

    # 1. initialize
    assert resps[0]["id"] == 1
    assert resps[0]["result"]["serverInfo"]["name"] == "shorts-studio-mcp"
    # 2. ping
    assert resps[1]["id"] == 2
    assert resps[1]["result"] == {}
    # 3. tools/list
    assert resps[2]["id"] == 3
    tool_names = {t["name"] for t in resps[2]["result"]["tools"]}
    assert tool_names == {
        "probe_video",
        "auto_reframe_vertical",
        "silence_trim",
        "master_audio",
        "burn_subtitles",
        "batch_pipeline",
    }
    # 4. tools/call probe_video
    assert resps[3]["id"] == 4
    assert resps[3]["result"]["isError"] is False
    probe_out = json.loads(resps[3]["result"]["content"][0]["text"])
    assert probe_out["width"] == 1280
    # 5. tools/call auto_reframe_vertical
    assert resps[4]["id"] == 5
    assert resps[4]["result"]["isError"] is False
    ref_out = json.loads(resps[4]["result"]["content"][0]["text"])
    assert ref_out["width"] == 1080
    assert ref_out["height"] == 1920
    assert reframed_out.is_file()


def test_mcp_stdio_content_length_framing() -> None:
    """Verify backward compatibility with Content-Length framed JSON-RPC messages."""
    req = json.dumps({"jsonrpc": "2.0", "id": 99, "method": "ping"})
    framed = f"Content-Length: {len(req.encode('utf-8'))}\r\n\r\n{req}"
    proc = subprocess.run(
        [sys.executable, "-m", "shorts_studio_mcp"],
        input=framed,
        env=_env_with_src(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=30,
        check=True,
    )
    assert "Content-Length:" in proc.stdout
    body = proc.stdout.replace("\r\n", "\n").split("\n\n", 1)[1]
    parsed = json.loads(body)
    assert parsed["id"] == 99
    assert parsed["result"] == {}


def test_encode_param_validation_blocks_injection(tmp_path: Path) -> None:
    import pytest
    from shorts_studio_mcp.ffmpeg_ops import _escape_ffmpeg_filter_path, _validate_encode_params

    assert _validate_encode_params("fast", 20) == ("fast", 20)
    with pytest.raises(ValueError):
        _validate_encode_params("fast;rm -rf /", 20)
    with pytest.raises(ValueError):
        _validate_encode_params("fast", 99)
    with pytest.raises(ValueError):
        _validate_encode_params("fast", -1)

    tricky = tmp_path / "it's:a_test.ass"
    tricky.write_text("", encoding="utf-8")
    escaped = _escape_ffmpeg_filter_path(tricky)
    assert "\\'" in escaped or "\'" in escaped
    assert r"\:" in escaped
