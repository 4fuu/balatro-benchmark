# Agent image for the pi client: pi, cairn, and nothing else.
#
# Deliberately without Python, the engine, the wiki, or any benchmark code. The
# agent's only route to the game is the MCP server in the other container, so it
# cannot import jackdaw, cannot rebuild the run from the seed in its briefing,
# and cannot compute what a hand would score.
# trixie: cairn's release binary needs glibc >= 2.38, bookworm has 2.36.
FROM node:22-trixie-slim

ENV NODE_ENV=production

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl \
 && rm -rf /var/lib/apt/lists/*

# pi, outside any directory the agent works in.
RUN npm install --global --prefix /opt/pi @earendil-works/pi-coding-agent@1.10.0 \
 && ln -s /opt/pi/bin/pi /usr/local/bin/pi

# cairn: read-only search over the agent's own past sessions. Its pi adapter
# reads the JSONL sessions pi writes under <agent-dir>/sessions.
RUN curl -fsSL https://github.com/4fuu/cairn/releases/download/v2026.1127.5/cairn-2026.1127.5-x86_64-unknown-linux-gnu.tar.gz -o /tmp/cairn.tar.gz \
 && tar -xzf /tmp/cairn.tar.gz -C /tmp ./cairn \
 && mv /tmp/cairn /usr/local/bin/cairn \
 && chmod +x /usr/local/bin/cairn \
 && rm /tmp/cairn.tar.gz

# The cairn skill, loaded explicitly through --skill. --no-skills keeps pi's
# default discovery off, so this is the only skill in the environment.
COPY docker/skills /opt/skills

# The table extension: short tool names for the table's actions, compact
# results, and a full table view every few moves.
COPY docker/clients/pi/extension /opt/pi-table

# The model catalog for convenience mode. Its entries carry each model's
# reasoning flag and thinking-level map; without them pi sends no thinking
# parameter at all, whatever --thinking says.
COPY docker/clients/pi/models.json /opt/pi-models/models.json

COPY docker/clients/pi/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
