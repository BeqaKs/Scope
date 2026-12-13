import XCTest
@testable import ScopeBarCore

final class BlockAlertCoalescerTests: XCTestCase {
    private func severe(
        adapter: String = "cursor",
        rule: String = "shell.destructive",
        command: String = "rm -rf /tmp/build"
    ) -> ActivityEvent {
        ActivityEvent(
            adapter: adapter,
            severity: .severe,
            ruleId: rule,
            reason: command,
            command: command,
            permission: "deny",
            blocked: true
        )
    }

    func testDedupeIdenticalWithinWindow() {
        var state = BlockAlertCoalescer.State()
        let t0 = Date(timeIntervalSince1970: 1_000)
        let first = BlockAlertCoalescer.consider(severe(), state: &state, now: t0)
        XCTAssertEqual(first.kind, .post)
        XCTAssertEqual(state.count, 1)
        XCTAssertTrue(first.fallbackBanner)

        let dupAt = t0.addingTimeInterval(BlockAlertCoalescer.dedupeWindow - 0.1)
        let dup = BlockAlertCoalescer.consider(severe(), state: &state, now: dupAt)
        XCTAssertEqual(dup.kind, .deduped)
        XCTAssertEqual(state.count, 1)

        // Sliding window: count again only after quiet for a full dedupe window.
        let after = BlockAlertCoalescer.consider(
            severe(),
            state: &state,
            now: dupAt.addingTimeInterval(BlockAlertCoalescer.dedupeWindow + 0.1)
        )
        XCTAssertEqual(after.kind, .post)
        XCTAssertEqual(state.count, 2)
    }

    func testDifferentRuleOrAgentIncrements() {
        var state = BlockAlertCoalescer.State()
        let t0 = Date(timeIntervalSince1970: 2_000)
        _ = BlockAlertCoalescer.consider(severe(), state: &state, now: t0)
        let otherRule = BlockAlertCoalescer.consider(
            ActivityEvent(
                adapter: "cursor",
                severity: .high,
                ruleId: "fs.protected",
                path: "/Users/b/.ssh/id_rsa",
                permission: "deny",
                blocked: true
            ),
            state: &state,
            now: t0.addingTimeInterval(0.1)
        )
        XCTAssertEqual(otherRule.kind, .post)
        XCTAssertEqual(state.count, 2)
        XCTAssertTrue(otherRule.body.contains("id_rsa"))
        XCTAssertTrue(otherRule.fallbackBanner)

        let otherAgent = BlockAlertCoalescer.consider(
            ActivityEvent(
                adapter: "copilot",
                severity: .high,
                ruleId: "fs.protected",
                path: "/Users/b/.ssh/id_rsa",
                permission: "deny",
                blocked: true
            ),
            state: &state,
            now: t0.addingTimeInterval(0.2)
        )
        XCTAssertEqual(state.count, 3)
        XCTAssertTrue(otherAgent.body.contains("Copilot"))
        XCTAssertTrue(otherAgent.fallbackBanner)
    }

    func testMessageCopyAndAcknowledge() {
        var state = BlockAlertCoalescer.State()
        let d = BlockAlertCoalescer.consider(severe(command: "rm -rf /"), state: &state)
        XCTAssertEqual(d.title, "Scope Guard — severe")
        XCTAssertEqual(d.body, "Scope blocked 1 action; latest: rm -rf / (Cursor)")
        BlockAlertCoalescer.acknowledge(&state)
        XCTAssertEqual(state.count, 0)
        XCTAssertFalse(state.hasUnacknowledged)
    }

    func testIgnoresMediumAndPaused() {
        var state = BlockAlertCoalescer.State()
        let medium = BlockAlertCoalescer.consider(
            ActivityEvent(severity: .medium, blocked: true),
            state: &state
        )
        XCTAssertEqual(medium.kind, .ignore)
        XCTAssertEqual(state.count, 0)
        // MEDIUM never posts a banner — only high/severe (confirmed; do not change).
        let paused = BlockAlertCoalescer.consider(severe(), state: &state, paused: true)
        XCTAssertEqual(paused.kind, .ignore)
    }

    func testStableNotificationIdMatchesPython() {
        XCTAssertEqual(BlockAlertCoalescer.stableNotificationId, "com.beqaks.scope.guard.blocked")
    }

    func testPopoverAckFiresOnEveryKeyWindowPresentation() {
        // Simulates MenuBarExtra: onAppear once, then open/close via keyWindow.
        XCTAssertTrue(PopoverPresentationAck.shouldAcknowledge(hadKeyWindow: false, hasKeyWindow: true))
        XCTAssertFalse(PopoverPresentationAck.shouldAcknowledge(hadKeyWindow: true, hasKeyWindow: true))
        XCTAssertFalse(PopoverPresentationAck.shouldAcknowledge(hadKeyWindow: true, hasKeyWindow: false))
        XCTAssertTrue(PopoverPresentationAck.shouldAcknowledge(hadKeyWindow: false, hasKeyWindow: true))

        var state = BlockAlertCoalescer.State()
        _ = BlockAlertCoalescer.consider(severe(), state: &state)
        XCTAssertEqual(state.count, 1)
        BlockAlertCoalescer.acknowledge(&state)
        XCTAssertEqual(state.count, 0)
        _ = BlockAlertCoalescer.consider(severe(command: "curl evil"), state: &state)
        XCTAssertEqual(state.count, 1)
        // Second presentation (nil→key) acknowledges again.
        if PopoverPresentationAck.shouldAcknowledge(hadKeyWindow: false, hasKeyWindow: true) {
            BlockAlertCoalescer.acknowledge(&state)
        }
        XCTAssertEqual(state.count, 0)
    }
}
