// glyph: renders native SF Symbols with real SwiftUI Liquid Glass (.glassEffect)
// offscreen through CARenderer into a Metal texture.
//
// usage: glyph <out.png> --name SYMBOL --height PX [--color #hex]                     one glyph
//        glyph <out.png> --row n1,n2,... --height PX --pitch PX [--stops "#..,#..,#.."] a row, hue sweeping across
// options:
//   --mode glass     (default) real SwiftUI .clear glass in the symbol's true vector outline, tinted with the glyph colour
//          jelly     native SF Symbols colour fill under the same glass
//          gradient  native SF Symbols gradient colour rendering, no glass
//          flat      native SF Symbols, one flat colour
//   --height PX      ink height of the tallest glyph (all glyphs share one point size)
//   --pitch PX       centre-to-centre distance in a row (Apple reference: ~155 px for ~115 px glyphs at 3840)
//   --stops          row colours swept left to right (default #1D4ED8,#3B82F6,#06B6D4)
//   --weight         regular|medium|semibold|bold|heavy (default semibold)
//   --glass clear|regular (default: auto, .clear on light tiles / .regular on dark tiles for zero dark cutout pools)
//   --tint A         glass tint opacity (default 0.88 light / 0.76 dark, auto-clamped to 0.62 for near-white dark-tile glyphs)
//   --spill PX       outline mask dilation (default 0 for razor-sharp inner cutouts like >_ and lock keyholes)
//   --scale S        render scale in px per point (default 3)
//   --bg #hex        tile colour the glass sees and is matted against (default #FFFFFF)
//   --matte          write an opaque PNG on --bg instead of a transparent un-matted PNG
//   --pad PX         transparent margin around the ink (default 12)
//   --info PATH      JSON with each glyph's colour, ink box, and row geometry
//   --scheme light|dark (default light)
import AppKit
import SwiftUI
import Metal
import QuartzCore
import ImageIO
@preconcurrency import CoreGraphics

func fail(_ s: String) -> Never { FileHandle.standardError.write(("glyph: " + s + "\n").data(using: .utf8)!); exit(1) }

var named: [String: String] = [:], flags = Set<String>(), positional: [String] = []
do {
    var it = CommandLine.arguments.dropFirst().makeIterator()
    let boolFlags: Set<String> = ["matte", "dump"]
    while let s = it.next() {
        if s.hasPrefix("--") {
            let k = String(s.dropFirst(2))
            if boolFlags.contains(k) { flags.insert(k) } else { named[k] = it.next() ?? "" }
        } else { positional.append(s) }
    }
}
guard let outPath = positional.first else { fail("usage: glyph out.png (--name SYMBOL | --row a,b,c --pitch PX) --height PX [--mode glass|jelly|gradient|flat] ...") }
let names: [String] = named["row"].map { $0.split(separator: ",").map { String($0).trimmingCharacters(in: .whitespaces) } } ?? named["name"].map { [$0] } ?? []
if names.isEmpty { fail("give --name SYMBOL or --row a,b,c") }
guard let targetH = named["height"].flatMap(Double.init), targetH > 0 else { fail("give --height PX (ink height of the tallest glyph)") }
let mode = named["mode"] ?? "glass"
if !["jelly", "glass", "gradient", "flat"].contains(mode) { fail("unknown --mode \(mode)") }
let pitch = named["pitch"].flatMap(Double.init) ?? 0
if names.count > 1 && pitch <= 0 { fail("a row needs --pitch PX") }
let scale = CGFloat(named["scale"].flatMap(Double.init) ?? 3)
let pad = CGFloat(named["pad"].flatMap(Double.init) ?? 12)
// Default spill=0 keeps exact antialiased vector alpha with zero background halo on any tile colour
let spill = CGFloat(named["spill"].flatMap(Double.init) ?? 0)
let weights: [String: NSFont.Weight] = ["regular": .regular, "medium": .medium, "semibold": .semibold, "bold": .bold, "heavy": .heavy]
let weight = weights[named["weight"] ?? "semibold"] ?? .semibold

typealias RGB = (r: Double, g: Double, b: Double)
func hex(_ s: String) -> RGB {
    var t = s.trimmingCharacters(in: .whitespaces); if t.hasPrefix("#") { t.removeFirst() }
    guard t.count == 6, let v = Int(t, radix: 16) else { fail("bad colour \(s)") }
    return (Double((v >> 16) & 255) / 255, Double((v >> 8) & 255) / 255, Double(v & 255) / 255)
}
let stops: [RGB] = (named["stops"] ?? named["color"] ?? "#1D4ED8,#3B82F6,#06B6D4").split(separator: ",").map { hex(String($0)) }
func sweep(_ t: Double) -> RGB {
    if stops.count == 1 { return stops[0] }
    let x = min(max(t, 0), 1) * Double(stops.count - 1)
    let i = min(Int(x), stops.count - 2), f = x - Double(i)
    let p = stops[i], q = stops[i + 1]
    return (p.r + (q.r - p.r) * f, p.g + (q.g - p.g) * f, p.b + (q.b - p.b) * f)
}
let colors: [RGB] = names.indices.map { names.count == 1 ? stops[0] : sweep(Double($0) / Double(names.count - 1)) }
let bgRGB = hex(named["bg"] ?? "#FFFFFF")

struct GState { var ctm = CGAffineTransform.identity; var fillLum: CGFloat = 0; var ncomp = 1; var cut: CGPath? = nil; var keep: CGPath? = nil }
final class Collector {
    var g = GState()
    var stack: [GState] = []
    var current = CGMutablePath()
    var result = CGMutablePath()
    var dark = CGMutablePath(), light = CGMutablePath()
    var isMask = false
    var lineWidth: CGFloat = 1
    var ops: [String: Int] = [:]
    var lastPoint = CGPoint.zero
    func count(_ s: String) { ops[s, default: 0] += 1 }
    func paint(evenOdd: Bool) {
        if current.isEmpty { return }
        var p: CGPath = evenOdd ? current.normalized(using: .evenOdd) : current.normalized(using: .winding)
        current = CGMutablePath()
        if isMask {
            if g.fillLum < 0.5 { dark = (dark.isEmpty ? p : dark.union(p, using: .winding)).mutableCopy()! }
            else { light = (light.isEmpty ? p : light.union(p, using: .winding)).mutableCopy()! }
            return
        }
        if let cut = g.cut { p = p.subtracting(cut, using: .winding) }
        if let keep = g.keep { p = p.intersection(keep, using: .winding) }
        if p.isEmpty { return }
        result = (result.isEmpty ? p : result.union(p, using: .winding)).mutableCopy()!
    }
}
func pop(_ s: CGPDFScannerRef, _ n: Int) -> [CGFloat] {
    var v = [CGFloat](repeating: 0, count: n)
    for i in stride(from: n - 1, through: 0, by: -1) { var x: CGPDFReal = 0; CGPDFScannerPopNumber(s, &x); v[i] = x }
    return v
}
func components(_ s: CGPDFScannerRef) -> Int {
    var nm: UnsafePointer<CChar>? = nil
    guard CGPDFScannerPopName(s, &nm), let nm else { return 1 }
    switch String(cString: nm) {
    case "DeviceGray", "CalGray": return 1
    case "DeviceRGB", "CalRGB": return 3
    case "DeviceCMYK": return 4
    case "Pattern": return 0
    default: break
    }
    guard let cs = currentStream, let obj = CGPDFContentStreamGetResource(cs, "ColorSpace", nm) else { return 1 }
    var arr: CGPDFArrayRef? = nil
    guard CGPDFObjectGetValue(obj, .array, &arr), let arr else { return 1 }
    var kind: UnsafePointer<CChar>? = nil
    guard CGPDFArrayGetName(arr, 0, &kind), let kind else { return 1 }
    if String(cString: kind) == "ICCBased" {
        var st: CGPDFStreamRef? = nil
        if CGPDFArrayGetStream(arr, 1, &st), let st, let d = CGPDFStreamGetDictionary(st) { var n: CGPDFInteger = 1; if CGPDFDictionaryGetInteger(d, "N", &n) { return Int(n) } }
    }
    return String(cString: kind) == "Indexed" ? 1 : 3
}
func lum(_ v: [CGFloat]) -> CGFloat {
    switch v.count {
    case 1: return v[0]
    case 3: return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]
    case 4: return (1 - v[3]) * (1 - (0.3 * v[0] + 0.59 * v[1] + 0.11 * v[2]))
    default: return 0
    }
}
func col(_ info: UnsafeMutableRawPointer?) -> Collector { Unmanaged<Collector>.fromOpaque(info!).takeUnretainedValue() }
let table = CGPDFOperatorTableCreate()!
func op(_ name: String, _ cb: CGPDFOperatorCallback) { CGPDFOperatorTableSetCallback(table, name, cb) }
var currentStream: CGPDFContentStreamRef? = nil
func scanForm(_ stream: CGPDFStreamRef, _ c: Collector) {
    guard let dict = CGPDFStreamGetDictionary(stream) else { return }
    let saved = c.g
    var mat: CGPDFArrayRef? = nil
    if CGPDFDictionaryGetArray(dict, "Matrix", &mat), let mat {
        var m = [CGFloat](repeating: 0, count: 6)
        for k in 0..<6 { var x: CGPDFReal = 0; CGPDFArrayGetNumber(mat, k, &x); m[k] = x }
        c.g.ctm = CGAffineTransform(a: m[0], b: m[1], c: m[2], d: m[3], tx: m[4], ty: m[5]).concatenating(c.g.ctm)
    }
    var res: CGPDFDictionaryRef? = nil
    let resources = CGPDFDictionaryGetDictionary(dict, "Resources", &res) ? res! : dict
    let child = CGPDFContentStreamCreateWithStream(stream, resources, currentStream!)
    let prev = currentStream; currentStream = child
    let sc = CGPDFScannerCreate(child, table, Unmanaged.passUnretained(c).toOpaque()); CGPDFScannerScan(sc)
    currentStream = prev
    let cut = c.g.cut, keep = c.g.keep
    c.g = saved
    if c.isMask { c.g.cut = cut; c.g.keep = keep }
}
op("q") { _, i in let c = col(i); c.count("q"); c.stack.append(c.g) }
op("Q") { _, i in let c = col(i); c.count("Q"); if let t = c.stack.popLast() { c.g = t } }
op("cm") { s, i in let c = col(i); c.count("cm"); let v = pop(s, 6); c.g.ctm = CGAffineTransform(a: v[0], b: v[1], c: v[2], d: v[3], tx: v[4], ty: v[5]).concatenating(c.g.ctm) }
op("w") { s, i in let c = col(i); c.lineWidth = pop(s, 1)[0] }
op("cs") { s, i in let c = col(i); c.g.ncomp = components(s) }
op("g") { s, i in let c = col(i); c.g.fillLum = lum(pop(s, 1)) }
op("rg") { s, i in let c = col(i); c.g.fillLum = lum(pop(s, 3)) }
op("k") { s, i in let c = col(i); c.g.fillLum = lum(pop(s, 4)) }
op("sc") { s, i in let c = col(i); if c.g.ncomp > 0 { c.g.fillLum = lum(pop(s, c.g.ncomp)) } }
op("scn") { s, i in let c = col(i); if c.g.ncomp > 0 { c.g.fillLum = lum(pop(s, c.g.ncomp)) } }
op("m") { s, i in let c = col(i); c.count("m"); let v = pop(s, 2); let p = CGPoint(x: v[0], y: v[1]); c.current.move(to: p, transform: c.g.ctm); c.lastPoint = p }
op("l") { s, i in let c = col(i); c.count("l"); let v = pop(s, 2); let p = CGPoint(x: v[0], y: v[1]); c.current.addLine(to: p, transform: c.g.ctm); c.lastPoint = p }
op("c") { s, i in let c = col(i); c.count("c"); let v = pop(s, 6); let p = CGPoint(x: v[4], y: v[5])
    c.current.addCurve(to: p, control1: CGPoint(x: v[0], y: v[1]), control2: CGPoint(x: v[2], y: v[3]), transform: c.g.ctm); c.lastPoint = p }
op("v") { s, i in let c = col(i); c.count("v"); let v = pop(s, 4); let p = CGPoint(x: v[2], y: v[3])
    c.current.addCurve(to: p, control1: c.lastPoint, control2: CGPoint(x: v[0], y: v[1]), transform: c.g.ctm); c.lastPoint = p }
op("y") { s, i in let c = col(i); c.count("y"); let v = pop(s, 4); let p = CGPoint(x: v[2], y: v[3])
    c.current.addCurve(to: p, control1: CGPoint(x: v[0], y: v[1]), control2: p, transform: c.g.ctm); c.lastPoint = p }
op("h") { _, i in let c = col(i); c.count("h"); c.current.closeSubpath() }
op("re") { s, i in let c = col(i); c.count("re"); let v = pop(s, 4); c.current.addRect(CGRect(x: v[0], y: v[1], width: v[2], height: v[3]), transform: c.g.ctm) }
op("f") { _, i in let c = col(i); c.count("f"); c.paint(evenOdd: false) }
op("F") { _, i in let c = col(i); c.count("F"); c.paint(evenOdd: false) }
op("f*") { _, i in let c = col(i); c.count("f*"); c.paint(evenOdd: true) }
op("B") { _, i in let c = col(i); c.count("B"); c.paint(evenOdd: false) }
op("B*") { _, i in let c = col(i); c.count("B*"); c.paint(evenOdd: true) }
op("b") { _, i in let c = col(i); c.count("b"); c.current.closeSubpath(); c.paint(evenOdd: false) }
op("b*") { _, i in let c = col(i); c.count("b*"); c.current.closeSubpath(); c.paint(evenOdd: true) }
op("S") { _, i in let c = col(i); c.count("S")
    let t = c.g.ctm, w = c.lineWidth * sqrt(abs(t.a * t.d - t.b * t.c))
    c.current = c.current.copy(strokingWithWidth: w, lineCap: .butt, lineJoin: .miter, miterLimit: 10).mutableCopy()!; c.paint(evenOdd: false) }
op("n") { _, i in let c = col(i); c.count("n"); c.current = CGMutablePath() }
op("W") { _, i in col(i).count("W") }
op("W*") { _, i in col(i).count("W*") }
op("BT") { _, i in col(i).count("BT(text!)") }
op("sh") { _, i in col(i).count("sh(shading!)") }
op("gs") { s, i in
    let c = col(i); c.count("gs")
    var nm: UnsafePointer<CChar>? = nil
    guard CGPDFScannerPopName(s, &nm), let nm, let cs = currentStream,
          let obj = CGPDFContentStreamGetResource(cs, "ExtGState", nm) else { c.count("gs(unresolved)"); return }
    var gsd: CGPDFDictionaryRef? = nil
    guard CGPDFObjectGetValue(obj, .dictionary, &gsd), let gsd else { return }
    var smName: UnsafePointer<CChar>? = nil
    if CGPDFDictionaryGetName(gsd, "SMask", &smName) { c.g.cut = nil; c.g.keep = nil; return }
    var sm: CGPDFDictionaryRef? = nil
    guard CGPDFDictionaryGetDictionary(gsd, "SMask", &sm), let sm else { return }
    var gstream: CGPDFStreamRef? = nil
    guard CGPDFDictionaryGetStream(sm, "G", &gstream), let gstream else { c.count("gs(smask without G)"); return }
    var bcLum: CGFloat = 0
    var bc: CGPDFArrayRef? = nil
    if CGPDFDictionaryGetArray(sm, "BC", &bc), let bc {
        var v: [CGFloat] = []
        for k in 0..<CGPDFArrayGetCount(bc) { var x: CGPDFReal = 0; if CGPDFArrayGetNumber(bc, k, &x) { v.append(x) } }
        bcLum = lum(v)
    }
    let m = Collector(); m.isMask = true; m.g.ctm = c.g.ctm
    scanForm(gstream, m)
    c.count("smask")
    if bcLum >= 0.5 {
        if !m.dark.isEmpty { c.g.cut = c.g.cut.map { $0.union(m.dark, using: .winding) } ?? m.dark.copy()! }
    } else {
        c.g.keep = m.light.copy()!
    }
}
op("Do") { s, i in
    let c = col(i); c.count("Do")
    var nm: UnsafePointer<CChar>? = nil
    guard CGPDFScannerPopName(s, &nm), let nm else { c.count("Do(no name)"); return }
    guard let cs = currentStream, let obj = CGPDFContentStreamGetResource(cs, "XObject", nm) else { c.count("Do(no resource)"); return }
    var stream: CGPDFStreamRef? = nil
    guard CGPDFObjectGetValue(obj, .stream, &stream), let stream else { c.count("Do(not a stream)"); return }
    var sub: UnsafePointer<CChar>? = nil
    guard let dict = CGPDFStreamGetDictionary(stream), CGPDFDictionaryGetName(dict, "Subtype", &sub), let sub,
          String(cString: sub) == "Form" else { c.count("Do(image!)"); return }
    scanForm(stream, c)
}

struct Sym { let name: String; let size: CGSize; let outline: CGPath; let ink: CGRect }
let swiftWeights: [String: Font.Weight] = ["regular": .regular, "medium": .medium, "semibold": .semibold, "bold": .bold, "heavy": .heavy]
let swiftWeight = swiftWeights[named["weight"] ?? "semibold"] ?? .semibold
@MainActor func symbolView(_ name: String, pt: CGFloat, color: Color, gradient: Bool) -> some View {
    Image(systemName: name).font(.system(size: pt, weight: swiftWeight)).foregroundStyle(color)
        .symbolColorRenderingMode(gradient ? .gradient : .flat)
}
@MainActor func outline(_ name: String, pt: CGFloat) -> Sym {
    guard NSImage(systemSymbolName: name, accessibilityDescription: nil) != nil else { fail("no SF Symbol named \(name)") }
    let r = ImageRenderer(content: symbolView(name, pt: pt, color: .black, gradient: false))
    let data = NSMutableData()
    var size = CGSize.zero
    r.render { sz, draw in
        size = sz
        var box = CGRect(origin: .zero, size: sz)
        let pdf = CGContext(consumer: CGDataConsumer(data: data as CFMutableData)!, mediaBox: &box, nil)!
        pdf.beginPDFPage(nil); draw(pdf); pdf.endPDFPage(); pdf.closePDF()
    }
    if let dumpDir = named["dump-pdf"] { data.write(toFile: "\(dumpDir)/\(name).pdf", atomically: true) }
    let doc = CGPDFDocument(CGDataProvider(data: data as CFData)!)!
    let page = doc.page(at: 1)!
    let c = Collector()
    let cs = CGPDFContentStreamCreateWithPage(page)
    currentStream = cs
    let scanner = CGPDFScannerCreate(cs, table, Unmanaged.passUnretained(c).toOpaque())
    CGPDFScannerScan(scanner)
    currentStream = nil
    if flags.contains("dump") { print("glyph: \(name) pt \(pt) size \(size) ops \(c.ops.sorted { $0.key < $1.key })") }
    if c.result.isEmpty || c.ops["Do(image!)"] != nil || c.ops["BT(text!)"] != nil || c.ops["sh(shading!)"] != nil { fail("\(name): the renderer drew no vector fills (ops \(c.ops)); it cannot be outlined") }
    var flip = CGAffineTransform(a: 1, b: 0, c: 0, d: -1, tx: 0, ty: size.height)
    let p = c.result.copy(using: &flip)!
    return Sym(name: name, size: size, outline: p, ink: p.boundingBoxOfPath)
}

let probe: CGFloat = 100
let probeH = MainActor.assumeIsolated { names.map { outline($0, pt: probe).ink.height }.max()! }
let ptPx = probe * CGFloat(targetH) / probeH
let syms = MainActor.assumeIsolated { names.map { outline($0, pt: ptPx / scale) } }
let inkPt = syms.map { $0.ink }
let pitchPt = CGFloat(pitch) / scale
let leftPt = pad / scale + inkPt[0].width / 2
let lastHalf = inkPt[inkPt.count - 1].width / 2
let maxInkH = inkPt.map { $0.height }.max()!
let canvasWpt = leftPt + pitchPt * CGFloat(max(names.count - 1, 0)) + lastHalf + pad / scale
let canvasHpt = maxInkH + 2 * pad / scale
let pw = Int((canvasWpt * scale).rounded(.up)), ph = Int((canvasHpt * scale).rounded(.up))
let Wpt = CGFloat(pw) / scale, Hpt = CGFloat(ph) / scale
let offsets: [CGPoint] = syms.indices.map { i in
    let cx = leftPt + pitchPt * CGFloat(i), cy = Hpt / 2
    return CGPoint(x: cx - syms[i].ink.midX, y: cy - syms[i].ink.midY)
}

struct OutlineShape: Shape {
    let path: CGPath; let offset: CGPoint
    func path(in rect: CGRect) -> Path {
        var t = CGAffineTransform(translationX: rect.minX + offset.x, y: rect.minY + offset.y)
        return Path(path.copy(using: &t)!)
    }
}
let bgLum = 0.2126 * bgRGB.r + 0.7152 * bgRGB.g + 0.0722 * bgRGB.b
let isDarkBg = (named["scheme"] == "dark") || (named["scheme"] == nil && bgLum < 0.25)
let glassKind = named["glass"] ?? (isDarkBg ? "regular" : "clear")
let usesGlass = mode == "jelly" || mode == "glass"
func swiftColor(_ c: RGB) -> Color { Color(.sRGB, red: c.r, green: c.g, blue: c.b) }
let tintA = named["tint"].flatMap(Double.init) ?? (isDarkBg ? 0.76 : 0.88)
let stack = Int(named["stack"] ?? "1") ?? 1
func tintColor(_ i: Int) -> Color {
    if let t = named["tint-rgb"], t != "glyph" {
        let parts = t.split(separator: ",").map { $0.trimmingCharacters(in: .whitespaces) }
        if parts.count >= 3, let r = Double(parts[0]), let g = Double(parts[1]), let b = Double(parts[2]) {
            return Color(.sRGB, red: r, green: g, blue: b)
        }
    }
    let c = colors[i]; return Color(.sRGB, red: c.r, green: c.g, blue: c.b)
}
func effectiveTint(_ i: Int) -> Double {
    if tintA <= 0 { return 0 }
    if named["tint"] != nil { return tintA }
    let c = colors[i]
    let cLum = 0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b
    // Keep pure white / near-white glyphs translucent with visible glass rim depth instead of flat blowout
    if isDarkBg && cLum > 0.86 { return min(tintA, 0.62) }
    return tintA
}
func glass(_ i: Int) -> Glass {
    let base: Glass = glassKind == "regular" ? .regular : .clear
    let a = effectiveTint(i)
    return a > 0 ? base.tint(tintColor(i).opacity(a)) : base
}
struct Scene: View {
    let withGlass: Bool
    var body: some View {
        ZStack(alignment: .topLeading) {
            Color.clear.frame(width: Wpt, height: Hpt)
            if usesGlass || flags.contains("matte") { Color(.sRGB, red: bgRGB.r, green: bgRGB.g, blue: bgRGB.b) }
            ForEach(syms.indices, id: \.self) { i in
                let s = syms[i], o = offsets[i]
                if mode != "glass" {
                    symbolView(s.name, pt: ptPx / scale, color: swiftColor(colors[i]), gradient: mode == "gradient" || named["fill"] == "gradient")
                        .frame(width: s.size.width, height: s.size.height)
                        .offset(x: o.x, y: o.y)
                }
            }
            if withGlass && usesGlass {
                ForEach(0..<max(1, stack), id: \.self) { _ in
                    ForEach(syms.indices, id: \.self) { i in
                        Color.clear.glassEffect(glass(i), in: OutlineShape(path: syms[i].outline, offset: offsets[i]))
                    }
                }
            }
        }
        .frame(width: Wpt, height: Hpt)
    }
}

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

@MainActor func render(withGlass: Bool) -> [UInt8] {
    let host = NSHostingView(rootView: Scene(withGlass: withGlass))
    let win = OffscreenWindow(contentRect: CGRect(x: -20000, y: -20000, width: Wpt, height: Hpt), styleMask: [.borderless], backing: .buffered, defer: true)
    win.isReleasedWhenClosed = false; win.isOpaque = false; win.backgroundColor = .clear; win.hasShadow = false
    win.appearance = NSAppearance(named: isDarkBg ? .darkAqua : .aqua)
    host.frame = CGRect(x: 0, y: 0, width: Wpt, height: Hpt); win.contentView = host; host.wantsLayer = true
    let dev = MTLCreateSystemDefaultDevice()!, q = dev.makeCommandQueue()!
    let d = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: .bgra8Unorm, width: pw, height: ph, mipmapped: false)
    d.usage = [.renderTarget, .shaderRead]; d.storageMode = .shared
    let tex = dev.makeTexture(descriptor: d)!
    let r = CARenderer(mtlTexture: tex, options: [kCARendererMetalCommandQueue as String: q])
    let s = scale, h = Hpt
    func attach() {
        let layer = host.layer!
        r.layer = nil; CATransaction.flush(); r.layer = layer
        let ax = layer.bounds.width * layer.anchorPoint.x, ay = layer.bounds.height * layer.anchorPoint.y
        layer.sublayerTransform = s == 1 ? CATransform3DIdentity :
            CATransform3DConcat(CATransform3DMakeScale(s, s, 1), CATransform3DMakeTranslation((s - 1) * ax, (s - 1) * ay - (s - 1) * h, 0))
        r.bounds = CGRect(x: 0, y: 0, width: CGFloat(pw), height: CGFloat(ph))
        CATransaction.flush()
    }
    func frame() { r.beginFrame(atTime: CACurrentMediaTime(), timeStamp: nil); r.addUpdate(r.bounds); r.render(); r.endFrame() }
    host.layoutSubtreeIfNeeded()
    let end = Date().addingTimeInterval(1.0)
    while Date() < end { RunLoop.main.run(until: Date().addingTimeInterval(0.05)); host.layoutSubtreeIfNeeded() }
    attach(); for _ in 0..<4 { frame() }
    RunLoop.main.run(until: Date().addingTimeInterval(0.3))
    attach(); let cb = q.makeCommandBuffer()!; frame(); cb.commit(); cb.waitUntilCompleted()
    var bgra = [UInt8](repeating: 0, count: pw * ph * 4)
    tex.getBytes(&bgra, bytesPerRow: pw * 4, from: MTLRegionMake2D(0, 0, pw, ph), mipmapLevel: 0)
    var out = [UInt8](repeating: 0, count: pw * ph * 4)
    for y in 0..<ph {
        let src = (ph - 1 - y) * pw * 4, dst = y * pw * 4
        for x in 0..<pw { let i = src + x * 4, o = dst + x * 4
            out[o] = bgra[i + 2]; out[o + 1] = bgra[i + 1]; out[o + 2] = bgra[i]; out[o + 3] = bgra[i + 3] }
    }
    win.contentView = nil
    return out
}

func coverage(grow: CGFloat) -> [Double] {
    var m = [UInt8](repeating: 0, count: pw * ph)
    let cx = CGContext(data: &m, width: pw, height: ph, bitsPerComponent: 8, bytesPerRow: pw, space: CGColorSpaceCreateDeviceGray(), bitmapInfo: CGImageAlphaInfo.none.rawValue)!
    cx.translateBy(x: 0, y: CGFloat(ph)); cx.scaleBy(x: scale, y: -scale)
    cx.setFillColor(gray: 1, alpha: 1); cx.setShouldAntialias(true)
    for i in syms.indices {
        var t = CGAffineTransform(translationX: offsets[i].x, y: offsets[i].y)
        var p: CGPath = syms[i].outline.copy(using: &t)!
        if grow > 0 { p = p.union(p.copy(strokingWithWidth: 2 * grow / scale, lineCap: .round, lineJoin: .round, miterLimit: 1), using: .winding) }
        cx.addPath(p); cx.fillPath()
    }
    return m.map { Double($0) / 255 }
}

@MainActor func main() {
    let app = NSApplication.shared; app.setActivationPolicy(.prohibited)
    var px = render(withGlass: true)
    if usesGlass && !flags.contains("matte") {
        let cov = coverage(grow: spill)
        let bg = [bgRGB.r, bgRGB.g, bgRGB.b].map { $0 * 255 }
        for k in 0..<(pw * ph) {
            let a = cov[k], i = k * 4
            if a <= 0 { px[i] = 0; px[i + 1] = 0; px[i + 2] = 0; px[i + 3] = 0; continue }
            let aByte = Int((a * 255).rounded())
            if aByte <= 0 { px[i] = 0; px[i + 1] = 0; px[i + 2] = 0; px[i + 3] = 0; continue }
            for ch in 0..<3 {
                let premul = Double(px[i + ch]) - (1 - a) * bg[ch]
                px[i + ch] = UInt8(max(0, min(aByte, Int(premul.rounded()))))
            }
            px[i + 3] = UInt8(aByte)
        }
    }
    let ctx = CGContext(data: &px, width: pw, height: ph, bitsPerComponent: 8, bytesPerRow: pw * 4, space: CGColorSpace(name: CGColorSpace.sRGB)!,
                        bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    let dst = CGImageDestinationCreateWithURL(URL(fileURLWithPath: outPath) as CFURL, "public.png" as CFString, 1, nil)!
    CGImageDestinationAddImage(dst, ctx.makeImage()!, nil); CGImageDestinationFinalize(dst)
    print("glyph: wrote \(outPath) \(pw)x\(ph) [\(mode) \(names.count) glyph(s), \(String(format: "%.1f", Double(ptPx))) px symbols, tallest ink \(targetH) px, scale \(scale)\(flags.contains("matte") ? ", matte" : "")]")
    if let info = named["info"] {
        let rows: [[String: Any]] = syms.indices.map { i in
            let ink = syms[i].ink.offsetBy(dx: offsets[i].x, dy: offsets[i].y)
            let c = colors[i]
            return ["name": syms[i].name, "color": String(format: "#%02X%02X%02X", Int(c.r * 255 + 0.5), Int(c.g * 255 + 0.5), Int(c.b * 255 + 0.5)),
                    "ink_px": [ink.minX * scale, ink.minY * scale, ink.width * scale, ink.height * scale]]
        }
        let j: [String: Any] = ["out": outPath, "px": [pw, ph], "mode": mode, "symbol_px": ptPx, "pitch_px": pitch, "height_px": targetH, "glyphs": rows]
        try? JSONSerialization.data(withJSONObject: j, options: [.prettyPrinted, .sortedKeys]).write(to: URL(fileURLWithPath: info))
    }
}
MainActor.assumeIsolated { main() }
