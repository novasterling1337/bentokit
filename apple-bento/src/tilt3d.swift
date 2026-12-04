// tilt3d: hardware-accelerated 3D perspective stage for real app UI screenshots.
// Renders crisp 3D-angled perspectives of real user PNGs using Core Animation CATransform3D +
// offscreen Metal CARenderer with subtle studio sheen, continuous corners, and grounded shadow
// fading cleanly to alpha 0 before the outer edge (passes bin/compose clean-ring checks).
//
// usage:
//   tilt3d <in.png[,in2.png,in3.png]> <out.png>
//          [--angle left|right|hero-back|isometric|fan-stack]
//          [--width PX] [--height PX] [--radius PX]
//          [--sheen 0..1] [--shadow 0..1] [--pad PX]
//          [--rx DEG] [--ry DEG] [--rz DEG] [--perspective 1200]
import AppKit
import SwiftUI
import Metal
import QuartzCore
import ImageIO

func fail(_ s: String) -> Never { FileHandle.standardError.write(("tilt3d: " + s + "\n").data(using: .utf8)!); exit(1) }

var pos: [String] = [], named: [String: String] = [:]
do {
    var it = CommandLine.arguments.dropFirst().makeIterator()
    while let s = it.next() {
        if s.hasPrefix("--") { named[String(s.dropFirst(2))] = it.next() ?? "" } else { pos.append(s) }
    }
}
guard pos.count >= 2 else {
    fail("usage: tilt3d <in.png[,in2.png,...]> <out.png> [--angle left|right|hero-back|isometric|fan-stack] [--width PX] [--height PX] [--radius PX] [--sheen 0.18] [--shadow 0.30]")
}

let inPaths = pos[0].split(separator: ",").map { String($0).trimmingCharacters(in: .whitespaces) }
let outPath = pos[1]
let angle = named["angle"] ?? "left"
let radius = CGFloat(named["radius"].flatMap(Double.init) ?? 28)
let sheen = Double(named["sheen"] ?? "0.14") ?? 0.14
let shadowStr = Double(named["shadow"] ?? "0.26") ?? 0.26
let perspective = CGFloat(named["perspective"].flatMap(Double.init) ?? 1350)
let padPx = CGFloat(named["pad"].flatMap(Double.init) ?? 84)

var cgImages: [CGImage] = []
for p in inPaths {
    guard let src = CGImageSourceCreateWithURL(URL(fileURLWithPath: p) as CFURL, nil),
          let img = CGImageSourceCreateImageAtIndex(src, 0, nil) else { fail("cannot read \(p)") }
    cgImages.append(img)
}
guard !cgImages.isEmpty else { fail("no input images") }

let first = cgImages[0]
let baseW = CGFloat(named["width"].flatMap(Double.init) ?? Double(first.width))
let baseH = CGFloat(named["height"].flatMap(Double.init) ?? Double(first.height))

struct Preset {
    var rx: Double   // pitch (deg, positive tilts top back)
    var ry: Double   // yaw (deg, positive turns right side back)
    var rz: Double   // roll (deg)
}

func presetFor(_ name: String) -> Preset {
    switch name {
    case "left":       return Preset(rx: 7, ry: 22, rz: -2.0)
    case "right":      return Preset(rx: 7, ry: -22, rz: 2.0)
    case "hero-back":  return Preset(rx: 18, ry: 0, rz: 0)
    case "isometric":  return Preset(rx: 26, ry: -28, rz: 10)
    case "fan-stack":  return Preset(rx: 10, ry: -18, rz: 2.5)
    default: fail("unknown --angle \(name) (left, right, hero-back, isometric, fan-stack)")
    }
}

var pr = presetFor(angle)
if let v = named["rx"].flatMap(Double.init) { pr.rx = v }
if let v = named["ry"].flatMap(Double.init) { pr.ry = v }
if let v = named["rz"].flatMap(Double.init) { pr.rz = v }

func deg(_ d: Double) -> CGFloat { CGFloat(d * .pi / 180.0) }

func makeCardLayer(img: CGImage, w: CGFloat, h: CGFloat, cornerR: CGFloat, sheenAmt: Double, shadowAmt: Double) -> CALayer {
    let wrap = CALayer()
    wrap.bounds = CGRect(x: 0, y: 0, width: w, height: h)
    wrap.allowsEdgeAntialiasing = true
    if shadowAmt > 0 {
        wrap.shadowColor = CGColor(gray: 0, alpha: 1)
        wrap.shadowOpacity = Float(min(1.0, shadowAmt))
        wrap.shadowRadius = max(18, min(w, h) * 0.055)
        wrap.shadowOffset = CGSize(width: pr.ry > 0 ? -12 : 12, height: -22)
        wrap.shadowPath = RoundedRectangle(cornerRadius: cornerR, style: .continuous).path(in: wrap.bounds).cgPath
    }

    let card = CALayer()
    card.frame = wrap.bounds
    card.contents = img
    card.contentsGravity = .resizeAspectFill
    card.allowsEdgeAntialiasing = true
    card.magnificationFilter = .trilinear
    card.minificationFilter = .trilinear

    let maskLayer = CAShapeLayer()
    maskLayer.frame = wrap.bounds
    maskLayer.path = RoundedRectangle(cornerRadius: cornerR, style: .continuous).path(in: wrap.bounds).cgPath
    card.mask = maskLayer

    if sheenAmt > 0 {
        let grad = CAGradientLayer()
        grad.frame = wrap.bounds
        grad.colors = [
            CGColor(srgbRed: 1, green: 1, blue: 1, alpha: CGFloat(sheenAmt)),
            CGColor(srgbRed: 1, green: 1, blue: 1, alpha: CGFloat(sheenAmt * 0.18)),
            CGColor(srgbRed: 1, green: 1, blue: 1, alpha: 0),
        ]
        grad.locations = [0.0, 0.36, 0.72]
        grad.startPoint = pr.ry >= 0 ? CGPoint(x: 0.0, y: 0.0) : CGPoint(x: 1.0, y: 0.0)
        grad.endPoint = pr.ry >= 0 ? CGPoint(x: 0.75, y: 0.85) : CGPoint(x: 0.25, y: 0.85)
        card.addSublayer(grad)
    }

    wrap.addSublayer(card)
    return wrap
}

@MainActor func run() {
    let app = NSApplication.shared
    app.setActivationPolicy(.prohibited)

    // Render on a roomy supersampled stage, then auto-crop to non-transparent bounds + clean alpha margin
    let stageW = Int((baseW * 1.65 + padPx * 2).rounded())
    let stageH = Int((baseH * 1.65 + padPx * 2).rounded())

    let root = CALayer()
    root.anchorPoint = .zero
    root.position = .zero
    root.bounds = CGRect(x: 0, y: 0, width: stageW, height: stageH)
    root.backgroundColor = CGColor(gray: 0, alpha: 0)
    root.isGeometryFlipped = false

    let container = CATransformLayer()
    container.bounds = root.bounds
    container.position = CGPoint(x: CGFloat(stageW) / 2, y: CGFloat(stageH) / 2)

    var sub = CATransform3DIdentity
    sub.m34 = -1.0 / perspective
    container.sublayerTransform = sub

    let cx = CGFloat(stageW) / 2
    let cy = CGFloat(stageH) / 2

    if angle == "fan-stack" && cgImages.count > 1 {
        let count = cgImages.count
        for (idx, img) in cgImages.enumerated() {
            let frac = Double(idx) - Double(count - 1) / 2.0
            let cw = CGFloat(img.width) * (baseH / CGFloat(img.height))
            let ch = baseH
            let card = makeCardLayer(img: img, w: cw, h: ch, cornerR: radius, sheenAmt: sheen, shadowAmt: shadowStr)
            card.position = CGPoint(x: cx + CGFloat(frac) * (cw * 0.22), y: cy - CGFloat(frac) * (ch * 0.04))
            var t = CATransform3DIdentity
            t = CATransform3DTranslate(t, 0, 0, CGFloat(idx) * 48 - CGFloat(count - 1) * 24)
            t = CATransform3DRotate(t, deg(pr.rx), 1, 0, 0)
            t = CATransform3DRotate(t, deg(pr.ry + frac * 6.5), 0, 1, 0)
            t = CATransform3DRotate(t, deg(pr.rz + frac * 3.5), 0, 0, 1)
            card.transform = t
            container.addSublayer(card)
        }
    } else {
        let card = makeCardLayer(img: first, w: baseW, h: baseH, cornerR: radius, sheenAmt: sheen, shadowAmt: shadowStr)
        card.position = CGPoint(x: cx, y: cy)
        var t = CATransform3DIdentity
        t = CATransform3DRotate(t, deg(pr.rx), 1, 0, 0)
        t = CATransform3DRotate(t, deg(pr.ry), 0, 1, 0)
        t = CATransform3DRotate(t, deg(pr.rz), 0, 0, 1)
        card.transform = t
        container.addSublayer(card)
    }

    root.addSublayer(container)

    guard let dev = MTLCreateSystemDefaultDevice(), let q = dev.makeCommandQueue() else { fail("Metal unavailable") }
    let desc = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: .bgra8Unorm, width: stageW, height: stageH, mipmapped: false)
    desc.usage = [.renderTarget, .shaderRead]
    desc.storageMode = .shared
    guard let tex = dev.makeTexture(descriptor: desc) else { fail("failed to allocate Metal texture") }

    let r = CARenderer(mtlTexture: tex, options: [kCARendererMetalCommandQueue as String: q])
    r.layer = root
    r.bounds = CGRect(x: 0, y: 0, width: stageW, height: stageH)
    CATransaction.flush()

    let cb = q.makeCommandBuffer()!
    r.beginFrame(atTime: CACurrentMediaTime(), timeStamp: nil)
    r.addUpdate(r.bounds)
    r.render()
    r.endFrame()
    cb.commit()
    cb.waitUntilCompleted()

    var bgra = [UInt8](repeating: 0, count: stageW * stageH * 4)
    tex.getBytes(&bgra, bytesPerRow: stageW * 4, from: MTLRegionMake2D(0, 0, stageW, stageH), mipmapLevel: 0)

    // Flip Metal y-up rows to top-down and find exact non-zero alpha bounding box
    var flipped = [UInt8](repeating: 0, count: stageW * stageH * 4)
    var x0 = stageW, y0 = stageH, x1 = -1, y1 = -1
    let rowBytes = stageW * 4
    for y in 0..<stageH {
        let srcOff = (stageH - 1 - y) * rowBytes
        let dstOff = y * rowBytes
        for x in 0..<stageW {
            let si = srcOff + x * 4
            let di = dstOff + x * 4
            let a = bgra[si + 3]
            flipped[di] = bgra[si]
            flipped[di + 1] = bgra[si + 1]
            flipped[di + 2] = bgra[si + 2]
            flipped[di + 3] = a
            if a > 0 {
                if x < x0 { x0 = x }
                if x > x1 { x1 = x }
                if y < y0 { y0 = y }
                if y > y1 { y1 = y }
            }
        }
    }
    guard x1 >= x0 && y1 >= y0 else { fail("rendered empty frame") }

    let margin = 12
    let cx0 = max(0, x0 - margin), cy0 = max(0, y0 - margin)
    let cx1 = min(stageW - 1, x1 + margin), cy1 = min(stageH - 1, y1 + margin)
    let outW = cx1 - cx0 + 1, outH = cy1 - cy0 + 1

    var cropped = [UInt8](repeating: 0, count: outW * outH * 4)
    for y in 0..<outH {
        let sStart = ((cy0 + y) * stageW + cx0) * 4
        let dStart = y * outW * 4
        cropped.replaceSubrange(dStart..<(dStart + outW * 4), with: flipped[sStart..<(sStart + outW * 4)])
    }

    let ctx = CGContext(data: &cropped, width: outW, height: outH, bitsPerComponent: 8, bytesPerRow: outW * 4,
                        space: CGColorSpace(name: CGColorSpace.sRGB)!,
                        bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue)!
    let outImg = ctx.makeImage()!
    let dst = CGImageDestinationCreateWithURL(URL(fileURLWithPath: outPath) as CFURL, "public.png" as CFString, 1, nil)!
    CGImageDestinationAddImage(dst, outImg, nil)
    CGImageDestinationFinalize(dst)
    print("tilt3d: wrote \(outPath) \(outW)x\(outH) (angle=\(angle), rx=\(pr.rx), ry=\(pr.ry), rz=\(pr.rz))")
}

MainActor.assumeIsolated { run() }
