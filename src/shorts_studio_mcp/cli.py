"""Command-line interface for Shorts Studio MCP."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Sequence

from . import __version__
from .ffmpeg_ops import (
    auto_reframe_vertical,
    batch_pipeline,
    burn_subtitles,
    master_audio,
    probe_video,
    silence_trim,
)
from .mcp_server import serve_stdio


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="shorts-studio-mcp",
        description="Local FFmpeg-powered Shorts, Reels & TikTok auto-editing CLI and MCP Server.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("serve", help="Run the MCP JSON-RPC 2.0 server over stdio (default when no subcommand is given).")

    p_probe = sub.add_parser("probe", help="Inspect video metadata and EBU R128 loudness.")
    p_probe.add_argument("input_path")
    p_probe.add_argument("--no-loudness", action="store_true", help="Skip LUFS loudness scan.")

    p_ref = sub.add_parser("reframe", help="Reframe video to 9:16 vertical (1080x1920).")
    p_ref.add_argument("input_path")
    p_ref.add_argument("output_path")
    p_ref.add_argument("--mode", choices=["blur_pad", "center_crop", "fit_pad"], default="blur_pad")
    p_ref.add_argument("--width", type=int, default=1080)
    p_ref.add_argument("--height", type=int, default=1920)
    p_ref.add_argument("--blur-sigma", type=int, default=24)

    p_trim = sub.add_parser("trim", help="Detect and remove dead silence for jump-cut pacing.")
    p_trim.add_argument("input_path")
    p_trim.add_argument("output_path")
    p_trim.add_argument("--noise-db", type=float, default=-32.0)
    p_trim.add_argument("--min-silence", type=float, default=0.45)
    p_trim.add_argument("--pad", type=float, default=0.08)

    p_master = sub.add_parser("master", help="Normalize audio to -14 LUFS / -1.5 dBTP.")
    p_master.add_argument("input_path")
    p_master.add_argument("output_path")
    p_master.add_argument("--lufs", type=float, default=-14.0)
    p_master.add_argument("--tp", type=float, default=-1.5)
    p_master.add_argument("--highpass", type=int, default=80)
    p_master.add_argument("--single-pass", action="store_true")

    p_sub = sub.add_parser("subtitles", help="Burn SRT/ASS captions into 9:16 safe-zone.")
    p_sub.add_argument("input_path")
    p_sub.add_argument("subtitles_path")
    p_sub.add_argument("output_path")
    p_sub.add_argument("--style", choices=["clean_minimal", "hormozi_yellow", "neon_cyan", "podcast_box"], default="hormozi_yellow")
    p_sub.add_argument("--safe-zone", choices=["shorts", "tiktok", "reels", "center"], default="shorts")
    p_sub.add_argument("--font-size", type=int, default=None)

    p_batch = sub.add_parser("batch", help="End-to-end 1-command Shorts pipeline + QA JSON report.")
    p_batch.add_argument("input_path")
    p_batch.add_argument("output_dir")
    p_batch.add_argument("--preset", default="yt_shorts_standard")
    p_batch.add_argument("--subtitles", default=None)
    p_batch.add_argument("--mode", choices=["blur_pad", "center_crop", "fit_pad"], default=None)
    p_batch.add_argument("--no-trim", action="store_true")
    p_batch.add_argument("--lufs", type=float, default=None)
    p_batch.add_argument("--tp", type=float, default=None)
    p_batch.add_argument("--style", default=None)
    p_batch.add_argument("--keep-intermediates", action="store_true")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command is None or args.command == "serve":
        serve_stdio()
        return 0

    if args.command == "probe":
        out = probe_video(args.input_path, measure_loudness=not args.no_loudness)
    elif args.command == "reframe":
        out = auto_reframe_vertical(
            args.input_path,
            args.output_path,
            mode=args.mode,
            width=args.width,
            height=args.height,
            blur_sigma=args.blur_sigma,
        )
    elif args.command == "trim":
        out = silence_trim(
            args.input_path,
            args.output_path,
            noise_db=args.noise_db,
            min_silence_sec=args.min_silence,
            pad_sec=args.pad,
        )
    elif args.command == "master":
        out = master_audio(
            args.input_path,
            args.output_path,
            target_lufs=args.lufs,
            true_peak_dbtp=args.tp,
            highpass_hz=args.highpass,
            two_pass=not args.single_pass,
        )
    elif args.command == "subtitles":
        out = burn_subtitles(
            args.input_path,
            args.subtitles_path,
            args.output_path,
            style=args.style,
            safe_zone=args.safe_zone,
            font_size=args.font_size,
        )
    elif args.command == "batch":
        out = batch_pipeline(
            args.input_path,
            args.output_dir,
            preset_name=args.preset,
            subtitles_path=args.subtitles,
            reframe_mode=args.mode,
            trim_silence=False if args.no_trim else None,
            target_lufs=args.lufs,
            true_peak_dbtp=args.tp,
            subtitle_style=args.style,
            keep_intermediates=args.keep_intermediates,
        )
    else:
        parser.print_help()
        return 2

    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
