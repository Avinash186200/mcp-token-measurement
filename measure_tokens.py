"""Upfront context cost of MCP vs CLI vs Skill, for one tool (git). See README.md.

For each row R0..R6 this builds one Messages request and asks Anthropic's token-counting endpoint
(POST /v1/messages/count_tokens, free; https://platform.claude.com/docs/en/build-with-claude/token-counting) how many input tokens it holds. Nothing is
generated and no model output is billed. Every row is reported as its count minus the R0 baseline.

    python measure_tokens.py                                  # both models, 2 runs each
    python measure_tokens.py --model claude-sonnet-5-5        # one model
    python measure_tokens.py --dry-run                        # build the rows, call nothing

Inputs (made by run.sh; see README.md):
    tools_list.json                         MCP Inspector CLI output of tools/list for mcp-server-git
    git_help.txt                            output of `git --help`
    skill/git-workflow/SKILL.md             the Skill written for this test

Outputs:
    results_<model>.csv                     row, input_tokens, delta_vs_R0, delta_net_of_tool_prompt, chars_added
    results.json                            run metadata + every row for every model

The API key is read by the SDK from the ANTHROPIC_API_KEY environment variable. This script never
prints, logs or writes it.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import platform
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_MODELS = ["claude-sonnet-5-5", "claude-opus-5-5"]  # first = the main model
# Tool-use system prompt the API adds when any tool is present (tool_choice auto/none): https://platform.claude.com/docs/en/agents-and-tools/tool-use/overview (pricing table).
# Only models with a documented figure are listed; others get an empty "net" column.
TOOL_PROMPT_TOKENS = {"claude-sonnet-5-5": 286, "claude-opus-5-5": 286}
EXPECTED_TOOLS = 14  # the mcp-server-git README lists 14 tools
SERVER_VERSION = "2026.11.18"  # mcp-server-git, pinned in the tools/list command
INSPECTOR_VERSION = "2.16.0"   # @modelcontextprotocol/inspector, pinned in the tools/list command

QUESTION = "Show the last 3 commits in this repository."
RUN_SHELL = {
    "name": "run_shell",
    "description": "Run a shell command in the repository and return its output.",
    "input_schema": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]},
}
ROWS = [
    ("R0", "baseline: one user message, no system prompt, no tools"),
    ("R1", "MCP, all tools up front"),
    ("R2", "MCP, deferred (approximation: tool names only)"),
    ("R3", "CLI, shell tool only"),
    ("R4", "CLI, shell tool + git --help output"),
    ("R5", "Skill, idle (metadata line + shell tool)"),
    ("R6", "Skill, triggered (R5 + full SKILL.md)"),
]
TOOL_ROWS = {"R1", "R3", "R4", "R5", "R6"}


# ------------------------------------------------------------------ inputs
def load_tools(path: Path) -> list[dict]:
    """Read the Inspector CLI output. Accepts {"tools": [...]}, {"result": {"tools": [...]}} or a bare list,
    and tolerates log lines before or after the JSON object."""
    raw = path.read_text(encoding="utf-8")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        start, end = raw.find("{"), raw.rfind("}")
        if start < 0 or end < start:
            raise SystemExit(f"{path}: no JSON object found")
        data = json.loads(raw[start:end + 1])
    if isinstance(data, dict) and "result" in data:
        data = data["result"]
    tools = data["tools"] if isinstance(data, dict) else data
    if not isinstance(tools, list) or not all(isinstance(t, dict) and "name" in t for t in tools):
        raise SystemExit(f"{path}: expected a list of MCP tools")
    return tools


def mcp_to_claude(tool: dict) -> dict:
    """An MCP tool as a host hands it to the model: name, description, inputSchema -> input_schema.
    title, icons, annotations and outputSchema are dropped (a host does not send them as the model's
    tool definition). The top-level "$schema" keyword is dropped too: it is metadata for validators,
    not text meant for the model."""
    schema = {k: v for k, v in tool.get("inputSchema", {"type": "object"}).items() if k != "$schema"}
    out = {"name": tool["name"], "input_schema": schema}
    if tool.get("description"):
        out["description"] = tool["description"]
    return out


def skill_parts(path: Path) -> tuple[str, str, str]:
    """Return (name, description, full_text) from SKILL.md frontmatter."""
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        raise SystemExit(f"{path}: no YAML frontmatter")
    front = text.split("---", 2)[1]
    meta = {}
    for line in front.strip().splitlines():
        k, _, v = line.partition(":")
        meta[k.strip()] = v.strip()
    name, desc = meta.get("name", ""), meta.get("description", "")
    if not name or not desc:
        raise SystemExit(f"{path}: frontmatter needs name and description")
    if len(name) > 64 or len(desc) > 1024:  # Claude limits, https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview
        raise SystemExit(f"{path}: name over 64 or description over 1,024 characters")
    return name, desc, text


# ------------------------------------------------------------------ rows
def build_rows(tools: list[dict], git_help: str, skill: tuple[str, str, str]) -> dict[str, dict]:
    """Each value is the kwargs for client.messages.count_tokens, minus model. 'added' = the text this row adds."""
    claude_tools = [mcp_to_claude(t) for t in tools]
    names = "\n".join(t["name"] for t in tools)
    s_name, s_desc, s_text = skill
    skill_line = f"{s_name} - {s_desc}"  # name + description: the metadata a host loads for an idle Skill
    user = {"role": "user", "content": QUESTION}

    def user_with(extra: str) -> list[dict]:
        return [{"role": "user", "content": [{"type": "text", "text": QUESTION}, {"type": "text", "text": extra}]}]

    help_block = "Output of `git --help`:\n\n" + git_help
    rows = {
        "R0": {"req": {"messages": [user]}, "added": ""},
        "R1": {"req": {"messages": [user], "tools": claude_tools}, "added": json.dumps(claude_tools)},
        "R2": {"req": {"messages": [user], "system": names}, "added": names},
        "R3": {"req": {"messages": [user], "tools": [RUN_SHELL]}, "added": json.dumps([RUN_SHELL])},
        "R4": {"req": {"messages": user_with(help_block), "tools": [RUN_SHELL]},
               "added": json.dumps([RUN_SHELL]) + help_block},
        "R5": {"req": {"messages": [user], "system": skill_line, "tools": [RUN_SHELL]},
               "added": json.dumps([RUN_SHELL]) + skill_line},
        "R6": {"req": {"messages": user_with(s_text), "system": skill_line, "tools": [RUN_SHELL]},
               "added": json.dumps([RUN_SHELL]) + skill_line + s_text},
    }
    return rows


# ------------------------------------------------------------------ environment facts
def tool_version(cmd: list[str]) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.strip().splitlines()[0]
    except (OSError, subprocess.CalledProcessError, IndexError):
        return "unknown"


def count(client, model: str, req: dict) -> int:
    import anthropic
    try:
        return client.messages.count_tokens(model=model, **req).input_tokens
    except anthropic.BadRequestError as e:
        raise SystemExit(f"count_tokens rejected the request (400): {e.message}")
    except anthropic.AuthenticationError:
        raise SystemExit("authentication failed: check that ANTHROPIC_API_KEY is set to a valid key")
    except anthropic.NotFoundError:
        raise SystemExit(f"model or endpoint not found: {model}")
    except anthropic.RateLimitError:
        raise SystemExit("rate limited by the token-counting endpoint; wait a minute and run again")
    except anthropic.APIStatusError as e:
        raise SystemExit(f"API error {e.status_code}: {e.message}")
    except anthropic.APIConnectionError:
        raise SystemExit("network error: could not reach the API")


# ------------------------------------------------------------------ main
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--model", action="append", help="model id; repeat for several (default: %s)" % ", ".join(DEFAULT_MODELS))
    ap.add_argument("--runs", type=int, default=2, help="repeat every count this many times ")
    ap.add_argument("--tools", type=Path, default=HERE / "tools_list.json")
    ap.add_argument("--help-text", type=Path, default=HERE / "git_help.txt")
    ap.add_argument("--skill", type=Path, default=HERE / "skill" / "git-workflow" / "SKILL.md")
    ap.add_argument("--dry-run", action="store_true", help="build and print the rows, call no API")
    a = ap.parse_args()
    models = a.model or DEFAULT_MODELS

    tools = load_tools(a.tools)
    if len(tools) != EXPECTED_TOOLS:
        print(f"WARNING: tools_list.json holds {len(tools)} tools, the server README lists {EXPECTED_TOOLS}.")
    rows = build_rows(tools, a.help_text.read_text(encoding="utf-8"), skill_parts(a.skill))

    import importlib.metadata as md
    try:
        sdk = md.version("anthropic")
    except md.PackageNotFoundError:
        sdk = "not installed"
    meta = {
        "date_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "anthropic_sdk": sdk,
        "mcp_server_git": SERVER_VERSION,
        "inspector": INSPECTOR_VERSION,
        "git": tool_version(["git", "--version"]),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "n_tools": len(tools),
        "tool_names": [t["name"] for t in tools],
        "question": QUESTION,
        "runs": a.runs,
    }
    print(f"date {meta['date_utc']} | anthropic SDK {sdk} | mcp-server-git {SERVER_VERSION} | "
          f"inspector {INSPECTOR_VERSION} | {meta['git']} | Python {meta['python']} | {meta['platform']}")
    print(f"{len(tools)} MCP tools: {', '.join(meta['tool_names'])}")

    if a.dry_run:
        for rid, label in ROWS:
            print(f"{rid}  {label}: {len(rows[rid]['added']):,} chars added; request keys {sorted(rows[rid]['req'])}")
        print("dry run: no API calls made")
        return

    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise SystemExit("ANTHROPIC_API_KEY is not set. Pass it into the container with -e ANTHROPIC_API_KEY "
                         "(the value is never printed).")
    import anthropic
    client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment

    out_json = HERE / "results.json"
    results = json.loads(out_json.read_text(encoding="utf-8")) if out_json.exists() else {"models": {}}
    results["meta"] = meta
    for model in models:
        counts = {rid: [count(client, model, rows[rid]["req"]) for _ in range(a.runs)] for rid, _ in ROWS}
        stable = all(len(set(v)) == 1 for v in counts.values())
        base = counts["R0"][0]
        tp = TOOL_PROMPT_TOKENS.get(model)
        table = []
        for rid, label in ROWS:
            v = counts[rid][0]
            delta = v - base
            net = (delta - tp if rid in TOOL_ROWS else delta) if tp is not None else None
            table.append({"row": rid, "label": label, "input_tokens": v, "delta_vs_R0": delta,
                          "delta_net_of_tool_prompt": net, "chars_added": len(rows[rid]["added"]),
                          "all_runs": counts[rid]})
        results["models"][model] = {"tool_prompt_tokens": tp, "stable_across_runs": stable, "rows": table,
                                    "date_utc": meta["date_utc"]}
        csv_path = HERE / f"results_{model}.csv"
        with csv_path.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["row", "input_tokens", "delta_vs_R0", "delta_net_of_tool_prompt", "chars_added"])
            for r in table:
                w.writerow([r["row"], r["input_tokens"], r["delta_vs_R0"],
                            "" if r["delta_net_of_tool_prompt"] is None else r["delta_net_of_tool_prompt"],
                            r["chars_added"]])
        print(f"\n{model}  (tool-use system prompt: {tp if tp is not None else 'not documented'})")
        print(f"{'row':4} {'input':>7} {'delta':>7} {'net':>7} {'chars':>7}  label")
        for r in table:
            net = "" if r["delta_net_of_tool_prompt"] is None else r["delta_net_of_tool_prompt"]
            print(f"{r['row']:4} {r['input_tokens']:>7} {r['delta_vs_R0']:>7} {net!s:>7} {r['chars_added']:>7}  {r['label']}")
        if not stable:
            print("NOTE: counts differed between runs; report the range (all_runs in results.json). "
                  "The docs call the count an estimate.")
        print(f"wrote {csv_path.name}")
    out_json.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"wrote {out_json.name}")


if __name__ == "__main__":
    sys.exit(main())
