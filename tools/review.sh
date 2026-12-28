#!/bin/sh
# tools/review.sh <page.html> <name> '<state>' ['<state>' ...]
# Screenshots the page in each state (the part after # in its address) with headless Chrome,
# then joins them into one sheet: local/shots/<name>.png. Single shots: local/shots/<name>-<n>.png.
set -e
page=$(cd "$(dirname "$1")" && pwd)/$(basename "$1"); name=$2; shift 2
out=$(cd "$(dirname "$0")/.." && pwd)/local/shots; mkdir -p "$out"
chrome="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
n=0; files=""
for state in "$@"; do
  n=$((n + 1)); shot="$out/$name-$n.png"
  "$chrome" --headless=new --disable-gpu --hide-scrollbars --window-size=1600,1000 --virtual-time-budget=1200 \
    --screenshot="$shot" "file://$page#$state" >/dev/null 2>&1
  files="$files $shot"
done
cols=2; [ "$n" -eq 1 ] && cols=1
# shellcheck disable=SC2086
magick montage $files -tile ${cols}x -geometry 1000x625+6+6 -background '#30363d' "$out/$name.png"
echo "$out/$name.png"
