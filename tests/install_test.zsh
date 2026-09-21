#!/usr/bin/env zsh
# Tests for install.zsh + scripts/aliases.zsh. Run: zsh tests/install_test.zsh
set -euo pipefail

script_path=${0:A}
engine_dir=${script_path:h:h}
fails=0

check() {
  local name=$1 cond=$2
  if eval "$cond"; then
    print -r -- "ok   $name"
  else
    print -r -- "FAIL $name"
    (( fails++ )) || true
  fi
}

# 1. Both scripts parse
zsh -n "$engine_dir/install.zsh" && zsh -n "$engine_dir/scripts/aliases.zsh"
check "scripts parse (zsh -n)" "true"

# 2. Sourcing aliases.zsh defines aliases pointing at the engine dir
out=$(zsh -c "source '$engine_dir/scripts/aliases.zsh'; alias tt.ig.sync; alias tt.ig.fetch; whence -w tt.ig.help")
check "tt.ig.sync defined with engine path" "[[ ${(q)out} == *${(q)engine_dir}* ]]"
check "tt.ig.fetch defined" "[[ ${(q)out} == *ideas_cli* ]]"
check "tt.ig.help is a function" "[[ ${(q)out} == *function* ]]"

# 3. Fresh install writes exactly one managed block
tmp_home=$(mktemp -d)
trap 'rm -rf "$tmp_home"' EXIT
ZDOTDIR=$tmp_home zsh "$engine_dir/install.zsh" > /dev/null
n=$(grep -cF ">>> tt-instagram-saves-engine aliases >>>" "$tmp_home/.zshrc")
check "fresh install writes one block" "[[ $n == 1 ]]"

# 4. Re-install stays idempotent (still one block)
ZDOTDIR=$tmp_home zsh "$engine_dir/install.zsh" > /dev/null
n=$(grep -cF ">>> tt-instagram-saves-engine aliases >>>" "$tmp_home/.zshrc")
check "re-install keeps one block" "[[ $n == 1 ]]"

# 5. Installed zshrc sources cleanly and exposes aliases
out=$(zsh -c "source '$tmp_home/.zshrc'; alias tt.ig.ideas")
check "installed zshrc exposes tt.ig.ideas" "[[ ${(q)out} == *ideas_cli* ]]"

# 6. Pre-existing zshrc content survives install
print -r -- "export KEEP_ME=1" >> "$tmp_home/.zshrc"
ZDOTDIR=$tmp_home zsh "$engine_dir/install.zsh" > /dev/null
check "existing zshrc content preserved" "grep -q KEEP_ME '$tmp_home/.zshrc'"

# 7. Written block is guarded — zshrc still sources cleanly when the
#    engine checkout is absent (other machines).
check "written block is readability-guarded" "grep -q '\\[\\[ -r' '$tmp_home/.zshrc'"
guarded=$(sed "s|$engine_dir|/nonexistent/engine-dir|g" "$tmp_home/.zshrc")
out=$(print -r -- "$guarded" | zsh -s 2>&1; print -r -- "rc=$?")
check "zshrc sources cleanly without checkout" "[[ ${(q)out} == *rc=0* && ${(q)out} != *'no such file'* ]]"

if (( fails > 0 )); then
  print -r -- "$fails test(s) failed"
  exit 1
fi
print -r -- "all tests passed"
