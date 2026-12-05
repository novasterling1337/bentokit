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
    if s.count == 8 { alpha = CGFloat(Int(s.suffix(2), radix: 16) ?? 255) / 255; s = String(s.prefix(6)) }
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
func font(_ px: Double, _ w: Any?, family: String? = nil) -> CTFont {
    let wt = weight(w)
    let sz = CGFloat(px)
    let rawFam = (family ?? defaultFontFamily).trimmingCharacters(in: .whitespacesAndNewlines)
    let lower = rawFam.lowercased()
    if rawFam.isEmpty || ["sf pro", "sf pro display", "sf pro text", "san francisco", "system", "-apple-system", ".applesystemuifont", "sfns"].contains(lower) {
        return NSFont.systemFont(ofSize: sz, weight: wt) as CTFont
    }
    if ["sf pro rounded", "rounded"].contains(lower) {
        let base = NSFont.systemFont(ofSize: sz, weight: wt)
        if let d = base.fontDescriptor.withDesign(.rounded), let f = NSFont(descriptor: d, size: sz) { return f as CTFont }
    }
    if ["sf mono", "mono", "monospaced"].contains(lower) {
        let base = NSFont.systemFont(ofSize: sz, weight: wt)
        if let d = base.fontDescriptor.withDesign(.monospaced), let f = NSFont(descriptor: d, size: sz) { return f as CTFont }
    }
    if ["new york", "serif"].contains(lower) {
        let base = NSFont.systemFont(ofSize: sz, weight: wt)
        if let d = base.fontDescriptor.withDesign(.serif), let f = NSFont(descriptor: d, size: sz) { return f as CTFont }
    }
    let desc = NSFontDescriptor(fontAttributes: [
        .family: rawFam,
        .traits: [NSFontDescriptor.TraitKey.weight: wt]
    ])
    if let custom = NSFont(descriptor: desc, size: sz) {
        return custom as CTFont
    }
    return NSFont.systemFont(ofSize: sz, weight: wt) as CTFont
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
    var lines: [(text: String, px: Double, weight: Any?, color: CGColor?, gradient: [CGColor]?, tracking: Double, family: String?)]
    var leading: Double
    var align: String
    var gradientDir = "horizontal"
    var gradientLocations: [CGFloat]? = nil
}
func blockMetrics(_ t: TextSpec) -> (lines: [Line], advances: [CGFloat], height: CGFloat) {
    var ls: [Line] = [], adv: [CGFloat] = []
    for (i, l) in t.lines.enumerated() {
        let L = makeLine(l.text, font(l.px, l.weight, family: l.family), tracking: l.tracking)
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
        default:
            // Optical ink centering prevents overhang drift on display glyphs (A, T, V, W, Y, 1)
            x = L.ink.width > 0 ? (box.midX - (L.ink.minX + L.ink.width / 2)) : (box.midX - L.width / 2)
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
func resolveTracking(_ j: J, px: Double, fallback: Double) -> Double {
    if j["tracking"] != nil { return num(j["tracking"], fallback) }
    if j["tracking_em"] != nil { return num(j["tracking_em"], 0) * px }
    return fallback
}
func textSpec(_ j: J, defaultPx: Double, defaultWeight: String, defaultColor: CGColor?) -> TextSpec {
    var lines: [(String, Double, Any?, CGColor?, [CGColor]?, Double, String?)] = []
    let px = num(j["px"], defaultPx), w = j["weight"] ?? defaultWeight
    let col = j["color"] != nil ? color(j["color"]) : defaultColor
    let grad = gradientStops(j["gradient"])
    let tr = resolveTracking(j, px: px, fallback: 0)
    let blockFam = (j["font"] as? String) ?? (j["font_family"] as? String)
    if let arr = j["lines"] as? [Any] {
        for e in arr {
            if let s = e as? String { lines.append((s, px, w, col, grad, tr, blockFam)) }
            else if let o = e as? J {
                let lpx = num(o["px"], px)
                let ltr = resolveTracking(o, px: lpx, fallback: tr)
                let lfam = (o["font"] as? String) ?? (o["font_family"] as? String) ?? blockFam
                lines.append((o["text"] as! String, lpx, o["weight"] ?? w,
                              o["color"] != nil ? color(o["color"]) : (o["gradient"] == nil ? col : nil),
                              gradientStops(o["gradient"]) ?? (o["color"] == nil ? grad : nil), ltr, lfam))
            }
        }
    } else if let s = j["text"] as? String {
        for part in s.components(separatedBy: "\n") { lines.append((part, px, w, col, grad, tr, blockFam)) }
    }
    var t = TextSpec(lines: lines.map { (text: $0.0, px: $0.1, weight: $0.2, color: $0.3, gradient: $0.4, tracking: $0.5, family: $0.6) },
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
func ditheredRGBAImage(_ w: Int, _ h: Int, _ f: (Double, Double) -> (r: Double, g: Double, b: Double, a: Double)) -> CGImage {
    var buf = [UInt8](repeating: 0, count: w * h * 4)
    for y in 0..<h {
        for x in 0..<w {
            let c = f(Double(x) + 0.5, Double(y) + 0.5)
            let a = max(0.0, min(1.0, c.a))
            if a <= 1e-6 { continue }
            let i = (y * w + x) * 4
            let da = hashU(x, y, 3) + hashU(x, y, 6) - 1.0
            let aByte = Int(max(0.0, min(255.0, (a * 255.0 + da).rounded())))
            if aByte <= 0 { continue }
            let af = Double(aByte) / 255.0
            let r = max(0.0, min(1.0, c.r))
            let g = max(0.0, min(1.0, c.g))
            let b = max(0.0, min(1.0, c.b))
            let vals = [r, g, b]
            for k in 0..<3 {
                let d = hashU(x, y, k) + hashU(x, y, k + 3) - 1.0
                let pm = Int(max(0.0, min(Double(aByte), (vals[k] * Double(aByte) + d * af).rounded())))
                buf[i + k] = UInt8(pm)
            }
            buf[i + 3] = UInt8(aByte)
        }
    }
    let cx = CGContext(data: &buf, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4, space: sRGB, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    return cx.makeImage()!
}
func overlayBase(_ j: J, hasBase: Bool, defaultHex: String) -> RGB? {
    if let b = j["base"] as? String {
        let lower = b.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        if lower == "transparent" || lower == "none" || lower == "clear" { return nil }
        return rgbOf(color(b))
    }
    return hasBase ? nil : rgbOf(color(defaultHex))
}
func overlayImage(_ w: Int, _ h: Int, base: RGB?, _ f: (Double, Double) -> (col: RGB, a: Double)) -> CGImage {
    if let b = base {
        return ditheredImage(w, h) { x, y in
            let res = f(x, y)
            return lerp(b, res.col, max(0.0, min(1.0, res.a)))
        }
    }
    return ditheredRGBAImage(w, h) { x, y in
        let res = f(x, y)
        return (res.col.r, res.col.g, res.col.b, max(0.0, min(1.0, res.a)))
    }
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
func ringsBG(_ j: J, _ w: Int, _ h: Int, hasBase: Bool) -> CGImage {
    let base = overlayBase(j, hasBase: hasBase, defaultHex: "#FFFFFF")
    let col = rgbOf(color(j["color"] ?? "#3B82F6"))
    let ctr = (j["center"] as? [Any]).flatMap { $0.count >= 2 ? (num($0[0], 0.5), num($0[1], 0.5)) : nil } ?? (0.5, 0.5)
    let n = Int(num(j["count"], 8)), sp = num(j["spacing"], 36), wd = max(num(j["width"], 14), 0.5)
    let op = num(j["opacity"], 0.12), start = num(j["start"], sp), fall = num(j["falloff"], 0.35)
    let glow = num(j["glow"], 0), glowR = max(1.0, num(j["glow_radius"], 2 * start))
    let cx = ctr.0 * Double(w), cy = ctr.1 * Double(h)
    return overlayImage(w, h, base: base) { x, y in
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
        return (col, min(1, a))
    }
}
/// bg.sonic_arcs: directional acoustic/signal arcs radiating left & right (or along a chosen angle) from center.
func sonicArcsBG(_ j: J, _ w: Int, _ h: Int, hasBase: Bool) -> CGImage {
    let base = overlayBase(j, hasBase: hasBase, defaultHex: "#FFFFFF")
    let col = rgbOf(color(j["color"] ?? "#2563EB"))
    let ctr = (j["center"] as? [Any]).flatMap { $0.count >= 2 ? (num($0[0], 0.5), num($0[1], 0.44)) : nil } ?? (0.5, 0.44)
    let n = Int(num(j["count"], 5)), sp = num(j["spacing"], 54), wd = max(num(j["width"], 12), 1.0)
    let op = num(j["opacity"], 0.18), start = num(j["start"], 110), fall = num(j["falloff"], 0.28)
    let spreadDeg = num(j["spread"], 42) * .pi / 180.0
    let bilateral = (j["bilateral"] as? Bool) ?? true
    let axisDeg = num(j["angle"], 0) * .pi / 180.0
    let cx = ctr.0 * Double(w), cy = ctr.1 * Double(h)
    return overlayImage(w, h, base: base) { x, y in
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
        return (col, min(1, a))
    }
}
/// bg.pulse_rings: luminous concentric halo rings with a soft center glow (ideal on dark or light tiles).
func pulseRingsBG(_ j: J, _ w: Int, _ h: Int, hasBase: Bool) -> CGImage {
    let base = overlayBase(j, hasBase: hasBase, defaultHex: "#0C0E14")
    let col = rgbOf(color(j["color"] ?? "#3B82F6"))
    let ctr = (j["center"] as? [Any]).flatMap { $0.count >= 2 ? (num($0[0], 0.5), num($0[1], 0.44)) : nil } ?? (0.5, 0.44)
    let n = Int(num(j["count"], 5)), sp = num(j["spacing"], 64), wd = max(num(j["width"], 22), 1.0)
    let op = num(j["opacity"], 0.22), start = num(j["start"], 92), glow = num(j["glow"], 0.26)
    let cx = ctr.0 * Double(w), cy = ctr.1 * Double(h)
    return overlayImage(w, h, base: base) { x, y in
        let r = hypot(x - cx, y - cy)
        var a = glow * exp(-pow(r / max(1.0, start * 2.2), 2))
        for k in 0..<max(n, 0) {
            let rk = start + Double(k) * sp
            let d = (r - rk) / wd
            let fk = pow(0.76, Double(k))
            a += op * fk * exp(-d * d)
        }
        return (col, min(1, a))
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
func dotMatrixBG(_ j: J, _ w: Int, _ h: Int, hasBase: Bool) -> CGImage {
    let base = overlayBase(j, hasBase: hasBase, defaultHex: "#FFFFFF")
    let col = rgbOf(color(j["color"] ?? "#1D4ED8"))
    let sp = max(num(j["spacing"], 26), 6.0)
    let rad = max(num(j["dot_radius"], 2.8), 0.7)
    let op = num(j["opacity"], 0.18)
    let ctr = (j["center"] as? [Any]).flatMap { $0.count >= 2 ? (num($0[0], 0.5), num($0[1], 0.45)) : nil } ?? (num(j["cx"], 0.5), num(j["cy"], 0.45))
    let falloff = max(num(j["falloff"], 0.44), 0.12)
    let rawClear = max(num(j["inner_clear"], 0.0), 0.0)
    let innerClear = (rawClear > 0 && rawClear <= 1.0) ? rawClear * min(Double(w), Double(h)) : rawClear
    let cx = ctr.0 * Double(w), cy = ctr.1 * Double(h)
    let maxR = hypot(Double(w) * 0.5, Double(h) * 0.5) * (falloff * 1.45)
    return overlayImage(w, h, base: base) { x, y in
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
        return (col, min(1.0, op * dotA))
    }
}
/// bg.radial_ticks: Apple chronograph / precision dial radial ticks (major + minor hairlines).
func radialTicksBG(_ j: J, _ w: Int, _ h: Int, hasBase: Bool) -> CGImage {
    let base = overlayBase(j, hasBase: hasBase, defaultHex: "#FFFFFF")
    let col = rgbOf(color(j["color"] ?? "#10B981"))
    let count = max(Int(num(j["count"], 60)), 12)
    let majorEvery = max(Int(num(j["major_every"], 5)), 1)
    let innerR = max(num(j["inner_r"], 148), 20.0)
    let outerR = max(num(j["outer_r"], 238), innerR + 12.0)
    let minorW = max(num(j["minor_width"], 1.5), 0.5)
    let majorW = max(num(j["major_width"], 2.8), minorW)
    let op = num(j["opacity"], 0.24)
    let ctr = (j["center"] as? [Any]).flatMap { $0.count >= 2 ? (num($0[0], 0.5), num($0[1], 0.42)) : nil } ?? (num(j["cx"], 0.5), num(j["cy"], 0.42))
    let falloff = num(j["falloff"], 0.35)
    let cx = ctr.0 * Double(w), cy = ctr.1 * Double(h)
    let step = (2.0 * .pi) / Double(count)
    return overlayImage(w, h, base: base) { x, y in
        let dx = x - cx, dy = y - cy
        let r = hypot(dx, dy)
        if r < innerR - 4 || r > outerR + 4 { return (col, 0.0) }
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
        return (col, min(1.0, op * strength * lineA))
    }
}
/// bg.caustic_bands: delicate Apple Liquid Glass sweeping optical caustic light ribbons.
func causticBandsBG(_ j: J, _ w: Int, _ h: Int, hasBase: Bool) -> CGImage {
    let base = overlayBase(j, hasBase: hasBase, defaultHex: "#FFFFFF")
    let col = rgbOf(color(j["color"] ?? "#2563EB"))
    let acc = rgbOf(color(j["accent_color"] ?? j["accent"] ?? j["color"] ?? "#06B6D4"))
    let angleDeg = num(j["angle"], -26.0)
    let bands = max(Int(num(j["bands"], 3)), 1)
    let op = num(j["opacity"], 0.14)
    let curve = num(j["curve"], 0.18)
    let th = angleDeg * .pi / 180.0
    let ca = cos(th), sa = sin(th)
    return overlayImage(w, h, base: base) { x, y in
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
        return (ribbonCol, a)
    }
}
/// bg.studio_spotlight: soft elliptical studio key light + subtle secondary floor bounce.
func studioSpotlightBG(_ j: J, _ w: Int, _ h: Int, hasBase: Bool) -> CGImage {
    let base = overlayBase(j, hasBase: hasBase, defaultHex: "#0C0E14")
    let col = rgbOf(color(j["color"] ?? "#3B82F6"))
    let acc = rgbOf(color(j["accent_color"] ?? j["accent"] ?? j["color"] ?? "#60A5FA"))
    let ctr = (j["center"] as? [Any]).flatMap { $0.count >= 2 ? (num($0[0], 0.5), num($0[1], 0.22)) : nil } ?? (0.5, 0.22)
    let rx = max(num(j["radius_x"], 0.65), 0.05)
    let ry = max(num(j["radius_y"], 0.52), 0.05)
    let op = num(j["opacity"], 0.28)
    let floorBounce = num(j["floor_bounce"], 0.08)
    let lw = Double(w), lh = Double(h)
    return overlayImage(w, h, base: base) { x, y in
        let u = x / lw, v = y / lh
        let dKey = hypot((u - ctr.0) / rx, (v - ctr.1) / ry)
        let keyHalo = exp(-pow(dKey, 1.85) * 1.45)
        let keyCore = 0.26 * exp(-dKey * dKey * 4.2)
        let kW = op * min(1.0, keyHalo * 0.86 + keyCore)
        let dFloor = hypot((u - ctr.0) / (rx * 1.18), (v - 0.98) / 0.28)
        let bW = floorBounce * exp(-dFloor * dFloor * 1.65)
        let tot = kW + bW
        let mixT = tot > 1e-6 ? min(1.0, (bW + kW * 0.32 * min(1.0, dKey)) / tot) : 0.0
        return (lerp(col, acc, mixT), min(1.0, tot))
    }
}
/// bg.conic_prism: smooth angular optical spectral sweep with soft radial fade.
func conicPrismBG(_ j: J, _ w: Int, _ h: Int, hasBase: Bool) -> CGImage {
    let base = overlayBase(j, hasBase: hasBase, defaultHex: "#FFFFFF")
    let rawCols = (j["colors"] as? [Any])?.map { rgbOf(color($0)) } ?? []
    let cols = rawCols.count >= 2 ? rawCols : [rgbOf(color("#2563EB")), rgbOf(color("#06B6D4")), rgbOf(color("#8B5CF6"))]
    let cyclic = cols + [cols[0]]
    let nSeg = Double(cols.count)
    let ctr = (j["center"] as? [Any]).flatMap { $0.count >= 2 ? (num($0[0], 0.5), num($0[1], 0.45)) : nil } ?? (0.5, 0.45)
    let angleRad = num(j["angle"], 0.0) * .pi / 180.0
    let op = num(j["opacity"], 0.18)
    let innerR = max(num(j["inner_r"], 0.08), 0.0)
    let falloff = max(num(j["falloff"], 0.52), 0.08)
    let cx = ctr.0 * Double(w), cy = ctr.1 * Double(h)
    let normR = max(0.5 * hypot(Double(w), Double(h)), 1.0)
    return overlayImage(w, h, base: base) { x, y in
        let dx = x - cx, dy = y - cy
        let r = hypot(dx, dy) / normR
        let th = atan2(dy, dx) - angleRad
        var t = (th / (2.0 * .pi)).truncatingRemainder(dividingBy: 1.0)
        if t < 0 { t += 1.0 }
        let segPos = t * nSeg
        let idx = min(cols.count - 1, Int(segPos))
        let frac = segPos - Double(idx)
        let smoothFrac = 0.5 - 0.5 * cos(frac * .pi)
        let prismCol = lerp(cyclic[idx], cyclic[idx + 1], smoothFrac)
        let inMask = innerR > 0 ? smoothstep(innerR * 0.45, innerR * 1.45, r) : 1.0
        let outMask = exp(-pow(r / falloff, 2.05))
        let mod = 0.88 + 0.12 * cos(th * nSeg)
        return (prismCol, min(1.0, op * inMask * outMask * mod))
    }
}
/// bg.contour_waves: smooth anti-aliased topographic / acoustic iso-lines using analytic gradient distance.
func contourWavesBG(_ j: J, _ w: Int, _ h: Int, hasBase: Bool) -> CGImage {
    let base = overlayBase(j, hasBase: hasBase, defaultHex: "#FFFFFF")
    let col = rgbOf(color(j["color"] ?? "#2563EB"))
    let acc = rgbOf(color(j["accent_color"] ?? j["accent"] ?? j["color"] ?? "#06B6D4"))
    let lines = max(num(j["lines"], 8.0), 1.0)
    let freq = max(num(j["frequency"], 3.2), 0.2)
    let amp = num(j["amplitude"], 0.35)
    let width = max(num(j["width"], 1.8), 0.5)
    let op = num(j["opacity"], 0.16)
    let th = num(j["angle"], -14.0) * .pi / 180.0
    let seed = num(j["seed"], 1.0)
    let ca = cos(th), sa = sin(th)
    let lw = Double(w), lh = Double(h)
    let scale = max(lw, lh)
    let ph1 = seed * 1.37
    let ph2 = seed * 2.19 + 0.85
    let k1 = freq * .pi
    let k2 = freq * 1.73 * .pi
    let k3 = freq * 0.65 * .pi
    let hw = width * 0.5
    return overlayImage(w, h, base: base) { x, y in
        let u = (x - 0.5 * lw) / scale
        let v = (y - 0.5 * lh) / scale
        let s = u * ca - v * sa
        let t = u * sa + v * ca
        let a1 = s * k1 + ph1
        let a2 = s * k2 + t * 2.1 + ph2
        let a3 = (s * 2.4 - t * 1.6) * k3 + ph1 * 0.7
        let wave = amp * (0.62 * sin(a1) + 0.26 * cos(a2) + 0.12 * sin(a3))
        let fVal = (t + 0.5 + wave) * lines
        let dWds = amp * (0.62 * k1 * cos(a1) - 0.26 * k2 * sin(a2) + 0.12 * 2.4 * k3 * cos(a3))
        let dWdt = amp * (-0.26 * 2.1 * sin(a2) - 0.12 * 1.6 * k3 * cos(a3))
        let dFds = dWds * lines
        let dFdt = (1.0 + dWdt) * lines
        let dFdx = (dFds * ca + dFdt * sa) / scale
        let dFdy = (-dFds * sa + dFdt * ca) / scale
        let gradLen = max(hypot(dFdx, dFdy), 1e-6)
        let frac = fVal - fVal.rounded()
        let distPx = abs(frac) / gradLen
        let lineA = 1.0 - smoothstep(max(0.0, hw - 0.65), hw + 0.65, distPx)
        let edge = exp(-pow(hypot((x / lw - 0.5) * 1.15, (y / lh - 0.5) * 1.15), 2.8) * 0.85)
        let cMix = max(0.0, min(1.0, (t * 1.4) + 0.5))
        return (lerp(col, acc, cMix), min(1.0, op * lineA * edge))
    }
}
/// bg.grid_perspective: precision studio architectural grid (perspective floor or ortho).
func gridPerspectiveBG(_ j: J, _ w: Int, _ h: Int, hasBase: Bool) -> CGImage {
    let base = overlayBase(j, hasBase: hasBase, defaultHex: "#FFFFFF")
    let col = rgbOf(color(j["color"] ?? "#2563EB"))
    let sp = max(num(j["spacing"], 48.0), 8.0)
    let lineW = max(num(j["line_width"], 1.4), 0.5)
    let op = num(j["opacity"], 0.14)
    let mode = (j["mode"] as? String) ?? "perspective"
    let horizonY = num(j["horizon_y"], 0.32)
    let vanishX = num(j["vanish_x"], 0.5)
    let fade = max(num(j["fade"], 0.48), 0.08)
    let rawClear = max(num(j["inner_clear"], 0.0), 0.0)
    let innerClear = (rawClear > 0 && rawClear <= 1.0) ? rawClear * min(Double(w), Double(h)) : rawClear
    let lw = Double(w), lh = Double(h)
    let vx = vanishX * lw, hy = horizonY * lh
    let hw = lineW * 0.5
    if mode == "ortho" {
        let cy = 0.5 * lh
        let maxR = 0.5 * hypot(lw, lh) * max(fade * 1.55, 0.25)
        return overlayImage(w, h, base: base) { x, y in
            let dx = x - vx, dy = y - cy
            let gx = abs(dx - (dx / sp).rounded() * sp)
            let gy = abs(dy - (dy / sp).rounded() * sp)
            let lx = 1.0 - smoothstep(max(0.0, hw - 0.6), hw + 0.6, gx)
            let ly = 1.0 - smoothstep(max(0.0, hw - 0.6), hw + 0.6, gy)
            let r = hypot(dx, dy)
            let vig = exp(-pow(r / max(maxR, 1.0), 2.2))
            let clearMask = innerClear > 0 ? smoothstep(innerClear * 0.6, innerClear, r) : 1.0
            return (col, min(1.0, op * max(lx, ly) * vig * clearMask))
        }
    }
    let focal = max((1.0 - horizonY) * lh, lh * 0.2)
    return overlayImage(w, h, base: base) { x, y in
        let dy = y - hy
        if dy <= 1.0 { return (col, 0.0) }
        let z = focal / dy
        let dx = x - vx
        let uGrid = (dx * z) / sp
        let dudx = z / sp
        let dudy = -(dx * focal) / (dy * dy * sp)
        let gradU = max(hypot(dudx, dudy), 1e-6)
        let distX = abs(uGrid - uGrid.rounded()) / gradU
        let aaX = 1.0 - smoothstep(0.14, 0.45, gradU * lineW)
        let lx = (1.0 - smoothstep(max(0.0, hw - 0.6), hw + 0.6, distX)) * aaX

        let vGrid = (focal * (z - 1.0)) / sp
        let gradV = max(abs((focal * focal) / (dy * dy * sp)), 1e-6)
        let distZ = abs(vGrid - vGrid.rounded()) / gradV
        let aaZ = 1.0 - smoothstep(0.14, 0.45, gradV * lineW)
        let lz = (1.0 - smoothstep(max(0.0, hw - 0.6), hw + 0.6, distZ)) * aaZ

        let tDepth = dy / max(lh - hy, 1.0)
        let horFade = smoothstep(0.0, max(0.08, fade * 0.42), tDepth)
        let sideFade = exp(-pow(abs(dx) / max(lw * (0.50 + fade * 0.45), 1.0), 2.4))
        let botFade = 1.0 - 0.22 * smoothstep(0.84, 1.0, y / lh)
        let rCtr = hypot(x - lw * 0.5, y - lh * 0.5)
        let clearMask = innerClear > 0 ? smoothstep(innerClear * 0.6, innerClear, rCtr) : 1.0
        return (col, min(1.0, op * max(lx, lz) * horFade * sideFade * botFade * clearMask))
    }
}
/// bg.glass_ribbons: tile-scoped curved overlapping translucent optical glass sheets with specular rim highlights.
func glassRibbonsBG(_ j: J, _ w: Int, _ h: Int, hasBase: Bool) -> CGImage {
    let base = overlayBase(j, hasBase: hasBase, defaultHex: "#FFFFFF")
    let col = rgbOf(color(j["color"] ?? "#2563EB"))
    let acc = rgbOf(color(j["accent_color"] ?? j["accent"] ?? j["color"] ?? "#06B6D4"))
    let white: RGB = (1.0, 1.0, 1.0)
    let bands = max(Int(num(j["bands"], 3)), 1)
    let angleDeg = num(j["angle"], -22.0)
    let curve = num(j["curve"], 0.24)
    let sheen = num(j["sheen"], 0.22)
    let op = num(j["opacity"], 0.24)
    let seed = num(j["seed"], 1.0)
    let th = angleDeg * .pi / 180.0
    let ca = cos(th), sa = sin(th)
    let lw = Double(w), lh = Double(h)
    return overlayImage(w, h, base: base) { x, y in
        let u = (x / lw) - 0.5
        let v = (y / lh) - 0.5
        let s = u * ca - v * sa
        let t = u * sa + v * ca
        var outR = 0.0, outG = 0.0, outB = 0.0, outA = 0.0
        for k in 0..<bands {
            let kf = Double(k) / Double(max(bands - 1, 1))
            let phase = s * (2.5 + Double(k) * 0.45) + seed * 1.31 + Double(k) * 1.35
            let bend = curve * (0.72 * sin(phase) + 0.28 * cos(phase * 1.65 + seed * 0.7))
            let centerT = (kf - 0.5) * 0.46 + bend
            let halfW = 0.145 + 0.03 * cos(s * 1.85 + Double(k))
            let d = t - centerT
            let absD = abs(d)
            let sheetMask = 1.0 - smoothstep(halfW - 0.032, halfW + 0.022, absD)
            let bodyGrad = 0.52 + 0.48 * smoothstep(-halfW, halfW, d)
            let rimLead = exp(-pow((d + halfW * 0.92) / 0.015, 2.0))
            let rimTrail = 0.42 * exp(-pow((d - halfW * 0.92) / 0.024, 2.0))
            let sheetA = min(1.0, op * (sheetMask * bodyGrad * 0.85 + sheen * (rimLead + rimTrail))) * (1.0 - 0.10 * Double(k))
            if sheetA > 1e-5 {
                let sheetBase = lerp(col, acc, kf)
                let rimBoost = min(1.0, (rimLead * 0.78 + rimTrail * 0.40) * (0.45 + sheen))
                let sheetCol = lerp(sheetBase, white, rimBoost)
                // Standard source-over accumulation
                let inv = 1.0 - sheetA
                outR = sheetCol.r * sheetA + outR * inv
                outG = sheetCol.g * sheetA + outG * inv
                outB = sheetCol.b * sheetA + outB * inv
                outA = sheetA + outA * inv
            }
        }
        let edge = exp(-pow(hypot(u * 1.10, v * 1.18), 2.8) * 0.75)
        let finalA = min(1.0, outA * edge)
        if outA > 1e-6 {
            return ((outR / outA, outG / outA, outB / outA), finalA)
        }
        return (col, 0.0)
    }
}
/// bg.radial_glow: multi-lobe soft Gaussian ambient aura behind focal hardware/UI.
func radialGlowBG(_ j: J, _ w: Int, _ h: Int, hasBase: Bool) -> CGImage {
    let base = overlayBase(j, hasBase: hasBase, defaultHex: "#0C0E14")
    let rawCols = (j["colors"] as? [Any])?.map { rgbOf(color($0)) } ?? []
    let cols = rawCols.isEmpty ? [rgbOf(color("#3B82F6")), rgbOf(color("#06B6D4"))] : rawCols
    let defaultCenters: [(Double, Double)] = [(0.50, 0.42), (0.34, 0.58), (0.68, 0.36), (0.52, 0.65)]
    let rawCenters = j["centers"] as? [Any]
    let rawRadii = (j["radii"] as? [Any])?.map { max(num($0, 0.45), 0.05) } ?? []
    let lobeCount = max(cols.count, rawCenters?.count ?? 0)
    let centers: [(Double, Double)] = (0..<lobeCount).map { i in
        if let rc = rawCenters, i < rc.count, let pt = rc[i] as? [Any], pt.count == 2 {
            return (num(pt[0], 0.5), num(pt[1], 0.45))
        }
        return defaultCenters[i % defaultCenters.count]
    }
    let radii: [Double] = (0..<lobeCount).map { i in
        i < rawRadii.count ? rawRadii[i] : max(0.34, 0.52 - Double(i) * 0.06)
    }
    let op = num(j["opacity"], 0.26)
    let lw = Double(w), lh = Double(h)
    let norm = max(lw, lh)
    return overlayImage(w, h, base: base) { x, y in
        var rSum = 0.0, gSum = 0.0, bSum = 0.0, wSum = 0.0
        var invA = 1.0
        for i in 0..<lobeCount {
            let cx = centers[i].0 * lw, cy = centers[i].1 * lh
            let radPx = radii[i] * norm
            let d = hypot(x - cx, y - cy) / max(radPx, 1.0)
            let g = exp(-1.85 * d * d)
            let lc = cols[i % cols.count]
            rSum += lc.r * g; gSum += lc.g * g; bSum += lc.b * g; wSum += g
            invA *= (1.0 - min(1.0, op * g))
        }
        let a = 1.0 - invA
        if wSum > 1e-6 {
            return ((rSum / wSum, gSum / wSum, bSum / wSum), min(1.0, a))
        }
        return (cols[0], 0.0)
    }
}
/// bg.halftone_bloom: Apple studio variable-radius micro-dot halftone bloom radiating from focal center.
func halftoneBloomBG(_ j: J, _ w: Int, _ h: Int, hasBase: Bool) -> CGImage {
    let base = overlayBase(j, hasBase: hasBase, defaultHex: "#FFFFFF")
    let col = rgbOf(color(j["color"] ?? "#2563EB"))
    let sp = max(num(j["spacing"], 22.0), 6.0)
    let maxRad = max(num(j["max_radius"], 5.2), 1.0)
    let minRad = max(num(j["min_radius"], 0.8), 0.2)
    let ctr = (j["center"] as? [Any]).flatMap { $0.count >= 2 ? (num($0[0], 0.5), num($0[1], 0.42)) : nil } ?? (0.5, 0.42)
    let falloff = max(num(j["falloff"], 0.48), 0.12)
    let op = num(j["opacity"], 0.18)
    let rawClear = max(num(j["inner_clear"], 0.10), 0.0)
    let innerClear = (rawClear > 0 && rawClear <= 1.0) ? rawClear * min(Double(w), Double(h)) : rawClear
    let cx = ctr.0 * Double(w), cy = ctr.1 * Double(h)
    let maxR = hypot(Double(w) * 0.5, Double(h) * 0.5) * (falloff * 1.45)
    return overlayImage(w, h, base: base) { x, y in
        let dx = x - cx, dy = y - cy
        let cellX = (dx / sp).rounded() * sp
        let cellY = (dy / sp).rounded() * sp
        let dLocal = hypot(dx - cellX, dy - cellY)
        let rCell = hypot(cellX, cellY)
        let bloom = exp(-pow(rCell / max(maxR, 1.0), 1.95))
        let clearMask = innerClear > 0 ? smoothstep(innerClear * 0.55, innerClear * 1.15, rCell) : 1.0
        let localRad = (minRad + (maxRad - minRad) * bloom) * smoothstep(0.02, 0.16, bloom)
        let dotA = (1.0 - smoothstep(max(0.0, localRad - 0.65), localRad + 0.65, dLocal)) * (0.28 + 0.72 * bloom) * clearMask
        return (col, min(1.0, op * dotA))
    }
}
/// bg.chromatic_mist: silky atmospheric two-tone mist gradient washing gently into base or transparency.
func chromaticMistBG(_ j: J, _ w: Int, _ h: Int, hasBase: Bool) -> CGImage {
    let base = overlayBase(j, hasBase: hasBase, defaultHex: "#FFFFFF")
    let col = rgbOf(color(j["color"] ?? "#2563EB"))
    let acc = rgbOf(color(j["accent_color"] ?? j["accent"] ?? j["color"] ?? "#06B6D4"))
    let th = num(j["angle"], 135.0) * .pi / 180.0
    let softness = max(num(j["softness"], 0.65), 0.15)
    let op = num(j["opacity"], 0.24)
    let dx = sin(th), dy = -cos(th)
    let lw = Double(w), lh = Double(h)
    let L = max(abs(lw * dx) + abs(lh * dy), 1.0)
    let cx = lw * 0.5, cy = lh * 0.5
    return overlayImage(w, h, base: base) { x, y in
        let px = x - cx, py = y - cy
        let tDir = max(0.0, min(1.0, (px * dx + py * dy) / L + 0.5))
        let tCross = max(0.0, min(1.0, (px * (-dy) + py * dx) / L + 0.5))
        let mist1 = exp(-pow(tDir / (softness * 1.15), 1.85))
        let mist2 = 0.45 * exp(-pow((1.0 - tDir) / (softness * 0.88), 2.15)) * (0.65 + 0.35 * sin(tCross * .pi))
        let cMix = max(0.0, min(1.0, 0.22 + 0.58 * tCross + 0.20 * (1.0 - tDir)))
        return (lerp(col, acc, cMix), min(1.0, op * min(1.0, mist1 + mist2)))
    }
}
/// bg.specular_arc: subtle curved optical lens/horizon glass arc sweeping across a tile.
func specularArcBG(_ j: J, _ w: Int, _ h: Int, hasBase: Bool) -> CGImage {
    let base = overlayBase(j, hasBase: hasBase, defaultHex: "#0C0E14")
    let col = rgbOf(color(j["color"] ?? "#3B82F6"))
    let acc = rgbOf(color(j["accent_color"] ?? j["accent"] ?? "#FFFFFF"))
    let ctr = (j["center"] as? [Any]).flatMap { $0.count >= 2 ? (num($0[0], 0.5), num($0[1], 1.15)) : nil } ?? (0.5, 1.15)
    let radius = max(num(j["radius"], 0.88), 0.08)
    let thickness = max(num(j["thickness"], 0.14), 0.01)
    let op = num(j["opacity"], 0.24)
    let angleRad = num(j["angle"], 0.0) * .pi / 180.0
    let span = max(num(j["span"], 1.2), 0.15)
    let lw = Double(w), lh = Double(h)
    let cx = ctr.0 * lw, cy = ctr.1 * lh
    let targetTh = -.pi * 0.5 + angleRad
    return overlayImage(w, h, base: base) { x, y in
        let dx = x - cx, dy = y - cy
        let rNorm = hypot(dx, dy) / max(lh, 1.0)
        let d = rNorm - radius
        let sd = d < 0 ? d / (thickness * 1.18) : d / (thickness * 0.52)
        let halo = exp(-sd * sd)
        let crest = 0.72 * exp(-pow(d / max(thickness * 0.14, 0.004), 2.0))
        let th = atan2(dy, dx)
        let diff = abs(atan2(sin(th - targetTh), cos(th - targetTh)))
        let angMask = exp(-pow(diff / (span * 0.65), 2.8))
        let total = (halo * 0.78 + crest) * angMask
        let mixT = total > 1e-6 ? min(1.0, (crest * angMask) / max(total, 1e-6)) : 0.0
        return (lerp(col, acc, mixT), min(1.0, op * min(1.0, total)))
    }
}
/// bg.vignette: smooth edge darkening/tinting composable onto any tile background.
func vignetteOverlay(_ j: J, _ w: Int, _ h: Int) -> CGImage {
    let strength = max(0.0, min(1.0, num(j["strength"], 0.18)))
    let col = rgbOf(color(j["color"] ?? "#000000"))
    let radius = max(0.15, min(1.2, num(j["radius"], 0.72)))
    let lw = Double(w), lh = Double(h)
    let invSqrt2 = 1.0 / sqrt(2.0)
    return ditheredRGBAImage(w, h) { x, y in
        let u = (x / lw - 0.5) * 2.0
        let v = (y / lh - 0.5) * 2.0
        let r = hypot(u, v) * invSqrt2
        let t = smoothstep(radius * 0.52, 1.06, r)
        return (col.r, col.g, col.b, min(1.0, strength * t * t))
    }
}
/// bg.film_grain: subtle photographic 2-octave micro-grain composited cleanly inside the tile clip.
func filmGrainOverlay(_ j: J, _ w: Int, _ h: Int) -> CGImage {
    let strength = max(0.0, min(0.12, num(j["strength"] ?? j["amount"], 0.008)))
    let seed = Int(num(j["seed"], 1))
    var buf = [UInt8](repeating: 0, count: w * h * 4)
    let scale = strength * 2.6
    for y in 0..<h {
        for x in 0..<w {
            let n1 = (hashU(x, y, seed) - 0.5) * 1.4
            let n2 = (hashU(x >> 1, y >> 1, seed &+ 7919) - 0.5) * 0.7
            let g = max(-0.20, min(0.20, (n1 + n2) * scale))
            let aByte = Int((abs(g) * 255.0).rounded())
            if aByte <= 0 { continue }
            let i = (y * w + x) * 4
            let val: UInt8 = g > 0 ? UInt8(aByte) : 0
            buf[i] = val
            buf[i + 1] = val
            buf[i + 2] = val
            buf[i + 3] = UInt8(aByte)
        }
    }
    let cx = CGContext(data: &buf, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4, space: sRGB, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    return cx.makeImage()!
}

// MARK: - tiles
var manifestTiles: [J] = []
var guideRects: [(CGRect, CGRect)] = []

func shadowColor(_ d: J, defaultAlpha: Double) -> CGColor {
    let a = CGFloat(num(d["alpha"], defaultAlpha))
    if let hex = d["color"] as? String {
        let base = color(hex)
        return base.copy(alpha: a) ?? CGColor(gray: 0, alpha: a)
    }
    return CGColor(gray: 0, alpha: a)
}

func renderShadowOnly(sub: CGImage, dst: CGRect, localSize: CGSize, radius: CGFloat?,
                      offsetX: Double, offsetY: Double, blur: CGFloat, color: CGColor) -> CGImage? {
    let lw = Int(localSize.width), lh = Int(localSize.height)
    guard lw > 0, lh > 0 else { return nil }
    let shift = ceil(localSize.width - dst.minX + blur * 3.0 + abs(CGFloat(offsetX)) + 32.0)
    let tw = Int(ceil(max(localSize.width, dst.maxX + shift) + 16.0))
    let tc = makeContext(tw, lh)
    tc.setShadow(offset: CGSize(width: CGFloat(offsetX) - shift, height: -CGFloat(offsetY)), blur: blur, color: color)
    tc.beginTransparencyLayer(auxiliaryInfo: nil)
    let shiftedDst = dst.offsetBy(dx: shift, dy: 0)
    if let r = radius { tc.addPath(tilePath(shiftedDst, r)); tc.clip() }
    tc.translateBy(x: 0, y: shiftedDst.minY * 2 + shiftedDst.height); tc.scaleBy(x: 1, y: -1)
    tc.draw(sub, in: shiftedDst)
    tc.endTransparencyLayer()
    return tc.makeImage()?.cropping(to: CGRect(x: 0, y: 0, width: lw, height: lh))
}

func drawFlipped(_ c: CGContext, _ img: CGImage, in r: CGRect) {
    c.saveGState()
    c.translateBy(x: 0, y: r.minY * 2 + r.height)
    c.scaleBy(x: 1, y: -1)
    c.draw(img, in: r)
    c.restoreGState()
}

func renderTile(_ t: J, into c: CGContext, origin: CGPoint) -> J {
    guard let r0raw = rect(t["rect"]) else { fail("tile without rect: \(t["id"] ?? "?")") }
    let r0 = snapped(r0raw)
    let id = (t["id"] as? String) ?? "tile"
    let local = CGRect(origin: .zero, size: r0.size)
    let lw = Int(local.width), lh = Int(local.height)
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
            var hasBase = false
            func applyProc(_ img: CGImage, _ name: String) {
                drawFlipped(c, img, in: local)
                sources.append(["role": "background", "procedural": name])
                hasBase = true
            }
            // Step 1: Base layer (solid hex, gradient, linear, mesh, image)
            if let hex = (bg["solid"] ?? bg["color"]) as? String {
                c.setFillColor(color(hex)); c.fill(local)
                hasBase = true
            }
            if let g = gradientStops(bg["gradient"]) {
                let locs = (bg["locations"] as? [Any])?.map { CGFloat(num($0)) }
                let grad = CGGradient(colorsSpace: sRGB, colors: g as CFArray, locations: (locs?.count == g.count) ? locs : nil)!
                c.drawLinearGradient(grad, start: .zero, end: CGPoint(x: 0, y: local.height), options: [])
                hasBase = true
            }
            if let lj = bg["linear"] as? J { applyProc(linearBG(lj, lw, lh, id), "linear") }
            if let mj = bg["mesh"] as? J { applyProc(meshBG(mj, lw, lh, id), "mesh") }
            if let f = bg["image"] as? String {
                let img = image(f)
                let crop = rect(bg["crop"]) ?? r0
                let k = local.width / crop.width
                let kh = local.height / crop.height
                if abs(k - kh) > 0.002 { fail("\(id): bg crop aspect differs from the tile") }
                if k > 1.0005 && !(bg["allowUpscale"] as? Bool ?? false) { fail("\(id): bg would upscale x\(k)") }
                if let sub = img.cropping(to: crop) {
                    drawFlipped(c, sub, in: local)
                }
                sources.append(["role": "background", "file": path(f), "sha256": shaCache[path(f)] ?? "", "crop": [crop.minX, crop.minY, crop.width, crop.height], "scale": k])
                hasBase = true
            }

            // Step 2: Composable Surface / Lighting / Depth overlays (standalone OR layered over Step 1)
            if let cm = bg["chromatic_mist"] as? J { applyProc(chromaticMistBG(cm, lw, lh, hasBase: hasBase), "chromatic_mist") }
            if let ssj = bg["studio_spotlight"] as? J { applyProc(studioSpotlightBG(ssj, lw, lh, hasBase: hasBase), "studio_spotlight") }
            if let rg = bg["radial_glow"] as? J { applyProc(radialGlowBG(rg, lw, lh, hasBase: hasBase), "radial_glow") }
            if let cp = bg["conic_prism"] as? J { applyProc(conicPrismBG(cp, lw, lh, hasBase: hasBase), "conic_prism") }
            if let gr = bg["glass_ribbons"] as? J { applyProc(glassRibbonsBG(gr, lw, lh, hasBase: hasBase), "glass_ribbons") }
            if let cj = bg["caustic_bands"] as? J { applyProc(causticBandsBG(cj, lw, lh, hasBase: hasBase), "caustic_bands") }
            if let sa = bg["specular_arc"] as? J { applyProc(specularArcBG(sa, lw, lh, hasBase: hasBase), "specular_arc") }
            if let rj = (bg["rings"] ?? bg["ripples"]) as? J { applyProc(ringsBG(rj, lw, lh, hasBase: hasBase), "rings") }
            if let aj = bg["sonic_arcs"] as? J { applyProc(sonicArcsBG(aj, lw, lh, hasBase: hasBase), "sonic_arcs") }
            if let pj = bg["pulse_rings"] as? J { applyProc(pulseRingsBG(pj, lw, lh, hasBase: hasBase), "pulse_rings") }
            if let cw = bg["contour_waves"] as? J { applyProc(contourWavesBG(cw, lw, lh, hasBase: hasBase), "contour_waves") }
            if let gp = bg["grid_perspective"] as? J { applyProc(gridPerspectiveBG(gp, lw, lh, hasBase: hasBase), "grid_perspective") }
            if let dj = bg["dot_matrix"] as? J { applyProc(dotMatrixBG(dj, lw, lh, hasBase: hasBase), "dot_matrix") }
            if let hb = bg["halftone_bloom"] as? J { applyProc(halftoneBloomBG(hb, lw, lh, hasBase: hasBase), "halftone_bloom") }
            if let tj = bg["radial_ticks"] as? J { applyProc(radialTicksBG(tj, lw, lh, hasBase: hasBase), "radial_ticks") }

            // Step 3: Atmospheric finish modifiers composable onto any background
            if let vj = bg["vignette"] as? J {
                drawFlipped(c, vignetteOverlay(vj, lw, lh), in: local)
                sources.append(["role": "background", "procedural": "vignette"])
            }
            if let fg = bg["film_grain"] as? J {
                drawFlipped(c, filmGrainOverlay(fg, lw, lh), in: local)
                sources.append(["role": "background", "procedural": "film_grain"])
            }

            // Step 4: Upgraded scrim (vertical, angled, radial, with optional locations)
            if let sc = bg["scrim"] as? J, let g = gradientStops(sc["colors"]) {
                let rawLocs = (sc["locations"] as? [Any])?.map { CGFloat(num($0)) }
                let locs = (rawLocs?.count == g.count) ? rawLocs : nil
                let grad = CGGradient(colorsSpace: sRGB, colors: g as CFArray, locations: locs)!
                if (sc["radial"] as? Bool) == true {
                    let ctr = (sc["center"] as? [Any]).flatMap { $0.count >= 2 ? CGPoint(x: num($0[0], 0.5) * Double(local.width), y: num($0[1], 0.5) * Double(local.height)) : nil }
                        ?? CGPoint(x: local.width * 0.5, y: local.height * 0.5)
                    let maxDim = max(Double(local.width), Double(local.height))
                    let rawR0 = num(sc["r0"], 0.0)
                    let rawR1 = num(sc["r1"], 0.75)
                    let r0 = CGFloat(rawR0 <= 2.0 ? rawR0 * maxDim : rawR0)
                    let r1 = CGFloat(rawR1 <= 2.0 ? rawR1 * maxDim : rawR1)
                    c.drawRadialGradient(grad, startCenter: ctr, startRadius: r0, endCenter: ctr, endRadius: r1,
                                         options: [.drawsBeforeStartLocation, .drawsAfterEndLocation])
                } else if sc["angle"] != nil {
                    let th = num(sc["angle"], 180.0) * .pi / 180.0
                    let dx = sin(th), dy = -cos(th)
                    let halfLen = (abs(Double(local.width) * dx) + abs(Double(local.height) * dy)) * 0.5
                    let cx = Double(local.width) * 0.5, cy = Double(local.height) * 0.5
                    let start = CGPoint(x: cx - dx * halfLen, y: cy - dy * halfLen)
                    let end = CGPoint(x: cx + dx * halfLen, y: cy + dy * halfLen)
                    c.drawLinearGradient(grad, start: start, end: end, options: [.drawsBeforeStartLocation, .drawsAfterEndLocation])
                } else {
                    let y0 = CGFloat(num(sc["y0"], 0)) * local.height
                    let y1 = CGFloat(num(sc["y1"], 1)) * local.height
                    c.drawLinearGradient(grad, start: CGPoint(x: 0, y: y0), end: CGPoint(x: 0, y: y1), options: [])
                }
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
            let at = (L["at"] as? [Any]).flatMap { $0.count >= 2 ? CGPoint(x: num($0[0]), y: num($0[1])) : nil } ?? .zero
            let dst = CGRect(x: at.x, y: at.y, width: crop.width * k, height: crop.height * k)
            guard let sub = img.cropping(to: crop) else { fail("\(id): bad crop for \(f)") }
            if abs(dst.width / dst.height - crop.width / crop.height) > 0.0005 { fail("\(id): \(f) non-uniform scale") }
            let cut = (left: dst.minX <= 0.5, top: dst.minY <= 0.5, right: dst.maxX >= local.width - 0.5, bottom: dst.maxY >= local.height - 0.5)
            let tileBG: CGColor? = (t["bg"] as? String).map { color($0) }
            if !(L["allow_edge_bleed"] as? Bool ?? false), let why = ringProblem(sub, cut: cut, matte: tileBG) {
                fail("\(id): \(f) \(why) (clipped shadow or edge). Pad the crop, or let the tile edge cut it")
            }
            c.saveGState()
            let layerAlpha = CGFloat(max(0.0, min(1.0, num(L["opacity"], 1.0))))
            let blendStr = (L["blend_mode"] as? String) ?? "normal"
            let needsLayerGroup = (layerAlpha < 0.9999 || blendStr != "normal")
            if layerAlpha < 0.9999 { c.setAlpha(layerAlpha) }
            switch blendStr {
            case "normal": break
            case "multiply": c.setBlendMode(.multiply)
            case "screen": c.setBlendMode(.screen)
            case "plusLighter": c.setBlendMode(.plusLighter)
            case "softLight": c.setBlendMode(.softLight)
            default: fail("\(id): unknown layer blend_mode \(blendStr)")
            }
            if needsLayerGroup { c.beginTransparencyLayer(auxiliaryInfo: nil) }
            let layerRadius: CGFloat? = L["radius"].map { CGFloat(num($0)) }
            if let sh = L["shadow"] as? J {
                let ambX = num(sh["x"], 0)
                let ambY = num(sh["y"], 0)
                let ambBlur = CGFloat(num(sh["blur"], 30))
                let ambCol = shadowColor(sh, defaultAlpha: 0.2)
                if let contact = sh["contact"] as? J {
                    // Pass 1: pure ambient shadow beneath
                    if let ambImg = renderShadowOnly(sub: sub, dst: dst, localSize: local.size, radius: layerRadius,
                                                     offsetX: ambX, offsetY: ambY, blur: ambBlur, color: ambCol) {
                        drawFlipped(c, ambImg, in: local)
                    }
                    // Pass 2: crisp tight contact shadow + actual image drawn once
                    let cX = num(contact["x"], ambX * 0.25)
                    let cY = num(contact["y"], 4)
                    let cBlur = CGFloat(num(contact["blur"], 10))
                    let cCol = shadowColor(contact, defaultAlpha: 0.28)
                    c.saveGState()
                    c.setShadow(offset: CGSize(width: cX, height: -cY), blur: cBlur, color: cCol)
                    if let lr = layerRadius {
                        c.beginTransparencyLayer(auxiliaryInfo: nil)
                        c.addPath(tilePath(dst, lr)); c.clip()
                        drawFlipped(c, sub, in: dst)
                        c.endTransparencyLayer()
                    } else {
                        drawFlipped(c, sub, in: dst)
                    }
                    c.restoreGState()
                } else {
                    c.setShadow(offset: CGSize(width: ambX, height: -ambY), blur: ambBlur, color: ambCol)
                    if let lr = layerRadius {
                        c.beginTransparencyLayer(auxiliaryInfo: nil)
                        c.addPath(tilePath(dst, lr)); c.clip()
                        drawFlipped(c, sub, in: dst)
                        c.endTransparencyLayer()
                    } else {
                        drawFlipped(c, sub, in: dst)
                    }
                }
            } else {
                if let lr = layerRadius { c.addPath(tilePath(dst, lr)); c.clip() }
                drawFlipped(c, sub, in: dst)
            }
            if needsLayerGroup { c.endTransparencyLayer() }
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
            let f = font(one.px, one.weight, family: one.family)
            if makeLine(one.text, f, tracking: one.tracking).width > box.width {
                let words = one.text.split(separator: " ").map(String.init)
                var best: (String, String, CGFloat, CGFloat)? = nil
                for i in 1..<max(words.count, 1) {
                    let a = words[0..<i].joined(separator: " "), b = words[i...].joined(separator: " ")
                    let wa = makeLine(a, f, tracking: one.tracking).width
                    let wb = makeLine(b, f, tracking: one.tracking).width
                    let wmax = max(wa, wb)
                    let diff = abs(wa - wb)
                    if best == nil || wmax + 4 < best!.2 || (abs(wmax - best!.2) <= 4 && diff < best!.3) {
                        best = (a, b, wmax, diff)
                    }
                }
                guard let (a, b, w, _) = best, w <= box.width else {
                    fail("\(id).\(key) \"\(one.text)\" does not fit its \(Int(box.width)) px box even on two balanced lines; cut words or widen the box (a wrapped label is never shrunk)")
                }
                spec.lines = [(text: a, px: one.px, weight: one.weight, color: one.color, gradient: one.gradient, tracking: one.tracking, family: one.family),
                              (text: b, px: one.px, weight: one.weight, color: one.color, gradient: one.gradient, tracking: one.tracking, family: one.family)]
                spec.leading = num(tj["wrap_leading"], 1.13)
                wrapped = true
                note("\(id).\(key) wrapped to two balanced lines: \"\(a)\" / \"\(b)\"")
            }
        }
        let widest = blockMetrics(spec).lines.map { $0.width }.max() ?? 0
        if widest > box.width && !wrapped {
            let f = Double(box.width / widest)
            spec.lines = spec.lines.map { (text: $0.text, px: $0.px * f, weight: $0.weight, color: $0.color, gradient: $0.gradient, tracking: $0.tracking * f, family: $0.family) }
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
