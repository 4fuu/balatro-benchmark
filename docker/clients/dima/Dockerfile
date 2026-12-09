# Agent image for the dima client: dima and nothing else.
#
# Deliberately without Python, the engine, the wiki, or any benchmark code. The
# agent's only route to the game is the MCP server in the other container.
FROM node:22-slim

ENV NODE_ENV=production

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl \
 && rm -rf /var/lib/apt/lists/*

# dima ships its Rust binary through the platform package npm pulls in.
RUN npm install --global --prefix /opt/dima dimcode-alpha@0.1.0-alpha.29 \
 && ln -s /opt/dima/bin/dima /usr/local/bin/dima

# cairn: read-only search over the agent's own past sessions. It only becomes
# useful with MEMORY=1, which persists the dima home across nights.
RUN curl -fsSL https://github.com/4fuu/cairn/releases/download/v2026.1127.5/cairn-2026.1127.5-x86_64-unknown-linux-gnu.tar.gz -o /tmp/cairn.tar.gz \
 && tar -xzf /tmp/cairn.tar.gz -C /tmp ./cairn \
 && mv /tmp/cairn /usr/local/bin/cairn \
 && chmod +x /usr/local/bin/cairn \
 && rm /tmp/cairn.tar.gz

COPY docker/clients/dima/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
