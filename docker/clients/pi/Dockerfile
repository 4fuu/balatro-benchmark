# Agent image for the pi client: pi and nothing else.
#
# Deliberately without Python, the engine, the wiki, or any benchmark code. The
# agent's only route to the game is the MCP server in the other container, so it
# cannot import jackdaw, cannot rebuild the run from the seed in its briefing,
# and cannot compute what a hand would score.
FROM node:22-slim

ENV NODE_ENV=production

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# pi, outside any directory the agent works in.
RUN npm install --global --prefix /opt/pi @earendil-works/pi-coding-agent@1.8.0 \
 && ln -s /opt/pi/bin/pi /usr/local/bin/pi

COPY docker/clients/pi/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
