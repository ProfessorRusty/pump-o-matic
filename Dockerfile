# The hub only: chat bots plus the agent WebSocket. No camera or Kasa libraries.
# Builds on amd64 and arm64 (Raspberry Pi 4/5 with a 64-bit OS).
FROM python:3.14-slim

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Dependencies first, so code changes don't reinstall them.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --extra hub --no-install-project

COPY src ./src
RUN uv sync --locked --no-dev --extra hub

RUN useradd --uid 1000 --create-home pumpomatic && mkdir /data && chown pumpomatic /data
USER pumpomatic
ENV PATH="/app/.venv/bin:$PATH"

# /data holds hub.ini (with the bot token) and the SQLite database.
VOLUME /data
EXPOSE 8780

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8780/healthz', timeout=4)"

CMD ["pumpomatic-hub", "--config", "/data/hub.ini"]
