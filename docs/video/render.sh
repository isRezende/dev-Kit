#!/usr/bin/env bash
# Renderiza o vídeo explicativo do dev-squad (1920x1080, 30 fps).
#   ./render.sh                 # todas as cenas -> dev-squad-explainer.mp4
#   ./render.sh S06GitHubFlow   # só uma cena (depois rode sem argumentos para juntar)
# Requer: Python 3.12 com `manim` (pip install manim; no Linux, libpango1.0-dev) e ffmpeg.
set -Eeuo pipefail
cd "$(dirname "$0")"

MANIM="${MANIM:-manim}"
OUT="dev-squad-explainer.mp4"
MEDIA="$(pwd)/.media"
SCENES=(S01Intro S02Problem S03Kickoff S04StackMatrix S05Bootstrap S06GitHubFlow S07Delivery S08TeamGuardrails S09Start)
[[ $# -gt 0 ]] && SCENES=("$@")

for scene in "${SCENES[@]}"; do
  echo "renderizando ${scene}"
  "$MANIM" render --disable_caching -r 1920,1080 --frame_rate 30 --media_dir "$MEDIA" \
    --progress_bar none -v WARNING explainer.py "$scene"
done

dir="${MEDIA}/videos/explainer/1080p30"
list="$(mktemp)"
trap 'rm -f "$list"' EXIT
for scene in S01Intro S02Problem S03Kickoff S04StackMatrix S05Bootstrap S06GitHubFlow S07Delivery S08TeamGuardrails S09Start; do
  [[ -f "${dir}/${scene}.mp4" ]] || { echo "falta ${scene}.mp4: rode ./render.sh ${scene}"; exit 1; }
  printf "file '%s'\n" "${dir}/${scene}.mp4" >> "$list"
done
ffmpeg -v error -y -f concat -safe 0 -i "$list" -c copy -movflags +faststart "${OUT%.mp4}.tmp.mp4"
mv "${OUT%.mp4}.tmp.mp4" "$OUT"
echo "ok: $(pwd)/${OUT}"
