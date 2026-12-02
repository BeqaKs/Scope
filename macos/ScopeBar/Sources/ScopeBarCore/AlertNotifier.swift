import Foundation
import UserNotifications

/// High/severe notifications — rate-limited; respects pause + Focus.
public final class AlertNotifier: NSObject, UNUserNotificationCenterDelegate, @unchecked Sendable {
    private var paused = false
    private var lastPosted: [String: Date] = [:]
    private let minInterval: TimeInterval = 120

    public override init() {
        super.init()
    }

    public func configure() {
        let center = UNUserNotificationCenter.current()
        center.delegate = self
        center.requestAuthorization(options: [.alert, .sound]) { _, _ in }
    }

    public func setPaused(_ value: Bool) {
        paused = value
    }

    public var isPaused: Bool { paused }

    public func consider(_ event: ActivityEvent) {
        guard !paused else { return }
        guard event.severity == .high || event.severity == .severe else { return }
        let adapter = event.adapter ?? "unknown"
        let key = "\(adapter):\(event.severity.rawValue)"
        let now = Date()
        if let last = lastPosted[key], now.timeIntervalSince(last) < minInterval {
            return
        }
        lastPosted[key] = now
        let content = UNMutableNotificationContent()
        content.title = event.severity == .severe ? "Scope Guard — severe" : "Scope Guard — high"
        let rule = event.ruleId ?? event.type ?? "event"
        content.body = "\(adapter): \(rule) — \(event.reason ?? event.path ?? event.command ?? "")"
        content.sound = event.severity == .severe ? .default : nil
        let req = UNNotificationRequest(
            identifier: UUID().uuidString,
            content: content,
            trigger: nil
        )
        UNUserNotificationCenter.current().add(req, withCompletionHandler: nil)
    }
}
