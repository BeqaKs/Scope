import Foundation

/// What an event touched — drives the watch-log icon.
public enum EventKind: String, Sendable, Equatable {
    case read, write, shell, other
}

/// Plain-English copy for activity events and agents. Pure + deterministic (unit-tested).
public enum EventHumanizer {
    /// Noun phrases keyed by the real Scope rule ids (src/scope/core/policy.py, adapters,
    /// activity/severity.py). The verb ("Blocked"/"Allowed"/"Flagged") comes from the outcome.
    /// A phrase starting with ":" reads as "Blocked: …".
    static let rulePhrases: [String: String] = [
        "fs.write_outside_workspace": "write outside workspace",
        "shell.write_outside_workspace": "shell write outside workspace",
        "fs.protected": "read of protected file",
        "fs.env_outside_workspace": "read of .env outside workspace",
        "fs.login_rc_readonly": "edit of shell startup file",
        "shell.sensitive_path": "shell read of credentials",
        "shell.sensitive_marker": "command touching secrets",
        "shell.destructive": "destructive command",
        "shell.obfuscated_exec": "obfuscated command",
        "shell.require_scope_run": ": shell must run via scope run",
        "net.default_deny": "network access",
        "os.sandbox_deny": "access outside the sandbox",
        "workspace.unsafe": ": no safe workspace",
        "hook.fail_closed": ": hook error, failed closed",
        "hook.unknown_event": "unknown hook event",
        "hook.apply_patch_unparseable": "unreadable patch",
        "hook.apply_patch_empty": "empty patch",
    ]

    static let lifecycleTitles: [String: String] = [
        "apply_profile": "Scope profile applied",
        "setup": "Scope set up",
        "profile": "Scope profile changed",
        "rollback": "Scope rolled back",
        "uninstall": "Scope uninstalled",
    ]

    public static func kind(of event: ActivityEvent) -> EventKind {
        switch (event.toolName ?? "").lowercased() {
        case "read", "glob", "grep", "ls", "view": return .read
        case "write", "edit", "multiedit", "notebookedit", "apply_patch": return .write
        case "bash", "shell": return .shell
        default: break
        }
        let rule = event.ruleId ?? ""
        if rule.hasPrefix("shell.") { return .shell }
        if rule == "fs.write_outside_workspace" || rule == "fs.login_rc_readonly"
            || rule.hasPrefix("hook.apply_patch")
        {
            return .write
        }
        if rule.hasPrefix("fs.") { return .read }
        if let cmd = event.command, !cmd.isEmpty { return .shell }
        if let path = event.path, !path.isEmpty { return .read }
        return .other
    }

    /// "deny" | "allow" | "ask" | "error"
    static func outcome(of event: ActivityEvent) -> String {
        let perm = (event.permission ?? "").lowercased()
        if perm == "ask" { return "ask" }
        if event.blocked || perm == "deny" { return "deny" }
        return "allow"
    }

    static func isSSHKey(_ path: String?) -> Bool {
        guard let path else { return false }
        let name = (path as NSString).lastPathComponent
        return path.contains("/.ssh/") && name.hasPrefix("id_")
    }

    public static func title(for event: ActivityEvent) -> String {
        let type = event.type ?? ""
        if let life = lifecycleTitles[type], (event.ruleId ?? "").isEmpty { return life }
        if type == "os_verify" {
            return event.blocked ? "OS sandbox check failed" : "OS sandbox check passed"
        }
        let rule = event.ruleId ?? ""
        if rule == "protection_inactive" || rule == "hook.inactive" { return "Protection inactive" }
        let verb: String
        switch outcome(of: event) {
        case "deny": verb = "Blocked"
        case "ask": verb = "Flagged"
        default: verb = "Allowed"
        }
        if rule == "fs.protected" {
            let isWrite = kind(of: event) == .write
            if isSSHKey(event.path) { return "\(verb) \(isWrite ? "write to" : "read of") SSH key" }
            return "\(verb) \(isWrite ? "write to" : "read of") protected file"
        }
        if let phrase = rulePhrases[rule] {
            return phrase.hasPrefix(":") ? "\(verb)\(phrase)" : "\(verb) \(phrase)"
        }
        if rule.isEmpty || rule == "default.allow" {
            switch kind(of: event) {
            case .read: return "\(verb) read"
            case .write: return "\(verb) write"
            case .shell: return "\(verb) command"
            case .other:
                if !type.isEmpty, type != "policy_decision" { return sentenceCase(type) }
                return verb
            }
        }
        return "\(verb) by rule \(rule)"
    }

    public static func actionLabel(for event: ActivityEvent) -> String {
        let verb: String
        switch outcome(of: event) {
        case "deny": verb = "Denied"
        case "ask": verb = "Asked for approval"
        default: verb = "Allowed"
        }
        if let tool = event.toolName, !tool.isEmpty { return "\(verb) · \(tool)" }
        return verb
    }

    static func sentenceCase(_ raw: String) -> String {
        let spaced = raw.replacingOccurrences(of: "_", with: " ")
        return spaced.prefix(1).uppercased() + spaced.dropFirst()
    }

    // MARK: paths & time

    public static func abbreviate(path: String, home: String = NSHomeDirectory()) -> String {
        guard !home.isEmpty else { return path }
        if path == home { return "~" }
        let prefix = home.hasSuffix("/") ? home : home + "/"
        if path.hasPrefix(prefix) { return "~/" + path.dropFirst(prefix.count) }
        return path
    }

    /// Keeps the start and the (more informative) end: "~/.cursor/proj…/transcript.jsonl".
    public static func middleTruncate(_ text: String, max: Int) -> String {
        guard max > 1, text.count > max else { return text }
        let keep = max - 1
        let tail = (keep * 3) / 5
        let head = keep - tail
        return String(text.prefix(head)) + "…" + String(text.suffix(tail))
    }

    private static let isoFractional: ISO8601DateFormatter = {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return f
    }()

    private static let isoPlain: ISO8601DateFormatter = {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime]
        return f
    }()

    public static func date(from ts: String?) -> Date? {
        guard let ts, !ts.isEmpty else { return nil }
        return isoFractional.date(from: ts) ?? isoPlain.date(from: ts)
    }

    public static func relativeTime(from date: Date?, now: Date) -> String {
        guard let date else { return "" }
        let s = max(0, Int(now.timeIntervalSince(date)))
        if s < 45 { return "just now" }
        if s < 3600 { return "\(max(1, (s + 30) / 60))m ago" }
        if s < 86400 { return "\(s / 3600)h ago" }
        return "\(s / 86400)d ago"
    }

    // MARK: agents

    public static func agentName(_ adapter: String?) -> String {
        switch (adapter ?? "").lowercased() {
        case "cursor": return "Cursor"
        case "claude", "claude_code", "claude-code": return "Claude Code"
        case "codex": return "Codex"
        case "copilot", "github_copilot", "github-copilot": return "GitHub Copilot"
        case "devin": return "Devin Local"
        case "cline": return "Cline"
        case "gemini", "gemini_cli", "gemini-cli": return "Gemini CLI"
        case "antigravity", "agy", "antigravity_cli", "antigravity-cli": return "Antigravity CLI"
        case "kiro": return "Kiro"
        case "": return "Unknown agent"
        default: return sentenceCase(adapter ?? "")
        }
    }

    /// Canonical key so doctor ("claude") and log ("claude_code") agree.
    public static func agentKey(_ adapter: String?) -> String {
        switch (adapter ?? "").lowercased() {
        case "claude", "claude_code", "claude-code": return "claude_code"
        case "gemini", "gemini_cli", "gemini-cli": return "gemini_cli"
        case "agy", "antigravity_cli", "antigravity-cli": return "antigravity"
        case "github_copilot", "github-copilot": return "copilot"
        default: return (adapter ?? "").lowercased()
        }
    }

    /// One-line fix for an agent that isn't ok; nil when healthy. Raw detail stays in the tooltip.
    public static func fixNote(for agent: AgentStatus) -> String? {
        let name = agentName(agent.adapter)
        let detail = agent.detail.lowercased()
        switch agent.status {
        case "ok": return nil
        case "inactive":
            if agentKey(agent.adapter) == "codex" || detail.contains("trust") {
                return "\(name) hasn't trusted the hook. In codex, run /hooks and trust Scope guard"
            }
            return "\(name) hook is inactive. Run scope init"
        case "missing":
            return "\(name) has no hook. Run scope init"
        case "failed":
            if detail.contains("missing") || detail.contains("not present") || detail.contains("no scope hook") {
                return "\(name) has no hook. Run scope init"
            }
            return "\(name) hook check failed. Run scope doctor"
        default:
            return "\(name) status unknown. Run scope doctor"
        }
    }
}

/// A watch-log row: consecutive identical events fold into one with a count.
public struct CollapsedEvent: Equatable, Sendable, Identifiable {
    public var event: ActivityEvent
    public var count: Int
    /// Stable within one snapshot: timestamp + position.
    public var id: String

    public init(event: ActivityEvent, count: Int, id: String) {
        self.event = event
        self.count = count
        self.id = id
    }
}

public enum EventCollapser {
    static func key(_ e: ActivityEvent) -> String {
        [e.adapter ?? "", e.ruleId ?? "", e.type ?? "", e.permission ?? "",
         e.path ?? "", e.command ?? "", e.toolName ?? "", e.severity.rawValue].joined(separator: "\u{1F}")
    }

    /// `events` newest-first. Adjacent duplicates collapse; the newest instance is kept.
    public static func collapse(_ events: [ActivityEvent]) -> [CollapsedEvent] {
        var out: [CollapsedEvent] = []
        var lastKey: String?
        for (index, event) in events.enumerated() {
            let k = key(event)
            if k == lastKey, !out.isEmpty {
                out[out.count - 1].count += 1
            } else {
                out.append(CollapsedEvent(event: event, count: 1, id: "\(event.ts ?? "-")#\(index)"))
                lastKey = k
            }
        }
        return out
    }
}

/// What the popover hero shows. Derived from knight + doctor, unit-tested.
public enum HeroStatus: Equatable, Sendable {
    case protected(ok: Int, total: Int)
    case inactive(fix: String, ok: Int, total: Int)
    case unknown(hint: String)
    case alert(severity: Severity)

    /// Agent pills: prefer `scope doctor --json` agents so ScopeBar cannot drift from the CLI.
    /// Dedupes by canonical key (doctor may say `claude`, logs say `claude_code`).
    public static func agentRows(from doctor: DoctorSnapshot) -> [AgentStatus] {
        var seen = Set<String>()
        var rows: [AgentStatus] = []
        for agent in doctor.agents {
            let key = EventHumanizer.agentKey(agent.adapter)
            guard !key.isEmpty, !seen.contains(key) else { continue }
            seen.insert(key)
            rows.append(agent)
        }
        return rows
    }

    public static func compute(
        presentation: KnightPresentation,
        baseMood: KnightMood,
        doctor: DoctorSnapshot,
        cliMissing: Bool
    ) -> HeroStatus {
        if (presentation.mood == .block || presentation.mood == .severityFlash),
           let sev = presentation.flashSeverity, sev >= .high
        {
            return .alert(severity: sev)
        }
        if cliMissing {
            return .unknown(hint: "scope CLI not found — install / PATH")
        }
        if doctor.unknown || baseMood == .unknown {
            return .unknown(hint: doctor.hint ?? DoctorSnapshot.cliTooOldHint)
        }
        let agents = agentRows(from: doctor)
        let total = agents.count
        let ok = agents.filter { $0.status == "ok" }.count
        // Install-health failures take priority over agent gaps (matches CLI render_status).
        if doctor.installUnhealthy {
            let fix = doctor.installIssueFix ?? "Install unhealthy. Run scope doctor"
            return .inactive(fix: fix, ok: ok, total: total)
        }
        if baseMood == .inactive || ok < agents.count {
            let firstBad = agents.first { $0.status != "ok" }
            let fix = firstBad.flatMap(EventHumanizer.fixNote(for:)) ?? "Protection gap found. Run scope doctor"
            return .inactive(fix: fix, ok: ok, total: total)
        }
        return .protected(ok: ok, total: total)
    }
}

/// When MenuBarExtra's window-style popover becomes key again, `onAppear` does not re-fire.
/// Key-window nil→non-nil transitions are the reliable presentation signal (D088 badge clear).
public enum PopoverPresentationAck {
    public static func shouldAcknowledge(hadKeyWindow: Bool, hasKeyWindow: Bool) -> Bool {
        !hadKeyWindow && hasKeyWindow
    }
}
