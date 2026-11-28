#!/usr/bin/env bash
# The whole measurement, inside the container. Run from /work (= the repository root).
# Never echoes ANTHROPIC_API_KEY.
set -euo pipefail

if [ -z "${ANTHROPIC_API_KEY:-}" ]; then
  echo "ANTHROPIC_API_KEY is not set. Start the container with: -e ANTHROPIC_API_KEY" >&2
  exit 1
fi

echo "== versions"
python --version
node --version
git --version
uv --version
python -c "import importlib.metadata as m; print('anthropic', m.version('anthropic'))"

echo "== tiny test repo"
rm -rf /tmp/demo
git init -q /tmp/demo
git -C /tmp/demo -c user.name=demo -c user.email=demo@example.invalid commit -q --allow-empty -m init

echo "== MCP tools/list"
npx -y @modelcontextprotocol/inspector@2.16.0 --cli uvx mcp-server-git==2026.11.18 --repository /tmp/demo \
  --method tools/list > tools_list.json
python - <<'EOF'
import json, sys
sys.path.insert(0, ".")
from measure_tokens import load_tools
n = len(load_tools(__import__("pathlib").Path("tools_list.json")))
print(f"tools_list.json holds {n} tools (expected 14)")
EOF

echo "== git --help"
git --help > git_help.txt

echo "== count tokens (2 runs per row, both models)"
python measure_tokens.py --model claude-sonnet-5-5 --model claude-opus-5-5 --runs 2

echo "== done: results.json, results_<model>.csv"
