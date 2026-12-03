#!/usr/bin/env bash
# Download source clips from Google Drive.
# Usage: factory/fetch_drive.sh <dest_dir> <name>=<drive_file_id> [...]
set -euo pipefail
dest="$1"; shift
mkdir -p "$dest"
for pair in "$@"; do
  name="${pair%%=*}"; id="${pair#*=}"
  [ -s "$dest/$name" ] && { echo "skip $name"; continue; }
  echo "fetch $name"
  curl -sS -L -o "$dest/$name" "https://drive.usercontent.google.com/download?id=$id&export=download&confirm=t" &
done
wait
