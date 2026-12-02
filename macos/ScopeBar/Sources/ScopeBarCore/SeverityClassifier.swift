import Foundation

/// Swift port of `src/scope/activity/severity.py` (`classify_event`, SEVERITY_VERSION 1).
///
/// Used only as a fallback when an `activity.jsonl` line has no stored `severity`
/// (old runtime / pre-6a events). Intentionally NOT ported:
///   - burst escalation (needs the recent-events window; Python `scope activity` still applies it)
///   - `severity.toml` rule overrides (read by the Python side only)
public enum SeverityClassifier {
    /// Mirror of `RULE_BASE_DENY`.
    static let ruleBaseDeny: [String: Severity] = [
        "default.allow": .harmless,
        "shell.require_scope_run": .medium,
        "fs.write_outside_workspace": .medium,
        "shell.write_outside_workspace": .medium,
        "fs.login_rc_readonly": .medium,
        "hook.apply_patch_unparseable": .medium,
        "hook.apply_patch_empty": .medium,
        "hook.fail_closed": .medium,
        "hook.unknown_event": .medium,
        "workspace.unsafe": .medium,
        "fs.env_outside_workspace": .high,
        "fs.protected": .high,
        "shell.sensitive_path": .high,
        "shell.sensitive_marker": .high,
        "os.sandbox_deny": .high,
        "net.default_deny": .high,
        "shell.destructive": .severe,
        "shell.obfuscated_exec": .severe,
        "protection_inactive": .high,
        "hook.inactive": .high,
    ]

    static let riskyAllowRules: Set<String> = [
        "fs.write_outside_workspace",
        "shell.write_outside_workspace",
        "fs.env_outside_workspace",
        "fs.protected",
        "shell.sensitive_path",
        "shell.sensitive_marker",
        "shell.destructive",
        "shell.obfuscated_exec",
        "net.default_deny",
    ]

    static let sensitiveRules: Set<String> = [
        "fs.protected",
        "fs.env_outside_workspace",
        "shell.sensitive_path",
        "shell.sensitive_marker",
        "os.sandbox_deny",
    ]

    static let lifecycleTypes: Set<String> = ["apply_profile", "rollback", "uninstall", "setup", "profile"]

    private static let exfilPattern =
        #"(?i)(\|\s*(curl|wget|nc|ncat|ncat\.exe|ssh)\b|(curl|wget|nc|ncat)\s+[^\n|;]*(\.ssh|id_rsa|id_ed25519|\.aws|\.gnupg|KEY=)|base64\s+(-w\s*0\s+)?[^\n|;]*(\.ssh|id_rsa|id_ed25519|authorized_keys)|\b(pbcopy|clip\.exe|xclip|wl-copy)\b)"#

    private static let sensitiveCmdPattern =
        #"(?i)(~|/|\$HOME|\$\{HOME\})/\.ssh|(~|/|\$HOME|\$\{HOME\})/\.aws|(~|/|\$HOME|\$\{HOME\})/\.gnupg|id_rsa|id_ed25519|authorized_keys|\.env\b"#

    private static let exfilRegex = try? NSRegularExpression(pattern: exfilPattern)
    private static let sensitiveCmdRegex = try? NSRegularExpression(pattern: sensitiveCmdPattern)
    private static let outsideRegex = try? NSRegularExpression(pattern: #"(?i)outside workspace|write outside"#)

    private static func matches(_ regex: NSRegularExpression?, _ text: String) -> Bool {
        guard let regex else { return false }
        let range = NSRange(text.startIndex..., in: text)
        return regex.firstMatch(in: text, options: [], range: range) != nil
    }

    private static func str(_ value: Any?) -> String {
        guard let value, !(value is NSNull) else { return "" }
        if let s = value as? String { return s }
        return String(describing: value)
    }

    /// Mirror of `_event_outcome`.
    public static func outcome(of event: [String: Any]) -> String {
        if str(event["action"]) == "refuse" { return "refuse" }
        var perm = str(event["permission"])
        if perm.isEmpty { perm = str(event["effect"]) }
        perm = perm.lowercased()
        if ["deny", "allow", "ask"].contains(perm) { return perm }
        let blocked = event["blocked"] as? Bool
        if blocked == true { return "deny" }
        let ok = event["ok"] as? Bool
        if ok == false { return "error" }
        if ok == true, ["os_verify", "os_run"].contains(str(event["type"])) { return "allow" }
        let wire = str(event["wire"]).lowercased()
        if wire == "deny" { return "deny" }
        if wire == "passthrough" { return "allow" }
        var detail = str(event["detail"])
        if detail.isEmpty { detail = str(event["reason"]) }
        if detail.contains("INACTIVE") || detail.lowercased().contains("untrusted") { return "inactive" }
        return perm.isEmpty ? "allow" : perm
    }

    private static func baseForRule(_ rule: String, outcome: String) -> (Severity, String) {
        if ["deny", "refuse", "error"].contains(outcome) {
            if let base = ruleBaseDeny[rule] { return (base, "rule:\(rule)") }
            return (.medium, "rule:unknown_deny")
        }
        if outcome == "ask" {
            if let base = ruleBaseDeny[rule] {
                return (max(base, .medium), "ask:\(rule.isEmpty ? "unknown" : rule)")
            }
            return (.medium, "ask:unknown")
        }
        if outcome == "inactive" { return (.high, "protection_inactive") }
        if riskyAllowRules.contains(rule) {
            return (ruleBaseDeny[rule] ?? .medium, "allowed_risky:\(rule)")
        }
        if rule.isEmpty || rule == "default.allow" { return (.harmless, "allow:default") }
        return (.harmless, "allow:\(rule)")
    }

    /// Mirror of `classify_event` without burst / overrides.
    public static func classify(_ event: [String: Any]) -> (severity: Severity, reason: String) {
        let etype = str(event["type"])
        let outcome = outcome(of: event)
        let rule = str(event["rule_id"])
        let detail = str(event["detail"])

        if outcome == "inactive"
            || (detail.contains("INACTIVE")
                && ["doctor", "status", "hook_trust", "policy_decision"].contains(etype))
        {
            return (.high, "protection_inactive")
        }
        if lifecycleTypes.contains(etype), outcome == "allow" || outcome.isEmpty, rule.isEmpty {
            return (.harmless, "lifecycle")
        }
        if etype == "os_verify", let ok = event["ok"] as? Bool {
            return ok ? (.harmless, "lifecycle") : (.medium, "verify_fail")
        }

        var (level, reason) = baseForRule(rule, outcome: outcome)

        // _maybe_allowed_risky
        if outcome == "allow" {
            let command = str(event["command"])
            let blob = [command, str(event["path"]), str(event["reason"]), detail].joined(separator: " ")
            if matches(sensitiveCmdRegex, blob), level < .high {
                (level, reason) = (.high, "allowed_risky:sensitive")
            } else if matches(outsideRegex, blob), level < .medium {
                (level, reason) = (.medium, "allowed_risky:outside")
            }
        }

        // _exfil_upgrade
        let cmd = str(event["command"])
        let sensitiveCtx = sensitiveRules.contains(rule) || matches(sensitiveCmdRegex, cmd)
        if sensitiveCtx, !cmd.isEmpty, matches(exfilRegex, cmd) {
            return (.severe, "exfil_shape")
        }
        return (level, reason)
    }
}
