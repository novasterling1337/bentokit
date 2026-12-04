// sym2svg: extracts any macOS SF Symbol's exact vector outline into a centered 1024x1024 SVG
// suitable for Apple Icon Composer (.icon/Assets/*.svg).
// usage: sym2svg <out.svg> <symbolName> [targetSize=620] [weight=semibold]
import AppKit
import SwiftUI
@preconcurrency import CoreGraphics

func fail(_ s: String) -> Never { FileHandle.standardError.write(("sym2svg: " + s + "\n").data(using: .utf8)!); exit(1) }

let a = CommandLine.arguments
guard a.count >= 3 else { fail("usage: sym2svg <out.svg> <symbolName> [targetSize=620] [weight=semibold]") }
let outPath = a[1]
let symName = a[2]
let targetSize = CGFloat(a.count > 3 ? (Double(a[3]) ?? 620) : 620)
let weightMap: [String: Font.Weight] = ["regular": .regular, "medium": .medium, "semibold": .semibold, "bold": .bold, "heavy": .heavy]
let swiftWeight = weightMap[a.count > 4 ? a[4] : "semibold"] ?? .semibold

struct GState { var ctm = CGAffineTransform.identity; var fillLum: CGFloat = 0; var ncomp = 1; var cut: CGPath? = nil; var keep: CGPath? = nil }
final class Collector {
    var g = GState()
    var stack: [GState] = []
    var current = CGMutablePath()
    var result = CGMutablePath()
    var dark = CGMutablePath(), light = CGMutablePath()
    var isMask = false
    var lineWidth: CGFloat = 1
    var lastPoint = CGPoint.zero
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
var currentStream: CGPDFContentStreamRef? = nil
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
op("q") { _, i in let c = col(i); c.stack.append(c.g) }
op("Q") { _, i in let c = col(i); if let t = c.stack.popLast() { c.g = t } }
op("cm") { s, i in let c = col(i); let v = pop(s, 6); c.g.ctm = CGAffineTransform(a: v[0], b: v[1], c: v[2], d: v[3], tx: v[4], ty: v[5]).concatenating(c.g.ctm) }
op("w") { s, i in col(i).lineWidth = pop(s, 1)[0] }
op("cs") { s, i in col(i).g.ncomp = components(s) }
op("g") { s, i in col(i).g.fillLum = lum(pop(s, 1)) }
op("rg") { s, i in col(i).g.fillLum = lum(pop(s, 3)) }
op("k") { s, i in col(i).g.fillLum = lum(pop(s, 4)) }
op("sc") { s, i in let c = col(i); if c.g.ncomp > 0 { c.g.fillLum = lum(pop(s, c.g.ncomp)) } }
op("scn") { s, i in let c = col(i); if c.g.ncomp > 0 { c.g.fillLum = lum(pop(s, c.g.ncomp)) } }
op("m") { s, i in let c = col(i); let v = pop(s, 2); let p = CGPoint(x: v[0], y: v[1]); c.current.move(to: p, transform: c.g.ctm); c.lastPoint = p }
op("l") { s, i in let c = col(i); let v = pop(s, 2); let p = CGPoint(x: v[0], y: v[1]); c.current.addLine(to: p, transform: c.g.ctm); c.lastPoint = p }
op("c") { s, i in let c = col(i); let v = pop(s, 6); let p = CGPoint(x: v[4], y: v[5])
    c.current.addCurve(to: p, control1: CGPoint(x: v[0], y: v[1]), control2: CGPoint(x: v[2], y: v[3]), transform: c.g.ctm); c.lastPoint = p }
op("v") { s, i in let c = col(i); let v = pop(s, 4); let p = CGPoint(x: v[2], y: v[3])
    c.current.addCurve(to: p, control1: c.lastPoint, control2: CGPoint(x: v[0], y: v[1]), transform: c.g.ctm); c.lastPoint = p }
op("y") { s, i in let c = col(i); let v = pop(s, 4); let p = CGPoint(x: v[2], y: v[3])
    c.current.addCurve(to: p, control1: CGPoint(x: v[0], y: v[1]), control2: p, transform: c.g.ctm); c.lastPoint = p }
op("h") { _, i in col(i).current.closeSubpath() }
op("re") { s, i in let c = col(i); let v = pop(s, 4); c.current.addRect(CGRect(x: v[0], y: v[1], width: v[2], height: v[3]), transform: c.g.ctm) }
op("f") { _, i in col(i).paint(evenOdd: false) }
op("F") { _, i in col(i).paint(evenOdd: false) }
op("f*") { _, i in col(i).paint(evenOdd: true) }
op("B") { _, i in col(i).paint(evenOdd: false) }
op("B*") { _, i in col(i).paint(evenOdd: true) }
op("b") { _, i in let c = col(i); c.current.closeSubpath(); c.paint(evenOdd: false) }
op("b*") { _, i in let c = col(i); c.current.closeSubpath(); c.paint(evenOdd: true) }
op("S") { _, i in let c = col(i); let t = c.g.ctm; let w = c.lineWidth * sqrt(abs(t.a * t.d - t.b * t.c))
    c.current = c.current.copy(strokingWithWidth: w, lineCap: .butt, lineJoin: .miter, miterLimit: 10).mutableCopy()!; c.paint(evenOdd: false) }
op("n") { _, i in col(i).current = CGMutablePath() }
op("gs") { s, i in
    let c = col(i)
    var nm: UnsafePointer<CChar>? = nil
    guard CGPDFScannerPopName(s, &nm), let nm, let cs = currentStream,
          let obj = CGPDFContentStreamGetResource(cs, "ExtGState", nm) else { return }
    var gsd: CGPDFDictionaryRef? = nil
    guard CGPDFObjectGetValue(obj, .dictionary, &gsd), let gsd else { return }
    var smName: UnsafePointer<CChar>? = nil
    if CGPDFDictionaryGetName(gsd, "SMask", &smName) { c.g.cut = nil; c.g.keep = nil; return }
    var sm: CGPDFDictionaryRef? = nil
    guard CGPDFDictionaryGetDictionary(gsd, "SMask", &sm), let sm else { return }
    var gstream: CGPDFStreamRef? = nil
    guard CGPDFDictionaryGetStream(sm, "G", &gstream), let gstream else { return }
    var bcLum: CGFloat = 0
    var bc: CGPDFArrayRef? = nil
    if CGPDFDictionaryGetArray(sm, "BC", &bc), let bc {
        var v: [CGFloat] = []
        for k in 0..<CGPDFArrayGetCount(bc) { var x: CGPDFReal = 0; if CGPDFArrayGetNumber(bc, k, &x) { v.append(x) } }
        bcLum = lum(v)
    }
    let m = Collector(); m.isMask = true; m.g.ctm = c.g.ctm
    scanForm(gstream, m)
    if bcLum >= 0.5 {
        if !m.dark.isEmpty { c.g.cut = c.g.cut.map { $0.union(m.dark, using: .winding) } ?? m.dark.copy()! }
    } else {
        c.g.keep = m.light.copy()!
    }
}
op("Do") { s, i in
    let c = col(i)
    var nm: UnsafePointer<CChar>? = nil
    guard CGPDFScannerPopName(s, &nm), let nm, let cs = currentStream,
          let obj = CGPDFContentStreamGetResource(cs, "XObject", nm) else { return }
    var stream: CGPDFStreamRef? = nil
    guard CGPDFObjectGetValue(obj, .stream, &stream), let stream else { return }
    var sub: UnsafePointer<CChar>? = nil
    guard let dict = CGPDFStreamGetDictionary(stream), CGPDFDictionaryGetName(dict, "Subtype", &sub), let sub,
          String(cString: sub) == "Form" else { return }
    scanForm(stream, c)
}

func pathToSVG(_ path: CGPath) -> String {
    var d = ""
    func f(_ v: CGFloat) -> String { String(format: "%.2f", Double(v)) }
    path.applyWithBlock { elPtr in
        let el = elPtr.pointee
        switch el.type {
        case .moveToPoint:
            let p = el.points[0]
            d += "M\(f(p.x)) \(f(p.y)) "
        case .addLineToPoint:
            let p = el.points[0]
            d += "L\(f(p.x)) \(f(p.y)) "
        case .addQuadCurveToPoint:
            let p1 = el.points[0], p2 = el.points[1]
            d += "Q\(f(p1.x)) \(f(p1.y)) \(f(p2.x)) \(f(p2.y)) "
        case .addCurveToPoint:
            let p1 = el.points[0], p2 = el.points[1], p3 = el.points[2]
            d += "C\(f(p1.x)) \(f(p1.y)) \(f(p2.x)) \(f(p2.y)) \(f(p3.x)) \(f(p3.y)) "
        case .closeSubpath:
            d += "Z "
        @unknown default:
            break
        }
    }
    return d.trimmingCharacters(in: .whitespaces)
}

@MainActor func run() {
    guard NSImage(systemSymbolName: symName, accessibilityDescription: nil) != nil else { fail("no SF Symbol named \(symName)") }
    let r = ImageRenderer(content: Image(systemName: symName).font(.system(size: 300, weight: swiftWeight)).foregroundStyle(.black))
    let data = NSMutableData()
    var size = CGSize.zero
    r.render { sz, draw in
        size = sz
        var box = CGRect(origin: .zero, size: sz)
        let pdf = CGContext(consumer: CGDataConsumer(data: data as CFMutableData)!, mediaBox: &box, nil)!
        pdf.beginPDFPage(nil); draw(pdf); pdf.endPDFPage(); pdf.closePDF()
    }
    let doc = CGPDFDocument(CGDataProvider(data: data as CFData)!)!
    let page = doc.page(at: 1)!
    let c = Collector()
    let cs = CGPDFContentStreamCreateWithPage(page)
    currentStream = cs
    let scanner = CGPDFScannerCreate(cs, table, Unmanaged.passUnretained(c).toOpaque())
    CGPDFScannerScan(scanner)
    currentStream = nil
    if c.result.isEmpty { fail("\(symName): no vector outline extracted") }
    var flip = CGAffineTransform(a: 1, b: 0, c: 0, d: -1, tx: 0, ty: size.height)
    let flipped = c.result.copy(using: &flip)!
    let bb = flipped.boundingBoxOfPath
    let sc = targetSize / max(bb.width, bb.height)
    var fit = CGAffineTransform(translationX: 512 - bb.midX * sc, y: 512 - bb.midY * sc).scaledBy(x: sc, y: sc)
    let centered = flipped.copy(using: &fit)!
    let dStr = pathToSVG(centered)
    let svg = """
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024" width="1024" height="1024">
      <path fill="#FFFFFF" d="\(dStr)"/>
    </svg>
    """
    try! svg.write(toFile: outPath, atomically: true, encoding: .utf8)
    print("sym2svg: wrote \(outPath) (\(symName))")
}

MainActor.assumeIsolated { run() }
