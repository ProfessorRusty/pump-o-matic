#!/usr/bin/env bash
# Print the CHANGELOG.md section for one version, for the GitHub release notes.
# Usage: packaging/release_notes.sh 0.1.0
# Fails if CHANGELOG.md has no "## [0.1.0]" section, or the section is empty.
set -euo pipefail
cd "$(dirname "$0")/.."
version="${1:?usage: release_notes.sh VERSION}"

notes="$(awk -v heading="## [$version]" '
    index($0, heading) == 1 { found = 1; next }
    found && (/^## \[/ || /^\[[^]]+\]: /) { exit }
    found { print }
' CHANGELOG.md | sed -e '/./,$!d')"   # Drop leading blank lines.

if [ -z "$(printf '%s' "$notes" | tr -d '[:space:]')" ]; then
    echo "CHANGELOG.md has no notes under \"## [$version]\". Move them there from Unreleased first." >&2
    exit 1
fi
printf '%s\n' "$notes"
