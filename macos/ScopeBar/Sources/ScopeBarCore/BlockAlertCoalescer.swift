import Foundation

/// Coalesce high/severe block alerts into one persistent notification (D088).
/// Mirrors ``scope.activity.block_notify`` — keep constants and rules in sync.
public enum BlockAlertCoalescer {
    public static let stableNotificationId = "com.beqaks.scope.guard.blocked"
    public static let dedupeWindow: TimeInterval = 3
    /// osascript cannot replace banners; throttle identical fallback posts.
    public static let fallbackRepostInterval: TimeInterval = 30
    public static let detailMax = 80

    public struct Fingerprint: Hashable, Sendable {
        public var adapter: String
        public var ruleId: String
        public var detail: String

        public init(adapter: String, ruleId: String, detail: String) {
            self.adapter = adapter
            self.ruleId = ruleId
            self.detail = detail
        }
    }

    public struct State: Equatable, Sendable {
        public var count: Int = 0
        public var latestAdapter: String = ""
        public var latestDetail: String = ""
        public var latestRuleId: String = ""
        public var latestSeverity: Severity = .high
        public var lastFingerprint: Fingerprint?
        public var lastFingerprintAt: Date?
        public var lastFallbackAt: Date?
        public var lastFallbackKind: String?

        public init() {}

        public var hasUnacknowledged: Bool { count > 0 }
    }

    public enum Kind: Equatable, Sendable {
        case ignore
        case deduped
        case post
    }

    public struct Decision: Equatable, Sendable {
        public var kind: Kind
        public var state: State
        public var title: String
        public var body: String
        public var sound: Bool
        /// True when osascript fallback should show a banner (UN always replaces).
        public var fallbackBanner: Bool

        public init(
            kind: Kind,
            state: State,
            title: String = "",
            body: String = "",
            sound: Bool = false,
            fallbackBanner: Bool = false
        ) {
            self.kind = kind
            self.state = state
            self.title = title
            self.body = body
            self.sound = sound
            self.fallbackBanner = fallbackBanner
        }
    }

    public static func truncateDetail(_ text: String, limit: Int = detailMax) -> String {
        let collapsed = text.split { $0.isWhitespace }.joined(separator: " ")
        guard collapsed.count > limit else { return collapsed }
        if limit <= 3 { return String(collapsed.prefix(limit)) }
        return String(collapsed.prefix(limit - 3)) + "..."
    }

    public static func fingerprint(for event: ActivityEvent) -> Fingerprint {
        let adapter = (event.adapter ?? "unknown").trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let adapterKey = adapter.isEmpty ? "unknown" : adapter
        let rule = (event.ruleId ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let raw = (event.command ?? event.path ?? event.reason ?? rule)
            .trimmingCharacters(in: .whitespacesAndNewlines)
        let detail = truncateDetail(raw.isEmpty ? "blocked action" : raw)
        return Fingerprint(adapter: adapterKey, ruleId: rule, detail: detail)
    }

    public static func formatMessage(state: State) -> (title: String, body: String) {
        let noun = state.count == 1 ? "action" : "actions"
        let agent = EventHumanizer.agentName(state.latestAdapter)
        let title = state.latestSeverity == .severe ? "Scope Guard — severe" : "Scope Guard"
        let body = "Scope blocked \(state.count) \(noun); latest: \(state.latestDetail) (\(agent))"
        return (title, body)
    }

    public static func acknowledge(_ state: inout State) {
        state = State()
    }

    /// Advance coalescing state for one activity event.
    public static func consider(
        _ event: ActivityEvent,
        state: inout State,
        now: Date = Date(),
        paused: Bool = false,
        dedupeWindow: TimeInterval = dedupeWindow,
        fallbackRepost: TimeInterval = fallbackRepostInterval
    ) -> Decision {
        if paused {
            return Decision(kind: .ignore, state: state)
        }
        guard event.severity == .high || event.severity == .severe else {
            return Decision(kind: .ignore, state: state)
        }

        let fp = fingerprint(for: event)
        if let last = state.lastFingerprint,
           last == fp,
           let at = state.lastFingerprintAt,
           now.timeIntervalSince(at) < dedupeWindow
        {
            state.lastFingerprintAt = now
            return Decision(kind: .deduped, state: state)
        }

        state.count += 1
        state.latestAdapter = fp.adapter
        state.latestDetail = fp.detail
        state.latestRuleId = fp.ruleId
        state.latestSeverity = event.severity
        state.lastFingerprint = fp
        state.lastFingerprintAt = now

        let message = formatMessage(state: state)
        let kindKey = "\(fp.adapter):\(fp.ruleId)"
        let fallback = shouldFallbackBanner(
            state: state,
            kindKey: kindKey,
            now: now,
            repostAfter: fallbackRepost
        )
        if fallback {
            state.lastFallbackAt = now
            state.lastFallbackKind = kindKey
        }
        return Decision(
            kind: .post,
            state: state,
            title: message.title,
            body: message.body,
            sound: event.severity == .severe,
            fallbackBanner: fallback
        )
    }

    private static func shouldFallbackBanner(
        state: State,
        kindKey: String,
        now: Date,
        repostAfter: TimeInterval
    ) -> Bool {
        guard let last = state.lastFallbackAt else { return true }
        if state.lastFallbackKind != kindKey { return true }
        return now.timeIntervalSince(last) >= repostAfter
    }
}
