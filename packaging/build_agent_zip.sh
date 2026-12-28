#!/usr/bin/env bash
# Build dist/pump-o-matic-agent.zip: everything an agent needs, nothing secret.
# Files are listed explicitly; config, tokens and databases are never included.
set -euo pipefail
cd "$(dirname "$0")/.."

stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT
root="$stage/pump-o-matic-agent"
mkdir -p "$root"

cp pyproject.toml uv.lock .python-version README.md CHANGELOG.md AGENT_SETUP.md AGENT_SETUP_WINDOWS.md AGENT_SETUP_TUYA.md .gitignore "$root/"
cp -r src packaging "$root/"
cp packaging/windows/start-agent.bat "$root/"   # Must sit next to .venv to work.
find "$root" -name __pycache__ -prune -exec rm -rf {} +
rm -f "$root/packaging/build_agent_zip.sh" "$root/packaging/release_notes.sh"

# Refuse to build if anything secret slipped in.
# tinytuya's wizard writes the Tuya API secret and plug keys to these JSON files.
if find "$root" \( -name '*.ini' -o -name '.env' -o -name '*.db' -o -name 'agent-state.json' -o -name '*.bak' \
    -o -name 'tinytuya.json' -o -name 'devices.json' -o -name 'tuya-raw.json' -o -name 'snapshot.json' \) | grep -q .; then
    echo "Refusing to build: a config, token or database file is in the zip." >&2
    exit 1
fi
# Telegram bot token, Cloudflare tunnel token (base64 JSON), Discord bot token.
if grep -rqE '[0-9]{8,10}:[A-Za-z0-9_-]{30,}|eyJ[A-Za-z0-9_-]{20,}|[MN][A-Za-z0-9_-]{23,27}\.[A-Za-z0-9_-]{6}\.[A-Za-z0-9_-]{27,}' "$root"; then
    echo "Refusing to build: something that looks like a bot or tunnel token is in the zip." >&2
    exit 1
fi

mkdir -p dist
rm -f dist/pump-o-matic-agent.zip
(cd "$stage" && zip -qr -X "$OLDPWD/dist/pump-o-matic-agent.zip" pump-o-matic-agent)
echo "Built dist/pump-o-matic-agent.zip ($(du -h dist/pump-o-matic-agent.zip | cut -f1))"
