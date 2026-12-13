import AppKit
import SwiftUI

@main
struct ScopeBarApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate
    @StateObject private var model = AppModel()

    init() {
        PixelFont.register()
        let args = CommandLine.arguments
        if let i = args.firstIndex(of: "--render-previews") {
            let dir = i + 1 < args.count ? args[i + 1] : "/tmp/scopebar-renders"
            _ = NSApplication.shared
            let code = PreviewRenderer.renderAll(to: URL(fileURLWithPath: dir, isDirectory: true))
            exit(code)
        }
    }

    var body: some Scene {
        MenuBarExtra {
            PopoverView(model: model)
        } label: {
            KnightIconView(presentation: model.knight, badgeCount: model.unacknowledgedBlocks)
                .onAppear {
                    // Label appears at launch — start data loop even before popover opens.
                    AppBootstrap.shared.model = model
                    model.start()
                }
        }
        .menuBarExtraStyle(.window)
    }
}
