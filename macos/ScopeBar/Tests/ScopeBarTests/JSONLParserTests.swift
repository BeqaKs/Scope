import XCTest
@testable import ScopeBarCore

final class JSONLParserTests: XCTestCase {
    func testParseDenyEvent() {
        let line = #"""
        {"ts":"2026-12-02T00:00:01Z","type":"policy","adapter":"codex","severity":"high","severity_reason":"rule:fs.protected","rule_id":"fs.protected","permission":"deny","reason":"protected path","path":"~/.ssh/id_rsa"}
        """#
        let event = JSONLParser.parseLine(line)
        XCTAssertNotNil(event)
        XCTAssertEqual(event?.severity, .high)
        XCTAssertEqual(event?.ruleId, "fs.protected")
        XCTAssertEqual(event?.adapter, "codex")
        XCTAssertTrue(event?.blocked == true)
        XCTAssertEqual(event?.path, "~/.ssh/id_rsa")
    }

    func testScopeHomeEnvOverride() {
        setenv("SCOPE_HOME", "/tmp/scope-bar-fake-home/.scope", 1)
        defer { unsetenv("SCOPE_HOME") }
        XCTAssertEqual(
            ScopeCLI.defaultLogURL().path,
            "/tmp/scope-bar-fake-home/.scope/logs/activity.jsonl"
        )
        XCTAssertEqual(
            ScopeCLI.defaultLogsDirectory().path,
            "/tmp/scope-bar-fake-home/.scope/logs"
        )
    }

    func testParseCorruptLineReturnsNil() {
        XCTAssertNil(JSONLParser.parseLine("{not-json"))
        XCTAssertNil(JSONLParser.parseLine(""))
    }

    func testParseFileSkipsBadLines() throws {
        let dir = FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString, isDirectory: true)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let file = dir.appendingPathComponent("activity.jsonl")
        let body = """
        {"severity":"harmless","permission":"allow","adapter":"cursor"}
        not-json
        {"severity":"severe","permission":"deny","rule_id":"shell.destructive","adapter":"cursor"}

        """
        try body.write(to: file, atomically: true, encoding: .utf8)
        let events = JSONLParser.parseFile(at: file)
        XCTAssertEqual(events.count, 2)
        XCTAssertEqual(events[0].severity, .harmless)
        XCTAssertEqual(events[1].severity, .severe)
    }

    func testDoctorParser() {
        let json = """
        {"ok":false,"any_inactive":true,"agents":[{"adapter":"codex","status":"inactive","detail":"INACTIVE: untrusted"}],"checks":[{"name":"codex_hook_trust","label":"failed","detail":"INACTIVE"}]}
        """
        let snap = DoctorParser.parse(stdout: json)
        XCTAssertNotNil(snap)
        XCTAssertEqual(snap?.anyInactive, true)
        XCTAssertEqual(snap?.agents.first?.status, "inactive")
    }
}
