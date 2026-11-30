// Draws the background of Clickwheel's disk image window: an arrow from the app to the Applications
// folder and a one-line instruction. Usage: swift make_dmg_background.swift OUT.png SCALE
// The window is 640×400 points; the icons sit at (170, 185) and (470, 185) (see dmg_settings.py).
import AppKit

let args = CommandLine.arguments
let out = args[1]
let scale = CGFloat(Double(args[2]) ?? 1)
let W: CGFloat = 640, H: CGFloat = 400
let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: Int(W * scale), pixelsHigh: Int(H * scale),
                           bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
                           colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
rep.size = NSSize(width: W, height: H)
NSGraphicsContext.saveGraphicsState()
NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
let ctx = NSGraphicsContext.current!.cgContext

// Finder positions are measured from the top; drawing here starts at the bottom.
func y(_ top: CGFloat) -> CGFloat { H - top }

// background: a soft vertical gradient
NSGradient(colors: [NSColor(white: 1.0, alpha: 1), NSColor(calibratedRed: 0.945, green: 0.945, blue: 0.955, alpha: 1)])!
    .draw(in: NSRect(x: 0, y: 0, width: W, height: H), angle: -90)

// the arrow, in the darker green of the icon's ring
let green = NSColor(calibratedRed: 0.16, green: 0.72, blue: 0.42, alpha: 1)
let iconY = y(185)
let start = CGPoint(x: 258, y: iconY), end = CGPoint(x: 382, y: iconY)
let shaft = NSBezierPath()
shaft.move(to: start)
shaft.curve(to: CGPoint(x: end.x - 14, y: end.y),
            controlPoint1: CGPoint(x: start.x + 40, y: iconY + 22),
            controlPoint2: CGPoint(x: end.x - 54, y: iconY + 22))
shaft.lineWidth = 6
shaft.lineCapStyle = .round
green.setStroke()
shaft.stroke()
let head = NSBezierPath()
head.move(to: CGPoint(x: end.x + 4, y: end.y))
head.line(to: CGPoint(x: end.x - 18, y: end.y + 13))
head.line(to: CGPoint(x: end.x - 14, y: end.y))
head.line(to: CGPoint(x: end.x - 18, y: end.y - 13))
head.close()
head.lineJoinStyle = .round
head.lineWidth = 3
green.setFill()
green.setStroke()
head.fill()
head.stroke()

// the instruction under the icons
let font = NSFont.systemFont(ofSize: 15, weight: .medium)
let style = NSMutableParagraphStyle(); style.alignment = .center
let text = NSAttributedString(string: "Drag Clickwheel to Applications", attributes: [
    .font: font, .foregroundColor: NSColor(white: 0.42, alpha: 1), .paragraphStyle: style])
text.draw(in: NSRect(x: 0, y: y(330) - 10, width: W, height: 22))

ctx.flush()
NSGraphicsContext.restoreGraphicsState()
try! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: out))
