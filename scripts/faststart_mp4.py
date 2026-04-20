#!/usr/bin/env python3
"""Rewrite an MP4 into fast-start layout by moving moov before mdat.

This keeps the encoded audio/video streams unchanged and only repackages the
container so browsers can seek sooner over static hosting.
"""

from __future__ import annotations

import argparse
import os
import shutil
import struct
import tempfile
from dataclasses import dataclass
from pathlib import Path


CONTAINER_BOX_TYPES = {
    b"moov",
    b"trak",
    b"mdia",
    b"minf",
    b"stbl",
    b"edts",
    b"dinf",
    b"udta",
    b"meta",
}


@dataclass(frozen=True)
class Box:
    start: int
    size: int
    header_size: int
    box_type: bytes

    @property
    def end(self) -> int:
        return self.start + self.size

    @property
    def payload_start(self) -> int:
        return self.start + self.header_size


def parse_boxes(buf: bytes, start: int = 0, end: int | None = None) -> list[Box]:
    if end is None:
        end = len(buf)
    pos = start
    boxes: list[Box] = []
    while pos + 8 <= end:
        size32 = struct.unpack_from(">I", buf, pos)[0]
        box_type = bytes(buf[pos + 4 : pos + 8])
        header_size = 8
        if size32 == 1:
            if pos + 16 > end:
                raise ValueError("Truncated extended-size MP4 box header")
            size = struct.unpack_from(">Q", buf, pos + 8)[0]
            header_size = 16
        elif size32 == 0:
            size = end - pos
        else:
            size = size32
        if size < header_size or pos + size > end:
            raise ValueError(
                f"Invalid MP4 box {box_type!r} at offset {pos} with size {size}"
            )
        boxes.append(Box(pos, size, header_size, box_type))
        pos += size
    if pos != end:
        raise ValueError("Trailing bytes found while parsing MP4 boxes")
    return boxes


def patch_chunk_offsets(buf: bytearray, start: int, end: int, delta: int) -> None:
    for box in parse_boxes(buf, start, end):
        if box.box_type == b"stco":
            entry_count = struct.unpack_from(">I", buf, box.payload_start + 4)[0]
            table_offset = box.payload_start + 8
            for i in range(entry_count):
                entry_offset = table_offset + 4 * i
                current = struct.unpack_from(">I", buf, entry_offset)[0]
                updated = current + delta
                if updated > 0xFFFFFFFF:
                    raise ValueError("stco offset overflow; co64 conversion is required")
                struct.pack_into(">I", buf, entry_offset, updated)
        elif box.box_type == b"co64":
            entry_count = struct.unpack_from(">I", buf, box.payload_start + 4)[0]
            table_offset = box.payload_start + 8
            for i in range(entry_count):
                entry_offset = table_offset + 8 * i
                current = struct.unpack_from(">Q", buf, entry_offset)[0]
                struct.pack_into(">Q", buf, entry_offset, current + delta)
        elif box.box_type in CONTAINER_BOX_TYPES:
            child_start = box.payload_start
            if box.box_type == b"meta":
                child_start += 4  # Full box header.
            patch_chunk_offsets(buf, child_start, box.end, delta)


def make_faststart(input_path: Path, output_path: Path) -> None:
    data = input_path.read_bytes()
    top_level = parse_boxes(data)
    moov = next((box for box in top_level if box.box_type == b"moov"), None)
    mdat = next((box for box in top_level if box.box_type == b"mdat"), None)
    if moov is None or mdat is None:
        raise ValueError("Expected both moov and mdat top-level MP4 boxes")
    if moov.start < mdat.start:
        if input_path != output_path:
            shutil.copyfile(input_path, output_path)
        return

    patched_moov = bytearray(data[moov.start : moov.end])
    delta = moov.size
    patch_chunk_offsets(patched_moov, moov.header_size, len(patched_moov), delta)

    with output_path.open("wb") as out:
        inserted = False
        for box in top_level:
            if box.box_type == b"moov":
                continue
            if not inserted and box.box_type == b"mdat":
                out.write(patched_moov)
                inserted = True
            out.write(data[box.start : box.end])
        if not inserted:
            out.write(patched_moov)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Input MP4 file")
    parser.add_argument(
        "output",
        type=Path,
        nargs="?",
        help="Output MP4 file (defaults to in-place rewrite via a temp file)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    input_path = args.input.resolve()
    if args.output is None:
        with tempfile.NamedTemporaryFile(
            suffix=input_path.suffix, dir=input_path.parent, delete=False
        ) as tmp:
            temp_path = Path(tmp.name)
        try:
            make_faststart(input_path, temp_path)
            os.replace(temp_path, input_path)
        finally:
            if temp_path.exists():
                temp_path.unlink()
    else:
        make_faststart(input_path, args.output.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
