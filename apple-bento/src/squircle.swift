// squircle: writes an 8-bit alpha mask (PNG) of SwiftUI continuous RoundedRectangle,
// for lifting a real UI element out of an opaque capture along its native contour.
// usage: squircle <out.png> <w> <h> <radius>
import AppKit
import SwiftUI
import ImageIO
let a = CommandLine.arguments
let w = Int(a[2])!, h = Int(a[3])!, r = CGFloat(Double(a[4])!)
let cx = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: 0, space: CGColorSpaceCreateDeviceGray(), bitmapInfo: CGImageAlphaInfo.none.rawValue)!
cx.setFillColor(gray: 0, alpha: 1); cx.fill(CGRect(x: 0, y: 0, width: w, height: h))
cx.setFillColor(gray: 1, alpha: 1); cx.setShouldAntialias(true)
cx.addPath(RoundedRectangle(cornerRadius: r, style: .continuous).path(in: CGRect(x: 0, y: 0, width: w, height: h)).cgPath); cx.fillPath()
let d = CGImageDestinationCreateWithURL(URL(fileURLWithPath: a[1]) as CFURL, "public.png" as CFString, 1, nil)!
CGImageDestinationAddImage(d, cx.makeImage()!, nil); CGImageDestinationFinalize(d)
