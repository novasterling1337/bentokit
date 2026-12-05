// keycaps: renders a crisp Retina row of real macOS SwiftUI Liquid Glass (.glassEffect) shortcut keycaps
// offscreen via CARenderer into a transparent PNG (zero ugly stroke borders, optically centered SF Symbols,
// works cleanly on both coloured/dark tiles and pure #FFFFFF white tiles).
//
// usage:
//   keycaps <out.png> --keys "⇧,⌘,P" [--size 156] [--gap 28] [--scheme light|dark] [--tint 0.24] [--bg "#1D4ED8"] [--shadow 1]
import AppKit
import SwiftUI
import Metal
import QuartzCore
import ImageIO

func fail(_ s: String) -> Never { FileHandle.standardError.write(("keycaps: " + s + "\n").data(using: .utf8)!); exit(1) }

var pos: [String] = [], named: [String: String] = [:]
do {
    var it = CommandLine.arguments.dropFirst().makeIterator()
    while let s = it.next() {
        if s.hasPrefix("--") { named[String(s.dropFirst(2))] = it.next() ?? "" } else { pos.append(s) }
    }
}
guard let outPath = pos.first else { fail("usage: keycaps <out.png> --keys \"⇧,⌘,P\" [--size 156] [--gap 28] [--scheme light|dark]") }
let keys = (named["keys"] ?? "⇧,⌘,P").split(separator: ",").map { String($0).trimmingCharacters(in: .whitespaces) }
guard !keys.isEmpty else { fail("no keys provided") }

let keySizePx = CGFloat(max(16.0, named["size"].flatMap(Double.init) ?? 156))
let gapPx = CGFloat(named["gap"].flatMap(Double.init) ?? 28)
let scheme = (named["scheme"] ?? "dark").lowercased()
let isLight = (scheme == "light")
let tintOpacity = Double(named["tint"] ?? (isLight ? "0.42" : "0.30")) ?? (isLight ? 0.42 : 0.30)
let shadowScale = max(0.0, Double(named["shadow"] ?? "1.0") ?? 1.0)

// Render at true 2x Retina scale while preserving exact requested pixel dimensions
let scale: CGFloat = 2.0
let keyPt = keySizePx / scale
let gapPt = gapPx / scale
let padPt: CGFloat = max(24.0, keyPt * 0.36)

func parseHex(_ s: String) -> (Double, Double, Double) {
    var t = s.trimmingCharacters(in: .whitespaces)
    if t.hasPrefix("#") { t.removeFirst() }
    guard t.count == 6, let v = Int(t, radix: 16) else { return isLight ? (0.93, 0.94, 0.97) : (0.14, 0.19, 0.58) }
    return (Double((v >> 16) & 255) / 255, Double((v >> 8) & 255) / 255, Double(v & 255) / 255)
}
func wcagLuminance(_ rgb: (Double, Double, Double)) -> Double {
    func lin(_ c: Double) -> Double {
        c <= 0.04045 ? (c / 12.92) : pow((c + 0.055) / 1.055, 2.4)
    }
    return 0.2126 * lin(rgb.0) + 0.7152 * lin(rgb.1) + 0.0722 * lin(rgb.2)
}

// For light mode on white tiles, sample real .glassEffect over a cool alabaster studio surface so frosted glass has crisp physical materiality
let bgRGB = parseHex(named["bg"] ?? (isLight ? "#ECEDF4" : "#2638A8"))
let bgLum = wcagLuminance(bgRGB)
let lightSurfaceRGB: (Double, Double, Double) = {
    if !isLight { return bgRGB }
    // If caller passed pure white #FFFFFF for a white tile, lift glass surface slightly to cool studio pearl so frosted glass reads crisply
    let lum = 0.2126 * bgRGB.0 + 0.7152 * bgRGB.1 + 0.0722 * bgRGB.2
    return lum > 0.96 ? (0.935, 0.945, 0.968) : bgRGB
}()

func sfSymbolForKey(_ raw: String) -> String? {
    if raw.hasPrefix("sf:") { return String(raw.dropFirst(3)) }
    switch raw.lowercased() {
    case "⌘", "cmd", "command": return "command"
    case "⇧", "shift": return "shift"
    case "⌥", "opt", "option", "alt": return "option"
    case "⌃", "ctrl", "control": return "control"
    case "⏎", "↩", "return", "enter": return "return"
    case "⇥", "tab": return "arrow.right.to.line"
    case "⌫", "delete", "backspace": return "delete.left"
    case "⌦", "fwddelete": return "delete.right"
    case "⎋", "esc", "escape": return "escape"
    case "🌐", "globe": return "globe"
    case "␣", "space": return "space"
    case "↑", "up": return "arrow.up"
    case "↓", "down": return "arrow.down"
    case "←", "left": return "arrow.left"
    case "→", "right": return "arrow.right"
    default: return nil
    }
}

func keyWidthPt(_ k: String) -> CGFloat {
    if sfSymbolForKey(k) != nil {
        let lower = k.lowercased()
        if ["space", "␣"].contains(lower) { return keyPt * 2.1 }
        if ["return", "enter", "⏎", "↩", "tab", "⇥"].contains(lower) { return keyPt * 1.25 }
        return keyPt
    }
    return k.count <= 1 ? keyPt : max(keyPt * 1.38, keyPt * (0.58 + 0.30 * CGFloat(k.count)))
}

let widthsPt = keys.map(keyWidthPt)
let rowWpt = widthsPt.reduce(0, +) + gapPt * CGFloat(max(0, keys.count - 1))
let totalWpt = rowWpt + padPt * 2
let totalHpt = keyPt + padPt * 2
let pw = Int((totalWpt * scale).rounded(.up))
let ph = Int((totalHpt * scale).rounded(.up))
let Wpt = CGFloat(pw) / scale
let Hpt = CGFloat(ph) / scale
let cornerPt = keyPt * 0.27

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

struct KeycapLabelView: View {
    let raw: String
    let keyPt: CGFloat
    let ink: Color
    var body: some View {
        if let sym = sfSymbolForKey(raw) {
            Image(systemName: sym)
                .font(.system(size: keyPt * 0.39, weight: .medium))
                .foregroundStyle(ink)
                .imageScale(.medium)
        } else {
            Text(raw)
                .font(.system(size: raw.count == 1 ? keyPt * 0.43 : keyPt * 0.28, weight: .medium, design: .default))
                .foregroundStyle(ink)
                .lineLimit(1)
                .fixedSize()
        }
    }
}

struct KeycapRowView: View {
    var body: some View {
        let shape = RoundedRectangle(cornerRadius: cornerPt, style: .continuous)
        let ink = isLight ? Color(.sRGB, red: 0.11, green: 0.115, blue: 0.125, opacity: 0.95) : Color.white.opacity(0.98)
        let sampleRGB = isLight ? lightSurfaceRGB : bgRGB
        // Adaptive smoked-glass depth for dark scheme: deepen bright coloured tiles (#1D9BF0, #FF4500) so white
        // SF Symbols always achieve >= 7:1 contrast, while softly lifting deep obsidian (#0C0E14) tiles.
        let isObsidianBg = !isLight && bgLum < 0.025
        let smokeUnderOpacity: Double = {
            if isLight || isObsidianBg { return 0.0 }
            // Target deepened body luminance <= 0.075 across any vivid colour while preserving tile hue
            let scaled = 0.28 + min(0.42, sqrt(max(0.0, bgLum)) * 0.70)
            return min(0.68, max(0.30, scaled))
        }()
        // Keep .glassEffect's own tint restrained so native Liquid Glass specular edge refraction shines crisply
        let darkGlassTint = Color.black.opacity(
            isObsidianBg
                ? min(0.26, max(0.14, tintOpacity * 0.65))
                : min(0.24, max(0.12, tintOpacity * 0.58))
        )
        ZStack {
            Color(.sRGB, red: sampleRGB.0, green: sampleRGB.1, blue: sampleRGB.2)
            HStack(spacing: gapPt) {
                ForEach(Array(keys.enumerated()), id: \.offset) { idx, label in
                    let kw = widthsPt[idx]
                    ZStack {
                        if !isLight {
                            if isObsidianBg {
                                // Subtle elevated smoked-slate base so dark keycaps separate crisply on obsidian tiles
                                shape.fill(
                                    LinearGradient(
                                        stops: [
                                            .init(color: Color(.sRGB, red: 0.20, green: 0.22, blue: 0.28, opacity: 0.62), location: 0.0),
                                            .init(color: Color(.sRGB, red: 0.13, green: 0.15, blue: 0.20, opacity: 0.56), location: 1.0)
                                        ],
                                        startPoint: .top,
                                        endPoint: .bottom
                                    )
                                )
                            } else {
                                // Hue-preserving dark smoked glass base under .glassEffect (never chalky white wash)
                                shape.fill(
                                    LinearGradient(
                                        stops: [
                                            .init(color: Color(.sRGB, red: 0.02, green: 0.03, blue: 0.06, opacity: smokeUnderOpacity * 0.88), location: 0.0),
                                            .init(color: Color(.sRGB, red: 0.01, green: 0.02, blue: 0.05, opacity: smokeUnderOpacity), location: 1.0)
                                        ],
                                        startPoint: .top,
                                        endPoint: .bottom
                                    )
                                )
                            }
                            // Pure native dark-smoked SwiftUI Liquid Glass body (zero fake stroke bevels)
                            Color.clear
                                .glassEffect(.regular.tint(darkGlassTint), in: shape)
                        } else {
                            // Pure native SwiftUI Liquid Glass body (zero fake stroke bevels)
                            Color.clear
                                .glassEffect(.regular.tint(Color.white.opacity(tintOpacity)), in: shape)

                            // Subtle cool-alabaster frosted studio gradient so light glass keycaps separate cleanly on #FFFFFF
                            shape.fill(
                                LinearGradient(
                                    stops: [
                                        .init(color: Color.white.opacity(0.55), location: 0.0),
                                        .init(color: Color(.sRGB, red: 0.955, green: 0.962, blue: 0.980, opacity: 0.40), location: 0.60),
                                        .init(color: Color(.sRGB, red: 0.925, green: 0.935, blue: 0.960, opacity: 0.52), location: 1.0)
                                    ],
                                    startPoint: .top,
                                    endPoint: .bottom
                                )
                            )
                        }

                        KeycapLabelView(raw: label, keyPt: keyPt, ink: ink)
                    }
                    .frame(width: kw, height: keyPt)
                }
            }
        }
        .frame(width: Wpt, height: Hpt)
    }
}

func keyRectsPt() -> [CGRect] {
    var rects: [CGRect] = []
    var x = (Wpt - rowWpt) / 2
    let y = (Hpt - keyPt) / 2
    for kw in widthsPt {
        rects.append(CGRect(x: x, y: y, width: kw, height: keyPt))
        x += kw + gapPt
    }
    return rects
}

func alphaCoverage() -> [Double] {
    var m = [UInt8](repeating: 0, count: pw * ph)
    let cx = CGContext(data: &m, width: pw, height: ph, bitsPerComponent: 8, bytesPerRow: pw,
                       space: CGColorSpaceCreateDeviceGray(), bitmapInfo: CGImageAlphaInfo.none.rawValue)!
    cx.translateBy(x: 0, y: CGFloat(ph))
    cx.scaleBy(x: scale, y: -scale)
    cx.setFillColor(gray: 1, alpha: 1)
    cx.setShouldAntialias(true)
    for r in keyRectsPt() {
        cx.addPath(RoundedRectangle(cornerRadius: cornerPt, style: .continuous).path(in: r).cgPath)
        cx.fillPath()
    }
    return m.map { Double($0) / 255.0 }
}

func renderKeycapShadowLayer() -> CGImage {
    let sRGB = CGColorSpace(name: CGColorSpace.sRGB)!
    let cx = CGContext(data: nil, width: pw, height: ph, bitsPerComponent: 8, bytesPerRow: pw * 4,
                       space: sRGB, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    cx.translateBy(x: 0, y: CGFloat(ph))
    cx.scaleBy(x: scale, y: -scale)
    cx.setShouldAntialias(true)
    let rects = keyRectsPt()
    let shiftX = Wpt + 120
    // Keep shadows strictly clear of outer 2px border (compose.swift ringProblem invariant)
    let maxBlur = min(keyPt * 0.22, (padPt - 6) * 0.45)

    if shadowScale > 0 {
        // Ambient soft lift shadow
        let ambAlpha = CGFloat((isLight ? 0.13 : 0.26) * shadowScale)
        let ambCol = isLight
            ? CGColor(srgbRed: 0.08, green: 0.11, blue: 0.22, alpha: ambAlpha)
            : CGColor(srgbRed: 0.01, green: 0.03, blue: 0.10, alpha: ambAlpha)
        cx.saveGState()
        cx.setShadow(offset: CGSize(width: -shiftX * scale, height: -keyPt * 0.075 * scale), blur: maxBlur * scale, color: ambCol)
        cx.setFillColor(CGColor(gray: 0, alpha: 1))
        for r in rects {
            let sr = r.offsetBy(dx: shiftX, dy: 0)
            cx.addPath(RoundedRectangle(cornerRadius: cornerPt, style: .continuous).path(in: sr).cgPath)
            cx.fillPath()
        }
        cx.restoreGState()

        // Crisp tight contact shadow right under keycap bottom
        let conAlpha = CGFloat((isLight ? 0.10 : 0.20) * shadowScale)
        let conCol = isLight
            ? CGColor(srgbRed: 0.06, green: 0.09, blue: 0.18, alpha: conAlpha)
            : CGColor(srgbRed: 0.0, green: 0.02, blue: 0.08, alpha: conAlpha)
        cx.saveGState()
        cx.setShadow(offset: CGSize(width: -shiftX * scale, height: -keyPt * 0.028 * scale), blur: min(maxBlur * 0.36, 4.5) * scale, color: conCol)
        cx.setFillColor(CGColor(gray: 0, alpha: 1))
        for r in rects {
            let sr = r.offsetBy(dx: shiftX, dy: 0)
            cx.addPath(RoundedRectangle(cornerRadius: cornerPt, style: .continuous).path(in: sr).cgPath)
            cx.fillPath()
        }
        cx.restoreGState()
    }
    return cx.makeImage()!
}

@MainActor func run() {
    let app = NSApplication.shared
    app.setActivationPolicy(.prohibited)

    let host = NSHostingView(rootView: KeycapRowView())
    let win = OffscreenWindow(contentRect: CGRect(x: -20000, y: -20000, width: Wpt, height: Hpt), styleMask: [.borderless], backing: .buffered, defer: true)
    win.isReleasedWhenClosed = false; win.isOpaque = false; win.backgroundColor = .clear; win.hasShadow = false
    // Use .darkAqua for dark-scheme smoked Liquid Glass so bright tiles never wash into milky pastel white
    win.appearance = NSAppearance(named: isLight ? .aqua : .darkAqua)
    host.frame = CGRect(x: 0, y: 0, width: Wpt, height: Hpt); win.contentView = host; host.wantsLayer = true

    let dev = MTLCreateSystemDefaultDevice()!, q = dev.makeCommandQueue()!
    let d = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: .bgra8Unorm, width: pw, height: ph, mipmapped: false)
    d.usage = [.renderTarget, .shaderRead]; d.storageMode = .shared
    let tex = dev.makeTexture(descriptor: d)!
    let r = CARenderer(mtlTexture: tex, options: [kCARendererMetalCommandQueue as String: q])

    func attach() {
        let layer = host.layer!
        r.layer = nil; CATransaction.flush(); r.layer = layer
        let ax = layer.bounds.width * layer.anchorPoint.x, ay = layer.bounds.height * layer.anchorPoint.y
        layer.sublayerTransform = scale == 1 ? CATransform3DIdentity :
            CATransform3DConcat(CATransform3DMakeScale(scale, scale, 1), CATransform3DMakeTranslation((scale - 1) * ax, (scale - 1) * ay - (scale - 1) * Hpt, 0))
        r.bounds = CGRect(x: 0, y: 0, width: CGFloat(pw), height: CGFloat(ph))
        CATransaction.flush()
    }
    func frame() { r.beginFrame(atTime: CACurrentMediaTime(), timeStamp: nil); r.addUpdate(r.bounds); r.render(); r.endFrame() }
    host.layoutSubtreeIfNeeded()
    let end = Date().addingTimeInterval(0.8)
    while Date() < end { RunLoop.main.run(until: Date().addingTimeInterval(0.05)); host.layoutSubtreeIfNeeded() }
    attach(); for _ in 0..<4 { frame() }
    RunLoop.main.run(until: Date().addingTimeInterval(0.25))
    attach(); let cb = q.makeCommandBuffer()!; frame(); cb.commit(); cb.waitUntilCompleted()

    var bgra = [UInt8](repeating: 0, count: pw * ph * 4)
    tex.getBytes(&bgra, bytesPerRow: pw * 4, from: MTLRegionMake2D(0, 0, pw, ph), mipmapLevel: 0)

    let cov = alphaCoverage()
    var rgba = [UInt8](repeating: 0, count: pw * ph * 4)
    let sampleRGB = isLight ? lightSurfaceRGB : bgRGB
    let bg = [sampleRGB.0 * 255, sampleRGB.1 * 255, sampleRGB.2 * 255]
    for y in 0..<ph {
        let srcRow = (ph - 1 - y) * pw * 4
        let dstRow = y * pw * 4
        for x in 0..<pw {
            let k = y * pw + x
            let a = cov[k]
            let si = srcRow + x * 4
            let di = dstRow + x * 4
            if a <= 0 { continue }
            let aByte = Int((a * 255).rounded())
            if aByte <= 0 { continue }
            let cols = [Double(bgra[si + 2]), Double(bgra[si + 1]), Double(bgra[si])]
            for ch in 0..<3 {
                let premul = cols[ch] - (1 - a) * bg[ch]
                rgba[di + ch] = UInt8(max(0, min(aByte, Int(premul.rounded()))))
            }
            rgba[di + 3] = UInt8(aByte)
        }
    }

    let sRGB = CGColorSpace(name: CGColorSpace.sRGB)!
    let keycapImg = CGContext(data: &rgba, width: pw, height: ph, bitsPerComponent: 8, bytesPerRow: pw * 4,
                              space: sRGB, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!.makeImage()!

    // Composite soft elevation shadow underneath + crisp Liquid Glass keycaps on top
    let outCtx = CGContext(data: nil, width: pw, height: ph, bitsPerComponent: 8, bytesPerRow: pw * 4,
                           space: sRGB, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    let full = CGRect(x: 0, y: 0, width: pw, height: ph)
    if shadowScale > 0 {
        outCtx.draw(renderKeycapShadowLayer(), in: full)
    }
    outCtx.draw(keycapImg, in: full)
    // Guarantee clean outer 2px ring (alpha == 0) for compose.swift ringProblem invariant
    var finalBuf = [UInt8](repeating: 0, count: pw * ph * 4)
    let cleanCtx = CGContext(data: &finalBuf, width: pw, height: ph, bitsPerComponent: 8, bytesPerRow: pw * 4,
                             space: sRGB, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    cleanCtx.draw(outCtx.makeImage()!, in: full)
    for y in 0..<ph {
        for x in 0..<pw where x < 2 || x >= pw - 2 || y < 2 || y >= ph - 2 {
            let i = (y * pw + x) * 4
            finalBuf[i] = 0; finalBuf[i + 1] = 0; finalBuf[i + 2] = 0; finalBuf[i + 3] = 0
        }
    }

    let dst = CGImageDestinationCreateWithURL(URL(fileURLWithPath: outPath) as CFURL, "public.png" as CFString, 1, nil)!
    CGImageDestinationAddImage(dst, cleanCtx.makeImage()!, nil)
    CGImageDestinationFinalize(dst)
    win.contentView = nil
    print("keycaps: wrote \(outPath) \(pw)x\(ph) [\(keys.joined(separator: " ")) \(scheme) scale=\(scale)]")
}

MainActor.assumeIsolated { run() }
