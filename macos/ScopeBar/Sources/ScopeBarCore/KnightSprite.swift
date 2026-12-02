import Foundation

#if canImport(AppKit)
import AppKit
#endif

/// Sprite frames for the menu-bar knight.
/// 6c: drop PNG sheets under `assets/knight/` and load via ``loadPNGSheet``.
/// Until then, procedural SF Symbol / vector placeholders are used.
public enum KnightSprite {
    public struct FrameSet: Sendable {
        public var idle: [String]
        public var allow: [String]
        public var block: [String]
        public var severe: [String]
        public var inactive: [String]
        public var unknown: [String]

        public init(
            idle: [String] = ["shield.lefthalf.filled", "shield", "shield.lefthalf.filled", "shield"],
            allow: [String] = ["shield", "checkmark.shield", "shield"],
            block: [String] = ["shield", "shield.righthalf.filled", "lock.shield", "shield.righthalf.filled"],
            severe: [String] = ["exclamationmark.shield.fill", "shield.fill", "exclamationmark.shield.fill", "shield.fill"],
            inactive: [String] = ["shield.slash"],
            unknown: [String] = ["questionmark.circle"]
        ) {
            self.idle = idle
            self.allow = allow
            self.block = block
            self.severe = severe
            self.inactive = inactive
            self.unknown = unknown
        }
    }

    public static let placeholder = FrameSet()

    public static func symbolName(for presentation: KnightPresentation, frames: FrameSet = .init()) -> String {
        let list: [String]
        switch presentation.mood {
        case .idle: list = frames.idle
        case .allow: list = frames.allow
        case .block: list = frames.block
        case .severityFlash: list = frames.severe
        case .inactive: list = frames.inactive
        case .unknown: list = frames.unknown
        }
        guard !list.isEmpty else { return "shield" }
        return list[presentation.frameIndex % list.count]
    }

    /// Future 6c entry point — loads a PNG sprite sheet directory if present.
    public static func loadPNGSheet(directory: URL) -> FrameSet? {
        let manifest = directory.appendingPathComponent("frames.json")
        guard FileManager.default.fileExists(atPath: manifest.path),
              let data = try? Data(contentsOf: manifest),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
        else {
            return nil
        }
        func names(_ key: String) -> [String] {
            (obj[key] as? [String]) ?? []
        }
        let loaded = FrameSet(
            idle: names("idle"),
            allow: names("allow"),
            block: names("block"),
            severe: names("severe"),
            inactive: names("inactive").isEmpty ? ["shield.slash"] : names("inactive"),
            unknown: names("unknown").isEmpty ? ["questionmark.circle"] : names("unknown")
        )
        if loaded.idle.isEmpty { return nil }
        return loaded
    }
}
