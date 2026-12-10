# Agent image for the dima client: dimcode (stable, v2 session store) and cairn.
#
# Deliberately without Python, the engine, the wiki, or any benchmark code. The
# agent's only route to the game is the MCP server in the other container.
# trixie: cairn's release binary needs glibc >= 2.38, bookworm has 2.36.
FROM node:22-trixie-slim

ENV NODE_ENV=production

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl \
 && rm -rf /var/lib/apt/lists/*

# dimcode stable writes the v2 session store cairn's DimAgent adapter reads.
RUN npm install --global --prefix /opt/dima dimcode@0.5.38 \
 && ln -s /opt/dima/bin/dimcode /usr/local/bin/dimcode \
 && ln -s /opt/dima/bin/dim /usr/local/bin/dim

# cairn: read-only search over the agent's own past sessions.
RUN curl -fsSL https://github.com/4fuu/cairn/releases/download/v2026.1127.5/cairn-2026.1127.5-x86_64-unknown-linux-gnu.tar.gz -o /tmp/cairn.tar.gz \
 && tar -xzf /tmp/cairn.tar.gz -C /tmp ./cairn \
 && mv /tmp/cairn /usr/local/bin/cairn \
 && chmod +x /usr/local/bin/cairn \
 && rm /tmp/cairn.tar.gz

# The cairn skill. dimcode has no skill loader, so the entrypoint points the
# agent at this file when earlier nights exist.
COPY docker/skills /opt/skills

COPY docker/clients/dima/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
