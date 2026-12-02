import SwiftUI
import ScopeBarCore

/// Grid sprite: one character per pixel, '.' = transparent. Drawn as integer-scaled rects so
/// edges stay crisp (nearest-neighbour by construction).
struct PixelLayer {
    var rows: [String]
    var dx: Int = 0
    var dy: Int = 0
}

struct PixelSprite: View {
    var layers: [PixelLayer]
    var palette: [Character: Color]
    var columns: Int
    var rowsCount: Int
    var scale: CGFloat

    var body: some View {
        Canvas { ctx, _ in
            for layer in layers {
                for (y, row) in layer.rows.enumerated() {
                    for (x, ch) in row.enumerated() where ch != "." {
                        guard let color = palette[ch] else { continue }
                        let rect = CGRect(
                            x: CGFloat(x + layer.dx) * scale,
                            y: CGFloat(y + layer.dy) * scale,
                            width: scale,
                            height: scale
                        )
                        ctx.fill(Path(rect), with: .color(color))
                    }
                }
            }
        }
        .frame(width: CGFloat(columns) * scale, height: CGFloat(rowsCount) * scale)
        .accessibilityHidden(true)
    }
}

/// Placeholder pixel knight (16×16) — final art drops in later with the same API.
enum PixelKnight {
    enum Pose { case rest, shieldUp, down, unsure }

    static let body = PixelLayer(rows: [
        "................",
        ".......PP.......",
        "......PP........",
        ".....HHHHH......",
        "....HHHHHHH.....",
        "....HHVVVVH.....",
        "....HHHHHHH.....",
        ".....hhhhh......",
        "....BBBBBBBB....",
        "...BBBBBBBBBB...",
        "...BBbBBBBbBB...",
        "....BBBBBBBB....",
        "....bbbbbbbb....",
        ".....LL..LL.....",
        ".....LL..LL.....",
        "....LLL..LLL....",
    ])

    static let sword = PixelLayer(rows: [
        "W", "W", "W", "W", "W", "W", "W", "W",
    ], dx: 13, dy: 2)
    static let guardBar = PixelLayer(rows: ["GGG", ".g."], dx: 12, dy: 10)

    static let shieldRows = [
        "SSSSS",
        "SsEsS",
        "SEEES",
        "SsEsS",
        ".SSS.",
        "..S..",
    ]

    static let fallenShield = PixelLayer(rows: [
        ".SSSSS.",
        "SsEEEsS",
    ], dx: 0, dy: 14)

    static let question = PixelLayer(rows: [
        ".QQ.",
        "Q..Q",
        "...Q",
        "..Q.",
        "....",
        "..Q.",
    ], dx: 12, dy: 0)

    static func layers(_ pose: Pose) -> [PixelLayer] {
        switch pose {
        case .rest:
            return [body, sword, guardBar, PixelLayer(rows: shieldRows, dx: 1, dy: 8)]
        case .shieldUp:
            return [body, sword, guardBar, PixelLayer(rows: shieldRows, dx: 2, dy: 4)]
        case .down:
            return [body, fallenShield]
        case .unsure:
            return [body, question, PixelLayer(rows: shieldRows, dx: 1, dy: 8)]
        }
    }

    static func palette(accent: Color, dim: Bool) -> [Character: Color] {
        func c(_ r: Double, _ g: Double, _ b: Double) -> Color {
            let k = dim ? 0.62 : 1.0
            return Color(red: r * k, green: g * k, blue: b * k)
        }
        return [
            "P": accent,
            "H": c(0.784, 0.804, 0.835), "h": c(0.549, 0.576, 0.627), "V": c(0.133, 0.145, 0.169),
            "B": c(0.663, 0.690, 0.733), "b": c(0.451, 0.478, 0.529), "L": c(0.427, 0.455, 0.510),
            "W": c(0.902, 0.914, 0.933), "G": c(0.690, 0.553, 0.341), "g": c(0.420, 0.310, 0.180),
            "S": c(0.290, 0.345, 0.459), "s": c(0.224, 0.267, 0.361), "E": accent,
            "Q": c(0.70, 0.72, 0.76),
        ]
    }
}

struct KnightPixelView: View {
    var pose: PixelKnight.Pose
    var accent: Color
    var dim: Bool = false
    var scale: CGFloat = 4

    var body: some View {
        PixelSprite(
            layers: PixelKnight.layers(pose),
            palette: PixelKnight.palette(accent: accent, dim: dim),
            columns: 16, rowsCount: 16, scale: scale
        )
    }
}

/// 8×8 event-kind icons, drawn at 2× → 16pt.
enum PixelIcon {
    static func rows(_ kind: EventKind) -> [String] {
        switch kind {
        case .read: return [
            "..MMM...",
            ".M...M..",
            ".M...M..",
            ".M...M..",
            "..MMM...",
            ".....M..",
            "......M.",
            ".......M",
        ]
        case .write: return [
            "......MM",
            ".....MMM",
            "....MMM.",
            "...MMM..",
            "..MMM...",
            ".MMM....",
            ".MM.....",
            "M.......",
        ]
        case .shell: return [
            "MMMMMMMM",
            "M......M",
            "M.M....M",
            "M..M...M",
            "M.M....M",
            "M...MM.M",
            "M......M",
            "MMMMMMMM",
        ]
        case .other: return [
            ".MMMMMM.",
            "MMMMMMMM",
            "MMMMMMMM",
            "MMMMMMMM",
            ".MMMMMM.",
            "..MMMM..",
            "...MM...",
            "........",
        ]
        }
    }
}

struct PixelIconView: View {
    var kind: EventKind
    var color: Color

    var body: some View {
        PixelSprite(
            layers: [PixelLayer(rows: PixelIcon.rows(kind))],
            palette: ["M": color],
            columns: 8, rowsCount: 8, scale: 2
        )
    }
}

/// Dashed scope reticle around the knight; rotates slowly unless Reduce Motion.
struct Reticle: View {
    var color: Color
    var animate: Bool
    @State private var angle: Double = 0

    var body: some View {
        Canvas { ctx, size in
            let inset: CGFloat = 4
            let rect = CGRect(origin: .zero, size: size).insetBy(dx: inset, dy: inset)
            ctx.stroke(
                Path(ellipseIn: rect),
                with: .color(color.opacity(0.35)),
                style: StrokeStyle(lineWidth: 1, dash: [3, 5])
            )
            let c = CGPoint(x: size.width / 2, y: size.height / 2)
            let r = rect.width / 2
            for i in 0..<4 {
                let a = Double(i) * .pi / 2
                let p1 = CGPoint(x: c.x + CGFloat(cos(a)) * (r - 4), y: c.y + CGFloat(sin(a)) * (r - 4))
                let p2 = CGPoint(x: c.x + CGFloat(cos(a)) * (r + 4), y: c.y + CGFloat(sin(a)) * (r + 4))
                var p = Path()
                p.move(to: p1)
                p.addLine(to: p2)
                ctx.stroke(p, with: .color(color.opacity(0.7)), lineWidth: 2)
            }
        }
        .rotationEffect(.degrees(angle))
        .onAppear {
            guard animate else { return }
            withAnimation(.linear(duration: 48).repeatForever(autoreverses: false)) {
                angle = 360
            }
        }
        .accessibilityHidden(true)
    }
}

/// 5×7 bitmap digits for the severity tiles. Pixelify's "5" reads as "S" at tile size, so
/// numerals are drawn on the pixel grid directly (unambiguous, integer-scaled).
enum PixelDigits {
    static let glyphs: [Character: [String]] = [
        "0": [".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
        "1": ["..#..", ".##..", "..#..", "..#..", "..#..", "..#..", ".###."],
        "2": [".###.", "#...#", "....#", "...#.", "..#..", ".#...", "#####"],
        "3": ["#####", "...#.", "..#..", "...#.", "....#", "#...#", ".###."],
        "4": ["...#.", "..##.", ".#.#.", "#..#.", "#####", "...#.", "...#."],
        "5": ["#####", "#....", "####.", "....#", "....#", "#...#", ".###."],
        "6": ["..##.", ".#...", "#....", "####.", "#...#", "#...#", ".###."],
        "7": ["#####", "....#", "...#.", "..#..", ".#...", ".#...", ".#..."],
        "8": [".###.", "#...#", "#...#", ".###.", "#...#", "#...#", ".###."],
        "9": [".###.", "#...#", "#...#", ".####", "....#", "...#.", ".##.."],
        "+": [".....", "..#..", "..#..", "#####", "..#..", "..#..", "....."],
    ]

    static func text(for value: Int) -> String {
        value > 9999 ? "9999+" : String(max(0, value))
    }
}

struct PixelNumber: View {
    var value: Int
    var color: Color
    var scale: CGFloat = 3

    var body: some View {
        let chars = Array(PixelDigits.text(for: value))
        let layers = chars.enumerated().map { i, ch in
            PixelLayer(rows: PixelDigits.glyphs[ch] ?? [], dx: i * 6, dy: 0)
        }
        PixelSprite(
            layers: layers,
            palette: ["#": color],
            columns: max(1, chars.count * 6 - 1),
            rowsCount: 7,
            scale: scale
        )
        .accessibilityLabel("\(value)")
    }
}

/// Number that rolls vertically when it changes (opacity-only under Reduce Motion).
struct RollingPixelNumber: View {
    var value: Int
    var color: Color
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        ZStack(alignment: .leading) {
            PixelNumber(value: value, color: color)
                .id(value)
                .transition(reduceMotion ? .opacity : .asymmetric(
                    insertion: .move(edge: .bottom).combined(with: .opacity),
                    removal: .move(edge: .top).combined(with: .opacity)
                ))
        }
        .frame(height: 21, alignment: .leading)
        .clipped()
        .animation(reduceMotion ? nil : .easeOut(duration: 0.25), value: value)
    }
}
