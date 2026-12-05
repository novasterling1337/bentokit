// tilt3d: hardware-accelerated 3D perspective stage for real app UI screenshots.
// Renders crisp 3D-angled perspectives of real user PNGs using Core Animation CATransform3D +
// offscreen Metal CARenderer with subtle studio sheen, continuous corners, and grounded shadow
// fading cleanly to alpha 0 before the outer edge (passes bin/compose clean-ring checks).
//
// usage:
//   tilt3d <in.png[,in2.png,in3.png]> <out.png>
//          [--angle left|right|hero-back|isometric|fan-stack|float-slight|hero-lift|cascade|duo-angle]
//          [--width PX] [--height PX] [--radius PX]
//          [--sheen 0..1] [--specular-rim 0..1] [--shadow 0..1] [--shadow-color #RRGGBB]
//          [--shadow-blur PX] [--shadow-offset-y PX] [--pad PX]
//          [--rx DEG] [--ry DEG] [--rz DEG] [--perspective PX]
import AppKit
import SwiftUI
import Metal
import QuartzCore
import ImageIO

func fail(_ s: String) -> Never { FileHandle.standardError.write(("tilt3d: " + s + "\n").data(using: .utf8)!); exit(1) }

func parseHexColor(_ raw: String?) -> CGColor {
    guard var s = raw?.trimmingCharacters(in: .whitespacesAndNewlines), !s.isEmpty else {
        return CGColor(gray: 0, alpha: 1)
    }
    if s.hasPrefix("#") { s.removeFirst() }
    if s.count == 8 { s = String(s.prefix(6)) }
    guard s.count == 6, let i = Int(s, radix: 16) else { return CGColor(gray: 0, alpha: 1) }
    return CGColor(srgbRed: CGFloat((i >> 16) & 255) / 255.0,
                   green: CGFloat((i >> 8) & 255) / 255.0,
                   blue: CGFloat(i & 255) / 255.0,
                   alpha: 1.0)
}

struct PreparedImage {
    let image: CGImage
    let hasTransparency: Bool
}

// Strips empty alpha==0 outer border rows/columns so pre-padded UI captures and window PNGs
// get tight shadows, sheen, and specular rim aligned to the actual card silhouette.
func prepareImage(_ img: CGImage) -> PreparedImage {
    let w = img.width
    let h = img.height
    guard w > 0 && h > 0 else { return PreparedImage(image: img, hasTransparency: false) }

    var buf = [UInt8](repeating: 0, count: w * h * 4)
    let cs = CGColorSpace(name: CGColorSpace.sRGB)!
    guard let ctx = CGContext(data: &buf, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4,
                              space: cs,
                              bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue | CGBitmapInfo.byteOrder32Big.rawValue) else {
        return PreparedImage(image: img, hasTransparency: false)
    }
    ctx.draw(img, in: CGRect(x: 0, y: 0, width: w, height: h))

    var x0 = w, y0 = h, x1 = -1, y1 = -1
    for y in 0..<h {
        let row = y * w * 4
        for x in 0..<w {
            if buf[row + x * 4 + 3] > 0 {
                if x < x0 { x0 = x }
                if x > x1 { x1 = x }
                if y < y0 { y0 = y }
                if y > y1 { y1 = y }
            }
        }
    }
    guard x1 >= x0 && y1 >= y0 else {
        return PreparedImage(image: img, hasTransparency: true)
    }

    var hasTrans = false
    outer: for y in y0...y1 {
        let row = y * w * 4
        for x in x0...x1 {
            if buf[row + x * 4 + 3] < 250 {
                hasTrans = true
                break outer
            }
        }
    }

    if x0 > 0 || y0 > 0 || x1 < w - 1 || y1 < h - 1 {
        let cropRect = CGRect(x: x0, y: y0, width: x1 - x0 + 1, height: y1 - y0 + 1)
        if let cropped = img.cropping(to: cropRect) {
            return PreparedImage(image: cropped, hasTransparency: hasTrans)
        }
    }
    return PreparedImage(image: img, hasTransparency: hasTrans)
}

var pos: [String] = [], named: [String: String] = [:]
do {
    var it = CommandLine.arguments.dropFirst().makeIterator()
    while let s = it.next() {
        if s.hasPrefix("--") { named[String(s.dropFirst(2))] = it.next() ?? "" } else { pos.append(s) }
    }
}
guard pos.count >= 2 else {
    fail("usage: tilt3d <in.png[,in2.png,...]> <out.png> [--angle left|right|hero-back|isometric|fan-stack|float-slight|hero-lift|cascade|duo-angle] [--width PX] [--height PX] [--radius PX] [--sheen 0.14] [--specular-rim 0] [--shadow 0.22] [--shadow-color #000000] [--shadow-blur PX] [--shadow-offset-y PX] [--pad PX]")
}

let inPaths = pos[0].split(separator: ",").map { String($0).trimmingCharacters(in: .whitespaces) }
let outPath = pos[1]
let angle = named["angle"] ?? "left"
let radius = max(0.0, CGFloat(named["radius"].flatMap(Double.init) ?? 28))
let sheen = max(0.0, min(1.0, Double(named["sheen"] ?? "0.14") ?? 0.14))
let specularRim = max(0.0, min(1.0, Double(named["specular-rim"] ?? "0") ?? 0.0))
let shadowStr = max(0.0, min(1.0, Double(named["shadow"] ?? "0.22") ?? 0.22))
let shadowCol = parseHexColor(named["shadow-color"])
let optShadowBlur = named["shadow-blur"].flatMap(Double.init).map { max(0.0, CGFloat($0)) }
let optShadowOffsetY = named["shadow-offset-y"].flatMap(Double.init).map { CGFloat($0) }
let optPerspective = named["perspective"].flatMap(Double.init).map { max(320.0, CGFloat($0)) }
let padPx = max(0.0, CGFloat(named["pad"].flatMap(Double.init) ?? 84))
let optWidth = named["width"].flatMap(Double.init).map { max(16.0, CGFloat($0)) }
let optHeight = named["height"].flatMap(Double.init).map { max(16.0, CGFloat($0)) }

var prepImages: [PreparedImage] = []
for p in inPaths {
    guard let src = CGImageSourceCreateWithURL(URL(fileURLWithPath: p) as CFURL, nil),
          let img = CGImageSourceCreateImageAtIndex(src, 0, nil) else { fail("cannot read \(p)") }
    prepImages.append(prepareImage(img))
}
guard !prepImages.isEmpty else { fail("no input images") }

struct Preset {
    var rx: Double   // pitch (deg, positive tilts top back)
    var ry: Double   // yaw (deg, positive turns right side back)
    var rz: Double   // roll (deg)
}

func presetFor(_ name: String) -> Preset {
    switch name {
    case "left":         return Preset(rx: 7, ry: 22, rz: -2.0)
    case "right":        return Preset(rx: 7, ry: -22, rz: 2.0)
    case "hero-back":    return Preset(rx: 18, ry: 0, rz: 0)
    case "isometric":    return Preset(rx: 26, ry: -28, rz: 10)
    case "fan-stack":    return Preset(rx: 10, ry: -18, rz: 2.5)
    case "float-slight": return Preset(rx: 5, ry: -11, rz: 1.0)
    case "hero-lift":    return Preset(rx: 12, ry: -14, rz: 1.5)
    case "cascade":      return Preset(rx: 9, ry: -16, rz: 1.5)
    case "duo-angle":    return Preset(rx: 7, ry: 14, rz: 0.0)
    default: fail("unknown --angle \(name) (left, right, hero-back, isometric, fan-stack, float-slight, hero-lift, cascade, duo-angle)")
    }
}

var pr = presetFor(angle)
if let v = named["rx"].flatMap(Double.init) { pr.rx = v }
if let v = named["ry"].flatMap(Double.init) { pr.ry = v }
if let v = named["rz"].flatMap(Double.init) { pr.rz = v }

func deg(_ d: Double) -> CGFloat { CGFloat(d * .pi / 180.0) }

// Aspect-preserving fit: never crops source UI text or edges even when caller supplies a box.
func fitSingleSize(img: CGImage, optW: CGFloat?, optH: CGFloat?) -> CGSize {
    let iw = CGFloat(img.width)
    let ih = CGFloat(img.height)
    if let w = optW, let h = optH {
        let s = min(w / iw, h / ih)
        return CGSize(width: max(1, (iw * s).rounded()), height: max(1, (ih * s).rounded()))
    } else if let w = optW {
        return CGSize(width: max(1, w.rounded()), height: max(1, (w * ih / iw).rounded()))
    } else if let h = optH {
        return CGSize(width: max(1, (h * iw / ih).rounded()), height: max(1, h.rounded()))
    }
    return CGSize(width: iw, height: ih)
}

struct CardSpec {
    let prep: PreparedImage
    let w: CGFloat
    let h: CGFloat
    let dx: CGFloat
    let dy: CGFloat
    let transform: CATransform3D
    let cornerR: CGFloat
    let sheenAmt: Double
    let specularRimAmt: Double
    let shadowAmt: Double
    let shadowBlur: CGFloat
    let shadowOffset: CGSize
    let yawDeg: Double
}

func shadowParams(w: CGFloat, h: CGFloat, shadowAmt: Double) -> (blur: CGFloat, offset: CGSize) {
    guard shadowAmt > 0 else { return (0, .zero) }
    let maxDim = max(w, h)
    let blur = optShadowBlur ?? max(24.0, maxDim * 0.032)
    let offY = optShadowOffsetY ?? max(14.0, maxDim * 0.022)
    // Negative height in Core Animation Y-up space casts shadow cleanly downward below the card.
    return (blur, CGSize(width: 0, height: -offY))
}

func makeCardLayer(spec: CardSpec, shadowColor: CGColor) -> CALayer {
    let w = spec.w
    let h = spec.h
    let effectiveCornerR = min(spec.cornerR, min(w, h) * 0.5)

    let wrap = CALayer()
    wrap.bounds = CGRect(x: 0, y: 0, width: w, height: h)
    wrap.masksToBounds = false
    wrap.allowsEdgeAntialiasing = true

    let rrPath = effectiveCornerR > 0
        ? RoundedRectangle(cornerRadius: effectiveCornerR, style: .continuous).path(in: wrap.bounds).cgPath
        : nil

    if spec.shadowAmt > 0 {
        wrap.shadowColor = shadowColor
        // Refined Apple studio elevation curve: keeps --shadow 0.14..0.26 crisp and zero-mud.
        wrap.shadowOpacity = Float(min(1.0, spec.shadowAmt * 0.55))
        wrap.shadowRadius = spec.shadowBlur
        wrap.shadowOffset = spec.shadowOffset
        // Use exact alpha silhouette for pre-rounded/transparent inputs (bezels, UI popovers),
        // and fast exact rrPath for opaque cards so shadow never bleeds into empty transparent regions.
        if !spec.prep.hasTransparency, let path = rrPath {
            wrap.shadowPath = path
        } else {
            wrap.shadowPath = nil
        }
    }

    let card = CALayer()
    card.frame = wrap.bounds
    card.contents = spec.prep.image
    card.contentsGravity = .resize
    card.allowsEdgeAntialiasing = true
    card.magnificationFilter = .trilinear
    card.minificationFilter = .trilinear

    if let path = rrPath {
        let maskLayer = CAShapeLayer()
        maskLayer.frame = wrap.bounds
        maskLayer.path = path
        card.mask = maskLayer
    }

    if spec.sheenAmt > 0 || spec.specularRimAmt > 0 {
        let overlayHost = CALayer()
        overlayHost.frame = wrap.bounds
        overlayHost.allowsEdgeAntialiasing = true
        if spec.prep.hasTransparency {
            // Clip optical sheen and rim strictly to the card's actual opaque silhouette.
            let imgAlphaMask = CALayer()
            imgAlphaMask.frame = wrap.bounds
            imgAlphaMask.contents = spec.prep.image
            imgAlphaMask.contentsGravity = .resize
            overlayHost.mask = imgAlphaMask
        }

        if spec.sheenAmt > 0 {
            let grad = CAGradientLayer()
            grad.frame = wrap.bounds
            grad.colors = [
                CGColor(srgbRed: 1, green: 1, blue: 1, alpha: CGFloat(spec.sheenAmt)),
                CGColor(srgbRed: 1, green: 1, blue: 1, alpha: CGFloat(spec.sheenAmt * 0.18)),
                CGColor(srgbRed: 1, green: 1, blue: 1, alpha: 0),
            ]
            grad.locations = [0.0, 0.36, 0.72]
            // CA y-up space (flipped to top-down on export): y=1 is visual top
            grad.startPoint = spec.yawDeg >= 0 ? CGPoint(x: 0.0, y: 1.0) : CGPoint(x: 1.0, y: 1.0)
            grad.endPoint = spec.yawDeg >= 0 ? CGPoint(x: 0.75, y: 0.15) : CGPoint(x: 0.25, y: 0.15)
            overlayHost.addSublayer(grad)
        }

        if spec.specularRimAmt > 0 {
            // Top-leading inner specular rim clipped strictly inside card.mask & image alpha.
            let rimPath = rrPath ?? CGPath(rect: wrap.bounds, transform: nil)
            let rimStroke = CAShapeLayer()
            rimStroke.frame = wrap.bounds
            rimStroke.path = rimPath
            rimStroke.fillColor = nil
            rimStroke.strokeColor = CGColor(srgbRed: 1, green: 1, blue: 1, alpha: 1)
            rimStroke.lineWidth = max(3.0, min(w, h) * 0.006)
            rimStroke.allowsEdgeAntialiasing = true

            let rimMask = CAGradientLayer()
            rimMask.frame = wrap.bounds
            rimMask.colors = [
                CGColor(srgbRed: 1, green: 1, blue: 1, alpha: CGFloat(spec.specularRimAmt)),
                CGColor(srgbRed: 1, green: 1, blue: 1, alpha: CGFloat(spec.specularRimAmt * 0.28)),
                CGColor(srgbRed: 1, green: 1, blue: 1, alpha: 0),
            ]
            rimMask.locations = [0.0, 0.38, 0.72]
            rimMask.startPoint = spec.yawDeg >= 0 ? CGPoint(x: 0.0, y: 1.0) : CGPoint(x: 1.0, y: 1.0)
            rimMask.endPoint = spec.yawDeg >= 0 ? CGPoint(x: 0.68, y: 0.28) : CGPoint(x: 0.32, y: 0.28)
            rimStroke.mask = rimMask
            overlayHost.addSublayer(rimStroke)
        }

        card.addSublayer(overlayHost)
    }

    wrap.addSublayer(card)
    return wrap
}

// Projects a local point (lx, ly, 0) on a card through its 3D transform and container perspective.
func projectLocalPoint(_ lx: CGFloat, _ ly: CGFloat, dx: CGFloat, dy: CGFloat, t: CATransform3D, persp: CGFloat) -> CGPoint {
    let tx = lx * t.m11 + ly * t.m21 + t.m41 + dx
    let ty = lx * t.m12 + ly * t.m22 + t.m42 + dy
    let tz = lx * t.m13 + ly * t.m23 + t.m43
    let denom = max(0.18, 1.0 - tz / persp)
    return CGPoint(x: tx / denom, y: ty / denom)
}

func computeStageSize(specs: [CardSpec], persp: CGFloat, safetyPad: CGFloat) -> (Int, Int) {
    var minX: CGFloat = 0
    var maxX: CGFloat = 0
    var minY: CGFloat = 0
    var maxY: CGFloat = 0
    var initialized = false

    func include(_ p: CGPoint) {
        if !initialized {
            minX = p.x; maxX = p.x; minY = p.y; maxY = p.y
            initialized = true
        } else {
            minX = min(minX, p.x); maxX = max(maxX, p.x)
            minY = min(minY, p.y); maxY = max(maxY, p.y)
        }
    }

    for spec in specs {
        let spread: CGFloat = spec.shadowAmt > 0 ? ceil(spec.shadowBlur * 4.0 + 40.0) : 24.0
        let offMinX = min(0, spec.shadowOffset.width)
        let offMaxX = max(0, spec.shadowOffset.width)
        let offMinY = min(0, spec.shadowOffset.height)
        let offMaxY = max(0, spec.shadowOffset.height)

        // 1. Project shadow-expanded local corners (handles local-space shadow transforms).
        let lx0 = -spec.w * 0.5 - spread + offMinX
        let lx1 =  spec.w * 0.5 + spread + offMaxX
        let ly0 = -spec.h * 0.5 - spread + offMinY
        let ly1 =  spec.h * 0.5 + spread + offMaxY
        for lx in [lx0, lx1] {
            for ly in [ly0, ly1] {
                include(projectLocalPoint(lx, ly, dx: spec.dx, dy: spec.dy, t: spec.transform, persp: persp))
            }
        }

        // 2. Also project exact card corners and expand in screen space (handles post-transform blur).
        for lx in [-spec.w * 0.5, spec.w * 0.5] {
            for ly in [-spec.h * 0.5, spec.h * 0.5] {
                let p = projectLocalPoint(lx, ly, dx: spec.dx, dy: spec.dy, t: spec.transform, persp: persp)
                include(CGPoint(x: p.x - spread + offMinX, y: p.y - spread + offMinY))
                include(CGPoint(x: p.x + spread + offMaxX, y: p.y + spread + offMaxY))
            }
        }
    }

    let halfW = ceil(max(abs(minX), abs(maxX)) + safetyPad)
    let halfH = ceil(max(abs(minY), abs(maxY)) + safetyPad)
    // Keep dimensions even and within Metal 2D texture limits.
    let stageW = min(8192, max(64, Int(halfW) * 2))
    let stageH = min(8192, max(64, Int(halfH) * 2))
    return (stageW, stageH)
}

@MainActor func renderStage(specs: [CardSpec], persp: CGFloat, stageW: Int, stageH: Int,
                            dev: MTLDevice, queue: MTLCommandQueue) -> (flipped: [UInt8], x0: Int, y0: Int, x1: Int, y1: Int) {
    let root = CALayer()
    root.anchorPoint = .zero
    root.position = .zero
    root.bounds = CGRect(x: 0, y: 0, width: stageW, height: stageH)
    root.backgroundColor = CGColor(gray: 0, alpha: 0)
    root.masksToBounds = false
    root.isGeometryFlipped = false

    let container = CATransformLayer()
    container.bounds = root.bounds
    container.position = CGPoint(x: CGFloat(stageW) / 2, y: CGFloat(stageH) / 2)
    container.masksToBounds = false

    var sub = CATransform3DIdentity
    sub.m34 = -1.0 / persp
    container.sublayerTransform = sub

    let cx = CGFloat(stageW) / 2
    let cy = CGFloat(stageH) / 2

    for spec in specs {
        let card = makeCardLayer(spec: spec, shadowColor: shadowCol)
        card.position = CGPoint(x: cx + spec.dx, y: cy + spec.dy)
        card.transform = spec.transform
        container.addSublayer(card)
    }

    root.addSublayer(container)

    let desc = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: .bgra8Unorm, width: stageW, height: stageH, mipmapped: false)
    desc.usage = [.renderTarget, .shaderRead]
    desc.storageMode = .shared
    guard let tex = dev.makeTexture(descriptor: desc) else { fail("failed to allocate Metal texture \(stageW)x\(stageH)") }

    let r = CARenderer(mtlTexture: tex, options: [kCARendererMetalCommandQueue as String: queue])
    r.layer = root
    r.bounds = CGRect(x: 0, y: 0, width: stageW, height: stageH)
    CATransaction.flush()

    let cb = queue.makeCommandBuffer()!
    r.beginFrame(atTime: CACurrentMediaTime(), timeStamp: nil)
    r.addUpdate(r.bounds)
    r.render()
    r.endFrame()
    cb.commit()
    cb.waitUntilCompleted()

    var bgra = [UInt8](repeating: 0, count: stageW * stageH * 4)
    tex.getBytes(&bgra, bytesPerRow: stageW * 4, from: MTLRegionMake2D(0, 0, stageW, stageH), mipmapLevel: 0)

    // Flip Metal y-up rows to top-down and find exact alpha >= 1 bounding box.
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
    return (flipped, x0, y0, x1, y1)
}

@MainActor func run() {
    let app = NSApplication.shared
    app.setActivationPolicy(.prohibited)

    let firstPrep = prepImages[0]
    let firstSize = fitSingleSize(img: firstPrep.image, optW: optWidth, optH: optHeight)
    let sharedH: CGFloat = {
        if let h = optHeight { return h }
        if let w = optWidth { return max(1, (w * CGFloat(firstPrep.image.height) / CGFloat(firstPrep.image.width)).rounded()) }
        return CGFloat(firstPrep.image.height)
    }()

    var specs: [CardSpec] = []

    if angle == "fan-stack" && prepImages.count > 1 {
        let count = prepImages.count
        var widths: [CGFloat] = []
        for prep in prepImages {
            widths.append(max(1, (CGFloat(prep.image.width) * (sharedH / CGFloat(prep.image.height))).rounded()))
        }
        let refW = widths.max() ?? firstSize.width
        let maxAbsYawDeg = (0..<count).map { idx -> Double in
            let frac = Double(idx) - Double(count - 1) / 2.0
            return abs(pr.ry + frac * 6.5)
        }.max() ?? abs(pr.ry)
        // Separate fanned planes by enough Z-depth that angled cards never slice through each other.
        let zStep = max(84.0, refW * sin(deg(maxAbsYawDeg)) * 0.95 + 48.0)
        for (idx, prep) in prepImages.enumerated() {
            let frac = Double(idx) - Double(count - 1) / 2.0
            let cw = widths[idx]
            let ch = sharedH
            let yaw = pr.ry + frac * 6.5
            let sp = shadowParams(w: cw, h: ch, shadowAmt: shadowStr)
            var t = CATransform3DIdentity
            t = CATransform3DTranslate(t, 0, 0, CGFloat(idx) * zStep - CGFloat(count - 1) * (zStep * 0.5))
            t = CATransform3DRotate(t, deg(pr.rx), 1, 0, 0)
            t = CATransform3DRotate(t, deg(yaw), 0, 1, 0)
            t = CATransform3DRotate(t, deg(pr.rz + frac * 3.5), 0, 0, 1)
            specs.append(CardSpec(
                prep: prep, w: cw, h: ch,
                dx: CGFloat(frac) * (refW * 0.24),
                dy: -CGFloat(frac) * (ch * 0.04),
                transform: t, cornerR: radius, sheenAmt: sheen,
                specularRimAmt: specularRim, shadowAmt: shadowStr,
                shadowBlur: sp.blur, shadowOffset: sp.offset, yawDeg: yaw
            ))
        }
    } else if angle == "cascade" && prepImages.count > 1 {
        // Front card (index 0) crisp; rear cards stepped diagonally +X, visually -Y (upward in CA +Y), -Z
        let count = min(prepImages.count, 3)
        let widths = (0..<count).map { idx -> CGFloat in
            let im = prepImages[idx].image
            return max(1, (CGFloat(im.width) * (sharedH / CGFloat(im.height))).rounded())
        }
        let stepX = max(widths[0], optWidth ?? widths[0]) * 0.16
        let stepY = sharedH * 0.11
        let centerOffX = CGFloat(count - 1) * stepX * 0.5
        let centerOffY = CGFloat(count - 1) * stepY * 0.5
        for idx in (0..<count).reversed() {
            let prep = prepImages[idx]
            let step = CGFloat(idx)
            let cw = widths[idx]
            let ch = sharedH
            let depthShadow = shadowStr * (idx == 0 ? 1.0 : max(0.55, 1.0 - Double(idx) * 0.18))
            let sp = shadowParams(w: cw, h: ch, shadowAmt: depthShadow)
            var t = CATransform3DIdentity
            t = CATransform3DTranslate(t, 0, 0, -step * 78.0)
            t = CATransform3DRotate(t, deg(pr.rx), 1, 0, 0)
            t = CATransform3DRotate(t, deg(pr.ry), 0, 1, 0)
            t = CATransform3DRotate(t, deg(pr.rz), 0, 0, 1)
            specs.append(CardSpec(
                prep: prep, w: cw, h: ch,
                dx: step * stepX - centerOffX,
                dy: step * stepY - centerOffY,
                transform: t, cornerR: radius, sheenAmt: sheen,
                specularRimAmt: specularRim, shadowAmt: depthShadow,
                shadowBlur: sp.blur, shadowOffset: sp.offset, yawDeg: pr.ry
            ))
        }
    } else if angle == "duo-angle" {
        // Two cards angled subtly inward toward each other (+yaw left, -yaw right), centered as a pair.
        let leftPrep = prepImages[0]
        let rightPrep = prepImages.count > 1 ? prepImages[1] : prepImages[0]
        let lw = max(1, (CGFloat(leftPrep.image.width) * (sharedH / CGFloat(leftPrep.image.height))).rounded())
        let rw = max(1, (CGFloat(rightPrep.image.width) * (sharedH / CGFloat(rightPrep.image.height))).rounded())
        let yaw = abs(pr.ry)
        let gap = max(28.0, min(lw, rw) * 0.08)
        let totalW = lw + gap + rw

        let spL = shadowParams(w: lw, h: sharedH, shadowAmt: shadowStr)
        var tL = CATransform3DIdentity
        tL = CATransform3DRotate(tL, deg(pr.rx), 1, 0, 0)
        tL = CATransform3DRotate(tL, deg(yaw), 0, 1, 0)
        tL = CATransform3DRotate(tL, deg(-pr.rz), 0, 0, 1)
        specs.append(CardSpec(
            prep: leftPrep, w: lw, h: sharedH,
            dx: -totalW * 0.5 + lw * 0.5, dy: 0,
            transform: tL, cornerR: radius, sheenAmt: sheen,
            specularRimAmt: specularRim, shadowAmt: shadowStr,
            shadowBlur: spL.blur, shadowOffset: spL.offset, yawDeg: yaw
        ))

        let spR = shadowParams(w: rw, h: sharedH, shadowAmt: shadowStr)
        var tR = CATransform3DIdentity
        tR = CATransform3DRotate(tR, deg(pr.rx), 1, 0, 0)
        tR = CATransform3DRotate(tR, deg(-yaw), 0, 1, 0)
        tR = CATransform3DRotate(tR, deg(pr.rz), 0, 0, 1)
        specs.append(CardSpec(
            prep: rightPrep, w: rw, h: sharedH,
            dx: totalW * 0.5 - rw * 0.5, dy: 0,
            transform: tR, cornerR: radius, sheenAmt: sheen,
            specularRimAmt: specularRim, shadowAmt: shadowStr,
            shadowBlur: spR.blur, shadowOffset: spR.offset, yawDeg: -yaw
        ))
    } else {
        let sp = shadowParams(w: firstSize.width, h: firstSize.height, shadowAmt: shadowStr)
        var t = CATransform3DIdentity
        t = CATransform3DRotate(t, deg(pr.rx), 1, 0, 0)
        t = CATransform3DRotate(t, deg(pr.ry), 0, 1, 0)
        t = CATransform3DRotate(t, deg(pr.rz), 0, 0, 1)
        specs.append(CardSpec(
            prep: firstPrep, w: firstSize.width, h: firstSize.height,
            dx: 0, dy: 0,
            transform: t, cornerR: radius, sheenAmt: sheen,
            specularRimAmt: specularRim, shadowAmt: shadowStr,
            shadowBlur: sp.blur, shadowOffset: sp.offset, yawDeg: pr.ry
        ))
    }

    let maxCardDim = specs.map { max($0.w, $0.h) }.max() ?? max(firstSize.width, firstSize.height)
    let persp = optPerspective ?? max(1350.0, maxCardDim * 1.9)
    let safetyPad = max(padPx, 48.0)

    guard let dev = MTLCreateSystemDefaultDevice(), let q = dev.makeCommandQueue() else { fail("Metal unavailable") }

    var (stageW, stageH) = computeStageSize(specs: specs, persp: persp, safetyPad: safetyPad)
    var rendered = renderStage(specs: specs, persp: persp, stageW: stageW, stageH: stageH, dev: dev, queue: q)

    // Failsafe: if any shadow or projected edge ever came within 2 px of the Metal texture border,
    // expand the offscreen canvas and re-render once so zero pixels are ever clipped.
    if rendered.x1 >= rendered.x0 && rendered.y1 >= rendered.y0 {
        let nearEdge = rendered.x0 <= 2 || rendered.y0 <= 2 || rendered.x1 >= stageW - 3 || rendered.y1 >= stageH - 3
        if nearEdge && (stageW < 8192 || stageH < 8192) {
            stageW = min(8192, Int((Double(stageW) * 1.45).rounded()) & ~1)
            stageH = min(8192, Int((Double(stageH) * 1.45).rounded()) & ~1)
            rendered = renderStage(specs: specs, persp: persp, stageW: stageW, stageH: stageH, dev: dev, queue: q)
        }
    }

    let x0 = rendered.x0, y0 = rendered.y0, x1 = rendered.x1, y1 = rendered.y1
    guard x1 >= x0 && y1 >= y0 else { fail("rendered empty frame") }

    // Guarantee a clean >=16 px pure alpha==0 outer ring around all non-zero pixels (never clips shadow).
    let contentW = x1 - x0 + 1
    let contentH = y1 - y0 + 1
    let outMargin = 16
    let outW = contentW + outMargin * 2
    let outH = contentH + outMargin * 2

    var cropped = [UInt8](repeating: 0, count: outW * outH * 4)
    for y in 0..<contentH {
        let sStart = ((y0 + y) * stageW + x0) * 4
        let dStart = ((outMargin + y) * outW + outMargin) * 4
        cropped.replaceSubrange(dStart..<(dStart + contentW * 4), with: rendered.flipped[sStart..<(sStart + contentW * 4)])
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
