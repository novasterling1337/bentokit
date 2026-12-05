#!/usr/bin/env bash
# hero.sh <out.png> <w> <h> [word] [recipe] [wall_image] [--brand brand.json] [--focus-y 0.50] [--font "SF Pro"]
#         [--svg mark.svg] [--primary #RRGGBB] [--secondary #RRGGBB] [--style STYLE] [--mood MOOD] [--seed N] [key=value ...]
# Renders the Bento or carousel hero wordmark (or custom SVG mark) in 1:1 Apple WWDC25 Liquid Glass
# over a custom wallpaper image or a deterministic procedural studio backdrop, at exactly w x h pixels.
#
# Optional env vars for brand-adaptive procedural wallpapers (when no custom wall_image is supplied):
#   HERO_PRIMARY=#RRGGBB     HERO_SECONDARY=#RRGGBB
#   HERO_STYLE=aurora|sheets|silk|prism|studio-horizon|mesh-flow|glass-folds|dusk-bloom
#   HERO_MOOD=vivid|light|deep|obsidian     HERO_SEED=<int>
#   HERO_BACKDROP_ARGS="key=val ..."
#
# Writes:
#   <out>.png            the hero (real .glassEffect capture via offscreen CARenderer)
#   <out>-noglass.png    the same frame without glass, pixel-registered
#   <out>-wall.png       the cropped/rendered wall alone (never upscaled)
#   <out>-proof.png      the 400 % rim refraction crop (no glass | real glass) via tools/glass_proof.py
#   <out>.json           placed geometry (ink box, cap middle, font), wall source, and recipe metadata
#
# Recipes:
#   glass-milky      (DEFAULT) single-pass Apple WWDC25 Liquid Glass (.regular, pure white tint 0.50, shadow 0, stack 1)
#   glass-apple      alias for glass-milky
#   glass-refractive alias for glass-milky (pure native .regular white 0.50, zero chiseled .clear creases or fake strokes)
#   glass-dark       obsidian/dark-wall luminous Liquid Glass (.regular white tint 0.48 in .aqua appearance, zero muddy gray)
#   glass-obsidian   alias for glass-dark
#   aurora | cobalt | ocean | teal | dusk | sky | indigo | ember | forest | obsidian | graphite
#                    renders a procedural wall with bin/backdrop in that palette + Apple WWDC25 Liquid Glass
#   brand | sheets | silk | prism | studio-horizon | mesh-flow | glass-folds | dusk-bloom
#                    renders a brand-adaptive OKLCH studio wall via bin/backdrop + Apple WWDC25 Liquid Glass
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
POS=()
EXTRA_KV=()
BRAND=""
FOCUS_Y_ARG=""
FONT_ARG=""
WEIGHT_ARG=""
SVG_ARG=""
PRIMARY_ARG=""
SECONDARY_ARG=""
STYLE_ARG=""
MOOD_ARG=""
SEED_ARG=""
while [ $# -gt 0 ]; do
  case "$1" in
    --brand)     BRAND="$2"; shift 2 ;;
    --focus-y)   FOCUS_Y_ARG="$2"; shift 2 ;;
    --font)      FONT_ARG="$2"; shift 2 ;;
    --weight)    WEIGHT_ARG="$2"; shift 2 ;;
    --svg)       SVG_ARG="$2"; shift 2 ;;
    --primary)   PRIMARY_ARG="$2"; shift 2 ;;
    --secondary) SECONDARY_ARG="$2"; shift 2 ;;
    --style)     STYLE_ARG="$2"; shift 2 ;;
    --mood)      MOOD_ARG="$2"; shift 2 ;;
    --seed)      SEED_ARG="$2"; shift 2 ;;
    *=*)         EXTRA_KV+=("$1"); shift ;;
    *)           POS+=("$1"); shift ;;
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

B_PRIMARY=""
B_SECONDARY=""
B_HERO_STYLE=""
B_HERO_MOOD=""
B_HERO_SEED=""
B_HERO_SVG=""

if [ -n "$BRAND" ]; then
  IFS=$'\t' read -r B_WORD B_RECIPE B_WALL B_FY B_FONT B_WT B_PRIMARY B_SECONDARY B_HERO_STYLE B_HERO_MOOD B_HERO_SEED B_HERO_SVG < <(python3 - "$ROOT/tools" "$BRAND" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
from brand_config import load_brand
b = load_brand(sys.argv[2])
a = b.get('assets', {})
bd = b.get('backdrop_defaults', {})
t = b.get('typography', {})
c = b.get('colors', {})
def esc(v): return str('' if v is None else v).replace('\t', ' ').replace('\n', ' ')
print('\t'.join([
    esc(b.get('hero_word') or b.get('name') or 'MyApp'),
    esc(a.get('hero_recipe') or 'glass-refractive'),
    esc(a.get('hero_wallpaper') or ''),
    esc(a.get('hero_focus_y', 0.50)),
    esc(t.get('display') or 'SF Pro'),
    esc(t.get('hero_weight') or 'semibold'),
    esc(c.get('primary') or ''),
    esc(c.get('secondary') or ''),
    esc(a.get('hero_style') or bd.get('style') or ''),
    esc(a.get('hero_mood') or bd.get('mood') or ''),
    esc(a.get('hero_seed') if a.get('hero_seed') is not None else ''),
    esc(a.get('hero_svg') or ''),
]))
PY
)
  WORD="${WORD:-$B_WORD}"
  RECIPE="${RECIPE:-$B_RECIPE}"
  WALL_OVERRIDE="${WALL_OVERRIDE:-$B_WALL}"
  FOCUS_Y_ARG="${FOCUS_Y_ARG:-$B_FY}"
  FONT_ARG="${FONT_ARG:-$B_FONT}"
  WEIGHT_ARG="${WEIGHT_ARG:-$B_WT}"
  SVG_ARG="${SVG_ARG:-$B_HERO_SVG}"
fi

WORD="${WORD:-MyApp}"
RECIPE="${RECIPE:-glass-refractive}"
WALL_FOCUS_Y="${FOCUS_Y_ARG:-0.50}"
WEIGHT="${WEIGHT_ARG:-semibold}"
BASE="${OUT%.png}"

PRIMARY_VAL="${PRIMARY_ARG:-${HERO_PRIMARY:-$B_PRIMARY}}"
SECONDARY_VAL="${SECONDARY_ARG:-${HERO_SECONDARY:-$B_SECONDARY}}"
STYLE_VAL="${STYLE_ARG:-${HERO_STYLE:-$B_HERO_STYLE}}"
MOOD_VAL="${MOOD_ARG:-${HERO_MOOD:-$B_HERO_MOOD}}"
SEED_VAL="${SEED_ARG:-${HERO_SEED:-$B_HERO_SEED}}"

HAS_BRAND_STYLE=0
if [ -n "$PRIMARY_VAL" ] || [ -n "$SECONDARY_VAL" ] || [ -n "$STYLE_VAL" ] || [ -n "$MOOD_VAL" ] || [ -n "$SEED_VAL" ]; then
  HAS_BRAND_STYLE=1
fi

# Auto-compile native binaries on first run
NEED=()
[ -x "$ROOT/bin/glassword" ] || NEED+=(glassword)
[ -x "$ROOT/bin/backdrop" ]  || NEED+=(backdrop)
if [ ${#NEED[@]} -gt 0 ]; then
  bash "$ROOT/tools/compile.sh" "${NEED[@]}"
fi

# Size font to Apple WWDC25 proportions (132pt cap height ~28% of hero height at 1500x680),
# expanding generously for single-character monograms (e.g. X / 𝕏) and keeping long words cleanly framed.
read -r WPT HPT FPT TRK ANCHOR_MODE < <(python3 - "$W" "$H" "$WORD" "$SVG_ARG" <<'PY'
import sys
w, h, word, svg = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3], sys.argv[4]
k = min(w / 1500.0, h / 680.0)
n = len(word.strip())
if svg or n == 1:
    # Single-char monogram or custom SVG mark: iconic ~56-62% hero height, geometric ink center
    fpt = round(256.0 * (h / 680.0), 3)
    trk = 0.0
    anchor = "ink"
else:
    # Match Apple macOS (132pt @ 1500x680) and scale smoothly for longer names or narrower carousel tiles
    ar_factor = min(1.0, (w / max(1.0, h)) / (1500.0 / 680.0) * 1.12)
    if n <= 6:
        len_factor = 1.0
    elif n <= 8:
        len_factor = min(1.0, 0.96 * ar_factor + 0.04) if (w / max(1.0, h)) < 2.0 else 0.98
    else:
        len_factor = max(0.62, 8.0 / n)
    fpt = round(132.0 * k * len_factor, 3)
    trk = round(-1.5 * k * len_factor, 3)
    anchor = "cap"
print(w / 2.0, h / 2.0, fpt, trk, anchor)
PY
)

GLASS_ARGS=()
WALL_ARGS=()
WALL_IMG=""

append_brand_wall_kv() {
  if [ -n "$PRIMARY_VAL" ];   then WALL_ARGS+=("primary=$PRIMARY_VAL"); fi
  if [ -n "$SECONDARY_VAL" ]; then WALL_ARGS+=("secondary=$SECONDARY_VAL"); fi
  if [ -n "$MOOD_VAL" ];      then WALL_ARGS+=("mood=$MOOD_VAL"); fi
  if [ -n "$SEED_VAL" ];      then WALL_ARGS+=("seed=$SEED_VAL"); fi
}

case "$RECIPE" in
  glass-milky|glass-apple|milky|glass-refractive|refractive|glass-liquid|glass-clear|clear)
    if [ "$HAS_BRAND_STYLE" -eq 1 ]; then
      EFF_STYLE="${STYLE_VAL:-aurora}"
      WALL_ARGS=(brand "style=$EFF_STYLE")
      append_brand_wall_kv
      if [ "$EFF_STYLE" = "aurora" ]; then
        WALL_ARGS+=(band=0.22 rim=0.65)
      fi
    else
      WALL_ARGS=(aurora band=0.22 rim=0.65)
    fi
    if [ "$MOOD_VAL" = "obsidian" ]; then
      GLASS_ARGS=("$WEIGHT" regular 0 0.48 0 1,1,1 0 "$TRK" --anchor "$ANCHOR_MODE" --capmid 0.495 --scheme obsidian)
    else
      GLASS_ARGS=("$WEIGHT" regular 0 0.50 0 1,1,1 0 "$TRK" --anchor "$ANCHOR_MODE" --capmid 0.495)
    fi
    ;;
  glass-dark|glass-obsidian|dark)
    if [ "$HAS_BRAND_STYLE" -eq 1 ]; then
      EFF_STYLE="${STYLE_VAL:-dusk-bloom}"
      EFF_MOOD="${MOOD_VAL:-obsidian}"
      WALL_ARGS=(brand "style=$EFF_STYLE" "mood=$EFF_MOOD")
      if [ -n "$PRIMARY_VAL" ];   then WALL_ARGS+=("primary=$PRIMARY_VAL"); fi
      if [ -n "$SECONDARY_VAL" ]; then WALL_ARGS+=("secondary=$SECONDARY_VAL"); fi
      if [ -n "$SEED_VAL" ];      then WALL_ARGS+=("seed=$SEED_VAL"); fi
      if [ "$EFF_STYLE" = "aurora" ]; then
        WALL_ARGS+=(band=0.22 rim=0.65 behind=0.8)
      fi
    else
      WALL_ARGS=(aurora band=0.22 rim=0.65 behind=0.8)
    fi
    GLASS_ARGS=("$WEIGHT" regular 0 0.48 0 1,1,1 0 "$TRK" --anchor "$ANCHOR_MODE" --capmid 0.495 --scheme obsidian)
    ;;
  brand|sheets|silk|prism|studio-horizon|mesh-flow|glass-folds|dusk-bloom)
    EFF_STYLE="$RECIPE"
    if [ "$RECIPE" = "brand" ]; then
      EFF_STYLE="${STYLE_VAL:-aurora}"
    fi
    WALL_ARGS=(brand "style=$EFF_STYLE")
    append_brand_wall_kv
    if [ "$EFF_STYLE" = "aurora" ]; then
      WALL_ARGS+=(band=0.22 rim=0.65)
    fi
    if [ "$MOOD_VAL" = "obsidian" ]; then
      GLASS_ARGS=("$WEIGHT" regular 0 0.48 0 1,1,1 0 "$TRK" --anchor "$ANCHOR_MODE" --capmid 0.495 --scheme obsidian)
    else
      GLASS_ARGS=("$WEIGHT" regular 0 0.50 0 1,1,1 0 "$TRK" --anchor "$ANCHOR_MODE" --capmid 0.495)
    fi
    ;;
  aurora|cobalt|ocean|teal|dusk|sky|indigo|ember|forest|obsidian|graphite)
    WALL_ARGS=("$RECIPE")
    if [ "$HAS_BRAND_STYLE" -eq 1 ]; then
      if [ -n "$STYLE_VAL" ]; then WALL_ARGS+=("style=$STYLE_VAL"); fi
      append_brand_wall_kv
    fi
    if [ "$RECIPE" = "obsidian" ] || [ "$RECIPE" = "graphite" ] || [ "$MOOD_VAL" = "obsidian" ]; then
      GLASS_ARGS=("$WEIGHT" regular 0 0.48 0 1,1,1 0 "$TRK" --anchor "$ANCHOR_MODE" --capmid 0.495 --scheme obsidian)
    else
      GLASS_ARGS=("$WEIGHT" regular 0 0.50 0 1,1,1 0 "$TRK" --anchor "$ANCHOR_MODE" --capmid 0.495)
    fi
    ;;
  *)
    echo "hero.sh: unknown recipe $RECIPE" >&2
    exit 64
    ;;
esac

if [ -n "${HERO_BACKDROP_ARGS:-}" ]; then
  # shellcheck disable=SC2206
  ENV_KV=($HERO_BACKDROP_ARGS)
  WALL_ARGS+=("${ENV_KV[@]}")
fi
if [ ${#EXTRA_KV[@]} -gt 0 ]; then
  WALL_ARGS+=("${EXTRA_KV[@]}")
fi

if [ -n "$FONT_ARG" ]; then
  GLASS_ARGS+=(--font "$FONT_ARG")
fi
if [ -n "$SVG_ARG" ]; then
  GLASS_ARGS+=(--svg "$SVG_ARG")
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
