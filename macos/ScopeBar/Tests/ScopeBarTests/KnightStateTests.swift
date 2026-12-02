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
        machine.onEvent(
            ActivityEvent(severity: .high, permission: "deny", blocked: true)
        )
        // Stays inactive while protection gap remains.
        XCTAssertEqual(machine.presentation.mood, .inactive)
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
