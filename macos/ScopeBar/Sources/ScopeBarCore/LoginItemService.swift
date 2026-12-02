import Foundation
import ServiceManagement

/// Testable mirror of `SMAppService.Status` (macOS 13+).
public enum LoginItemStatus: Equatable, Sendable {
    case notRegistered
    case enabled
    case requiresApproval
    case notFound
    case unknown

    public var isEnabled: Bool { self == .enabled }
}

/// Wraps `SMAppService.mainApp` so unit tests never touch real login items.
public protocol LoginItemServing: AnyObject {
    var status: LoginItemStatus { get }
    func register() throws
    func unregister() throws
}

@available(macOS 13.0, *)
public enum LoginItemStatusMapper {
    public static func map(_ status: SMAppService.Status) -> LoginItemStatus {
        switch status {
        case .notRegistered: return .notRegistered
        case .enabled: return .enabled
        case .requiresApproval: return .requiresApproval
        case .notFound: return .notFound
        @unknown default: return .unknown
        }
    }
}

/// Production adapter around `SMAppService.mainApp`.
@available(macOS 13.0, *)
public final class SystemLoginItemService: LoginItemServing {
    public init() {}

    public var status: LoginItemStatus {
        LoginItemStatusMapper.map(SMAppService.mainApp.status)
    }

    public func register() throws {
        try SMAppService.mainApp.register()
    }

    public func unregister() throws {
        try SMAppService.mainApp.unregister()
    }
}

/// In-memory fake for tests (never calls ServiceManagement).
public final class FakeLoginItemService: LoginItemServing {
    public private(set) var status: LoginItemStatus
    public private(set) var registerCount = 0
    public private(set) var unregisterCount = 0
    public var registerError: Error?
    public var unregisterError: Error?

    public init(status: LoginItemStatus = .notRegistered) {
        self.status = status
    }

    public func register() throws {
        if let registerError { throw registerError }
        registerCount += 1
        status = .enabled
    }

    public func unregister() throws {
        if let unregisterError { throw unregisterError }
        unregisterCount += 1
        status = .notRegistered
    }
}

/// Applies CLI/URL launch flags against a `LoginItemServing` instance.
public enum LaunchFlagApplicator {
    /// Applies register/unregister. Returns whether the process should keep running (`!flags.quit`).
    @discardableResult
    public static func apply(_ flags: ScopeBarLaunchFlags, loginItems: LoginItemServing) -> Bool {
        // Unregister before register if both somehow appear; last write wins for exclusivity.
        if flags.unregisterLoginItem {
            try? loginItems.unregister()
        }
        if flags.registerLoginItem {
            try? loginItems.register()
        }
        return !flags.quit
    }
}
