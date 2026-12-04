// device3d: SceneKit + Metal PBR 3D studio hardware renderer for Apple Bento v3.1.
// Renders realistic 3D-lit MacBook Pro, iPhone, iPad, and Studio Display frames
// (front or 3D-tilted studio angles, Space Black / Silver / Titanium) with ANY real
// user screenshot composited directly onto the display glass, exported as a crisp
// transparent RGBA PNG with a clean alpha=0 outer ring.
//
// usage:
//   device3d <screen.png> <out.png>
//            [--device macbook-pro|iphone|ipad|studio-display]
//            [--angle front|left|right|hero-back|isometric]
//            [--finish black|silver|titanium]
//            [--width 1400] [--height 1000]
//            [--lid-angle 106] [--fov 28]
import AppKit
import SceneKit
import Metal
import ImageIO
import SwiftUI

func fail(_ s: String) -> Never { FileHandle.standardError.write(("device3d: " + s + "\n").data(using: .utf8)!); exit(1) }

var pos: [String] = [], named: [String: String] = [:]
do {
    var it = CommandLine.arguments.dropFirst().makeIterator()
    while let s = it.next() {
        if s.hasPrefix("--") { named[String(s.dropFirst(2))] = it.next() ?? "" } else { pos.append(s) }
    }
}
guard pos.count >= 2 else {
    fail("usage: device3d <screen.png> <out.png> [--device macbook-pro|iphone|ipad|studio-display] [--angle front|left|right|hero-back|isometric] [--finish black|silver|titanium] [--width 1400] [--height 1000]")
}

let screenPath = pos[0]
let outPath = pos[1]
let device = named["device"] ?? "macbook-pro"
let angle = named["angle"] ?? "left"
let finish = named["finish"] ?? "black"
let renderW = Int(named["width"] ?? "1400") ?? 1400
let renderH = Int(named["height"] ?? "1000") ?? 1000
let lidAngleDeg = CGFloat(named["lid-angle"].flatMap(Double.init) ?? 104.0)
let fovDeg = CGFloat(named["fov"].flatMap(Double.init) ?? 26.0)

guard let srcImgSource = CGImageSourceCreateWithURL(URL(fileURLWithPath: screenPath) as CFURL, nil),
      let rawScreen = CGImageSourceCreateImageAtIndex(srcImgSource, 0, nil) else {
    fail("cannot read screen image \(screenPath)")
}

// MARK: - Studio environment map (smooth softboxes so brushed aluminum/titanium edges catch authentic Apple specular rims)
func makeStudioEnvMap() -> CGImage {
    let w = 512, h = 256
    var buf = [UInt8](repeating: 255, count: w * h * 4)
    for y in 0..<h {
        let v = Double(y) / Double(h - 1)
        for x in 0..<w {
            let u = Double(x) / Double(w - 1)
            // Soft dark-to-light studio gradient + overhead softbox + left/right rim strips
            var lum = 0.14 + 0.12 * (1.0 - v)
            // Overhead softbox
            let topBox = exp(-pow((v - 0.14) / 0.10, 2)) * exp(-pow((u - 0.50) / 0.32, 2))
            // Left rim strip
            let leftStrip = exp(-pow((u - 0.18) / 0.05, 2)) * exp(-pow((v - 0.42) / 0.28, 2))
            // Right rim strip
            let rightStrip = exp(-pow((u - 0.82) / 0.06, 2)) * exp(-pow((v - 0.38) / 0.25, 2))
            // Warm floor bounce
            let bounce = exp(-pow((v - 0.82) / 0.14, 2)) * 0.16
            lum += topBox * 0.95 + leftStrip * 0.72 + rightStrip * 0.58 + bounce
            let c = UInt8(max(0, min(255, (lum * 255).rounded())))
            let i = (y * w + x) * 4
            buf[i] = c; buf[i + 1] = c; buf[i + 2] = UInt8(min(255, Int(Double(c) * 1.03))); buf[i + 3] = 255
        }
    }
    let ctx = CGContext(data: &buf, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4,
                        space: CGColorSpace(name: CGColorSpace.sRGB)!,
                        bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
    return ctx.makeImage()!
}

/// Crops/fills user screen into exact aspect ratio of the device display with optional continuous corner mask & Dynamic Island/notch.
func prepareScreenTexture(aspect: CGFloat, cornerFrac: CGFloat, hasDynamicIsland: Bool, hasNotch: Bool) -> CGImage {
    let tw = 1600
    let th = Int((CGFloat(tw) / aspect).rounded())
    let ctx = CGContext(data: nil, width: tw, height: th, bitsPerComponent: 8, bytesPerRow: 0,
                        space: CGColorSpace(name: CGColorSpace.sRGB)!,
                        bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    ctx.interpolationQuality = .high
    // Aspect-fill source screen
    let iw = CGFloat(rawScreen.width), ih = CGFloat(rawScreen.height)
    let scale = max(CGFloat(tw) / iw, CGFloat(th) / ih)
    let dw = iw * scale, dh = ih * scale
    let dx = (CGFloat(tw) - dw) / 2, dy = (CGFloat(th) - dh) / 2
    ctx.setFillColor(CGColor(gray: 0.04, alpha: 1))
    ctx.fill(CGRect(x: 0, y: 0, width: tw, height: th))
    ctx.draw(rawScreen, in: CGRect(x: dx, y: dy, width: dw, height: dh))

    // Draw subtle Dynamic Island (iPhone) or macOS notch (MacBook Pro) in top-center
    // Note: CoreGraphics y=0 is bottom, so top is y=th
    if hasDynamicIsland {
        let diW = CGFloat(tw) * 0.29
        let diH = CGFloat(tw) * 0.082
        let diY = CGFloat(th) - CGFloat(tw) * 0.036 - diH
        let rect = CGRect(x: (CGFloat(tw) - diW) / 2, y: diY, width: diW, height: diH)
        ctx.setFillColor(CGColor(gray: 0.02, alpha: 1))
        ctx.addPath(CGPath(roundedRect: rect, cornerWidth: diH / 2, cornerHeight: diH / 2, transform: nil))
        ctx.fillPath()
    } else if hasNotch {
        let nW = CGFloat(tw) * 0.135
        let nH = CGFloat(th) * 0.034
        let rect = CGRect(x: (CGFloat(tw) - nW) / 2, y: CGFloat(th) - nH, width: nW, height: nH + 8)
        ctx.setFillColor(CGColor(gray: 0.02, alpha: 1))
        ctx.addPath(CGPath(roundedRect: rect, cornerWidth: 10, cornerHeight: 10, transform: nil))
        ctx.fillPath()
    }
    return ctx.makeImage()!
}

// MARK: - Materials
func metalMaterial(finish: String) -> SCNMaterial {
    let m = SCNMaterial()
    m.lightingModel = .physicallyBased
    switch finish {
    case "silver":
        m.diffuse.contents = NSColor(srgbRed: 0.80, green: 0.81, blue: 0.83, alpha: 1)
        m.metalness.contents = 0.88
        m.roughness.contents = 0.24
    case "titanium":
        m.diffuse.contents = NSColor(srgbRed: 0.62, green: 0.60, blue: 0.57, alpha: 1)
        m.metalness.contents = 0.85
        m.roughness.contents = 0.28
    default: // Space Black
        m.diffuse.contents = NSColor(srgbRed: 0.14, green: 0.15, blue: 0.17, alpha: 1)
        m.metalness.contents = 0.82
        m.roughness.contents = 0.26
    }
    return m
}

func bezelGlassMaterial() -> SCNMaterial {
    let m = SCNMaterial()
    m.lightingModel = .physicallyBased
    m.diffuse.contents = NSColor(srgbRed: 0.025, green: 0.026, blue: 0.032, alpha: 1)
    m.metalness.contents = 0.08
    m.roughness.contents = 0.06
    return m
}

func screenMaterial(_ img: CGImage) -> SCNMaterial {
    let m = SCNMaterial()
    m.lightingModel = .physicallyBased
    m.diffuse.contents = img
    m.emission.contents = img
    m.emission.intensity = 0.92
    m.metalness.contents = 0.0
    m.roughness.contents = 0.05
    return m
}

func roundedSlab(w: CGFloat, h: CGFloat, depth: CGFloat, radius: CGFloat, chamfer: CGFloat, mat: SCNMaterial) -> SCNNode {
    let rect = CGRect(x: -w / 2, y: -h / 2, width: w, height: h)
    let path = NSBezierPath(roundedRect: rect, xRadius: radius, yRadius: radius)
    path.flatness = 0.002
    let shape = SCNShape(path: path, extrusionDepth: depth)
    shape.chamferRadius = chamfer
    shape.materials = [mat]
    return SCNNode(geometry: shape)
}

/// Builds a crisp textured keyboard + trackpad decal for the MacBook Pro deck
func makeKeyboardDeckTexture(isDark: Bool) -> CGImage {
    let w = 1200, h = 760
    let ctx = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: 0,
                        space: CGColorSpace(name: CGColorSpace.sRGB)!,
                        bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
    if isDark {
        ctx.setFillColor(CGColor(srgbRed: 0.13, green: 0.14, blue: 0.16, alpha: 1))
    } else {
        ctx.setFillColor(CGColor(srgbRed: 0.82, green: 0.83, blue: 0.85, alpha: 1))
    }
    ctx.fill(CGRect(x: 0, y: 0, width: w, height: h))

    // Keyboard well (top half, CG y=0 is bottom so well sits near y=330..690)
    let wellRect = CGRect(x: 118, y: 344, width: 964, height: 344)
    ctx.setFillColor(CGColor(srgbRed: 0.055, green: 0.058, blue: 0.068, alpha: 1))
    ctx.addPath(CGPath(roundedRect: wellRect, cornerWidth: 18, cornerHeight: 18, transform: nil))
    ctx.fillPath()

    // Key rows inside well
    let rows = 6
    let rowGap: CGFloat = 9
    let keyH = (wellRect.height - 24 - CGFloat(rows - 1) * rowGap) / CGFloat(rows)
    ctx.setFillColor(CGColor(srgbRed: 0.11, green: 0.115, blue: 0.13, alpha: 1))
    for r in 0..<rows {
        let cols = r == 0 ? 10 : 14
        let colGap: CGFloat = 8
        let totalW = wellRect.width - 24
        let keyW = (totalW - CGFloat(cols - 1) * colGap) / CGFloat(cols)
        let ky = wellRect.minY + 12 + CGFloat(r) * (keyH + rowGap)
        for c in 0..<cols {
            let kx = wellRect.minX + 12 + CGFloat(c) * (keyW + colGap)
            let kr = CGRect(x: kx, y: ky, width: keyW, height: keyH)
            ctx.addPath(CGPath(roundedRect: kr, cornerWidth: 6, cornerHeight: 6, transform: nil))
            ctx.fillPath()
        }
    }

    // Trackpad (centered below well)
    let tpRect = CGRect(x: 375, y: 36, width: 450, height: 276)
    ctx.setFillColor(isDark ? CGColor(srgbRed: 0.155, green: 0.165, blue: 0.19, alpha: 1) : CGColor(srgbRed: 0.77, green: 0.78, blue: 0.80, alpha: 1))
    ctx.addPath(CGPath(roundedRect: tpRect, cornerWidth: 20, cornerHeight: 20, transform: nil))
    ctx.fillPath()

    return ctx.makeImage()!
}

// MARK: - Device Builders (centered around origin, clean real-world proportions)
func buildMacBookPro() -> SCNNode {
    let root = SCNNode()
    let bodyMat = metalMaterial(finish: finish)
    let glassMat = bezelGlassMaterial()
    let lidW: CGFloat = 3.12, lidH: CGFloat = 2.02, lidD: CGFloat = 0.042
    let baseW: CGFloat = 3.12, baseD: CGFloat = 2.16, baseH: CGFloat = 0.092

    // Base unibody deck
    let deck = roundedSlab(w: baseW, h: baseD, depth: baseH, radius: 0.13, chamfer: 0.022, mat: bodyMat)
    deck.eulerAngles.x = -.pi / 2
    deck.position = SCNVector3(0, -lidH / 2 + baseH / 2, baseD / 2 - 0.06)
    root.addChildNode(deck)

    // Keyboard & trackpad surface plane slightly above deck top
    let deckTex = makeKeyboardDeckTexture(isDark: finish == "black")
    let deckMat = SCNMaterial()
    deckMat.lightingModel = .physicallyBased
    deckMat.diffuse.contents = deckTex
    deckMat.metalness.contents = finish == "black" ? 0.35 : 0.60
    deckMat.roughness.contents = 0.42
    let deckPlane = SCNPlane(width: baseW - 0.14, height: baseD - 0.14)
    deckPlane.cornerRadius = 0.09
    deckPlane.materials = [deckMat]
    let deckSurf = SCNNode(geometry: deckPlane)
    deckSurf.eulerAngles.x = -.pi / 2
    deckSurf.position = SCNVector3(0, -lidH / 2 + baseH + 0.002, baseD / 2 - 0.06)
    root.addChildNode(deckSurf)

    // Subtle black hinge cylinder
    let hinge = SCNBox(width: lidW * 0.72, height: 0.055, length: 0.07, chamferRadius: 0.02)
    hinge.materials = [glassMat]
    let hingeNode = SCNNode(geometry: hinge)
    hingeNode.position = SCNVector3(0, -lidH / 2 + baseH + 0.015, -0.02)
    root.addChildNode(hingeNode)

    // Display lid pivoting from hinge
    let hingePivot = SCNNode()
    hingePivot.position = SCNVector3(0, -lidH / 2 + baseH + 0.02, -0.02)
    hingePivot.eulerAngles.x = -((lidAngleDeg - 90.0) * .pi / 180.0)

    let lidShell = roundedSlab(w: lidW, h: lidH, depth: lidD, radius: 0.12, chamfer: 0.014, mat: bodyMat)
    lidShell.position = SCNVector3(0, lidH / 2, 0)
    hingePivot.addChildNode(lidShell)

    // Black bezel glass on front of lid
    let bezel = SCNPlane(width: lidW - 0.05, height: lidH - 0.05)
    bezel.cornerRadius = 0.095
    bezel.materials = [glassMat]
    let bezelNode = SCNNode(geometry: bezel)
    bezelNode.position = SCNVector3(0, lidH / 2, lidD / 2 + 0.001)
    hingePivot.addChildNode(bezelNode)

    // Active screen surface (16:10 MacBook Pro ratio)
    let scrW = lidW - 0.16, scrH = lidH - 0.18
    let scrTex = prepareScreenTexture(aspect: scrW / scrH, cornerFrac: 0.02, hasDynamicIsland: false, hasNotch: true)
    let scrPlane = SCNPlane(width: scrW, height: scrH)
    scrPlane.cornerRadius = 0.045
    scrPlane.materials = [screenMaterial(scrTex)]
    let scrNode = SCNNode(geometry: scrPlane)
    scrNode.position = SCNVector3(0, lidH / 2 + 0.015, lidD / 2 + 0.003)
    hingePivot.addChildNode(scrNode)

    root.addChildNode(hingePivot)
    // Optically center the whole assembly
    root.position = SCNVector3(0, -0.08, -0.36)
    return root
}

func buildIPhone() -> SCNNode {
    let root = SCNNode()
    let bodyMat = metalMaterial(finish: finish)
    let glassMat = bezelGlassMaterial()
    let w: CGFloat = 1.48, h: CGFloat = 3.04, d: CGFloat = 0.165

    let chassis = roundedSlab(w: w, h: h, depth: d, radius: 0.28, chamfer: 0.028, mat: bodyMat)
    root.addChildNode(chassis)

    // Side power & volume buttons
    let btn1 = SCNBox(width: 0.024, height: 0.28, length: 0.045, chamferRadius: 0.01)
    btn1.materials = [bodyMat]
    let powerBtn = SCNNode(geometry: btn1)
    powerBtn.position = SCNVector3(w / 2 + 0.006, 0.34, 0)
    root.addChildNode(powerBtn)

    for vy in [0.52, 0.20] as [CGFloat] {
        let vb = SCNBox(width: 0.024, height: 0.22, length: 0.045, chamferRadius: 0.01)
        vb.materials = [bodyMat]
        let vn = SCNNode(geometry: vb)
        vn.position = SCNVector3(-w / 2 - 0.006, vy, 0)
        root.addChildNode(vn)
    }

    let bezel = SCNPlane(width: w - 0.055, height: h - 0.055)
    bezel.cornerRadius = 0.255
    bezel.materials = [glassMat]
    let bezelNode = SCNNode(geometry: bezel)
    bezelNode.position = SCNVector3(0, 0, d / 2 + 0.001)
    root.addChildNode(bezelNode)

    let scrW = w - 0.13, scrH = h - 0.13
    let scrTex = prepareScreenTexture(aspect: scrW / scrH, cornerFrac: 0.15, hasDynamicIsland: true, hasNotch: false)
    let scrPlane = SCNPlane(width: scrW, height: scrH)
    scrPlane.cornerRadius = 0.215
    scrPlane.materials = [screenMaterial(scrTex)]
    let scrNode = SCNNode(geometry: scrPlane)
    scrNode.position = SCNVector3(0, 0, d / 2 + 0.003)
    root.addChildNode(scrNode)
    return root
}

func buildIPad() -> SCNNode {
    let root = SCNNode()
    let bodyMat = metalMaterial(finish: finish)
    let glassMat = bezelGlassMaterial()
    let w: CGFloat = 2.86, h: CGFloat = 2.16, d: CGFloat = 0.10

    let chassis = roundedSlab(w: w, h: h, depth: d, radius: 0.18, chamfer: 0.018, mat: bodyMat)
    root.addChildNode(chassis)

    let bezel = SCNPlane(width: w - 0.05, height: h - 0.05)
    bezel.cornerRadius = 0.16
    bezel.materials = [glassMat]
    let bezelNode = SCNNode(geometry: bezel)
    bezelNode.position = SCNVector3(0, 0, d / 2 + 0.001)
    root.addChildNode(bezelNode)

    let scrW = w - 0.20, scrH = h - 0.20
    let scrTex = prepareScreenTexture(aspect: scrW / scrH, cornerFrac: 0.05, hasDynamicIsland: false, hasNotch: false)
    let scrPlane = SCNPlane(width: scrW, height: scrH)
    scrPlane.cornerRadius = 0.09
    scrPlane.materials = [screenMaterial(scrTex)]
    let scrNode = SCNNode(geometry: scrPlane)
    scrNode.position = SCNVector3(0, 0, d / 2 + 0.003)
    root.addChildNode(scrNode)
    return root
}

func buildStudioDisplay() -> SCNNode {
    let root = SCNNode()
    let silverMat = metalMaterial(finish: "silver")
    let glassMat = bezelGlassMaterial()
    let w: CGFloat = 3.24, h: CGFloat = 1.92, d: CGFloat = 0.09

    let panel = roundedSlab(w: w, h: h, depth: d, radius: 0.05, chamfer: 0.012, mat: silverMat)
    panel.position = SCNVector3(0, 0.34, 0)
    root.addChildNode(panel)

    let bezel = SCNPlane(width: w - 0.04, height: h - 0.04)
    bezel.cornerRadius = 0.035
    bezel.materials = [glassMat]
    let bezelNode = SCNNode(geometry: bezel)
    bezelNode.position = SCNVector3(0, 0.34, d / 2 + 0.001)
    root.addChildNode(bezelNode)

    let scrW = w - 0.18, scrH = h - 0.18
    let scrTex = prepareScreenTexture(aspect: scrW / scrH, cornerFrac: 0.0, hasDynamicIsland: false, hasNotch: false)
    let scrPlane = SCNPlane(width: scrW, height: scrH)
    scrPlane.materials = [screenMaterial(scrTex)]
    let scrNode = SCNNode(geometry: scrPlane)
    scrNode.position = SCNVector3(0, 0.34, d / 2 + 0.003)
    root.addChildNode(scrNode)

    // Aluminum neck
    let neck = SCNBox(width: 0.44, height: 0.88, length: 0.045, chamferRadius: 0.012)
    neck.materials = [silverMat]
    let neckNode = SCNNode(geometry: neck)
    neckNode.position = SCNVector3(0, -0.78, -0.14)
    neckNode.eulerAngles.x = 0.14
    root.addChildNode(neckNode)

    // Aluminum base foot
    let foot = roundedSlab(w: 0.92, h: 0.68, depth: 0.032, radius: 0.04, chamfer: 0.008, mat: silverMat)
    foot.eulerAngles.x = -.pi / 2
    foot.position = SCNVector3(0, -1.20, -0.02)
    root.addChildNode(foot)

    return root
}

// MARK: - Scene & Offscreen Render
@MainActor func run() {
    let app = NSApplication.shared
    app.setActivationPolicy(.prohibited)

    let scene = SCNScene()
    scene.background.contents = NSColor.clear
    scene.lightingEnvironment.contents = makeStudioEnvMap()
    scene.lightingEnvironment.intensity = 1.35

    let subject: SCNNode
    switch device {
    case "macbook-pro", "macbook": subject = buildMacBookPro()
    case "iphone":                 subject = buildIPhone()
    case "ipad":                   subject = buildIPad()
    case "studio-display":         subject = buildStudioDisplay()
    default: fail("unknown --device \(device) (macbook-pro, iphone, ipad, studio-display)")
    }

    let pivot = SCNNode()
    pivot.addChildNode(subject)
    func rad(_ d: CGFloat) -> CGFloat { d * .pi / 180.0 }
    switch angle {
    case "front":
        pivot.eulerAngles = SCNVector3(rad(4), rad(0), 0)
    case "left":
        pivot.eulerAngles = SCNVector3(rad(10), rad(24), rad(-2))
    case "right":
        pivot.eulerAngles = SCNVector3(rad(10), rad(-24), rad(2))
    case "hero-back":
        pivot.eulerAngles = SCNVector3(rad(18), rad(0), 0)
    case "isometric":
        pivot.eulerAngles = SCNVector3(rad(22), rad(-30), rad(4))
    default:
        fail("unknown --angle \(angle) (front, left, right, hero-back, isometric)")
    }
    scene.rootNode.addChildNode(pivot)

    // Key + Rim + Fill studio lights
    let key = SCNLight()
    key.type = .directional
    key.intensity = 900
    key.color = NSColor(white: 1.0, alpha: 1.0)
    let keyNode = SCNNode()
    keyNode.light = key
    keyNode.eulerAngles = SCNVector3(rad(-32), rad(28), 0)
    scene.rootNode.addChildNode(keyNode)

    let rim = SCNLight()
    rim.type = .directional
    rim.intensity = 650
    rim.color = NSColor(srgbRed: 0.88, green: 0.94, blue: 1.0, alpha: 1.0)
    let rimNode = SCNNode()
    rimNode.light = rim
    rimNode.eulerAngles = SCNVector3(rad(-18), rad(-140), 0)
    scene.rootNode.addChildNode(rimNode)

    let cam = SCNCamera()
    cam.fieldOfView = fovDeg
    cam.zNear = 0.1
    cam.zFar = 100
    cam.wantsHDR = false
    let camNode = SCNNode()
    camNode.camera = cam
    let dist: CGFloat = (device == "iphone") ? 7.8 : (device == "macbook-pro" || device == "macbook") ? 8.9 : 8.5
    camNode.position = SCNVector3(0, 0.22, dist)
    camNode.look(at: SCNVector3(0, 0, 0))
    scene.rootNode.addChildNode(camNode)

    guard let dev = MTLCreateSystemDefaultDevice() else { fail("Metal unavailable") }
    let renderer = SCNRenderer(device: dev, options: nil)
    renderer.scene = scene
    renderer.pointOfView = camNode
    renderer.autoenablesDefaultLighting = false

    let img = renderer.snapshot(atTime: 0, with: CGSize(width: renderW, height: renderH), antialiasingMode: .multisampling4X)
    guard let cg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) else { fail("snapshot failed") }

    // Auto-crop to non-zero alpha bounding box + 16 px clean transparent margin
    let w = cg.width, h = cg.height
    var rgba = [UInt8](repeating: 0, count: w * h * 4)
    let cx = CGContext(data: &rgba, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4,
                       space: CGColorSpace(name: CGColorSpace.sRGB)!,
                       bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    cx.draw(cg, in: CGRect(x: 0, y: 0, width: w, height: h))

    var x0 = w, y0 = h, x1 = -1, y1 = -1
    for y in 0..<h {
        for x in 0..<w where rgba[(y * w + x) * 4 + 3] > 2 {
            if x < x0 { x0 = x }; if x > x1 { x1 = x }
            if y < y0 { y0 = y }; if y > y1 { y1 = y }
        }
    }
    guard x1 >= x0 && y1 >= y0 else { fail("empty render") }
    let pad = 16
    let cx0 = max(0, x0 - pad), cy0 = max(0, y0 - pad)
    let cx1 = min(w - 1, x1 + pad), cy1 = min(h - 1, y1 + pad)
    let outW = cx1 - cx0 + 1, outH = cy1 - cy0 + 1

    var outBuf = [UInt8](repeating: 0, count: outW * outH * 4)
    for y in 0..<outH {
        let sStart = ((cy0 + y) * w + cx0) * 4
        let dStart = y * outW * 4
        outBuf.replaceSubrange(dStart..<(dStart + outW * 4), with: rgba[sStart..<(sStart + outW * 4)])
    }
    let outCtx = CGContext(data: &outBuf, width: outW, height: outH, bitsPerComponent: 8, bytesPerRow: outW * 4,
                           space: CGColorSpace(name: CGColorSpace.sRGB)!,
                           bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    let outImg = outCtx.makeImage()!
    let dst = CGImageDestinationCreateWithURL(URL(fileURLWithPath: outPath) as CFURL, "public.png" as CFString, 1, nil)!
    CGImageDestinationAddImage(dst, outImg, nil)
    CGImageDestinationFinalize(dst)
    print("device3d: wrote \(outPath) \(outW)x\(outH) (device=\(device), angle=\(angle), finish=\(finish))")
}

MainActor.assumeIsolated { run() }
