import XCTest
@testable import ScopeBarCore

final class DoctorAndNotifierTests: XCTestCase {
    func testOldCliNoSuchOptionIsUnknownNotInactive() {
        let snap = ScopeCLI.snapshot(exitCode: 2, stdout: "", stderr: "No such option: --json")
        XCTAssertTrue(snap.unknown)
        XCTAssertFalse(snap.anyInactive)
        XCTAssertEqual(snap.hint, DoctorSnapshot.cliTooOldHint)
        XCTAssertFalse(KnightStateMapper.shouldForceInactive(doctor: snap))
        XCTAssertEqual(KnightStateMapper.baseMood(doctor: snap, cliMissing: false), .unknown)
    }

    func testMissingAndTimeout() {
        XCTAssertTrue(ScopeCLI.snapshot(exitCode: 127, stdout: "").unknown)
        XCTAssertTrue(ScopeCLI.snapshot(exitCode: 127, stdout: "").hint?.contains("not found") == true)
        XCTAssertTrue(ScopeCLI.snapshot(exitCode: 124, stdout: "").hint?.contains("timed out") == true)
        XCTAssertTrue(ScopeCLI.snapshot(exitCode: 0, stdout: "garbage").unknown)
    }

    func testFailedChecksStillParsedWhenExitCodeIsOne() {
        let json = #"{"ok":false,"any_inactive":true,"agents":[{"adapter":"codex","status":"inactive","detail":"x"}],"checks":[]}"#
        let snap = ScopeCLI.snapshot(exitCode: 1, stdout: json)
        XCTAssertFalse(snap.unknown)
        XCTAssertTrue(snap.anyInactive)
        XCTAssertEqual(KnightStateMapper.baseMood(doctor: snap, cliMissing: false), .inactive)
    }

    func testHealthyDoctorIsIdle() {
        let json = #"{"ok":true,"any_inactive":false,"agents":[{"adapter":"codex","status":"ok","detail":""}],"checks":[]}"#
        let snap = ScopeCLI.snapshot(exitCode: 0, stdout: json)
        XCTAssertEqual(KnightStateMapper.baseMood(doctor: snap, cliMissing: false), .idle)
        XCTAssertFalse(snap.installUnhealthy)
    }

    func testInstallUnhealthyForcesInactiveEvenWhenAgentsOk() {
        let json = #"{"ok":false,"any_inactive":false,"install_unhealthy":true,"install_issues":[{"name":"tamper_integrity","label":"failed","detail":"stamp mismatch"}],"agents":[{"adapter":"codex","status":"ok","detail":""}],"checks":[]}"#
        let snap = ScopeCLI.snapshot(exitCode: 1, stdout: json)
        XCTAssertFalse(snap.unknown)
        XCTAssertTrue(snap.installUnhealthy)
        XCTAssertTrue(KnightStateMapper.shouldForceInactive(doctor: snap))
        XCTAssertEqual(KnightStateMapper.baseMood(doctor: snap, cliMissing: false), .inactive)
    }

    // MARK: notifier coalescing / fallback

    private final class Recorder: @unchecked Sendable {
        private let lock = NSLock()
        private var calls: [[String]] = []
        func add(_ args: [String]) { lock.lock(); calls.append(args); lock.unlock() }
        var all: [[String]] { lock.lock(); defer { lock.unlock() }; return calls }
    }

    private func high(
        adapter: String = "codex",
        rule: String = "fs.protected",
        reason: String = "id_rsa"
    ) -> ActivityEvent {
        ActivityEvent(
            adapter: adapter,
            severity: .high,
            ruleId: rule,
            reason: reason,
            path: reason,
            permission: "deny",
            blocked: true
        )
    }

    func testFallbackPostsHighAndRespectsPause() {
        let rec = Recorder()
        let notifier = AlertNotifier(forceFallback: true) { rec.add($0) }
        notifier.setPaused(true)
        notifier.consider(high())
        XCTAssertEqual(rec.all.count, 0)
        notifier.setPaused(false)
        notifier.consider(high())
        XCTAssertEqual(rec.all.count, 1)
        XCTAssertEqual(notifier.coalesceState.count, 1)
    }

    func testFallbackCoalescesRetriesAndSurfacesNewAgent() {
        let rec = Recorder()
        let notifier = AlertNotifier(forceFallback: true) { rec.add($0) }
        let t0 = Date(timeIntervalSince1970: 5_000)
        notifier.consider(high(reason: "id_rsa"), now: t0)
        // Identical retry inside dedupe window — no second banner, count stays 1.
        notifier.consider(high(reason: "id_rsa"), now: t0.addingTimeInterval(0.5))
        XCTAssertEqual(rec.all.count, 1)
        XCTAssertEqual(notifier.coalesceState.count, 1)

        // New agent: count bumps and fallback posts immediately.
        notifier.consider(high(adapter: "claude_code", reason: "id_rsa"), now: t0.addingTimeInterval(1))
        XCTAssertEqual(rec.all.count, 2)
        XCTAssertEqual(notifier.coalesceState.count, 2)
        XCTAssertTrue(rec.all[1].joined(separator: " ").contains("Claude Code"))
    }

    func testAcknowledgeClearsCoalesceState() {
        let rec = Recorder()
        let notifier = AlertNotifier(forceFallback: true) { rec.add($0) }
        notifier.consider(high())
        XCTAssertEqual(notifier.coalesceState.count, 1)
        notifier.acknowledge()
        XCTAssertEqual(notifier.coalesceState.count, 0)
        notifier.consider(high())
        XCTAssertEqual(notifier.coalesceState.count, 1)
        XCTAssertEqual(rec.all.count, 2)
    }

    func testFallbackIgnoresMediumAndHarmless() {
        let rec = Recorder()
        let notifier = AlertNotifier(forceFallback: true) { rec.add($0) }
        notifier.consider(ActivityEvent(severity: .medium, blocked: true))
        notifier.consider(ActivityEvent(severity: .harmless))
        XCTAssertEqual(rec.all.count, 0)
    }

    func testFallbackArgumentsPassTextAsArgvAndSevereHasSound() {
        let args = AlertNotifier.fallbackArguments(title: "T \"q\"", body: "B \\ \"x\"", sound: true)
        XCTAssertEqual(args.suffix(2), ["B \\ \"x\"", "T \"q\""])
        XCTAssertTrue(args.joined(separator: " ").contains("sound name"))
        XCTAssertFalse(AlertNotifier.fallbackArguments(title: "t", body: "b", sound: false).joined().contains("sound name"))
        let msg = AlertNotifier.message(for: ActivityEvent(
            adapter: "codex",
            severity: .severe,
            ruleId: "shell.destructive",
            reason: "rm -rf",
            command: "rm -rf",
            permission: "deny",
            blocked: true
        ))
        XCTAssertEqual(msg?.title, "Scope Guard — severe")
        XCTAssertEqual(msg?.body, "Scope blocked 1 action; latest: rm -rf (Codex)")
    }

    func testUsesStableNotificationIdentifier() {
        XCTAssertEqual(BlockAlertCoalescer.stableNotificationId, "com.beqaks.scope.guard.blocked")
    }
}
