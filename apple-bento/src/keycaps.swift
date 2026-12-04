// keycaps: renders a crisp row of real macOS SwiftUI Liquid Glass (.glassEffect) shortcut keycaps
// offscreen via CARenderer into a transparent PNG (zero outlines, zero fake borders).
//
// usage:
//   keycaps <out.png> --keys "⇧,⌘,P" [--size 150] [--gap 28] [--scheme light|dark] [--tint 0.55] [--bg "#1D4ED8"]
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
guard let outPath = pos.first else { fail("usage: keycaps <out.png> --keys \"⇧,⌘,P\" [--size 150] [--gap 28] [--scheme light|dark]") }
let keys = (named["keys"] ?? "⇧,⌘,P").split(separator: ",").map { String($0).trimmingCharacters(in: .whitespaces) }
guard !keys.isEmpty else { fail("no keys provided") }

let keySizePx = CGFloat(named["size"].flatMap(Double.init) ?? 156)
let gapPx = CGFloat(named["gap"].flatMap(Double.init) ?? 28)
let scheme = named["scheme"] ?? "dark"
let tintOpacity = Double(named["tint"] ?? (scheme == "dark" ? "0.28" : "0.52")) ?? 0.35
let scale: CGFloat = 1.0
let keyPt = keySizePx
let gapPt = gapPx
let padPt: CGFloat = 32

func parseHex(_ s: String) -> (Double, Double, Double) {
    var t = s.trimmingCharacters(in: .whitespaces)
    if t.hasPrefix("#") { t.removeFirst() }
    guard t.count == 6, let v = Int(t, radix: 16) else { return scheme == "dark" ? (0.14, 0.19, 0.58) : (0.96, 0.97, 0.99) }
    return (Double((v >> 16) & 255) / 255, Double((v >> 8) & 255) / 255, Double(v & 255) / 255)
}
let bgRGB = parseHex(named["bg"] ?? (scheme == "dark" ? "#2638A8" : "#FFFFFF"))

func keyWidthPt(_ k: String) -> CGFloat {
    k.count <= 1 ? keyPt : max(keyPt * 1.45, keyPt * (0.62 + 0.34 * CGFloat(k.count)))
}

let widthsPt = keys.map(keyWidthPt)
let totalWpt = widthsPt.reduce(0, +) + gapPt * CGFloat(max(0, keys.count - 1)) + padPt * 2
let totalHpt = keyPt + padPt * 2
let pw = Int((totalWpt * scale).rounded(.up))
let ph = Int((totalHpt * scale).rounded(.up))
let Wpt = CGFloat(pw) / scale
let Hpt = CGFloat(ph) / scale
let cornerPt = keyPt * 0.28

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

struct KeycapRowView: View {
    var body: some View {
        ZStack {
            Color(.sRGB, red: bgRGB.0, green: bgRGB.1, blue: bgRGB.2)
            HStack(spacing: gapPt) {
                ForEach(Array(keys.enumerated()), id: \.offset) { idx, label in
                    let kw = widthsPt[idx]
                    ZStack {
                        Color.clear
                            .glassEffect(.regular.tint(Color.white.opacity(tintOpacity)), in: RoundedRectangle(cornerRadius: cornerPt, style: .continuous))
                        Text(label)
                            .font(.system(size: label.count == 1 ? keyPt * 0.44 : keyPt * 0.30, weight: .semibold, design: .rounded))
                            .foregroundStyle(scheme == "dark" ? Color.white.opacity(0.96) : Color(red: 0.11, green: 0.11, blue: 0.12))
                            .lineLimit(1)
                            .fixedSize()
                    }
                    .frame(width: kw, height: keyPt)
                }
            }
        }
        .frame(width: Wpt, height: Hpt)
    }
}

func alphaCoverage() -> [Double] {
    var m = [UInt8](repeating: 0, count: pw * ph)
    let cx = CGContext(data: &m, width: pw, height: ph, bitsPerComponent: 8, bytesPerRow: pw,
                       space: CGColorSpaceCreateDeviceGray(), bitmapInfo: CGImageAlphaInfo.none.rawValue)!
    cx.translateBy(x: 0, y: CGFloat(ph))
    cx.scaleBy(x: scale, y: -scale)
    cx.setFillColor(gray: 1, alpha: 1)
    cx.setShouldAntialias(true)
    var x = (Wpt - (widthsPt.reduce(0, +) + gapPt * CGFloat(max(0, keys.count - 1)))) / 2
    let y = (Hpt - keyPt) / 2
    for kw in widthsPt {
        let r = CGRect(x: x, y: y, width: kw, height: keyPt)
        cx.addPath(RoundedRectangle(cornerRadius: cornerPt, style: .continuous).path(in: r).cgPath)
        cx.fillPath()
        x += kw + gapPt
    }
    return m.map { Double($0) / 255.0 }
}

@MainActor func run() {
    let app = NSApplication.shared
    app.setActivationPolicy(.prohibited)

    let host = NSHostingView(rootView: KeycapRowView())
    let win = OffscreenWindow(contentRect: CGRect(x: -20000, y: -20000, width: Wpt, height: Hpt), styleMask: [.borderless], backing: .buffered, defer: true)
    win.isReleasedWhenClosed = false; win.isOpaque = false; win.backgroundColor = .clear; win.hasShadow = false
    win.appearance = NSAppearance(named: scheme == "dark" ? .darkAqua : .aqua)
    host.frame = CGRect(x: 0, y: 0, width: Wpt, height: Hpt); win.contentView = host; host.wantsLayer = true

    let dev = MTLCreateSystemDefaultDevice()!, q = dev.makeCommandQueue()!
    let d = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: .bgra8Unorm, width: pw, height: ph, mipmapped: false)
    d.usage = [.renderTarget, .shaderRead]; d.storageMode = .shared
    let tex = dev.makeTexture(descriptor: d)!
    let r = CARenderer(mtlTexture: tex, options: [kCARendererMetalCommandQueue as String: q])

    func attach() {
        let layer = host.layer!
        r.layer = nil; CATransaction.flush(); r.layer = layer
        layer.sublayerTransform = CATransform3DIdentity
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
    let bg = [bgRGB.0 * 255, bgRGB.1 * 255, bgRGB.2 * 255]
    for y in 0..<ph {
        let srcRow = (ph - 1 - y) * pw * 4
        let dstRow = y * pw * 4
        for x in 0..<pw {
            let k = y * pw + x
            let a = cov[k]
            let si = srcRow + x * 4
            let di = dstRow + x * 4
            if a <= 0 { continue }
            let cols = [Double(bgra[si + 2]), Double(bgra[si + 1]), Double(bgra[si])]
            for ch in 0..<3 {
                let fg = (cols[ch] - (1 - a) * bg[ch]) / a
                rgba[di + ch] = UInt8(max(0, min(255, (fg * a).rounded())))
            }
            rgba[di + 3] = UInt8((a * 255).rounded())
        }
    }

    let ctx = CGContext(data: &rgba, width: pw, height: ph, bitsPerComponent: 8, bytesPerRow: pw * 4,
                        space: CGColorSpace(name: CGColorSpace.sRGB)!,
                        bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    let dst = CGImageDestinationCreateWithURL(URL(fileURLWithPath: outPath) as CFURL, "public.png" as CFString, 1, nil)!
    CGImageDestinationAddImage(dst, ctx.makeImage()!, nil)
    CGImageDestinationFinalize(dst)
    win.contentView = nil
    print("keycaps: wrote \(outPath) \(pw)x\(ph) [\(keys.joined(separator: " ")) \(scheme)]")
}

MainActor.assumeIsolated { run() }
