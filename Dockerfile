# Benchmark image: the engine, the MCP server, and pi.
#
# The agent never gets a shell into this image's Python environment beyond what
# pi's own tools give it; the run directory is the only place it can write.
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# node for the pi CLI, and git because pip installs jackdaw from a git tag.
RUN apt-get update \
 && apt-get install -y --no-install-recommends git nodejs npm ca-certificates \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
COPY tools ./tools
COPY NOTICE.md ./

RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install --upgrade pip \
 && /opt/venv/bin/pip install -e ".[dev]"

# pi, installed outside the project tree so the agent's working directory never
# contains the agent's own code.
RUN npm install --global --prefix /opt/pi @earendil-works/pi-coding-agent@1.8.0 \
 && ln -s /opt/pi/bin/pi /usr/local/bin/pi

ENV PATH="/opt/venv/bin:${PATH}"

COPY docker/entrypoint-server.sh /usr/local/bin/entrypoint-server.sh
COPY docker/entrypoint-agent.sh /usr/local/bin/entrypoint-agent.sh
RUN chmod +x /usr/local/bin/entrypoint-server.sh /usr/local/bin/entrypoint-agent.sh

ENTRYPOINT ["/usr/local/bin/entrypoint-agent.sh"]
