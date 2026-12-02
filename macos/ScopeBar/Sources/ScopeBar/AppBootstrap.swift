import AppKit
import Foundation
import ScopeBarCore

/// Early launch coordination: single-instance forward, login-item flags, URL scheme.
@MainActor
final class AppBootstrap {
    static let shared = AppBootstrap()

    private(set) var didHandleSecondary = false
    private var observing = false
    weak var model: AppModel?

    private init() {}

    /// Call from `applicationWillFinishLaunching`. Returns `false` when this process should exit.
    @discardableResult
    func handleLaunch(arguments: [String] = CommandLine.arguments) -> Bool {
        let flags = ScopeBarLaunchFlags.parse(arguments: arguments)

        if isSecondaryRunningInstance() {
            didHandleSecondary = true
            if !flags.isEmpty {
                LaunchFlagBridge.post(flags)
            }
            return false
        }

        startObservingForwardedFlags()
        return apply(flags)
    }

    func handleOpenURLs(_ urls: [URL]) {
        guard !didHandleSecondary else { return }
        var merged = ScopeBarLaunchFlags()
        for url in urls {
            if let parsed = ScopeBarLaunchFlags.parse(url: url) {
                merged = merged.merging(parsed)
            }
        }
        guard !merged.isEmpty else { return }
        if isSecondaryRunningInstance() {
            LaunchFlagBridge.post(merged)
            NSApp.terminate(nil)
            return
        }
        if !apply(merged) {
            NSApp.terminate(nil)
        }
    }

    /// Applies flags via the injectable login-item service. Returns whether to keep running.
    @discardableResult
    func apply(_ flags: ScopeBarLaunchFlags) -> Bool {
        guard !flags.isEmpty else {
            model?.refreshInstallMetadata()
            return true
        }
        let keepRunning = LaunchFlagApplicator.apply(flags, loginItems: loginItems)
        model?.syncLaunchAtLoginFromService()
        model?.refreshInstallMetadata()
        return keepRunning
    }

    private var loginItems: LoginItemServing {
        LaunchAtLogin.service
    }

    private func startObservingForwardedFlags() {
        guard !observing else { return }
        observing = true
        DistributedNotificationCenter.default().addObserver(
            forName: LaunchFlagBridge.notificationName,
            object: nil,
            queue: .main
        ) { [weak self] note in
            let flags = LaunchFlagBridge.flags(
                userInfo: note.userInfo,
                object: note.object as? String
            )
            Task { @MainActor in
                guard let self else { return }
                if !self.apply(flags) {
                    NSApp.terminate(nil)
                }
            }
        }
    }

    private func isSecondaryRunningInstance() -> Bool {
        let own = Bundle.main.bundleIdentifier ?? LaunchFlagBridge.bundleIdentifier
        let ids = NSRunningApplication.runningApplications(withBundleIdentifier: own)
            .map { $0.bundleIdentifier ?? own }
        return LaunchFlagBridge.isSecondaryInstance(
            runningBundleIdentifiers: ids,
            ownBundleIdentifier: own
        )
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    func applicationWillFinishLaunching(_ notification: Notification) {
        if CommandLine.arguments.contains("--render-previews") {
            return
        }
        let keep = AppBootstrap.shared.handleLaunch()
        if !keep {
            // Exit before MenuBarExtra can draw a second icon.
            exit(0)
        }
    }

    func application(_ application: NSApplication, open urls: [URL]) {
        AppBootstrap.shared.handleOpenURLs(urls)
    }
}
