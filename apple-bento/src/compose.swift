// compose: Apple Bento v3 composer.
// Deterministic CoreGraphics + CoreText. SF Pro comes from the system font (CoreText applies its
// optical size and size-specific tracking), tiles use SwiftUI continuous-corner rounded rects,
// emphasis type is clipped to a gradient, and every real-UI render is placed at <= 1:1
// (upscaling is refused). See ../spec.md for the measured numbers and layout.json schema.
//
// usage: compose <layout.json> <out.png> [--layers DIR] [--manifest out.json] [--guides out.png]
//
// v3 fields (all optional):
//   canvas.version          3 = text gradients default to horizontal
//   canvas.min_ui_text_px   legibility floor for placed UI text (default 20 * W / 3840)
//   defaults.font_family    optional PostScript/family name (default: system SF Pro)
//   text block "gradient"   any array of hex stops, or "brand" / "accent" (uses defaults.brand_gradient)
//   text block "gradient_dir"  "horizontal" (one left-to-right mapping across the block's ink box)
//                           | "vertical" (per line, ascent to descent)
//   text block "gradient_locations"  stop positions 0..1 (default evenly spaced)
//   text block "wrap": "balance"  two balanced lines when one does not fit its box; never shrunk
//   layer "min_text_pt"     smallest UI font point size in the render (0 = no text); with render_scale
//                           gives placed px = pt * render_scale * scale, refused below the floor
//   bg.linear {stops, angle (CSS degrees, 180 = top to bottom), locations}, bg.rings {...}, bg.scrim
import Foundation
import AppKit
import SwiftUI
@preconcurrency import CoreText
import ImageIO
import CryptoKit

// MARK: - JSON helpers
typealias J = [String: Any]
func num(_ v: Any?, _ d: Double = 0) -> Double { (v as? NSNumber)?.doubleValue ?? d }
func rect(_ v: Any?) -> CGRect? {
    guard let a = v as? [Any], a.count == 4 else { return nil }
    return CGRect(x: num(a[0]), y: num(a[1]), width: num(a[2]), height: num(a[3]))
}
/// Tile rects are snapped to whole pixels: crisp edges, and layer PNGs recompose the still cleanly.
func snapped(_ r: CGRect) -> CGRect {
    let x0 = r.minX.rounded(), y0 = r.minY.rounded()
    return CGRect(x: x0, y: y0, width: r.maxX.rounded() - x0, height: r.maxY.rounded() - y0)
}
func color(_ v: Any?, _ d: CGColor = CGColor(gray: 0, alpha: 1)) -> CGColor {
    guard var s = v as? String else { return d }
    if s.hasPrefix("#") { s.removeFirst() }
    var alpha: CGFloat = 1
    if s.count == 8 { alpha = CGFloat(Int(s.suffix(2), radix: 16)!) / 255; s = String(s.prefix(6)) }
    guard s.count == 6, let i = Int(s, radix: 16) else { return d }
    return CGColor(srgbRed: CGFloat((i >> 16) & 255) / 255, green: CGFloat((i >> 8) & 255) / 255, blue: CGFloat(i & 255) / 255, alpha: alpha)
}
func fail(_ s: String) -> Never { FileHandle.standardError.write(("compose: " + s + "\n").data(using: .utf8)!); exit(1) }

let args = CommandLine.arguments
guard args.count >= 3 else { fail("usage: compose layout.json out.png [--layers DIR] [--manifest m.json] [--guides g.png]") }
let layoutURL = URL(fileURLWithPath: args[1])
let baseDir = layoutURL.deletingLastPathComponent()
func opt(_ k: String) -> String? { if let i = args.firstIndex(of: k), i + 1 < args.count { return args[i + 1] }; return nil }
let layout = try! JSONSerialization.jsonObject(with: Data(contentsOf: layoutURL)) as! J
let canvas = layout["canvas"] as! J
let CW = Int(num(canvas["w"])), CH = Int(num(canvas["h"]))
let field = color(canvas["field"], CGColor(srgbRed: 233 / 255, green: 233 / 255, blue: 233 / 255, alpha: 1))
let defaults = layout["defaults"] as? J ?? [:]
let radiusDefault = num(layout["radius"], 72)
let canvasVersion = num(canvas["version"], 3)
let defaultGradientDir = (defaults["gradient_dir"] as? String) ?? (canvasVersion >= 3 ? "horizontal" : "vertical")
let minUITextPx = num(canvas["min_ui_text_px"], 20 * Double(CW) / 3840)
let defaultFontFamily = (defaults["font_family"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
let defaultBrandStops: [String] = (defaults["brand_gradient"] as? [Any])?.compactMap { $0 as? String } ?? ["#1D4ED8", "#3B82F6", "#06B6D4"]
var quiet = false
var legibility: [J] = []
func note(_ s: String) { if !quiet { FileHandle.standardError.write(("compose: " + s + "\n").data(using: .utf8)!) } }

func path(_ p: String) -> String { p.hasPrefix("/") ? p : (p.hasPrefix("~") ? (p as NSString).expandingTildeInPath : baseDir.appendingPathComponent(p).path) }

// MARK: - images (cached), sha256 for provenance
var imageCache: [String: CGImage] = [:]
var shaCache: [String: String] = [:]
func image(_ p: String) -> CGImage {
    let f = path(p)
    if let i = imageCache[f] { return i }
    guard let src = CGImageSourceCreateWithURL(URL(fileURLWithPath: f) as CFURL, nil),
          let img = CGImageSourceCreateImageAtIndex(src, 0, [kCGImageSourceShouldCache: true] as CFDictionary) else { fail("cannot read image \(f)") }
    imageCache[f] = img
    let d = try! Data(contentsOf: URL(fileURLWithPath: f))
    shaCache[f] = SHA256.hash(data: d).map { String(format: "%02x", $0) }.joined()
    return img
}

/// RGBA8 pixels of an image (premultiplied, top row first)
func pixels(_ img: CGImage) -> [UInt8] {
    var b = [UInt8](repeating: 0, count: img.width * img.height * 4)
    let cx = CGContext(data: &b, width: img.width, height: img.height, bitsPerComponent: 8, bytesPerRow: img.width * 4,
                       space: CGColorSpace(name: CGColorSpace.sRGB)!, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    cx.draw(img, in: CGRect(x: 0, y: 0, width: img.width, height: img.height))
    return b
}
/// Bounding box of alpha > 0, padded
func alphaBounds(_ img: CGImage, pad: CGFloat) -> CGRect {
    let b = pixels(img); let w = img.width, h = img.height
    var x0 = w, y0 = h, x1 = -1, y1 = -1
    for y in 0..<h { for x in 0..<w where b[(y * w + x) * 4 + 3] > 0 { x0 = min(x0, x); x1 = max(x1, x); y0 = min(y0, y); y1 = max(y1, y) } }
    let r = CGRect(x: CGFloat(x0) - pad, y: CGFloat(y0) - pad, width: CGFloat(x1 - x0 + 1) + 2 * pad, height: CGFloat(y1 - y0 + 1) + 2 * pad)
    return r.intersection(CGRect(x: 0, y: 0, width: w, height: h))
}
/// Nil when the outer 2 px ring is clean on every side the tile does not cut
func ringProblem(_ img: CGImage, cut: (left: Bool, top: Bool, right: Bool, bottom: Bool), matte: CGColor?) -> String? {
    let b = pixels(img); let w = img.width, h = img.height
    var mr = 255.0, mg = 255.0, mb = 255.0
    if let m = matte, let comps = m.converted(to: CGColorSpace(name: CGColorSpace.sRGB)!, intent: .defaultIntent, options: nil)?.components, comps.count >= 3 {
        mr = Double(comps[0]) * 255; mg = Double(comps[1]) * 255; mb = Double(comps[2]) * 255
    }
    func clean(_ x: Int, _ y: Int) -> Bool {
        let i = (y * w + x) * 4
        if b[i + 3] == 0 { return true }
        if matte != nil && b[i + 3] == 255 { return abs(Double(b[i]) - mr) <= 2 && abs(Double(b[i + 1]) - mg) <= 2 && abs(Double(b[i + 2]) - mb) <= 2 }
        return false
    }
    let sides: [(String, Bool, [(Int, Int)])] = [
        ("left", cut.left, (0..<h).flatMap { y in [(0, y), (1, y)] }),
        ("right", cut.right, (0..<h).flatMap { y in [(w - 1, y), (w - 2, y)] }),
        ("top", cut.top, (0..<w).flatMap { x in [(x, 0), (x, 1)] }),
        ("bottom", cut.bottom, (0..<w).flatMap { x in [(x, h - 1), (x, h - 2)] }),
    ]
    for (name, isCut, pts) in sides where !isCut {
        let bad = pts.filter { !clean($0.0, $0.1) }.count
        if bad > 0 { return "has \(bad) visible pixels in its outer 2 px ring on the \(name) side" }
    }
    return nil
}

// MARK: - context (top-left origin, pixel units)
let sRGB = CGColorSpace(name: CGColorSpace.sRGB)!
func makeContext(_ w: Int, _ h: Int) -> CGContext {
    let c = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: 0, space: sRGB,
                      bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    c.translateBy(x: 0, y: CGFloat(h)); c.scaleBy(x: 1, y: -1)
    c.interpolationQuality = .high
    c.setShouldAntialias(true); c.setAllowsFontSmoothing(false); c.setShouldSmoothFonts(false)
    c.setShouldSubpixelPositionFonts(true); c.setAllowsFontSubpixelPositioning(true)
    return c
}
func writePNG(_ img: CGImage, _ f: String) {
    let d = CGImageDestinationCreateWithURL(URL(fileURLWithPath: f) as CFURL, "public.png" as CFString, 1, nil)!
    CGImageDestinationAddImage(d, img, nil); CGImageDestinationFinalize(d)
}
/// SwiftUI continuous-corner rounded rectangle (squircle)
func tilePath(_ r: CGRect, _ radius: CGFloat) -> CGPath {
    RoundedRectangle(cornerRadius: radius, style: .continuous).path(in: r).cgPath
}

// MARK: - type
func weight(_ s: Any?) -> NSFont.Weight {
    switch (s as? String) ?? "medium" {
    case "regular": return .regular; case "medium": return .medium; case "semibold": return .semibold
    case "bold": return .bold; case "heavy": return .heavy; case "light": return .light; default: return .medium }
}
func font(_ px: Double, _ w: Any?) -> CTFont {
    let wt = weight(w)
    if !defaultFontFamily.isEmpty && !["SF Pro", "SF Pro Display", "system", ".AppleSystemUIFont"].contains(defaultFontFamily) {
        let desc = NSFontDescriptor(fontAttributes: [
            .family: defaultFontFamily,
            .traits: [NSFontDescriptor.TraitKey.weight: wt]
        ])
        if let custom = NSFont(descriptor: desc, size: CGFloat(px)) {
            return custom as CTFont
        }
    }
    return NSFont.systemFont(ofSize: CGFloat(px), weight: wt) as CTFont
}
struct Line { let line: CTLine; let width: CGFloat; let ascent: CGFloat; let descent: CGFloat; let cap: CGFloat; let ink: CGRect }
func makeLine(_ text: String, _ f: CTFont, tracking: Double = 0) -> Line {
    var attrs: [NSAttributedString.Key: Any] = [.font: f]
    if tracking != 0 { attrs[.kern] = tracking }
    attrs[NSAttributedString.Key(kCTForegroundColorFromContextAttributeName as String)] = true
    let l = CTLineCreateWithAttributedString(NSAttributedString(string: text, attributes: attrs))
    var a: CGFloat = 0, d: CGFloat = 0, lead: CGFloat = 0
    let w = CGFloat(CTLineGetTypographicBounds(l, &a, &d, &lead))
    let ink = CTLineGetImageBounds(l, nil)
    return Line(line: l, width: w, ascent: a, descent: d, cap: CTFontGetCapHeight(f), ink: ink)
}
/// The line's glyph outlines in the flipped (top-left) context, baseline at (x, baseline).
func glyphPath(_ l: Line, x: CGFloat, baseline: CGFloat) -> CGPath {
    let p = CGMutablePath()
    for run in CTLineGetGlyphRuns(l.line) as! [CTRun] {
        let n = CTRunGetGlyphCount(run)
        var glyphs = [CGGlyph](repeating: 0, count: n); var pos = [CGPoint](repeating: .zero, count: n)
        CTRunGetGlyphs(run, CFRange(location: 0, length: n), &glyphs)
        CTRunGetPositions(run, CFRange(location: 0, length: n), &pos)
        let rf = (CTRunGetAttributes(run) as NSDictionary)[kCTFontAttributeName] as! CTFont
        for i in 0..<n {
            if let g = CTFontCreatePathForGlyph(rf, glyphs[i], nil) {
                p.addPath(g, transform: CGAffineTransform(a: 1, b: 0, c: 0, d: -1, tx: x + pos[i].x, ty: baseline - pos[i].y))
            }
        }
    }
    return p
}
/// Draw a CTLine with its baseline at (x, baseline) in the flipped (top-left) context.
func draw(_ c: CGContext, _ l: Line, x: CGFloat, baseline: CGFloat) {
    c.saveGState()
    c.textMatrix = CGAffineTransform(scaleX: 1, y: -1)
    c.textPosition = CGPoint(x: x, y: baseline)
    CTLineDraw(l.line, c)
    c.restoreGState()
}

struct TextSpec {
    var lines: [(text: String, px: Double, weight: Any?, color: CGColor?, gradient: [CGColor]?, tracking: Double)]
    var leading: Double
    var align: String
    var gradientDir = "horizontal"
    var gradientLocations: [CGFloat]? = nil
}
func blockMetrics(_ t: TextSpec) -> (lines: [Line], advances: [CGFloat], height: CGFloat) {
    var ls: [Line] = [], adv: [CGFloat] = []
    for (i, l) in t.lines.enumerated() {
        let L = makeLine(l.text, font(l.px, l.weight), tracking: l.tracking)
        ls.append(L)
        adv.append(i == 0 ? 0 : CGFloat(l.px * t.leading))
    }
    let h = adv.reduce(0, +)
    return (ls, adv, h)
}
@discardableResult
func drawBlock(_ c: CGContext, _ t: TextSpec, box: CGRect, firstBaseline: CGFloat) -> CGRect {
    let m = blockMetrics(t)
    var placed: [(x: CGFloat, y: CGFloat)] = []
    var y = firstBaseline
    var ink = CGRect.null
    for (i, L) in m.lines.enumerated() {
        y += m.advances[i]
        let x: CGFloat
        switch t.align {
        case "left": x = box.minX
        case "right": x = box.maxX - L.width
        default: x = box.midX - L.width / 2
        }
        placed.append((x, y))
        ink = ink.union(CGRect(x: x + L.ink.minX, y: y - L.ink.maxY, width: L.ink.width, height: L.ink.height))
    }
    for (i, L) in m.lines.enumerated() {
        let spec = t.lines[i]
        let (x, y) = placed[i]
        if let g = spec.gradient {
            let locs = (t.gradientLocations?.count == g.count) ? t.gradientLocations : nil
            let grad = CGGradient(colorsSpace: sRGB, colors: g as CFArray, locations: locs)!
            c.saveGState()
            c.addPath(glyphPath(L, x: x, baseline: y)); c.clip()
            if t.gradientDir == "horizontal" {
                c.drawLinearGradient(grad, start: CGPoint(x: ink.minX, y: 0), end: CGPoint(x: ink.maxX, y: 0), options: [.drawsBeforeStartLocation, .drawsAfterEndLocation])
            } else {
                let top = y - L.ascent, bottom = y + L.descent
                c.drawLinearGradient(grad, start: CGPoint(x: 0, y: top), end: CGPoint(x: 0, y: bottom), options: [.drawsBeforeStartLocation, .drawsAfterEndLocation])
            }
            c.restoreGState()
        } else {
            c.saveGState()
            c.setFillColor(spec.color ?? color(defaults["label_color"], color("#1D1D1F")))
            draw(c, L, x: x, baseline: y)
            c.restoreGState()
        }
    }
    return ink
}
func gradientStops(_ v: Any?) -> [CGColor]? {
    if let s = v as? String, ["brand", "accent", "default"].contains(s) {
        return defaultBrandStops.map { color($0) }
    }
    guard let a = v as? [Any] else { return nil }
    return a.map { color($0) }
}
func textSpec(_ j: J, defaultPx: Double, defaultWeight: String, defaultColor: CGColor?) -> TextSpec {
    var lines: [(String, Double, Any?, CGColor?, [CGColor]?, Double)] = []
    let px = num(j["px"], defaultPx), w = j["weight"] ?? defaultWeight
    let col = j["color"] != nil ? color(j["color"]) : defaultColor
    let grad = gradientStops(j["gradient"])
    let tr = num(j["tracking"], 0)
    if let arr = j["lines"] as? [Any] {
        for e in arr {
            if let s = e as? String { lines.append((s, px, w, col, grad, tr)) }
            else if let o = e as? J {
                lines.append((o["text"] as! String, num(o["px"], px), o["weight"] ?? w,
                              o["color"] != nil ? color(o["color"]) : (o["gradient"] == nil ? col : nil),
                              gradientStops(o["gradient"]) ?? (o["color"] == nil ? grad : nil), num(o["tracking"], tr)))
            }
        }
    } else if let s = j["text"] as? String {
        for part in s.components(separatedBy: "\n") { lines.append((part, px, w, col, grad, tr)) }
    }
    var t = TextSpec(lines: lines.map { (text: $0.0, px: $0.1, weight: $0.2, color: $0.3, gradient: $0.4, tracking: $0.5) },
                     leading: num(j["leading"], 1.16), align: (j["align"] as? String) ?? "center")
    t.gradientDir = (j["gradient_dir"] as? String) ?? defaultGradientDir
    if !["horizontal", "vertical"].contains(t.gradientDir) { fail("gradient_dir must be horizontal or vertical, got \(t.gradientDir)") }
    t.gradientLocations = (j["gradient_locations"] as? [Any])?.map { CGFloat(num($0)) }
    return t
}

// MARK: - procedural backgrounds (v3): computed in Double per pixel with triangular dither
typealias RGB = (r: Double, g: Double, b: Double)
func rgbOf(_ c: CGColor) -> RGB {
    let k = c.converted(to: sRGB, intent: .defaultIntent, options: nil)?.components ?? [0, 0, 0, 1]
    return (Double(k[0]), Double(k[1]), Double(k[2]))
}
@inline(__always) func lerp(_ p: RGB, _ q: RGB, _ t: Double) -> RGB { (p.r + (q.r - p.r) * t, p.g + (q.g - p.g) * t, p.b + (q.b - p.b) * t) }
@inline(__always) func hashU(_ x: Int, _ y: Int, _ s: Int) -> Double {
    var h = UInt32(truncatingIfNeeded: x &* 374761393 &+ y &* 668265263 &+ s &* 2246822519)
    h = (h ^ (h >> 13)) &* 1274126177; h = h ^ (h >> 16)
    return Double(h & 0xFFFF) / 65535.0
}
func ditheredImage(_ w: Int, _ h: Int, _ f: (Double, Double) -> RGB) -> CGImage {
    var buf = [UInt8](repeating: 255, count: w * h * 4)
    for y in 0..<h {
        for x in 0..<w {
            let c = f(Double(x) + 0.5, Double(y) + 0.5)
            let i = (y * w + x) * 4
            for (k, v) in [c.r, c.g, c.b].enumerated() {
                let d = hashU(x, y, k) + hashU(x, y, k + 3) - 1
                buf[i + k] = UInt8(max(0, min(255, (v * 255 + d).rounded())))
            }
        }
    }
    let cx = CGContext(data: &buf, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4, space: sRGB, bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
    return cx.makeImage()!
}
func sampleStops(_ stops: [RGB], _ locs: [Double], _ t: Double) -> RGB {
    if t <= locs[0] { return stops[0] }
    for i in 1..<stops.count where t <= locs[i] {
        let span = max(locs[i] - locs[i - 1], 1e-9)
        return lerp(stops[i - 1], stops[i], (t - locs[i - 1]) / span)
    }
    return stops[stops.count - 1]
}
func linearBG(_ j: J, _ w: Int, _ h: Int, _ id: String) -> CGImage {
    guard let st = (j["stops"] as? [Any])?.map({ rgbOf(color($0)) }), st.count >= 2 else { fail("\(id): bg.linear needs at least two stops") }
    let locs = (j["locations"] as? [Any])?.map { num($0) } ?? (0..<st.count).map { Double($0) / Double(st.count - 1) }
    if locs.count != st.count { fail("\(id): bg.linear locations and stops differ in count") }
    let th = num(j["angle"], 180) * .pi / 180
    let dx = sin(th), dy = -cos(th)
    let L = abs(Double(w) * dx) + abs(Double(h) * dy)
    let cx = Double(w) / 2, cy = Double(h) / 2
    return ditheredImage(w, h) { x, y in sampleStops(st, locs, ((x - cx) * dx + (y - cy) * dy) / L + 0.5) }
}
func ringsBG(_ j: J, _ w: Int, _ h: Int) -> CGImage {
    let base = rgbOf(color(j["base"] ?? "#FFFFFF")), col = rgbOf(color(j["color"] ?? "#3B82F6"))
    let ctr = (j["center"] as? [Any]).map { (num($0[0], 0.5), num($0[1], 0.5)) } ?? (0.5, 0.5)
    let n = Int(num(j["count"], 8)), sp = num(j["spacing"], 36), wd = max(num(j["width"], 14), 0.5)
    let op = num(j["opacity"], 0.12), start = num(j["start"], sp), fall = num(j["falloff"], 0.35)
    let glow = num(j["glow"], 0), glowR = num(j["glow_radius"], 2 * start)
    let cx = ctr.0 * Double(w), cy = ctr.1 * Double(h)
    return ditheredImage(w, h) { x, y in
        let r = hypot(x - cx, y - cy)
        var a = 0.0
        for k in 0..<max(n, 0) {
            let rk = start + Double(k) * sp
            let d = r - rk
            let s = d < 0 ? d / (wd * 0.35) : d / wd
            let fk = n > 1 ? 1 + (fall - 1) * Double(k) / Double(n - 1) : 1
            a += op * fk * exp(-s * s)
        }
        if glow > 0 { a += glow * exp(-pow(r / glowR, 2)) }
        return lerp(base, col, min(1, a))
    }
}
/// bg.sonic_arcs: directional acoustic/signal arcs radiating left & right (or along a chosen angle) from center.
func sonicArcsBG(_ j: J, _ w: Int, _ h: Int) -> CGImage {
    let base = rgbOf(color(j["base"] ?? "#FFFFFF")), col = rgbOf(color(j["color"] ?? "#2563EB"))
    let ctr = (j["center"] as? [Any]).map { (num($0[0], 0.5), num($0[1], 0.44)) } ?? (0.5, 0.44)
    let n = Int(num(j["count"], 5)), sp = num(j["spacing"], 54), wd = max(num(j["width"], 12), 1.0)
    let op = num(j["opacity"], 0.18), start = num(j["start"], 110), fall = num(j["falloff"], 0.28)
    let spreadDeg = num(j["spread"], 42) * .pi / 180.0
    let bilateral = (j["bilateral"] as? Bool) ?? true
    let axisDeg = num(j["angle"], 0) * .pi / 180.0
    let cx = ctr.0 * Double(w), cy = ctr.1 * Double(h)
    return ditheredImage(w, h) { x, y in
        let dx = x - cx, dy = y - cy
        let r = hypot(dx, dy)
        let theta = atan2(dy, dx)
        func angularMask(_ target: Double) -> Double {
            var diff = abs(theta - target)
            if diff > .pi { diff = 2 * .pi - diff }
            return exp(-pow(diff / max(spreadDeg, 0.05), 4))
        }
        let ang = bilateral ? max(angularMask(axisDeg), angularMask(axisDeg + .pi)) : angularMask(axisDeg)
        var a = 0.0
        for k in 0..<max(n, 0) {
            let rk = start + Double(k) * sp
            let d = (r - rk) / wd
            let fk = n > 1 ? 1 + (fall - 1) * Double(k) / Double(n - 1) : 1
            a += op * fk * exp(-d * d) * ang
        }
        return lerp(base, col, min(1, a))
    }
}
/// bg.pulse_rings: luminous concentric halo rings with a soft center glow (ideal on dark or light tiles).
func pulseRingsBG(_ j: J, _ w: Int, _ h: Int) -> CGImage {
    let base = rgbOf(color(j["base"] ?? "#0C0E14")), col = rgbOf(color(j["color"] ?? "#3B82F6"))
    let ctr = (j["center"] as? [Any]).map { (num($0[0], 0.5), num($0[1], 0.44)) } ?? (0.5, 0.44)
    let n = Int(num(j["count"], 5)), sp = num(j["spacing"], 64), wd = max(num(j["width"], 22), 1.0)
    let op = num(j["opacity"], 0.22), start = num(j["start"], 92), glow = num(j["glow"], 0.26)
    let cx = ctr.0 * Double(w), cy = ctr.1 * Double(h)
    return ditheredImage(w, h) { x, y in
        let r = hypot(x - cx, y - cy)
        var a = glow * exp(-pow(r / (start * 2.2), 2))
        for k in 0..<max(n, 0) {
            let rk = start + Double(k) * sp
            let d = (r - rk) / wd
            let fk = pow(0.76, Double(k))
            a += op * fk * exp(-d * d)
        }
        return lerp(base, col, min(1, a))
    }
}
/// bg.mesh: soft multi-point studio mesh gradient (colors + optional points [[fx,fy],...]), zero banding.
func meshBG(_ j: J, _ w: Int, _ h: Int, _ id: String) -> CGImage {
    guard let cols = (j["colors"] as? [Any])?.map({ rgbOf(color($0)) }), cols.count >= 2 else {
        fail("\(id): bg.mesh needs at least two colors")
    }
    let defaultPts: [(Double, Double)] = [(0.15, 0.18), (0.85, 0.22), (0.20, 0.85), (0.85, 0.82), (0.50, 0.50)]
    let rawPts = j["points"] as? [Any]
    let pts: [(Double, Double)] = cols.indices.map { i in
        if let rp = rawPts, i < rp.count, let a = rp[i] as? [Any], a.count == 2 {
            return (num(a[0], 0.5), num(a[1], 0.5))
        }
        return defaultPts[i % defaultPts.count]
    }
    let power = num(j["power"], 2.4)
    return ditheredImage(w, h) { x, y in
        let u = x / Double(w), v = y / Double(h)
        var r = 0.0, g = 0.0, b = 0.0, wsum = 0.0
        for i in cols.indices {
            let d = hypot(u - pts[i].0, v - pts[i].1) + 0.18
            let wt = 1.0 / pow(d, power)
            r += cols[i].r * wt; g += cols[i].g * wt; b += cols[i].b * wt; wsum += wt
        }
        return (r / wsum, g / wsum, b / wsum)
    }
}

/// Smoothstep helper for razor-sharp analytic anti-aliasing
@inline(__always) func smoothstep(_ e0: Double, _ e1: Double, _ x: Double) -> Double {
    let t = max(0.0, min(1.0, (x - e0) / max(e1 - e0, 1e-9)))
    return t * t * (3.0 - 2.0 * t)
}
/// bg.dot_matrix: Apple precision studio micro-dot grid with smooth radial edge vignette.
func dotMatrixBG(_ j: J, _ w: Int, _ h: Int) -> CGImage {
    let base = rgbOf(color(j["base"] ?? "#FFFFFF"))
    let col = rgbOf(color(j["color"] ?? "#1D4ED8"))
    let sp = max(num(j["spacing"], 26), 6.0)
    let rad = max(num(j["dot_radius"], 2.8), 0.7)
    let op = num(j["opacity"], 0.18)
    let ctr = (j["center"] as? [Any]).map { (num($0[0], 0.5), num($0[1], 0.45)) } ?? (num(j["cx"], 0.5), num(j["cy"], 0.45))
    let falloff = max(num(j["falloff"], 0.44), 0.12)
    let innerClear = max(num(j["inner_clear"], 0.0), 0.0)
    let cx = ctr.0 * Double(w), cy = ctr.1 * Double(h)
    let maxR = hypot(Double(w) * 0.5, Double(h) * 0.5) * (falloff * 1.45)
    return ditheredImage(w, h) { x, y in
        let dx = x - cx, dy = y - cy
        let gx = dx - (dx / sp).rounded() * sp
        let gy = dy - (dy / sp).rounded() * sp
        let d = hypot(gx, gy)
        let r = hypot(dx, dy)
        let vig = exp(-pow(r / max(maxR, 1.0), 2.3))
        let clearMask = innerClear > 0 ? smoothstep(innerClear * 0.65, innerClear, r) : 1.0
        // Gentle optical dot-size taper near perimeter for Apple studio refinement
        let localRad = rad * (0.72 + 0.28 * vig)
        let dotA = (1.0 - smoothstep(localRad - 0.65, localRad + 0.65, d)) * vig * clearMask
        return lerp(base, col, min(1.0, op * dotA))
    }
}
/// bg.radial_ticks: Apple chronograph / precision dial radial ticks (major + minor hairlines).
func radialTicksBG(_ j: J, _ w: Int, _ h: Int) -> CGImage {
    let base = rgbOf(color(j["base"] ?? "#FFFFFF"))
    let col = rgbOf(color(j["color"] ?? "#10B981"))
    let count = max(Int(num(j["count"], 60)), 12)
    let majorEvery = max(Int(num(j["major_every"], 5)), 1)
    let innerR = max(num(j["inner_r"], 148), 20.0)
    let outerR = max(num(j["outer_r"], 238), innerR + 12.0)
    let minorW = max(num(j["minor_width"], 1.5), 0.5)
    let majorW = max(num(j["major_width"], 2.8), minorW)
    let op = num(j["opacity"], 0.24)
    let ctr = (j["center"] as? [Any]).map { (num($0[0], 0.5), num($0[1], 0.42)) } ?? (num(j["cx"], 0.5), num(j["cy"], 0.42))
    let falloff = num(j["falloff"], 0.35)
    let cx = ctr.0 * Double(w), cy = ctr.1 * Double(h)
    let step = (2.0 * .pi) / Double(count)
    return ditheredImage(w, h) { x, y in
        let dx = x - cx, dy = y - cy
        let r = hypot(dx, dy)
        if r < innerR - 4 || r > outerR + 4 { return base }
        var th = atan2(dy, dx) + .pi * 0.5
        if th < 0 { th += 2.0 * .pi }
        let rawIdx = (th / step).rounded()
        let idx = (Int(rawIdx) % count + count) % count
        let isMajor = (idx % majorEvery == 0)
        let dTheta = abs(th - rawIdx * step)
        let dPerp = r * dTheta
        let halfW = (isMajor ? majorW : minorW) * 0.5
        let span = outerR - innerR
        let r0 = isMajor ? innerR : innerR + span * 0.22
        let r1 = isMajor ? outerR : outerR - span * 0.22
        let capIn = smoothstep(r0 - 0.8, r0 + 0.8, r)
        let capOut = 1.0 - smoothstep(r1 - 0.8, r1 + 0.8, r)
        let lineA = (1.0 - smoothstep(halfW - 0.65, halfW + 0.65, dPerp)) * capIn * capOut
        let tRad = max(0.0, min(1.0, (r - r0) / max(r1 - r0, 1.0)))
        let radFade = 1.0 - falloff * tRad
        let strength = (isMajor ? 1.0 : 0.52) * radFade
        return lerp(base, col, min(1.0, op * strength * lineA))
    }
}
/// bg.caustic_bands: delicate Apple Liquid Glass sweeping optical caustic light ribbons.
func causticBandsBG(_ j: J, _ w: Int, _ h: Int) -> CGImage {
    let base = rgbOf(color(j["base"] ?? "#FFFFFF"))
    let col = rgbOf(color(j["color"] ?? "#2563EB"))
    let acc = rgbOf(color(j["accent_color"] ?? j["accent"] ?? j["color"] ?? "#06B6D4"))
    let angleDeg = num(j["angle"], -26.0)
    let bands = max(Int(num(j["bands"], 3)), 1)
    let op = num(j["opacity"], 0.14)
    let curve = num(j["curve"], 0.18)
    let th = angleDeg * .pi / 180.0
    let ca = cos(th), sa = sin(th)
    return ditheredImage(w, h) { x, y in
        let u = (x / Double(w)) - 0.5
        let v = (y / Double(h)) - 0.5
        // Rotated coordinates along and across the ribbon sweep
        let s = u * ca - v * sa
        let t = u * sa + v * ca
        var total = 0.0
        var mixW = 0.0
        for k in 0..<bands {
            let kf = Double(k) / Double(max(bands - 1, 1))
            let centerT = (kf - 0.5) * 0.56
            let phase = s * (3.1 + Double(k) * 0.55) + Double(k) * 1.15
            let bend = curve * sin(phase) + (curve * 0.35) * cos(phase * 1.7)
            let dist = t - (centerT + bend)
            let wMain = 0.11 + 0.03 * sin(s * 2.2 + Double(k))
            // Soft translucent glass ribbon + crisp delicate specular caustic ridge
            let body = exp(-pow(dist / wMain, 2.0))
            let ridge = 0.55 * exp(-pow((dist - wMain * 0.32) / (wMain * 0.24), 2.0))
            let bandVal = (body * 0.72 + ridge) * (1.0 - 0.16 * Double(k))
            total += bandVal
            mixW += bandVal * kf
        }
        // Soft natural vignette so ribbons breathe smoothly inside the squircle without edge harshness
        let edge = exp(-pow(hypot(u * 1.15, v * 1.25), 2.8) * 0.9)
        let a = min(1.0, op * total * edge)
        let ribbonCol = lerp(col, acc, total > 1e-6 ? min(1.0, mixW / total) : 0.5)
        return lerp(base, ribbonCol, a)
    }
}

// MARK: - tiles
var manifestTiles: [J] = []
var guideRects: [(CGRect, CGRect)] = []

func renderTile(_ t: J, into c: CGContext, origin: CGPoint) -> J {
    guard let r0raw = rect(t["rect"]) else { fail("tile without rect: \(t["id"] ?? "?")") }
    let r0 = snapped(r0raw)
    let id = (t["id"] as? String) ?? "tile"
    let local = CGRect(origin: .zero, size: r0.size)
    let rad = CGFloat(num(t["radius"], radiusDefault))
    let shape = tilePath(local, rad)
    var record: J = ["id": id, "rect": [r0.minX, r0.minY, r0.width, r0.height], "kind": t["kind"] ?? "tile"]
    var sources: [J] = []
    c.saveGState()
    c.translateBy(x: origin.x, y: origin.y)
    if (t["kind"] as? String) == "wall" {
        // Text group directly on the field (no tile body)
    } else {
        c.addPath(shape); c.clip()
        if let bg = t["bg"] as? String {
            c.setFillColor(color(bg)); c.fill(local)
        } else if let bg = t["bg"] as? J {
            if let g = gradientStops(bg["gradient"]) {
                let grad = CGGradient(colorsSpace: sRGB, colors: g as CFArray, locations: nil)!
                c.drawLinearGradient(grad, start: .zero, end: CGPoint(x: 0, y: local.height), options: [])
            }
            var proc: CGImage? = nil
            var procName = ""
            if let lj = bg["linear"] as? J { proc = linearBG(lj, Int(local.width), Int(local.height), id); procName = "linear" }
            if let rj = (bg["rings"] ?? bg["ripples"]) as? J { proc = ringsBG(rj, Int(local.width), Int(local.height)); procName = "rings" }
            if let aj = bg["sonic_arcs"] as? J { proc = sonicArcsBG(aj, Int(local.width), Int(local.height)); procName = "sonic_arcs" }
            if let pj = bg["pulse_rings"] as? J { proc = pulseRingsBG(pj, Int(local.width), Int(local.height)); procName = "pulse_rings" }
            if let dj = bg["dot_matrix"] as? J { proc = dotMatrixBG(dj, Int(local.width), Int(local.height)); procName = "dot_matrix" }
            if let tj = bg["radial_ticks"] as? J { proc = radialTicksBG(tj, Int(local.width), Int(local.height)); procName = "radial_ticks" }
            if let cj = bg["caustic_bands"] as? J { proc = causticBandsBG(cj, Int(local.width), Int(local.height)); procName = "caustic_bands" }
            if let mj = bg["mesh"] as? J { proc = meshBG(mj, Int(local.width), Int(local.height), id); procName = "mesh" }
            if let p = proc {
                c.saveGState(); c.translateBy(x: 0, y: local.height); c.scaleBy(x: 1, y: -1)
                c.draw(p, in: local); c.restoreGState()
                sources.append(["role": "background", "procedural": procName])
            }
            if let f = bg["image"] as? String {
                let img = image(f)
                let crop = rect(bg["crop"]) ?? r0
                let k = local.width / crop.width
                let kh = local.height / crop.height
                if abs(k - kh) > 0.002 { fail("\(id): bg crop aspect differs from the tile") }
                if k > 1.0005 && !(bg["allowUpscale"] as? Bool ?? false) { fail("\(id): bg would upscale x\(k)") }
                if let sub = img.cropping(to: crop) {
                    c.saveGState(); c.translateBy(x: 0, y: local.height); c.scaleBy(x: 1, y: -1)
                    c.draw(sub, in: local); c.restoreGState()
                }
                sources.append(["role": "background", "file": path(f), "sha256": shaCache[path(f)] ?? "", "crop": [crop.minX, crop.minY, crop.width, crop.height], "scale": k])
            }
            if let sc = bg["scrim"] as? J, let g = gradientStops(sc["colors"]) {
                let y0 = CGFloat(num(sc["y0"], 0)) * local.height
                let y1 = CGFloat(num(sc["y1"], 1)) * local.height
                let grad = CGGradient(colorsSpace: sRGB, colors: g as CFArray, locations: nil)!
                c.drawLinearGradient(grad, start: CGPoint(x: 0, y: y0), end: CGPoint(x: 0, y: y1), options: [])
            }
        } else {
            c.setFillColor(CGColor(gray: 1, alpha: 1)); c.fill(local)
        }
        // Element layers: each <= 1:1, uniform scale, native resolution, shadows never clipped
        for e in (t["layers"] as? [Any] ?? []) {
            guard let L = e as? J, let f = L["image"] as? String else { continue }
            let img = image(f)
            for bad in ["scale_x", "scale_y", "size", "w", "h", "stretch"] where L[bad] != nil {
                fail("\(id): layer \(f) sets '\(bad)': elements keep their native aspect, one uniform `scale` only")
            }
            if let rs = L["render_scale"] as? NSNumber, rs.doubleValue > 2.0001 && !(L["native"] as? Bool ?? false) {
                fail("\(id): \(f) has render_scale \(rs) without \"native\": true (confirm it was rendered natively, not magnified)")
            }
            var crop = rect(L["crop"]) ?? CGRect(x: 0, y: 0, width: img.width, height: img.height)
            if (L["crop"] as? String) == "alpha" { crop = alphaBounds(img, pad: CGFloat(num(L["pad"], 4))) }
            let k = CGFloat(num(L["scale"], 1))
            if k > 1.0005 { fail("\(id): layer \(f) would upscale x\(k)") }
            var leg: J = ["tile": id, "file": path(f), "min_ui_text_px": minUITextPx]
            if let mt = L["min_text_pt"] {
                let pt = num(mt)
                if pt <= 0 {
                    leg["status"] = "no_text"
                } else {
                    guard let rs = L["render_scale"] as? NSNumber else {
                        fail("\(id): layer \(f) declares min_text_pt but no render_scale (px per point of the source raster)")
                    }
                    let px = pt * rs.doubleValue * Double(k)
                    leg["min_text_pt"] = pt; leg["render_scale"] = rs; leg["scale"] = k; leg["min_text_px"] = px
                    note(String(format: "legibility %@ %@: %.1f pt x %.3g x %.4f = %.1f px (floor %.1f px)",
                                id, (f as NSString).lastPathComponent, pt, rs.doubleValue, Double(k), px, minUITextPx))
                    if px + 1e-6 < minUITextPx {
                        fail(String(format: "%@: %@ would place its smallest UI text at %.1f px, below canvas.min_ui_text_px %.1f. Place it larger (bigger tile, tighter crop, higher render_scale), or show less of it",
                                    id, f, px, minUITextPx))
                    }
                    leg["status"] = "ok"
                }
            } else {
                leg["status"] = "undeclared"
            }
            if !quiet { legibility.append(leg) }
            let at = (L["at"] as? [Any]).map { CGPoint(x: num($0[0]), y: num($0[1])) } ?? .zero
            let dst = CGRect(x: at.x, y: at.y, width: crop.width * k, height: crop.height * k)
            guard let sub = img.cropping(to: crop) else { fail("\(id): bad crop for \(f)") }
            if abs(dst.width / dst.height - crop.width / crop.height) > 0.0005 { fail("\(id): \(f) non-uniform scale") }
            let cut = (left: dst.minX <= 0.5, top: dst.minY <= 0.5, right: dst.maxX >= local.width - 0.5, bottom: dst.maxY >= local.height - 0.5)
            let tileBG: CGColor? = (t["bg"] as? String).map { color($0) }
            if !(L["allow_edge_bleed"] as? Bool ?? false), let why = ringProblem(sub, cut: cut, matte: tileBG) {
                fail("\(id): \(f) \(why) (clipped shadow or edge). Pad the crop, or let the tile edge cut it")
            }
            c.saveGState()
            if let sh = L["shadow"] as? J {
                c.setShadow(offset: CGSize(width: 0, height: -num(sh["y"], 0)), blur: CGFloat(num(sh["blur"], 30)),
                            color: CGColor(gray: 0, alpha: CGFloat(num(sh["alpha"], 0.2))))
            }
            if let lr = L["radius"] { c.addPath(tilePath(dst, CGFloat(num(lr)))); c.clip() }
            c.translateBy(x: 0, y: dst.minY * 2 + dst.height); c.scaleBy(x: 1, y: -1)
            c.draw(sub, in: dst)
            c.restoreGState()
            sources.append(["role": "element", "file": path(f), "sha256": shaCache[path(f)] ?? "",
                            "crop": [crop.minX, crop.minY, crop.width, crop.height], "scale": k, "at": [at.x, at.y],
                            "placed_px": [dst.width, dst.height], "render_scale": L["render_scale"] ?? NSNull(), "note": L["note"] ?? "",
                            "legibility": leg["status"] ?? "undeclared", "min_text_px": leg["min_text_px"] ?? NSNull()])
        }
    }
    var inks: [J] = []
    let labelPx = num(defaults["label_px"], 48)
    let inset = num(defaults["label_inset"], 44)
    for key in ["label", "headline", "text", "text2", "text3"] {
        guard let tj = t[key] as? J else { continue }
        let isLabel = key == "label"
        var spec = textSpec(tj, defaultPx: isLabel ? labelPx : num(defaults["headline_px"], 84),
                            defaultWeight: isLabel ? ((defaults["label_weight"] as? String) ?? "medium") : "bold",
                            defaultColor: isLabel ? color(defaults["label_color"], color("#1D1D1F")) : nil)
        let pos = (tj["pos"] as? String) ?? (isLabel ? "bottom" : "center")
        let defInsetKey = isLabel ? "label_inset_x" : "text_inset_x"
        let insetX: Double = tj["inset_x"] != nil ? num(tj["inset_x"], 36) * (Double(CW) / 3840)
            : (defaults[defInsetKey] != nil ? num(defaults[defInsetKey], 36) : (isLabel ? 36 : 60) * (Double(CW) / 3840))
        var box = local.insetBy(dx: CGFloat(insetX), dy: 0)
        if let b = rect(tj["box"]) { box = b }
        var wrapped = false
        if (tj["wrap"] as? String) == "balance", spec.lines.count == 1 {
            let one = spec.lines[0]
            let f = font(one.px, one.weight)
            if makeLine(one.text, f, tracking: one.tracking).width > box.width {
                let words = one.text.split(separator: " ").map(String.init)
                var best: (String, String, CGFloat)? = nil
                for i in 1..<max(words.count, 1) {
                    let a = words[0..<i].joined(separator: " "), b = words[i...].joined(separator: " ")
                    let w = max(makeLine(a, f, tracking: one.tracking).width, makeLine(b, f, tracking: one.tracking).width)
                    if best == nil || w < best!.2 { best = (a, b, w) }
                }
                guard let (a, b, w) = best, w <= box.width else {
                    fail("\(id).\(key) \"\(one.text)\" does not fit its \(Int(box.width)) px box even on two balanced lines; cut words or widen the box (a wrapped label is never shrunk)")
                }
                spec.lines = [(text: a, px: one.px, weight: one.weight, color: one.color, gradient: one.gradient, tracking: one.tracking),
                              (text: b, px: one.px, weight: one.weight, color: one.color, gradient: one.gradient, tracking: one.tracking)]
                spec.leading = num(tj["wrap_leading"], 1.08)
                wrapped = true
                note("\(id).\(key) wrapped to two balanced lines: \"\(a)\" / \"\(b)\"")
            }
        }
        let widest = blockMetrics(spec).lines.map { $0.width }.max() ?? 0
        if widest > box.width && !wrapped {
            let f = Double(box.width / widest)
            spec.lines = spec.lines.map { (text: $0.text, px: $0.px * f, weight: $0.weight, color: $0.color, gradient: $0.gradient, tracking: $0.tracking) }
            FileHandle.standardError.write("compose: \(id).\(key) shrunk to \(String(format: "%.3f", f)) to fit\n".data(using: .utf8)!)
        }
        let m = blockMetrics(spec)
        let firstCap = m.lines.first?.cap ?? 0
        var fb: CGFloat
        switch pos {
        case "top":    fb = box.minY + CGFloat(num(tj["inset"], inset)) + firstCap
        case "bottom": fb = box.maxY - CGFloat(num(tj["inset"], inset)) - m.height
        case "baseline": fb = CGFloat(num(tj["baseline"]))
        default:
            let blockH = firstCap + m.height
            fb = box.midY - blockH / 2 + firstCap + CGFloat(num(tj["dy"], 0))
        }
        let ink = drawBlock(c, spec, box: box, firstBaseline: fb)
        guideRects.append((r0, ink.offsetBy(dx: r0.minX, dy: r0.minY)))
        inks.append(["key": key, "ink": [ink.minX, ink.minY, ink.width, ink.height], "first_baseline": fb,
                     "text": spec.lines.map { $0.text }.joined(separator: " / "), "wrapped": wrapped,
                     "gradient_dir": spec.lines.contains { $0.gradient != nil } ? spec.gradientDir : "none"])
    }
    c.restoreGState()
    record["sources"] = sources
    record["text"] = inks
    return record
}

// MARK: - render the still
let ctx = makeContext(CW, CH)
ctx.setFillColor(field); ctx.fill(CGRect(x: 0, y: 0, width: CW, height: CH))
let tiles = (layout["tiles"] as? [Any] ?? []).compactMap { $0 as? J }
for t in tiles {
    let r = snapped(rect(t["rect"])!)
    manifestTiles.append(renderTile(t, into: ctx, origin: r.origin))
}
let still = ctx.makeImage()!
let oc = CGContext(data: nil, width: CW, height: CH, bitsPerComponent: 8, bytesPerRow: 0, space: sRGB, bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
oc.draw(still, in: CGRect(x: 0, y: 0, width: CW, height: CH))
writePNG(oc.makeImage()!, args[2])
print("compose: wrote \(args[2]) \(CW)x\(CH), \(tiles.count) tiles")
let undeclared = legibility.filter { ($0["status"] as? String) == "undeclared" }
if !undeclared.isEmpty {
    note("legibility: \(undeclared.count) of \(legibility.count) layers have no min_text_pt (undeclared, not checked): " +
         undeclared.map { row -> String in
             let name = (((row["file"] as? String) ?? "") as NSString).lastPathComponent
             return "\(row["tile"] ?? "?")/\(name)"
         }.joined(separator: ", "))
}
quiet = true

// MARK: - layers export (optional)
if let dir = opt("--layers") {
    try? FileManager.default.createDirectory(atPath: dir, withIntermediateDirectories: true)
    let fc = makeContext(CW, CH); fc.setFillColor(field); fc.fill(CGRect(x: 0, y: 0, width: CW, height: CH))
    writePNG(fc.makeImage()!, dir + "/field.png")
    var L: [J] = [["id": "field", "file": "field.png", "rect": [0, 0, CW, CH], "z": 0]]
    for (i, t) in tiles.enumerated() {
        let r = snapped(rect(t["rect"])!)
        let tc = makeContext(Int(r.width), Int(r.height))
        _ = renderTile(t, into: tc, origin: .zero)
        let id = (t["id"] as? String) ?? "tile\(i)"
        writePNG(tc.makeImage()!, dir + "/tile-\(id).png")
        L.append(["id": id, "file": "tile-\(id).png", "rect": [r.minX, r.minY, r.width, r.height], "z": i + 1, "kind": t["kind"] ?? "tile"])
    }
    let d = try! JSONSerialization.data(withJSONObject: ["canvas": [CW, CH], "layers": L], options: [.prettyPrinted, .sortedKeys])
    try! d.write(to: URL(fileURLWithPath: dir + "/layers.json"))
    print("compose: wrote \(tiles.count + 1) layers to \(dir)")
}

// MARK: - manifest and guides
if let m = opt("--manifest") {
    let outSha = SHA256.hash(data: try! Data(contentsOf: URL(fileURLWithPath: args[2]))).map { String(format: "%02x", $0) }.joined()
    let leg: J = ["min_ui_text_px": minUITextPx, "layers": legibility,
                  "ok": legibility.filter { ($0["status"] as? String) == "ok" }.count,
                  "no_text": legibility.filter { ($0["status"] as? String) == "no_text" }.count,
                  "undeclared": undeclared.count]
    let d = try! JSONSerialization.data(withJSONObject: ["output": args[2], "sha256": outSha, "size": [CW, CH], "tiles": manifestTiles,
                                                         "composer": "apple-bento compose v3", "canvas_version": canvasVersion, "legibility": leg],
                                        options: [.prettyPrinted, .sortedKeys])
    try! d.write(to: URL(fileURLWithPath: m))
}
if let g = opt("--guides") {
    let up = makeContext(CW, CH)
    up.saveGState(); up.translateBy(x: 0, y: CGFloat(CH)); up.scaleBy(x: 1, y: -1); up.draw(still, in: CGRect(x: 0, y: 0, width: CW, height: CH)); up.restoreGState()
    up.setLineWidth(2)
    for (tr, ink) in guideRects {
        up.setStrokeColor(CGColor(srgbRed: 1, green: 0, blue: 0.4, alpha: 0.9)); up.stroke(tr)
        up.setStrokeColor(CGColor(srgbRed: 0, green: 0.7, blue: 1, alpha: 0.9)); up.stroke(ink)
    }
    writePNG(up.makeImage()!, g)
}
