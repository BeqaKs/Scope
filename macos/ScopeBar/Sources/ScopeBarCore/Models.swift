import Foundation

public enum Severity: String, Codable, CaseIterable, Sendable, Comparable {
    case harmless
    case medium
    case high
    case severe

    private var rank: Int {
        switch self {
        case .harmless: return 0
        case .medium: return 1
        case .high: return 2
        case .severe: return 3
        }
    }

    public static func < (lhs: Severity, rhs: Severity) -> Bool {
        lhs.rank < rhs.rank
    }

    public static func parse(_ raw: String?) -> Severity? {
        guard let raw else { return nil }
        return Severity(rawValue: raw.lowercased())
    }
}

public struct ActivityEvent: Equatable, Sendable {
    public var ts: String?
    public var type: String?
    public var adapter: String?
    public var severity: Severity
    public var severityReason: String?
    public var ruleId: String?
    public var reason: String?
    public var path: String?
    public var command: String?
    public var permission: String?
    public var blocked: Bool
    /// Agent tool name when the adapter logs one (`Read`, `Write`, `Bash`, `apply_patch`…).
    public var toolName: String?

    public init(
        ts: String? = nil,
        type: String? = nil,
        adapter: String? = nil,
        severity: Severity = .harmless,
        severityReason: String? = nil,
        ruleId: String? = nil,
        reason: String? = nil,
        path: String? = nil,
        command: String? = nil,
        permission: String? = nil,
        blocked: Bool = false,
        toolName: String? = nil
    ) {
        self.ts = ts
        self.type = type
        self.adapter = adapter
        self.severity = severity
        self.severityReason = severityReason
        self.ruleId = ruleId
        self.reason = reason
        self.path = path
        self.command = command
        self.permission = permission
        self.blocked = blocked
        self.toolName = toolName
    }

    public static func == (lhs: ActivityEvent, rhs: ActivityEvent) -> Bool {
        lhs.ts == rhs.ts
            && lhs.type == rhs.type
            && lhs.adapter == rhs.adapter
            && lhs.severity == rhs.severity
            && lhs.ruleId == rhs.ruleId
            && lhs.reason == rhs.reason
            && lhs.path == rhs.path
            && lhs.command == rhs.command
            && lhs.permission == rhs.permission
            && lhs.blocked == rhs.blocked
            && lhs.toolName == rhs.toolName
    }
}

public struct AgentStatus: Equatable, Sendable {
    public var adapter: String
    public var status: String
    public var detail: String

    public init(adapter: String, status: String, detail: String = "") {
        self.adapter = adapter
        self.status = status
        self.detail = detail
    }

    public var isInactive: Bool {
        status == "inactive" || status == "failed" || status == "missing"
    }
}

/// Critical install-health check from `scope status/doctor --json` (`install_issues`).
public struct InstallIssue: Equatable, Sendable {
    public var name: String
    public var label: String
    public var detail: String

    public init(name: String, label: String = "", detail: String = "") {
        self.name = name
        self.label = label
        self.detail = detail
    }
}

public struct DoctorSnapshot: Equatable, Sendable {
    public var ok: Bool
    public var anyInactive: Bool
    public var agents: [AgentStatus]
    public var checks: [[String: String]]
    /// True when critical install-health checks fail (`tamper_integrity`, `launcher_not_noop`, …).
    /// Optional for older CLIs that omit the key — defaults to false.
    public var installUnhealthy: Bool
    /// Concise install-health failures when `installUnhealthy` is true (optional / empty on older CLIs).
    public var installIssues: [InstallIssue]
    /// True when the doctor result could not be obtained/parsed (CLI missing, too old, timeout).
    /// This is *not* the same as inactive protection.
    public var unknown: Bool
    public var hint: String?

    public static let cliTooOldHint = "Scope CLI too old or doctor --json unavailable"

    public init(
        ok: Bool = true,
        anyInactive: Bool = false,
        agents: [AgentStatus] = [],
        checks: [[String: String]] = [],
        installUnhealthy: Bool = false,
        installIssues: [InstallIssue] = [],
        unknown: Bool = false,
        hint: String? = nil
    ) {
        self.ok = ok
        self.anyInactive = anyInactive
        self.agents = agents
        self.checks = checks
        self.installUnhealthy = installUnhealthy
        self.installIssues = installIssues
        self.unknown = unknown
        self.hint = hint
    }

    public static func unknownState(hint: String = DoctorSnapshot.cliTooOldHint) -> DoctorSnapshot {
        DoctorSnapshot(ok: false, anyInactive: false, unknown: true, hint: hint)
    }

    /// One-line fix for install-health failures (matches CLI `render_status` speech).
    public var installIssueFix: String? {
        guard installUnhealthy else { return nil }
        let name = installIssues.first?.name.trimmingCharacters(in: .whitespacesAndNewlines)
        if let name, !name.isEmpty {
            return "Install unhealthy (\(name)). Run scope doctor"
        }
        return "Install unhealthy. Run scope doctor"
    }
}

public struct SeverityCounts: Equatable, Sendable {
    public var harmless: Int = 0
    public var medium: Int = 0
    public var high: Int = 0
    public var severe: Int = 0

    public init() {}

    public mutating func add(_ severity: Severity) {
        switch severity {
        case .harmless: harmless += 1
        case .medium: medium += 1
        case .high: high += 1
        case .severe: severe += 1
        }
    }
}
