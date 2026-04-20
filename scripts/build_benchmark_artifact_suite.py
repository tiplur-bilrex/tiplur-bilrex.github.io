#!/usr/bin/env python3
"""Build the scripted dependency-tracking benchmark artifact suite for the site."""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import tempfile
import zipfile
from pathlib import Path


SITE_ROOT = Path(__file__).resolve().parent.parent
EWM_ROOT = SITE_ROOT.parent
WLA_ROOT = EWM_ROOT / "python" / "WLA"
ASSET_ROOT = SITE_ROOT / "assets" / "demonstrations"
INCLUDE_ROOT = SITE_ROOT / "includes"
BENCHMARK_ROOT = WLA_ROOT / "tests" / "conv_benchmarks"
SCRIPT_SOURCE = WLA_ROOT / "tests" / "test_data" / "api_responses.py"

SUITE_SLUG = "scripted_dependency_tracking_benchmark_examples"
SUITE_TITLE = "Benchmarks"
SUITE_SUMMARY = (
    "Current paired and single benchmark examples with scripted conversations, "
    "dependency-graph snapshots, rendered graph visualizations, and the text-state "
    "ledgers used to reconstruct conversation, theory, and memory files."
)

BENCHMARK_NOTES = {
    "pair_01_02": (
        "Two-conversation knowledge-version example showing inserted-node dependencies, "
        "then a follow-up version where static knowledge dependencies persist but prior "
        "dynamic state does not."
    ),
    "pair_03_04": (
        "Tutor-guided learning example that stores topics in memory, writes a new "
        "function to knowledge, and then reuses that memory and knowledge state in a "
        "follow-up observation."
    ),
    "pair_05_06": (
        "Memory-editing example that builds and revises storage helpers, then separately "
        "exercises observation, version listing, and promotion behavior across knowledge versions."
    ),
    "conv_07": (
        "Knowledge proxy-computation example covering dynamic code that calls the "
        "conversation API directly for context clearing, appended notes, and multiple "
        "API calls inside one computed expression."
    ),
    "conv_08": (
        "Precise dynamic-dependency example combining imported symbols, inserted helper "
        "functions, and redefined dynamic values in date computations."
    ),
    "conv_09": (
        "Dynamic-state reload example showing that module edits reset transient computed "
        "values until those values are established again."
    ),
    "conv_10": (
        "Find-operations example covering function, class, method, index-path, and "
        "XPath-style node queries over a small knowledge module."
    ),
    "conv_11": (
        "CST-editing example covering inserts, replacements, reordering, nested class "
        "edits, and one intentionally invalid insertion target."
    ),
    "conv_12": (
        "Knowledge proxy-computation example where dynamically executed code calls the "
        "tutor API directly to request user data and branch on validated responses."
    ),
    "conv_13": (
        "CST edge-case example covering renames, scalar replacements, node deletion, "
        "failed multi-node targeting, and whole-class replacement."
    ),
    "conv_14": (
        "Version-close example showing that closing a knowledge version clears its "
        "dynamic state while leaving static file content readable."
    ),
    "conv_15": (
        "List-manipulation example that tracks dependencies through append calls, slicing, "
        "and conditional reads over a dynamically populated list."
    ),
    "conv_16": (
        "Knowledge proxy-computation example tracing API-derived values through lists, "
        "dicts, nested structures, helper functions, attribute access, and subscripting."
    ),
    "conv_17": (
        "Memory CST and proxy-computation example covering insert, find, replace, and "
        "compute operations over memory-resident helpers that can participate in direct API calls."
    ),
    "conv_18": (
        "Control-flow example showing dependencies propagating through if/else branches, "
        "loops, branch switching, and API-backed loop bounds."
    ),
    "conv_19": (
        "Initialization example that incrementally assembles a module and checks that "
        "reads and method calls depend only on the inserted definitions they actually use."
    ),
    "conv_21": (
        "Loop-tracking example covering tutor-driven loop counts, API-backed while "
        "conditions, nested loops, break/continue behavior, and comprehension filters."
    ),
    "conv_33": (
        "Read/write dependency example contrasting blind overwrites, simple reads, "
        "read-modify-write chains, and function-mediated global access."
    ),
    "conv_34": (
        "Minimal observe-branch example showing branch observation promotion and "
        "verification against the latest mainline version."
    ),
    "conv_35": (
        "Typical replace-observation flow where an updated version breaks replication, "
        "a replacement computation is supplied, and a follow-up observation can promote again."
    ),
    "conv_36": (
        "Branch-and-merge example that seeds a main observation, promotes branch-only "
        "work in a buffer, and then merges once the branch surpasses the main chain."
    ),
    "conv_37": (
        "Buffer-namespace edge case showing that observe-branch can seed a buffer on a "
        "replication-broken update while replace-observation on that buffer is rejected."
    ),
}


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


def load_all_conversations() -> list[tuple[list[str], list[str] | str | None]]:
    spec = importlib.util.spec_from_file_location("api_responses", SCRIPT_SOURCE)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to import scripted responses from {SCRIPT_SOURCE}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.ALL_CONVERSATIONS


def parse_api_call(raw_call: str) -> dict[str, object]:
    prefix = "<<<API_CALL>>>"
    suffix = "<<<END_API_CALL>>>"
    if not raw_call.startswith(prefix) or not raw_call.endswith(suffix):
        raise ValueError("Unexpected API call wrapper format")
    return json.loads(raw_call[len(prefix):-len(suffix)])


def consumes_tutor_response(api_call: dict[str, object]) -> bool:
    api_name = api_call.get("api")
    action = api_call.get("action")
    if api_name == "tutor" and action == "send":
        return True
    if api_name == "observe" and action in {"observe", "observe_branch"}:
        return True
    return False


def build_scripted_conversation(conv_num: int, all_conversations: list[tuple[list[object], list[str] | str | None]]) -> dict[str, object]:
    api_responses, tutor_responses = all_conversations[conv_num - 1]
    if tutor_responses is None:
        tutor_queue: list[str] = []
    elif isinstance(tutor_responses, list):
        tutor_queue = list(tutor_responses)
    else:
        tutor_queue = [tutor_responses]

    turns: list[dict[str, object]] = []
    tutor_index = 0
    turn_index = 1

    for llm_index, scripted_step in enumerate(api_responses, start=1):
        if isinstance(scripted_step, str):
            api_call = parse_api_call(scripted_step)
            turns.append(
                {
                    "turn_index": turn_index,
                    "actor": "assistant",
                    "kind": "api_call",
                    "script_index": llm_index,
                    "raw": scripted_step,
                    "api_call": api_call,
                }
            )
            turn_index += 1
        else:
            api_call = None
            turns.append(
                {
                    "turn_index": turn_index,
                    "actor": "script",
                    "kind": "control",
                    "script_index": llm_index,
                    "control": scripted_step,
                }
            )
            turn_index += 1

        if api_call and consumes_tutor_response(api_call) and tutor_index < len(tutor_queue):
            turns.append(
                {
                    "turn_index": turn_index,
                    "actor": "tutor",
                    "kind": "canned_response",
                    "script_index": tutor_index + 1,
                    "trigger": {
                        "api": api_call["api"],
                        "action": api_call["action"],
                    },
                    "text": tutor_queue[tutor_index],
                }
            )
            tutor_index += 1
            turn_index += 1

    remaining_tutor_responses = tutor_queue[tutor_index:]
    return {
        "conversation_number": conv_num,
        "source_reference": f"ALL_CONVERSATIONS[{conv_num - 1}]",
        "llm_api_response_count": len(api_responses),
        "canned_tutor_response_count": len(tutor_queue),
        "turn_count": len(turns),
        "turns": turns,
        "unmatched_tutor_responses": remaining_tutor_responses,
    }


def classify_piece_table(name: str) -> str:
    if name.startswith("pt_conv_"):
        return "Conversation piece table"
    if name.startswith("pt_kf_"):
        return "Knowledge-file piece table"
    if name.startswith("pt_mem_"):
        return "Memory piece table"
    return "Piece table"


def piece_table_kinds(piece_tables: list[dict[str, str]]) -> list[str]:
    kinds: list[str] = []
    for piece_table in piece_tables:
        name = Path(piece_table["path"]).name
        if name.startswith("pt_conv_") and "conversation" not in kinds:
            kinds.append("conversation")
        elif name.startswith("pt_kf_") and "theory" not in kinds:
            kinds.append("theory")
        elif name.startswith("pt_mem_") and "memory" not in kinds:
            kinds.append("memory")
    return kinds


def format_human_list(items: list[str]) -> str:
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return ", ".join(items[:-1]) + f", and {items[-1]}"


def unique_in_order(items: list[str]) -> list[str]:
    seen: set[str] = set()
    unique_items: list[str] = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        unique_items.append(item)
    return unique_items


def format_conversation_title(conversation_numbers: list[int]) -> str:
    if len(conversation_numbers) == 1:
        return f"Conversation {conversation_numbers[0]}"
    return f"Conversations {format_human_list([str(num) for num in conversation_numbers])}"


def ledger_presence_summary(piece_tables: list[dict[str, str]]) -> str:
    kinds = piece_table_kinds(piece_tables)
    if not kinds:
        return "no text-state ledgers"
    return f"{format_human_list(kinds)} ledgers"


def benchmark_note(benchmark: dict[str, object]) -> str:
    note = BENCHMARK_NOTES.get(benchmark["benchmark_name"])
    if note is not None:
        return note
    kinds = piece_table_kinds(benchmark["piece_tables"])
    has_theory = "theory" in kinds
    has_memory = "memory" in kinds
    if benchmark["group"] == "paired":
        if has_memory:
            return (
                "Paired example showing lineage across linked conversations, with "
                "conversation, theory, and memory state captured together."
            )
        return (
            "Paired example showing how provenance and text state carry across two "
            "linked conversations."
        )
    if has_memory and not has_theory:
        return (
            "Single-run example that records conversation and memory state without a "
            "theory ledger."
        )
    if has_memory:
        return (
            "Single-run example that records conversation, theory, and memory state "
            "in one trace."
        )
    if benchmark["dep_viz_png_count"] >= 3 or benchmark["piece_table_count"] >= 5:
        return (
            "Richer single-run example with multiple dependency-graph renders and "
            "several text-state snapshots."
        )
    return "Compact single-run example suitable for a first pass through the suite."


def benchmark_group(benchmark_name: str) -> str:
    return "paired" if benchmark_name.startswith("pair_") else "single"


def extract_api_actions_by_conversation(
    scripted_conversations: list[dict[str, object]],
) -> list[dict[str, object]]:
    api_actions_by_conversation: list[dict[str, object]] = []
    for conversation in scripted_conversations:
        action_labels: list[str] = []
        for turn in conversation["turns"]:
            if turn.get("kind") != "api_call":
                continue
            api_call = turn.get("api_call", {})
            api_name = api_call.get("api")
            action = api_call.get("action")
            if not isinstance(api_name, str):
                continue
            if isinstance(action, str) and action:
                action_labels.append(f"{api_name}.{action}")
            else:
                action_labels.append(api_name)
        api_actions_by_conversation.append(
            {
                "conversation_number": conversation["conversation_number"],
                "api_actions": unique_in_order(action_labels),
            }
        )
    return api_actions_by_conversation


def build_readme(metadata: dict[str, object]) -> str:
    benchmark_count = len(metadata["benchmarks"])
    paired_count = sum(1 for name in metadata["benchmarks"] if name.startswith("pair_"))
    single_count = benchmark_count - paired_count
    lines = [
        f"# {SUITE_TITLE}",
        "",
        SUITE_SUMMARY,
        "",
        f"- Total benchmarks: {benchmark_count}",
        f"- Paired benchmarks: {paired_count}",
        f"- Single benchmarks: {single_count}",
        "- Paired benchmarks group linked conversations; single benchmarks show one isolated scripted run.",
        "- Scripted conversations are reconstructed from the benchmark fixtures used to generate these runs.",
        "- Included per benchmark: scripted conversation JSON, dependency graph JSON, rendered graph images, and any conversation/theory/memory text-state ledgers present.",
        "- File guide: scripted_conversations.json reconstructs the scripted exchange; dependency_graph.json is the machine-readable provenance graph; dep_viz PNGs are quick visual renders; pt_conv / pt_kf / pt_mem files are the piece-table ledgers for conversation, theory, and memory text state.",
        "- Excluded: runtime logs, event logs, knowledge files, observation snapshots, performance outputs, and graph-layout source files.",
        "",
    ]
    return "\n".join(lines)


def make_link_html(href: str, label: str) -> str:
    asset_href = f"assets/demonstrations/{SUITE_SLUG}/{href}"
    return f'<a href="{asset_href}">{label}</a>'


_ABSOLUTE_REPLACEMENTS = (
    (str(WLA_ROOT / "core" / "prompts") + "/", "core/prompts/"),
    (str(WLA_ROOT / "tests" / "conv_benchmarks") + "/", "tests/conv_benchmarks/"),
)


def sanitize_benchmark_string(value: str) -> str:
    text = value.replace(str(WLA_ROOT) + "/", "")
    for src, dest in _ABSOLUTE_REPLACEMENTS:
        text = text.replace(src, dest)
    text = re.sub(
        r"tests/test_output/[^/]+/[^/]+/(knowledge_files/[^\"\\s]+)",
        r"\1",
        text,
    )
    text = re.sub(
        r"tests/test_output/[^/]+/[^/]+/(memory/memory\.py)",
        r"\1",
        text,
    )
    text = re.sub(
        r"tests/test_output/[^/]+/[^/]+/(piece_tables/[^\"\\s]+)",
        r"\1",
        text,
    )
    text = re.sub(
        rf"{re.escape(str(WLA_ROOT))}/tests/test_output/[^/]+/[^/]+/(knowledge_files/[^\"\\s]+)",
        r"\1",
        text,
    )
    text = re.sub(
        rf"{re.escape(str(WLA_ROOT))}/tests/test_output/[^/]+/[^/]+/(memory/memory\.py)",
        r"\1",
        text,
    )
    text = re.sub(
        rf"{re.escape(str(WLA_ROOT))}/tests/test_output/[^/]+/[^/]+/(piece_tables/[^\"\\s]+)",
        r"\1",
        text,
    )
    return text


def sanitize_benchmark_payload(payload: object) -> object:
    if isinstance(payload, dict):
        metadata = payload.get("metadata")
        if isinstance(metadata, dict):
            metadata_type = metadata.get("type")
            if metadata_type == "prompt_text":
                payload = dict(payload)
                version = metadata.get("version") or "unknown"
                payload["content"] = f"[Prompt text omitted in public artifact: {version}]"
            elif metadata_type == "prompt_in_context":
                payload = dict(payload)
                payload["content"] = "[Prompt-in-context text omitted in public artifact]"

        cleaned: dict[str, object] = {}
        for key, value in payload.items():
            if key == "filepath":
                continue
            if key == "metadata" and isinstance(value, dict) and value.get("type") == "prompt_text":
                stripped = dict(value)
                stripped.pop("key_path", None)
                cleaned[key] = sanitize_benchmark_payload(stripped)
                continue
            cleaned[key] = sanitize_benchmark_payload(value)
        return cleaned
    if isinstance(payload, list):
        return [sanitize_benchmark_payload(value) for value in payload]
    if isinstance(payload, str):
        return sanitize_benchmark_string(payload)
    return payload


def build_benchmark_downloads_include(benchmarks: list[dict[str, object]]) -> str:
    lines = ['<div class="benchmark-link-browser">']
    current_group = None

    for benchmark in benchmarks:
        group = benchmark["group"]
        if group != current_group:
            if current_group is not None:
                lines.append("</div>")
            heading = "Paired Benchmarks" if group == "paired" else "Single Benchmarks"
            lines.append(f'<div class="benchmark-link-group" data-group="{group}">')
            lines.append(f"<h3>{heading}</h3>")
            current_group = group

        lines.append('<div class="benchmark-link-item">')
        lines.append(f'<div id="benchmark-{benchmark["benchmark_name"]}"></div>')
        lines.append(
            f'<p class="benchmark-link-title"><strong>{format_conversation_title(benchmark["conversation_numbers"])}</strong></p>'
        )
        lines.append(
            f'<p class="benchmark-link-summary">{benchmark_note(benchmark)}</p>'
        )
        for conversation_actions in benchmark["api_actions_by_conversation"]:
            action_links = " | ".join(
                f"<code>{action}</code>" for action in conversation_actions["api_actions"]
            )
            lines.append(
                '<p class="benchmark-link-row"><span class="benchmark-link-label">'
                f'Conversation {conversation_actions["conversation_number"]} API actions:</span> '
                f"{action_links}</p>"
            )
        fact_chips = [
            f'<span class="benchmark-link-chip">{benchmark["dep_viz_png_count"]} graph render'
            + ("" if benchmark["dep_viz_png_count"] == 1 else "s")
            + "</span>",
            f'<span class="benchmark-link-chip">{benchmark["piece_table_count"]} ledger'
            + ("" if benchmark["piece_table_count"] == 1 else "s")
            + "</span>",
            f'<span class="benchmark-link-chip">{ledger_presence_summary(benchmark["piece_tables"])}</span>',
        ]
        lines.append(
            '<p class="benchmark-link-facts">' + "".join(fact_chips) + "</p>"
        )
        primary_links = [
            make_link_html(benchmark["scripted_conversations_path"], "scripted_conversations.json"),
            make_link_html(benchmark["dependency_graph_path"], "dependency_graph.json"),
        ]
        lines.append('<details class="benchmark-link-details">')
        lines.append("<summary>Raw file links</summary>")
        lines.append(
            '<p class="benchmark-link-row"><span class="benchmark-link-label">Core files:</span> '
            + " | ".join(primary_links)
            + "</p>"
        )
        dep_viz_links = []
        for dep_viz in benchmark["dep_viz_pngs"]:
            dep_viz_links.append(make_link_html(dep_viz["path"], Path(dep_viz["path"]).name))
        if dep_viz_links:
            lines.append(
                '<p class="benchmark-link-row"><span class="benchmark-link-label">Visualizations:</span> '
                + " | ".join(dep_viz_links)
                + "</p>"
            )
        piece_table_links = []
        for piece_table in benchmark["piece_tables"]:
            piece_table_links.append(make_link_html(piece_table["path"], Path(piece_table["path"]).name))
        if piece_table_links:
            lines.append(
                '<p class="benchmark-link-row"><span class="benchmark-link-label">Text-state ledgers:</span> '
                + " | ".join(piece_table_links)
                + "</p>"
            )
        lines.append("</details>")
        lines.append("</div>")

    if current_group is not None:
        lines.append("</div>")
    lines.append("</div>")
    return "\n".join(lines) + "\n"


def build_suite() -> None:
    metadata_path = BENCHMARK_ROOT / "metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    all_conversations = load_all_conversations()

    asset_dir = ASSET_ROOT / SUITE_SLUG
    if asset_dir.exists():
        shutil.rmtree(asset_dir)
    benchmarks_asset_dir = asset_dir / "benchmarks"
    benchmarks_asset_dir.mkdir(parents=True, exist_ok=True)

    suite_benchmarks: list[dict[str, object]] = []
    preview_written = False
    shared_python_versions: set[str] = set()
    shared_git_commits: set[str] = set()

    for benchmark_name, benchmark_info in metadata["benchmarks"].items():
        source_dir = Path(benchmark_info["path"])
        benchmark_asset_dir = benchmarks_asset_dir / benchmark_name
        benchmark_asset_dir.mkdir(parents=True, exist_ok=True)

        metadata_src = source_dir / "benchmark_metadata.json"
        dependency_graph_src = source_dir / "dependency_graphs" / "dependency_graph.json"
        dep_viz_pngs = sorted((source_dir / "dependency_graphs").glob("dep_viz_*.png"))
        piece_tables = sorted((source_dir / "piece_tables").glob("pt_*.json"))

        benchmark_metadata = json.loads(metadata_src.read_text(encoding="utf-8"))
        python_version = str(benchmark_metadata.get("python_version") or "").strip()
        git_commit = str(benchmark_metadata.get("git_commit") or "").strip()
        if python_version:
            shared_python_versions.add(python_version)
        if git_commit:
            shared_git_commits.add(git_commit)

        dependency_graph = json.loads(dependency_graph_src.read_text(encoding="utf-8"))
        write_json(
            benchmark_asset_dir / "dependency_graphs" / "dependency_graph.json",
            sanitize_benchmark_payload(dependency_graph),
        )

        dep_viz_entries: list[dict[str, str]] = []
        for dep_viz_png in dep_viz_pngs:
            dest = benchmark_asset_dir / "dependency_graphs" / dep_viz_png.name
            copy_file(dep_viz_png, dest)
            dep_viz_entries.append(
                {
                    "path": str(dest.relative_to(asset_dir)),
                    "description": "Dependency-graph visualization rendered for this benchmark.",
                }
            )
            if not preview_written:
                copy_file(dep_viz_png, asset_dir / "suite_preview.png")
                preview_written = True

        piece_table_entries: list[dict[str, str]] = []
        for piece_table in piece_tables:
            dest = benchmark_asset_dir / "piece_tables" / piece_table.name
            piece_table_payload = json.loads(piece_table.read_text(encoding="utf-8"))
            write_json(dest, sanitize_benchmark_payload(piece_table_payload))
            piece_table_entries.append(
                {
                    "path": str(dest.relative_to(asset_dir)),
                    "description": f"{classify_piece_table(piece_table.name)} captured for this benchmark.",
                }
            )

        scripted_conversations = [
            build_scripted_conversation(conv_num, all_conversations)
            for conv_num in benchmark_info["conversation_numbers"]
        ]
        api_actions_by_conversation = extract_api_actions_by_conversation(scripted_conversations)
        scripted_conversations_path = benchmark_asset_dir / "scripted_conversations.json"
        write_json(
            scripted_conversations_path,
            {
                "benchmark_name": benchmark_name,
                "conversation_numbers": benchmark_info["conversation_numbers"],
                "script_source": "ALL_CONVERSATIONS benchmark fixture",
                "conversations": scripted_conversations,
            },
        )

        suite_benchmarks.append(
            {
                "benchmark_name": benchmark_name,
                "group": benchmark_group(benchmark_name),
                "conversation_numbers": benchmark_info["conversation_numbers"],
                "created_at": benchmark_info["created_at"],
                "scripted_conversations_path": str(scripted_conversations_path.relative_to(asset_dir)),
                "dependency_graph_path": str((benchmark_asset_dir / "dependency_graphs" / "dependency_graph.json").relative_to(asset_dir)),
                "dep_viz_pngs": dep_viz_entries,
                "piece_tables": piece_table_entries,
                "api_actions_by_conversation": api_actions_by_conversation,
                "dep_viz_png_count": len(dep_viz_entries),
                "piece_table_count": len(piece_table_entries),
                "ledger_kinds": piece_table_kinds(piece_table_entries),
                "summary": benchmark_note(
                    {
                        "benchmark_name": benchmark_name,
                        "group": benchmark_group(benchmark_name),
                        "piece_tables": piece_table_entries,
                        "dep_viz_png_count": len(dep_viz_entries),
                        "piece_table_count": len(piece_table_entries),
                    }
                ),
            }
        )

    readme_text = build_readme(metadata)
    write_text_if_changed(asset_dir / "README.md", readme_text + "\n")

    suite_manifest = {
        "package_slug": SUITE_SLUG,
        "title": SUITE_TITLE,
        "summary": SUITE_SUMMARY,
        "scripted_conversation_source": "ALL_CONVERSATIONS benchmark fixture",
        "benchmark_counts": {
            "total": len(suite_benchmarks),
            "paired": sum(1 for benchmark in suite_benchmarks if benchmark["group"] == "paired"),
            "single": sum(1 for benchmark in suite_benchmarks if benchmark["group"] == "single"),
        },
        "shared_runtime": {
            "python_version": next(iter(shared_python_versions)) if len(shared_python_versions) == 1 else sorted(shared_python_versions),
            "git_commit": next(iter(shared_git_commits)) if len(shared_git_commits) == 1 else sorted(shared_git_commits),
        },
        "included_file_types": [
            "scripted_conversations.json",
            "dependency_graphs/dependency_graph.json",
            "dependency_graphs/dep_viz_*.png",
            "piece_tables/pt_conv_*.json",
            "piece_tables/pt_kf_*.json",
            "piece_tables/pt_mem_*.json",
        ],
        "excluded_file_types": [
            "conv*.log",
            "node_boundary_recipients*.json",
            "event_logs/",
            "knowledge_files/",
            "observations/",
            "performance/",
            "dependency_graphs/dep_viz_*.dot",
        ],
        "preview_image": "suite_preview.png" if preview_written else None,
        "benchmarks": [
            {
                "benchmark_name": benchmark["benchmark_name"],
                "group": benchmark["group"],
                "conversation_numbers": benchmark["conversation_numbers"],
                "created_at": benchmark["created_at"],
                "summary": benchmark["summary"],
                "api_actions_by_conversation": benchmark["api_actions_by_conversation"],
                "dep_viz_png_count": benchmark["dep_viz_png_count"],
                "piece_table_count": benchmark["piece_table_count"],
                "ledger_kinds": benchmark["ledger_kinds"],
            }
            for benchmark in suite_benchmarks
        ],
    }
    write_json(asset_dir / "suite_manifest.json", suite_manifest)
    suite_benchmarks_sorted = sorted(
        suite_benchmarks,
        key=lambda benchmark: (benchmark["group"] != "paired", benchmark["conversation_numbers"][0]),
    )
    include_text = build_benchmark_downloads_include(suite_benchmarks_sorted)
    write_text_if_changed(
        INCLUDE_ROOT / "scripted_dependency_tracking_benchmark_examples_downloads.html",
        include_text,
    )

    zip_path = ASSET_ROOT / f"{SUITE_SLUG}.zip"
    write_zip_if_changed(zip_path, asset_dir)
    print(f"built artifact package: {SUITE_SLUG}")


def main() -> int:
    ASSET_ROOT.mkdir(parents=True, exist_ok=True)
    build_suite()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
