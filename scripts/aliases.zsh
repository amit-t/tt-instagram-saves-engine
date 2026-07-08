#!/usr/bin/env zsh
# Aliases for the Tiny Trauma Instagram saves engine.
# Source this from ~/.zshrc — `zsh install.zsh` at the repo root does that for you.
# All paths resolve from this file's location, so the repo can live anywhere.

_tt_ig_engine_dir=${0:A:h:h}
_tt_ig_python="$_tt_ig_engine_dir/.venv/bin/python"
_tt_ig_env="$_tt_ig_engine_dir/.env"

# Setup and installers
alias tt.ig.setup="zsh \"$_tt_ig_engine_dir/scripts/setup.zsh\""
alias tt.ig.launchd.install="zsh \"$_tt_ig_engine_dir/scripts/install_launchd.zsh\" \"$_tt_ig_env\""
alias tt.ig.daemon.install="zsh \"$_tt_ig_engine_dir/scripts/install_codex_daemon.zsh\""

# Stage 1 — Instagram -> Notion sync
alias tt.ig.sync="\"$_tt_ig_python\" -m tt_ig_saves_sync.sync --env \"$_tt_ig_env\""
alias tt.ig.sync.dry="\"$_tt_ig_python\" -m tt_ig_saves_sync.sync --env \"$_tt_ig_env\" --dry-run --verbose"

# Stage 2 — saves -> content ideas
alias tt.ig.ideas="\"$_tt_ig_python\" -m tt_ig_saves_sync.ideas_cli --env \"$_tt_ig_env\""
alias tt.ig.fetch="\"$_tt_ig_python\" -m tt_ig_saves_sync.ideas_cli --env \"$_tt_ig_env\" fetch --limit 10 --format markdown"
alias tt.ig.approve="\"$_tt_ig_python\" -m tt_ig_saves_sync.ideas_cli --env \"$_tt_ig_env\" save-approved"
alias tt.ig.drop="\"$_tt_ig_python\" -m tt_ig_saves_sync.ideas_cli --env \"$_tt_ig_env\" drop-save"

# launchd job management
alias tt.ig.launchd.kick='launchctl kickstart -k gui/$(id -u)/com.tinytrauma.instagram-saves-sync'
alias tt.ig.launchd.status='launchctl print gui/$(id -u)/com.tinytrauma.instagram-saves-sync'
alias tt.ig.logs='tail -f ~/Library/Logs/tinytrauma/instagram-saves-sync.out.log'

tt.ig.help() {
  print -r -- "Tiny Trauma Instagram saves engine — aliases
Setup
  tt.ig.setup             create .venv, install deps, prep ffmpeg/uv/MLX Whisper
  tt.ig.launchd.install   install twice-daily sync job (LAUNCHD_HOURS=8,20 to override)
  tt.ig.daemon.install    install global tt-content-ideas Codex launcher
Sync (Instagram -> Notion)
  tt.ig.sync.dry          dry run, verbose
  tt.ig.sync              real sync
Ideas (saves -> Content Ideas)
  tt.ig.fetch             fetch 10 Status=New saves as markdown
  tt.ig.approve FILE      write approved-ideas.json batch, mark sources Reviewed
  tt.ig.drop PAGE_ID      mark a source save Dropped
  tt.ig.ideas ...         raw ideas_cli (any subcommand/flags)
  tt-content-ideas        Codex review daemon (after tt.ig.daemon.install)
launchd
  tt.ig.launchd.kick      run the sync job now
  tt.ig.launchd.status    show job status
  tt.ig.logs              tail sync logs"
}
