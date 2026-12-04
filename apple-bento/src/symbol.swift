// symbol: renders an SF Symbol natively (vector, at the exact placed pixel size) to a transparent PNG with padding.
// usage: symbol <out.png> <name> <pointSize px> <weight: regular|medium|semibold|bold> <hex,hex,...palette> [pad]
import AppKit
let a = CommandLine.arguments
let out = a[1], name = a[2], pt = CGFloat(Double(a[3])!)
let weight: NSFont.Weight = ["regular": .regular, "medium": .medium, "semibold": .semibold, "bold": .bold][a[4]] ?? .regular
func hex(_ s: Substring) -> NSColor { let v = Int(s.dropFirst(s.hasPrefix("#") ? 1 : 0), radix: 16)!; return NSColor(srgbRed: CGFloat((v >> 16) & 255) / 255, green: CGFloat((v >> 8) & 255) / 255, blue: CGFloat(v & 255) / 255, alpha: 1) }
let pal = a[5].split(separator: ",").map(hex)
let pad = CGFloat(a.count > 6 ? Double(a[6])! : 8)
var conf = NSImage.SymbolConfiguration(pointSize: pt, weight: weight)
conf = conf.applying(NSImage.SymbolConfiguration(paletteColors: pal))
guard let img = NSImage(systemSymbolName: name, accessibilityDescription: nil)?.withSymbolConfiguration(conf) else { fatalError("no symbol \(name)") }
let w = Int(ceil(img.size.width + 2 * pad)), h = Int(ceil(img.size.height + 2 * pad))
let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: w, pixelsHigh: h, bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
rep.size = NSSize(width: w, height: h)
NSGraphicsContext.saveGraphicsState(); NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
img.draw(in: NSRect(x: pad, y: pad, width: img.size.width, height: img.size.height))
NSGraphicsContext.restoreGraphicsState()
try! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: out))
print("symbol: \(name) \(w)x\(h)")
