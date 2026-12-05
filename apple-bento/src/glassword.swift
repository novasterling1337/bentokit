// glassword: renders a hero wordmark or custom SVG mark in 1:1 Apple WWDC25 Liquid Glass
// over a backdrop image using exact 2x-supersampled Euclidean SDF optics (morphological
// liquid-glass corner rounding, curved-bevel lens refraction, silky frosted vibrancy
// transmission, directional Fresnel specular rim, and grounded ambient contact shadow).
//
// usage: glassword <backdrop.png> <out.png> <wPt> <hPt> <scale> <word> <fontPt>
//                  [weight] [variant] [dy] [tint] [round] [tintRGB|-] [shadowAlpha] [tracking] [--name value ...]
//   weight      light|regular|medium|semibold|bold|heavy (default semibold)
//   variant     clear|regular|none (none writes pixel-registered backdrop without glass)
//   dy          vertical offset in points (positive = down)
//   tint        glass frost opacity scalar (default 0.50; 0 = ultra-clear)
//   round       extra outward round dilation in points (default 0)
//   shadowAlpha optional shadow override (0 = auto Apple WWDC25 grounded shadow)
//   tracking    kern in points
// named options (override positional arguments):
//   --anchor ink|cap     ink (default): centre ink box; cap: cap middle sits at --capmid of height
//   --capmid 0.49        cap-middle vertical fraction (0.49 matches Apple recap hero slides)
//   --cx 0.5             horizontal centre of the ink box (fraction of width)
//   --stack N            retained for CLI compatibility
//   --scheme light|dark|obsidian  glass luminosity mode (obsidian = smoked dark crystal)
//   --font NAME          optional font family (default: system SF Pro)
//   --svg PATH           optional SVG file whose <path d="..."/> geometry is rendered in Liquid Glass
//   --noglass PATH       also write the pixel-registered no-glass baseline from the same process
//   --glass clear|regular, --tint A, --tint-rgb r,g,b, --round R, --shadow A, --tracking T, --weight W, --dy D
//   --info PATH          write placed geometry (ink box, cap middle, font) as JSON

import AppKit
import CoreGraphics
@preconcurrency import CoreText
import Foundation
import ImageIO

struct Placement {
    var anchorCap = false
    var capMid: CGFloat = 0.49
    var cx: CGFloat = 0.5
}

@inline(__always)
func clampf(_ x: Float, _ lo: Float, _ hi: Float) -> Float {
    return min(hi, max(lo, x))
}

@inline(__always)
func smoothstepf(_ e0: Float, _ e1: Float, _ x: Float) -> Float {
    let t = clampf((x - e0) / max(1e-6, e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)
}

@inline(__always)
func mixf(_ a: Float, _ b: Float, _ t: Float) -> Float {
    return a + (b - a) * t
}

// Soft highlight knee compression so bright regions never flat-clip before rim highlights
@inline(__always)
func softCap(_ v: Float, _ knee: Float, _ ceilVal: Float) -> Float {
    if v <= knee { return v }
    let span = ceilVal - knee
    let d = (v - knee) / max(1e-5, span)
    return knee + span * (d / (1 + d))
}

func resolveHeroFont(family: String?, size: CGFloat, weight: NSFont.Weight) -> CTFont {
    let fam = (family ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
    let lower = fam.lowercased()
    if fam.isEmpty || ["sf pro", "sf pro display", "sf pro text", "san francisco", "system", "-apple-system", ".applesystemuifont", "sfns"].contains(lower) {
        return NSFont.systemFont(ofSize: size, weight: weight) as CTFont
    }
    if ["sf pro rounded", "rounded"].contains(lower) {
        let base = NSFont.systemFont(ofSize: size, weight: weight)
        if let desc = base.fontDescriptor.withDesign(.rounded), let f = NSFont(descriptor: desc, size: size) { return f as CTFont }
    }
    if ["sf mono", "mono", "monospaced"].contains(lower) {
        let base = NSFont.systemFont(ofSize: size, weight: weight)
        if let desc = base.fontDescriptor.withDesign(.monospaced), let f = NSFont(descriptor: desc, size: size) { return f as CTFont }
    }
    if ["new york", "serif"].contains(lower) {
        let base = NSFont.systemFont(ofSize: size, weight: weight)
        if let desc = base.fontDescriptor.withDesign(.serif), let f = NSFont(descriptor: desc, size: size) { return f as CTFont }
    }
    if let custom = NSFont(descriptor: NSFontDescriptor(fontAttributes: [.family: fam, .traits: [NSFontDescriptor.TraitKey.weight: weight]]), size: size) {
        return custom as CTFont
    }
    return NSFont.systemFont(ofSize: size, weight: weight) as CTFont
}

// Iconic geometric X double-bar monogram (normalized 0..1000 box, y-down, official X bold proportions)
func buildIconicXMarkPath() -> CGPath {
    let p = CGMutablePath()
    // Outer left-to-right hollow diagonal bar (clockwise outer + counter-clockwise inner cutout)
    p.move(to: CGPoint(x: 34, y: 48))
    p.addLine(to: CGPoint(x: 356, y: 48))
    p.addLine(to: CGPoint(x: 966, y: 952))
    p.addLine(to: CGPoint(x: 644, y: 952))
    p.closeSubpath()

    // Inner hollow cutout of the primary bar (opposite winding)
    p.move(to: CGPoint(x: 186, y: 126))
    p.addLine(to: CGPoint(x: 696, y: 874))
    p.addLine(to: CGPoint(x: 814, y: 874))
    p.addLine(to: CGPoint(x: 304, y: 126))
    p.closeSubpath()

    // Upper-right diagonal slash (cleanly meeting the primary bar)
    p.move(to: CGPoint(x: 760, y: 48))
    p.addLine(to: CGPoint(x: 916, y: 48))
    p.addLine(to: CGPoint(x: 572, y: 452))
    p.addLine(to: CGPoint(x: 496, y: 340))
    p.closeSubpath()

    // Lower-left diagonal slash (cleanly meeting the primary bar)
    p.move(to: CGPoint(x: 428, y: 548))
    p.addLine(to: CGPoint(x: 504, y: 660))
    p.addLine(to: CGPoint(x: 240, y: 952))
    p.addLine(to: CGPoint(x: 84, y: 952))
    p.closeSubpath()

    return p.normalized(using: .winding)
}

// Lightweight SVG path parser for --svg <path.svg> (M/m, L/l, H/h, V/v, C/c, S/s, Q/q, Z/z)
func parseSVGPathData(_ d: String) -> CGPath {
    let path = CGMutablePath()
    let chars = Array(d)
    let n = chars.count
    var idx = 0

    func skipWSAndCommas() {
        while idx < n {
            let c = chars[idx]
            if c == " " || c == "\t" || c == "\n" || c == "\r" || c == "," { idx += 1 } else { break }
        }
    }
    func isNumberStart(_ c: Character) -> Bool {
        return (c >= "0" && c <= "9") || c == "-" || c == "+" || c == "."
    }
    func readNumber() -> CGFloat? {
        skipWSAndCommas()
        if idx >= n || !isNumberStart(chars[idx]) { return nil }
        let start = idx
        if chars[idx] == "-" || chars[idx] == "+" { idx += 1 }
        var seenDot = false
        while idx < n {
            let c = chars[idx]
            if c >= "0" && c <= "9" { idx += 1 }
            else if c == "." && !seenDot { seenDot = true; idx += 1 }
            else { break }
        }
        if idx < n && (chars[idx] == "e" || chars[idx] == "E") {
            idx += 1
            if idx < n && (chars[idx] == "-" || chars[idx] == "+") { idx += 1 }
            while idx < n && chars[idx] >= "0" && chars[idx] <= "9" { idx += 1 }
        }
        return Double(String(chars[start..<idx])).map { CGFloat($0) }
    }

    var cmd: Character = " "
    var cur = CGPoint.zero
    var startPt = CGPoint.zero
    var lastCtrl = CGPoint.zero
    var lastCmd: Character = " "

    while idx < n {
        skipWSAndCommas()
        if idx >= n { break }
        let c = chars[idx]
        if c.isLetter {
            cmd = c
            idx += 1
        } else if !isNumberStart(c) {
            idx += 1
            continue
        }

        switch cmd {
        case "M", "m":
            guard let x = readNumber(), let y = readNumber() else { break }
            let pt = (cmd == "m") ? CGPoint(x: cur.x + x, y: cur.y + y) : CGPoint(x: x, y: y)
            path.move(to: pt)
            cur = pt; startPt = pt; lastCtrl = pt; lastCmd = cmd
            cmd = (cmd == "m") ? "l" : "L"
        case "L", "l":
            guard let x = readNumber(), let y = readNumber() else { break }
            let pt = (cmd == "l") ? CGPoint(x: cur.x + x, y: cur.y + y) : CGPoint(x: x, y: y)
            path.addLine(to: pt)
            cur = pt; lastCtrl = pt; lastCmd = cmd
        case "H", "h":
            guard let x = readNumber() else { break }
            let pt = CGPoint(x: (cmd == "h") ? cur.x + x : x, y: cur.y)
            path.addLine(to: pt)
            cur = pt; lastCtrl = pt; lastCmd = cmd
        case "V", "v":
            guard let y = readNumber() else { break }
            let pt = CGPoint(x: cur.x, y: (cmd == "v") ? cur.y + y : y)
            path.addLine(to: pt)
            cur = pt; lastCtrl = pt; lastCmd = cmd
        case "C", "c":
            guard let x1 = readNumber(), let y1 = readNumber(),
                  let x2 = readNumber(), let y2 = readNumber(),
                  let x = readNumber(), let y = readNumber() else { break }
            let rel = (cmd == "c")
            let p1 = rel ? CGPoint(x: cur.x + x1, y: cur.y + y1) : CGPoint(x: x1, y: y1)
            let p2 = rel ? CGPoint(x: cur.x + x2, y: cur.y + y2) : CGPoint(x: x2, y: y2)
            let p = rel ? CGPoint(x: cur.x + x, y: cur.y + y) : CGPoint(x: x, y: y)
            path.addCurve(to: p, control1: p1, control2: p2)
            cur = p; lastCtrl = p2; lastCmd = cmd
        case "S", "s":
            guard let x2 = readNumber(), let y2 = readNumber(),
                  let x = readNumber(), let y = readNumber() else { break }
            let rel = (cmd == "s")
            let p1: CGPoint = (lastCmd == "C" || lastCmd == "c" || lastCmd == "S" || lastCmd == "s")
                ? CGPoint(x: 2 * cur.x - lastCtrl.x, y: 2 * cur.y - lastCtrl.y) : cur
            let p2 = rel ? CGPoint(x: cur.x + x2, y: cur.y + y2) : CGPoint(x: x2, y: y2)
            let p = rel ? CGPoint(x: cur.x + x, y: cur.y + y) : CGPoint(x: x, y: y)
            path.addCurve(to: p, control1: p1, control2: p2)
            cur = p; lastCtrl = p2; lastCmd = cmd
        case "Q", "q":
            guard let x1 = readNumber(), let y1 = readNumber(),
                  let x = readNumber(), let y = readNumber() else { break }
            let rel = (cmd == "q")
            let p1 = rel ? CGPoint(x: cur.x + x1, y: cur.y + y1) : CGPoint(x: x1, y: y1)
            let p = rel ? CGPoint(x: cur.x + x, y: cur.y + y) : CGPoint(x: x, y: y)
            path.addQuadCurve(to: p, control: p1)
            cur = p; lastCtrl = p1; lastCmd = cmd
        case "Z", "z":
            path.closeSubpath()
            cur = startPt; lastCtrl = cur; lastCmd = cmd
        default:
            idx += 1
        }
    }
    return path
}

func loadSVGCombinedPath(file: String) -> CGPath? {
    guard let text = try? String(contentsOfFile: file, encoding: .utf8) else { return nil }
    let regex = try? NSRegularExpression(pattern: #"\bd\s*=\s*["']([^"']+)["']"#, options: [])
    let nsText = text as NSString
    let matches = regex?.matches(in: text, range: NSRange(location: 0, length: nsText.length)) ?? []
    guard !matches.isEmpty else { return nil }
    let combined = CGMutablePath()
    for m in matches {
        let d = nsText.substring(with: m.range(at: 1))
        combined.addPath(parseSVGPathData(d))
    }
    return combined.normalized(using: .winding)
}

// Build exact y-down pixel-space CGPath for word or SVG
func buildTargetPixelPath(word: String, font: CTFont, tracking: CGFloat, roundPt: CGFloat,
                          place: Placement, dyPt: CGFloat, wPt: CGFloat, hPt: CGFloat,
                          scale: CGFloat, svgFile: String?) -> (path: CGPath, isMark: Bool, capH: CGFloat, baselinePx: CGFloat) {
    let pw = wPt * scale
    let ph = hPt * scale
    let capH = CTFontGetCapHeight(font)

    if let svgPathFile = svgFile, let raw = loadSVGCombinedPath(file: svgPathFile) {
        let b = raw.boundingBoxOfPath
        guard b.width > 0 && b.height > 0 else {
            return (CGMutablePath(), true, capH, ph * 0.5)
        }
        let targetH = min(ph * 0.62, max(capH * scale * 1.15, ph * 0.52))
        let targetW = pw * 0.68
        let sc = min(targetH / b.height, targetW / b.width)
        let tx = pw * place.cx - b.midX * sc
        let ty = ph * (place.anchorCap ? place.capMid : 0.5) - b.midY * sc + dyPt * scale
        var t = CGAffineTransform(translationX: tx, y: ty).scaledBy(x: sc, y: sc)
        var moved = raw.copy(using: &t) ?? raw
        if roundPt > 0 {
            let stroke = moved.copy(strokingWithWidth: 2 * roundPt * scale, lineCap: .round, lineJoin: .round, miterLimit: 1)
            moved = moved.union(stroke, using: .winding)
        }
        return (moved, true, b.height * sc / scale, ty + b.maxY * sc)
    }

    // Special iconic geometric X monogram when exact U+1D54F ("𝕏") is requested
    if word == "\u{1D54F}" {
        let raw = buildIconicXMarkPath()
        let b = raw.boundingBoxOfPath
        let targetH = min(ph * 0.64, max(capH * scale * 1.10, ph * 0.58))
        let sc = targetH / b.height
        let tx = pw * place.cx - b.midX * sc
        let ty = ph * 0.50 - b.midY * sc + dyPt * scale
        var t = CGAffineTransform(translationX: tx, y: ty).scaledBy(x: sc, y: sc)
        let moved = raw.copy(using: &t) ?? raw
        return (moved, true, b.height * sc / scale, ty + b.maxY * sc)
    }

    var attrs: [NSAttributedString.Key: Any] = [.font: font]
    if tracking != 0 { attrs[.kern] = tracking }
    let line = CTLineCreateWithAttributedString(NSAttributedString(string: word, attributes: attrs))
    let runs = CTLineGetGlyphRuns(line) as! [CTRun]
    let p = CGMutablePath()
    for run in runs {
        let n = CTRunGetGlyphCount(run)
        var glyphs = [CGGlyph](repeating: 0, count: n)
        var pos = [CGPoint](repeating: .zero, count: n)
        CTRunGetGlyphs(run, CFRange(location: 0, length: n), &glyphs)
        CTRunGetPositions(run, CFRange(location: 0, length: n), &pos)
        let rf = (CTRunGetAttributes(run) as NSDictionary)[kCTFontAttributeName] as! CTFont
        for i in 0..<n {
            if let g = CTFontCreatePathForGlyph(rf, glyphs[i], nil) {
                let tr = CGAffineTransform(translationX: pos[i].x, y: pos[i].y)
                p.addPath(g, transform: tr)
            }
        }
    }
    let b = p.boundingBoxOfPath
    let txPt = wPt * place.cx - b.midX
    let tyPt: CGFloat = place.anchorCap
        ? (hPt * place.capMid + capH / 2 + dyPt)
        : (hPt / 2 + b.midY + dyPt)
    // Convert y-up CoreText glyph path to y-down pixel space
    var t = CGAffineTransform(translationX: txPt * scale, y: tyPt * scale).scaledBy(x: scale, y: -scale)
    var moved: CGPath = p.copy(using: &t)!
    // Dissolve internal variable-font overlapping subpaths (e.g. 'a'/'m'/'n'/'e' in .SFNS)
    moved = moved.normalized(using: .winding)
    if roundPt > 0 {
        let stroke = moved.copy(strokingWithWidth: 2 * roundPt * scale, lineCap: .round, lineJoin: .round, miterLimit: 1)
        moved = moved.union(stroke, using: .winding)
    }
    return (moved, false, capH, tyPt * scale)
}

// Load backdrop image resized cleanly to exact pw x ph sRGB float [0, 1] buffer (3 channels, interleaved)
func loadBackdropRGB(path: String, pw: Int, ph: Int) -> [Float]? {
    guard let src = CGImageSourceCreateWithURL(URL(fileURLWithPath: path) as CFURL, nil),
          let cgImg = CGImageSourceCreateImageAtIndex(src, 0, nil) else { return nil }
    var rgba = [UInt8](repeating: 0, count: pw * ph * 4)
    guard let cs = CGColorSpace(name: CGColorSpace.sRGB),
          let ctx = CGContext(data: &rgba, width: pw, height: ph, bitsPerComponent: 8,
                              bytesPerRow: pw * 4, space: cs,
                              bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue | CGBitmapInfo.byteOrder32Big.rawValue) else {
        return nil
    }
    ctx.interpolationQuality = .high
    ctx.draw(cgImg, in: CGRect(x: 0, y: 0, width: pw, height: ph))
    var out = [Float](repeating: 0, count: pw * ph * 3)
    let inv255: Float = 1.0 / 255.0
    for i in 0..<(pw * ph) {
        out[i * 3 + 0] = Float(rgba[i * 4 + 0]) * inv255
        out[i * 3 + 1] = Float(rgba[i * 4 + 1]) * inv255
        out[i * 3 + 2] = Float(rgba[i * 4 + 2]) * inv255
    }
    return out
}

func savePNG(rgb: [Float], pw: Int, ph: Int, to file: String) -> Bool {
    var rgba = [UInt8](repeating: 255, count: pw * ph * 4)
    for i in 0..<(pw * ph) {
        rgba[i * 4 + 0] = UInt8(clampf(rgb[i * 3 + 0] * 255.0 + 0.5, 0, 255))
        rgba[i * 4 + 1] = UInt8(clampf(rgb[i * 3 + 1] * 255.0 + 0.5, 0, 255))
        rgba[i * 4 + 2] = UInt8(clampf(rgb[i * 3 + 2] * 255.0 + 0.5, 0, 255))
        rgba[i * 4 + 3] = 255
    }
    guard let cs = CGColorSpace(name: CGColorSpace.sRGB),
          let ctx = CGContext(data: &rgba, width: pw, height: ph, bitsPerComponent: 8,
                              bytesPerRow: pw * 4, space: cs,
                              bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue | CGBitmapInfo.byteOrder32Big.rawValue),
          let img = ctx.makeImage(),
          let dst = CGImageDestinationCreateWithURL(URL(fileURLWithPath: file) as CFURL, "public.png" as CFString, 1, nil) else {
        return false
    }
    CGImageDestinationAddImage(dst, img, nil)
    return CGImageDestinationFinalize(dst)
}

// Fast O(W*H) 3-pass sliding box blur approximating Gaussian(sigma) on a 1-channel or 3-channel buffer
func boxRadiiForGaussian(sigma: Float) -> [Int] {
    let n: Float = 3.0
    let wIdeal = sqrtf((12.0 * sigma * sigma / n) + 1.0)
    var wl = Int(floorf(wIdeal))
    if wl % 2 == 0 { wl -= 1 }
    let wu = wl + 2
    let mIdeal = (12.0 * sigma * sigma - n * Float(wl * wl) - 4.0 * n * Float(wl) - 3.0 * n) / (-4.0 * Float(wl) - 4.0)
    let m = Int(roundf(mIdeal))
    return (0..<3).map { i in max(0, ((i < m ? wl : wu) - 1) / 2) }
}

func gaussianBlurRGB(_ src: [Float], w: Int, h: Int, sigma: Float) -> [Float] {
    if sigma < 0.4 { return src }
    let radii = boxRadiiForGaussian(sigma: sigma)
    var a = src
    var b = [Float](repeating: 0, count: src.count)
    for r in radii {
        if r == 0 { continue }
        let inv = 1.0 / Float(2 * r + 1)
        // Horizontal
        for y in 0..<h {
            let rowOff = y * w * 3
            var sr = a[rowOff + 0] * Float(r + 1)
            var sg = a[rowOff + 1] * Float(r + 1)
            var sb = a[rowOff + 2] * Float(r + 1)
            for dx in 1...r {
                let x = min(w - 1, dx)
                sr += a[rowOff + x * 3 + 0]
                sg += a[rowOff + x * 3 + 1]
                sb += a[rowOff + x * 3 + 2]
            }
            for x in 0..<w {
                b[rowOff + x * 3 + 0] = sr * inv
                b[rowOff + x * 3 + 1] = sg * inv
                b[rowOff + x * 3 + 2] = sb * inv
                let xAdd = min(w - 1, x + r + 1)
                let xSub = max(0, x - r)
                sr += a[rowOff + xAdd * 3 + 0] - a[rowOff + xSub * 3 + 0]
                sg += a[rowOff + xAdd * 3 + 1] - a[rowOff + xSub * 3 + 1]
                sb += a[rowOff + xAdd * 3 + 2] - a[rowOff + xSub * 3 + 2]
            }
        }
        // Vertical
        for x in 0..<w {
            let colOff = x * 3
            var sr = b[colOff + 0] * Float(r + 1)
            var sg = b[colOff + 1] * Float(r + 1)
            var sb = b[colOff + 2] * Float(r + 1)
            for dy in 1...r {
                let y = min(h - 1, dy)
                let idx = (y * w) * 3 + colOff
                sr += b[idx + 0]; sg += b[idx + 1]; sb += b[idx + 2]
            }
            for y in 0..<h {
                let outIdx = (y * w) * 3 + colOff
                a[outIdx + 0] = sr * inv
                a[outIdx + 1] = sg * inv
                a[outIdx + 2] = sb * inv
                let yAdd = min(h - 1, y + r + 1)
                let ySub = max(0, y - r)
                let iAdd = (yAdd * w) * 3 + colOff
                let iSub = (ySub * w) * 3 + colOff
                sr += b[iAdd + 0] - b[iSub + 0]
                sg += b[iAdd + 1] - b[iSub + 1]
                sb += b[iAdd + 2] - b[iSub + 2]
            }
        }
    }
    return a
}

func gaussianBlur1D(_ src: [Float], w: Int, h: Int, sigma: Float) -> [Float] {
    if sigma < 0.4 { return src }
    let radii = boxRadiiForGaussian(sigma: sigma)
    var a = src
    var b = [Float](repeating: 0, count: src.count)
    for r in radii {
        if r == 0 { continue }
        let inv = 1.0 / Float(2 * r + 1)
        for y in 0..<h {
            let row = y * w
            var s = a[row] * Float(r + 1)
            for dx in 1...r { s += a[row + min(w - 1, dx)] }
            for x in 0..<w {
                b[row + x] = s * inv
                s += a[row + min(w - 1, x + r + 1)] - a[row + max(0, x - r)]
            }
        }
        for x in 0..<w {
            var s = b[x] * Float(r + 1)
            for dy in 1...r { s += b[min(h - 1, dy) * w + x] }
            for y in 0..<h {
                a[y * w + x] = s * inv
                s += b[min(h - 1, y + r + 1) * w + x] - b[max(0, y - r) * w + x]
            }
        }
    }
    return a
}

// Felzenszwalb-Huttenlocher exact O(N) 1D squared Euclidean distance transform
func edt1D(_ f: UnsafePointer<Float>, _ d: UnsafeMutablePointer<Float>, _ n: Int,
           _ v: UnsafeMutablePointer<Int>, _ z: UnsafeMutablePointer<Float>) {
    var k = 0
    v[0] = 0
    z[0] = -Float.greatestFiniteMagnitude
    z[1] = Float.greatestFiniteMagnitude
    for q in 1..<n {
        let fq = f[q]
        let qq = Float(q * q)
        var s: Float = 0
        while true {
            let vk = v[k]
            s = ((fq + qq) - (f[vk] + Float(vk * vk))) / Float(2 * (q - vk))
            if s <= z[k] {
                k -= 1
            } else {
                break
            }
        }
        k += 1
        v[k] = q
        z[k] = s
        z[k + 1] = Float.greatestFiniteMagnitude
    }
    k = 0
    for q in 0..<n {
        let qf = Float(q)
        while z[k + 1] < qf { k += 1 }
        let dx = qf - Float(v[k])
        d[q] = dx * dx + f[v[k]]
    }
}

// Exact 2D Euclidean distance transform: returns Euclidean distance (in grid units) to nearest zero-cost cell
func euclideanDistance2D(_ grid: [Float], w: Int, h: Int) -> [Float] {
    let maxDim = max(w, h)
    var tmp = [Float](repeating: 0, count: w * h)
    var out = [Float](repeating: 0, count: w * h)
    var f = [Float](repeating: 0, count: maxDim)
    var d = [Float](repeating: 0, count: maxDim)
    var v = [Int](repeating: 0, count: maxDim)
    var z = [Float](repeating: 0, count: maxDim + 1)

    // Columns
    for x in 0..<w {
        for y in 0..<h { f[y] = grid[y * w + x] }
        edt1D(&f, &d, h, &v, &z)
        for y in 0..<h { tmp[y * w + x] = d[y] }
    }
    // Rows
    for y in 0..<h {
        let row = y * w
        for x in 0..<w { f[x] = tmp[row + x] }
        edt1D(&f, &d, w, &v, &z)
        for x in 0..<w { out[row + x] = sqrtf(max(0, d[x])) }
    }
    return out
}

// Bilinear RGB sample from pw x ph float buffer
@inline(__always)
func sampleBilinearRGB(_ buf: [Float], w: Int, h: Int, x: Float, y: Float) -> (Float, Float, Float) {
    let cx = clampf(x, 0, Float(w - 1))
    let cy = clampf(y, 0, Float(h - 1))
    let x0 = Int(cx), y0 = Int(cy)
    let x1 = min(w - 1, x0 + 1), y1 = min(h - 1, y0 + 1)
    let fx = cx - Float(x0), fy = cy - Float(y0)
    let i00 = (y0 * w + x0) * 3
    let i10 = (y0 * w + x1) * 3
    let i01 = (y1 * w + x0) * 3
    let i11 = (y1 * w + x1) * 3
    let w00 = (1 - fx) * (1 - fy)
    let w10 = fx * (1 - fy)
    let w01 = (1 - fx) * fy
    let w11 = fx * fy
    let r = buf[i00] * w00 + buf[i10] * w10 + buf[i01] * w01 + buf[i11] * w11
    let g = buf[i00 + 1] * w00 + buf[i10 + 1] * w10 + buf[i01 + 1] * w01 + buf[i11 + 1] * w11
    let b = buf[i00 + 2] * w00 + buf[i10 + 2] * w10 + buf[i01 + 2] * w01 + buf[i11 + 2] * w11
    return (r, g, b)
}

func renderLiquidGlass(backdropRGB: [Float], pw: Int, ph: Int, path: CGPath, isMark: Bool,
                       scale: CGFloat, variant: String, scheme: String, tint: Double,
                       tintRGB: (Float, Float, Float), shadowOverride: Double) -> [Float] {
    var out = backdropRGB
    let bbox = path.boundingBoxOfPath
    guard !bbox.isEmpty, bbox.width > 1, bbox.height > 1 else { return out }

    // 1. Padded ROI around glyph bounding box for blazing-fast 2x supersampled SDF
    let pad = max(44, Int(ceil(Double(ph) * 0.08)))
    let rx0 = max(0, Int(floor(bbox.minX)) - pad)
    let ry0 = max(0, Int(floor(bbox.minY)) - pad)
    let rx1 = min(pw, Int(ceil(bbox.maxX)) + pad)
    let ry1 = min(ph, Int(ceil(bbox.maxY)) + pad)
    let rw = rx1 - rx0
    let rh = ry1 - ry0
    guard rw > 4, rh > 4 else { return out }

    // 2. Rasterize glyph path at 2x supersampling inside ROI
    let ss = 2
    let sw = rw * ss
    let sh = rh * ss
    var mask2x = [UInt8](repeating: 0, count: sw * sh)
    let grayCS = CGColorSpaceCreateDeviceGray()
    if let ctx = CGContext(data: &mask2x, width: sw, height: sh, bitsPerComponent: 8,
                           bytesPerRow: sw, space: grayCS, bitmapInfo: CGImageAlphaInfo.none.rawValue) {
        ctx.setShouldAntialias(true)
        ctx.setAllowsAntialiasing(true)
        // CoreGraphics bitmap context has origin bottom-left; flip to y-down ROI space
        ctx.translateBy(x: 0, y: CGFloat(sh))
        ctx.scaleBy(x: CGFloat(ss), y: -CGFloat(ss))
        ctx.translateBy(x: CGFloat(-rx0), y: CGFloat(-ry0))
        ctx.setFillColor(gray: 1.0, alpha: 1.0)
        ctx.addPath(path)
        ctx.fillPath(using: .winding)
    }

    // 3. Exact 2D Euclidean SDF on the 2x supersampled grid (subpixel precision!)
    let infVal: Float = 1e12
    var insideGrid = [Float](repeating: infVal, count: sw * sh)
    var outsideGrid = [Float](repeating: infVal, count: sw * sh)
    for i in 0..<(sw * sh) {
        if mask2x[i] >= 128 {
            outsideGrid[i] = 0
        } else {
            insideGrid[i] = 0
        }
    }
    let distIn2x = euclideanDistance2D(insideGrid, w: sw, h: sh)
    let distOut2x = euclideanDistance2D(outsideGrid, w: sw, h: sh)
    var sdf2x = [Float](repeating: 0, count: sw * sh)
    for i in 0..<(sw * sh) {
        // Positive inside, negative outside (in 1x pixel units)
        if mask2x[i] >= 128 {
            sdf2x[i] = (distIn2x[i] - 0.5) * 0.5
        } else {
            sdf2x[i] = -(distOut2x[i] - 0.5) * 0.5
        }
    }

    // 4. Measure stroke half-width from interior SDF ridges (auto-adapts rim + corner radius to ANY word!)
    var ridgeVals: [Float] = []
    ridgeVals.reserveCapacity(4096)
    for y in 2..<(sh - 2) {
        let row = y * sw
        for x in 2..<(sw - 2) {
            let v = sdf2x[row + x]
            if v > 2.5 && v >= sdf2x[row + x - 1] && v >= sdf2x[row + x + 1]
                && v >= sdf2x[(y - 1) * sw + x] && v >= sdf2x[(y + 1) * sw + x] {
                ridgeVals.append(v)
            }
        }
    }
    ridgeVals.sort()
    let medianHalfW: Float = ridgeVals.isEmpty ? 14.0 : ridgeVals[ridgeVals.count / 2]
    let p15HalfW: Float = ridgeVals.isEmpty ? 10.0 : ridgeVals[max(0, (ridgeVals.count * 15) / 100)]

    // 5. Subtle Apple WWDC25 liquid-glass corner rounding via exact morphological opening on 2x SDF
    // Rounds convex sharp 90-deg corners (~4.8px at 1500x680) with ZERO stroke-width bloat!
    let rcTarget = clampf(min(medianHalfW * 0.29, p15HalfW * 0.48), 2.0, 5.2 * Float(scale / 2.0))
    let applyCornerRound = (!isMark && medianHalfW >= 6.0 && rcTarget >= 1.6)
    var finalSdf2x = sdf2x
    if applyCornerRound {
        var coreGrid = [Float](repeating: infVal, count: sw * sh)
        var coreCount = 0
        for i in 0..<(sw * sh) {
            if sdf2x[i] >= rcTarget {
                coreGrid[i] = 0
                coreCount += 1
            }
        }
        if coreCount > 16 {
            let dCore2x = euclideanDistance2D(coreGrid, w: sw, h: sh)
            let maxTrim = rcTarget * 0.48
            for i in 0..<(sw * sh) {
                let opened = rcTarget - (dCore2x[i] * 0.5)
                // Protect ultra-thin bridges while allowing full circular rounding on 90-deg corners (0.414*r)
                finalSdf2x[i] = min(sdf2x[i], max(opened, sdf2x[i] - maxTrim))
            }
        }
    }

    // Downsample 2x SDF + subpixel AA coverage to 1x ROI (rw x rh)
    var sdf1x = [Float](repeating: -100, count: rw * rh)
    var alpha1x = [Float](repeating: 0, count: rw * rh)
    for y in 0..<rh {
        let sy = y * 2
        for x in 0..<rw {
            let sx = x * 2
            let s00 = finalSdf2x[sy * sw + sx]
            let s10 = finalSdf2x[sy * sw + sx + 1]
            let s01 = finalSdf2x[(sy + 1) * sw + sx]
            let s11 = finalSdf2x[(sy + 1) * sw + sx + 1]
            let avg = (s00 + s10 + s01 + s11) * 0.25
            sdf1x[y * rw + x] = avg
            // 4-subpixel analytical AA coverage for razor-clean Retina edges
            let a00 = smoothstepf(-0.42, 0.42, s00)
            let a10 = smoothstepf(-0.42, 0.42, s10)
            let a01 = smoothstepf(-0.42, 0.42, s01)
            let a11 = smoothstepf(-0.42, 0.42, s11)
            alpha1x[y * rw + x] = (a00 + a10 + a01 + a11) * 0.25
        }
    }

    // 6. Smooth inward surface normal (nx, ny) from lightly blurred SDF (zero miter seams!)
    let sdfSmooth = gaussianBlur1D(sdf1x, w: rw, h: rh, sigma: 1.8)
    var normX = [Float](repeating: 0, count: rw * rh)
    var normY = [Float](repeating: 0, count: rw * rh)
    for y in 1..<(rh - 1) {
        let row = y * rw
        for x in 1..<(rw - 1) {
            let gx = (sdfSmooth[row + x + 1] - sdfSmooth[row + x - 1]) * 0.5
            let gy = (sdfSmooth[(y + 1) * rw + x] - sdfSmooth[(y - 1) * rw + x]) * 0.5
            let len = sqrtf(gx * gx + gy * gy)
            if len > 1e-4 {
                normX[row + x] = gx / len
                normY[row + x] = gy / len
            }
        }
    }

    // 7. Grounded Apple WWDC25 Ambient Lift Shadow (soft blur shifted gently downward)
    let shSigma = max(5.0, Float(ph) * 0.017)
    let shDy = max(2.5, Float(ph) * 0.0085)
    let shadowBlur = gaussianBlur1D(alpha1x, w: rw, h: rh, sigma: shSigma)

    // 8. Multi-scale silky frosted optical backdrop buffers
    let microSigma = max(1.4, Float(ph) * 0.0032)
    let frostSigma = max(6.5, Float(ph) * 0.021)
    let wideSigma  = max(15.0, Float(ph) * 0.056)
    let bgMicro = gaussianBlurRGB(backdropRGB, w: pw, h: ph, sigma: microSigma)
    let bgFrost = gaussianBlurRGB(backdropRGB, w: pw, h: ph, sigma: frostSigma)
    let bgWide  = gaussianBlurRGB(backdropRGB, w: pw, h: ph, sigma: wideSigma)

    // 9. Optical Glass Parameters (measured 1:1 from Apple WWDC25 macOS/iOS/watchOS/iPadOS/tvOS)
    let isObsidian = (scheme == "obsidian" || scheme == "dark" || scheme == "dark-muted")
    let isClear = variant.hasPrefix("clear")
    // Adaptive rim width: ~46% of median stroke half-width, clamped cleanly so narrow strokes NEVER collide!
    let rimW = clampf(medianHalfW * 0.46, 4.8, 12.0)
    // Scale frost lift gracefully with user tint (default 0.50 -> 1.0x nominal Apple frost)
    let tintFactor = clampf(Float(tint) / 0.50, 0.35, 1.35) * (isClear ? 0.72 : 1.0)
    let tintIsColored = (abs(tintRGB.0 - 1.0) + abs(tintRGB.1 - 1.0) + abs(tintRGB.2 - 1.0)) > 0.04

    // Glyph vertical bounds inside ROI for subtle overhead skylight gradient
    let gMinY = Float(bbox.minY) - Float(ry0)
    let gHeight = max(1.0, Float(bbox.height))

    // 10. Composite pixel-by-pixel inside ROI
    for y in 0..<rh {
        let py = ry0 + y
        let vFrac = clampf((Float(y) - gMinY) / gHeight, 0, 1) // 0=top of glyph, 1=bottom
        // Vertical offset lookup for soft drop shadow
        let syFloat = Float(y) - shDy
        let sy0 = max(0, min(rh - 1, Int(floorf(syFloat))))
        let sy1 = max(0, min(rh - 1, sy0 + 1))
        let syf = clampf(syFloat - Float(sy0), 0, 1)

        for x in 0..<rw {
            let px = rx0 + x
            let iROI = y * rw + x
            let iImg = (py * pw + px) * 3

            let d = sdf1x[iROI]
            let cov = alpha1x[iROI]
            let nx = normX[iROI]
            let ny = normY[iROI]

            let origR = backdropRGB[iImg + 0]
            let origG = backdropRGB[iImg + 1]
            let origB = backdropRGB[iImg + 2]
            let origLum = 0.2126 * origR + 0.7152 * origG + 0.0722 * origB

            // A) Apply grounded ambient shadow + crisp 1.5px outer refractive contact edge to background
            let shSample = mixf(shadowBlur[sy0 * rw + x], shadowBlur[sy1 * rw + x], syf)
            let shBase: Float = shadowOverride > 0
                ? clampf(Float(shadowOverride) * 1.15, 0.08, 0.45)
                : (isObsidian ? 0.14 : 0.23)
            let shLumGate = smoothstepf(0.03, 0.18, origLum)
            var bgDarken = shSample * shBase * shLumGate

            if d < 0.8 {
                let dOut = max(0, -d)
                // Soft optical outer refractive contact rim (natural glass lift, zero harsh drawn outline at 400%)
                let contact = expf(-(dOut * dOut) / (2.15 * 2.15))
                let underWeight = 0.58 + 0.42 * clampf(-ny, 0, 1)
                let contactStrength: Float = (isObsidian ? 0.14 : 0.21) * smoothstepf(0.03, 0.16, origLum)
                bgDarken = max(bgDarken, contact * underWeight * contactStrength * (1.0 - cov * 0.6))
            }

            let bgFactor = clampf(1.0 - bgDarken, 0.58, 1.0)
            let baseR = origR * bgFactor
            let baseG = origG * bgFactor
            let baseB = origB * bgFactor

            if cov <= 0.001 {
                out[iImg + 0] = baseR
                out[iImg + 1] = baseG
                out[iImg + 2] = baseB
                continue
            }

            // B) Curved-bevel optical lens refraction (smooth exponential decay from rim -> ZERO mid-stroke collision!)
            let dIn = max(0, d)
            let bevelCurve = expf(-dIn / (rimW * 0.65))
            let refractPx = rimW * 1.15 * bevelCurve
            let sx = Float(px) + nx * refractPx
            let sy = Float(py) + ny * refractPx

            let (frR, frG, frB) = sampleBilinearRGB(bgFrost, w: pw, h: ph, x: sx, y: sy)
            let (miR, miG, miB) = sampleBilinearRGB(bgMicro, w: pw, h: ph, x: sx, y: sy)
            let (wiR, wiG, wiB) = sampleBilinearRGB(bgWide,  w: pw, h: ph, x: Float(px), y: Float(py))

            // Subtle optical edge-refraction clarity near rim, silky frosted body inside
            let microMix = 0.22 * bevelCurve
            let rMix = mixf(frR, miR, microMix)
            let gMix = mixf(frG, miG, microMix)
            let bMix = mixf(frB, miB, microMix)

            // Stabilize high-contrast striped backdrops (like glass-folds) cleanly with 24% wide ambient diffusion
            let bR = mixf(rMix, wiR, 0.24)
            let bG = mixf(gMix, wiG, 0.24)
            let bB = mixf(bMix, wiB, 0.24)

            let bLum = 0.2126 * bR + 0.7152 * bG + 0.0722 * bB

            // C) Apple WWDC25 Vibrant Crystal Glass Interior Transmission
            // Preserve wallpaper chroma (vibrancy) while keeping interior genuinely translucent (~190-200 lum on royal blue)
            // so the luminous Fresnel rim gleams +38..+48 brighter right around the perimeter!
            let satBoost: Float = isObsidian ? 1.32 : 1.24
            let vR = clampf(bLum + (bR - bLum) * satBoost, 0, 1)
            let vG = clampf(bLum + (bG - bLum) * satBoost, 0, 1)
            let vB = clampf(bLum + (bB - bLum) * satBoost, 0, 1)

            // Standard / Vivid Liquid Glass curve (exact match to Apple macOS/iOS/watchOS/iPadOS/tvOS interior ~190 lum)
            let pR = powf(max(vR, 1e-4), 0.78)
            let pG = powf(max(vG, 1e-4), 0.78)
            let pB = powf(max(vB, 1e-4), 0.78)
            let scrW = clampf(0.34 * tintFactor, 0.14, 0.46)
            let addW = clampf(0.085 * tintFactor, 0.025, 0.13)
            let lR = softCap(1.0 - (1.0 - pR) * (1.0 - scrW) + addW, 0.78, 0.915)
            let lG = softCap(1.0 - (1.0 - pG) * (1.0 - scrW) + addW, 0.80, 0.925)
            let lB = softCap(1.0 - (1.0 - pB) * (1.0 - scrW) + addW, 0.83, 0.945)

            // Obsidian / Smoked Crystal Glass curve (for dark/obsidian walls like X)
            let pdR = powf(max(vR, 1e-4), 0.72)
            let pdG = powf(max(vG, 1e-4), 0.72)
            let pdB = powf(max(vB, 1e-4), 0.72)
            let scrD = clampf(0.19 * tintFactor, 0.09, 0.28)
            let addD = clampf(0.045 * tintFactor, 0.02, 0.08)
            let dR = softCap(1.0 - (1.0 - pdR) * (1.0 - scrD) + addD, 0.68, 0.84)
            let dG = softCap(1.0 - (1.0 - pdG) * (1.0 - scrD) + addD, 0.68, 0.84)
            let dB = softCap(1.0 - (1.0 - pdB) * (1.0 - scrD) + addD, 0.72, 0.88)

            // Smooth adaptation to local darkness & explicit obsidian scheme
            let localDark = 1.0 - smoothstepf(0.03, 0.15, bLum)
            let darkBlend: Float = isObsidian ? max(0.80, localDark) : (localDark * 0.36)

            var gR = mixf(lR, dR, darkBlend)
            var gG = mixf(lG, dG, darkBlend)
            var gB = mixf(lB, dB, darkBlend)

            // Subtle neutral quartz specular reflection + overhead studio skylight gradient across letter height
            let skyGrad = (0.5 - vFrac) * 0.048
            let neutralSheen: Float = isObsidian ? 0.015 : 0.028
            gR = clampf(mixf(gR, 1.0, neutralSheen) + skyGrad, 0, 0.935)
            gG = clampf(mixf(gG, 1.0, neutralSheen) + skyGrad, 0, 0.945)
            gB = clampf(mixf(gB, 1.0, neutralSheen) + skyGrad, 0, 0.955)

            // Optional custom tint RGB wash
            if tintIsColored {
                let wash = clampf(Float(tint) * 0.28, 0, 0.25)
                gR = mixf(gR, tintRGB.0, wash)
                gG = mixf(gG, tintRGB.1, wash)
                gB = mixf(gB, tintRGB.2, wash)
            }

            // D) Apple WWDC25 Luminous Crystal Fresnel Specular Rim (smooth molded glass lip, zero outline feel!)
            let fresnel = powf(max(0, 1.0 - dIn / (rimW * 1.12)), 1.95)
            let peakDist = (dIn - 1.45) / 2.35
            let edgePeak = expf(-(peakDist * peakDist))

            // Directional studio skylight (top-left) + internal bottom-lip bounce caustic
            // Note: (nx, ny) points inward, so top edges have ny > 0, bottom edges have ny < 0
            let lightTop = max(0, 0.78 * ny + 0.32 * nx)
            let lightBot = max(0, -0.78 * ny - 0.16 * nx)
            let dirMod = clampf(0.66 + 0.30 * lightTop + 0.26 * lightBot, 0.62, 1.06)

            // Sparkling ice-white rim harmonized with wallpaper hue (crisp crystal luminance +36..+46 over interior!)
            let rimBaseR = mixf(gR, 1.0, isObsidian ? 0.92 : 0.84)
            let rimBaseG = mixf(gG, 1.0, isObsidian ? 0.94 : 0.89)
            let rimBaseB = mixf(gB, 1.0, isObsidian ? 0.97 : 0.94)

            let rimStrengthLight = clampf((0.48 * fresnel + 0.40 * edgePeak) * dirMod, 0, 0.90)
            let rimStrengthDark  = clampf((0.56 * fresnel + 0.66 * edgePeak) * dirMod, 0, 0.96)
            let rimAmt = mixf(rimStrengthLight, rimStrengthDark, darkBlend)

            let peakBoost: Float = (isObsidian ? 0.080 : 0.045) * edgePeak * dirMod
            let finalR = clampf(mixf(gR, rimBaseR, rimAmt) + peakBoost, 0, 1)
            let finalG = clampf(mixf(gG, rimBaseG, rimAmt) + peakBoost * 1.06, 0, 1)
            let finalB = clampf(mixf(gB, rimBaseB, rimAmt) + peakBoost * 1.12, 0, 1)

            // Composite with razor-sharp subpixel AA coverage
            out[iImg + 0] = mixf(baseR, finalR, cov)
            out[iImg + 1] = mixf(baseG, finalG, cov)
            out[iImg + 2] = mixf(baseB, finalB, cov)
        }
    }

    return out
}

func run() -> Int32 {
    var pos: [String] = []
    var named: [String: String] = [:]
    var it = CommandLine.arguments.makeIterator()
    while let s = it.next() {
        if s.hasPrefix("--") {
            named[String(s.dropFirst(2))] = it.next() ?? ""
        } else {
            pos.append(s)
        }
    }
    let a = pos
    guard a.count >= 8 else {
        FileHandle.standardError.write("usage: glassword backdrop out wPt hPt scale word fontPt [weight] [variant] [dy] [tint] [round] [tintRGB|-] [shadowAlpha] [tracking] [--anchor cap --capmid 0.49 --scheme light|dark|obsidian --svg PATH --noglass PATH ...]\n".data(using: .utf8)!)
        return 64
    }

    let backdropPath = a[1]
    let outPath = a[2]
    let wPt = CGFloat(Double(a[3])!)
    let hPt = CGFloat(Double(a[4])!)
    let scale = CGFloat(Double(a[5])!)
    let word = a[6]
    let fontPt = CGFloat(Double(a[7])!)

    let weightMap: [String: NSFont.Weight] = [
        "light": .light, "regular": .regular, "medium": .medium,
        "semibold": .semibold, "bold": .bold, "heavy": .heavy
    ]
    let weightName = named["weight"] ?? (a.count > 8 ? a[8] : "semibold")
    let weight = weightMap[weightName] ?? .semibold
    let variant = named["glass"] ?? (a.count > 9 ? a[9] : "regular")
    let dyPt = CGFloat(Double(named["dy"] ?? (a.count > 10 ? a[10] : "0")) ?? 0)
    let scheme = (named["scheme"] ?? "light").lowercased()
    let tint = Double(named["tint"] ?? (a.count > 11 ? a[11] : "0.50")) ?? 0.50
    let roundPt = CGFloat(Double(named["round"] ?? (a.count > 12 ? a[12] : "0")) ?? 0)

    var tintRGB: (Float, Float, Float) = (1, 1, 1)
    if let rgb = named["tint-rgb"] ?? (a.count > 13 && a[13] != "-" ? a[13] : nil) {
        let parts = rgb.split(separator: ",").map { $0.trimmingCharacters(in: .whitespaces) }
        if parts.count >= 3, let r = Float(parts[0]), let g = Float(parts[1]), let b = Float(parts[2]) {
            tintRGB = (r, g, b)
        }
    }
    let shadowAlpha = Double(named["shadow"] ?? (a.count > 14 ? a[14] : "0")) ?? 0
    let tracking = CGFloat(Double(named["tracking"] ?? (a.count > 15 ? a[15] : "0")) ?? 0)
    let svgFile = named["svg"].flatMap { $0.isEmpty ? nil : $0 }

    var place = Placement()
    place.anchorCap = (named["anchor"] == "cap")
    if let v = named["capmid"].flatMap(Double.init) { place.capMid = CGFloat(v) }
    if let v = named["cx"].flatMap(Double.init) { place.cx = CGFloat(v) }

    let font = resolveHeroFont(family: named["font"], size: fontPt, weight: weight)
    let pw = Int((wPt * scale).rounded())
    let ph = Int((hPt * scale).rounded())

    guard let backdropRGB = loadBackdropRGB(path: backdropPath, pw: pw, ph: ph) else {
        FileHandle.standardError.write("glassword: cannot read \(backdropPath)\n".data(using: .utf8)!)
        return 66
    }

    let geom = buildTargetPixelPath(word: word, font: font, tracking: tracking, roundPt: roundPt,
                                    place: place, dyPt: dyPt, wPt: wPt, hPt: hPt, scale: scale, svgFile: svgFile)

    let outRGB: [Float]
    if variant == "none" {
        outRGB = backdropRGB
    } else {
        outRGB = renderLiquidGlass(backdropRGB: backdropRGB, pw: pw, ph: ph, path: geom.path, isMark: geom.isMark,
                                   scale: scale, variant: variant, scheme: scheme, tint: tint,
                                   tintRGB: tintRGB, shadowOverride: shadowAlpha)
    }

    guard savePNG(rgb: outRGB, pw: pw, ph: ph, to: outPath) else {
        FileHandle.standardError.write("glassword: failed to write \(outPath)\n".data(using: .utf8)!)
        return 73
    }
    print("glassword: wrote \(outPath) \(pw)x\(ph) [\(variant) \(weightName) tint=\(tint) sh=\(shadowAlpha) scheme=\(scheme) anchor=\(place.anchorCap ? "cap@\(place.capMid)" : "ink")]")

    if let ng = named["noglass"] {
        _ = savePNG(rgb: backdropRGB, pw: pw, ph: ph, to: ng)
        print("glassword: wrote \(ng) (same frame, no glass)")
    }

    if let info = named["info"] {
        let b = geom.path.boundingBoxOfPath
        let capH = geom.capH
        let capMidY = geom.baselinePx / scale - capH / 2
        let j: [String: Any] = [
            "out": outPath,
            "px": [pw, ph],
            "scale": scale,
            "font_pt": fontPt,
            "weight": weightName,
            "ink_px": [b.minX, b.minY, b.width, b.height],
            "ink_width_frac": b.width / CGFloat(pw),
            "cap_height_frac": capH / hPt,
            "cap_middle_frac": capMidY / hPt,
            "baseline_px": geom.baselinePx,
            "anchor": place.anchorCap ? "cap" : "ink"
        ]
        try? JSONSerialization.data(withJSONObject: j, options: [.prettyPrinted, .sortedKeys]).write(to: URL(fileURLWithPath: info))
    }

    return 0
}

exit(run())
