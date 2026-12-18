import Foundation

/// Locate and invoke the `scope` CLI (read-only). Never writes config.
public enum ScopeCLI {
    /// Ordered discovery: `SCOPE_CLI` → `install.json` `cli` → common paths → `PATH`.
    public static func resolveBinary() -> URL? {
        if let env = ProcessInfo.processInfo.environment["SCOPE_CLI"], !env.isEmpty {
            let url = URL(fileURLWithPath: (env as NSString).expandingTildeInPath)
            if FileManager.default.isExecutableFile(atPath: url.path) {
                return url
            }
        }
        if let stamp = InstallStamp.load(fromDirectory: scopeHome()),
           !stamp.cli.isEmpty
        {
            let url = URL(fileURLWithPath: (stamp.cli as NSString).expandingTildeInPath)
            if FileManager.default.isExecutableFile(atPath: url.path) {
                return url
            }
        }
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        let candidates = [
            "\(home)/.local/bin/scope",
            "\(home)/.scope/runtime/bin/scope",
            "/opt/homebrew/bin/scope",
            "/usr/local/bin/scope",
        ]
        for path in candidates where FileManager.default.isExecutableFile(atPath: path) {
            return URL(fileURLWithPath: path)
        }
        return which("scope")
    }

    /// CLI version from `install.json` when present (shared semver with the app).
    public static func stampedCLIVersion() -> String? {
        let version = InstallStamp.load(fromDirectory: scopeHome())?.version
            .trimmingCharacters(in: .whitespacesAndNewlines)
        return (version?.isEmpty == false) ? version : nil
    }

    public static func which(_ name: String) -> URL? {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/env")
        process.arguments = ["bash", "-lc", "command -v \(name)"]
        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = Pipe()
        do {
            try process.run()
            process.waitUntilExit()
        } catch {
            return nil
        }
        let data = pipe.fileHandleForReading.readDataToEndOfFile()
        guard let text = String(data: data, encoding: .utf8)?
            .trimmingCharacters(in: .whitespacesAndNewlines),
            !text.isEmpty
        else {
            return nil
        }
        return URL(fileURLWithPath: text)
    }

    public static func run(arguments: [String], timeoutSeconds: TimeInterval = 8) -> (exitCode: Int32, stdout: String, stderr: String) {
        guard let bin = resolveBinary() else {
            return (127, "", "scope CLI not found on PATH")
        }
        let process = Process()
        process.executableURL = bin
        process.arguments = arguments
        let out = Pipe()
        let err = Pipe()
        process.standardOutput = out
        process.standardError = err
        do {
            try process.run()
        } catch {
            return (127, "", error.localizedDescription)
        }
        let deadline = Date().addingTimeInterval(timeoutSeconds)
        while process.isRunning, Date() < deadline {
            Thread.sleep(forTimeInterval: 0.05)
        }
        if process.isRunning {
            process.terminate()
            return (124, "", "scope timed out")
        }
        let stdout = String(data: out.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
        let stderr = String(data: err.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
        return (process.terminationStatus, stdout, stderr)
    }

    public static func doctorJSON() -> DoctorSnapshot {
        let result = run(arguments: ["doctor", "--json"])
        return snapshot(exitCode: result.exitCode, stdout: result.stdout, stderr: result.stderr)
    }

    /// Pure mapping used by `doctorJSON` (testable). `doctor --json` exits 1 when a check
    /// FAILED but still prints valid JSON, so stdout is parsed regardless of exit code.
    /// Anything unparseable (old CLI: "No such option", missing binary, timeout) is
    /// `unknown` — never `inactive`.
    public static func snapshot(exitCode: Int32, stdout: String, stderr: String = "") -> DoctorSnapshot {
        if let parsed = DoctorParser.parse(stdout: stdout) {
            return parsed
        }
        if exitCode == 127 {
            return .unknownState(hint: "scope CLI not found — install / PATH")
        }
        if exitCode == 124 {
            return .unknownState(hint: "scope doctor timed out")
        }
        return .unknownState(hint: DoctorSnapshot.cliTooOldHint)
    }

    /// Scope data root: `SCOPE_HOME` when set (tests / fake homes), else `~/.scope`.
    public static func scopeHome() -> URL {
        if let env = ProcessInfo.processInfo.environment["SCOPE_HOME"], !env.isEmpty {
            return URL(fileURLWithPath: (env as NSString).expandingTildeInPath, isDirectory: true)
        }
        return FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent(".scope", isDirectory: true)
    }

    public static func defaultLogURL() -> URL {
        scopeHome().appendingPathComponent("logs/activity.jsonl")
    }

    public static func defaultLogsDirectory() -> URL {
        scopeHome().appendingPathComponent("logs", isDirectory: true)
    }
}

public enum DoctorParser {
    public static func parse(stdout: String) -> DoctorSnapshot? {
        guard let data = stdout.data(using: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
        else {
            return nil
        }
        let ok = obj["ok"] as? Bool ?? false
        let anyInactive = obj["any_inactive"] as? Bool ?? false
        var agents: [AgentStatus] = []
        if let list = obj["agents"] as? [[String: Any]] {
            for item in list {
                agents.append(
                    AgentStatus(
                        adapter: item["adapter"] as? String ?? "?",
                        status: item["status"] as? String ?? "missing",
                        detail: item["detail"] as? String ?? ""
                    )
                )
            }
        }
        var checks: [[String: String]] = []
        if let list = obj["checks"] as? [[String: Any]] {
            for item in list {
                checks.append([
                    "name": item["name"] as? String ?? "",
                    "label": item["label"] as? String ?? "",
                    "detail": item["detail"] as? String ?? "",
                ])
            }
        }
        // Optional keys from PR #77 — older CLIs omit them; default healthy.
        let installUnhealthy = obj["install_unhealthy"] as? Bool ?? false
        var installIssues: [InstallIssue] = []
        if let list = obj["install_issues"] as? [[String: Any]] {
            for item in list {
                installIssues.append(
                    InstallIssue(
                        name: item["name"] as? String ?? "",
                        label: item["label"] as? String ?? "",
                        detail: item["detail"] as? String ?? ""
                    )
                )
            }
        }
        return DoctorSnapshot(
            ok: ok,
            anyInactive: anyInactive,
            agents: agents,
            checks: checks,
            installUnhealthy: installUnhealthy,
            installIssues: installIssues
        )
    }
}
