import Foundation

/// Pure layout model for the collapsible agents summary bar (unit-tested).
public struct AgentsBarSummary: Equatable, Sendable {
    /// Max problem agent pills shown inline on the collapsed row.
    public static let maxInlineProblems = 2

    public var rows: [AgentStatus]
    public var problemAgents: [AgentStatus]
    public var protectedCount: Int
    public var totalCount: Int

    public var allProtected: Bool { problemAgents.isEmpty && totalCount > 0 }
    public var inlineProblems: [AgentStatus] {
        Array(problemAgents.prefix(Self.maxInlineProblems))
    }
    public var moreProblemCount: Int {
        max(0, problemAgents.count - Self.maxInlineProblems)
    }

    /// Expanded grid order: exposed/warning agents first, then healthy (stable within each group).
    public var expandedRows: [AgentStatus] {
        let healthy = rows.filter { $0.status == "ok" }
        return problemAgents + healthy
    }

    public init(rows: [AgentStatus]) {
        self.rows = rows
        self.problemAgents = rows.filter { $0.status != "ok" }
        self.protectedCount = rows.filter { $0.status == "ok" }.count
        self.totalCount = rows.count
    }

    public static func from(doctor: DoctorSnapshot) -> AgentsBarSummary {
        AgentsBarSummary(rows: HeroStatus.agentRows(from: doctor))
    }

    /// Collapsed caption when every agent is protected.
    public var healthyCaption: String {
        "Agents · \(protectedCount)/\(totalCount) protected"
    }

    /// Trailing protected remainder when some agents are exposed (e.g. `+8 protected`).
    public var protectedRemainderCaption: String? {
        guard !allProtected, protectedCount > 0 else { return nil }
        return "+\(protectedCount) protected"
    }

    /// Compact ratio used as a fallback when there are no problem pills to show.
    public var ratioCaption: String {
        "\(protectedCount)/\(totalCount)"
    }
}
