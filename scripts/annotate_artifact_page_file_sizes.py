#!/usr/bin/env python3
"""Append current file sizes to downloadable links on artifact pages."""

from __future__ import annotations

import re
from pathlib import Path


SITE_ROOT = Path(__file__).resolve().parent.parent

TARGET_FILES = [
    SITE_ROOT / "artifacts-jenks-observation-loss-evaluation.qmd",
    SITE_ROOT / "artifacts-lora-training-history.qmd",
    SITE_ROOT / "artifacts-rewarded-observation-01.qmd",
    SITE_ROOT / "artifacts-rewarded-observation-16.qmd",
    SITE_ROOT / "artifacts-rewarded-observation-32.qmd",
    SITE_ROOT / "artifacts-scripted-dependency-tracking-benchmark-examples.qmd",
    SITE_ROOT / "includes" / "scripted_dependency_tracking_benchmark_examples_downloads.html",
]

SIZE_SUFFIX_RE = re.compile(r" \([0-9]+(?:\.[0-9]+)? [KMG]?B\)$")
MARKDOWN_LINK_RE = re.compile(
    r"(?<!\!)\[(?P<label>[^\]]+)\]\((?P<href>assets/[^)]+)\)(?P<attrs>\{[^}]*\})?"
)
MARKDOWN_IMAGE_RE = re.compile(
    r"!\[(?P<label>[^\]]+)\]\((?P<href>assets/[^)]+)\)(?P<attrs>\{[^}]*\})?"
)
HTML_LINK_RE = re.compile(
    r'<a href="(?P<href>assets/[^"]+)">(?P<label>[^<]+)</a>'
)


def format_size(size_bytes: int) -> str:
    if size_bytes < 1024:
        return f"{size_bytes} B"

    size = float(size_bytes)
    units = ["KB", "MB", "GB"]
    for unit in units:
        size /= 1024.0
        if size < 1024.0 or unit == units[-1]:
            if size >= 100:
                return f"{size:.0f} {unit}"
            if size >= 10:
                return f"{size:.1f} {unit}"
            return f"{size:.2f} {unit}"
    raise AssertionError("unreachable")


def strip_size_suffix(label: str) -> str:
    return SIZE_SUFFIX_RE.sub("", label)


def markdown_replacement(match: re.Match[str]) -> str:
    href = match.group("href")
    path = SITE_ROOT / href
    if not path.exists() or not path.is_file():
        return match.group(0)

    label = strip_size_suffix(match.group("label"))
    attrs = match.group("attrs") or ""
    size_text = format_size(path.stat().st_size)
    return f"[{label} ({size_text})]({href}){attrs}"


def html_replacement(match: re.Match[str]) -> str:
    href = match.group("href")
    path = SITE_ROOT / href
    if not path.exists() or not path.is_file():
        return match.group(0)

    label = strip_size_suffix(match.group("label"))
    size_text = format_size(path.stat().st_size)
    return f'<a href="{href}">{label} ({size_text})</a>'


def markdown_image_replacement(match: re.Match[str]) -> str:
    label = strip_size_suffix(match.group("label"))
    href = match.group("href")
    attrs = match.group("attrs") or ""
    return f"![{label}]({href}){attrs}"


def annotate_file(path: Path) -> None:
    original = path.read_text(encoding="utf-8")
    updated = MARKDOWN_IMAGE_RE.sub(markdown_image_replacement, original)
    updated = MARKDOWN_LINK_RE.sub(markdown_replacement, updated)
    updated = HTML_LINK_RE.sub(html_replacement, updated)
    if updated != original:
        path.write_text(updated, encoding="utf-8")


def main() -> int:
    for path in TARGET_FILES:
        annotate_file(path)
        print(f"annotated sizes: {path.relative_to(SITE_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
