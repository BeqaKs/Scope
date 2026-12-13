import Foundation
import UserNotifications

/// High/severe block alerts — coalesced into one replaceable notification (D088).
///
/// Ad-hoc signed builds often can't register with `usernoted` ("Failed to find or validate
/// client") so `UNUserNotificationCenter` silently drops everything. In that case (auth error,
/// auth denied, or `add` error) we fall back to `osascript display notification` (throttled;
/// badge / popover carry persistence when banners cannot be updated).
public final class AlertNotifier: NSObject, UNUserNotificationCenterDelegate, @unchecked Sendable {
    public typealias FallbackPoster = @Sendable ([String]) -> Void
    public typealias StateHandler = @Sendable (BlockAlertCoalescer.State) -> Void

    private let lock = NSLock()
    private var paused = false
    private var useFallback: Bool
    private var coalesce = BlockAlertCoalescer.State()
    private let fallbackPoster: FallbackPoster
    private var onStateChange: StateHandler?

    /// - Parameters:
    ///   - forceFallback: skip `UNUserNotificationCenter` entirely (tests / known-bad signing).
    ///   - fallbackPoster: receives `osascript` arguments; default runs `/usr/bin/osascript`.
    public init(forceFallback: Bool = false, fallbackPoster: FallbackPoster? = nil) {
        self.useFallback = forceFallback
        self.fallbackPoster = fallbackPoster ?? AlertNotifier.runOsascript
        super.init()
    }

    public func setStateHandler(_ handler: StateHandler?) {
        lock.lock(); defer { lock.unlock() }
        onStateChange = handler
    }

    public func configure() {
        guard !isFallback else { return }
        let center = UNUserNotificationCenter.current()
        center.delegate = self
        // `.badge` keeps a signal when banners auto-dismiss (menu bar also shows a count).
        center.requestAuthorization(options: [.alert, .sound, .badge]) { [weak self] granted, error in
            if error != nil || !granted {
                self?.setFallback(true)
            }
        }
    }

    public func setPaused(_ value: Bool) {
        lock.lock(); defer { lock.unlock() }
        paused = value
    }

    public var isPaused: Bool {
        lock.lock(); defer { lock.unlock() }
        return paused
    }

    public var isFallback: Bool {
        lock.lock(); defer { lock.unlock() }
        return useFallback
    }

    public var coalesceState: BlockAlertCoalescer.State {
        lock.lock(); defer { lock.unlock() }
        return coalesce
    }

    private func setFallback(_ value: Bool) {
        lock.lock(); defer { lock.unlock() }
        useFallback = value
    }

    /// Title/body for a single event (tests / diagnostics). Prefer coalesced copy in production.
    public static func message(for event: ActivityEvent) -> (title: String, body: String)? {
        guard event.severity == .high || event.severity == .severe else { return nil }
        var state = BlockAlertCoalescer.State()
        let decision = BlockAlertCoalescer.consider(event, state: &state)
        guard decision.kind == .post else { return nil }
        return (decision.title, decision.body)
    }

    /// `osascript` argv; text is passed as script arguments (never interpolated into source).
    public static func fallbackArguments(title: String, body: String, sound: Bool) -> [String] {
        let display = sound
            ? "display notification (item 1 of argv) with title (item 2 of argv) sound name \"Funk\""
            : "display notification (item 1 of argv) with title (item 2 of argv)"
        return ["-e", "on run argv", "-e", display, "-e", "end run", body, title]
    }

    private static let runOsascript: FallbackPoster = { args in
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/osascript")
        process.arguments = args
        process.standardOutput = FileHandle.nullDevice
        process.standardError = FileHandle.nullDevice
        try? process.run()
    }

    public func consider(_ event: ActivityEvent, now: Date = Date()) {
        lock.lock()
        let pausedNow = paused
        var state = coalesce
        let decision = BlockAlertCoalescer.consider(
            event,
            state: &state,
            now: now,
            paused: pausedNow
        )
        coalesce = decision.state
        let fallbackMode = useFallback
        let handler = onStateChange
        lock.unlock()

        handler?(decision.state)

        guard decision.kind == .post else { return }

        if fallbackMode {
            if decision.fallbackBanner {
                postFallback((decision.title, decision.body), severe: decision.sound)
            }
            return
        }
        postUserNotification(
            title: decision.title,
            body: decision.body,
            sound: decision.sound,
            count: decision.state.count
        )
    }

    /// Clear the coalesced alert (popover open / notification click).
    public func acknowledge() {
        lock.lock()
        BlockAlertCoalescer.acknowledge(&coalesce)
        let handler = onStateChange
        let state = coalesce
        let fallbackMode = useFallback
        lock.unlock()
        handler?(state)
        if !fallbackMode {
            let center = UNUserNotificationCenter.current()
            center.removeDeliveredNotifications(withIdentifiers: [BlockAlertCoalescer.stableNotificationId])
            center.removePendingNotificationRequests(withIdentifiers: [BlockAlertCoalescer.stableNotificationId])
            if #available(macOS 13.0, *) {
                center.setBadgeCount(0)
            }
        }
    }

    private func postUserNotification(title: String, body: String, sound: Bool, count: Int) {
        let content = UNMutableNotificationContent()
        content.title = title
        content.body = body
        content.sound = sound ? .default : nil
        content.badge = NSNumber(value: count)
        let req = UNNotificationRequest(
            identifier: BlockAlertCoalescer.stableNotificationId,
            content: content,
            trigger: nil
        )
        UNUserNotificationCenter.current().add(req) { [weak self] error in
            guard error != nil, let self else { return }
            self.setFallback(true)
            if !self.isPaused {
                self.postFallback((title, body), severe: sound)
            }
        }
    }

    private func postFallback(_ message: (title: String, body: String), severe: Bool) {
        fallbackPoster(Self.fallbackArguments(title: message.title, body: message.body, sound: severe))
    }

    // Menu-bar (accessory) apps count as foreground: still show banners.
    public func userNotificationCenter(
        _ center: UNUserNotificationCenter,
        willPresent notification: UNNotification,
        withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void
    ) {
        if #available(macOS 14.0, *) {
            completionHandler([.banner, .list, .sound, .badge])
        } else {
            completionHandler([.banner, .sound, .badge])
        }
    }

    public func userNotificationCenter(
        _ center: UNUserNotificationCenter,
        didReceive response: UNNotificationResponse,
        withCompletionHandler completionHandler: @escaping () -> Void
    ) {
        acknowledge()
        completionHandler()
    }
}
