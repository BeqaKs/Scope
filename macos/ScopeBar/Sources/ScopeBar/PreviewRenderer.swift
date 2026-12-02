import AppKit
import SwiftUI
import ScopeBarCore

/// Debug-only: `ScopeBar --render-previews <dir>` renders the popover per state to PNG with
/// fixture data shaped like real `activity.jsonl` lines. No CLI calls, no log reads.
@MainActor
enum PreviewRenderer {
    static func iso(_ date: Date) -> String {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return f.string(from: date)
    }

    static func fixtureEvents(now: Date, home: String) -> [ActivityEvent] {
        func ago(_ s: TimeInterval) -> String { iso(now.addingTimeInterval(-s)) }
        // Oldest first, as in the file.
        return [
            ActivityEvent(ts: ago(5 * 3600), type: "policy_decision", adapter: "cursor", severity: .harmless,
                          ruleId: "default.allow", reason: "permitted by profile policy", command: "git status",
                          permission: "allow"),
            ActivityEvent(ts: ago(2 * 3600 + 60), type: "policy_decision", adapter: "claude_code", severity: .medium,
                          ruleId: "fs.write_outside_workspace", reason: "write outside workspace is restricted",
                          path: "\(home)/scope_outside_canary.txt", permission: "deny", blocked: true, toolName: "Write"),
            ActivityEvent(ts: ago(80 * 60), type: "policy_decision", adapter: "claude_code", severity: .harmless,
                          ruleId: "default.allow", reason: "permitted by profile policy",
                          path: "\(home)/DEV/LiqGuard/src/engine/liquidation.ts", permission: "allow", toolName: "Read"),
            ActivityEvent(ts: ago(62 * 60), type: "policy_decision", adapter: "cursor", severity: .medium,
                          ruleId: "workspace.unsafe", reason: "no safe workspace_roots/cwd", command: "echo hi",
                          permission: "deny", blocked: true),
            ActivityEvent(ts: ago(61 * 60), type: "policy_decision", adapter: "cursor", severity: .medium,
                          ruleId: "workspace.unsafe", reason: "no safe workspace_roots/cwd", command: "echo hi",
                          permission: "deny", blocked: true),
            ActivityEvent(ts: ago(60 * 60), type: "policy_decision", adapter: "cursor", severity: .medium,
                          ruleId: "workspace.unsafe", reason: "no safe workspace_roots/cwd", command: "echo hi",
                          permission: "deny", blocked: true),
            ActivityEvent(ts: ago(31 * 60), type: "policy_decision", adapter: "codex", severity: .medium,
                          ruleId: "fs.write_outside_workspace", reason: "write outside workspace is restricted",
                          path: "\(home)/.config/codex-scratch/notes.md", permission: "deny", blocked: true,
                          toolName: "apply_patch"),
            ActivityEvent(ts: ago(14 * 60), type: "policy_decision", adapter: "codex", severity: .high,
                          ruleId: "shell.sensitive_path", reason: "sensitive path intent in command",
                          command: "/bin/cat \(home)/.ssh/id_rsa", permission: "deny", blocked: true),
            ActivityEvent(ts: ago(6 * 60), type: "policy_decision", adapter: "cursor", severity: .harmless,
                          ruleId: "default.allow", reason: "permitted by profile policy", command: "npm test",
                          permission: "allow"),
            ActivityEvent(ts: ago(2 * 60), type: "policy_decision", adapter: "claude_code", severity: .high,
                          ruleId: "fs.protected", reason: "protected path: \(home)/.ssh/id_rsa",
                          path: "\(home)/.ssh/id_rsa", permission: "deny", blocked: true, toolName: "Read"),
        ]
    }

    static let healthy = DoctorSnapshot(ok: true, anyInactive: false, agents: [
        AgentStatus(adapter: "cursor", status: "ok", detail: "ok: Scope hook present on beforeShellExecution, beforeReadFile, beforeMCPExecution"),
        AgentStatus(adapter: "claude", status: "ok", detail: "ok: PreToolUse Scope hook present"),
        AgentStatus(adapter: "codex", status: "ok", detail: "ok: trusted_hash matches current Scope hook declaration"),
    ])

    static let claudeMissing = DoctorSnapshot(ok: false, anyInactive: true, agents: [
        AgentStatus(adapter: "cursor", status: "ok", detail: "ok: Scope hook present on beforeShellExecution, beforeReadFile, beforeMCPExecution"),
        AgentStatus(adapter: "claude", status: "failed", detail: "failed: PreToolUse Scope hook missing from ~/.claude/settings.json"),
        AgentStatus(adapter: "codex", status: "ok", detail: "ok: trusted_hash matches current Scope hook declaration"),
    ])

    static func renderAll(to dir: URL) -> Int32 {
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let now = Date()
        let home = NSHomeDirectory()
        let events = fixtureEvents(now: now, home: home)
        let destructive = ActivityEvent(
            ts: iso(now.addingTimeInterval(-3)), type: "policy_decision", adapter: "claude_code",
            severity: .severe, ruleId: "shell.destructive", reason: "destructive command pattern",
            command: "rm -rf \(home)/DEV", permission: "deny", blocked: true, toolName: "Bash"
        )
        let cases: [(String, CGFloat, (AppModel) -> Void)] = [
            ("protected", Theme.height, { $0.loadFixture(events: events, doctor: healthy, now: now) }),
            ("inactive", Theme.height, { $0.loadFixture(events: events, doctor: claudeMissing, now: now) }),
            ("unknown", Theme.height, { $0.loadFixture(events: events, doctor: .unknownState(), now: now) }),
            ("expanded", Theme.height, { $0.loadFixture(events: events, doctor: healthy, now: now, expandedIndex: 0) }),
            ("expanded-tall", 700, { $0.loadFixture(events: events, doctor: healthy, now: now, expandedIndex: 0) }),
            ("alert", Theme.height, { $0.loadFixture(events: events + [destructive], doctor: healthy, now: now, alert: destructive) }),
            ("harmless-shown", Theme.height, { m in
                m.loadFixture(events: events, doctor: healthy, now: now)
                m.severityFilter.insert(.harmless)
            }),
        ]
        var failures: Int32 = 0
        for (name, height, setup) in cases {
            let model = AppModel(home: home)
            setup(model)
            let view = PopoverView(model: model, height: height)
                .environment(\.snapshotMode, true)
            let renderer = ImageRenderer(content: view)
            renderer.scale = 2
            guard let image = renderer.nsImage,
                  let tiff = image.tiffRepresentation,
                  let rep = NSBitmapImageRep(data: tiff),
                  let png = rep.representation(using: .png, properties: [:])
            else {
                FileHandle.standardError.write("render failed: \(name)\n".data(using: .utf8)!)
                failures += 1
                continue
            }
            let url = dir.appendingPathComponent("\(name).png")
            do {
                try png.write(to: url)
                print(url.path)
            } catch {
                failures += 1
            }
        }
        print("pixel font registered: \(PixelFont.register())")
        return failures == 0 ? 0 : 1
    }
}
