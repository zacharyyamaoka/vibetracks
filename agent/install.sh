#!/usr/bin/env bash
# Install Vibe Tracks for interactive agent use:
#   1. the `vibetracks` CLI (editable, so repo updates propagate)
#   2. the /vibetrack skill for Claude Code    (~/.claude/skills/vibetrack)
#   3. the vibetrack skill for Codex          (~/.agents/skills/vibetrack)
#      plus the legacy prompt                 (~/.codex/prompts/vibetrack.md)
# Symlinks point back into this checkout; re-running is idempotent.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if command -v uv >/dev/null 2>&1; then
  uv tool install --force --editable "$REPO" >/dev/null
  echo "CLI: installed with uv tool (editable) -> $(command -v vibetracks || echo '~/.local/bin/vibetracks')"
else
  python3 -m pip install --user --quiet --editable "$REPO"
  echo "CLI: installed with pip --user (editable)"
fi

mkdir -p "$HOME/.claude/skills" "$HOME/.agents/skills" "$HOME/.codex/prompts"
# WHY renamed (Zach, 2026-11-25): "/vibetrack as it sounds like I am tracking something"; the old link goes
[ -L "$HOME/.claude/skills/vibetracks" ] && rm "$HOME/.claude/skills/vibetracks"
ln -sfn "$REPO/agent/claude/vibetrack" "$HOME/.claude/skills/vibetrack"
echo "Claude skill: ~/.claude/skills/vibetrack -> $REPO/agent/claude/vibetrack"
ln -sfn "$REPO/agent/claude/vibetrack" "$HOME/.agents/skills/vibetrack"
echo "Codex skill: ~/.agents/skills/vibetrack -> $REPO/agent/claude/vibetrack"
[ -L "$HOME/.codex/prompts/vibetracks.md" ] && rm "$HOME/.codex/prompts/vibetracks.md"
ln -sf "$REPO/agent/codex/vibetrack.md" "$HOME/.codex/prompts/vibetrack.md"
echo "Codex prompt: ~/.codex/prompts/vibetrack.md -> $REPO/agent/codex/vibetrack.md"

vibetracks agent >/dev/null 2>&1 && echo "OK: 'vibetracks agent' points at the agent's protocol, vt brief <track>" \
  || echo "NOTE: open a new shell if 'vibetracks' is not on PATH yet"
