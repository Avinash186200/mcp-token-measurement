# MCP vs CLI vs Skill: upfront token cost, measured

This repo answers one question for one real tool, git: **how many input tokens does each option add to a request before the agent does any work?**

It counts seven requests with Anthropic's token-counting endpoint, `POST /v1/messages/count_tokens`. That endpoint is free and generates nothing. The count goes through `client.messages.count_tokens` in the Anthropic Python SDK. Every row is reported as its count minus the baseline.

## What each row adds

Every request asks the same question: "Show the last 3 commits in this repository."

| Row | What goes into the count request |
|---|---|
| R0 baseline | One user message. No system prompt, no tools. |
| R1 MCP, all tools up front | R0 plus all 14 tools of the reference git MCP server (`mcp-server-git`), each sent as `{name, description, input_schema}` |
| R2 MCP, deferred (approximation) | R0 plus a system text holding only the 14 tool names, one per line. There is no tool, so there is no tool-use system prompt. |
| R3 CLI, shell only | R0 plus one tool, `run_shell` (`command: string`) |
| R4 CLI, shell + help | R3 plus the `git --help` text in the user message |
| R5 Skill, idle | R3 plus the system line `git-workflow - <description>` |
| R6 Skill, triggered | R5 plus the full `skill/git-workflow/SKILL.md` in the user message |

Before counting, `title`, `icons`, `annotations`, `outputSchema` and the top-level `$schema` keyword are dropped from each MCP tool. A host passes the model only the name, the description and the input schema.

## Results

**Run:** 28 Nov 2026, 06:44 UTC, in the container below.

**Models:** `claude-sonnet-5-5` and `claude-opus-5-5`, two runs per row each. Every count was identical across both models and both runs. The raw output is in `results.json`, `results_claude-sonnet-5-5.csv` and `results_claude-opus-5-5.csv`.

| Row | Input tokens | Delta vs R0 (total) | Net of the 286-token tool prompt |
|---|---|---|---|
| R0 baseline | 22 | 0 | 0 |
| R1 MCP, all 14 tools | 2,984 | 2,962 | **2,676** |
| R2 MCP, names only (approximation) | 99 | 77 | **77** |
| R3 CLI, shell tool | 385 | 363 | **77** |
| R4 CLI, shell + `git --help` | 1,107 | 1,085 | **799** |
| R5 Skill, idle | 437 | 415 | **129** |
| R6 Skill, triggered | 1,131 | 1,109 | **823** |

### Net vs total

**What the 286 is:** any request that carries a tool also gets a tool-use system prompt. For Claude Sonnet 5.5 and Claude Opus 5.5 that prompt is 286 tokens with `tool_choice` auto or none ([tool use docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/overview), pricing table).

**The two columns:**
- **Delta vs R0 (total)** is what a single request with exactly that setup pays.
- **Net** subtracts the 286 from every row that has a tool (R1, R3-R6). R2 has no tool, so its net and total are the same.
- An agent with any tool at all pays the 286 once, whatever option it uses. So the net column is what each option adds on top of that.

**How the two compare R1 with R5:**

| Comparison | Calculation | Ratio |
|---|---|---|
| Net vs net | 2,676 / 129 | about 21 times |
| Total vs total | 2,962 / 415 | about 7.1 times |
| Whole requests, including the question | 2,984 / 437 | about 6.8 times |

## Caveats

- **One server, one test.** This is one MCP server (`mcp-server-git` 2026.11.18), one question, two models and one date. It is not a general rule about MCP, CLIs or Skills. Bigger MCP setups can cost far more; Anthropic's own example is 58 tools using about 55K tokens ([advanced tool use](https://www.anthropic.com/engineering/advanced-tool-use)).
- **R2 is an approximation.** It stands in for tool search, where only tool names load at the start. How a host such as Claude Code actually shows deferred tool names to the model is not documented.
- **The count is an estimate.** The endpoint's docs call the count "an estimate" ([token counting](https://platform.claude.com/docs/en/build-with-claude/token-counting)).
- **Counts can differ by model.** Count with the model you use.
- **Tokens only.** Nothing here measures accuracy or task success.
- **The Skill was written for this test** and is in `skill/git-workflow/SKILL.md`.

## Run it

You need Docker and an Anthropic API key. From the repository root, with the key exported in your shell:

```bash
docker build -t mcp-measure .
docker run --rm -v "$PWD":/work -w /work -e ANTHROPIC_API_KEY mcp-measure
```

`-e ANTHROPIC_API_KEY` with no `=value` passes the variable from your shell without putting it on the command line. No script prints it.

The container runs `run.sh`, which:
1. prints the Python, Node, git, uv and SDK versions;
2. makes a one-commit test repo in `/tmp/demo`;
3. dumps the git server's tool list to `tools_list.json` with the MCP Inspector CLI and checks that it holds 14 tools;
4. saves `git --help` to `git_help.txt`;
5. runs `python measure_tokens.py --model claude-sonnet-5-5 --model claude-opus-5-5 --runs 2`, which writes `results.json` and one CSV per model.

To check the inputs without calling the API (no key needed):

```bash
python measure_tokens.py --dry-run
```

It prints the characters each row adds: 6,664 for R1, 162 for R2, 210 for R3, 2,396 for R4, 391 for R5 and 2,375 for R6. These match `chars_added` in `results.json`.

**Changes since the measured run:** the files here differ from the code that produced the results only in comments and in file paths. The original kit lived in a subfolder, so its paths began with `measure/`. The logic, the pinned versions and the inputs are the same.

## Versions

| Item | Version | Pinned in |
|---|---|---|
| Base image | `python:3.12.16-slim-bookworm` (Python 3.12.16) | `Dockerfile` |
| Node | 22.23.5, copied from `node:22.23.5-bookworm-slim` | `Dockerfile` |
| git | 2.39.5 (Debian bookworm) | recorded in `results.json` |
| `mcp-server-git` | 2026.11.18 | `Dockerfile`, `run.sh`, `measure_tokens.py` |
| `@modelcontextprotocol/inspector` | 2.16.0 | `Dockerfile`, `run.sh` |
| `anthropic` (Python SDK) | 2.14.0 | `requirements.txt` |
| `uv` | 0.13.10 | `requirements.txt` |
| Models | `claude-sonnet-5-5`, `claude-opus-5-5` | `measure_tokens.py` |

**Why Node is copied from the Node image:** `apt-get install nodejs` on Debian bookworm gives a Node version older than the one MCP Inspector 2.16.0 requires.

**Newer versions:** the server and the Inspector have newer releases. Results with them may differ. Re-run with your own pins to compare.

## Files

| File | What it is |
|---|---|
| `measure_tokens.py` | Builds rows R0-R6 and counts them |
| `run.sh` | The whole run inside the container |
| `Dockerfile`, `requirements.txt` | The pinned environment |
| `skill/git-workflow/SKILL.md` | The Skill used in R5 and R6 |
| `tools_list.json`, `git_help.txt` | The inputs captured during the measured run |
| `results.json`, `results_*.csv` | The measured results |

## License

MIT, see `LICENSE`.

This repository is independent. It is not affiliated with Anthropic or the MCP project. Product names are used only to describe them.
