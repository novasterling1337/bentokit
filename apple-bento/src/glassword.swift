// glassword: renders a word as real SwiftUI Liquid Glass (.glassEffect in glyph-outline shapes)
// over a backdrop image, offscreen through Core Animation CARenderer into a Metal texture.
// Nothing is ever shown on screen.
//
// usage: glassword <backdrop.png> <out.png> <wPt> <hPt> <scale> <word> <fontPt>
//                  [weight] [variant] [dy] [tint] [round] [tintRGB|-] [shadowAlpha] [tracking] [--name value ...]
//   weight      light|regular|medium|semibold|bold|heavy (default semibold)
//   variant     clear|regular, optionally suffixed -each, -container, -even; `none` renders without glass
//   dy          vertical offset in points (positive = down)
//   tint        tint opacity of the glass material (0 = untinted); tintRGB "r,g,b" in 0..1 (default white)
//   round       soften glyph corners by a round dilation of r points
//   shadowAlpha soft ambient lift shadow under the glass shape
//   tracking    kern in points
// named options (override positional arguments):
//   --anchor ink|cap     ink (default): centre ink box; cap: cap middle sits at --capmid of height
//   --capmid 0.49        cap-middle vertical fraction (0.49 matches Apple recap hero slides)
//   --cx 0.5             horizontal centre of the ink box (fraction of width)
//   --stack N            N real glass layers on the same glyph shape (default 1)
//   --scheme light|dark|obsidian  window appearance (default light; obsidian uses luminous .aqua glass)
//   --font NAME          optional font family (default: system SF Pro)
//   --noglass PATH       also write the pixel-registered no-glass baseline from the same process
//   --glass clear|regular, --tint A, --tint-rgb r,g,b, --round R, --shadow A, --tracking T, --weight W, --dy D
//   --info PATH          write placed geometry (ink box, cap middle, font) as JSON
import AppKit
import SwiftUI
import Metal
import QuartzCore
@preconcurrency import CoreText

final class OffscreenWindow: NSWindow {
    override var isKeyWindow: Bool { true }
    override var isMainWindow: Bool { true }
    override var canBecomeKey: Bool { true }
    override func orderFront(_ sender: Any?) {}
    override func orderFrontRegardless() {}
    override func makeKeyAndOrderFront(_ sender: Any?) {}
    override func order(_ place: NSWindow.OrderingMode, relativeTo otherWin: Int) {}
    @objc func _hasActiveAppearance() -> Bool { true }
    @objc func _hasKeyAppearance() -> Bool { true }
}

struct Placement { var anchorCap = false; var capMid: CGFloat = 0.49; var cx: CGFloat = 0.5 }

struct GlyphShape: Shape {
    let word: String; let font: CTFont; let dy: CGFloat
    var only: Int? = nil; var evenOdd = false; var round: CGFloat = 0; var tracking: CGFloat = 0
    var place = Placement()
    func path(in rect: CGRect) -> Path {
        var attrs: [NSAttributedString.Key: Any] = [.font: font]
        if tracking != 0 { attrs[.kern] = tracking }
        let line = CTLineCreateWithAttributedString(NSAttributedString(string: word, attributes: attrs))
        let runs = CTLineGetGlyphRuns(line) as! [CTRun]
        let p = CGMutablePath(); let whole = CGMutablePath(); var k = 0
        for run in runs {
            let n = CTRunGetGlyphCount(run)
            var glyphs = [CGGlyph](repeating: 0, count: n); var pos = [CGPoint](repeating: .zero, count: n)
            CTRunGetGlyphs(run, CFRange(location: 0, length: n), &glyphs)
            CTRunGetPositions(run, CFRange(location: 0, length: n), &pos)
            let rf = (CTRunGetAttributes(run) as NSDictionary)[kCTFontAttributeName] as! CTFont
            for i in 0..<n {
                if let g = CTFontCreatePathForGlyph(rf, glyphs[i], nil) {
                    let t = CGAffineTransform(translationX: pos[i].x, y: pos[i].y)
                    whole.addPath(g, transform: t)
                    if only == nil || only == k { p.addPath(g, transform: t) }
                }
                k += 1
            }
        }
        let b = whole.boundingBoxOfPath
        let tx = rect.minX + rect.width * place.cx - b.midX
        let ty: CGFloat = place.anchorCap ? rect.minY + rect.height * place.capMid + CTFontGetCapHeight(font) / 2 + dy
                                          : rect.midY + b.midY + dy
        var t = CGAffineTransform(translationX: tx, y: ty).scaledBy(x: 1, y: -1)
        var moved: CGPath = p.copy(using: &t)!
        // Dissolve internal variable-font overlapping subpaths (e.g. 'a'/'m'/'n'/'e' stem junctions in .SFNS)
        // so .glassEffect traces ONLY true outer + counter boundaries
        moved = moved.normalized(using: .winding)
        if round > 0 {
            let stroke = moved.copy(strokingWithWidth: 2 * round, lineCap: .round, lineJoin: .round, miterLimit: 1)
            moved = moved.union(stroke, using: .winding)
        }
        return evenOdd ? Path(moved).normalized(eoFill: true) : Path(moved)
    }
}

struct Hero: View {
    let backdrop: NSImage; let word: String; let font: CTFont; let variant: String; let dy: CGFloat
    let tint: Double; let round: CGFloat; let tintColor: Color; let shadowAlpha: Double; let tracking: CGFloat
    let place: Placement; let stack: Int; let glassKind: String?
    var glassStyle: Glass {
        let isRegular = glassKind.map { $0 == "regular" } ?? variant.hasPrefix("regular")
        let base: Glass = isRegular ? .regular : .clear
        return tint > 0 ? base.tint(tintColor.opacity(tint)) : base
    }
    var body: some View {
        let shape = GlyphShape(word: word, font: font, dy: dy, evenOdd: variant.hasSuffix("-even"), round: round, tracking: tracking, place: place)
        ZStack {
            Image(nsImage: backdrop).resizable().interpolation(.high)
            if variant != "none" {
                if shadowAlpha > 0 {
                    shape.fill(Color(.sRGB, red: 0.02, green: 0.12, blue: 0.42, opacity: shadowAlpha)).blur(radius: 14).offset(y: 4)
                }
                ForEach(0..<max(1, stack), id: \.self) { _ in
                    if variant.hasSuffix("-each") {
                        ForEach(0..<word.count, id: \.self) { i in
                            Color.clear.glassEffect(glassStyle, in: GlyphShape(word: word, font: font, dy: dy, only: i, round: round, tracking: tracking, place: place))
                        }
                    } else if variant.hasSuffix("-container") {
                        GlassEffectContainer(spacing: 0) { Color.clear.glassEffect(glassStyle, in: shape) }
                    } else {
                        Color.clear.glassEffect(glassStyle, in: shape)
                    }
                }
            }
        }
    }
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

@MainActor func run() -> Int32 {
    var pos: [String] = [], named: [String: String] = [:]
    var it = CommandLine.arguments.makeIterator()
    while let s = it.next() {
        if s.hasPrefix("--") { named[String(s.dropFirst(2))] = it.next() ?? "" } else { pos.append(s) }
    }
    let a = pos
    guard a.count >= 8 else {
        FileHandle.standardError.write("usage: glassword backdrop out wPt hPt scale word fontPt [weight] [variant] [dy] [tint] [round] [tintRGB|-] [shadowAlpha] [tracking] [--anchor cap --capmid 0.49 --stack N --scheme light|dark|obsidian --noglass PATH ...]\n".data(using: .utf8)!)
        return 64
    }
    guard let bd = NSImage(contentsOfFile: a[1]) else { FileHandle.standardError.write("glassword: cannot read \(a[1])\n".data(using: .utf8)!); return 66 }
    let out = a[2]
    let w = CGFloat(Double(a[3])!), h = CGFloat(Double(a[4])!), s = CGFloat(Double(a[5])!)
    let word = a[6], fs = CGFloat(Double(a[7])!)
    let weightMap: [String: NSFont.Weight] = ["light": .light, "regular": .regular, "medium": .medium, "semibold": .semibold, "bold": .bold, "heavy": .heavy]
    let weightName = named["weight"] ?? (a.count > 8 ? a[8] : "semibold")
    let weight = weightMap[weightName] ?? .semibold
    let variant = a.count > 9 ? a[9] : "regular"
    let dy = CGFloat(Double(named["dy"] ?? (a.count > 10 ? a[10] : "0")) ?? 0)
    let scheme = (named["scheme"] ?? "light").lowercased()
    let tint = Double(named["tint"] ?? (a.count > 11 ? a[11] : "0.50")) ?? 0.50
    let round = CGFloat(Double(named["round"] ?? (a.count > 12 ? a[12] : "0")) ?? 0)
    var tintColor = Color.white
    if let rgb = named["tint-rgb"] ?? (a.count > 13 && a[13] != "-" ? a[13] : nil) {
        let parts = rgb.split(separator: ",").map { $0.trimmingCharacters(in: .whitespaces) }
        if parts.count >= 3, let r = Double(parts[0]), let g = Double(parts[1]), let b = Double(parts[2]) {
            tintColor = Color(.sRGB, red: r, green: g, blue: b)
        }
    }
    let shadowAlpha = Double(named["shadow"] ?? (a.count > 14 ? a[14] : "0")) ?? 0
    let tracking = CGFloat(Double(named["tracking"] ?? (a.count > 15 ? a[15] : "0")) ?? 0)
    var place = Placement()
    place.anchorCap = named["anchor"] == "cap"
    if let v = named["capmid"].flatMap(Double.init) { place.capMid = CGFloat(v) }
    if let v = named["cx"].flatMap(Double.init) { place.cx = CGFloat(v) }
    let stack = Int(named["stack"] ?? "1") ?? 1

    let font = resolveHeroFont(family: named["font"], size: fs, weight: weight)

    let app = NSApplication.shared; app.setActivationPolicy(.prohibited)
    let size = CGSize(width: w, height: h)
    let dev = MTLCreateSystemDefaultDevice()!, q = dev.makeCommandQueue()!
    let pw = Int((w * s).rounded()), ph = Int((h * s).rounded())

    func render(_ v: String, to file: String) {
        let root = Hero(backdrop: bd, word: word, font: font, variant: v, dy: dy, tint: tint, round: round, tintColor: tintColor,
                        shadowAlpha: shadowAlpha, tracking: tracking, place: place, stack: stack, glassKind: named["glass"]).frame(width: w, height: h)
        let host = NSHostingView(rootView: root)
        let win = OffscreenWindow(contentRect: CGRect(x: -20000, y: -20000, width: w, height: h), styleMask: [.borderless], backing: .buffered, defer: true)
        win.isReleasedWhenClosed = false; win.isOpaque = false; win.backgroundColor = .clear; win.hasShadow = false
        // Light aqua appearance gives luminous crystal glass even on dark/obsidian walls (darkAqua turns .regular muddy gray)
        win.appearance = NSAppearance(named: scheme == "dark-muted" ? .darkAqua : .aqua)
        host.frame = CGRect(origin: .zero, size: size); win.contentView = host; host.wantsLayer = true
        let d = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: .bgra8Unorm, width: pw, height: ph, mipmapped: false)
        d.usage = [.renderTarget, .shaderRead]; d.storageMode = .shared
        let tex = dev.makeTexture(descriptor: d)!
        let r = CARenderer(mtlTexture: tex, options: [kCARendererMetalCommandQueue as String: q])
        func attach() {
            let layer = host.layer!
            r.layer = nil; CATransaction.flush(); r.layer = layer
            let ax = layer.bounds.width * layer.anchorPoint.x, ay = layer.bounds.height * layer.anchorPoint.y
            layer.sublayerTransform = s == 1 ? CATransform3DIdentity :
                CATransform3DConcat(CATransform3DMakeScale(s, s, 1), CATransform3DMakeTranslation((s - 1) * ax, (s - 1) * ay - (s - 1) * h, 0))
            r.bounds = CGRect(x: 0, y: 0, width: w * s, height: h * s)
            CATransaction.flush()
        }
        func frame() { r.beginFrame(atTime: CACurrentMediaTime(), timeStamp: nil); r.addUpdate(r.bounds); r.render(); r.endFrame() }
        host.layoutSubtreeIfNeeded()
        let end = Date().addingTimeInterval(1.0)
        while Date() < end { RunLoop.main.run(until: Date().addingTimeInterval(0.05)); host.layoutSubtreeIfNeeded() }
        attach(); for _ in 0..<4 { frame() }
        RunLoop.main.run(until: Date().addingTimeInterval(0.3))
        attach(); let cb = q.makeCommandBuffer()!; frame(); cb.commit(); cb.waitUntilCompleted()
        var bytes = [UInt8](repeating: 0, count: pw * ph * 4)
        tex.getBytes(&bytes, bytesPerRow: pw * 4, from: MTLRegionMake2D(0, 0, pw, ph), mipmapLevel: 0)
        let row = pw * 4; var fl = [UInt8](repeating: 0, count: bytes.count)
        for y in 0..<ph { fl.replaceSubrange((ph - 1 - y) * row..<(ph - y) * row, with: bytes[y * row..<(y + 1) * row]) }
        let ctx = CGContext(data: &fl, width: pw, height: ph, bitsPerComponent: 8, bytesPerRow: row, space: CGColorSpace(name: CGColorSpace.sRGB)!,
                            bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue)!
        let img = ctx.makeImage()!
        let dst = CGImageDestinationCreateWithURL(URL(fileURLWithPath: file) as CFURL, "public.png" as CFString, 1, nil)!
        CGImageDestinationAddImage(dst, img, nil); CGImageDestinationFinalize(dst)
        win.contentView = nil
    }
    render(variant, to: out)
    print("glassword: wrote \(out) \(pw)x\(ph) [\(variant) \(weightName) tint=\(tint) sh=\(shadowAlpha) stack=\(stack) scheme=\(scheme) anchor=\(place.anchorCap ? "cap@\(place.capMid)" : "ink")]")
    if let ng = named["noglass"] { render("none", to: ng); print("glassword: wrote \(ng) (same frame, no glass)") }
    if let info = named["info"] {
        let path = GlyphShape(word: word, font: font, dy: dy, tracking: tracking, place: place).path(in: CGRect(origin: .zero, size: size)).cgPath
        let b = path.boundingBoxOfPath
        let capH = CTFontGetCapHeight(font)
        let inkCT = CTLineGetImageBounds(CTLineCreateWithAttributedString(NSAttributedString(string: word, attributes: tracking != 0 ? [.font: font, .kern: tracking] : [.font: font])), nil)
        let baseline: CGFloat = place.anchorCap ? h * place.capMid + capH / 2 + dy : h / 2 + inkCT.midY + dy
        let capMidY = baseline - capH / 2
        let j: [String: Any] = ["out": out, "px": [pw, ph], "scale": s, "font_pt": fs, "weight": weightName,
                                "ink_px": [b.minX * s, b.minY * s, b.width * s, b.height * s],
                                "ink_width_frac": b.width / w, "cap_height_frac": capH / h,
                                "cap_middle_frac": capMidY / h, "baseline_px": baseline * s, "anchor": place.anchorCap ? "cap" : "ink"]
        try? JSONSerialization.data(withJSONObject: j, options: [.prettyPrinted, .sortedKeys]).write(to: URL(fileURLWithPath: info))
    }
    return 0
}
exit(MainActor.assumeIsolated { run() })
