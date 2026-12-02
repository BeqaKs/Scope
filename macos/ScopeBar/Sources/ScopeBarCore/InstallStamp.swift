import Foundation

/// `~/.scope/install.json` written by `scope init` (DISTRIBUTION.md).
public struct InstallStamp: Equatable, Sendable {
    public var version: String
    public var method: String
    public var cli: String
    public var app: String?
    public var updatedAt: String

    public init(
        version: String = "",
        method: String = "unknown",
        cli: String = "",
        app: String? = nil,
        updatedAt: String = ""
    ) {
        self.version = version
        self.method = method
        self.cli = cli
        self.app = app
        self.updatedAt = updatedAt
    }

    public static func parse(json data: Data) -> InstallStamp? {
        guard let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            return nil
        }
        let methodRaw = obj["method"] as? String ?? "unknown"
        let method: String
        switch methodRaw {
        case "brew", "pipx", "uv", "venv", "unknown":
            method = methodRaw
        default:
            method = "unknown"
        }
        let app = obj["app"] as? String
        return InstallStamp(
            version: obj["version"] as? String ?? "",
            method: method,
            cli: obj["cli"] as? String ?? "",
            app: (app?.isEmpty == false) ? app : nil,
            updatedAt: obj["updated_at"] as? String ?? ""
        )
    }

    public static func load(fromDirectory scopeHome: URL) -> InstallStamp? {
        let url = scopeHome.appendingPathComponent("install.json")
        guard let data = try? Data(contentsOf: url) else { return nil }
        return parse(json: data)
    }
}

/// App vs CLI version mismatch → subtle “update available” hint.
public enum VersionCompare {
    /// True when both sides are non-empty and differ (string equality, shared semver).
    public static func updateAvailable(appVersion: String?, cliVersion: String?) -> Bool {
        guard let app = appVersion?.trimmingCharacters(in: .whitespacesAndNewlines),
              let cli = cliVersion?.trimmingCharacters(in: .whitespacesAndNewlines),
              !app.isEmpty,
              !cli.isEmpty
        else {
            return false
        }
        return app != cli
    }

    public static var bundleShortVersion: String? {
        Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String
    }
}
