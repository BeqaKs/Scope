import ServiceManagement
import XCTest
@testable import ScopeBarCore

final class LaunchContractTests: XCTestCase {

    // MARK: flag parsing

    func testParseFlagsOrderIndependentAndIgnoresUnknown() {
        let a = ScopeBarLaunchFlags.parse(arguments: [
            "/path/ScopeBar",
            ScopeBarLaunchFlags.quitArg,
            "--something-else",
            ScopeBarLaunchFlags.registerArg,
        ])
        XCTAssertTrue(a.registerLoginItem)
        XCTAssertFalse(a.unregisterLoginItem)
        XCTAssertTrue(a.quit)

        let b = ScopeBarLaunchFlags.parse(arguments: [
            ScopeBarLaunchFlags.unregisterArg,
            ScopeBarLaunchFlags.quitArg,
        ])
        XCTAssertFalse(b.registerLoginItem)
        XCTAssertTrue(b.unregisterLoginItem)
        XCTAssertTrue(b.quit)

        let empty = ScopeBarLaunchFlags.parse(arguments: ["ScopeBar", "--render-previews", "/tmp"])
        XCTAssertTrue(empty.isEmpty)
    }

    func testParseURLScheme() {
        let reg = ScopeBarLaunchFlags.parse(url: URL(string: "scopebar://register-login-item")!)
        XCTAssertEqual(reg, ScopeBarLaunchFlags(registerLoginItem: true))

        let unreg = ScopeBarLaunchFlags.parse(url: URL(string: "scopebar://unregister-login-item")!)
        XCTAssertEqual(unreg, ScopeBarLaunchFlags(unregisterLoginItem: true))

        XCTAssertNil(ScopeBarLaunchFlags.parse(url: URL(string: "scopebar://nope")!))
        XCTAssertNil(ScopeBarLaunchFlags.parse(url: URL(string: "https://example.com")!))
    }

    // MARK: login item status + applicator (fake service)

    func testStatusMapperAndApplicatorUsesFakeService() {
        XCTAssertEqual(
            LoginItemStatusMapper.map(SMAppService.Status.enabled),
            .enabled
        )
        XCTAssertEqual(
            LoginItemStatusMapper.map(SMAppService.Status.notRegistered),
            .notRegistered
        )
        XCTAssertEqual(
            LoginItemStatusMapper.map(SMAppService.Status.requiresApproval),
            .requiresApproval
        )
        XCTAssertEqual(
            LoginItemStatusMapper.map(SMAppService.Status.notFound),
            .notFound
        )

        let fake = FakeLoginItemService(status: .notRegistered)
        XCTAssertTrue(
            LaunchFlagApplicator.apply(
                ScopeBarLaunchFlags(registerLoginItem: true),
                loginItems: fake
            )
        )
        XCTAssertEqual(fake.registerCount, 1)
        XCTAssertEqual(fake.status, .enabled)
        XCTAssertTrue(fake.status.isEnabled)

        XCTAssertFalse(
            LaunchFlagApplicator.apply(
                ScopeBarLaunchFlags(unregisterLoginItem: true, quit: true),
                loginItems: fake
            )
        )
        XCTAssertEqual(fake.unregisterCount, 1)
        XCTAssertEqual(fake.status, .notRegistered)
    }

    func testLaunchAtLoginFacadeUsesInjectableService() {
        let fake = FakeLoginItemService(status: .notRegistered)
        let previous = LaunchAtLogin.service
        LaunchAtLogin.service = fake
        defer { LaunchAtLogin.service = previous }

        XCTAssertFalse(LaunchAtLogin.isEnabled)
        try? LaunchAtLogin.setEnabled(true)
        XCTAssertTrue(LaunchAtLogin.isEnabled)
        XCTAssertEqual(fake.registerCount, 1)
        try? LaunchAtLogin.setEnabled(false)
        XCTAssertFalse(LaunchAtLogin.isEnabled)
        XCTAssertEqual(fake.unregisterCount, 1)
    }

    // MARK: flag forwarding encode/decode + secondary detection

    func testFlagForwardingUserInfoAndObjectRoundTrip() {
        let flags = ScopeBarLaunchFlags(
            registerLoginItem: true,
            unregisterLoginItem: false,
            quit: true
        )
        let info = LaunchFlagBridge.userInfo(for: flags)
        XCTAssertEqual(LaunchFlagBridge.flags(from: info), flags)

        let object = LaunchFlagBridge.objectString(for: flags)
        XCTAssertEqual(object, "register=1&unregister=0&quit=1")
        XCTAssertEqual(LaunchFlagBridge.flags(fromObject: object), flags)

        // Prefer userInfo when non-empty; object used as fallback.
        XCTAssertEqual(
            LaunchFlagBridge.flags(userInfo: info, object: "register=0&unregister=1&quit=0"),
            flags
        )
        XCTAssertEqual(
            LaunchFlagBridge.flags(userInfo: nil, object: object),
            flags
        )
        XCTAssertEqual(
            LaunchFlagBridge.flags(from: nil),
            ScopeBarLaunchFlags()
        )
    }

    func testSecondaryInstanceDetection() {
        let id = LaunchFlagBridge.bundleIdentifier
        XCTAssertFalse(
            LaunchFlagBridge.isSecondaryInstance(
                runningBundleIdentifiers: [id],
                ownBundleIdentifier: id
            )
        )
        XCTAssertTrue(
            LaunchFlagBridge.isSecondaryInstance(
                runningBundleIdentifiers: [id, id],
                ownBundleIdentifier: id
            )
        )
        XCTAssertFalse(
            LaunchFlagBridge.isSecondaryInstance(
                runningBundleIdentifiers: ["com.other.app", "com.other.app"],
                ownBundleIdentifier: id
            )
        )
        XCTAssertFalse(
            LaunchFlagBridge.isSecondaryInstance(
                runningBundleIdentifiers: [id, id],
                ownBundleIdentifier: nil
            )
        )
    }

    // MARK: install.json + update hint (fake HOME via temp scope home)

    func testInstallStampParseAndUpdateHint() throws {
        let json = """
        {
          "version": "1.0.0rc1",
          "method": "brew",
          "cli": "/opt/homebrew/bin/scope",
          "app": "/Applications/ScopeBar.app",
          "updated_at": "2026-12-02T15:00:00Z"
        }
        """.data(using: .utf8)!
        let stamp = InstallStamp.parse(json: json)
        XCTAssertEqual(stamp?.version, "1.0.0rc1")
        XCTAssertEqual(stamp?.method, "brew")
        XCTAssertEqual(stamp?.cli, "/opt/homebrew/bin/scope")
        XCTAssertEqual(stamp?.app, "/Applications/ScopeBar.app")

        let dir = FileManager.default.temporaryDirectory
            .appendingPathComponent("scopebar-stamp-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: dir) }
        try json.write(to: dir.appendingPathComponent("install.json"))

        let loaded = InstallStamp.load(fromDirectory: dir)
        XCTAssertEqual(loaded?.version, "1.0.0rc1")

        XCTAssertTrue(
            VersionCompare.updateAvailable(appVersion: "1.0.0", cliVersion: "1.0.0rc1")
        )
        XCTAssertFalse(
            VersionCompare.updateAvailable(appVersion: "1.0.0rc1", cliVersion: "1.0.0rc1")
        )
        XCTAssertFalse(
            VersionCompare.updateAvailable(appVersion: "1.0.0rc1", cliVersion: nil)
        )
        XCTAssertFalse(
            VersionCompare.updateAvailable(appVersion: "", cliVersion: "1.0.0rc1")
        )
    }
}
