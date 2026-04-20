#!/usr/bin/env python3
"""Fast-start all source MP4 assets before rendering the site."""

from __future__ import annotations

from pathlib import Path

from faststart_mp4 import make_faststart, parse_boxes


ROOT = Path(__file__).resolve().parent.parent
VIDEO_ROOT = ROOT / "assets"


def is_faststart(path: Path) -> bool:
    data = path.read_bytes()
    boxes = parse_boxes(data)
    moov = next((box for box in boxes if box.box_type == b"moov"), None)
    mdat = next((box for box in boxes if box.box_type == b"mdat"), None)
    if moov is None or mdat is None:
        raise ValueError(f"{path} is missing moov or mdat boxes")
    return moov.start < mdat.start


def main() -> int:
    if not VIDEO_ROOT.exists():
        return 0

    mp4_files = sorted(VIDEO_ROOT.rglob("*.mp4"))
    if not mp4_files:
        return 0

    for path in mp4_files:
        if is_faststart(path):
            print(f"faststart ok: {path.relative_to(ROOT)}")
            continue
        make_faststart(path, path)
        print(f"faststart fixed: {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
