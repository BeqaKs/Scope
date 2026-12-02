import Foundation

/// Read-only JSONL helpers for `~/.scope/logs/activity.jsonl`.
public enum JSONLParser {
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

    public static func event(from obj: [String: Any]) -> ActivityEvent {
        let permission = string(obj["permission"]) ?? string(obj["effect"])
        let blocked =
            bool(obj["blocked"])
            || permission == "deny"
            || string(obj["action"]) == "refuse"
            || (bool(obj["ok"]) == false)
        let severity =
            Severity.parse(string(obj["severity"]))
            ?? (blocked ? .medium : .harmless)
        return ActivityEvent(
            ts: string(obj["ts"]),
            type: string(obj["type"]),
            adapter: string(obj["adapter"]) ?? string(obj["agent"]),
            severity: severity,
            severityReason: string(obj["severity_reason"]),
            ruleId: string(obj["rule_id"]),
            reason: string(obj["reason"]) ?? string(obj["detail"]) ?? string(obj["user_message"]),
            path: string(obj["path"]),
            command: string(obj["command"]),
            permission: permission,
            blocked: blocked,
            raw: obj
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
