import Foundation

/// Read-only JSONL helpers for `~/.scope/logs/activity.jsonl`.
public enum JSONLParser {
    /// Matches Python ``DEFAULT_BACKUP_COUNT`` (``activity.jsonl.1`` … ``.N``).
    public static let defaultBackupCount = 3

    public static func parseLine(_ line: String) -> ActivityEvent? {
        let trimmed = line.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty,
              let data = trimmed.data(using: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
        else {
            return nil
        }
        return event(from: obj)
    }

    /// Rotated peers oldest→newest (``.N`` … ``.1``), excluding the live file.
    public static func rotatedLogURLs(
        primary: URL,
        backupCount: Int = defaultBackupCount
    ) -> [URL] {
        var urls: [URL] = []
        for n in stride(from: backupCount, through: 1, by: -1) {
            let url = URL(fileURLWithPath: primary.path + ".\(n)")
            if FileManager.default.fileExists(atPath: url.path) {
                urls.append(url)
            }
        }
        return urls
    }

    public static func parseFile(at url: URL, limit: Int = 500) -> [ActivityEvent] {
        guard let handle = try? FileHandle(forReadingFrom: url) else { return [] }
        defer { try? handle.close() }
        let data = handle.readDataToEndOfFile()
        guard let text = String(data: data, encoding: .utf8) else { return [] }
        var events: [ActivityEvent] = []
        for line in text.split(separator: "\n", omittingEmptySubsequences: false) {
            if let event = parseLine(String(line)) {
                events.append(event)
            }
        }
        if limit > 0, events.count > limit {
            return Array(events.suffix(limit))
        }
        return events
    }

    /// Live file plus rotated peers (``.1``…``.N``), capped to ``limit`` newest.
    public static func parseLogSet(
        primary: URL,
        limit: Int = 500,
        backupCount: Int = defaultBackupCount
    ) -> [ActivityEvent] {
        var events: [ActivityEvent] = []
        for url in rotatedLogURLs(primary: primary, backupCount: backupCount) {
            events.append(contentsOf: parseFile(at: url, limit: 0))
        }
        events.append(contentsOf: parseFile(at: primary, limit: 0))
        if limit > 0, events.count > limit {
            return Array(events.suffix(limit))
        }
        return events
    }

    public static func event(from obj: [String: Any]) -> ActivityEvent {
        let permission = string(obj["permission"]) ?? string(obj["effect"])
        // Same outcome rules as severity.py `_event_outcome`.
        let outcome = SeverityClassifier.outcome(of: obj)
        let blocked =
            (bool(obj["blocked"]) ?? false)
            || ["deny", "refuse", "error"].contains(outcome)
        // Stored severity wins; otherwise derive from rule_id/outcome like severity.py
        // (burst escalation and severity.toml overrides are not reproduced here).
        let stored = Severity.parse(string(obj["severity"]))
        let derived = stored == nil ? SeverityClassifier.classify(obj) : nil
        let severity = stored ?? derived?.severity ?? .harmless
        return ActivityEvent(
            ts: string(obj["ts"]),
            type: string(obj["type"]),
            adapter: string(obj["adapter"]) ?? string(obj["agent"]),
            severity: severity,
            severityReason: string(obj["severity_reason"]) ?? derived?.reason,
            ruleId: string(obj["rule_id"]),
            reason: string(obj["reason"]) ?? string(obj["detail"]) ?? string(obj["user_message"]),
            path: string(obj["path"]),
            command: string(obj["command"]),
            permission: permission,
            blocked: blocked,
            toolName: string(obj["tool_name"])
        )
    }

    private static func string(_ value: Any?) -> String? {
        guard let value else { return nil }
        if let s = value as? String { return s }
        if value is NSNull { return nil }
        return String(describing: value)
    }

    private static func bool(_ value: Any?) -> Bool? {
        if let b = value as? Bool { return b }
        return nil
    }
}
