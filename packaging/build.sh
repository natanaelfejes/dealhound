#!/bin/sh
# Builds dealhound.mcpb, the one-click extension for Claude Desktop, from the last commit.
set -eu
cd "$(git rev-parse --show-toplevel)"
out="${1:-$PWD/dealhound.mcpb}"
dir="$(mktemp -d)"
trap 'rm -rf "$dir"' EXIT
git archive HEAD pyproject.toml uv.lock README.md LICENSE dealhound skills | tar -x -C "$dir"
cp packaging/manifest.json .claude-plugin/icon.png "$dir"
npx -y @anthropic-ai/mcpb@2.1.2 pack "$dir" "$out"
