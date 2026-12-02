import Foundation

/// Argv / URL flags for the CLI → ScopeBar contract (DISTRIBUTION.md).
public struct ScopeBarLaunchFlags: Equatable, Sendable {
    public var registerLoginItem: Bool
    public var unregisterLoginItem: Bool
    public var quit: Bool

    public static let registerArg = "--register-login-item"
    public static let unregisterArg = "--unregister-login-item"
    public static let quitArg = "--quit"

    public static let urlScheme = "scopebar"
    public static let registerHost = "register-login-item"
    public static let unregisterHost = "unregister-login-item"

    public init(
        registerLoginItem: Bool = false,
        unregisterLoginItem: Bool = false,
        quit: Bool = false
    ) {
        self.registerLoginItem = registerLoginItem
        self.unregisterLoginItem = unregisterLoginItem
        self.quit = quit
    }

    public var isEmpty: Bool {
        !registerLoginItem && !unregisterLoginItem && !quit
    }

    /// Order-independent; unknown tokens ignored.
    public static func parse(arguments: [String]) -> ScopeBarLaunchFlags {
        var flags = ScopeBarLaunchFlags()
        for arg in arguments {
            switch arg {
            case registerArg:
                flags.registerLoginItem = true
            case unregisterArg:
                flags.unregisterLoginItem = true
            case quitArg:
                flags.quit = true
            default:
                continue
            }
        }
        return flags
    }

    /// `scopebar://register-login-item` / `scopebar://unregister-login-item`.
    public static func parse(url: URL) -> ScopeBarLaunchFlags? {
        guard url.scheme?.lowercased() == urlScheme else { return nil }
        let token = (url.host ?? "").lowercased()
        let pathToken = url.path
            .trimmingCharacters(in: CharacterSet(charactersIn: "/"))
            .lowercased()
        let key = token.isEmpty ? pathToken : token
        switch key {
        case registerHost:
            return ScopeBarLaunchFlags(registerLoginItem: true)
        case unregisterHost:
            return ScopeBarLaunchFlags(unregisterLoginItem: true)
        default:
            return nil
        }
    }

    public func merging(_ other: ScopeBarLaunchFlags) -> ScopeBarLaunchFlags {
        ScopeBarLaunchFlags(
            registerLoginItem: registerLoginItem || other.registerLoginItem,
            unregisterLoginItem: unregisterLoginItem || other.unregisterLoginItem,
            quit: quit || other.quit
        )
    }
}
