import Foundation

/// DistributedNotificationCenter payload so a second `open -na` copy can forward
/// flags to the already-running ScopeBar and quit (one menu bar icon).
public enum LaunchFlagBridge {
    public static let notificationName = Notification.Name("com.beqaks.scope.guard.bar.launch-flags")
    public static let bundleIdentifier = "com.beqaks.scope.guard.bar"

    private static let registerKey = "registerLoginItem"
    private static let unregisterKey = "unregisterLoginItem"
    private static let quitKey = "quit"

    public static func userInfo(for flags: ScopeBarLaunchFlags) -> [String: Any] {
        [
            registerKey: flags.registerLoginItem,
            unregisterKey: flags.unregisterLoginItem,
            quitKey: flags.quit,
        ]
    }

    /// Compact `object` string — survives when distributed `userInfo` is dropped.
    public static func objectString(for flags: ScopeBarLaunchFlags) -> String {
        [
            "register=\(flags.registerLoginItem ? 1 : 0)",
            "unregister=\(flags.unregisterLoginItem ? 1 : 0)",
            "quit=\(flags.quit ? 1 : 0)",
        ].joined(separator: "&")
    }

    public static func flags(from userInfo: [AnyHashable: Any]?) -> ScopeBarLaunchFlags {
        guard let userInfo else { return ScopeBarLaunchFlags() }
        return ScopeBarLaunchFlags(
            registerLoginItem: bool(userInfo[registerKey]),
            unregisterLoginItem: bool(userInfo[unregisterKey]),
            quit: bool(userInfo[quitKey])
        )
    }

    public static func flags(fromObject object: String?) -> ScopeBarLaunchFlags {
        guard let object, !object.isEmpty else { return ScopeBarLaunchFlags() }
        var register = false
        var unregister = false
        var quit = false
        for part in object.split(separator: "&") {
            let kv = part.split(separator: "=", maxSplits: 1).map(String.init)
            guard kv.count == 2 else { continue }
            let on = kv[1] == "1" || kv[1].lowercased() == "true"
            switch kv[0] {
            case "register": register = on
            case "unregister": unregister = on
            case "quit": quit = on
            default: continue
            }
        }
        return ScopeBarLaunchFlags(
            registerLoginItem: register,
            unregisterLoginItem: unregister,
            quit: quit
        )
    }

    /// Prefer `userInfo` when it carries our keys; fall back to the `object` encoding.
    public static func flags(userInfo: [AnyHashable: Any]?, object: String?) -> ScopeBarLaunchFlags {
        if let userInfo,
           userInfo[registerKey] != nil
            || userInfo[unregisterKey] != nil
            || userInfo[quitKey] != nil
        {
            return flags(from: userInfo)
        }
        return flags(fromObject: object)
    }

    private static func bool(_ value: Any?) -> Bool {
        if let b = value as? Bool { return b }
        if let n = value as? NSNumber { return n.boolValue }
        return false
    }

    /// Posts flags for a running primary instance.
    public static func post(
        _ flags: ScopeBarLaunchFlags,
        center: DistributedNotificationCenter = .default()
    ) {
        center.postNotificationName(
            notificationName,
            object: objectString(for: flags),
            userInfo: userInfo(for: flags),
            deliverImmediately: true
        )
    }

    /// True when another process with our bundle id is already running.
    public static func isSecondaryInstance(
        runningBundleIdentifiers: [String],
        ownBundleIdentifier: String? = bundleIdentifier
    ) -> Bool {
        guard let own = ownBundleIdentifier, !own.isEmpty else { return false }
        let others = runningBundleIdentifiers.filter { $0 == own }
        // Current process is included in NSRunningApplication lists; secondary means >1.
        return others.count > 1
    }
}
