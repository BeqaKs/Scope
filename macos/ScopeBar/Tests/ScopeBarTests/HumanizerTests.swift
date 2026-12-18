import XCTest
@testable import ScopeBarCore

final class HumanizerTests: XCTestCase {
    private func ev(_ rule: String?, perm: String = "deny", path: String? = nil, command: String? = nil,
                    tool: String? = nil, type: String = "policy_decision", adapter: String = "codex",
                    ts: String? = nil, severity: Severity = .medium) -> ActivityEvent
    {
        ActivityEvent(ts: ts, type: type, adapter: adapter, severity: severity, ruleId: rule,
                      path: path, command: command, permission: perm, blocked: perm == "deny", toolName: tool)
    }

    func testRealRuleTitles() {
        XCTAssertEqual(EventHumanizer.title(for: ev("fs.write_outside_workspace", tool: "Write")), "Blocked write outside workspace")
        XCTAssertEqual(EventHumanizer.title(for: ev("fs.protected", path: "/Users/b/.aws/credentials", tool: "Read")), "Blocked read of protected file")
        XCTAssertEqual(EventHumanizer.title(for: ev("fs.protected", path: "/Users/b/.ssh/id_rsa", tool: "Read")), "Blocked read of SSH key")
        XCTAssertEqual(EventHumanizer.title(for: ev("fs.protected", path: "/Users/b/.ssh/id_ed25519.pub")), "Blocked read of SSH key")
        XCTAssertEqual(EventHumanizer.title(for: ev("fs.protected", path: "/Users/b/.ssh/config")), "Blocked read of protected file")
        XCTAssertEqual(EventHumanizer.title(for: ev("shell.sensitive_path", command: "/bin/cat ~/.ssh/id_rsa")), "Blocked shell read of credentials")
        XCTAssertEqual(EventHumanizer.title(for: ev("workspace.unsafe", command: "echo hi")), "Blocked: no safe workspace")
        XCTAssertEqual(EventHumanizer.title(for: ev("shell.destructive", command: "rm -rf /")), "Blocked destructive command")
        XCTAssertEqual(EventHumanizer.title(for: ev("shell.require_scope_run")), "Blocked: shell must run via scope run")
        XCTAssertEqual(EventHumanizer.title(for: ev("net.default_deny")), "Blocked network access")
    }

    func testEveryKnownRuleHasCopy() {
        // Every rule in the Swift severity table (ported from severity.py) must humanize
        // without falling back to "by rule <id>".
        for rule in SeverityClassifier.ruleBaseDeny.keys {
            let title = EventHumanizer.title(for: ev(rule))
            XCTAssertFalse(title.contains("by rule"), "\(rule) → \(title)")
        }
    }

    func testOutcomeVerbsAndFallbacks() {
        XCTAssertEqual(EventHumanizer.title(for: ev("fs.write_outside_workspace", perm: "allow")), "Allowed write outside workspace")
        XCTAssertEqual(EventHumanizer.title(for: ev("fs.write_outside_workspace", perm: "ask")), "Flagged write outside workspace")
        XCTAssertEqual(EventHumanizer.title(for: ev("default.allow", perm: "allow", command: "npm test")), "Allowed command")
        XCTAssertEqual(EventHumanizer.title(for: ev("default.allow", perm: "allow", path: "/x", tool: "Read")), "Allowed read")
        XCTAssertEqual(EventHumanizer.title(for: ev("brand.new_rule")), "Blocked by rule brand.new_rule")
        XCTAssertEqual(EventHumanizer.title(for: ev(nil, perm: "", type: "apply_profile")), "Scope profile applied")
    }

    func testKindFromToolRuleAndFields() {
        XCTAssertEqual(EventHumanizer.kind(of: ev("fs.protected", tool: "Read")), .read)
        XCTAssertEqual(EventHumanizer.kind(of: ev("default.allow", tool: "apply_patch")), .write)
        XCTAssertEqual(EventHumanizer.kind(of: ev("default.allow", tool: "Bash")), .shell)
        XCTAssertEqual(EventHumanizer.kind(of: ev("shell.sensitive_path")), .shell)
        XCTAssertEqual(EventHumanizer.kind(of: ev("fs.write_outside_workspace")), .write)
        XCTAssertEqual(EventHumanizer.kind(of: ev("workspace.unsafe", command: "echo hi")), .shell)
        XCTAssertEqual(EventHumanizer.kind(of: ev(nil, type: "apply_profile")), .other)
    }

    func testPathAbbreviationAndTruncation() {
        XCTAssertEqual(EventHumanizer.abbreviate(path: "/Users/testuser/.ssh/id_rsa", home: "/Users/testuser"), "~/.ssh/id_rsa")
        XCTAssertEqual(EventHumanizer.abbreviate(path: "/Users/testuser", home: "/Users/testuser"), "~")
        XCTAssertEqual(EventHumanizer.abbreviate(path: "/Users/testuser2/x", home: "/Users/testuser"), "/Users/testuser2/x")
        let long = "~/.cursor/projects/Users-beqa-DEV-LiqGuard/agent-transcripts/419cfdf4/419cfdf4.jsonl"
        let t = EventHumanizer.middleTruncate(long, max: 40)
        XCTAssertEqual(t.count, 40)
        XCTAssertTrue(t.hasPrefix("~/.cursor/"))
        XCTAssertTrue(t.hasSuffix("419cfdf4.jsonl"))
        XCTAssertTrue(t.contains("…"))
        XCTAssertEqual(EventHumanizer.middleTruncate("short", max: 40), "short")
    }

    func testRelativeTimeAndMicrosecondTimestamps() {
        let now = EventHumanizer.date(from: "2026-12-02T12:00:00.000000+00:00")!
        XCTAssertNotNil(EventHumanizer.date(from: "2026-12-02T10:22:26.473802+00:00"))
        XCTAssertNotNil(EventHumanizer.date(from: "2026-12-02T10:22:26Z"))
        XCTAssertNil(EventHumanizer.date(from: "garbage"))
        func rel(_ s: TimeInterval) -> String { EventHumanizer.relativeTime(from: now.addingTimeInterval(-s), now: now) }
        XCTAssertEqual(rel(10), "just now")
        XCTAssertEqual(rel(120), "2m ago")
        XCTAssertEqual(rel(3 * 3600 + 5), "3h ago")
        XCTAssertEqual(rel(2 * 86400), "2d ago")
        XCTAssertEqual(EventHumanizer.relativeTime(from: nil, now: now), "")
    }

    func testAgentNamesAndFixNotes() {
        XCTAssertEqual(EventHumanizer.agentName("claude"), "Claude Code")
        XCTAssertEqual(EventHumanizer.agentName("claude_code"), "Claude Code")
        XCTAssertEqual(EventHumanizer.agentName("copilot"), "GitHub Copilot")
        XCTAssertEqual(EventHumanizer.agentName("gemini_cli"), "Gemini CLI")
        XCTAssertEqual(EventHumanizer.agentName("antigravity"), "Antigravity CLI")
        XCTAssertEqual(EventHumanizer.agentName("agy"), "Antigravity CLI")
        XCTAssertEqual(EventHumanizer.agentName("devin"), "Devin Local")
        XCTAssertEqual(EventHumanizer.agentKey("claude"), "claude_code")
        XCTAssertEqual(EventHumanizer.agentKey("gemini"), "gemini_cli")
        XCTAssertEqual(EventHumanizer.agentKey("agy"), "antigravity")
        XCTAssertNil(EventHumanizer.fixNote(for: AgentStatus(adapter: "cursor", status: "ok")))
        XCTAssertEqual(EventHumanizer.fixNote(for: AgentStatus(adapter: "claude", status: "missing")),
                       "Claude Code has no hook. Run scope init")
        XCTAssertEqual(EventHumanizer.fixNote(for: AgentStatus(adapter: "claude", status: "failed",
                                                               detail: "PreToolUse Scope hook missing")),
                       "Claude Code has no hook. Run scope init")
        XCTAssertTrue(EventHumanizer.fixNote(for: AgentStatus(adapter: "codex", status: "inactive",
                                                              detail: "INACTIVE: untrusted"))!.contains("/hooks"))
    }

    func testAgentRowsFollowDoctorJSONNotHardcodedTrio() {
        let doctor = DoctorSnapshot(ok: true, agents: [
            AgentStatus(adapter: "cursor", status: "ok"),
            AgentStatus(adapter: "claude", status: "ok"),
            AgentStatus(adapter: "codex", status: "ok"),
            AgentStatus(adapter: "devin", status: "ok"),
            AgentStatus(adapter: "cline", status: "missing"),
            AgentStatus(adapter: "gemini_cli", status: "ok"),
            AgentStatus(adapter: "antigravity", status: "ok"),
            AgentStatus(adapter: "copilot", status: "ok"),
            AgentStatus(adapter: "kiro", status: "failed", detail: "hook missing"),
            // Duplicate canonical key (doctor "claude" + log-style "claude_code") collapses.
            AgentStatus(adapter: "claude_code", status: "ok"),
        ])
        let rows = HeroStatus.agentRows(from: doctor)
        XCTAssertEqual(rows.map(\.adapter), [
            "cursor", "claude", "codex", "devin", "cline", "gemini_cli", "antigravity",
            "copilot", "kiro",
        ])
        XCTAssertEqual(rows.count, 9)
    }

    func testHeroStatusStates() {
        let ok = DoctorSnapshot(ok: true, agents: [
            AgentStatus(adapter: "cursor", status: "ok"), AgentStatus(adapter: "claude", status: "ok"),
            AgentStatus(adapter: "codex", status: "ok"),
        ])
        let idle = KnightPresentation()
        XCTAssertEqual(HeroStatus.compute(presentation: idle, baseMood: .idle, doctor: ok, cliMissing: false),
                       .protected(ok: 3, total: 3))
        var bad = ok
        bad.agents[1].status = "missing"
        if case let .inactive(fix, okCount, total) = HeroStatus.compute(presentation: idle, baseMood: .inactive, doctor: bad, cliMissing: false) {
            XCTAssertEqual(fix, "Claude Code has no hook. Run scope init")
            XCTAssertEqual(okCount, 2)
            XCTAssertEqual(total, 3)
        } else {
            XCTFail("expected inactive")
        }
        XCTAssertEqual(HeroStatus.compute(presentation: idle, baseMood: .unknown, doctor: .unknownState(), cliMissing: false),
                       .unknown(hint: DoctorSnapshot.cliTooOldHint))
        let flash = KnightPresentation(mood: .severityFlash, flashSeverity: .severe)
        XCTAssertEqual(HeroStatus.compute(presentation: flash, baseMood: .inactive, doctor: bad, cliMissing: false),
                       .alert(severity: .severe))
        // Medium block doesn't take over the hero.
        let medium = KnightPresentation(mood: .block, flashSeverity: .medium)
        XCTAssertEqual(HeroStatus.compute(presentation: medium, baseMood: .idle, doctor: ok, cliMissing: false),
                       .protected(ok: 3, total: 3))
    }

    func testHeroStatusInstallUnhealthyTakesPriority() {
        let snap = DoctorSnapshot(
            ok: false,
            agents: [
                AgentStatus(adapter: "cursor", status: "ok"),
                AgentStatus(adapter: "claude", status: "missing"),
                AgentStatus(adapter: "codex", status: "ok"),
            ],
            installUnhealthy: true,
            installIssues: [InstallIssue(name: "custom_rules", label: "failed", detail: "rules.toml invalid")]
        )
        let idle = KnightPresentation()
        if case let .inactive(fix, okCount, total) = HeroStatus.compute(
            presentation: idle, baseMood: .inactive, doctor: snap, cliMissing: false
        ) {
            XCTAssertEqual(fix, "Install unhealthy (custom_rules). Run scope doctor")
            XCTAssertEqual(okCount, 2)
            XCTAssertEqual(total, 3)
        } else {
            XCTFail("expected inactive for install_unhealthy")
        }
    }

    func testAgentsBarSummaryCollapsedAndExpandedOrdering() {
        let rows = [
            AgentStatus(adapter: "cursor", status: "ok"),
            AgentStatus(adapter: "claude", status: "ok"),
            AgentStatus(adapter: "codex", status: "inactive", detail: "INACTIVE: untrusted"),
            AgentStatus(adapter: "devin", status: "ok"),
            AgentStatus(adapter: "cline", status: "failed", detail: "hook missing"),
            AgentStatus(adapter: "gemini_cli", status: "ok"),
            AgentStatus(adapter: "antigravity", status: "ok"),
            AgentStatus(adapter: "copilot", status: "ok"),
            AgentStatus(adapter: "kiro", status: "missing"),
        ]
        let summary = AgentsBarSummary(rows: rows)
        XCTAssertFalse(summary.allProtected)
        XCTAssertEqual(summary.protectedCount, 6)
        XCTAssertEqual(summary.totalCount, 9)
        XCTAssertEqual(summary.problemAgents.map(\.adapter), ["codex", "cline", "kiro"])
        XCTAssertEqual(summary.inlineProblems.map(\.adapter), ["codex", "cline"])
        XCTAssertEqual(summary.moreProblemCount, 1)
        XCTAssertEqual(summary.protectedRemainderCaption, "+6 protected")
        XCTAssertEqual(summary.expandedRows.map(\.adapter), [
            "codex", "cline", "kiro",
            "cursor", "claude", "devin", "gemini_cli", "antigravity", "copilot",
        ])

        let healthy = AgentsBarSummary(rows: rows.map { AgentStatus(adapter: $0.adapter, status: "ok") })
        XCTAssertTrue(healthy.allProtected)
        XCTAssertEqual(healthy.healthyCaption, "Agents · 9/9 protected")
        XCTAssertNil(healthy.protectedRemainderCaption)
        XCTAssertEqual(healthy.moreProblemCount, 0)
    }
}

final class EventCollapserTests: XCTestCase {
    private func e(_ rule: String, _ ts: String, cmd: String = "echo hi") -> ActivityEvent {
        ActivityEvent(ts: ts, type: "policy_decision", adapter: "cursor", severity: .medium,
                      ruleId: rule, command: cmd, permission: "deny", blocked: true)
    }

    func testConsecutiveDuplicatesCollapse() {
        let rows = EventCollapser.collapse([
            e("workspace.unsafe", "t5"), e("workspace.unsafe", "t4"), e("workspace.unsafe", "t3"),
            e("fs.protected", "t2"), e("workspace.unsafe", "t1"),
        ])
        XCTAssertEqual(rows.map(\.count), [3, 1, 1])
        XCTAssertEqual(rows[0].event.ts, "t5", "keeps the newest instance")
        XCTAssertEqual(rows.map { $0.event.ruleId }, ["workspace.unsafe", "fs.protected", "workspace.unsafe"])
    }

    func testDifferentTargetsDoNotCollapse() {
        let rows = EventCollapser.collapse([e("shell.destructive", "t2", cmd: "rm -rf a"), e("shell.destructive", "t1", cmd: "rm -rf b")])
        XCTAssertEqual(rows.count, 2)
    }

    func testIdsAreUniqueAndEmptyInput() {
        let rows = EventCollapser.collapse([e("a.b", "same"), e("c.d", "same"), e("a.b", "same")])
        XCTAssertEqual(Set(rows.map(\.id)).count, rows.count)
        XCTAssertTrue(EventCollapser.collapse([]).isEmpty)
    }
}
