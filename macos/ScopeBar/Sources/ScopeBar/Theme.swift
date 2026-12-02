import AppKit
import CoreText
import SwiftUI
import ScopeBarCore

/// 8pt grid + restrained palette. Accent color only where it carries meaning.
enum Theme {
    static let grid: CGFloat = 8
    static let width: CGFloat = 360
    static let height: CGFloat = 560

    // Surfaces (dark)
    static let snapshotBackground = Color(red: 0.110, green: 0.110, blue: 0.122)
    static let card = Color.white.opacity(0.05)
    static let cardStroke = Color.white.opacity(0.08)
    static let hairline = Color.white.opacity(0.06)

    // Text
    static let textPrimary = Color.white.opacity(0.92)
    static let textSecondary = Color.white.opacity(0.62)
    static let textTertiary = Color.white.opacity(0.42)

    // Meaning
    static let ok = Color(red: 0.35, green: 0.78, blue: 0.47)
    static let warn = Color(red: 0.90, green: 0.68, blue: 0.20)
    static let danger = Color(red: 0.92, green: 0.33, blue: 0.29)
    static let neutral = Color(white: 0.55)
    static let primary = Color(red: 0.49, green: 0.42, blue: 0.94)

    static func severity(_ s: Severity) -> Color {
        switch s {
        case .harmless: return Color(white: 0.62)
        case .medium: return Color(red: 0.91, green: 0.70, blue: 0.20)
        case .high: return Color(red: 0.95, green: 0.50, blue: 0.18)
        case .severe: return Color(red: 0.93, green: 0.30, blue: 0.27)
        }
    }

    static func severityName(_ s: Severity) -> String {
        switch s {
        case .harmless: return "Harmless"
        case .medium: return "Medium"
        case .high: return "High"
        case .severe: return "Severe"
        }
    }
}

/// Pixelify Sans (OFL, bundled) for headline / numerals / section labels; SF Mono bold fallback.
enum PixelFont {
    private static var registered: Bool?

    /// Candidate font locations: app bundle Resources (build.sh) or the SwiftPM resource
    /// bundle next to the executable (`swift build`). Never uses `Bundle.module`, whose
    /// accessor traps when the bundle isn't where SwiftPM expects.
    static func fontURL() -> URL? {
        let fm = FileManager.default
        var candidates: [URL] = []
        if let res = Bundle.main.resourceURL {
            candidates.append(res.appendingPathComponent("Fonts/PixelifySans.ttf"))
        }
        let exeDir = URL(fileURLWithPath: CommandLine.arguments[0]).resolvingSymlinksInPath()
            .deletingLastPathComponent()
        for name in ["ScopeBar_ScopeBar.bundle"] {
            candidates.append(exeDir.appendingPathComponent("\(name)/Fonts/PixelifySans.ttf"))
            candidates.append(exeDir.appendingPathComponent("\(name)/Contents/Resources/Fonts/PixelifySans.ttf"))
        }
        return candidates.first { fm.fileExists(atPath: $0.path) }
    }

    @discardableResult
    static func register() -> Bool {
        if let registered { return registered }
        var ok = false
        if let url = fontURL() {
            var error: Unmanaged<CFError>?
            ok = CTFontManagerRegisterFontsForURL(url as CFURL, .process, &error)
            if !ok, NSFont(name: "PixelifySans-Regular", size: 12) != nil { ok = true }
        }
        registered = ok
        return ok
    }

    enum Weight { case regular, medium, semibold, bold }

    static func font(_ size: CGFloat, _ weight: Weight = .semibold) -> Font {
        let name: String
        switch weight {
        case .regular: name = "PixelifySans-Regular"
        case .medium: name = "PixelifySans-Regular_Medium"
        case .semibold: name = "PixelifySans-Regular_SemiBold"
        case .bold: name = "PixelifySans-Regular_Bold"
        }
        if register(), NSFont(name: name, size: size) != nil {
            return Font.custom(name, fixedSize: size)
        }
        return .system(size: size * 0.86, weight: .bold, design: .monospaced)
    }
}

/// Rectangle with stepped ("notched") pixel corners: two 1-step stairs per corner.
struct NotchedRect: Shape {
    var step: CGFloat = 3

    func path(in r: CGRect) -> Path {
        let s = step
        var p = Path()
        p.move(to: CGPoint(x: r.minX + 2 * s, y: r.minY))
        p.addLine(to: CGPoint(x: r.maxX - 2 * s, y: r.minY))
        p.addLine(to: CGPoint(x: r.maxX - 2 * s, y: r.minY + s))
        p.addLine(to: CGPoint(x: r.maxX - s, y: r.minY + s))
        p.addLine(to: CGPoint(x: r.maxX - s, y: r.minY + 2 * s))
        p.addLine(to: CGPoint(x: r.maxX, y: r.minY + 2 * s))
        p.addLine(to: CGPoint(x: r.maxX, y: r.maxY - 2 * s))
        p.addLine(to: CGPoint(x: r.maxX - s, y: r.maxY - 2 * s))
        p.addLine(to: CGPoint(x: r.maxX - s, y: r.maxY - s))
        p.addLine(to: CGPoint(x: r.maxX - 2 * s, y: r.maxY - s))
        p.addLine(to: CGPoint(x: r.maxX - 2 * s, y: r.maxY))
        p.addLine(to: CGPoint(x: r.minX + 2 * s, y: r.maxY))
        p.addLine(to: CGPoint(x: r.minX + 2 * s, y: r.maxY - s))
        p.addLine(to: CGPoint(x: r.minX + s, y: r.maxY - s))
        p.addLine(to: CGPoint(x: r.minX + s, y: r.maxY - 2 * s))
        p.addLine(to: CGPoint(x: r.minX, y: r.maxY - 2 * s))
        p.addLine(to: CGPoint(x: r.minX, y: r.minY + 2 * s))
        p.addLine(to: CGPoint(x: r.minX + s, y: r.minY + 2 * s))
        p.addLine(to: CGPoint(x: r.minX + s, y: r.minY + s))
        p.addLine(to: CGPoint(x: r.minX + 2 * s, y: r.minY + s))
        p.closeSubpath()
        return p
    }
}

/// Snapshot (ImageRenderer) mode: no AppKit-backed views (ScrollView, Menu, materials).
private struct SnapshotModeKey: EnvironmentKey {
    static let defaultValue = false
}

extension EnvironmentValues {
    var snapshotMode: Bool {
        get { self[SnapshotModeKey.self] }
        set { self[SnapshotModeKey.self] = newValue }
    }
}

/// Small uppercase pixel section label ("WATCH LOG").
struct SectionLabel: View {
    var text: String
    var body: some View {
        Text(text.uppercased())
            .font(PixelFont.font(11, .semibold))
            .tracking(0.6)
            .foregroundStyle(Theme.textTertiary)
    }
}

/// Native-feeling vibrancy behind the popover.
struct VibrancyBackground: NSViewRepresentable {
    func makeNSView(context: Context) -> NSVisualEffectView {
        let v = NSVisualEffectView()
        v.material = .hudWindow
        v.blendingMode = .behindWindow
        v.state = .active
        v.appearance = NSAppearance(named: .vibrantDark)
        return v
    }

    func updateNSView(_ nsView: NSVisualEffectView, context: Context) {}
}

/// Plain sentence with CLI commands set in monospace ("Run `scope init`").
enum CommandText {
    static let commands = ["scope init", "scope doctor", "scope watch", "/hooks"]

    static func make(_ sentence: String, size: CGFloat = 12) -> Text {
        var result = Text("")
        var rest = Substring(sentence)
        while !rest.isEmpty {
            let hit = commands.compactMap { cmd -> (Range<Substring.Index>, String)? in
                rest.range(of: cmd).map { ($0, cmd) }
            }.min { $0.0.lowerBound < $1.0.lowerBound }
            guard let (range, cmd) = hit else {
                result = result + Text(String(rest))
                break
            }
            result = result + Text(String(rest[..<range.lowerBound]))
                + Text(cmd).font(.system(size: size - 1, design: .monospaced)).foregroundColor(Theme.textPrimary)
            rest = rest[range.upperBound...]
        }
        return result
    }
}
