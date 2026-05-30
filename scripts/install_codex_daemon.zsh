#!/usr/bin/env zsh
set -euo pipefail

script_path=${0:A}
repo_dir=${script_path:h:h}
plugin_name="tt-content-ideas"
old_plugin_name="tt-instagram-saves-engine"
daemon_name="tt-content-ideas"
old_daemon_name="pro-tt-content-ideas"

global_bin_dir=${TT_GLOBAL_BIN_DIR:-"$HOME/.local/bin"}
plugins_dir="$HOME/plugins"
marketplace_dir="$HOME/.agents/plugins"
marketplace_json="$marketplace_dir/marketplace.json"

print_step() {
  print -r -- ""
  print -r -- "==> $1"
}

print_step "Creating global daemon launcher"
mkdir -p "$global_bin_dir"
if [[ -L "$global_bin_dir/$old_daemon_name" ]]; then
  rm -f "$global_bin_dir/$old_daemon_name"
  print -r -- "Removed old launcher: $global_bin_dir/$old_daemon_name"
fi
ln -sfn "$repo_dir/daemons/$daemon_name" "$global_bin_dir/$daemon_name"
chmod +x "$repo_dir/daemons/$daemon_name"
print -r -- "$global_bin_dir/$daemon_name -> $repo_dir/daemons/$daemon_name"

print_step "Linking plugin source"
mkdir -p "$plugins_dir" "$marketplace_dir"
if [[ -L "$plugins_dir/$old_plugin_name" ]]; then
  rm -f "$plugins_dir/$old_plugin_name"
  print -r -- "Removed old plugin source link: $plugins_dir/$old_plugin_name"
fi
ln -sfn "$repo_dir" "$plugins_dir/$plugin_name"
print -r -- "$plugins_dir/$plugin_name -> $repo_dir"

print_step "Updating personal Codex marketplace"
python3 - "$marketplace_json" "$plugin_name" "$old_plugin_name" <<'PY'
from pathlib import Path
import json
import sys

marketplace_path = Path(sys.argv[1]).expanduser()
plugin_name = sys.argv[2]
old_plugin_name = sys.argv[3]

if marketplace_path.exists():
    data = json.loads(marketplace_path.read_text(encoding="utf-8"))
else:
    data = {
        "name": "personal",
        "interface": {"displayName": "Personal"},
        "plugins": [],
    }

if not isinstance(data, dict):
    raise SystemExit("marketplace.json must contain an object")

data.setdefault("name", "personal")
interface = data.setdefault("interface", {})
if isinstance(interface, dict):
    interface.setdefault("displayName", "Personal")
else:
    data["interface"] = {"displayName": "Personal"}

plugins = data.setdefault("plugins", [])
if not isinstance(plugins, list):
    raise SystemExit("marketplace.json plugins must be a list")

plugins[:] = [
    plugin
    for plugin in plugins
    if not (isinstance(plugin, dict) and plugin.get("name") == old_plugin_name)
]

entry = {
    "name": plugin_name,
    "source": {
        "source": "local",
        "path": f"./plugins/{plugin_name}",
    },
    "policy": {
        "installation": "AVAILABLE",
        "authentication": "ON_INSTALL",
    },
    "category": "Productivity",
}

for index, existing in enumerate(plugins):
    if isinstance(existing, dict) and existing.get("name") == plugin_name:
        plugins[index] = entry
        break
else:
    plugins.append(entry)

tmp_path = marketplace_path.with_suffix(".json.tmp")
tmp_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
tmp_path.replace(marketplace_path)
PY
print -r -- "$marketplace_json"

print_step "Checking PATH"
if ! (( $+commands[$daemon_name] )); then
  print -r -- "$global_bin_dir is not currently on PATH."
  print -r -- "Add this to ~/.zshrc if needed:"
  print -r -- "export PATH=\"$global_bin_dir:\$PATH\""
else
  print -r -- "$daemon_name is available on PATH."
fi

print_step "Installing Codex plugin"
if (( $+commands[codex] )); then
  if codex plugin list 2>/dev/null | grep -q "^$old_plugin_name@personal[[:space:]]\\+installed"; then
    codex plugin remove "$old_plugin_name@personal" >/dev/null
    print -r -- "Removed old installed plugin: $old_plugin_name@personal"
  fi
  if codex plugin list 2>/dev/null | grep -q "^$plugin_name@personal[[:space:]]\\+installed"; then
    codex plugin remove "$plugin_name@personal" >/dev/null
  fi
  codex plugin add "$plugin_name@personal"
else
  print -r -- "codex was not found on PATH; plugin marketplace entry was created but not installed."
fi

print_step "Done"
print -r -- "Run: $daemon_name"
