#!/usr/bin/env zsh
set -euo pipefail

script_path=${0:A}
repo_dir=${script_path:h:h}

print_step() {
  print -r -- ""
  print -r -- "==> $1"
}

require_or_brew_install() {
  local command_name=$1
  local formula_name=${2:-$command_name}

  if (( $+commands[$command_name] )); then
    print -r -- "$command_name: $(command -v "$command_name")"
    return
  fi

  if [[ $OSTYPE == darwin* ]] && (( $+commands[brew] )); then
    print -r -- "$command_name missing; installing $formula_name with Homebrew"
    brew install "$formula_name"
    return
  fi

  print -u2 -r -- "$command_name is required but was not found."
  if [[ $OSTYPE == darwin* ]]; then
    print -u2 -r -- "Install Homebrew, then run: brew install $formula_name"
  else
    print -u2 -r -- "Install $formula_name with your system package manager."
  fi
  exit 1
}

cd "$repo_dir"

print_step "Checking system tools"
require_or_brew_install python3 python
require_or_brew_install ffmpeg ffmpeg
require_or_brew_install uv uv

print_step "Creating Python virtualenv"
if [[ ! -x "$repo_dir/.venv/bin/python" ]]; then
  python3 -m venv "$repo_dir/.venv"
fi

print_step "Installing Python dependencies"
"$repo_dir/.venv/bin/python" -m pip install --upgrade pip
"$repo_dir/.venv/bin/python" -m pip install -r "$repo_dir/requirements.txt"
"$repo_dir/.venv/bin/python" -m pip install -e "$repo_dir"

print_step "Preparing local transcription runtime"
uv tool run --from mlx-whisper python -c 'import mlx_whisper; print("mlx-whisper ready")'

print_step "Checking config"
if [[ ! -f "$repo_dir/config.json" ]]; then
  cp "$repo_dir/config.example.json" "$repo_dir/config.json"
  print -r -- "Created config.json from config.example.json."
  print -r -- "Edit config.json with Instagram cookies and Notion settings before running sync.py."
else
  print -r -- "config.json already exists."
fi

if [[ ! -f "$repo_dir/.env" && -f "$repo_dir/config.example.env" ]]; then
  cp "$repo_dir/config.example.env" "$repo_dir/.env"
  print -r -- "Created .env from config.example.env."
  print -r -- "Edit .env with Notion settings before running the content ideas daemon."
else
  print -r -- ".env already exists."
fi

print_step "Done"
print -r -- "Run: .venv/bin/python sync.py"
