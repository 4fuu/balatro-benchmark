# Benchmark image: the engine and the MCP server.
#
# The agent never runs in this image. It has no Python, no engine and no
# benchmark code, so it cannot import jackdaw or rebuild the run from the seed
# in its briefing; see docker/Dockerfile.agent.
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# ca-certificates for pip's HTTPS downloads; jackdaw installs from a release
# wheel, so no compiler or git is needed.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
COPY tools ./tools
COPY data/wiki ./data/wiki
COPY data/wiki-guided ./data/wiki-guided
COPY NOTICE.md ./

RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install --upgrade pip \
 && /opt/venv/bin/pip install -e ".[dev]"

ENV PATH="/opt/venv/bin:${PATH}"

COPY docker/entrypoint-server.sh /usr/local/bin/entrypoint-server.sh
RUN chmod +x /usr/local/bin/entrypoint-server.sh

ENTRYPOINT ["/usr/local/bin/entrypoint-server.sh"]
