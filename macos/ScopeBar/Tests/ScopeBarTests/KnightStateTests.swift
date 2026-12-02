import XCTest
@testable import ScopeBarCore

final class KnightStateTests: XCTestCase {
    func testIdleToBlockOnMediumDeny() {
        var machine = KnightStateMachine()
        machine.onEvent(
            ActivityEvent(
                severity: .medium,
                ruleId: "fs.write_outside_workspace",
                permission: "deny",
                blocked: true
            )
        )
        XCTAssertEqual(machine.presentation.mood, .block)
        XCTAssertEqual(machine.presentation.flashSeverity, .medium)
        for _ in 0..<12 {
            _ = machine.tick()
        }
        XCTAssertEqual(machine.presentation.mood, .idle)
    }

    func testSevereFlash() {
        var machine = KnightStateMachine()
        machine.onEvent(
            ActivityEvent(
                severity: .severe,
                ruleId: "shell.destructive",
                permission: "deny",
                blocked: true
            )
        )
        XCTAssertEqual(machine.presentation.mood, .severityFlash)
        XCTAssertEqual(machine.presentation.flashSeverity, .severe)
    }

    func testInactiveFromDoctor() {
        var machine = KnightStateMachine()
        let doctor = DoctorSnapshot(
            ok: false,
            anyInactive: true,
            agents: [AgentStatus(adapter: "codex", status: "inactive", detail: "INACTIVE")]
        )
        XCTAssertTrue(KnightStateMapper.shouldForceInactive(doctor: doctor))
        machine.setInactiveProtection(true)
        XCTAssertEqual(machine.presentation.mood, .inactive)
        // A fresh deny shows a block flash even while protection is inactive...
        machine.onEvent(
            ActivityEvent(severity: .high, permission: "deny", blocked: true)
        )
        XCTAssertEqual(machine.presentation.mood, .block)
        // ...then returns to the (still) inactive base mood (high = 8 flash + 12 block ticks).
        for _ in 0..<20 { _ = machine.tick() }
        XCTAssertEqual(machine.presentation.mood, .inactive)
    }

    func testInactiveIsSingleStillFrame() {
        var machine = KnightStateMachine()
        machine.setInactiveProtection(true)
        var frames = Set<String>()
        for _ in 0..<10 {
            let p = machine.tick()
            XCTAssertEqual(p.mood, .inactive)
            frames.insert(KnightSprite.symbolName(for: p))
        }
        XCTAssertEqual(frames, ["shield.slash"])
    }

    func testUnknownIsDistinctStillFrame() {
        var machine = KnightStateMachine()
        machine.setBaseMood(.unknown)
        var frames = Set<String>()
        for _ in 0..<10 {
            let p = machine.tick()
            XCTAssertEqual(p.mood, .unknown)
            frames.insert(KnightSprite.symbolName(for: p))
        }
        XCTAssertEqual(frames.count, 1)
        XCTAssertNotEqual(frames.first, "shield.slash")
    }

    func testSevereOverInactiveThenReturnsToInactive() {
        var machine = KnightStateMachine()
        machine.setInactiveProtection(true)
        machine.onEvent(ActivityEvent(severity: .severe, permission: "deny", blocked: true))
        XCTAssertEqual(machine.presentation.mood, .severityFlash)
        // Doctor refresh mid-flash must not cut the flash short.
        machine.setBaseMood(.inactive)
        XCTAssertEqual(machine.presentation.mood, .severityFlash)
        for _ in 0..<16 { _ = machine.tick() }
        XCTAssertEqual(machine.presentation.mood, .inactive)
    }

    func testBaseMoodMapping() {
        XCTAssertEqual(KnightStateMapper.baseMood(doctor: DoctorSnapshot(), cliMissing: false), .idle)
        XCTAssertEqual(KnightStateMapper.baseMood(doctor: DoctorSnapshot(anyInactive: true), cliMissing: false), .inactive)
        XCTAssertEqual(KnightStateMapper.baseMood(doctor: .unknownState(), cliMissing: false), .unknown)
        XCTAssertEqual(KnightStateMapper.baseMood(doctor: DoctorSnapshot(), cliMissing: true), .unknown)
    }

    func testAllowNod() {
        var machine = KnightStateMachine()
        machine.onEvent(
            ActivityEvent(severity: .harmless, permission: "allow", blocked: false)
        )
        XCTAssertEqual(machine.presentation.mood, .allow)
    }

    func testSpriteSymbolNames() {
        let idle = KnightSprite.symbolName(for: KnightPresentation(mood: .idle, frameIndex: 0))
        XCTAssertFalse(idle.isEmpty)
        let inactive = KnightSprite.symbolName(for: KnightPresentation(mood: .inactive, frameIndex: 0))
        XCTAssertEqual(inactive, "shield.slash")
    }
}
