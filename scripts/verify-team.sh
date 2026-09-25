#!/usr/bin/env bash
# 校验 BMAD-lite 团队配置完整性：skill 存在、frontmatter 合法、规模受控、契约引用齐全
set -euo pipefail

SKILLS_DIR="${CODEX_SKILLS:-$HOME/.codex/skills}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ROLES="team-sm team-pm team-architect team-dev team-review"
fail=0

for role in $ROLES; do
  f="$SKILLS_DIR/$role/SKILL.md"
  if [ ! -f "$f" ]; then
    echo "MISSING skill: $f"
    fail=1
    continue
  fi
  if ! head -5 "$f" | grep -q "^name: $role$"; then
    echo "BAD frontmatter name: $f"
    fail=1
  fi
  lines=$(wc -l < "$f" | tr -d ' ')
  echo "$role: $lines lines"
  if [ "$lines" -gt 100 ]; then
    echo "TOO LARGE: $role ($lines lines > 100)"
    fail=1
  fi
done

for role in $ROLES; do
  grep -q "$role" "$ROOT/AGENTS.md" || { echo "AGENTS.md missing ref: $role"; fail=1; }
done

gates=$(grep -ci "gate" "$ROOT/AGENTS.md" || true)
echo "AGENTS.md gate mentions: $gates"
if [ "$gates" -lt 6 ]; then
  echo "TOO FEW gates in pipeline"
  fail=1
fi

if [ "$fail" -eq 0 ]; then
  echo "TEAM OK"
else
  echo "TEAM CHECK FAILED"
  exit 1
fi
