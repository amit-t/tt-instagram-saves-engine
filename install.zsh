#!/usr/bin/env zsh
# Install the tt.ig.* aliases on this machine by sourcing scripts/aliases.zsh
# from ~/.zshrc (or $ZDOTDIR/.zshrc). Idempotent: re-running replaces the
# managed block, so it also fixes the path after moving the repo.
set -euo pipefail

script_path=${0:A}
engine_dir=${script_path:h}
zshrc="${ZDOTDIR:-$HOME}/.zshrc"

marker_start="# >>> tt-instagram-saves-engine aliases >>>"
marker_end="# <<< tt-instagram-saves-engine aliases <<<"

zsh -n "$engine_dir/scripts/aliases.zsh"

if [[ -f "$zshrc" ]] && grep -qF -- "$marker_start" "$zshrc"; then
  tmp="${zshrc}.tt-ig-tmp.$$"
  awk -v s="$marker_start" -v e="$marker_end" '$0==s{skip=1;next} $0==e{skip=0;next} !skip' "$zshrc" > "$tmp"
  mv "$tmp" "$zshrc"
  print -r -- "Replaced existing alias block in $zshrc"
fi

{
  print -r -- "$marker_start"
  print -r -- "# Guarded: this checkout does not exist on every machine."
  print -r -- "if [[ -r \"$engine_dir/scripts/aliases.zsh\" ]]; then"
  print -r -- "  source \"$engine_dir/scripts/aliases.zsh\""
  print -r -- "fi"
  print -r -- "$marker_end"
} >> "$zshrc"

print -r -- "Installed tt.ig.* aliases into $zshrc"
print -r -- "Reload with: source \"$zshrc\"  (then run tt.ig.help)"
