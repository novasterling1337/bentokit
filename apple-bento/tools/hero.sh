#!/usr/bin/env bash
# hero.sh <out.png> <w> <h> [word] [recipe] [wall_image] [--brand brand.json] [--focus-y 0.50] [--font "SF Pro"]
# Renders the Bento or carousel hero word in real SwiftUI Liquid Glass (.glassEffect) over a custom wallpaper
# image or a deterministic procedural studio backdrop, at exactly w x h pixels.
#
# Writes:
#   <out>.png            the hero (real .glassEffect capture via offscreen CARenderer)
#   <out>-noglass.png    the same frame without glass, pixel-registered
#   <out>-wall.png       the cropped/rendered wall alone (never upscaled)
#   <out>-proof.png      the 400 % rim refraction crop (no glass | real glass) via tools/glass_proof.py
#   <out>.json           placed geometry (ink box, cap middle, font), wall source, and recipe metadata
#
# Recipes:
#   glass-milky      (DEFAULT) single-pass Apple WWDC25 Liquid Glass (.regular, pure white tint 0.55, shadow 0, stack 1)
#   glass-refractive alias for glass-milky (smooth .regular white 0.55, zero chiseled .clear caustic creases)
#   glass-dark       dark appearance .regular glass (pure white tint 0.55, shadow 0, stack 1)
#   aurora | cobalt | ocean | dusk | sky | indigo | ember | forest | obsidian | graphite
#                    renders a procedural wall with bin/backdrop in that palette + Apple WWDC25 Liquid Glass
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
POS=()
BRAND=""
FOCUS_Y_ARG=""
FONT_ARG=""
WEIGHT_ARG=""
while [ $# -gt 0 ]; do
  case "$1" in
    --brand)   BRAND="$2"; shift 2 ;;
    --focus-y) FOCUS_Y_ARG="$2"; shift 2 ;;
    --font)    FONT_ARG="$2"; shift 2 ;;
    --weight)  WEIGHT_ARG="$2"; shift 2 ;;
    *)         POS+=("$1"); shift ;;
  esac
done

[ ${#POS[@]} -ge 3 ] || {
  echo "usage: hero.sh <out.png> <w> <h> [word] [recipe] [wall_image] [--brand brand.json] [--focus-y 0.50]" >&2
  exit 64
}

OUT="${POS[0]}"
W="${POS[1]}"
H="${POS[2]}"
WORD="${POS[3]:-}"
RECIPE="${POS[4]:-}"
WALL_OVERRIDE="${POS[5]:-}"

if [ -n "$BRAND" ]; then
  IFS=$'\t' read -r B_WORD B_RECIPE B_WALL B_FY B_FONT B_WT < <(python3 - "$ROOT/tools" "$BRAND" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
from brand_config import load_brand
b = load_brand(sys.argv[2])
a = b.get('assets', {})
t = b.get('typography', {})
def esc(v): return str(v or '').replace('\t', ' ').replace('\n', ' ')
print('\t'.join([
    esc(b.get('hero_word') or b.get('name') or 'MyApp'),
    esc(a.get('hero_recipe') or 'glass-refractive'),
    esc(a.get('hero_wallpaper') or ''),
    esc(a.get('hero_focus_y', 0.50)),
    esc(t.get('display') or 'SF Pro'),
    esc(t.get('hero_weight') or 'semibold'),
]))
PY
)
  WORD="${WORD:-$B_WORD}"
  RECIPE="${RECIPE:-$B_RECIPE}"
  WALL_OVERRIDE="${WALL_OVERRIDE:-$B_WALL}"
  FOCUS_Y_ARG="${FOCUS_Y_ARG:-$B_FY}"
  FONT_ARG="${FONT_ARG:-$B_FONT}"
  WEIGHT_ARG="${WEIGHT_ARG:-$B_WT}"
fi

WORD="${WORD:-MyApp}"
RECIPE="${RECIPE:-glass-refractive}"
WALL_FOCUS_Y="${FOCUS_Y_ARG:-0.50}"
WEIGHT="${WEIGHT_ARG:-semibold}"
BASE="${OUT%.png}"

# Auto-compile native binaries on first run
NEED=()
[ -x "$ROOT/bin/glassword" ] || NEED+=(glassword)
[ -x "$ROOT/bin/backdrop" ]  || NEED+=(backdrop)
if [ ${#NEED[@]} -gt 0 ]; then
  bash "$ROOT/tools/compile.sh" "${NEED[@]}"
fi

# Size font so word ink stays comfortably around ~55-68% of tile width (shrinking gracefully for longer names)
read -r WPT HPT FPT TRK < <(python3 - "$W" "$H" "$WORD" <<'PY'
import sys
w, h, word = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
k = min(w / 1500.0, h / 680.0)
len_factor = 1.0 if len(word) <= 8 else max(0.62, 8.2 / len(word))
fpt = round(136.0 * k * len_factor, 3)
trk = round(-1.5 * k * len_factor, 3)
print(w / 2.0, h / 2.0, fpt, trk)
PY
)

GLASS_ARGS=()
WALL_ARGS=()
WALL_IMG=""

case "$RECIPE" in
  glass-milky|milky|glass-refractive|refractive|glass-liquid|glass-clear|clear)
    WALL_ARGS=(aurora band=0.22 rim=0.65)
    GLASS_ARGS=("$WEIGHT" regular 0 0.55 0 1,1,1 0 "$TRK" --anchor cap --capmid 0.49)
    ;;
  glass-dark|dark)
    WALL_ARGS=(aurora band=0.22 rim=0.65 behind=0.8)
    GLASS_ARGS=("$WEIGHT" regular 0 0.55 0 1,1,1 0 "$TRK" --anchor cap --capmid 0.49 --scheme dark)
    ;;
  aurora|cobalt|ocean|teal|dusk|sky|indigo|ember|forest|obsidian|graphite)
    WALL_ARGS=("$RECIPE")
    GLASS_ARGS=("$WEIGHT" regular 0 0.55 0 1,1,1 0 "$TRK" --anchor cap --capmid 0.49)
    ;;
  *)
    echo "hero.sh: unknown recipe $RECIPE" >&2
    exit 64
    ;;
esac

if [ -n "$FONT_ARG" ]; then
  GLASS_ARGS+=(--font "$FONT_ARG")
fi

if [ -n "$WALL_OVERRIDE" ]; then
  WALL_IMG="$WALL_OVERRIDE"
fi

mkdir -p "$(dirname "$OUT")"

if [ -n "$WALL_IMG" ]; then
  [ -f "$WALL_IMG" ] || { echo "hero.sh: missing wallpaper $WALL_IMG" >&2; exit 66; }
  python3 - "$WALL_IMG" "$BASE-wall.png" "$W" "$H" "$WALL_FOCUS_Y" <<'PY'
import sys
from PIL import Image
src, out, w, h, fy = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), float(sys.argv[5])
im = Image.open(src).convert("RGB")
iw, ih = im.size
ar = w / h
if iw / ih > ar:
    ch = ih
    cw = ih * ar
else:
    cw = iw
    ch = iw / ar
if cw < w - 1 or ch < h - 1:
    raise SystemExit(f"hero.sh: wallpaper {src} ({iw}x{ih}) too small for {w}x{h} without upscaling")
cx = (iw - cw) * 0.5
cy = max(0.0, min(ih - ch, ih * fy - ch / 2))
im.crop((round(cx), round(cy), round(cx + cw), round(cy + ch))).resize((w, h), Image.LANCZOS).save(out)
PY
  WALL_DESC="$(basename "$WALL_IMG") (focus_y=$WALL_FOCUS_Y)"
else
  WALL_DESC="procedural:${WALL_ARGS[*]}"
  "$ROOT/bin/backdrop" "$BASE-wall.png" "$W" "$H" "${WALL_ARGS[@]}" >/dev/null
fi

"$ROOT/bin/glassword" "$BASE-wall.png" "$OUT" "$WPT" "$HPT" 2 "$WORD" "$FPT" "${GLASS_ARGS[@]}" \
  --noglass "$BASE-noglass.png" --info "$BASE.json"

python3 - "$BASE.json" "$RECIPE" "$WALL_DESC" "${GLASS_ARGS[*]}" <<'PY'
import json, sys
p = sys.argv[1]
j = json.load(open(p))
j.update({"recipe": sys.argv[2], "wall": sys.argv[3], "glass_args": sys.argv[4]})
json.dump(j, open(p, "w"), indent=1, sort_keys=True)
PY

if [ -f "$ROOT/tools/glass_proof.py" ]; then
  python3 "$ROOT/tools/glass_proof.py" "$OUT" "$BASE-noglass.png" "$BASE-proof.png"
fi
echo "hero.sh: $OUT ($W x $H, word '$WORD', recipe $RECIPE) + -noglass, -wall, -proof, .json"
