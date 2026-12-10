# Agent image for the uat client: uat, sqlite3, jq, and nothing else.
#
# Deliberately without Python, the engine, the wiki, or any benchmark code. The
# agent's only route to the game is the MCP server in the other container, so it
# cannot import jackdaw, cannot rebuild the run from the seed in its briefing,
# and cannot compute what a hand would score.
#
# sqlite3 is the agent's own read-only query path over its session database
# (uat's context module only covers the current session); jq wires the MCP
# entry; socat forwards a plain-http table URL to loopback, the only http
# origin uat accepts. trixie: the release binary is built against a recent glibc.
FROM debian:trixie-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl jq sqlite3 socat \
 && rm -rf /var/lib/apt/lists/*

# uat, outside any directory the agent works in. The tarball carries a bundled
# libzvec_c_api.so and retrieval assets next to the binary, so keep the tree
# intact and symlink the executable.
RUN curl -fsSL https://github.com/4fuu/uri-agent/releases/download/v2026.1210.1/uat-2026.1210.1-x86_64-unknown-linux-gnu.tar.gz -o /tmp/uat.tar.gz \
 && mkdir -p /opt/uat \
 && tar -xzf /tmp/uat.tar.gz -C /opt/uat \
 && chmod +x /opt/uat/uat \
 && ln -s /opt/uat/uat /usr/local/bin/uat \
 && rm /tmp/uat.tar.gz

COPY docker/clients/uat/models.json /opt/uat-models/models.json
COPY docker/clients/uat/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
