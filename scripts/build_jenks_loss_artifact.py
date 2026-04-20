#!/usr/bin/env python3
"""Build the conditional sequence-loss proxy artifact for the site."""

from __future__ import annotations

import csv
import html
import json
import pprint
import shutil
import statistics
import subprocess
import tempfile
import textwrap
import zipfile
from pathlib import Path

import plotly.graph_objects as go
from plotly.subplots import make_subplots


SITE_ROOT = Path(__file__).resolve().parent.parent
EWM_ROOT = SITE_ROOT.parent
WLA_ROOT = EWM_ROOT / "python" / "WLA"
ASSET_ROOT = SITE_ROOT / "assets" / "demonstrations"

SLUG = "jenks_observation_loss_evaluation"
TITLE = "Equality Proxy"
SUMMARY = (
    "Baseline observation-loss data, threshold outputs, and static plus "
    "interactive Jenks decision-space views."
)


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


def build_readme(summary_stats: dict[str, object]) -> str:
    lines = [
        f"# {TITLE}",
        "",
        SUMMARY,
        "",
        f"- Canonical baseline file: `data/default_observations.json`",
        f"- Example count: {summary_stats['observation_count']}",
        f"- Successful evaluations: {summary_stats['successful_count']}",
        f"- Failed evaluations: {summary_stats['failed_count']}",
        f"- Threshold source: `{summary_stats['threshold_source']}`",
        "- Included figures: a static decision-space PNG and an interactive hoverable HTML view.",
        "- Included tables: raw JSON baseline, flattened CSV export, and a compact overview manifest.",
        "- `Latest Loss`: loss on the tutor or sensor target using the incumbent latest-version computation result in the observation context.",
        "- `Updated Loss`: loss on that same target and context using the updated candidate-version computation result.",
        "- `Loss Delta`: `Latest Loss - Updated Loss`, so positive values mean the candidate version improved the match.",
        "",
    ]
    return "\n".join(lines)


def build_summary_stats(rows: list[dict[str, object]]) -> dict[str, object]:
    latest = [float(row["loss_evaluation"]["latest_loss"]) for row in rows]
    updated = [float(row["loss_evaluation"]["updated_loss"]) for row in rows]
    delta = [float(row["loss_evaluation"]["loss_delta"]) for row in rows]
    score = [float(row["loss_evaluation"]["score"]) for row in rows]
    thresholds = [float(row["loss_evaluation"]["threshold"]) for row in rows]
    threshold_sources = sorted({row["loss_evaluation"].get("threshold_source") for row in rows})

    return {
        "title": TITLE,
        "observation_count": len(rows),
        "successful_count": sum(row.get("observation_successful") is True for row in rows),
        "failed_count": sum(row.get("observation_successful") is False for row in rows),
        "avg_latest_loss": statistics.fmean(latest),
        "avg_updated_loss": statistics.fmean(updated),
        "avg_loss_delta": statistics.fmean(delta),
        "avg_score": statistics.fmean(score),
        "min_score": min(score),
        "max_score": max(score),
        "threshold_value": thresholds[0] if thresholds else None,
        "threshold_value_count": len({round(value, 12) for value in thresholds}),
        "threshold_source": threshold_sources[0] if len(threshold_sources) == 1 else threshold_sources,
        "source_file": "data/default_observations.json",
    }


def write_csv(rows: list[dict[str, object]], path: Path) -> None:
    fieldnames = [
        "observation_index",
        "context",
        "latest_loss",
        "updated_loss",
        "loss_delta",
        "score",
        "threshold",
        "threshold_source",
        "p_success",
        "observation_successful",
    ]
    output = []
    with tempfile.NamedTemporaryFile("w", delete=False, encoding="utf-8", newline="") as tmp:
        writer = csv.DictWriter(tmp, fieldnames=fieldnames)
        writer.writeheader()
        for index, row in enumerate(rows, start=1):
            loss_eval = row["loss_evaluation"]
            writer.writerow(
                {
                    "observation_index": index,
                    "context": row["context"],
                    "latest_loss": loss_eval["latest_loss"],
                    "updated_loss": loss_eval["updated_loss"],
                    "loss_delta": loss_eval["loss_delta"],
                    "score": loss_eval["score"],
                    "threshold": loss_eval["threshold"],
                    "threshold_source": loss_eval.get("threshold_source"),
                    "p_success": loss_eval.get("p_success"),
                    "observation_successful": row.get("observation_successful"),
                }
            )
        tmp_path = Path(tmp.name)
    try:
        text = tmp_path.read_text(encoding="utf-8")
        write_text_if_changed(path, text)
    finally:
        tmp_path.unlink(missing_ok=True)


def render_figures(out_dir: Path) -> None:
    plot_script = WLA_ROOT / "reinforcement" / "utils" / "plot_loss_threshold_comparison.py"
    baseline_path = WLA_ROOT / "data" / "default_observations.json"
    python_bin = WLA_ROOT / "venv" / "bin" / "python"
    runner = str(python_bin) if python_bin.exists() else "python3"
    subprocess.run(
        [
            runner,
            str(plot_script),
            "--baseline",
            str(baseline_path),
            "--out-dir",
            str(out_dir),
        ],
        cwd=WLA_ROOT,
        check=True,
    )


def _pretty_json(value: object) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, str):
        return value
    return pprint.pformat(value, width=76, compact=False, sort_dicts=False)


def _wrap_hover_text(
    value: object,
    *,
    width: int = 76,
    max_lines: int = 6,
    monospace: bool = False,
) -> str:
    text = _pretty_json(value)
    wrapped_lines: list[str] = []
    for raw_line in str(text).splitlines() or [""]:
        wrapped = textwrap.wrap(raw_line, width=width, break_long_words=False, break_on_hyphens=False)
        wrapped_lines.extend(wrapped or [""])
    if len(wrapped_lines) > max_lines:
        wrapped_lines = wrapped_lines[:max_lines]
        wrapped_lines[-1] = wrapped_lines[-1] + " ..."
    escaped = "<br>".join(html.escape(line, quote=False) for line in wrapped_lines)
    if monospace:
        return (
            "<span style='font-family: Menlo, Consolas, monospace; "
            "font-size: 12px; line-height: 1.35;'>"
            f"{escaped}</span>"
        )
    return escaped


def _format_signed(value: object) -> str:
    if isinstance(value, (int, float)):
        return f"{float(value):+.3f}"
    return "n/a"


def _format_plain(value: object) -> str:
    if isinstance(value, (int, float)):
        return f"{float(value):.3f}"
    return "n/a"


def _extract_computation_text(payload: dict[str, object]) -> object:
    computation = payload.get("computation")
    if computation is not None:
        return computation
    comp_outputs = payload.get("computation_outputs")
    if isinstance(comp_outputs, dict):
        for key in ("latest", "updated", "original", "replaced"):
            node = comp_outputs.get(key)
            if isinstance(node, dict):
                text = node.get("input")
                if text is not None:
                    return text
    return None


def _extract_sensor_text(payload: dict[str, object]) -> object:
    sensor_data = payload.get("sensor_data")
    if isinstance(sensor_data, list) and len(sensor_data) == 1:
        return sensor_data[0]
    return sensor_data


def _result_fields(payload: dict[str, object]) -> tuple[tuple[str, object], tuple[str, object]]:
    comp_outputs = payload.get("computation_outputs")
    outputs = comp_outputs if isinstance(comp_outputs, dict) else {}
    if payload.get("observation_kind") == "replace":
        left = outputs.get("original") if isinstance(outputs.get("original"), dict) else {}
        right = outputs.get("replaced") if isinstance(outputs.get("replaced"), dict) else {}
        return ("Original result", left.get("output")), ("Replaced result", right.get("output"))
    left = outputs.get("latest") if isinstance(outputs.get("latest"), dict) else {}
    right = outputs.get("updated") if isinstance(outputs.get("updated"), dict) else {}
    return ("Latest result", left.get("output")), ("Updated result", right.get("output"))


def _live_payload_map(observations_dir: Path) -> dict[str, dict[str, object]]:
    records: dict[str, dict[str, object]] = {}
    if not observations_dir.exists():
        return records
    for json_path in sorted(observations_dir.glob("obs_*.json")):
        try:
            payload = json.loads(json_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        loss_eval = payload.get("loss_evaluation")
        if not isinstance(loss_eval, dict):
            continue
        threshold = loss_eval.get("threshold")
        if not isinstance(threshold, (int, float)):
            continue
        observation_kind = payload.get("observation_kind")
        latest_loss = None
        updated_loss = None
        if observation_kind == "replace":
            original_loss = loss_eval.get("original_loss")
            replaced_loss = loss_eval.get("replaced_loss")
            if isinstance(original_loss, (int, float)) and isinstance(replaced_loss, (int, float)):
                latest_loss = float(replaced_loss)
                updated_loss = float(original_loss)
        else:
            latest = loss_eval.get("latest_loss")
            updated = loss_eval.get("updated_loss")
            if isinstance(latest, (int, float)) and isinstance(updated, (int, float)):
                latest_loss = float(latest)
                updated_loss = float(updated)
        observed = payload.get("observation_successful")
        if latest_loss is None or updated_loss is None or not isinstance(observed, bool):
            continue
        sort_key = str(payload.get("created_at") or payload.get("timestamp") or json_path.name)
        records[sort_key] = payload
    return records


def _baseline_hover_html(point: dict[str, object], payload: dict[str, object]) -> str:
    loss_eval = payload.get("loss_evaluation") if isinstance(payload.get("loss_evaluation"), dict) else {}
    result_a, result_b = _result_fields(payload)
    lines = [
        f"<b>Seeded Baseline | Generator {int(point['gen_index']):02d}</b>",
        f"<b>Expected Outcome:</b> {'Success' if point.get('expected_consistent') else 'Failure'}",
        f"<b>Evaluated Outcome:</b> {'Success' if point.get('observed_successful') else 'Failure'}",
        (
            f"<b>Point Coordinates:</b> "
            f"Latest Loss (Incumbent) {_format_plain(point.get('latest_loss'))}, "
            f"Log-Ratio Score {_format_signed(point.get('score'))}"
        ),
        f"<b>Computation:</b><br>{_wrap_hover_text(_extract_computation_text(payload), monospace=True)}",
        f"<b>Context:</b><br>{_wrap_hover_text(payload.get('context'), width=80, max_lines=5)}",
        f"<b>{html.escape(result_a[0], quote=False)}:</b><br>{_wrap_hover_text(result_a[1], monospace=True)}",
        f"<b>{html.escape(result_b[0], quote=False)}:</b><br>{_wrap_hover_text(result_b[1], monospace=True)}",
        f"<b>Sensor result:</b><br>{_wrap_hover_text(_extract_sensor_text(payload))}",
        (
            f"<b>Loss Evaluation (Incumbent -&gt; Candidate):</b> "
            f"{_format_plain(loss_eval.get('latest_loss'))} -&gt; {_format_plain(loss_eval.get('updated_loss'))}"
        ),
        f"<b>Loss Delta:</b> {_format_signed(loss_eval.get('loss_delta'))}",
        f"<b>Score:</b> {_format_signed(point.get('score'))}",
        f"<b>Decision Threshold:</b> {_format_plain(loss_eval.get('threshold'))}",
        f"<b>Score Margin:</b> {_format_signed(loss_eval.get('score_margin'))}",
    ]
    return "<br>".join(lines)


def _live_hover_html(point: dict[str, object], payload: dict[str, object]) -> str:
    loss_eval = payload.get("loss_evaluation") if isinstance(payload.get("loss_evaluation"), dict) else {}
    result_a, result_b = _result_fields(payload)
    action_type = "Replace Observation" if payload.get("observation_kind") == "replace" else "Observe"
    historical_score = loss_eval.get("score")
    score_label = "Score"
    score_value = _format_signed(historical_score)
    plotted_score = point.get("score")
    if isinstance(historical_score, (int, float)) and isinstance(plotted_score, (int, float)):
        if abs(float(historical_score) - float(plotted_score)) > 1e-9:
            score_label = "Historical Score"
    lines = [
        f"<b>{html.escape(action_type, quote=False)}</b>",
        f"<b>Evaluated Outcome:</b> {'Success' if point.get('observed_successful') else 'Failure'}",
        (
            f"<b>Point Coordinates:</b> "
            f"Latest Loss (Incumbent) {_format_plain(point.get('latest_loss'))}, "
            f"Log-Ratio Score {_format_signed(point.get('score'))}"
        ),
        f"<b>Computation:</b><br>{_wrap_hover_text(_extract_computation_text(payload), monospace=True)}",
        f"<b>Context:</b><br>{_wrap_hover_text(payload.get('context'), width=80, max_lines=5)}",
        f"<b>{html.escape(result_a[0], quote=False)}:</b><br>{_wrap_hover_text(result_a[1], monospace=True)}",
        f"<b>{html.escape(result_b[0], quote=False)}:</b><br>{_wrap_hover_text(result_b[1], monospace=True)}",
        f"<b>Sensor result:</b><br>{_wrap_hover_text(_extract_sensor_text(payload))}",
        (
            f"<b>Loss Evaluation (Incumbent -&gt; Candidate):</b> "
            f"{_format_plain(point.get('latest_loss'))} -&gt; {_format_plain(point.get('updated_loss'))}"
        ),
        f"<b>Loss Delta:</b> {_format_signed(loss_eval.get('loss_delta'))}",
        f"<b>{score_label}:</b> {score_value}",
    ]
    if isinstance(historical_score, (int, float)) and isinstance(plotted_score, (int, float)):
        if abs(float(historical_score) - float(plotted_score)) > 1e-9:
            lines.append(f"<b>Plotted Pooled Score:</b> {_format_signed(plotted_score)}")
    lines.extend(
        [
            f"<b>Decision Threshold:</b> {_format_plain(point.get('threshold'))}",
            f"<b>Score Margin:</b> {_format_signed(loss_eval.get('score_margin'))}",
        ]
    )
    return "<br>".join(lines)


def render_interactive_figure(
    *,
    plot_payload: dict[str, object],
    baseline_rows: list[dict[str, object]],
    observations_dir: Path,
    out_path: Path,
) -> None:
    live_payloads = _live_payload_map(observations_dir)
    baseline_points = plot_payload.get("baseline_points") if isinstance(plot_payload.get("baseline_points"), list) else []
    live_points = plot_payload.get("live_points") if isinstance(plot_payload.get("live_points"), list) else []
    baseline_threshold = float(plot_payload.get("baseline_threshold", 0.0))

    fig = make_subplots(
        rows=2,
        cols=1,
        row_heights=[0.71, 0.29],
        vertical_spacing=0.19,
    )

    def add_scatter_trace(
        *,
        points: list[dict[str, object]],
        symbol: str,
        color: str,
        size: int,
        line_width: float,
        hover_html: list[str],
    ) -> None:
        if not points:
            return
        fig.add_trace(
            go.Scatter(
                x=[float(point["latest_loss"]) for point in points],
                y=[float(point["score"]) for point in points],
                mode="markers",
                marker={
                    "symbol": symbol,
                    "size": size,
                    "color": color,
                    "line": {"color": "#0f172a", "width": line_width},
                },
                customdata=hover_html,
                hovertemplate="%{customdata}<extra></extra>",
                showlegend=False,
            ),
            row=1,
            col=1,
        )

    baseline_expected_success_eval_success: list[dict[str, object]] = []
    baseline_expected_success_eval_failure: list[dict[str, object]] = []
    baseline_expected_failure_eval_success: list[dict[str, object]] = []
    baseline_expected_failure_eval_failure: list[dict[str, object]] = []
    live_success: list[dict[str, object]] = []
    live_failure: list[dict[str, object]] = []

    hover_groups: dict[str, list[str]] = {
        "b_ss": [],
        "b_sf": [],
        "b_fs": [],
        "b_ff": [],
        "l_s": [],
        "l_f": [],
    }

    for point in baseline_points:
        if not isinstance(point, dict):
            continue
        baseline_index = int(point["baseline_index"])
        payload = baseline_rows[baseline_index]
        hover_html = _baseline_hover_html(point, payload)
        expected_success = bool(point.get("expected_consistent"))
        observed_success = bool(point.get("observed_successful"))
        if expected_success and observed_success:
            baseline_expected_success_eval_success.append(point)
            hover_groups["b_ss"].append(hover_html)
        elif expected_success and not observed_success:
            baseline_expected_success_eval_failure.append(point)
            hover_groups["b_sf"].append(hover_html)
        elif not expected_success and observed_success:
            baseline_expected_failure_eval_success.append(point)
            hover_groups["b_fs"].append(hover_html)
        else:
            baseline_expected_failure_eval_failure.append(point)
            hover_groups["b_ff"].append(hover_html)

    for point in live_points:
        if not isinstance(point, dict):
            continue
        payload = live_payloads.get(str(point.get("sort_key")))
        if payload is None:
            continue
        hover_html = _live_hover_html(point, payload)
        if bool(point.get("observed_successful")):
            live_success.append(point)
            hover_groups["l_s"].append(hover_html)
        else:
            live_failure.append(point)
            hover_groups["l_f"].append(hover_html)

    add_scatter_trace(
        points=baseline_expected_success_eval_success,
        symbol="square",
        color="#16a34a",
        size=11,
        line_width=1.0,
        hover_html=hover_groups["b_ss"],
    )
    add_scatter_trace(
        points=baseline_expected_success_eval_failure,
        symbol="square",
        color="#dc2626",
        size=11,
        line_width=1.0,
        hover_html=hover_groups["b_sf"],
    )
    add_scatter_trace(
        points=baseline_expected_failure_eval_success,
        symbol="x",
        color="#16a34a",
        size=11,
        line_width=2.0,
        hover_html=hover_groups["b_fs"],
    )
    add_scatter_trace(
        points=baseline_expected_failure_eval_failure,
        symbol="x",
        color="#dc2626",
        size=11,
        line_width=2.0,
        hover_html=hover_groups["b_ff"],
    )
    add_scatter_trace(
        points=live_success,
        symbol="circle",
        color="#16a34a",
        size=9,
        line_width=1.0,
        hover_html=hover_groups["l_s"],
    )
    add_scatter_trace(
        points=live_failure,
        symbol="circle",
        color="#dc2626",
        size=9,
        line_width=1.0,
        hover_html=hover_groups["l_f"],
    )

    history_x = [0] + list(range(1, len(live_points) + 1))
    history_y = [baseline_threshold] + [float(point["threshold"]) for point in live_points if isinstance(point, dict)]
    fig.add_trace(
        go.Scatter(
            x=history_x,
            y=history_y,
            mode="lines",
            line={"color": "#334155", "width": 2.4},
            hoverinfo="skip",
            showlegend=False,
        ),
        row=2,
        col=1,
    )
    fig.add_trace(
        go.Scatter(
            x=[0],
            y=[baseline_threshold],
            mode="markers",
            marker={
                "symbol": "square",
                "size": 10,
                "color": "#0f172a",
                "line": {"color": "#0f172a", "width": 1.0},
            },
            hovertemplate=(
                "<b>seeded_baseline</b><br>"
                "<b>Threshold at index 0:</b> %{y:.3f}<br>"
                "<b>Source:</b> canonical 36-example baseline"
                "<extra></extra>"
            ),
            showlegend=False,
        ),
        row=2,
        col=1,
    )
    live_threshold_hover = []
    live_threshold_success_x = []
    live_threshold_success_y = []
    live_threshold_failure_x = []
    live_threshold_failure_y = []
    live_threshold_success_hover = []
    live_threshold_failure_hover = []
    for idx, point in enumerate(live_points, start=1):
        if not isinstance(point, dict):
            continue
        payload = live_payloads.get(str(point.get("sort_key")))
        if payload is None:
            continue
        hover_html = (
            f"<b>Evaluation index:</b> {idx}<br>"
            f"{_live_hover_html(point, payload)}"
        )
        if bool(point.get("observed_successful")):
            live_threshold_success_x.append(idx)
            live_threshold_success_y.append(float(point["threshold"]))
            live_threshold_success_hover.append(hover_html)
        else:
            live_threshold_failure_x.append(idx)
            live_threshold_failure_y.append(float(point["threshold"]))
            live_threshold_failure_hover.append(hover_html)
    fig.add_trace(
        go.Scatter(
            x=live_threshold_success_x,
            y=live_threshold_success_y,
            mode="markers",
            marker={
                "symbol": "circle",
                "size": 8,
                "color": "#16a34a",
                "line": {"color": "#0f172a", "width": 1.0},
            },
            customdata=live_threshold_success_hover,
            hovertemplate="%{customdata}<extra></extra>",
            showlegend=False,
        ),
        row=2,
        col=1,
    )
    fig.add_trace(
        go.Scatter(
            x=live_threshold_failure_x,
            y=live_threshold_failure_y,
            mode="markers",
            marker={
                "symbol": "circle",
                "size": 8,
                "color": "#dc2626",
                "line": {"color": "#0f172a", "width": 1.0},
            },
            customdata=live_threshold_failure_hover,
            hovertemplate="%{customdata}<extra></extra>",
            showlegend=False,
        ),
        row=2,
        col=1,
    )

    fig.update_layout(
        height=1020,
        paper_bgcolor="white",
        plot_bgcolor="white",
        margin={"l": 80, "r": 40, "t": 96, "b": 70},
        title={
            "text": "Pooled Jenks Decision Space: Baseline + Live Observations",
            "x": 0.5,
            "xanchor": "center",
            "y": 0.98,
            "yanchor": "top",
            "font": {"size": 24, "color": "#0f172a"},
        },
        font={"family": "Source Sans 3, Segoe UI, sans-serif", "size": 16, "color": "#334155"},
        showlegend=False,
        hovermode="closest",
        hoverdistance=2,
        spikedistance=-1,
        hoverlabel={
            "align": "left",
            "bgcolor": "rgba(255, 255, 255, 0.92)",
            "font": {"size": 13, "color": "#1f2937"},
        },
        annotations=[
            {
                "xref": "paper",
                "yref": "paper",
                "x": 1.015,
                "y": 0.62,
                "xanchor": "right",
                "yanchor": "top",
                "showarrow": False,
                "align": "left",
                "bgcolor": "rgba(255, 255, 255, 0.94)",
                "bordercolor": "#d8dee9",
                "borderwidth": 1,
                "borderpad": 10,
                "font": {"size": 15, "color": "#334155"},
                "text": (
                    "<span style='color:#16a34a; font-size:20px;'>●</span> Green = Evaluated Success<br>"
                    "<span style='color:#dc2626; font-size:20px;'>●</span> Red = Evaluated Failure<br>"
                    "<span style='color:#334155; font-size:20px;'>□</span> Square = Baseline Expected Success<br>"
                    "<span style='color:#334155; font-size:20px;'>✕</span> X = Baseline Expected Failure<br>"
                    "<span style='color:#334155; font-size:20px;'>○</span> Circle = Live Observation"
                ),
            },
            {
                "xref": "paper",
                "yref": "paper",
                "x": 0.5,
                "y": 0.285,
                "showarrow": False,
                "align": "center",
                "font": {"size": 18, "color": "#0f172a"},
                "text": "<b>Threshold Used at Evaluation Time</b>",
            },
            {
                "xref": "paper",
                "yref": "paper",
                "x": 0.5,
                "y": 0.257,
                "showarrow": False,
                "align": "center",
                "font": {"size": 13, "color": "#475569"},
                "text": "Index 0 = seeded baseline; later points are chronological live evaluations.",
            },
        ],
    )
    fig.update_xaxes(
        title_text="Latest Loss (Incumbent)",
        title_standoff=18,
        showgrid=True,
        gridcolor="#e2e8f0",
        zeroline=False,
        linecolor="#94a3b8",
        row=1,
        col=1,
    )
    fig.update_yaxes(
        title_text="Log-Ratio Score",
        title_standoff=16,
        showgrid=True,
        gridcolor="#e2e8f0",
        zeroline=False,
        linecolor="#94a3b8",
        row=1,
        col=1,
    )
    fig.update_xaxes(
        title_text="Evaluation Index",
        title_standoff=18,
        showgrid=True,
        gridcolor="#e2e8f0",
        zeroline=False,
        linecolor="#94a3b8",
        row=2,
        col=1,
    )
    fig.update_yaxes(
        title_text="Threshold",
        title_standoff=16,
        showgrid=True,
        gridcolor="#e2e8f0",
        zeroline=False,
        linecolor="#94a3b8",
        row=2,
        col=1,
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.write_html(
        out_path,
        include_plotlyjs=True,
        full_html=True,
        config={"displaylogo": False, "responsive": True},
    )


def build_artifact() -> None:
    baseline_path = WLA_ROOT / "data" / "default_observations.json"
    rows = json.loads(baseline_path.read_text(encoding="utf-8"))
    observations_dir = WLA_ROOT / "data" / "observations"

    asset_dir = ASSET_ROOT / SLUG
    if asset_dir.exists():
        shutil.rmtree(asset_dir)
    data_dir = asset_dir / "data"
    figures_dir = asset_dir / "figures"
    data_dir.mkdir(parents=True, exist_ok=True)
    figures_dir.mkdir(parents=True, exist_ok=True)
    stale_dumbbell = figures_dir / "loss_dumbbell_outcomes.png"
    stale_dumbbell.unlink(missing_ok=True)

    copy_file(baseline_path, data_dir / "default_observations.json")
    write_csv(rows, data_dir / "observation_loss_table.csv")
    summary_stats = build_summary_stats(rows)

    with tempfile.TemporaryDirectory() as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        render_figures(tmp_dir)
        copy_file(tmp_dir / "decision_space_legacy_vs_jenks.png", figures_dir / "jenks_decision_space.png")
        plot_payload = json.loads((tmp_dir / "jenks_decision_space_data.json").read_text(encoding="utf-8"))
        render_interactive_figure(
            plot_payload=plot_payload,
            baseline_rows=rows,
            observations_dir=observations_dir,
            out_path=figures_dir / "jenks_decision_space_interactive.html",
        )

    write_text_if_changed(asset_dir / "README.md", build_readme(summary_stats) + "\n")

    package_manifest = {
        "package_slug": SLUG,
        "title": TITLE,
        "summary": SUMMARY,
        "overview": {
            key: value for key, value in summary_stats.items() if key != "source_file"
        },
        "file_guide": {
            "data/default_observations.json": "Canonical 36-example WLA observation-loss baseline.",
            "data/observation_loss_table.csv": "Flattened per-example loss table for browser or spreadsheet inspection.",
            "figures/jenks_decision_space.png": "Static decision-space figure combining the seeded baseline, live observations, and threshold trajectory over evaluation order.",
            "figures/jenks_decision_space_interactive.html": "Interactive Plotly companion with hover summaries for each baseline and live observation point.",
        },
        "metric_definitions": {
            "latest_loss": "Loss on the tutor or sensor target using the incumbent latest-version computation result in the observation context.",
            "updated_loss": "Loss on that same target and context using the updated candidate-version computation result.",
            "loss_delta": "Latest Loss - Updated Loss, so positive values mean the candidate version improved the match.",
        },
        "files": {
            "README.md": "Plain-language overview of the artifact contents and the canonical baseline.",
            "data/default_observations.json": "Canonical 36-example WLA observation-loss baseline.",
            "data/observation_loss_table.csv": "Flattened per-example loss table for browser or spreadsheet inspection.",
            "figures/jenks_decision_space.png": "Static decision-space figure combining the seeded baseline, live observations, and threshold trajectory over evaluation order.",
            "figures/jenks_decision_space_interactive.html": "Interactive Plotly companion with hover summaries for each baseline and live observation point.",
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
