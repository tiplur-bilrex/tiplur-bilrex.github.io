#!/usr/bin/env python3
"""Build the LoRA training-history artifact for the site."""

from __future__ import annotations

import csv
import json
import math
import shutil
import statistics
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

try:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter
except Exception:
    matplotlib = None
    plt = None
    FuncFormatter = None


SITE_ROOT = Path(__file__).resolve().parent.parent
EWM_ROOT = SITE_ROOT.parent
WLA_ROOT = EWM_ROOT / "python" / "WLA"
ASSET_ROOT = SITE_ROOT / "assets" / "demonstrations"

SLUG = "lora_training_history"
TITLE = "LoRA Training History"
SUMMARY = (
    "Saved adapter-checkpoint lineage, training configuration, dataset growth, "
    "stability diagnostics, and reward-consumption history for the current fine-tuned model runs."
)


def first_non_empty(*values: object) -> str:
    for value in values:
        if value is None:
            continue
        text = str(value).strip()
        if text:
            return text
    return ""


def iso_to_long_date(value: str) -> str:
    if not value:
        return ""
    normalized = value.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError:
        return value
    return f"{dt.strftime('%B')} {dt.day}, {dt.year}"


def iso_to_short_date(value: str) -> str:
    if not value:
        return ""
    normalized = value.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError:
        return value
    return f"{dt.strftime('%b')} {dt.day}, {dt.year}"


def format_scalar_or_range(values: set[object]) -> object:
    normalized = sorted({value for value in values if value not in (None, "")})
    if not normalized:
        return ""
    if len(normalized) == 1:
        return normalized[0]
    return normalized


def format_int(value: object) -> str:
    try:
        return f"{int(value):,}"
    except Exception:
        return str(value)


def load_successful_non_replace_observation_events() -> list[tuple[datetime, str]]:
    observations_root = WLA_ROOT / "data" / "observations"
    rows: list[tuple[datetime, str]] = []
    for path in sorted(observations_root.glob("obs_*.json")):
        payload = load_json(path)
        if not isinstance(payload, dict):
            continue
        if not bool(payload.get("observation_successful")):
            continue
        observation_id = str(payload.get("id") or path.stem).strip()
        if not observation_id or observation_id.endswith("_replace"):
            continue
        created_at = str(payload.get("created_at") or "").strip()
        if not created_at:
            continue
        try:
            created_dt = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
        except ValueError:
            continue
        rows.append((created_dt, observation_id))
    return rows


def load_successful_non_replace_observation_reward_rows() -> list[dict[str, object]]:
    observations_root = WLA_ROOT / "data" / "observations"
    rows: list[dict[str, object]] = []
    for path in sorted(observations_root.glob("obs_*.json")):
        payload = load_json(path)
        if not isinstance(payload, dict):
            continue
        if not bool(payload.get("observation_successful")):
            continue
        observation_id = str(payload.get("id") or path.stem).strip()
        if not observation_id or observation_id.endswith("_replace"):
            continue
        created_at = str(payload.get("created_at") or "").strip()
        if not created_at:
            continue
        try:
            created_dt = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
        except ValueError:
            continue

        ancestry_path = observations_root / observation_id / "ancestry_graph.json"
        total_reward = 0.0
        consumed_entries: list[tuple[int, float]] = []
        if ancestry_path.exists():
            graph = load_json(ancestry_path)
            nodes = (graph.get("nodes") or {}) if isinstance(graph, dict) else {}
            for node in nodes.values():
                if not isinstance(node, dict):
                    continue
                for entry in node.get("pending_reward") or []:
                    if not isinstance(entry, dict):
                        continue
                    try:
                        total_reward += float(entry.get("reward") or 0.0)
                    except Exception:
                        continue
                for entry in node.get("consumed_reward") or []:
                    if not isinstance(entry, dict):
                        continue
                    try:
                        reward = float(entry.get("reward") or 0.0)
                    except Exception:
                        continue
                    total_reward += reward
                    checkpoint_id = str(entry.get("lora_checkpoint_id") or "").strip()
                    if not checkpoint_id:
                        continue
                    try:
                        checkpoint_ordinal = int(checkpoint_id.split("__", 1)[0].lstrip("v"))
                    except Exception:
                        continue
                    consumed_entries.append((checkpoint_ordinal, reward))

        rows.append(
            {
                "observation_id": observation_id,
                "created_at": created_dt,
                "total_reward": total_reward,
                "consumed_entries": consumed_entries,
            }
        )
    return rows


def write_text_if_changed(path: Path, text: str) -> None:
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def write_json(path: Path, payload: object) -> None:
    write_text_if_changed(path, json.dumps(payload, indent=2) + "\n")


def copy_file(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and src.read_bytes() == dest.read_bytes():
        return
    shutil.copy2(src, dest)


def write_zip_if_changed(zip_path: Path, asset_dir: Path) -> None:
    with tempfile.NamedTemporaryFile(delete=False, suffix=".zip") as tmp:
        tmp_path = Path(tmp.name)
    try:
        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for path in sorted(asset_dir.rglob("*")):
                if path.is_dir():
                    continue
                zf.write(path, arcname=f"{asset_dir.name}/{path.relative_to(asset_dir)}")
        if zip_path.exists() and zip_path.read_bytes() == tmp_path.read_bytes():
            tmp_path.unlink()
            return
        zip_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path.replace(zip_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ):
        try:
            return ImageFont.truetype(candidate, size=size)
        except Exception:
            continue
    return ImageFont.load_default()


def _map_x(index: int, count: int, left: float, right: float) -> float:
    if count <= 1:
        return (left + right) / 2
    return left + index * (right - left) / (count - 1)


def _map_y(value: float, y_min: float, y_max: float, top: float, bottom: float) -> float:
    span = max(1e-9, y_max - y_min)
    return bottom - (value - y_min) * (bottom - top) / span


def _draw_rotated_text(
    image: Image.Image,
    *,
    position: tuple[int, int],
    text: str,
    angle: int,
    font: ImageFont.ImageFont,
    fill: str,
) -> None:
    bbox = font.getbbox(text)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]
    text_img = Image.new("RGBA", (text_w + 8, text_h + 8), (255, 255, 255, 0))
    text_draw = ImageDraw.Draw(text_img)
    text_draw.text((4, 4), text, font=font, fill=fill)
    rotated = text_img.rotate(angle, expand=True)
    image.paste(rotated, position, rotated)


def _draw_panel(
    image: Image.Image,
    draw: ImageDraw.ImageDraw,
    values: list[float],
    labels: list[str],
    *,
    left: int,
    top: int,
    right: int,
    bottom: int,
    title: str,
    value_fmt: str,
    line_color: str,
    y_axis_label: str,
    font_sm: ImageFont.ImageFont,
    font_md: ImageFont.ImageFont,
    y_floor: float | None = None,
    show_x_axis_label: bool = True,
    annotate_last: bool = False,
) -> None:
    draw.rectangle((left, top, right, bottom), outline="#cbd5e1", width=1)
    draw.text((left + 10, top - 24), title, fill="#0f172a", font=font_md)
    _draw_rotated_text(
        image,
        position=(left - 120, top + (bottom - top) // 2 - 45),
        text=y_axis_label,
        angle=90,
        font=font_sm,
        fill="#475569",
    )
    if not values:
        return
    y_min = min(values)
    y_max = max(values)
    if math.isclose(y_min, y_max):
        y_min -= 1.0
        y_max += 1.0
    if y_floor is not None:
        y_min = float(y_floor)
        y_max += 0.08 * max(1.0, y_max - y_min)
    else:
        pad = 0.08 * max(1.0, y_max - y_min)
        y_min -= pad
        y_max += pad

    for t in range(5):
        yv = y_min + (y_max - y_min) * t / 4
        py = _map_y(yv, y_min, y_max, top, bottom)
        draw.line((left, py, right, py), fill="#e2e8f0", width=1)
        draw.text((left - 70, py - 7), value_fmt.format(yv), fill="#64748b", font=font_sm)

    points = []
    for idx, value in enumerate(values):
        px = _map_x(idx, len(values), left, right)
        py = _map_y(value, y_min, y_max, top, bottom)
        points.append((px, py))
    if len(points) >= 2:
        draw.line(points, fill=line_color, width=3)
    for idx, (px, py) in enumerate(points):
        draw.ellipse((px - 4, py - 4, px + 4, py + 4), fill="white", outline=line_color, width=2)
        draw.text((px - 14, bottom + 8), labels[idx], fill="#334155", font=font_sm)
    if annotate_last and points:
        px, py = points[-1]
        value_label = value_fmt.format(values[-1])
        label_bbox = font_sm.getbbox(value_label)
        label_w = label_bbox[2] - label_bbox[0]
        label_h = label_bbox[3] - label_bbox[1]
        label_x = min(right - label_w - 18, px + 10)
        label_y = max(top + 8, py - label_h - 10)
        draw.rounded_rectangle(
            (label_x - 6, label_y - 4, label_x + label_w + 6, label_y + label_h + 4),
            radius=8,
            fill="white",
            outline=line_color,
            width=1,
        )
        draw.text((label_x, label_y), value_label, fill=line_color, font=font_sm)
    if show_x_axis_label:
        draw.text((left + (right - left) // 2 - 72, bottom + 28), "Saved checkpoint version", fill="#475569", font=font_sm)


def draw_dataset_growth(rows: list[dict[str, object]], out_path: Path) -> None:
    width = 1400
    height = 920
    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    font_sm = _load_font(16)
    font_md = _load_font(20)
    font_lg = _load_font(28)
    labels = [f"v{row['save_ordinal']}" for row in rows]

    draw.text((70, 24), "Dataset Growth Across Saved LoRA Versions", fill="#0f172a", font=font_lg)
    draw.text((70, 54), "Growth in training examples, cumulative rewarded observations at training time, and tracked definitions across saved checkpoints.", fill="#475569", font=font_sm)

    panels = [
        ("Training examples", [float(row["num_examples"]) for row in rows], "#2d6a4f"),
        ("Cumulative rewarded observations at training time", [float(row["archive_successful_non_replace_observation_count"]) for row in rows], "#a16207"),
        ("Tracked definitions", [float(row["num_definitions"]) for row in rows], "#7c3aed"),
    ]
    top = 120
    panel_h = 205
    gap = 50
    for idx, (title, values, color) in enumerate(panels):
        y0 = top + idx * (panel_h + gap)
        _draw_panel(
            img,
            draw,
            values,
            labels,
            left=130,
            top=y0,
            right=1280,
            bottom=y0 + panel_h,
            title=title,
            value_fmt="{:.0f}",
            line_color=color,
            y_axis_label=title,
            font_sm=font_sm,
            font_md=font_md,
            y_floor=0.0,
            show_x_axis_label=idx == len(panels) - 1,
            annotate_last=True,
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)


def draw_training_stability(rows: list[dict[str, object]], out_path: Path) -> None:
    width = 1400
    height = 760
    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    font_sm = _load_font(16)
    font_md = _load_font(20)
    font_lg = _load_font(28)
    labels = [f"v{row['save_ordinal']}" for row in rows]

    draw.text((70, 24), "Training Stability by Saved Version", fill="#0f172a", font=font_lg)
    draw.text((70, 62), "Run-level aggregates: mean example reward across logged training batches, and clipped-token share across logged completion tokens.", fill="#475569", font=font_sm)
    draw.text((70, 86), "Lower clipped-token share means fewer completion tokens fell outside the allowed policy-ratio band.", fill="#475569", font=font_sm)

    panels = [
        (
            "Mean example reward across logged training batches",
            [float(row["run_reward_mean_example"]) for row in rows],
            labels,
            "#0f766e",
            "{:.3f}",
            0.0,
            "Mean example reward",
        ),
        (
            "Completion tokens clipped by stabilizer across logged completion tokens",
            [100.0 * float(row["run_clipped_completion_token_share"]) for row in rows],
            labels,
            "#b45309",
            "{:.1f}%",
            0.0,
            "Clipped token share",
        ),
    ]
    top = 165
    panel_h = 210
    gap = 55
    for idx, (title, values, labels, color, fmt, y_floor, y_axis_label) in enumerate(panels):
        y0 = top + idx * (panel_h + gap)
        _draw_panel(
            img,
            draw,
            values,
            labels,
            left=130,
            top=y0,
            right=1280,
            bottom=y0 + panel_h,
            title=title,
            value_fmt=fmt,
            line_color=color,
            y_axis_label=y_axis_label,
            font_sm=font_sm,
            font_md=font_md,
            y_floor=y_floor,
            show_x_axis_label=idx == len(panels) - 1,
            annotate_last=True,
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)


def draw_reward_consumption(rows: list[dict[str, object]], out_path: Path) -> None:
    width = 1400
    height = 780
    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    font_sm = _load_font(16)
    font_md = _load_font(20)
    font_lg = _load_font(28)

    draw.text((70, 24), "Consumed vs Pending Reward by Checkpoint", fill="#0f172a", font=font_lg)
    draw.text((70, 62), "Each checkpoint shows reward consumed by that training job and reward still pending in the archive immediately afterward.", fill="#475569", font=font_sm)
    draw.text((70, 86), "Pending reward here means outstanding sub-threshold reward from rewarded observations available by that checkpoint.", fill="#475569", font=font_sm)

    chart_left = 120
    chart_right = 1310
    chart_top = 170
    chart_bottom = 590
    draw.rectangle((chart_left, chart_top, chart_right, chart_bottom), outline="#cbd5e1", width=1)

    totals = [
        max(float(row["consumed_reward"]), float(row["pending_reward_after_checkpoint"]))
        for row in rows
    ]
    y_min = 0.0
    y_max = max(totals) if totals else 1.0
    y_max *= 1.15

    for t in range(5):
        yv = y_min + (y_max - y_min) * t / 4
        py = _map_y(yv, y_min, y_max, chart_top, chart_bottom)
        draw.line((chart_left, py, chart_right, py), fill="#e2e8f0", width=1)
        draw.text((chart_left - 70, py - 7), f"{yv:.2f}", fill="#64748b", font=font_sm)
    _draw_rotated_text(
        img,
        position=(chart_left - 115, chart_top + (chart_bottom - chart_top) // 2 - 40),
        text="Reward total",
        angle=90,
        font=font_sm,
        fill="#475569",
    )

    if rows:
        bar_gap = 24
        total_width = chart_right - chart_left
        group_w = (total_width - bar_gap * (len(rows) + 1)) / len(rows)
        inner_gap = 10
        bar_w = (group_w - inner_gap) / 2
        for idx, row in enumerate(rows):
            group_left = chart_left + bar_gap + idx * (group_w + bar_gap)
            consumed_x0 = group_left
            consumed_x1 = consumed_x0 + bar_w
            pending_x0 = consumed_x1 + inner_gap
            pending_x1 = pending_x0 + bar_w
            y1 = chart_bottom

            consumed = float(row["consumed_reward"])
            pending = float(row["pending_reward_after_checkpoint"])

            consumed_y0 = _map_y(consumed, y_min, y_max, chart_top, chart_bottom)
            pending_y0 = _map_y(pending, y_min, y_max, chart_top, chart_bottom)

            draw.rectangle((consumed_x0, consumed_y0, consumed_x1, y1), fill="#2d496e", outline="#1e293b", width=1)
            draw.rectangle((pending_x0, pending_y0, pending_x1, y1), fill="#c89f65", outline="#8b6b3d", width=1)

            consumed_label = f"{consumed:.2f}"
            pending_label = f"{pending:.2f}"
            consumed_bbox = font_sm.getbbox(consumed_label)
            pending_bbox = font_sm.getbbox(pending_label)
            consumed_label_w = consumed_bbox[2] - consumed_bbox[0]
            pending_label_w = pending_bbox[2] - pending_bbox[0]
            consumed_label_x = consumed_x0 + ((consumed_x1 - consumed_x0) - consumed_label_w) / 2
            pending_label_x = pending_x0 + ((pending_x1 - pending_x0) - pending_label_w) / 2
            draw.text((consumed_label_x, consumed_y0 - 20), consumed_label, fill="#0f172a", font=font_sm)
            draw.text((pending_label_x, pending_y0 - 20), pending_label, fill="#0f172a", font=font_sm)
            draw.text((group_left + 10, chart_bottom + 10), f"v{row['save_ordinal']}", fill="#334155", font=font_sm)
            draw.text((group_left, chart_bottom + 28), f"{row['archive_successful_non_replace_observation_count']} observations", fill="#64748b", font=font_sm)

    draw.text((630, chart_bottom + 56), "Saved checkpoint version", fill="#475569", font=font_md)
    legend_y = height - 74
    draw.text((120, legend_y), "Legend:", fill="#0f172a", font=font_md)
    draw.rectangle((250, legend_y + 3, 274, legend_y + 21), fill="#2d496e", outline="#1e293b", width=1)
    draw.text((286, legend_y), "Reward consumed by that training job", fill="#334155", font=font_sm)
    draw.rectangle((810, legend_y + 3, 834, legend_y + 21), fill="#c89f65", outline="#8b6b3d", width=1)
    draw.text((846, legend_y), "Reward still pending in archive after that job", fill="#334155", font=font_sm)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)


_draw_dataset_growth_pil = draw_dataset_growth
_draw_training_stability_pil = draw_training_stability
_draw_reward_consumption_pil = draw_reward_consumption


def _matplotlib_available() -> bool:
    return plt is not None and FuncFormatter is not None


def _style_matplotlib_axis(ax) -> None:
    ax.set_facecolor("#f8fafc")
    ax.set_axisbelow(True)
    ax.grid(axis="y", color="#dbe3ee", linewidth=0.9)
    ax.grid(axis="x", visible=False)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#cbd5e1")
    ax.spines["bottom"].set_color("#cbd5e1")
    ax.tick_params(axis="both", colors="#334155", labelsize=10)


def _annotate_last_point(ax, x_value: float, y_value: float, label: str, color: str) -> None:
    ax.annotate(
        label,
        xy=(x_value, y_value),
        xytext=(10, -12),
        textcoords="offset points",
        fontsize=10,
        color=color,
        bbox={"boxstyle": "round,pad=0.3", "fc": "white", "ec": color, "lw": 1},
    )


def _save_matplotlib_figure(fig, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=100, facecolor=fig.get_facecolor(), edgecolor="none")
    plt.close(fig)


def _draw_dataset_growth_matplotlib(rows: list[dict[str, object]], out_path: Path) -> None:
    labels = [f"v{row['save_ordinal']}" for row in rows]
    x_values = list(range(len(rows)))
    panels = [
        (
            "Training examples",
            "Examples",
            [float(row["num_examples"]) for row in rows],
            "#2f6f55",
        ),
        (
            "Cumulative rewarded observations available by training time",
            "Observations",
            [float(row["archive_successful_non_replace_observation_count"]) for row in rows],
            "#a16207",
        ),
        (
            "Tracked definitions",
            "Definitions",
            [float(row["num_definitions"]) for row in rows],
            "#6d28d9",
        ),
    ]

    fig, axes = plt.subplots(3, 1, figsize=(14, 9.2), sharex=True, facecolor="white")
    fig.subplots_adjust(left=0.09, right=0.98, bottom=0.09, top=0.85, hspace=0.42)
    fig.text(0.09, 0.955, "Dataset Growth Across Saved LoRA Versions", fontsize=22, fontweight="bold", color="#0f172a")
    fig.text(
        0.09,
        0.925,
        "Growth in training examples, cumulative rewarded observations at training time, and tracked definitions across saved checkpoints.",
        fontsize=11,
        color="#475569",
    )

    for ax, (panel_title, y_label, values, color) in zip(axes, panels):
        _style_matplotlib_axis(ax)
        ax.set_title(panel_title, loc="left", fontsize=12, fontweight="bold", color="#0f172a", pad=10)
        ax.plot(
            x_values,
            values,
            color=color,
            linewidth=2.7,
            marker="o",
            markersize=7,
            markerfacecolor="white",
            markeredgewidth=2,
        )
        ax.fill_between(x_values, values, [0.0] * len(values), color=color, alpha=0.08)
        ax.set_ylabel(y_label, fontsize=11, color="#334155")
        ax.set_ylim(bottom=0.0)
        ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:,.0f}"))
        if x_values:
            _annotate_last_point(ax, x_values[-1], values[-1], f"{values[-1]:,.0f}", color)

    axes[-1].set_xticks(x_values, labels)
    axes[-1].set_xlabel("Saved checkpoint version", fontsize=11, color="#475569")
    _save_matplotlib_figure(fig, out_path)


def _draw_training_stability_matplotlib(rows: list[dict[str, object]], out_path: Path) -> None:
    labels = [f"v{row['save_ordinal']}" for row in rows]
    x_values = list(range(len(rows)))
    panels = [
        (
            "Mean example reward across logged training batches",
            "Reward",
            [float(row["run_reward_mean_example"]) for row in rows],
            "#0f766e",
            lambda value: f"{value:.3f}",
            FuncFormatter(lambda value, _: f"{value:.3f}"),
        ),
        (
            "Completion tokens clipped by stabilizer across logged completion tokens",
            "Clipped share",
            [100.0 * float(row["run_clipped_completion_token_share"]) for row in rows],
            "#b45309",
            lambda value: f"{value:.1f}%",
            FuncFormatter(lambda value, _: f"{value:.1f}%"),
        ),
    ]

    fig, axes = plt.subplots(2, 1, figsize=(14, 7.6), sharex=True, facecolor="white")
    fig.subplots_adjust(left=0.09, right=0.98, bottom=0.1, top=0.8, hspace=0.45)
    fig.text(0.09, 0.955, "Training Stability by Saved Version", fontsize=22, fontweight="bold", color="#0f172a")
    fig.text(
        0.09,
        0.922,
        "Run-level aggregates: mean example reward across logged training batches, and clipped-token share across logged completion tokens.",
        fontsize=11,
        color="#475569",
    )
    fig.text(
        0.09,
        0.895,
        "Lower clipped-token share means fewer completion tokens fell outside the allowed policy-ratio band.",
        fontsize=11,
        color="#475569",
    )

    for ax, (panel_title, y_label, values, color, label_fmt, tick_fmt) in zip(axes, panels):
        _style_matplotlib_axis(ax)
        ax.set_title(panel_title, loc="left", fontsize=12, fontweight="bold", color="#0f172a", pad=10)
        ax.plot(
            x_values,
            values,
            color=color,
            linewidth=2.7,
            marker="o",
            markersize=7,
            markerfacecolor="white",
            markeredgewidth=2,
        )
        ax.fill_between(x_values, values, [0.0] * len(values), color=color, alpha=0.08)
        ax.set_ylabel(y_label, fontsize=11, color="#334155")
        ax.set_ylim(bottom=0.0)
        ax.yaxis.set_major_formatter(tick_fmt)
        if x_values:
            _annotate_last_point(ax, x_values[-1], values[-1], label_fmt(values[-1]), color)

    axes[-1].set_xticks(x_values, labels)
    axes[-1].set_xlabel("Saved checkpoint version", fontsize=11, color="#475569")
    _save_matplotlib_figure(fig, out_path)


def _draw_reward_consumption_matplotlib(rows: list[dict[str, object]], out_path: Path) -> None:
    labels = [f"v{row['save_ordinal']}" for row in rows]
    x_values = list(range(len(rows)))
    consumed = [float(row["consumed_reward"]) for row in rows]
    pending = [float(row["pending_reward_after_checkpoint"]) for row in rows]
    width = 0.34

    fig, ax = plt.subplots(figsize=(14, 7.8), facecolor="white")
    fig.subplots_adjust(left=0.09, right=0.98, bottom=0.29, top=0.8)
    fig.text(0.09, 0.955, "Consumed vs Pending Reward by Checkpoint", fontsize=22, fontweight="bold", color="#0f172a")
    fig.text(
        0.09,
        0.922,
        "Each checkpoint shows reward consumed by that training job and reward still pending in the archive immediately afterward.",
        fontsize=11,
        color="#475569",
    )
    fig.text(
        0.09,
        0.895,
        "Pending reward here means outstanding sub-threshold reward from rewarded observations available by that checkpoint.",
        fontsize=11,
        color="#475569",
    )

    _style_matplotlib_axis(ax)
    consumed_bars = ax.bar(
        [x - width / 2 for x in x_values],
        consumed,
        width=width,
        color="#315c86",
        edgecolor="#1e293b",
        linewidth=0.8,
        label="Reward consumed by that training job",
    )
    pending_bars = ax.bar(
        [x + width / 2 for x in x_values],
        pending,
        width=width,
        color="#d0a66b",
        edgecolor="#8b6b3d",
        linewidth=0.8,
        label="Reward still pending after that job",
    )

    ax.set_ylabel("Reward total", fontsize=11, color="#334155")
    ax.set_xlabel("Saved checkpoint version", fontsize=11, color="#475569")
    ax.xaxis.set_label_coords(0.5, -0.24)
    ax.set_xticks(x_values, labels)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:.2f}"))
    ax.margins(x=0.03)
    ax.legend(loc="upper left", frameon=False, fontsize=10)

    upper = max([*consumed, *pending], default=1.0)
    ax.set_ylim(0.0, upper * 1.18 if upper > 0 else 1.0)

    for bar in [*consumed_bars, *pending_bars]:
        height = float(bar.get_height())
        ax.annotate(
            f"{height:.2f}",
            xy=(bar.get_x() + bar.get_width() / 2, height),
            xytext=(0, 5),
            textcoords="offset points",
            ha="center",
            va="bottom",
            fontsize=9,
            color="#0f172a",
        )

    for x_value, row in zip(x_values, rows):
        ax.text(
            x_value,
            -0.13,
            f"{row['archive_successful_non_replace_observation_count']} obs",
            transform=ax.get_xaxis_transform(),
            ha="center",
            va="top",
            fontsize=9,
            color="#64748b",
        )

    _save_matplotlib_figure(fig, out_path)


def draw_dataset_growth(rows: list[dict[str, object]], out_path: Path) -> None:
    if _matplotlib_available():
        _draw_dataset_growth_matplotlib(rows, out_path)
        return
    _draw_dataset_growth_pil(rows, out_path)


def draw_training_stability(rows: list[dict[str, object]], out_path: Path) -> None:
    if _matplotlib_available():
        _draw_training_stability_matplotlib(rows, out_path)
        return
    _draw_training_stability_pil(rows, out_path)


def draw_reward_consumption(rows: list[dict[str, object]], out_path: Path) -> None:
    if _matplotlib_available():
        _draw_reward_consumption_matplotlib(rows, out_path)
        return
    _draw_reward_consumption_pil(rows, out_path)


def load_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def load_trainer_log_history(path: Path) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    if not path.exists():
        return rows
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text:
            continue
        try:
            payload = json.loads(text)
        except Exception:
            continue
        if isinstance(payload, dict):
            rows.append(payload)
    return rows


def summarize_run_level_stability(log_history: list[dict[str, object]]) -> dict[str, float]:
    total_examples = 0.0
    reward_sum = 0.0
    total_completion_tokens = 0.0
    clipped_completion_tokens = 0.0

    for rec in log_history:
        mean_reward = rec.get("rw_sft/mean_reward")
        sum_reward = rec.get("rw_sft/sum_reward")
        mean_tcomp = rec.get("rw_sft/mean_Tcomp")
        low_frac = rec.get("rw_sft/clip_ratio_low_frac")
        high_frac = rec.get("rw_sft/clip_ratio_high_frac")
        if mean_reward is None or sum_reward is None:
            continue
        try:
            mean_reward_f = float(mean_reward)
            sum_reward_f = float(sum_reward)
        except Exception:
            continue
        if math.isclose(mean_reward_f, 0.0, rel_tol=0.0, abs_tol=1e-12):
            continue
        batch_examples = sum_reward_f / mean_reward_f
        total_examples += batch_examples
        reward_sum += sum_reward_f

        if mean_tcomp is None or low_frac is None or high_frac is None:
            continue
        try:
            mean_tcomp_f = float(mean_tcomp)
            clipped_share_f = float(low_frac) + float(high_frac)
        except Exception:
            continue
        batch_completion_tokens = batch_examples * mean_tcomp_f
        total_completion_tokens += batch_completion_tokens
        clipped_completion_tokens += batch_completion_tokens * clipped_share_f

    return {
        "run_reward_mean_example": (reward_sum / total_examples) if total_examples > 0 else 0.0,
        "run_clipped_completion_token_share": (
            clipped_completion_tokens / total_completion_tokens
            if total_completion_tokens > 0
            else 0.0
        ),
    }


def load_consumed_reward_ledger() -> dict[str, dict[str, object]]:
    observations_root = WLA_ROOT / "data" / "observations"
    reward_totals: dict[str, dict[str, object]] = {}
    for ancestry_path in sorted(observations_root.glob("obs_*/ancestry_graph.json")):
        graph = load_json(ancestry_path)
        nodes = (graph.get("nodes") or {}) if isinstance(graph, dict) else {}
        for node in nodes.values():
            if not isinstance(node, dict):
                continue
            consumed_entries = node.get("consumed_reward") or []
            if not consumed_entries:
                continue
            checkpoint_ids_in_node: set[str] = set()
            for entry in consumed_entries:
                if not isinstance(entry, dict):
                    continue
                checkpoint_id = str(entry.get("lora_checkpoint_id") or "").strip()
                if not checkpoint_id:
                    continue
                ledger_row = reward_totals.setdefault(
                    checkpoint_id,
                    {
                        "consumed_reward": 0.0,
                        "observation_ids": set(),
                        "def_ids": set(),
                        "entry_count": 0,
                    },
                )
                ledger_row["consumed_reward"] = float(ledger_row["consumed_reward"]) + float(entry.get("reward") or 0.0)
                ledger_row["entry_count"] = int(ledger_row["entry_count"]) + 1
                observation_id = str(entry.get("observation_id") or "").strip()
                if observation_id:
                    cast_observation_ids = ledger_row["observation_ids"]
                    if isinstance(cast_observation_ids, set):
                        cast_observation_ids.add(observation_id)
                checkpoint_ids_in_node.add(checkpoint_id)
            def_id = str(node.get("def_id") or "").strip()
            if def_id:
                for checkpoint_id in checkpoint_ids_in_node:
                    ledger_row = reward_totals.get(checkpoint_id)
                    if not ledger_row:
                        continue
                    cast_def_ids = ledger_row["def_ids"]
                    if isinstance(cast_def_ids, set):
                        cast_def_ids.add(def_id)

    normalized: dict[str, dict[str, object]] = {}
    for checkpoint_id, row in reward_totals.items():
        observation_ids = row.get("observation_ids")
        def_ids = row.get("def_ids")
        normalized[checkpoint_id] = {
            "consumed_reward": float(row.get("consumed_reward") or 0.0),
            "observation_count": len(observation_ids) if isinstance(observation_ids, set) else 0,
            "def_count": len(def_ids) if isinstance(def_ids, set) else 0,
            "entry_count": int(row.get("entry_count") or 0),
        }
    return normalized


def write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, object]]) -> None:
    with tempfile.NamedTemporaryFile("w", delete=False, encoding="utf-8", newline="") as tmp:
        writer = csv.DictWriter(tmp, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
        tmp_path = Path(tmp.name)
    try:
        write_text_if_changed(path, tmp_path.read_text(encoding="utf-8"))
    finally:
        tmp_path.unlink(missing_ok=True)


def build_public_checkpoint_provenance(
    *,
    checkpoint_provenance: dict[str, object],
    checkpoint_metadata: dict[str, object],
    training_setup_summary: dict[str, object],
    base_model_name: str,
) -> dict[str, object]:
    adapter_config = checkpoint_provenance.get("adapter_config") or {}
    training_provenance = (checkpoint_metadata.get("extra") or {}).get("training_provenance") or {}
    training_data = (training_provenance.get("training_data") or {}).get("definitions_by_observation") or {}
    code = checkpoint_provenance.get("code") or {}
    packages = checkpoint_provenance.get("packages") or {}
    metrics = checkpoint_provenance.get("metrics") or {}
    return {
        "schema_version": checkpoint_provenance.get("schema_version"),
        "kind": checkpoint_provenance.get("kind"),
        "version_id": checkpoint_provenance.get("version_id"),
        "created_at": checkpoint_provenance.get("created_at"),
        "save_ordinal": checkpoint_provenance.get("save_ordinal"),
        "global_step": checkpoint_provenance.get("global_step"),
        "job_name": checkpoint_provenance.get("job_name"),
        "run_id": checkpoint_provenance.get("run_id"),
        "base_model_name": base_model_name,
        "code": {
            "revision": code.get("revision"),
            "revision_source": code.get("revision_source"),
            "code_hash_matches": code.get("code_hash_matches"),
        },
        "packages": packages,
        "metrics": metrics,
        "adapter": {
            "peft_type": adapter_config.get("peft_type"),
            "lora_rank": adapter_config.get("r"),
            "lora_alpha": adapter_config.get("lora_alpha"),
            "lora_dropout": adapter_config.get("lora_dropout"),
            "target_modules_count": len(adapter_config.get("target_modules") or []),
        },
        "training_data": {
            "num_examples": training_data.get("num_examples"),
            "num_observations": training_data.get("num_observations"),
            "num_definitions": training_data.get("num_definitions"),
        },
        "training_setup": {
            "fine_tuning_method": training_setup_summary.get("fine_tuning_method"),
            "serving_setup": training_setup_summary.get("serving_setup"),
            "training_stabilizer": training_setup_summary.get("training_stabilizer"),
            "training_precision": training_setup_summary.get("training_precision"),
            "optimizer": training_setup_summary.get("optimizer"),
            "latest_training_instance_type": training_setup_summary.get("latest_training_instance_type"),
            "latest_training_region": training_setup_summary.get("latest_training_region"),
        },
    }


def build_public_run_record(run_record: dict[str, object]) -> dict[str, object]:
    trainer_metrics = ((run_record.get("health") or {}).get("trainer_metrics") or {})
    return {
        "run_id": run_record.get("run_id"),
        "checkpoint_id": run_record.get("checkpoint_id"),
        "global_step": run_record.get("global_step"),
        "steps_trained": run_record.get("steps_trained"),
        "dataset_len": run_record.get("dataset_len"),
        "metrics": run_record.get("metrics"),
        "health": {
            "trainer_metrics": {
                "schema_version": trainer_metrics.get("schema_version"),
                "created_at": trainer_metrics.get("created_at"),
                "records": trainer_metrics.get("records"),
                "last_step": trainer_metrics.get("last_step"),
                "scalars": trainer_metrics.get("scalars"),
                "distributions": trainer_metrics.get("distributions"),
            }
        },
    }


def build_artifact() -> None:
    checkpoints_root = WLA_ROOT / "data" / "checkpoints"
    versions_root = checkpoints_root / "versions"
    runs_root = checkpoints_root / "runs"
    base_root = checkpoints_root / "base"
    sft_pairs_path = WLA_ROOT / "data" / "sft_pairs.jsonl"

    version_dirs = []
    for path in sorted(versions_root.iterdir()):
        if not path.is_dir():
            continue
        if path.name == "latest":
            continue
        if not (path / "metadata.json").exists():
            continue
        version_dirs.append(path)

    versions = []
    reward_rows = []
    code_revisions = set()
    instance_types = set()
    regions = set()
    sft_modes = set()
    max_seq_lengths = set()
    infer_max_completion = set()
    max_examples_values = set()
    learning_rates = set()
    stabilizer_methods = set()
    latest_version = None
    consumed_reward_ledger = load_consumed_reward_ledger()
    successful_non_replace_events = load_successful_non_replace_observation_events()
    successful_non_replace_reward_rows = load_successful_non_replace_observation_reward_rows()

    for version_dir in version_dirs:
        metadata = load_json(version_dir / "metadata.json")
        provenance = load_json(version_dir / "provenance.json")
        run_id = metadata.get("run_id")
        run_record = load_json(runs_root / run_id / "run_record.json")
        trainer_log_history = load_trainer_log_history(runs_root / run_id / "metrics" / "trainer_log_history.jsonl")
        run_level_stability = summarize_run_level_stability(trainer_log_history)
        resolved_env = load_json(runs_root / run_id / "resolved_training_env.json")
        values = (resolved_env.get("preflight") or {}).get("values") or {}
        env_redacted = resolved_env.get("resolved_env_redacted") or {}
        training_provenance = (metadata.get("extra") or {}).get("training_provenance") or {}
        defs_summary = ((training_provenance.get("training_data") or {}).get("definitions_by_observation") or {})
        created_at_text = str(metadata.get("created_at") or "").strip()
        created_at_dt = datetime.fromisoformat(created_at_text.replace("Z", "+00:00"))
        archive_successful_non_replace_observation_count = sum(
            1 for event_time, _ in successful_non_replace_events if event_time <= created_at_dt
        )

        version_row = {
            "version_id": metadata["version_id"],
            "version_short": metadata["version_id"].split("__", 1)[0],
            "save_ordinal": int(metadata["save_ordinal"]),
            "created_at": metadata["created_at"],
            "run_id": run_id,
            "global_step": int(metadata["global_step"]),
            "reward": float(metadata["metrics"]["reward"]),
            "rw_sft_loss": float(metadata["metrics"]["rw_sft_loss"]),
            "train_loss": float(metadata["metrics"]["train_loss"]),
            "clip_ratio_mean": float(metadata["metrics"].get("clip_ratio_mean") or 0.0),
            "clip_ratio_low_frac": float(metadata["metrics"].get("clip_ratio_low_frac") or 0.0),
            "clip_ratio_high_frac": float(metadata["metrics"].get("clip_ratio_high_frac") or 0.0),
            "run_reward_mean_example": float(run_level_stability["run_reward_mean_example"]),
            "run_clipped_completion_token_share": float(run_level_stability["run_clipped_completion_token_share"]),
            "dataset_len": int(run_record.get("dataset_len") or 0),
            "steps_trained": int(run_record.get("steps_trained") or 0),
            "reward_mean": float((((run_record.get("health") or {}).get("trainer_metrics") or {}).get("distributions") or {}).get("reward", {}).get("mean") or 0.0),
            "reward_p90": float((((run_record.get("health") or {}).get("trainer_metrics") or {}).get("distributions") or {}).get("reward", {}).get("p90") or 0.0),
            "tokens_per_sec_mean": float((((run_record.get("health") or {}).get("trainer_metrics") or {}).get("distributions") or {}).get("tokens_per_sec", {}).get("mean") or 0.0),
            "num_examples": int(defs_summary.get("num_examples") or 0),
            "num_observations": int(defs_summary.get("num_observations") or 0),
            "num_definitions": int(defs_summary.get("num_definitions") or 0),
            "archive_successful_non_replace_observation_count": archive_successful_non_replace_observation_count,
            "code_revision": str((training_provenance.get("code") or {}).get("revision") or ""),
            "lora_rank": int((metadata.get("adapter_config") or {}).get("r") or 0),
            "lora_alpha": int((metadata.get("adapter_config") or {}).get("lora_alpha") or 0),
            "target_modules_count": len((metadata.get("adapter_config") or {}).get("target_modules") or []),
            "learning_rate": float((training_provenance.get("training_args") or {}).get("learning_rate") or 0.0),
            "train_max_seq_length": int(values.get("WLA_TRAIN_MAX_SEQ_LENGTH") or env_redacted.get("WLA_TRAIN_MAX_SEQ_LENGTH") or 0),
            "sequence_constraint": int(values.get("WLA_SEQUENCE_CONSTRAINT") or env_redacted.get("WLA_SEQUENCE_CONSTRAINT") or 0),
            "infer_max_completion": int(values.get("WLA_INFER_MAX_COMPLETION") or env_redacted.get("WLA_INFER_MAX_COMPLETION") or 0),
            "max_llm_io_examples": int(values.get("WLA_MAX_LLM_IO_EXAMPLES") or env_redacted.get("WLA_MAX_LLM_IO_EXAMPLES") or 0),
            "stabilizer_method": str(values.get("WLA_STABILIZER_METHOD") or env_redacted.get("WLA_STABILIZER_METHOD") or ""),
            "instance_type": str(resolved_env.get("instance_type") or ""),
            "region": str(resolved_env.get("region") or ""),
            "sft_mode": str(resolved_env.get("sft_mode") or ""),
        }
        versions.append(version_row)
        latest_version = version_row

        code_revisions.add(version_row["code_revision"])
        instance_types.add(version_row["instance_type"])
        regions.add(version_row["region"])
        sft_modes.add(version_row["sft_mode"])
        max_seq_lengths.add(version_row["train_max_seq_length"])
        infer_max_completion.add(version_row["infer_max_completion"])
        if version_row["max_llm_io_examples"] > 0:
            max_examples_values.add(version_row["max_llm_io_examples"])
        if version_row["learning_rate"] > 0:
            learning_rates.add(version_row["learning_rate"])
        if version_row["stabilizer_method"]:
            stabilizer_methods.add(version_row["stabilizer_method"])

        archive_reward_total = float(
            sum(
                float(obs_row["total_reward"])
                for obs_row in successful_non_replace_reward_rows
                if obs_row["created_at"] <= created_at_dt
            )
        )
        archive_consumed_reward_through_checkpoint = float(
            sum(
                reward
                for obs_row in successful_non_replace_reward_rows
                if obs_row["created_at"] <= created_at_dt
                for checkpoint_ordinal, reward in obs_row["consumed_entries"]
                if checkpoint_ordinal <= int(metadata["save_ordinal"])
            )
        )
        archive_pending_reward_after_checkpoint = max(
            archive_reward_total - archive_consumed_reward_through_checkpoint,
            0.0,
        )

        plan_path = version_dir / "consumption_plan.json"
        plan = load_json(plan_path)
        pending_entries = (plan.get("pending_entries_by_def") or {})
        plan_observation_count = len(plan.get("observation_ids") or [])

        receipt_path = version_dir / "reward_consumption_receipt.json"
        consumed_reward = 0.0
        receipt_observation_count = 0
        def_count = 0
        entry_count = 0
        has_receipt = False
        consumption_source = "planned_only"
        if receipt_path.exists():
            receipt = load_json(receipt_path)
            plan_summary = receipt.get("plan_summary") or {}
            consumed_reward = float(plan_summary.get("total_reward") or 0.0)
            receipt_observation_count = int(plan_summary.get("observation_count") or 0)
            def_count = int(plan_summary.get("def_count") or 0)
            entry_count = int(plan_summary.get("entry_count") or 0)
            has_receipt = True
            consumption_source = "receipt"
        else:
            ledger_row = consumed_reward_ledger.get(version_row["version_id"]) or {}
            if ledger_row:
                consumed_reward = float(ledger_row.get("consumed_reward") or 0.0)
                receipt_observation_count = int(ledger_row.get("observation_count") or 0)
                def_count = int(ledger_row.get("def_count") or 0)
                entry_count = int(ledger_row.get("entry_count") or 0)
                consumption_source = "observation_ledger"

        reward_rows.append(
            {
                "version_id": version_row["version_id"],
                "version_short": version_row["version_short"],
                "save_ordinal": version_row["save_ordinal"],
                "created_at": version_row["created_at"],
                "archive_successful_non_replace_observation_count": version_row["archive_successful_non_replace_observation_count"],
                "archive_reward_total": archive_reward_total,
                "consumed_reward": consumed_reward,
                "pending_reward_after_checkpoint": archive_pending_reward_after_checkpoint,
                "observation_count": receipt_observation_count or plan_observation_count,
                "def_count": def_count or len(pending_entries),
                "entry_count": entry_count or sum(len(values) for values in pending_entries.values()),
                "has_receipt": has_receipt,
                "consumption_source": consumption_source,
            }
        )
        version_row["consumed_reward_total"] = consumed_reward

    versions.sort(key=lambda row: row["save_ordinal"])
    reward_rows.sort(key=lambda row: row["save_ordinal"])
    latest_version = versions[-1]
    latest_version_id = latest_version["version_id"]
    latest_run_id = latest_version["run_id"]
    latest_version_dir = versions_root / latest_version_id

    sft_pairs_line_count = sum(1 for _ in sft_pairs_path.open(encoding="utf-8"))
    base_adapter_config = load_json(base_root / "adapter_config.json")
    base_provenance = load_json(base_root / "provenance.json")
    latest_checkpoint_metadata = load_json(latest_version_dir / "metadata.json")
    latest_checkpoint_provenance = load_json(latest_version_dir / "provenance.json")
    latest_run_record = load_json(runs_root / latest_run_id / "run_record.json")
    latest_resolved_env = load_json(runs_root / latest_run_id / "resolved_training_env.json")
    latest_env_redacted = latest_resolved_env.get("resolved_env_redacted") or {}
    latest_packages = latest_checkpoint_provenance.get("packages") or {}

    base_model_name = first_non_empty(
        latest_env_redacted.get("WLA_BASE_MODEL_COMPARE_NAME"),
        (latest_checkpoint_provenance.get("env") or {}).get("WLA_BASE_MODEL_COMPARE_NAME"),
        (base_provenance.get("env") or {}).get("WLA_BASE_MODEL_COMPARE_NAME"),
        ((latest_checkpoint_metadata.get("extra") or {}).get("training_provenance") or {}).get("base_model", {}).get("name"),
        ((base_provenance.get("base_model") or {}).get("name")),
    )
    latest_created_at = str(latest_version.get("created_at") or "")
    first_created_at = str(versions[0].get("created_at") or "")
    checkpoint_date_span = {
        "first_checkpoint_created_at": first_created_at,
        "latest_checkpoint_created_at": latest_created_at,
        "first_checkpoint_date_long": iso_to_long_date(first_created_at),
        "latest_checkpoint_date_long": iso_to_long_date(latest_created_at),
    }
    package_versions = {
        "torch": first_non_empty(latest_packages.get("torch")),
        "transformers": first_non_empty(latest_packages.get("transformers")),
        "peft": first_non_empty(latest_packages.get("peft")),
    }
    package_display_names = {
        "torch": "PyTorch",
        "transformers": "Transformers",
        "peft": "PEFT",
    }
    training_stack = ["UnSloth"]
    training_stack.extend(
        f"{package_display_names[name]} {version}"
        for name, version in package_versions.items()
        if version
    )
    latest_training_data = ((((latest_checkpoint_metadata.get("extra") or {}).get("training_provenance") or {}).get("training_data") or {}).get("definitions_by_observation") or {})
    latest_run_dataset_examples = int(latest_run_record.get("dataset_len") or 0)
    latest_run_observation_count = int(latest_training_data.get("num_observations") or latest_version.get("num_observations") or 0)
    latest_run_definition_count = int(latest_training_data.get("num_definitions") or latest_version.get("num_definitions") or 0)
    latest_archive_successful_non_replace_observation_count = int(latest_version.get("archive_successful_non_replace_observation_count") or 0)
    latest_training_provenance = ((latest_checkpoint_metadata.get("extra") or {}).get("training_provenance") or {})
    latest_training_args = latest_training_provenance.get("training_args") or {}
    latest_trained_from = latest_training_provenance.get("trained_from") or {}
    training_precision = "bf16" if latest_training_args.get("bf16") else ("fp16" if latest_training_args.get("fp16") else "fp32")
    optimizer_name = first_non_empty(latest_training_args.get("optim"))
    fine_tuning_method = "Reward-weighted SFT on credited llm_output artifacts from successful observations"
    serving_setup = "Base model plus the latest LoRA adapter checkpoint"
    training_stabilizer = first_non_empty(
        latest_resolved_env.get("preflight", {}).get("values", {}).get("WLA_STABILIZER_METHOD"),
        latest_env_redacted.get("WLA_STABILIZER_METHOD"),
    )
    stabilizer_explanation = (
        "clip_higher ratio clipping against cached completion log-probabilities to limit destabilizing policy jumps"
        if training_stabilizer == "clip_higher"
        else training_stabilizer
    )
    checkpoint_progression = (
        "Each saved adapter resumes from the previous saved adapter when available"
        if latest_trained_from.get("adapter_resume_enabled")
        else "Each saved adapter is trained independently"
    )
    learning_rate_values = sorted(learning_rates)
    learning_rate_summary = [f"{value:g}" for value in learning_rate_values]
    learning_rate_change_note = ""
    if learning_rate_values:
        if len(learning_rate_values) == 1:
            learning_rate_change_note = f"Learning rate stayed at {learning_rate_values[0]:g} across all saved runs."
        else:
            latest_lr = latest_version.get("learning_rate") or 0.0
            prior_lrs = sorted({value for value in learning_rate_values if not math.isclose(value, float(latest_lr), rel_tol=0.0, abs_tol=1e-12)})
            if prior_lrs and latest_lr:
                learning_rate_change_note = (
                    f"Learning rate was {prior_lrs[0]:g} through v{versions[-2]['save_ordinal']} "
                    f"and changed to {float(latest_lr):g} at v{latest_version['save_ordinal']}."
                )
            else:
                learning_rate_change_note = (
                    "Learning rate changed across runs: " + ", ".join(f"{value:g}" for value in learning_rate_values) + "."
                )
    capped_versions = [row for row in versions if int(row.get("max_llm_io_examples") or 0) > 0]
    example_cap_note = ""
    if capped_versions:
        first_capped = capped_versions[0]
        cap_value = int(first_capped["max_llm_io_examples"])
        if len(capped_versions) == len(versions):
            example_cap_note = f"A {cap_value}-example training cap was used across all saved runs."
        else:
            example_cap_note = f"A {cap_value}-example training cap was introduced at v{first_capped['save_ordinal']}."
    hyperparameter_tuning_note = " ".join(part for part in [
        "We tuned some training-job parameters across runs while keeping the core setup fixed.",
        learning_rate_change_note,
        example_cap_note,
        "Core model, LoRA shape, optimizer, precision, and hardware remained the same."
    ] if part)

    training_setup_summary = {
        "title": TITLE,
        "latest_checkpoint_id": latest_version_id,
        "latest_run_id": latest_run_id,
        "saved_checkpoint_count": len(versions),
        "base_model_name": base_model_name,
        "peft_type": base_adapter_config.get("peft_type"),
        "lora_rank": base_adapter_config.get("r"),
        "lora_alpha": base_adapter_config.get("lora_alpha"),
        "lora_dropout": base_adapter_config.get("lora_dropout"),
        "target_modules_count": len(base_adapter_config.get("target_modules") or []),
        "instance_types": sorted(instance_types),
        "regions": sorted(regions),
        "sft_modes": sorted(sft_modes),
        "max_token_sequence_length": sorted(max_seq_lengths),
        "sequence_constraint": sorted({row["sequence_constraint"] for row in versions}),
        "infer_max_completion": sorted(infer_max_completion),
        "max_llm_io_examples": sorted(max_examples_values),
        "sft_pairs_line_count": sft_pairs_line_count,
        "code_revisions": [row["code_revision"] for row in versions],
        "checkpoint_date_span": checkpoint_date_span,
        "latest_run_dataset_examples": latest_run_dataset_examples,
        "latest_run_observation_count": latest_run_observation_count,
        "latest_run_definition_count": latest_run_definition_count,
        "latest_archive_successful_non_replace_observation_count": latest_archive_successful_non_replace_observation_count,
        "package_versions": package_versions,
        "training_stack": training_stack,
        "training_software": "UnSloth",
        "fine_tuning_method": fine_tuning_method,
        "serving_setup": serving_setup,
        "training_stabilizer": training_stabilizer,
        "training_stabilizer_explanation": stabilizer_explanation,
        "training_precision": training_precision,
        "optimizer": optimizer_name,
        "learning_rates": learning_rate_summary,
        "hyperparameter_tuning_note": hyperparameter_tuning_note,
        "checkpoint_progression": checkpoint_progression,
        "latest_training_instance_type": latest_version["instance_type"],
        "latest_training_region": latest_version["region"],
        "latest_sft_mode": latest_version["sft_mode"],
        "latest_sequence_length": latest_version["train_max_seq_length"],
        "latest_infer_max_completion": latest_version["infer_max_completion"],
    }

    dataset_growth_summary = {
        "title": "Dataset growth by saved version",
        "versions": [
            {
                "version_id": row["version_id"],
                "save_ordinal": row["save_ordinal"],
                "num_examples": row["num_examples"],
                "archive_successful_non_replace_observation_count": row["archive_successful_non_replace_observation_count"],
                "training_dataset_observation_count": row["num_observations"],
                "num_definitions": row["num_definitions"],
            }
            for row in versions
        ],
    }

    reward_consumption_summary = {
        "title": "Reward consumed by each saved version and reward still pending afterward",
        "versions": reward_rows,
    }

    asset_dir = ASSET_ROOT / SLUG
    if asset_dir.exists():
        shutil.rmtree(asset_dir)
    summaries_dir = asset_dir / "summaries"
    figures_dir = asset_dir / "figures"
    source_records_dir = asset_dir / "source_records"
    summaries_dir.mkdir(parents=True, exist_ok=True)
    figures_dir.mkdir(parents=True, exist_ok=True)
    source_records_dir.mkdir(parents=True, exist_ok=True)

    write_csv(
        summaries_dir / "checkpoint_history.csv",
        [
            "version_id",
            "save_ordinal",
            "created_at",
            "run_id",
            "global_step",
            "reward",
            "rw_sft_loss",
            "train_loss",
            "clip_ratio_mean",
            "clip_ratio_low_frac",
            "clip_ratio_high_frac",
            "run_reward_mean_example",
            "run_clipped_completion_token_share",
            "dataset_len",
            "steps_trained",
            "reward_mean",
            "reward_p90",
            "tokens_per_sec_mean",
            "num_examples",
            "num_observations",
            "num_definitions",
            "code_revision",
            "lora_rank",
            "lora_alpha",
            "target_modules_count",
            "learning_rate",
            "train_max_seq_length",
            "sequence_constraint",
            "infer_max_completion",
            "max_llm_io_examples",
            "stabilizer_method",
            "instance_type",
            "region",
            "sft_mode",
        ],
        versions,
    )
    write_json(summaries_dir / "training_setup_summary.json", training_setup_summary)
    write_json(summaries_dir / "dataset_growth_summary.json", dataset_growth_summary)
    write_csv(
        summaries_dir / "reward_consumption_summary.csv",
        [
            "version_id",
            "created_at",
            "archive_reward_total",
            "consumed_reward",
            "pending_reward_after_checkpoint",
            "observation_count",
            "def_count",
            "entry_count",
            "has_receipt",
            "consumption_source",
        ],
        reward_rows,
    )
    write_json(summaries_dir / "reward_consumption_summary.json", reward_consumption_summary)

    draw_dataset_growth(versions, figures_dir / "dataset_growth.png")
    draw_training_stability(versions, figures_dir / "training_stability_by_checkpoint.png")
    draw_reward_consumption(reward_rows, figures_dir / "reward_consumption_by_checkpoint.png")

    write_json(
        source_records_dir / "latest_checkpoint_provenance.json",
        build_public_checkpoint_provenance(
            checkpoint_provenance=latest_checkpoint_provenance,
            checkpoint_metadata=latest_checkpoint_metadata,
            training_setup_summary=training_setup_summary,
            base_model_name=base_model_name,
        ),
    )
    receipt_path = latest_version_dir / "reward_consumption_receipt.json"
    if receipt_path.exists():
        write_json(
            source_records_dir / "latest_reward_consumption_receipt.json",
            load_json(receipt_path),
        )
    write_json(
        source_records_dir / "latest_run_record.json",
        build_public_run_record(latest_run_record),
    )

    readme_lines = [
        f"# {TITLE}",
        "",
        SUMMARY,
        "",
        f"- Saved checkpoints summarized: {len(versions)}",
        (
            "- Checkpoint span: "
            f"{checkpoint_date_span['first_checkpoint_date_long']} to "
            f"{checkpoint_date_span['latest_checkpoint_date_long']}"
        ),
        f"- Base model: {base_model_name}",
        f"- Training stack: {' + '.join(training_stack)}",
        f"- LoRA rank / alpha: {base_adapter_config.get('r')} / {base_adapter_config.get('lora_alpha')}",
        f"- Latest run training set: {latest_run_dataset_examples} examples ({latest_run_definition_count} tracked definitions)",
        f"- Archive state at latest checkpoint: {latest_archive_successful_non_replace_observation_count} successful non-replace observations overall",
        f"- Current staged corpus: {sft_pairs_line_count} SFT pairs",
        f"- Platform: {latest_version['instance_type']} in {latest_version['region']}",
        f"- Sequence limits: {latest_version['train_max_seq_length']} training tokens, {latest_version['infer_max_completion']} max completion tokens",
        "",
        "Training and serving setup",
        "",
        f"- Fine-tuning method: {fine_tuning_method}",
        f"- Serving model: {serving_setup}",
        f"- Training stabilizer: {training_stabilizer} ({stabilizer_explanation})",
        f"- Training precision / optimizer: {training_precision} with {optimizer_name}",
        f"- Recipe tuning across runs: {hyperparameter_tuning_note}",
        f"- Checkpoint progression: {checkpoint_progression}",
        f"- Target modules adapted: {len(base_adapter_config.get('target_modules') or [])}",
        "- Included raw records are reader-facing summaries of the latest checkpoint provenance, latest run metrics, and latest reward-consumption receipt, with host-specific storage details removed.",
        "",
    ]
    write_text_if_changed(asset_dir / "README.md", "\n".join(readme_lines))

    package_manifest = {
        "package_slug": SLUG,
        "title": TITLE,
        "summary": SUMMARY,
        "overview": {
            "saved_checkpoint_count": len(versions),
            "latest_checkpoint_id": latest_version_id,
            "latest_run_id": latest_run_id,
            "checkpoint_span": checkpoint_date_span,
            "base_model_name": base_model_name,
            "training_stack": training_stack,
            "fine_tuning_method": fine_tuning_method,
            "serving_setup": serving_setup,
            "training_stabilizer": training_stabilizer,
            "training_stabilizer_explanation": stabilizer_explanation,
            "training_precision": training_precision,
            "optimizer": optimizer_name,
            "learning_rates": learning_rate_summary,
            "hyperparameter_tuning_note": hyperparameter_tuning_note,
            "checkpoint_progression": checkpoint_progression,
            "max_token_sequence_length": sorted(max_seq_lengths),
            "lora_rank": base_adapter_config.get("r"),
            "lora_alpha": base_adapter_config.get("lora_alpha"),
            "target_modules_count": len(base_adapter_config.get("target_modules") or []),
            "latest_run_dataset_examples": latest_run_dataset_examples,
            "latest_run_observation_count": latest_run_observation_count,
            "latest_run_definition_count": latest_run_definition_count,
            "latest_archive_successful_non_replace_observation_count": latest_archive_successful_non_replace_observation_count,
            "latest_training_instance_type": latest_version["instance_type"],
            "latest_training_region": latest_version["region"],
            "latest_sft_mode": latest_version["sft_mode"],
            "sft_pairs_line_count": sft_pairs_line_count,
        },
        "files": {
            "README.md": "Plain-language overview of the LoRA training-history artifact.",
            "summaries/checkpoint_history.csv": "One row per saved checkpoint with configuration, dataset scale, and top-line metrics.",
            "summaries/training_setup_summary.json": "Stable training setup summary, including LoRA parameters and max token sequence length.",
            "summaries/dataset_growth_summary.json": "Per-version growth in examples, rewarded observations, and tracked definitions.",
            "summaries/reward_consumption_summary.csv": "Per-checkpoint reward consumed by that training job and reward still pending in the archive afterward.",
            "summaries/reward_consumption_summary.json": "JSON form of the consumed-versus-pending reward history across all saved versions.",
            "figures/dataset_growth.png": "Examples, rewarded observations, and definition counts across saved versions.",
            "figures/training_stability_by_checkpoint.png": "Checkpoint reward scalar and clipped-token share across saved versions.",
            "figures/reward_consumption_by_checkpoint.png": "Reward consumed by each training job versus reward still pending in the archive afterward.",
            "source_records/latest_checkpoint_provenance.json": "Public latest-checkpoint provenance summary with code revision, package versions, adapter shape, and dataset counts.",
            "source_records/latest_reward_consumption_receipt.json": "Latest reward-consumption receipt showing what reward was applied at the newest checkpoint.",
            "source_records/latest_run_record.json": "Public latest-run record with trainer scalar summaries and distributions.",
        },
    }
    write_json(asset_dir / "package_manifest.json", package_manifest)

    zip_path = ASSET_ROOT / f"{SLUG}.zip"
    write_zip_if_changed(zip_path, asset_dir)
    print(f"built artifact package: {SLUG}")


def main() -> int:
    ASSET_ROOT.mkdir(parents=True, exist_ok=True)
    build_artifact()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
