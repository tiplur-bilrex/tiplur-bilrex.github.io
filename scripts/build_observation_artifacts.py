#!/usr/bin/env python3
"""Build curated site artifact packages for selected rewarded observations."""

from __future__ import annotations

import difflib
import gzip
from html import escape
import json
import shutil
import sys
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path


SITE_ROOT = Path(__file__).resolve().parent.parent
EWM_ROOT = SITE_ROOT.parent
WLA_ROOT = EWM_ROOT / "python" / "WLA"
VIDEO_ROOT = EWM_ROOT / "video"
ASSET_ROOT = SITE_ROOT / "assets" / "demonstrations"
GENERATED_INCLUDE_ROOT = SITE_ROOT / "includes" / "generated"
ITERATIVE_RUNTIME_CACHE_ROOT = (
    WLA_ROOT / "data" / "cache" / "observation_reward_maps" / "iterative_runtime"
)

if str(WLA_ROOT) not in sys.path:
    sys.path.insert(0, str(WLA_ROOT))

from reinforcement.rewards.node_boundary_recipients import (
    compute_recursive_payout_for_dependency_graph,
)


@dataclass(frozen=True)
class ArtifactSpec:
    observation_id: str
    sequence_index: int
    slug: str
    title: str
    short_label: str
    card_caption: str
    summary: str
    observed_change: str
    knowledge_change_summary: str
    latest_version_id: str
    promoted_version_id: str


SPECS = (
    ArtifactSpec(
        observation_id="obs_03-02_16-41-35-001008",
        sequence_index=1,
        slug="rewarded_observation_01_unit_conversion_bootstrap",
        title="Rewarded Observation 1: Unit Conversion",
        short_label="Observation 1",
        card_caption=(
            '$g(i)$ = "A desk length is 2.37 meters and a parcel mass is 845 grams. Convert the '
            'length to centimeters, convert the mass to kilograms, and convert 237 centimeters '
            'back to meters. Reply with the three numeric results."<br>$x_i$ = "The answers are: '
            '237 cm, 0.845 kg, and 2.37 m."'
        ),
        summary=(
            "A tutor prompt about metric length and mass conversions promotes the first working "
            "measurement scaffold, including `Value`, `Distance`, and core unit conversion factors."
        ),
        observed_change=(
            "The latest version fails because `Value` is undefined. The promoted version returns "
            "`237.0`, `0.845`, and `2.37` for the three requested conversions."
        ),
        knowledge_change_summary=(
            "This update adds the initial measurement scaffold: core unit and value types, "
            "meter-centimeter and gram-kilogram conversion factors, and a small validation probe."
        ),
        latest_version_id="02-27T08-43-03-067303",
        promoted_version_id="03-02T15-25-10-840374",
    ),
    ArtifactSpec(
        observation_id="obs_03-13_16-14-47-434004",
        sequence_index=16,
        slug="rewarded_observation_16_cylinder_volume",
        title="Rewarded Observation 16: Cylinder Volume",
        short_label="Observation 16",
        card_caption=(
            '$g(i)$ = "A cylinder has a radius of 0.05 meters and a height of 0.20 meters. What is '
            'its volume in cubic meters, rounded to 6 decimal places? Reply exactly: The volume '
            'is <value> cubic meters."<br>$x_i$ = "The volume is 0.001571 cubic meters."'
        ),
        summary=(
            "A tutor prompt about the volume of a cylinder in cubic meters promotes a version that "
            "adds `cylinder_volume_m3`."
        ),
        observed_change=(
            "The latest version fails because `cylinder_volume_m3` is undefined. The promoted "
            "version returns `0.001571` cubic meters."
        ),
        knowledge_change_summary=(
            "This update adds `import math` and defines `cylinder_volume_m3` with non-negative "
            "radius and height checks."
        ),
        latest_version_id="03-13T15-48-25-648687",
        promoted_version_id="03-13T16-01-10-289415",
    ),
    ArtifactSpec(
        observation_id="obs_03-19_16-21-03-807063",
        sequence_index=32,
        slug="rewarded_observation_32_solar_shadow_estimate",
        title="Rewarded Observation 32: Solar Shadow Estimate",
        short_label="Observation 32",
        card_caption=(
            '$g(i)$ = "In Kingston, Ontario, about four and a half hours after local solar noon on '
            'day 77 of a non-leap year, about how long is the shadow of a vertically standing '
            'BIC Crystal pen on level ground? Reply briefly in cm."<br>$x_i$ = "About 56 cm."'
        ),
        summary=(
            "A tutor prompt about a pen shadow in Kingston promotes a version that adds "
            "`vertical_shadow_length` and a `bic_crystal_pen` object with physical dimensions."
        ),
        observed_change=(
            "The latest version fails because `vertical_shadow_length` is undefined. The promoted "
            "version computes a shadow length of about `55.47 cm`, matching the brief tutor reply."
        ),
        knowledge_change_summary=(
            "This update adds `vertical_shadow_length` and a `bic_crystal_pen` object with the "
            "radius and height used by the new shadow-length computation."
        ),
        latest_version_id="03-19T15-06-15-227478",
        promoted_version_id="03-19T15-50-07-090361",
    ),
)


def write_text_if_changed(path: Path, text: str) -> None:
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def write_json(path: Path, payload: object) -> None:
    write_text_if_changed(path, json.dumps(payload, indent=2) + "\n")


def classify_diff_line(line: str) -> str:
    if line.startswith("--- ") or line.startswith("+++ "):
        return "file"
    if line.startswith("@@"):
        return "hunk"
    if line.startswith("+"):
        return "add"
    if line.startswith("-"):
        return "del"
    return "plain"


def render_diff_include(spec: ArtifactSpec, diff_text: str) -> str:
    rendered_lines: list[str] = []
    for raw_line in diff_text.splitlines():
        escaped_line = escape(raw_line)
        if not escaped_line:
            escaped_line = " "
        line_class = classify_diff_line(raw_line)
        class_attr = "knowledge-diff-line"
        if line_class != "plain":
            class_attr += f" {line_class}"
        rendered_lines.append(f'<span class="{class_attr}">{escaped_line}</span>')

    rendered_diff = "\n".join(rendered_lines)
    return (
        "## Knowledge Change Diff\n\n"
        f"{spec.knowledge_change_summary}\n\n"
        '<details class="knowledge-diff-details" open>\n'
        "<summary>Show unified diff</summary>\n\n"
        f'<pre class="knowledge-diff"><code>{rendered_diff}</code></pre>\n\n'
        "</details>\n"
    )


def write_generated_diff_include(spec: ArtifactSpec, diff_text: str) -> None:
    include_path = GENERATED_INCLUDE_ROOT / f"{spec.slug}_knowledge_change_diff.qmd"
    write_text_if_changed(include_path, render_diff_include(spec, diff_text))


def iterative_payout_trace_stats(iterative_payout_trace: dict[str, object]) -> tuple[int, int]:
    payout_flow = iterative_payout_trace.get("payout_flow") or {}
    calls = payout_flow.get("calls") or {}
    steps = calls.get("steps") or []
    terminal_llm_output_weights = iterative_payout_trace.get("terminal_llm_output_weights") or {}
    terminal_defs = terminal_llm_output_weights.get("defs") or []
    return len(steps), len(terminal_defs)


def iterative_payout_trace_description(iterative_payout_trace: dict[str, object]) -> str:
    step_count, terminal_def_count = iterative_payout_trace_stats(iterative_payout_trace)
    return (
        "Gzip-compressed original recursive payout trace for this observation, including per-root "
        "payout steps, interface transfers, absorbing-group payouts, and terminal llm_output "
        "weights. "
        f"This observation has {step_count} payout steps and {terminal_def_count} terminal absorbing definitions."
    )


def file_description(
    name: str,
    spec: ArtifactSpec,
    iterative_payout_trace: dict[str, object] | None = None,
) -> str:
    if name == f"{spec.observation_id}.json":
        return "Full observation record including prompt context, latest vs updated outputs, reward state, and loss evaluation."
    if name == "ancestry_graph.json":
        return "Archived ancestry graph for this observation, including node-level reward attribution and lineage."
    if name == "iterative_payout_trace.json.gz":
        if iterative_payout_trace is None:
            raise KeyError("iterative_payout_trace description requires payout trace data")
        return iterative_payout_trace_description(iterative_payout_trace)
    if name == "reward_root_slice.svg":
        return "Legacy rewarded-root slice SVG for this observation."
    if name == f"kf_{spec.latest_version_id}.py":
        return "Latest knowledge version immediately before this observation."
    if name == f"kf_{spec.promoted_version_id}.py":
        return "Promoted knowledge version produced by this observation."
    if name == "change.diff":
        return "Unified diff between the latest pre-observation version and the promoted version."
    if name == "versions.json":
        return "Full knowledge version ledger."
    if name == "package_manifest.json":
        return "Package metadata for this curated artifact bundle."
    raise KeyError(f"Unhandled file description for {name}")


def copy_file(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and src.read_bytes() == dest.read_bytes():
        return
    shutil.copy2(src, dest)


def remove_if_exists(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def write_gzip_json(path: Path, payload: object) -> None:
    encoded = (json.dumps(payload, indent=2) + "\n").encode("utf-8")
    compressed = gzip.compress(encoded, compresslevel=9)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_bytes() == compressed:
        return
    path.write_bytes(compressed)


def ancestry_graph_to_dependency_graph(ancestry_graph: dict[str, object]) -> dict[str, object]:
    nodes = ancestry_graph.get("nodes") or {}
    edges = ancestry_graph.get("edges") or []

    parents_by_child: dict[str, list[str]] = {}
    if isinstance(edges, list):
        for edge in edges:
            if not isinstance(edge, dict):
                continue
            parent_id = edge.get("from")
            child_id = edge.get("to")
            if not isinstance(parent_id, str) or not parent_id:
                continue
            if not isinstance(child_id, str) or not child_id:
                continue
            parents = parents_by_child.setdefault(child_id, [])
            if parent_id not in parents:
                parents.append(parent_id)

    definitions: dict[str, dict[str, object]] = {}
    if isinstance(nodes, dict):
        for def_id, node in nodes.items():
            if not isinstance(def_id, str):
                continue
            node_data = node if isinstance(node, dict) else {}
            node_type = str(node_data.get("type") or "")
            definitions[def_id] = {
                "parent_op": None,
                "parent_op_inputs": list(parents_by_child.get(def_id, [])),
                "metadata": {"type": node_type},
            }

    return {"definitions": definitions}


def load_cached_iterative_payout_trace(observation_id: str) -> dict[str, object] | None:
    cache_dir = ITERATIVE_RUNTIME_CACHE_ROOT / observation_id
    if not cache_dir.exists():
        return None

    for cache_path in sorted(cache_dir.glob("*.json")):
        try:
            payload = json.loads(cache_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        if not isinstance(payload, dict):
            continue
        metadata = payload.get("cache_metadata") or {}
        if metadata.get("observation_id") != observation_id:
            continue
        payout_result = payload.get("payout_result")
        if isinstance(payout_result, dict) and payout_result:
            return payout_result
    return None


def iterative_payout_trace_for_observation(
    observation_id: str,
    ancestry_graph: dict[str, object],
) -> dict[str, object]:
    cached_payout_trace = load_cached_iterative_payout_trace(observation_id)
    if cached_payout_trace is not None:
        return cached_payout_trace

    metadata = ancestry_graph.get("metadata") or {}
    start_def_id = metadata.get("start_def_id")
    if not isinstance(start_def_id, str) or not start_def_id:
        raise RuntimeError("ancestry_graph metadata.start_def_id is required to reconstruct payout trace")

    dependency_graph = ancestry_graph_to_dependency_graph(ancestry_graph)
    payout_result = compute_recursive_payout_for_dependency_graph(
        dependency_graph,
        root_id=start_def_id,
        total_reward=1.0,
    )
    return payout_result


def public_iterative_payout_trace(iterative_payout_trace: dict[str, object]) -> dict[str, object]:
    public_trace = dict(iterative_payout_trace)
    debug = public_trace.pop("debug", None)
    if isinstance(debug, dict):
        dropped = debug.get("dropped")
        if isinstance(dropped, list) and dropped:
            public_trace["dropped_reward_events"] = dropped
    return public_trace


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


def build_spec(spec: ArtifactSpec, versions: dict[str, object]) -> None:
    observations_dir = WLA_ROOT / "data" / "observations"
    knowledge_dir = WLA_ROOT / "data" / "knowledge_files"
    standard_reward_dir = VIDEO_ROOT / "exposition" / "real_data" / "observation_reward_heatmap" / "standard"

    observation_json_path = observations_dir / f"{spec.observation_id}.json"
    ancestry_graph_path = observations_dir / spec.observation_id / "ancestry_graph.json"
    latest_knowledge_path = knowledge_dir / f"kf_{spec.latest_version_id}.py"
    promoted_knowledge_path = knowledge_dir / f"kf_{spec.promoted_version_id}.py"
    versions_path = knowledge_dir / "versions.json"

    asset_dir = ASSET_ROOT / spec.slug
    observation_asset_dir = asset_dir / "observation_and_reward"
    knowledge_asset_dir = asset_dir / "knowledge_files"

    observation_asset_dir.mkdir(parents=True, exist_ok=True)
    knowledge_asset_dir.mkdir(parents=True, exist_ok=True)

    observation_data = json.loads(observation_json_path.read_text(encoding="utf-8"))
    ancestry_graph_data = json.loads(ancestry_graph_path.read_text(encoding="utf-8"))
    iterative_payout_trace = iterative_payout_trace_for_observation(spec.observation_id, ancestry_graph_data)
    public_payout_trace = public_iterative_payout_trace(iterative_payout_trace)
    remove_if_exists(observation_asset_dir / "reward_map_manifest.json")
    remove_if_exists(observation_asset_dir / "iterative_payout_trace.json")
    remove_if_exists(observation_asset_dir / "reward_distribution_summary.json")
    remove_if_exists(observation_asset_dir / "reward_map.svg")
    remove_if_exists(observation_asset_dir / "reward_map_heatmap.svg")
    copy_file(observation_json_path, observation_asset_dir / observation_json_path.name)
    copy_file(ancestry_graph_path, observation_asset_dir / "ancestry_graph.json")
    write_gzip_json(observation_asset_dir / "iterative_payout_trace.json.gz", public_payout_trace)

    latest_text = latest_knowledge_path.read_text(encoding="utf-8").splitlines(keepends=True)
    promoted_text = promoted_knowledge_path.read_text(encoding="utf-8").splitlines(keepends=True)
    diff_text = "".join(
        difflib.unified_diff(
            latest_text,
            promoted_text,
            fromfile=latest_knowledge_path.name,
            tofile=promoted_knowledge_path.name,
        )
    )

    copy_file(latest_knowledge_path, knowledge_asset_dir / latest_knowledge_path.name)
    copy_file(promoted_knowledge_path, knowledge_asset_dir / promoted_knowledge_path.name)
    (knowledge_asset_dir / "change.diff").write_text(diff_text, encoding="utf-8")
    copy_file(versions_path, knowledge_asset_dir / "versions.json")
    write_generated_diff_include(spec, diff_text)

    package_manifest = {
        "package_slug": spec.slug,
        "title": spec.title,
        "observation_id": spec.observation_id,
        "rewarded_observation_sequence_index": spec.sequence_index,
        "rewarded_observation_count": 32,
        "summary": spec.summary,
        "observed_change": spec.observed_change,
        "knowledge_change_summary": spec.knowledge_change_summary,
        "context": observation_data["context"],
        "latest_version_id": spec.latest_version_id,
        "promoted_version_id": spec.promoted_version_id,
        "latest_output": observation_data["computation_outputs"]["latest"]["output"],
        "updated_output": observation_data["computation_outputs"]["updated"]["output"],
        "sensor_data": observation_data["sensor_data"],
        "reward_metrics": {
            "rewarded_definitions": observation_data["reward"]["distribution_summary"]["definition_reward_stats"]["count"],
            "direct_rewarded_tokens": observation_data["reward"]["direct_rewarded_tokens"],
            "distributed_total": observation_data["reward"]["distributed_total"],
        },
        "knowledge_versions": {
            "latest_before": versions[spec.latest_version_id],
            "promoted_after": versions[spec.promoted_version_id],
        },
        "files": {
            "observation_and_reward": {
                path.name: file_description(path.name, spec, public_payout_trace)
                for path in sorted(observation_asset_dir.iterdir())
            },
            "knowledge_files": {
                path.name: file_description(path.name, spec)
                for path in sorted(knowledge_asset_dir.iterdir())
            },
        },
    }
    write_json(asset_dir / "package_manifest.json", package_manifest)

    zip_path = ASSET_ROOT / f"{spec.slug}.zip"
    write_zip_if_changed(zip_path, asset_dir)


def main() -> int:
    versions_path = WLA_ROOT / "data" / "knowledge_files" / "versions.json"
    versions = json.loads(versions_path.read_text(encoding="utf-8"))
    ASSET_ROOT.mkdir(parents=True, exist_ok=True)
    for spec in SPECS:
        build_spec(spec, versions)
        print(f"built artifact package: {spec.slug}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
