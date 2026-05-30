#!/usr/bin/env zsh
set -euo pipefail

script_path=${0:A}
script_dir=${script_path:h}
repo_dir=${script_dir:h}

xml_escape() {
  local value=$1
  value=${value//&/&amp;}
  value=${value//</&lt;}
  value=${value//>/&gt;}
  value=${value//\"/&quot;}
  value=${value//\'/&apos;}
  print -r -- "$value"
}

env_path=${1:-"$repo_dir/.env"}
env_path=${env_path:A}

if [[ ! -f "$env_path" ]]; then
  print -u2 -r -- "Missing env file: $env_path"
  print -u2 -r -- "Create it from config.example.env first."
  exit 1
fi

read_env_value() {
  local key=$1
  local fallback=$2
  local line value
  line=$(grep -E "^${key}=" "$env_path" | tail -n 1 || true)
  if [[ -z "$line" ]]; then
    print -r -- "$fallback"
    return
  fi
  value=${line#*=}
  value=${value%$'\r'}
  value=${value#\"}
  value=${value%\"}
  value=${value#\'}
  value=${value%\'}
  print -r -- "$value"
}

label=${LAUNCHD_LABEL:-$(read_env_value LAUNCHD_LABEL com.tinytrauma.instagram-saves-sync)}
hours_csv=${LAUNCHD_HOURS:-$(read_env_value LAUNCHD_HOURS 9,21)}
python_path="$repo_dir/.venv/bin/python"
plist_dir="$HOME/Library/LaunchAgents"
log_dir="$HOME/Library/Logs/tinytrauma"
plist_path="$plist_dir/$label.plist"

mkdir -p "$plist_dir" "$log_dir" "$repo_dir/.state"

if [[ ! -x "$python_path" ]]; then
  print -r -- "Creating virtualenv at $repo_dir/.venv"
  python3 -m venv "$repo_dir/.venv"
fi

"$python_path" -m pip install --upgrade pip
"$python_path" -m pip install -e "$repo_dir"

schedule_xml=""
for hour in ${(s:,:)hours_csv}; do
  hour=${hour//[[:space:]]/}
  if [[ -z "$hour" ]]; then
    continue
  fi
  if ! [[ "$hour" == <0-23> || "$hour" == <0-9> ]]; then
    print -u2 -r -- "Invalid hour in LAUNCHD_HOURS: $hour"
    exit 1
  fi
  schedule_xml+="  <dict>
    <key>Hour</key>
    <integer>$hour</integer>
    <key>Minute</key>
    <integer>0</integer>
  </dict>
"
done

if [[ -z "$schedule_xml" ]]; then
  print -u2 -r -- "LAUNCHD_HOURS did not contain any valid hours."
  exit 1
fi

cat > "$plist_path" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>$(xml_escape "$label")</string>

  <key>ProgramArguments</key>
  <array>
    <string>$(xml_escape "$python_path")</string>
    <string>-m</string>
    <string>tt_ig_saves_sync.sync</string>
    <string>--env</string>
    <string>$(xml_escape "$env_path")</string>
  </array>

  <key>WorkingDirectory</key>
  <string>$(xml_escape "$repo_dir")</string>

  <key>StartCalendarInterval</key>
  <array>
$schedule_xml  </array>

  <key>StandardOutPath</key>
  <string>$(xml_escape "$log_dir/instagram-saves-sync.out.log")</string>

  <key>StandardErrorPath</key>
  <string>$(xml_escape "$log_dir/instagram-saves-sync.err.log")</string>
</dict>
</plist>
PLIST

launchctl bootout "gui/$(id -u)" "$plist_path" >/dev/null 2>&1 || true
launchctl bootstrap "gui/$(id -u)" "$plist_path"
launchctl enable "gui/$(id -u)/$label"

print -r -- "Installed $label"
print -r -- "Plist: $plist_path"
print -r -- "Logs: $log_dir/instagram-saves-sync.out.log and .err.log"
print -r -- "Run now: launchctl kickstart -k gui/$(id -u)/$label"
