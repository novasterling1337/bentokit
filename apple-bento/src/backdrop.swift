// backdrop: pure-math deterministic procedural studio walls for Apple Bento v3/v4.
// Generates curved translucent layered sheet walls, brand-adaptive OKLCH studio wallpapers,
// and soft optical gradients with zero banding.
//
// usage: backdrop <out.png> <w> <h> [palette|brand|style] [key=value ...]
//
// Legacy palettes (100% backwards-compatible):
//   aurora     (default) curved diagonal glass fold, light band above hero, deep cobalt behind the word
//   cobalt     layered curved sheets in cobalt/cerulean tones
//   ocean      layered curved sheets in teal/aqua tones
//   teal       alias for ocean
//   dusk       layered curved sheets in violet/plum tones
//   sky        layered curved sheets in airy ice-blue tones
//   indigo     layered curved sheets in deep indigo tones
//   ember      layered curved sheets in warm coral/amber tones
//   forest     layered curved sheets in emerald/pine tones
//   obsidian   dark luminous studio gradient
//   graphite   brushed titanium studio gradient
//
// Brand-adaptive studio styles (palette=brand|custom|<style>, or any palette with primary=/style=/mood=/seed=):
//   style=aurora | sheets | silk | prism | studio-horizon | mesh-flow | glass-folds | dusk-bloom
//   primary=#RRGGBB  [secondary=#RRGGBB] [accent=#RRGGBB] [dark=#RRGGBB] [colors=#c1,#c2,...]
//   mood=vivid|light|deep|obsidian   (default: vivid)
//   seed=<int>                       (default: 0, shifts curve phase/angle/ribbon geometry deterministically)
//
// Tunable key=value args for `aurora`:
//   band=0.30 bandslope=0.07 fold=0.43 lean=0.62 behind=0.5 rim=1 hills=1 grain=1
import Foundation
import CoreGraphics
import ImageIO

let a = CommandLine.arguments
guard a.count >= 4, let W = Int(a[2]), let H = Int(a[3]), W > 0, H > 0 else {
    FileHandle.standardError.write("usage: backdrop <out.png> <w> <h> [palette|brand|style] [key=value ...]\n".data(using: .utf8)!)
    exit(64)
}
let out = a[1]
let palette = a.count > 4 && !a[4].contains("=") ? a[4] : "aurora"
var kv: [String: Double] = [:]
var sv: [String: String] = [:]
for s in a.dropFirst(4) where s.contains("=") {
    let p = s.split(separator: "=", maxSplits: 1)
    if p.count == 2 {
        let key = String(p[0])
        let val = String(p[1])
        sv[key] = val
        if let v = Double(val) { kv[key] = v }
    }
}
func K(_ k: String, _ d: Double) -> Double { kv[k] ?? d }
func S(_ k: String, _ d: String = "") -> String { sv[k] ?? d }

typealias V3 = (Double, Double, Double)
@inline(__always) func c(_ r: Double, _ g: Double, _ b: Double) -> V3 { (r / 255, g / 255, b / 255) }
@inline(__always) func mix(_ p: V3, _ q: V3, _ t: Double) -> V3 { (p.0 + (q.0 - p.0) * t, p.1 + (q.1 - p.1) * t, p.2 + (q.2 - p.2) * t) }
@inline(__always) func ss(_ e0: Double, _ e1: Double, _ x: Double) -> Double { let t = min(1, max(0, (x - e0) / (e1 - e0))); return t * t * (3 - 2 * t) }
@inline(__always) func clamp(_ x: Double) -> Double { min(1, max(0, x)) }
@inline(__always) func g2(_ x: Double) -> Double { exp(-x * x) }
@inline(__always) func hash(_ x: Int, _ y: Int) -> Double {
    var h = UInt32(truncatingIfNeeded: x &* 374761393 &+ y &* 668265263)
    h = (h ^ (h >> 13)) &* 1274126177
    h = h ^ (h >> 16)
    return Double(h & 0xFFFF) / 65535.0
}

func parseHex(_ raw: String) -> V3? {
    var s = raw.trimmingCharacters(in: .whitespacesAndNewlines)
    if s.hasPrefix("#") { s.removeFirst() }
    if s.count == 8 { s = String(s.prefix(6)) }
    guard s.count == 6, let i = Int(s, radix: 16) else { return nil }
    return (Double((i >> 16) & 255) / 255.0, Double((i >> 8) & 255) / 255.0, Double(i & 255) / 255.0)
}

// MARK: - Perceptual OKLCH color science (exact sRGB <-> Linear <-> OKLab <-> OKLCH)

@inline(__always) func srgbToLinear(_ x: Double) -> Double {
    let v = clamp(x)
    return v <= 0.04045 ? (v / 12.92) : pow((v + 0.055) / 1.055, 2.4)
}
@inline(__always) func linearToSrgb(_ x: Double) -> Double {
    let v = max(0.0, x)
    return v <= 0.0031308 ? (12.92 * v) : (1.055 * pow(v, 1.0 / 2.4) - 0.055)
}

struct OKLCH {
    var L: Double // 0..1
    var C: Double // >= 0
    var H: Double // radians 0..<2pi
}

func srgbToOklch(_ rgb: V3) -> OKLCH {
    let r = srgbToLinear(rgb.0), g = srgbToLinear(rgb.1), b = srgbToLinear(rgb.2)
    let l = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    let m = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    let s = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b
    let l_ = cbrt(max(0.0, l)), m_ = cbrt(max(0.0, m)), s_ = cbrt(max(0.0, s))
    let L = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    let A = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    let B = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    let C = hypot(A, B)
    var H = atan2(B, A)
    if H < 0 { H += 2.0 * .pi }
    return OKLCH(L: L, C: C, H: H)
}

func oklchToLinear(_ L: Double, _ C: Double, _ H: Double) -> V3 {
    let A = C * cos(H), B = C * sin(H)
    let l_ = L + 0.3963377774 * A + 0.2158037573 * B
    let m_ = L - 0.1055613458 * A - 0.0638541728 * B
    let s_ = L - 0.0894841775 * A - 1.2914855480 * B
    let l = l_ * l_ * l_, m = m_ * m_ * m_, s = s_ * s_ * s_
    let r = +4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
    let g = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
    let b = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s
    return (r, g, b)
}

@inline(__always) func inGamut(_ lin: V3) -> Bool {
    lin.0 >= -1e-6 && lin.0 <= 1.0 + 1e-6 &&
    lin.1 >= -1e-6 && lin.1 <= 1.0 + 1e-6 &&
    lin.2 >= -1e-6 && lin.2 <= 1.0 + 1e-6
}

/// Converts OKLCH to sRGB with exact perceptual chroma clamping (preserves hue & lightness cleanly).
func oklchToSrgb(_ L: Double, _ C: Double, _ H: Double) -> V3 {
    let lc = clamp(L)
    let lin = oklchToLinear(lc, max(0.0, C), H)
    if inGamut(lin) {
        return (clamp(linearToSrgb(lin.0)), clamp(linearToSrgb(lin.1)), clamp(linearToSrgb(lin.2)))
    }
    var lo = 0.0, hi = max(0.0, C)
    for _ in 0..<14 {
        let mid = 0.5 * (lo + hi)
        if inGamut(oklchToLinear(lc, mid, H)) { lo = mid } else { hi = mid }
    }
    let best = oklchToLinear(lc, lo, H)
    return (clamp(linearToSrgb(best.0)), clamp(linearToSrgb(best.1)), clamp(linearToSrgb(best.2)))
}

func lerpHue(_ h1: Double, _ h2: Double, _ t: Double) -> Double {
    var diff = (h2 - h1).truncatingRemainder(dividingBy: 2.0 * .pi)
    if diff > .pi { diff -= 2.0 * .pi }
    if diff < -.pi { diff += 2.0 * .pi }
    var out = h1 + diff * t
    if out < 0 { out += 2.0 * .pi }
    if out >= 2.0 * .pi { out -= 2.0 * .pi }
    return out
}

struct BrandRamp {
    // 9 tonal stops from luminous highlight to deep shadow
    var ice: V3
    var pale: V3
    var light: V3
    var mid: V3
    var core: V3
    var azure: V3
    var royal: V3
    var deep: V3
    var night: V3
    // Secondary / accent companions for optical depth & chromatic dispersion
    var secLight: V3
    var secCore: V3
    var secDeep: V3
    var accent: V3
    var mood: String
}

func synthesizeBrandRamp(primaryHex: String?, secondaryHex: String?, accentHex: String?, darkHex: String?,
                         customColors: [V3], mood: String) -> BrandRamp {
    let m = mood.lowercased()
    if customColors.count >= 2 {
        func sampleCustom(_ t: Double) -> V3 {
            let pos = clamp(t) * Double(customColors.count - 1)
            let i0 = min(customColors.count - 1, Int(floor(pos)))
            let i1 = min(customColors.count - 1, i0 + 1)
            return mix(customColors[i0], customColors[i1], pos - Double(i0))
        }
        let sorted = customColors.sorted { srgbToOklch($0).L > srgbToOklch($1).L }
        func sampleSorted(_ t: Double) -> V3 {
            let pos = clamp(t) * Double(sorted.count - 1)
            let i0 = min(sorted.count - 1, Int(floor(pos)))
            let i1 = min(sorted.count - 1, i0 + 1)
            return mix(sorted[i0], sorted[i1], pos - Double(i0))
        }
        let white = c(255, 255, 255)
        let darkStop = darkHex.flatMap(parseHex) ?? mix(sampleSorted(1.0), c(6, 8, 14), m == "obsidian" ? 0.75 : 0.35)
        let ice = mix(sampleSorted(0.0), white, m == "obsidian" ? 0.25 : 0.65)
        let pale = mix(sampleSorted(0.08), white, m == "obsidian" ? 0.12 : 0.35)
        let light = sampleSorted(0.18)
        let mid = sampleSorted(0.35)
        let core = sampleSorted(0.50)
        let azure = sampleSorted(0.65)
        let royal = sampleSorted(0.80)
        let deep = mix(sampleSorted(0.92), darkStop, 0.45)
        let night = darkStop
        let sec = secondaryHex.flatMap(parseHex) ?? sampleCustom(0.65)
        let secO = srgbToOklch(sec)
        return BrandRamp(
            ice: ice, pale: pale, light: light, mid: mid, core: core, azure: azure, royal: royal, deep: deep, night: night,
            secLight: oklchToSrgb(min(0.90, secO.L + 0.18), secO.C * 0.78, secO.H),
            secCore: sec,
            secDeep: oklchToSrgb(max(0.16, secO.L - 0.22), secO.C * 0.85, secO.H),
            accent: accentHex.flatMap(parseHex) ?? sampleCustom(0.35),
            mood: m
        )
    }

    let primaryRGB = primaryHex.flatMap(parseHex) ?? c(37, 99, 235)
    let p = srgbToOklch(primaryRGB)
    let deg2rad = Double.pi / 180.0
    let pDeg = p.H * 180.0 / .pi

    // Hue-aware perceptual shadow cooling / highlight lifting so amber/gold turns rich sunset-ruby
    // instead of muddy brown, emerald deepens to pine-teal, and blue deepens to rich sapphire.
    let shadowDriftRad: Double
    let highlightDriftRad: Double
    if pDeg >= 25.0 && pDeg < 115.0 {
        shadowDriftRad = -18.0 * deg2rad
        highlightDriftRad = 12.0 * deg2rad
    } else if pDeg >= 115.0 && pDeg < 215.0 {
        shadowDriftRad = 16.0 * deg2rad
        highlightDriftRad = -10.0 * deg2rad
    } else {
        shadowDriftRad = 10.0 * deg2rad
        highlightDriftRad = -10.0 * deg2rad
    }

    let secO: OKLCH
    if let sHex = secondaryHex, let sRGB = parseHex(sHex) {
        secO = srgbToOklch(sRGB)
    } else {
        let defaultRot = (pDeg >= 25.0 && pDeg < 115.0) ? -22.0 * deg2rad : 22.0 * deg2rad
        secO = OKLCH(L: p.L, C: max(p.C * 0.94, 0.08), H: (p.H + defaultRot + 2.0 * .pi).truncatingRemainder(dividingBy: 2.0 * .pi))
    }

    let baseC = p.C < 0.025 ? p.C : max(p.C, 0.15)
    let lumProfile: [Double]
    let chrProfile: [Double]
    switch m {
    case "light":
        lumProfile = [0.975, 0.945, 0.905, 0.860, 0.815, 0.765, 0.715, 0.655, 0.575]
        chrProfile = [0.14,  0.26,  0.42,  0.56,  0.68,  0.66,  0.60,  0.50,  0.38]
    case "deep":
        lumProfile = [0.680, 0.575, 0.490, 0.415, 0.350, 0.285, 0.225, 0.165, 0.105]
        chrProfile = [0.44,  0.68,  0.86,  0.96,  1.00,  0.94,  0.84,  0.68,  0.46]
    case "obsidian":
        // Rich tinted near-black canvas (L=0.055..0.14) with glowing brand specular ridges
        lumProfile = [0.840, 0.680, 0.520, 0.360, 0.240, 0.160, 0.118, 0.082, 0.054]
        chrProfile = [0.42,  0.76,  0.98,  1.06,  0.96,  0.62,  0.36,  0.22,  0.14]
    default: // "vivid" (Apple keynote vibrancy, calibrated for crisp white Liquid Glass legibility)
        lumProfile = [0.935, 0.855, 0.755, 0.660, 0.565, 0.475, 0.385, 0.280, 0.175]
        chrProfile = [0.22,  0.46,  0.72,  0.94,  1.04,  1.02,  0.94,  0.78,  0.54]
    }

    let hueOffsets: [Double] = [
        highlightDriftRad * 1.00,
        highlightDriftRad * 0.75,
        highlightDriftRad * 0.45,
        highlightDriftRad * 0.15,
        0.0,
        shadowDriftRad * 0.30,
        shadowDriftRad * 0.60,
        shadowDriftRad * 0.85,
        shadowDriftRad * 1.10,
    ]

    var stops: [V3] = []
    for i in 0..<9 {
        let h = (p.H + hueOffsets[i] + 2.0 * .pi).truncatingRemainder(dividingBy: 2.0 * .pi)
        let cVal = baseC * chrProfile[i]
        stops.append(oklchToSrgb(lumProfile[i], cVal, h))
    }

    if let dHex = darkHex, let dRGB = parseHex(dHex) {
        stops[8] = dRGB
        stops[7] = mix(stops[7], dRGB, 0.42)
    }

    let secLBoost = m == "light" ? 0.88 : (m == "obsidian" ? 0.62 : 0.76)
    let secLMid   = m == "light" ? 0.80 : (m == "obsidian" ? 0.34 : 0.58)
    let secLDeep  = m == "light" ? 0.66 : (m == "obsidian" ? 0.12 : 0.32)
    let secC = max(secO.C, baseC * 0.88)
    let secLight = oklchToSrgb(secLBoost, secC * (m == "light" ? 0.55 : 0.80), secO.H)
    let secCore  = oklchToSrgb(secLMid,   secC * (m == "light" ? 0.68 : 1.00), secO.H)
    let secDeep  = oklchToSrgb(secLDeep,  secC * (m == "obsidian" ? 0.45 : 0.82), (secO.H + shadowDriftRad * 0.5 + 2.0 * .pi).truncatingRemainder(dividingBy: 2.0 * .pi))
    let accent: V3
    if let aHex = accentHex, let aRGB = parseHex(aHex) {
        accent = aRGB
    } else {
        accent = oklchToSrgb(m == "light" ? 0.84 : 0.72, secC * 0.95, lerpHue(p.H, secO.H, 0.75))
    }

    return BrandRamp(
        ice: stops[0], pale: stops[1], light: stops[2], mid: stops[3], core: stops[4],
        azure: stops[5], royal: stops[6], deep: stops[7], night: stops[8],
        secLight: secLight, secCore: secCore, secDeep: secDeep, accent: accent, mood: m
    )
}

var buf = [UInt8](repeating: 255, count: W * H * 4)
@inline(__always) func put(_ px: Int, _ py: Int, _ col: V3, _ g: Double) {
    let i = (py * W + px) * 4
    buf[i] = UInt8(clamp(col.0 + g) * 255 + 0.5)
    buf[i + 1] = UInt8(clamp(col.1 + g) * 255 + 0.5)
    buf[i + 2] = UInt8(clamp(col.2 + g) * 255 + 0.5)
    buf[i + 3] = 255
}
let ar = Double(W) / Double(H)

struct Sheet {
    var cx, cy, rx, ry, rot: Double
    var edge: V3, core: V3
    var depth, alpha, rim, rimW, shadow, shadowW: Double
    var feather: Double = 0.0012
}
@inline(__always) func sd(_ s: Sheet, _ x: Double, _ y: Double) -> Double {
    let dx = x - s.cx, dy = y - s.cy
    let cr = cos(s.rot), sr = sin(s.rot)
    let px = dx * cr + dy * sr, py = -dx * sr + dy * cr
    let k = sqrt((px * px) / (s.rx * s.rx) + (py * py) / (s.ry * s.ry))
    let gx = px / (s.rx * s.rx * max(k, 1e-6)), gy = py / (s.ry * s.ry * max(k, 1e-6))
    return (k - 1) / max(sqrt(gx * gx + gy * gy), 1e-6)
}

// [light, mid, core, ice, deep, night]
let sheetPalettes: [String: [V3]] = [
    "cobalt":  [c(129, 197, 255), c(97, 167, 255), c(41, 130, 255), c(206, 236, 255), c(18, 70, 205), c(9, 34, 120)],
    "ocean":   [c(120, 232, 222), c(64, 200, 196), c(18, 150, 160), c(205, 250, 244), c(10, 92, 112), c(6, 44, 62)],
    "teal":    [c(120, 232, 222), c(64, 200, 196), c(18, 150, 160), c(205, 250, 244), c(10, 92, 112), c(6, 44, 62)],
    "dusk":    [c(224, 166, 246), c(174, 112, 236), c(114, 64, 214), c(246, 218, 255), c(60, 28, 142), c(24, 12, 68)],
    "sky":     [c(196, 228, 255), c(160, 206, 252), c(110, 172, 240), c(236, 246, 255), c(64, 126, 210), c(36, 78, 150)],
    "indigo":  [c(144, 168, 255), c(96, 120, 246), c(50, 74, 216), c(216, 226, 255), c(24, 38, 148), c(10, 16, 76)],
    "ember":   [c(255, 196, 150), c(248, 138, 92), c(216, 76, 56), c(255, 232, 214), c(146, 36, 36), c(72, 16, 22)],
    "forest":  [c(138, 232, 186), c(68, 196, 140), c(22, 142, 98), c(216, 250, 232), c(12, 86, 62), c(6, 42, 32)],
]

let legacyPrimaryHex: [String: String] = [
    "aurora": "#2982FF", "cobalt": "#2982FF", "ocean": "#1296A0", "teal": "#1296A0",
    "dusk": "#7240D6", "sky": "#6EACF0", "indigo": "#324AD8", "ember": "#D84C38",
    "forest": "#168E62", "obsidian": "#3E4A6C", "graphite": "#767C8A"
]

// MARK: - Legacy renderers (100% unchanged when no brand/style/mood/seed overrides)

func sheetWall(_ pal: [V3]) {
    let cyan = pal[0], sky = pal[1], cer = pal[2], ice = pal[3], deep = pal[4], night = pal[5], white = c(255, 255, 255)
    let sheets: [Sheet] = [
        Sheet(cx: ar / 2 + 0.35, cy: 0.478 - 2.6, rx: 3.6, ry: 2.6, rot: 0.035, edge: mix(ice, cyan, 0.35), core: mix(cyan, sky, 0.55), depth: 0.28, alpha: 0.88, rim: 0.14, rimW: 0.030, shadow: 0.14, shadowW: 0.07, feather: 0.010),
        Sheet(cx: ar / 2 - 0.40, cy: 0.538 + 3.0, rx: 3.8, ry: 3.0, rot: 0.03, edge: mix(sky, cer, 0.30), core: mix(cer, deep, 0.55), depth: 0.30, alpha: 0.92, rim: 0.14, rimW: 0.020, shadow: 0.0, shadowW: 0.05, feather: 0.004),
        Sheet(cx: ar / 2 + 0.9, cy: 0.72 + 1.6, rx: 2.0, ry: 1.6, rot: -0.15, edge: mix(sky, cer, 0.5), core: deep, depth: 0.3, alpha: 0.5, rim: 0.15, rimW: 0.014, shadow: 0.0, shadowW: 0.05, feather: 0.0015),
    ]
    let base0 = mix(cer, deep, 0.2)
    for py in 0..<H {
        let y = (Double(py) + 0.5) / Double(H)
        for px in 0..<W {
            let x = (Double(px) + 0.5) / Double(H)
            var col = mix(mix(cer, base0, ss(0.0, 0.6, y)), deep, ss(0.3, 1.0, y + 0.15 * x / ar))
            let gx = (x - 0.62 * ar) / 0.55, gy = (y - 0.47) / 0.22
            col = mix(col, mix(sky, cyan, 0.35), 0.10 * exp(-(gx * gx + gy * gy)))
            for s in sheets {
                let d = sd(s, x, y)
                if d > 0 && s.shadow > 0 {
                    col = mix(col, night, s.shadow * exp(-pow((d - s.shadowW * 0.35) / s.shadowW, 2)) * ss(0.0, 0.01, d))
                }
                if d < s.feather {
                    let inner = -d
                    var body = mix(s.edge, s.core, ss(0.0, s.depth, inner))
                    body = mix(body, deep, 0.34 * exp(-pow((inner - 0.055) / 0.040, 2)))
                    body = mix(body, mix(cyan, white, 0.5), 0.18 * exp(-pow((inner - 0.17) / 0.08, 2)) * (0.6 + 0.4 * sin(x * 2.3 + y * 1.7)))
                    body = mix(body, cer, 0.16 * (0.5 + 0.5 * sin(x * 1.6 - y * 2.4 + 1.1)))
                    body = mix(body, white, s.rim * exp(-pow(inner / s.rimW, 2)))
                    body = mix(body, white, 0.60 * s.rim * exp(-pow(inner / 0.0022, 2)))
                    let cover = ss(s.feather, -s.feather, d) * s.alpha
                    col = mix(col, body, cover)
                }
            }
            let g = (hash(px, py) - 0.5) * 3.2 / 255 + (hash(px / 2, py / 2 + 7919) - 0.5) * 1.6 / 255
            put(px, py, col, g)
        }
    }
}

func obsidian() {
    let topCol = c(28, 32, 44), midCol = c(14, 16, 23), botCol = c(7, 8, 12), sheen = c(62, 74, 108)
    for py in 0..<H {
        let v = (Double(py) + 0.5) / Double(H)
        for px in 0..<W {
            let u = (Double(px) + 0.5) / Double(W)
            var col = mix(topCol, midCol, ss(0.0, 0.55, v))
            col = mix(col, botCol, ss(0.45, 1.0, v))
            col = mix(col, sheen, 0.22 * exp(-(pow((u - 0.5) / 0.42, 2) + pow((v - 0.12) / 0.46, 2))))
            put(px, py, col, (hash(px, py) - 0.5) * 2.2 / 255.0)
        }
    }
}

func graphite() {
    let topCol = c(76, 80, 90), botCol = c(24, 26, 32), sheen = c(118, 124, 138)
    for py in 0..<H {
        let v = (Double(py) + 0.5) / Double(H)
        for px in 0..<W {
            let u = (Double(px) + 0.5) / Double(W)
            var col = mix(topCol, botCol, pow(v, 0.92))
            col = mix(col, sheen, 0.34 * exp(-(pow((u - 0.50) / 0.46, 2) + pow((v - 0.06) / 0.36, 2))))
            col = mix(col, sheen, 0.08 * exp(-pow(((u * 0.7 + v * 0.6) - 0.58) / 0.22, 2)))
            put(px, py, col, (hash(px, py) - 0.5) * 2.2 / 255.0)
        }
    }
}

func aurora() {
    let band = K("band", 0.24), bandSlope = K("bandslope", 0.07), fold = K("fold", 0.43), lean = K("lean", 0.62)
    let behind = K("behind", 0.55), rimK = K("rim", 0.65), hillsK = K("hills", 1.0), grainK = K("grain", 1.0)
    let ice = c(232, 244, 255), pale = c(190, 225, 255), cyan = c(129, 197, 255), sky = c(97, 167, 255)
    let cer = c(41, 130, 255), azure = c(22, 116, 236), royal = c(14, 80, 222), deep = c(8, 50, 180), night = c(4, 28, 120)
    let white = c(255, 255, 255)
    let lw = Double(W), lh = Double(H)
    let bow = -0.035
    func foldU(_ v: Double) -> Double { fold + lean * (0.49 - v) + bow * sin(.pi * v) - bow * sin(.pi * 0.49) }
    for py in 0..<H {
        let v = (Double(py) + 0.5) / lh
        let uf = foldU(v)
        let dudv = -lean + bow * .pi * cos(.pi * v)
        let nlen = sqrt(1 + pow(dudv * lw / lh, 2))
        for px in 0..<W {
            let u = (Double(px) + 0.5) / lw
            let dpx = (u - uf) * lw / nlen * (1500.0 / lw)
            let side = ss(-1.1, 1.1, dpx)

            let bandEdge = band + bandSlope * ss(0.0, max(uf, 0.05), u) + 0.018 * sin(u * 7.0 + 0.6)
            var left = mix(ice, pale, ss(0.0, 0.9, u * 0.9 + v * 0.6))
            left = mix(left, white, 0.30 * g2((u - 0.18) / 0.30) * g2((v - 0.06) / 0.20))
            left = mix(left, mix(pale, cyan, 0.45), 0.35 * ss(uf - 0.30, uf, u))
            var lower = mix(azure, mix(royal, deep, behind * 0.6), ss(0.40, 0.95, v))
            lower = mix(lower, mix(royal, deep, 0.5), 0.40 * g2((v - (bandEdge + 0.065)) / 0.045))
            let crest = bandEdge + 0.17 + 0.045 * sin(u * 6.2 + 0.4)
            lower = mix(lower, mix(cer, sky, 0.30), 0.42 * hillsK * g2((v - crest) / 0.055))
            lower = mix(lower, mix(royal, deep, 0.55), 0.36 * hillsK * g2((v - (crest + 0.15)) / 0.07))
            lower = mix(lower, mix(cer, azure, 0.5), 0.22 * hillsK * g2((v - (crest + 0.30 + 0.03 * cos(u * 5.0))) / 0.06))
            lower = mix(lower, mix(azure, royal, 0.5 + 0.5 * behind), 0.30 * g2((v - 0.50) / 0.14))
            let bandMask = ss(bandEdge - 0.075, bandEdge + 0.045, v)
            var leftCol = mix(left, lower, bandMask)
            leftCol = mix(leftCol, mix(royal, deep, 0.5), 0.22 * g2((dpx + 10) / 16) * (1 - side))

            var right = mix(royal, deep, ss(0.0, 0.5, (u - uf) * 1.4 + v * 0.35))
            right = mix(right, night, 0.55 * ss(0.55, 1.05, v * 0.75 + (u - uf) * 0.35))
            let w1 = g2((v - (0.24 - 0.30 * (u - 0.62) + 0.03 * sin(u * 6.0))) / 0.15)
            right = mix(right, mix(sky, cer, 0.45), 0.55 * w1)
            let w2 = g2((v - (0.80 - 0.18 * (u - 0.70))) / 0.18)
            right = mix(right, mix(azure, cer, 0.5), 0.40 * w2)
            right = mix(right, mix(royal, deep, 0.4 + 0.6 * behind), 0.28 * g2((v - 0.52) / 0.12))
            right = mix(right, mix(pale, cyan, 0.55), 0.50 * g2((dpx - 30) / 70) * ss(0.40, 0.02, v))
            right = mix(right, mix(cyan, pale, 0.4), 0.45 * rimK * g2((dpx - 6) / 9))
            right = mix(right, deep, 0.30 * g2((dpx - 26) / 16))

            var col = mix(leftCol, right, side)
            col = mix(col, mix(pale, white, 0.6), 0.62 * rimK * g2(dpx / 1.3))
            col = mix(col, mix(cyan, white, 0.3), 0.22 * rimK * g2(dpx / 6.0))
            let vig = exp(-(pow((u - 0.5) / 0.80, 2) + pow((v - 0.5) / 0.78, 2)))
            col = mix(mix(col, night, 0.14), col, vig)
            let g = ((hash(px, py) - 0.5) * 2.4 / 255.0 + (hash(px / 2, py / 2 + 7919) - 0.5) * 1.2 / 255.0) * grainK
            put(px, py, col, g)
        }
    }
}

// MARK: - 8 Brand-Adaptive Apple-Grade Studio Wallpaper Geometries

@inline(__always) func microGrain(_ px: Int, _ py: Int, _ grainK: Double) -> Double {
    ((hash(px, py) - 0.5) * 2.4 / 255.0 + (hash(px / 2, py / 2 + 7919) - 0.5) * 1.2 / 255.0) * grainK
}

/// 1. aurora: WWDC diagonal bowed glass fold driven by BrandRamp + seed phase variation.
func auroraBrand(_ r: BrandRamp, _ seed: Double) {
    let sp = seed * 1.37
    let band = K("band", 0.24 + 0.03 * sin(sp))
    let bandSlope = K("bandslope", 0.07)
    let fold = K("fold", 0.43 + 0.05 * cos(sp * 0.85))
    let lean = K("lean", 0.62 + 0.08 * sin(sp * 0.6))
    let behind = K("behind", 0.55)
    let rimK = K("rim", r.mood == "obsidian" ? 0.80 : 0.65)
    let hillsK = K("hills", 1.0)
    let grainK = K("grain", 1.0)

    let white = c(255, 255, 255)
    let isObs = (r.mood == "obsidian")
    let ice = isObs ? r.royal : r.ice
    let pale = isObs ? r.core : r.pale
    let cyan = isObs ? r.mid : r.light
    let sky = isObs ? r.secCore : r.mid
    let cer = r.core
    let azure = r.azure
    let royal = r.royal
    let deep = r.deep
    let night = r.night

    let lw = Double(W), lh = Double(H)
    let bow = -0.035 - 0.012 * cos(sp)
    func foldU(_ v: Double) -> Double { fold + lean * (0.49 - v) + bow * sin(.pi * v) - bow * sin(.pi * 0.49) }

    for py in 0..<H {
        let v = (Double(py) + 0.5) / lh
        let uf = foldU(v)
        let dudv = -lean + bow * .pi * cos(.pi * v)
        let nlen = sqrt(1 + pow(dudv * lw / lh, 2))
        for px in 0..<W {
            let u = (Double(px) + 0.5) / lw
            let dpx = (u - uf) * lw / nlen * (1500.0 / lw)
            let side = ss(-1.1, 1.1, dpx)

            let bandEdge = band + bandSlope * ss(0.0, max(uf, 0.05), u) + 0.018 * sin(u * 7.0 + 0.6 + sp)
            var left = mix(ice, pale, ss(0.0, 0.9, u * 0.9 + v * 0.6))
            left = mix(left, isObs ? r.light : white, (isObs ? 0.22 : 0.30) * g2((u - 0.18) / 0.30) * g2((v - 0.06) / 0.20))
            left = mix(left, mix(pale, cyan, 0.45), 0.35 * ss(uf - 0.30, uf, u))
            var lower = mix(azure, mix(royal, deep, behind * 0.6), ss(0.40, 0.95, v))
            lower = mix(lower, mix(royal, deep, 0.5), 0.40 * g2((v - (bandEdge + 0.065)) / 0.045))
            let crest = bandEdge + 0.17 + 0.045 * sin(u * 6.2 + 0.4 + sp * 0.9)
            lower = mix(lower, mix(cer, sky, 0.35), 0.42 * hillsK * g2((v - crest) / 0.055))
            lower = mix(lower, mix(royal, deep, 0.55), 0.36 * hillsK * g2((v - (crest + 0.15)) / 0.07))
            lower = mix(lower, mix(cer, r.secCore, 0.40), 0.22 * hillsK * g2((v - (crest + 0.30 + 0.03 * cos(u * 5.0 + sp))) / 0.06))
            lower = mix(lower, mix(azure, royal, 0.5 + 0.5 * behind), 0.30 * g2((v - 0.50) / 0.14))
            let bandMask = ss(bandEdge - 0.075, bandEdge + 0.045, v)
            var leftCol = mix(left, lower, bandMask)
            leftCol = mix(leftCol, mix(royal, deep, 0.5), 0.22 * g2((dpx + 10) / 16) * (1 - side))

            var right = mix(royal, deep, ss(0.0, 0.5, (u - uf) * 1.4 + v * 0.35))
            right = mix(right, night, 0.55 * ss(0.55, 1.05, v * 0.75 + (u - uf) * 0.35))
            let w1 = g2((v - (0.24 - 0.30 * (u - 0.62) + 0.03 * sin(u * 6.0 + sp))) / 0.15)
            right = mix(right, mix(sky, r.secCore, 0.45), 0.55 * w1)
            let w2 = g2((v - (0.80 - 0.18 * (u - 0.70))) / 0.18)
            right = mix(right, mix(azure, cer, 0.5), 0.40 * w2)
            right = mix(right, mix(royal, deep, 0.4 + 0.6 * behind), 0.28 * g2((v - 0.52) / 0.12))
            right = mix(right, mix(pale, cyan, 0.55), 0.50 * g2((dpx - 30) / 70) * ss(0.40, 0.02, v))
            right = mix(right, mix(cyan, pale, 0.4), 0.45 * rimK * g2((dpx - 6) / 9))
            right = mix(right, deep, 0.30 * g2((dpx - 26) / 16))

            var col = mix(leftCol, right, side)
            col = mix(col, mix(r.pale, white, isObs ? 0.30 : 0.60), 0.62 * rimK * g2(dpx / 1.3))
            col = mix(col, mix(r.light, white, isObs ? 0.15 : 0.30), 0.22 * rimK * g2(dpx / 6.0))
            let vig = exp(-(pow((u - 0.5) / 0.80, 2) + pow((v - 0.5) / 0.78, 2)))
            col = mix(mix(col, night, 0.14), col, vig)
            put(px, py, col, microGrain(px, py, grainK))
        }
    }
}

/// 2. sheets: Curved translucent overlapping SDF glass sheets driven by BrandRamp + seed variation.
func sheetsBrand(_ r: BrandRamp, _ seed: Double) {
    let sp = seed * 1.43
    let grainK = K("grain", 1.0)
    let white = c(255, 255, 255)
    let isObs = (r.mood == "obsidian")
    let dx1 = 0.22 * sin(sp), dx2 = 0.24 * cos(sp * 0.8), rotShift = 0.05 * sin(sp * 0.7)
    let cyan = isObs ? r.mid : r.light
    let sky  = isObs ? r.core : r.mid
    let cer  = isObs ? r.azure : r.core
    let ice  = isObs ? r.light : r.ice
    let deep = r.deep
    let night = r.night
    let rimTarget = isObs ? r.pale : white

    let sheets: [Sheet] = [
        Sheet(cx: ar / 2 + 0.35 + dx1, cy: 0.478 - 2.6 + 0.04 * cos(sp), rx: 3.6, ry: 2.6, rot: 0.035 + rotShift,
              edge: mix(ice, cyan, 0.38), core: mix(cyan, sky, 0.55), depth: 0.28, alpha: isObs ? 0.42 : 0.88,
              rim: isObs ? 0.34 : 0.15, rimW: 0.028, shadow: 0.16, shadowW: 0.07, feather: 0.010),
        Sheet(cx: ar / 2 - 0.40 + dx2, cy: 0.538 + 3.0 - 0.04 * sin(sp), rx: 3.8, ry: 3.0, rot: 0.03 - rotShift * 0.8,
              edge: mix(sky, r.secCore, 0.35), core: mix(cer, deep, 0.55), depth: 0.30, alpha: isObs ? 0.58 : 0.92,
              rim: isObs ? 0.32 : 0.14, rimW: 0.020, shadow: 0.0, shadowW: 0.05, feather: 0.004),
        Sheet(cx: ar / 2 + 0.90 - dx1 * 0.7, cy: 0.72 + 1.6, rx: 2.0, ry: 1.6, rot: -0.15 + rotShift,
              edge: mix(r.secLight, cer, 0.5), core: deep, depth: 0.30, alpha: 0.52,
              rim: isObs ? 0.28 : 0.15, rimW: 0.014, shadow: 0.0, shadowW: 0.05, feather: 0.0015),
    ]
    let base0 = mix(cer, deep, isObs ? 0.65 : 0.22)
    for py in 0..<H {
        let y = (Double(py) + 0.5) / Double(H)
        for px in 0..<W {
            let x = (Double(px) + 0.5) / Double(H)
            var col = mix(mix(isObs ? r.royal : cer, base0, ss(0.0, 0.6, y)), isObs ? night : deep, ss(0.3, 1.0, y + 0.15 * x / ar))
            let gx = (x - (0.62 + 0.08 * sin(sp)) * ar) / 0.55, gy = (y - 0.47) / 0.22
            col = mix(col, mix(sky, r.secCore, 0.40), (isObs ? 0.18 : 0.12) * exp(-(gx * gx + gy * gy)))
            for s in sheets {
                let d = sd(s, x, y)
                if d > 0 && s.shadow > 0 {
                    col = mix(col, night, s.shadow * exp(-pow((d - s.shadowW * 0.35) / s.shadowW, 2)) * ss(0.0, 0.01, d))
                }
                if d < s.feather {
                    let inner = -d
                    var body = mix(s.edge, s.core, ss(0.0, s.depth, inner))
                    body = mix(body, deep, 0.34 * exp(-pow((inner - 0.055) / 0.040, 2)))
                    body = mix(body, mix(cyan, rimTarget, 0.45), 0.18 * exp(-pow((inner - 0.17) / 0.08, 2)) * (0.6 + 0.4 * sin(x * 2.3 + y * 1.7 + sp)))
                    body = mix(body, r.secCore, 0.16 * (0.5 + 0.5 * sin(x * 1.6 - y * 2.4 + 1.1 + sp)))
                    body = mix(body, rimTarget, s.rim * exp(-pow(inner / s.rimW, 2)))
                    body = mix(body, rimTarget, 0.60 * s.rim * exp(-pow(inner / 0.0022, 2)))
                    let cover = ss(s.feather, -s.feather, d) * s.alpha
                    col = mix(col, body, cover)
                }
            }
            put(px, py, col, microGrain(px, py, grainK))
        }
    }
}

/// 3. silk: Flowing multi-layered luminous macOS Sequoia/Tahoe silk ribbons (4 overlapping sinusoidal/cubic-warped layers).
func silkWall(_ r: BrandRamp, _ seed: Double) {
    let sp = seed * 1.618
    let grainK = K("grain", 1.0)
    let white = c(255, 255, 255)
    let isObs = (r.mood == "obsidian")
    let isLight = (r.mood == "light")
    let lw = Double(W), lh = Double(H)

    struct Ribbon {
        var yBase, slope, amp1, freq1, ph1, amp2, freq2, ph2, depth, shadowW, crestW: Double
        var bodyTop, bodyBot, crestCol: V3
        var sheen: Double
    }
    let ribbons: [Ribbon] = [
        Ribbon(yBase: 0.22 + 0.03 * sin(sp), slope: -0.14 + 0.04 * cos(sp), amp1: 0.085, freq1: 3.1, ph1: 0.4 + sp,
               amp2: 0.032, freq2: 5.8, ph2: 1.7 + sp * 1.3, depth: 0.26, shadowW: 0.055, crestW: 0.016,
               bodyTop: isObs ? r.core : mix(r.light, r.pale, 0.35), bodyBot: isObs ? r.royal : r.core,
               crestCol: isObs ? r.pale : mix(r.ice, white, 0.55), sheen: isObs ? 0.55 : 0.42),
        Ribbon(yBase: 0.44 + 0.04 * cos(sp * 0.9), slope: -0.10 - 0.03 * sin(sp), amp1: 0.095, freq1: 2.7, ph1: 2.1 + sp * 0.8,
               amp2: 0.036, freq2: 5.1, ph2: 0.5 + sp * 1.1, depth: 0.28, shadowW: 0.065, crestW: 0.018,
               bodyTop: isObs ? r.secCore : mix(r.secLight, r.mid, 0.40), bodyBot: isObs ? r.deep : r.azure,
               crestCol: isObs ? r.light : mix(r.pale, white, 0.45), sheen: isObs ? 0.48 : 0.38),
        Ribbon(yBase: 0.65 + 0.03 * sin(sp * 1.2), slope: -0.16 + 0.03 * cos(sp * 1.1), amp1: 0.080, freq1: 3.4, ph1: 3.8 + sp * 1.2,
               amp2: 0.028, freq2: 6.2, ph2: 2.9 + sp * 0.7, depth: 0.28, shadowW: 0.070, crestW: 0.015,
               bodyTop: isObs ? r.mid : mix(r.core, r.secCore, 0.45), bodyBot: isObs ? r.night : r.royal,
               crestCol: isObs ? r.pale : mix(r.light, white, 0.40), sheen: isObs ? 0.52 : 0.34),
        Ribbon(yBase: 0.84 + 0.03 * cos(sp * 0.7), slope: -0.12 + 0.05 * sin(sp * 0.8), amp1: 0.070, freq1: 2.9, ph1: 5.1 + sp * 0.6,
               amp2: 0.024, freq2: 5.4, ph2: 4.1 + sp * 1.4, depth: 0.30, shadowW: 0.060, crestW: 0.014,
               bodyTop: isObs ? r.royal : r.azure, bodyBot: r.deep,
               crestCol: isObs ? r.mid : mix(r.secLight, white, 0.30), sheen: isObs ? 0.42 : 0.28),
    ]

    for py in 0..<H {
        let v = (Double(py) + 0.5) / lh
        for px in 0..<W {
            let u = (Double(px) + 0.5) / lw
            let cu = u - 0.5
            // Soft luminous upper studio sky transitioning into deep studio floor
            var col = mix(isObs ? r.deep : (isLight ? r.ice : r.pale),
                          isObs ? r.night : (isLight ? r.mid : r.deep),
                          ss(0.0, 1.0, v * 0.85 + u * 0.22))
            col = mix(col, isObs ? r.royal : r.light, 0.25 * exp(-(pow((u - 0.30) / 0.52, 2) + pow((v - 0.14) / 0.32, 2))))

            for rb in ribbons {
                // Smooth sinusoidal + cubic warp
                let cubicWarp = 0.045 * cu * cu * cu
                let yCurve = rb.yBase + rb.slope * cu + cubicWarp + rb.amp1 * sin(u * rb.freq1 + rb.ph1) + rb.amp2 * cos(u * rb.freq2 + rb.ph2)
                let d = v - yCurve
                // Velvety shadow trough just above/behind the ribbon crest
                if d < 0 {
                    let sh = exp(-pow(d / rb.shadowW, 2.0)) * (isLight ? 0.16 : 0.34)
                    col = mix(col, r.night, sh)
                }
                // Ribbon body below the curve
                let mask = ss(-0.006, 0.008, d)
                if mask > 1e-5 {
                    let tBody = ss(0.0, rb.depth, d)
                    var silk = mix(rb.bodyTop, rb.bodyBot, tBody)
                    // Subtle longitudinal satin weave sheen
                    let satin = 0.5 + 0.5 * sin(u * 4.2 + v * 2.5 + rb.ph1)
                    silk = mix(silk, mix(r.secCore, r.light, 0.45), 0.16 * satin * (1.0 - tBody * 0.5))
                    // Velvety fold darkening deeper inside the ribbon
                    silk = mix(silk, r.deep, (isLight ? 0.10 : 0.26) * g2((d - rb.depth * 0.62) / (rb.depth * 0.35)))
                    // Crisp luminous highlight crest along the top ridge
                    let crest = g2((d - rb.crestW * 0.55) / rb.crestW)
                    let razor = g2((d - 0.003) / 0.0045)
                    silk = mix(silk, rb.crestCol, rb.sheen * crest)
                    silk = mix(silk, isObs ? r.pale : white, rb.sheen * 0.58 * razor)
                    col = mix(col, silk, mask * (isObs ? 0.82 : 0.94))
                }
            }
            let vig = exp(-(pow((u - 0.5) / 0.85, 2) + pow((v - 0.5) / 0.82, 2)))
            col = mix(mix(col, r.night, isLight ? 0.05 : 0.18), col, vig)
            put(px, py, col, microGrain(px, py, grainK))
        }
    }
}

/// 4. prism: Broad architectural optical glass facets with refractive bevel brightening & chromatic seam dispersion.
func prismWall(_ r: BrandRamp, _ seed: Double) {
    let sp = seed * 1.29
    let grainK = K("grain", 1.0)
    let white = c(255, 255, 255)
    let isObs = (r.mood == "obsidian")
    let isLight = (r.mood == "light")
    let lw = Double(W), lh = Double(H)

    struct Facet {
        var cx, cy, nx, ny, opacity, rimWidth, rimStr, disp: Double
        var fillA, fillB: V3
    }
    func makeFacet(_ cx: Double, _ cy: Double, _ deg: Double, _ op: Double, _ rw: Double, _ rs: Double, _ disp: Double, _ a: V3, _ b: V3) -> Facet {
        let th = deg * .pi / 180.0
        return Facet(cx: cx, cy: cy, nx: cos(th), ny: sin(th), opacity: op, rimWidth: rw, rimStr: rs, disp: disp, fillA: a, fillB: b)
    }

    let angJit = 7.0 * sin(sp)
    let posJit = 0.05 * cos(sp * 0.9)
    let facets: [Facet] = [
        makeFacet(0.22 + posJit, 0.35, -24 + angJit, isObs ? 0.52 : 0.62, 0.016, 0.55, 0.008, isObs ? r.royal : r.light, isObs ? r.night : r.core),
        makeFacet(0.46 - posJit * 0.6, 0.50, 18 - angJit * 0.7, isObs ? 0.48 : 0.56, 0.014, 0.60, 0.010, isObs ? r.core : r.mid, isObs ? r.deep : r.azure),
        makeFacet(0.68 + posJit * 0.5, 0.42, -38 + angJit * 0.8, isObs ? 0.45 : 0.54, 0.018, 0.52, 0.009, isObs ? r.secDeep : r.secCore, isObs ? r.night : r.royal),
        makeFacet(0.32 - posJit * 0.4, 0.72, 46 + angJit * 0.5, isObs ? 0.40 : 0.46, 0.012, 0.48, 0.007, isObs ? r.azure : r.pale, isObs ? r.night : r.mid),
        makeFacet(0.80 - posJit * 0.5, 0.66, -14 - angJit * 0.6, isObs ? 0.46 : 0.50, 0.015, 0.50, 0.008, isObs ? r.royal : r.core, isObs ? r.night : r.deep),
        makeFacet(0.55 + posJit * 0.3, 0.22, 62 + angJit * 0.4, isObs ? 0.36 : 0.42, 0.012, 0.46, 0.006, isObs ? r.secCore : r.secLight, isObs ? r.deep : r.azure),
    ]

    for py in 0..<H {
        let v = (Double(py) + 0.5) / lh
        for px in 0..<W {
            let u = (Double(px) + 0.5) / lw
            var col = mix(isObs ? r.deep : (isLight ? r.ice : r.mid),
                          isObs ? r.night : (isLight ? r.azure : r.deep),
                          ss(0.0, 1.0, u * 0.45 + v * 0.70))
            for f in facets {
                let dx = (u - f.cx) * ar, dy = (v - f.cy)
                let d = dx * f.nx + dy * f.ny
                // Soft darkened bevel shadow on positive side
                if d > 0 {
                    col = mix(col, r.night, (isLight ? 0.08 : 0.22) * exp(-pow(d / 0.075, 2.0)) * ss(0.0, 0.006, d))
                }
                // Translucent architectural glass pane on negative side
                let mask = ss(0.003, -0.003, d)
                if mask > 1e-5 {
                    let inner = max(0.0, -d)
                    let pane = mix(f.fillA, f.fillB, ss(0.0, 0.65, inner))
                    col = mix(col, pane, mask * f.opacity)
                }
                // Refractive bevel edge brightening + primary-to-secondary chromatic seam dispersion
                let rimPrimary = g2((d + f.disp) / (f.rimWidth * 1.15))
                let rimSecondary = g2((d - f.disp) / (f.rimWidth * 1.15))
                let rimWhite = g2(d / max(f.rimWidth * 0.26, 0.0022))
                col = mix(col, isObs ? r.light : r.pale, f.rimStr * 0.42 * rimPrimary)
                col = mix(col, r.secLight, f.rimStr * 0.38 * rimSecondary)
                col = mix(col, isObs ? r.ice : white, f.rimStr * (isObs ? 0.52 : 0.46) * rimWhite)
            }
            let vig = exp(-(pow((u - 0.5) / 0.86, 2) + pow((v - 0.5) / 0.84, 2)))
            col = mix(mix(col, r.night, isLight ? 0.05 : 0.16), col, vig)
            put(px, py, col, microGrain(px, py, grainK))
        }
    }
}

/// 5. studio-horizon: Clean Apple keynote studio sweep (overhead softbox + horizon line + depth floor + micro-grain).
func studioHorizonWall(_ r: BrandRamp, _ seed: Double) {
    let sp = seed * 1.13
    let grainK = K("grain", 1.0)
    let white = c(255, 255, 255)
    let isObs = (r.mood == "obsidian")
    let isLight = (r.mood == "light")
    let lw = Double(W), lh = Double(H)

    let horY = 0.54 + 0.04 * sin(sp)
    let keyX = 0.50 + 0.07 * cos(sp * 0.8)
    let keyY = 0.16 + 0.03 * sin(sp * 1.2)

    for py in 0..<H {
        let v = (Double(py) + 0.5) / lh
        for px in 0..<W {
            let u = (Double(px) + 0.5) / lw
            // Gentle curved studio horizon
            let hCurve = horY + 0.025 * pow((u - 0.5) * 2.0, 2.0) + 0.010 * sin(u * 3.1 + sp)
            // Studio backdrop wall above horizon
            var wall = mix(isObs ? r.royal : (isLight ? r.ice : r.azure),
                           isObs ? r.deep : (isLight ? r.light : r.royal),
                           ss(0.0, hCurve, v))
            // Overhead elliptical softbox key light
            let keyD = hypot((u - keyX) / 0.56, (v - keyY) / 0.36)
            let softbox = exp(-pow(keyD, 1.85) * 1.35)
            let softboxCore = exp(-keyD * keyD * 4.5)
            wall = mix(wall, isObs ? r.core : (isLight ? white : r.light), (isObs ? 0.62 : 0.72) * softbox)
            wall = mix(wall, isObs ? r.light : white, (isObs ? 0.26 : 0.42) * softboxCore)
            // Subtle secondary rim fill on opposite side
            let fillD = hypot((u - (1.0 - keyX * 0.75)) / 0.48, (v - (hCurve - 0.06)) / 0.24)
            wall = mix(wall, r.secCore, (isObs ? 0.26 : 0.22) * exp(-fillD * fillD * 1.8))

            // Velvety studio depth floor below horizon
            let tFloor = ss(hCurve - 0.01, 1.0, v)
            var floor = mix(isObs ? r.deep : (isLight ? r.mid : r.deep),
                            isObs ? r.night : (isLight ? r.royal : r.night),
                            pow(tFloor, 0.85))
            // Soft elliptical floor reflection of overhead key light
            let reflD = hypot((u - keyX) / (0.42 + 0.25 * tFloor), (v - (hCurve + 0.14)) / 0.28)
            floor = mix(floor, isObs ? r.core : (isLight ? r.pale : r.core), (isObs ? 0.30 : 0.38) * exp(-reflD * reflD * 1.75))

            let horBlend = ss(hCurve - 0.045, hCurve + 0.035, v)
            var col = mix(wall, floor, horBlend)

            // Atmospheric horizon rim glow
            let hGlow = g2((v - hCurve) / 0.048) * exp(-pow((u - keyX) / 0.78, 2.0))
            let hCrest = g2((v - hCurve) / 0.010) * exp(-pow((u - keyX) / 0.62, 2.0))
            col = mix(col, isObs ? r.mid : r.pale, (isObs ? 0.32 : 0.36) * hGlow)
            col = mix(col, isObs ? r.pale : white, (isObs ? 0.22 : 0.26) * hCrest)

            let vig = exp(-(pow((u - 0.5) / 0.82, 2) + pow((v - 0.5) / 0.82, 2)))
            col = mix(mix(col, r.night, isLight ? 0.06 : 0.22), col, vig)
            put(px, py, col, microGrain(px, py, grainK))
        }
    }
}

/// 6. mesh-flow: Organic domain-warped multi-stop fluid studio mesh (smooth trig warp of 5 perceptual anchor lobes).
func meshFlowWall(_ r: BrandRamp, _ seed: Double) {
    let sp = seed * 1.73
    let grainK = K("grain", 1.0)
    let isObs = (r.mood == "obsidian")
    let isLight = (r.mood == "light")
    let lw = Double(W), lh = Double(H)

    let lobeCols: [V3] = isObs
        ? [r.core, r.secCore, r.royal, r.deep, r.night]
        : (isLight
            ? [r.ice, r.pale, r.secLight, r.light, r.mid]
            : [r.light, r.core, r.secCore, r.royal, r.deep])

    let pts: [(Double, Double)] = [
        (0.20 + 0.08 * sin(sp),       0.22 + 0.07 * cos(sp)),
        (0.76 + 0.07 * cos(sp * 0.8), 0.26 + 0.08 * sin(sp * 1.1)),
        (0.52 + 0.09 * sin(sp * 1.3), 0.52 + 0.06 * cos(sp * 0.9)),
        (0.24 + 0.07 * cos(sp * 1.2), 0.80 + 0.06 * sin(sp * 0.7)),
        (0.82 + 0.06 * sin(sp * 0.6), 0.78 + 0.07 * cos(sp * 1.4)),
    ]

    for py in 0..<H {
        let v = (Double(py) + 0.5) / lh
        for px in 0..<W {
            let u = (Double(px) + 0.5) / lw
            // Smooth 2-stage low-frequency trigonometric domain warp (zero noisy turbulence)
            let w1x = 0.11 * sin(v * 3.1 + sp) + 0.05 * cos(u * 2.4 - v * 2.1 + sp * 0.7)
            let w1y = 0.11 * cos(u * 2.9 - sp * 0.8) + 0.05 * sin(u * 2.2 + v * 2.6 + sp * 1.2)
            let wu = u + w1x + 0.045 * sin((v + w1y) * 4.2 + sp * 1.4)
            let wv = v + w1y + 0.045 * cos((u + w1x) * 3.8 - sp * 0.9)

            var rSum = 0.0, gSum = 0.0, bSum = 0.0, wSum = 0.0
            for i in 0..<5 {
                let dx = wu - pts[i].0, dy = wv - pts[i].1
                let w = exp(-(dx * dx + dy * dy) * 3.2) + 0.08 / pow(hypot(dx, dy) + 0.26, 2.2)
                rSum += lobeCols[i].0 * w
                gSum += lobeCols[i].1 * w
                bSum += lobeCols[i].2 * w
                wSum += w
            }
            var col: V3 = (rSum / wSum, gSum / wSum, bSum / wSum)
            // Soft luminous optical sheen sweeping across the warped flow
            let sheenWave = g2(((wu - 0.5) * 0.72 + (wv - 0.42) * 0.85) / 0.24)
            col = mix(col, isObs ? r.mid : r.pale, (isObs ? 0.24 : 0.22) * sheenWave)
            let vig = exp(-(pow((u - 0.5) / 0.88, 2) + pow((v - 0.5) / 0.85, 2)))
            col = mix(mix(col, r.night, isLight ? 0.05 : (isObs ? 0.35 : 0.16)), col, vig)
            put(px, py, col, microGrain(px, py, grainK))
        }
    }
}

/// 7. glass-folds: Vertical/angled fluted architectural glass pleats with refractive color bends & specular ridges.
func glassFoldsWall(_ r: BrandRamp, _ seed: Double) {
    let sp = seed * 1.41
    let grainK = K("grain", 1.0)
    let white = c(255, 255, 255)
    let isObs = (r.mood == "obsidian")
    let isLight = (r.mood == "light")
    let lw = Double(W), lh = Double(H)

    let angleDeg = 12.0 + 4.5 * sin(sp)
    let th = angleDeg * .pi / 180.0
    let ca = cos(th), sa = sin(th)
    let fluteCount = 8.0 + round(2.0 * cos(sp * 0.8))

    for py in 0..<H {
        let v = (Double(py) + 0.5) / lh
        for px in 0..<W {
            let u = (Double(px) + 0.5) / lw
            let cu = u - 0.5, cv = v - 0.5
            // Slanted fluted coordinate + gentle optical perspective bow
            let s = cu * ca + cv * sa + 0.028 * sin(cv * 2.8 + sp)
            let t = -cu * sa + cv * ca

            let phase = (s + 0.5) * fluteCount + 0.25 * sin(sp)
            let f = phase - floor(phase) // 0..1 across each architectural glass flute

            // Smooth refractive curve bending deep -> royal -> core -> secondary -> light inside each pleat
            let smoothCurve = 0.5 - 0.5 * cos(f * .pi)
            var pleat: V3
            if isObs {
                pleat = mix(r.night, r.deep, ss(0.0, 0.35, f))
                pleat = mix(pleat, r.royal, ss(0.25, 0.65, f))
                pleat = mix(pleat, mix(r.core, r.secCore, ss(-0.5, 0.5, cu + cv * 0.4)), ss(0.55, 0.90, f))
            } else if isLight {
                pleat = mix(r.mid, r.light, ss(0.0, 0.35, f))
                pleat = mix(pleat, mix(r.pale, r.secLight, 0.45), ss(0.30, 0.78, f))
                pleat = mix(pleat, r.ice, ss(0.70, 0.96, f))
            } else {
                pleat = mix(r.deep, r.royal, ss(0.0, 0.28, f))
                pleat = mix(pleat, mix(r.core, r.secCore, ss(-0.5, 0.5, cu * 1.1 + 0.2 * sin(t * 2.5))), ss(0.22, 0.68, f))
                pleat = mix(pleat, mix(r.light, r.secLight, 0.35), ss(0.62, 0.94, f))
            }

            // Soft backlit studio light envelope so pleats breathe dimensionally across the frame
            let lightEnv = 0.48 + 0.52 * exp(-(pow((u - 0.46) / 0.62, 2.0) + pow((v - 0.36) / 0.56, 2.0)))
            var col = mix(isLight ? r.mid : r.deep, pleat, lightEnv)

            // Plush shadow groove on the trailing crease (f near 0)
            let groove = g2(f / 0.085) + g2((1.0 - f) / 0.045) * 0.5
            col = mix(col, r.night, (isLight ? 0.14 : (isObs ? 0.55 : 0.36)) * min(1.0, groove))

            // Sharp luminous specular ridge near f = 0.88 (refracted studio key highlight)
            let specBroad = g2((f - 0.84) / 0.11) * lightEnv
            let specSharp = g2((f - 0.91) / 0.032) * lightEnv
            col = mix(col, isObs ? r.mid : r.pale, (isObs ? 0.48 : 0.38) * specBroad)
            col = mix(col, isObs ? r.pale : white, (isObs ? 0.46 : 0.52) * specSharp)

            // Subtle cross-axis studio sheen so vertical pleats have vertical luminance depth too
            col = mix(col, mix(r.pale, white, 0.3), (isObs ? 0.08 : 0.12) * smoothCurve * g2((v - 0.25) / 0.30))

            let vig = exp(-(pow((u - 0.5) / 0.84, 2) + pow((v - 0.5) / 0.82, 2)))
            col = mix(mix(col, r.night, isLight ? 0.06 : 0.22), col, vig)
            put(px, py, col, microGrain(px, py, grainK))
        }
    }
}

/// 8. dusk-bloom: Deep tinted twilight studio canvas with soft multi-stop radial bloom and subtle sweeping wave fold.
/// Engineered so frosted white Liquid Glass hero words look breathtaking.
func duskBloomWall(_ r: BrandRamp, _ seed: Double) {
    let sp = seed * 1.53
    let grainK = K("grain", 1.0)
    let white = c(255, 255, 255)
    let isObs = (r.mood == "obsidian")
    let isLight = (r.mood == "light")
    let lw = Double(W), lh = Double(H)

    let bloomX = 0.50 + 0.06 * sin(sp)
    let bloomY = 0.44 + 0.04 * cos(sp * 0.9)
    let secX   = 0.32 + 0.08 * cos(sp * 1.1)
    let secY   = 0.34 + 0.06 * sin(sp * 0.8)

    for py in 0..<H {
        let v = (Double(py) + 0.5) / lh
        for px in 0..<W {
            let u = (Double(px) + 0.5) / lw
            // Rich twilight base canvas (calm behind hero typography)
            var col = mix(isLight ? r.light : (isObs ? r.deep : r.royal),
                          isLight ? r.royal : r.night,
                          ss(0.0, 1.0, v * 0.78 + abs(u - 0.5) * 0.45))

            // Primary multi-stop radial bloom behind focal center
            let d1 = hypot((u - bloomX) * ar / (0.72 * ar), (v - bloomY) / 0.56)
            let bOuter = exp(-pow(d1, 1.75) * 1.35)
            let bMid   = exp(-d1 * d1 * 2.8)
            let bCore  = exp(-d1 * d1 * 6.5)
            col = mix(col, isObs ? r.royal : r.azure, (isObs ? 0.65 : 0.58) * bOuter)
            col = mix(col, isObs ? r.core : r.core, (isObs ? 0.56 : 0.62) * bMid)
            col = mix(col, isObs ? r.mid : r.mid, (isObs ? 0.30 : 0.38) * bCore)

            // Secondary harmonic color lobe for depth
            let d2 = hypot((u - secX) / 0.55, (v - secY) / 0.48)
            col = mix(col, r.secCore, (isObs ? 0.34 : 0.42) * exp(-d2 * d2 * 1.9))

            // Subtle sweeping twilight wave fold across lower-mid frame
            let waveY = 0.62 - 0.14 * (u - 0.5) + 0.065 * sin(u * 3.4 + 0.6 + sp) + 0.022 * cos(u * 6.0 + sp)
            let dw = v - waveY
            // Soft shadow trough above wave
            if dw < 0 {
                col = mix(col, r.night, (isLight ? 0.10 : 0.30) * g2(dw / 0.075))
            }
            // Translucent twilight fold below wave
            let foldMask = ss(-0.012, 0.020, dw)
            let foldTint = mix(isObs ? r.deep : r.deep, r.night, ss(0.0, 0.38, dw))
            col = mix(col, foldTint, foldMask * (isLight ? 0.28 : 0.52))
            // Delicate specular twilight ridge along the fold curve
            let ridgeSoft = g2(dw / 0.028) * exp(-pow((u - 0.52) / 0.62, 2.0))
            let ridgeFine = g2(dw / 0.0055) * exp(-pow((u - 0.52) / 0.50, 2.0))
            col = mix(col, isObs ? r.light : r.pale, (isObs ? 0.36 : 0.34) * ridgeSoft)
            col = mix(col, isObs ? r.pale : white, (isObs ? 0.24 : 0.28) * ridgeFine)

            // Soft vignette keeping edges sumptuous
            let vig = exp(-(pow((u - 0.5) / 0.80, 2) + pow((v - 0.5) / 0.78, 2)))
            col = mix(mix(col, r.night, isLight ? 0.08 : 0.28), col, vig)
            put(px, py, col, microGrain(px, py, grainK))
        }
    }
}

// MARK: - Dispatch

let brandStyles: Set<String> = ["aurora", "sheets", "silk", "prism", "studio-horizon", "mesh-flow", "glass-folds", "dusk-bloom"]
let newOnlyStyles: Set<String> = ["sheets", "silk", "prism", "studio-horizon", "mesh-flow", "glass-folds", "dusk-bloom"]
let hasBrandOverride = (sv["primary"] != nil || sv["secondary"] != nil || sv["accent"] != nil ||
                        sv["dark"] != nil || sv["colors"] != nil || sv["style"] != nil ||
                        sv["mood"] != nil || kv["seed"] != nil)

let isBrandMode = (palette == "brand" || palette == "custom" || newOnlyStyles.contains(palette) || hasBrandOverride)

var renderedLabel = palette

if isBrandMode {
    let chosenStyle: String
    if let explicitStyle = sv["style"], !explicitStyle.isEmpty {
        chosenStyle = explicitStyle
    } else if newOnlyStyles.contains(palette) {
        chosenStyle = palette
    } else if palette == "aurora" || palette == "brand" || palette == "custom" {
        chosenStyle = "aurora"
    } else if palette == "obsidian" || palette == "graphite" {
        chosenStyle = "studio-horizon"
    } else {
        chosenStyle = "sheets"
    }

    guard brandStyles.contains(chosenStyle) else {
        FileHandle.standardError.write("backdrop: unknown style \(chosenStyle) (aurora sheets silk prism studio-horizon mesh-flow glass-folds dusk-bloom)\n".data(using: .utf8)!)
        exit(64)
    }

    let customColors: [V3] = S("colors").split(separator: ",").compactMap { parseHex(String($0)) }
    let primaryHex = sv["primary"] ?? legacyPrimaryHex[palette] ?? "#2563EB"
    let defaultMood = (palette == "obsidian" && sv["mood"] == nil) ? "obsidian" : "vivid"
    let mood = sv["mood"] ?? defaultMood
    let seed = K("seed", 0.0)

    let ramp = synthesizeBrandRamp(
        primaryHex: primaryHex,
        secondaryHex: sv["secondary"],
        accentHex: sv["accent"],
        darkHex: sv["dark"],
        customColors: customColors,
        mood: mood
    )

    switch chosenStyle {
    case "aurora":         auroraBrand(ramp, seed)
    case "sheets":         sheetsBrand(ramp, seed)
    case "silk":           silkWall(ramp, seed)
    case "prism":          prismWall(ramp, seed)
    case "studio-horizon": studioHorizonWall(ramp, seed)
    case "mesh-flow":      meshFlowWall(ramp, seed)
    case "glass-folds":    glassFoldsWall(ramp, seed)
    case "dusk-bloom":     duskBloomWall(ramp, seed)
    default:               auroraBrand(ramp, seed)
    }
    renderedLabel = "\(chosenStyle)/\(mood)"
} else {
    switch palette {
    case "aurora": aurora()
    case "obsidian": obsidian()
    case "graphite": graphite()
    default:
        guard let pal = sheetPalettes[palette] else {
            FileHandle.standardError.write("backdrop: unknown palette \(palette) (aurora cobalt ocean teal dusk sky indigo ember forest obsidian graphite | brand | silk prism studio-horizon mesh-flow glass-folds dusk-bloom sheets)\n".data(using: .utf8)!)
            exit(64)
        }
        sheetWall(pal)
    }
}

let ctx = CGContext(data: &buf, width: W, height: H, bitsPerComponent: 8, bytesPerRow: W * 4, space: CGColorSpace(name: CGColorSpace.sRGB)!,
                    bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
let img = ctx.makeImage()!
let dst = CGImageDestinationCreateWithURL(URL(fileURLWithPath: out) as CFURL, "public.png" as CFString, 1, nil)!
CGImageDestinationAddImage(dst, img, nil); CGImageDestinationFinalize(dst)
print("backdrop: wrote \(out) \(W)x\(H) (\(renderedLabel))")
