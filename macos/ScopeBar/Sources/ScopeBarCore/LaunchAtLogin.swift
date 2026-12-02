import Foundation

/// Convenience façade over `LoginItemServing` (defaults to `SystemLoginItemService`).
@available(macOS 13.0, *)
public enum LaunchAtLogin {
    public static var service: LoginItemServing = SystemLoginItemService()

    public static var isEnabled: Bool {
        service.status.isEnabled
    }

    public static var status: LoginItemStatus {
        service.status
    }

    public static func setEnabled(_ enabled: Bool) throws {
        if enabled {
            try service.register()
        } else {
            try service.unregister()
        }
    }
}
