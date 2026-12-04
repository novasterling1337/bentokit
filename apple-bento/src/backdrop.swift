// backdrop: pure-math deterministic procedural studio walls for Apple Bento v3.
// Generates curved translucent layered sheet walls and soft studio gradients with zero banding.
//
// usage: backdrop <out.png> <w> <h> [palette] [key=value ...]
//
// Palettes:
//   aurora     (default) curved diagonal glass fold, light band above hero, deep cobalt behind the word
//   cobalt     layered curved sheets in cobalt/cerulean tones
//   ocean      layered curved sheets in teal/aqua tones
//   dusk       layered curved sheets in violet/plum tones
//   sky        layered curved sheets in airy ice-blue tones
//   indigo     layered curved sheets in deep indigo tones
//   ember      layered curved sheets in warm coral/amber tones
//   forest     layered curved sheets in emerald/pine tones
//   obsidian   dark luminous studio gradient
//   graphite   brushed titanium studio gradient
//
// Tunable key=value args for `aurora`:
//   band=0.30 bandslope=0.07 fold=0.43 lean=0.62 behind=0.5 rim=1 hills=1 grain=1
import Foundation
import CoreGraphics
import ImageIO

let a = CommandLine.arguments
guard a.count >= 4, let W = Int(a[2]), let H = Int(a[3]), W > 0, H > 0 else {
    FileHandle.standardError.write("usage: backdrop <out.png> <w> <h> [palette] [key=value ...]\n".data(using: .utf8)!)
    exit(64)
}
let out = a[1]
let palette = a.count > 4 && !a[4].contains("=") ? a[4] : "aurora"
var kv: [String: Double] = [:]
for s in a.dropFirst(4) where s.contains("=") {
    let p = s.split(separator: "=", maxSplits: 1)
    if p.count == 2, let v = Double(p[1]) { kv[String(p[0])] = v }
}
func K(_ k: String, _ d: Double) -> Double { kv[k] ?? d }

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

switch palette {
case "aurora": aurora()
case "obsidian": obsidian()
case "graphite": graphite()
default:
    guard let pal = sheetPalettes[palette] else {
        FileHandle.standardError.write("backdrop: unknown palette \(palette) (aurora cobalt ocean teal dusk sky indigo ember forest obsidian graphite)\n".data(using: .utf8)!)
        exit(64)
    }
    sheetWall(pal)
}

let ctx = CGContext(data: &buf, width: W, height: H, bitsPerComponent: 8, bytesPerRow: W * 4, space: CGColorSpace(name: CGColorSpace.sRGB)!,
                    bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
let img = ctx.makeImage()!
let dst = CGImageDestinationCreateWithURL(URL(fileURLWithPath: out) as CFURL, "public.png" as CFString, 1, nil)!
CGImageDestinationAddImage(dst, img, nil); CGImageDestinationFinalize(dst)
print("backdrop: wrote \(out) \(W)x\(H) (\(palette))")
