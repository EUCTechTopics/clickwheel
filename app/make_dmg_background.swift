// Draws the background of Clickwheel's disk image window: light silver (like a click wheel, and light
// enough for Finder's black icon names), faint rings, a soft green glow behind both icons, and a
// glowing arc (like the ring in the app icon) from the app to Applications, with "DRAG TO INSTALL".
// Usage: swift make_dmg_background.swift OUT.png SCALE
// The window is 660×400 points; 115-point icons sit at (165, 168) and (495, 168) (see dmg_settings.py).
import AppKit

let args = CommandLine.arguments
let out = args[1]
let scale = CGFloat(Double(args[2]) ?? 1)
let W: CGFloat = 660, H: CGFloat = 400
let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: Int(W * scale), pixelsHigh: Int(H * scale),
                           bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
                           colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
rep.size = NSSize(width: W, height: H)
NSGraphicsContext.saveGraphicsState()
NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
let ctx = NSGraphicsContext.current!.cgContext

func y(_ top: CGFloat) -> CGFloat { H - top }       // Finder measures from the top
let green = NSColor(calibratedRed: 0.30, green: 0.92, blue: 0.55, alpha: 1)   // the icon's ring (glow)
let deep = NSColor(calibratedRed: 0.10, green: 0.66, blue: 0.38, alpha: 1)    // the arc, readable on silver
let iconTop: CGFloat = 168                                                    // the icons' centre line
let left = CGPoint(x: 165, y: y(iconTop)), right = CGPoint(x: 495, y: y(iconTop))

// silver, lighter in the middle
NSGradient(colors: [NSColor(white: 0.985, alpha: 1), NSColor(white: 0.84, alpha: 1)])!
    .draw(fromCenter: CGPoint(x: W / 2, y: y(iconTop)), radius: 0, toCenter: CGPoint(x: W / 2, y: y(iconTop)), radius: 420, options: [])

// faint concentric rings, like a click wheel seen from above, centred between the icons
for (i, r) in [150, 210, 270, 330].enumerated() {
    let ring = NSBezierPath(ovalIn: NSRect(x: W / 2 - CGFloat(r), y: y(iconTop) - CGFloat(r), width: CGFloat(r * 2), height: CGFloat(r * 2)))
    ring.lineWidth = 1
    NSColor(white: 0, alpha: 0.055 - Double(i) * 0.01).setStroke()
    ring.stroke()
}

// a soft green glow behind each icon
for c in [left, right] {
    NSGradient(colors: [green.withAlphaComponent(0.2), green.withAlphaComponent(0.0)])!
        .draw(fromCenter: c, radius: 0, toCenter: c, radius: 110, options: [])
}

// the arc: a flat part of a circle from x = 250 to 410 (30 points clear of both icons), rising 18
// points in the middle, glowing, with an arrowhead
let halfChord: CGFloat = 80, rise: CGFloat = 18
let radius = (halfChord * halfChord + rise * rise) / (2 * rise)
let a1 = acos(halfChord / radius) * 180 / .pi, a0 = 180 - a1  // degrees, from the app side to the folder side
let arcCenter = CGPoint(x: W / 2, y: y(iconTop) + 4 - radius * sin(a1 * .pi / 180))
let arc = NSBezierPath()
arc.appendArc(withCenter: arcCenter, radius: radius, startAngle: a0, endAngle: a1 + 3, clockwise: true)
arc.lineCapStyle = .round
ctx.saveGState()
ctx.setShadow(offset: .zero, blur: 9, color: green.withAlphaComponent(0.55).cgColor)
// fade in from the app: draw in short segments with rising opacity
let steps = 40
for i in 0..<steps {
    let t0 = CGFloat(i) / CGFloat(steps), t1 = CGFloat(i + 1) / CGFloat(steps)
    let seg = NSBezierPath()
    seg.appendArc(withCenter: arcCenter, radius: radius, startAngle: a0 + (a1 + 3 - a0) * t0,
                  endAngle: a0 + (a1 + 3 - a0) * t1, clockwise: true)
    seg.lineWidth = 3
    seg.lineCapStyle = .round
    deep.withAlphaComponent(0.15 + 0.85 * t1).setStroke()
    seg.stroke()
}
// arrowhead at the end of the arc, pointing along it (clockwise tangent)
let endRad = a1 * .pi / 180
let tip = CGPoint(x: arcCenter.x + radius * cos(endRad), y: arcCenter.y + radius * sin(endRad))
let dir = CGVector(dx: sin(endRad), dy: -cos(endRad))           // clockwise direction
let nrm = CGVector(dx: -dir.dy, dy: dir.dx)
let back: CGFloat = 13, half: CGFloat = 7
let head = NSBezierPath()
head.move(to: CGPoint(x: tip.x + dir.dx * 6, y: tip.y + dir.dy * 6))
head.line(to: CGPoint(x: tip.x - dir.dx * back + nrm.dx * half, y: tip.y - dir.dy * back + nrm.dy * half))
head.line(to: CGPoint(x: tip.x - dir.dx * (back - 5), y: tip.y - dir.dy * (back - 5)))
head.line(to: CGPoint(x: tip.x - dir.dx * back - nrm.dx * half, y: tip.y - dir.dy * back - nrm.dy * half))
head.close()
deep.setFill()
head.fill()
ctx.restoreGState()

// "DRAG TO INSTALL", small and spaced out, under the arc
let style = NSMutableParagraphStyle(); style.alignment = .center
let text = NSAttributedString(string: "DRAG TO INSTALL", attributes: [
    .font: NSFont.systemFont(ofSize: 10, weight: .semibold), .kern: 2.6,
    .foregroundColor: NSColor(white: 0, alpha: 0.36), .paragraphStyle: style])
text.draw(in: NSRect(x: 0, y: y(iconTop + 16) - 7, width: W, height: 15))

ctx.flush()
NSGraphicsContext.restoreGraphicsState()
try! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: out))
