import Foundation
import UserNotifications

/// High/severe notifications — rate-limited; respects pause + Focus.
///
/// Ad-hoc signed builds often can't register with `usernoted` ("Failed to find or validate
/// client") so `UNUserNotificationCenter` silently drops everything. In that case (auth error,
/// auth denied, or `add` error) we fall back to `osascript display notification`.
public final class AlertNotifier: NSObject, UNUserNotificationCenterDelegate, @unchecked Sendable {
    public typealias FallbackPoster = @Sendable ([String]) -> Void

    private let lock = NSLock()
    private var paused = false
    private var useFallback: Bool
    private var lastPosted: [String: Date] = [:]
    private let minInterval: TimeInterval = 120
    private let fallbackPoster: FallbackPoster

    /// - Parameters:
    ///   - forceFallback: skip `UNUserNotificationCenter` entirely (tests / known-bad signing).
    ///   - fallbackPoster: receives `osascript` arguments; default runs `/usr/bin/osascript`.
    public init(forceFallback: Bool = false, fallbackPoster: FallbackPoster? = nil) {
        self.useFallback = forceFallback
        self.fallbackPoster = fallbackPoster ?? AlertNotifier.runOsascript
        super.init()
    }

    public func configure() {
        guard !isFallback else { return }
        let center = UNUserNotificationCenter.current()
        center.delegate = self
        center.requestAuthorization(options: [.alert, .sound]) { [weak self] granted, error in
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

    private func setFallback(_ value: Bool) {
        lock.lock(); defer { lock.unlock() }
        useFallback = value
    }

    /// Title/body for an event, or nil when it is not notification-worthy (not high/severe).
    public static func message(for event: ActivityEvent) -> (title: String, body: String)? {
        guard event.severity == .high || event.severity == .severe else { return nil }
        let adapter = event.adapter ?? "unknown"
        let rule = event.ruleId ?? event.type ?? "event"
        let title = event.severity == .severe ? "Scope Guard — severe" : "Scope Guard — high"
        let body = "\(adapter): \(rule) — \(event.reason ?? event.path ?? event.command ?? "")"
        return (title, body)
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

    public func consider(_ event: ActivityEvent) {
        guard !isPaused else { return }
        guard let message = Self.message(for: event) else { return }
        let adapter = event.adapter ?? "unknown"
        let key = "\(adapter):\(event.severity.rawValue)"
        let now = Date()
        lock.lock()
        if let last = lastPosted[key], now.timeIntervalSince(last) < minInterval {
            lock.unlock()
            return
        }
        lastPosted[key] = now
        lock.unlock()

        let severe = event.severity == .severe
        if isFallback {
            postFallback(message, severe: severe)
            return
        }
        let content = UNMutableNotificationContent()
        content.title = message.title
        content.body = message.body
        content.sound = severe ? .default : nil
        let req = UNNotificationRequest(identifier: UUID().uuidString, content: content, trigger: nil)
        UNUserNotificationCenter.current().add(req) { [weak self] error in
            guard error != nil, let self else { return }
            self.setFallback(true)
            // Pause may have been toggled while the add was in flight.
            if !self.isPaused {
                self.postFallback(message, severe: severe)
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
        completionHandler([.banner, .sound])
    }
}
