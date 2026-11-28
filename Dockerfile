# Linux image for the token measurement. Build and run from the repository root; see README.md.
#
# Why Node is copied from the node image instead of `apt-get install nodejs npm`:
# @modelcontextprotocol/inspector@2.16.0 declares engines.node "^22.23.4 || ^24.22.1 || >=26.12.1"
# (checked with `npm view` on 27 Nov 2026), and Debian bookworm's apt nodejs is older than that.
FROM node:22.23.5-bookworm-slim AS node

FROM python:3.12.16-slim-bookworm

COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
 && ln -s /usr/local/lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx

RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates \
 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

# Pre-fetch the pinned MCP Inspector and git server so the run itself only does the measurement.
RUN npm install -g @modelcontextprotocol/inspector@2.16.0 \
 && uv tool install mcp-server-git==2026.11.18

WORKDIR /work
# The key is passed at run time with `-e ANTHROPIC_API_KEY`; it is never baked into the image.
ENTRYPOINT ["bash", "run.sh"]
