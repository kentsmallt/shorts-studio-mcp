"""Zero-dependency JSON-RPC 2.0 MCP stdio server for Shorts Studio MCP."""

from __future__ import annotations

import json
import sys
import traceback
from typing import Any, Callable

from . import __version__
from .ffmpeg_ops import (
    auto_reframe_vertical,
    batch_pipeline,
    burn_subtitles,
    master_audio,
    probe_video,
    silence_trim,
)

PROTOCOL_VERSION = "2024-11-05"

TOOLS_SPEC: list[dict[str, Any]] = [
    {
        "name": "probe_video",
        "description": "Inspect video/audio metadata (resolution, fps, codec, duration) and EBU R128 loudness (LUFS / dBTP) via ffprobe & ffmpeg.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "input_path": {"type": "string", "description": "Path to input video file."},
                "measure_loudness": {
                    "type": "boolean",
                    "default": True,
                    "description": "Measure integrated LUFS and true peak dBTP.",
                },
            },
            "required": ["input_path"],
        },
    },
    {
        "name": "auto_reframe_vertical",
        "description": "Reframe any video to 9:16 vertical (1080x1920) for YouTube Shorts, TikTok, or Instagram Reels using blur_pad, center_crop, or fit_pad.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "input_path": {"type": "string"},
                "output_path": {"type": "string"},
                "mode": {"type": "string", "enum": ["blur_pad", "center_crop", "fit_pad"], "default": "blur_pad"},
                "width": {"type": "integer", "default": 1080},
                "height": {"type": "integer", "default": 1920},
                "blur_sigma": {"type": "integer", "default": 24},
            },
            "required": ["input_path", "output_path"],
        },
    },
    {
        "name": "silence_trim",
        "description": "Detect and remove dead silence using FFmpeg silencedetect for tight jump-cut short-form pacing.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "input_path": {"type": "string"},
                "output_path": {"type": "string"},
                "noise_db": {"type": "number", "default": -32.0},
                "min_silence_sec": {"type": "number", "default": 0.45},
                "pad_sec": {"type": "number", "default": 0.08},
            },
            "required": ["input_path", "output_path"],
        },
    },
    {
        "name": "master_audio",
        "description": "Normalize audio to EBU R128 broadcast loudness (-14 LUFS, -1.5 dBTP) with optional high-pass rumble filter.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "input_path": {"type": "string"},
                "output_path": {"type": "string"},
                "target_lufs": {"type": "number", "default": -14.0},
                "true_peak_dbtp": {"type": "number", "default": -1.5},
                "highpass_hz": {"type": "integer", "default": 80},
                "two_pass": {"type": "boolean", "default": True},
            },
            "required": ["input_path", "output_path"],
        },
    },
    {
        "name": "burn_subtitles",
        "description": "Burn styled SRT or ASS subtitles into 9:16 safe zones (avoiding YouTube Shorts, TikTok, and Reels UI overlap).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "input_path": {"type": "string"},
                "subtitles_path": {"type": "string"},
                "output_path": {"type": "string"},
                "style": {
                    "type": "string",
                    "enum": ["clean_minimal", "hormozi_yellow", "neon_cyan", "podcast_box"],
                    "default": "hormozi_yellow",
                },
                "safe_zone": {
                    "type": "string",
                    "enum": ["shorts", "tiktok", "reels", "center"],
                    "default": "shorts",
                },
                "font_size": {"type": "integer"},
            },
            "required": ["input_path", "subtitles_path", "output_path"],
        },
    },
    {
        "name": "batch_pipeline",
        "description": "End-to-end 1-command Shorts pipeline: raw clip -> jump-cut silence trim -> 9:16 reframe -> optional safe-zone subtitles -> -14 LUFS master + QA JSON report.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "input_path": {"type": "string"},
                "output_dir": {"type": "string"},
                "preset_name": {"type": "string", "default": "yt_shorts_standard"},
                "subtitles_path": {"type": "string"},
                "reframe_mode": {"type": "string", "enum": ["blur_pad", "center_crop", "fit_pad"]},
                "trim_silence": {"type": "boolean", "default": True},
                "target_lufs": {"type": "number", "default": -14.0},
                "true_peak_dbtp": {"type": "number", "default": -1.5},
                "subtitle_style": {"type": "string"},
                "keep_intermediates": {"type": "boolean", "default": False},
            },
            "required": ["input_path", "output_dir"],
        },
    },
]

TOOL_HANDLERS: dict[str, Callable[..., dict[str, Any]]] = {
    "probe_video": probe_video,
    "auto_reframe_vertical": auto_reframe_vertical,
    "silence_trim": silence_trim,
    "master_audio": master_audio,
    "burn_subtitles": burn_subtitles,
    "batch_pipeline": batch_pipeline,
}


def handle_jsonrpc(msg: dict[str, Any]) -> dict[str, Any] | None:
    """Process one JSON-RPC 2.0 MCP message and return response dict (or None for notifications)."""
    method = msg.get("method")
    req_id = msg.get("id")
    params = msg.get("params") or {}

    # Notifications have no id and expect no response
    if req_id is None and method in ("notifications/initialized", "notifications/cancelled"):
        return None

    if method == "initialize":
        client_ver = params.get("protocolVersion", PROTOCOL_VERSION)
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": client_ver if isinstance(client_ver, str) else PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {
                    "name": "shorts-studio-mcp",
                    "version": __version__,
                },
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS_SPEC}}

    if method == "resources/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"resources": []}}

    if method == "prompts/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"prompts": []}}

    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if name not in TOOL_HANDLERS:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": f"Unknown tool: {name}"},
            }
        try:
            res = TOOL_HANDLERS[name](**arguments)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(res, indent=2)}],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"error": str(exc), "type": type(exc).__name__})}],
                    "isError": True,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def _read_message(stream: Any) -> tuple[dict[str, Any] | None, bool]:
    """Read either a newline-delimited JSON-RPC message or a Content-Length framed message."""
    while True:
        line = stream.readline()
        if not line:
            return None, False
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.lower().startswith("content-length:"):
            length = int(stripped.split(":", 1)[1].strip())
            # consume remaining headers until blank line
            while True:
                hdr = stream.readline()
                if not hdr or hdr.strip() == "":
                    break
            body = stream.read(length)
            return json.loads(body), True
        return json.loads(stripped), False


def _write_message(stream: Any, payload: dict[str, Any], framed: bool) -> None:
    encoded = json.dumps(payload, separators=(",", ":"))
    if framed:
        raw = encoded.encode("utf-8")
        stream.write(f"Content-Length: {len(raw)}\r\n\r\n{encoded}")
    else:
        stream.write(encoded + "\n")
    stream.flush()


def serve_stdio() -> None:
    """Run the MCP JSON-RPC 2.0 server over stdin/stdout."""
    while True:
        try:
            msg, framed = _read_message(sys.stdin)
            if msg is None:
                break
            resp = handle_jsonrpc(msg)
            if resp is not None:
                _write_message(sys.stdout, resp, framed=framed)
        except json.JSONDecodeError as exc:
            _write_message(
                sys.stdout,
                {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}},
                framed=False,
            )
        except Exception as exc:
            sys.stderr.write(f"[shorts-studio-mcp] unhandled error: {exc}\n{traceback.format_exc()}\n")
            sys.stderr.flush()
