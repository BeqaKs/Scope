import AppKit
import Foundation

/// Observes `NSApplication.keyWindow` so MenuBarExtra window-style popovers can
/// re-run work on every open (`onAppear` only fires once while the window lives).
@MainActor
public final class PopoverPresentationMonitor {
    public typealias Handler = @MainActor () -> Void

    private var observer: NSKeyValueObservation?
    private var hadKeyWindow: Bool
    private var onPresented: Handler?

    public init() {
        hadKeyWindow = NSApplication.shared.keyWindow != nil
    }

    public func start(onPresented: @escaping Handler) {
        self.onPresented = onPresented
        guard observer == nil else { return }
        hadKeyWindow = NSApplication.shared.keyWindow != nil
        observer = NSApplication.shared.observe(\.keyWindow, options: [.new]) { [weak self] _, _ in
            Task { @MainActor in
                self?.handleKeyWindowChange()
            }
        }
        // First presentation may already be key before the observer attaches.
        handleKeyWindowChange()
    }

    public func stop() {
        observer?.invalidate()
        observer = nil
        onPresented = nil
    }

    private func handleKeyWindowChange() {
        let hasKey = NSApplication.shared.keyWindow != nil
        if PopoverPresentationAck.shouldAcknowledge(hadKeyWindow: hadKeyWindow, hasKeyWindow: hasKey) {
            onPresented?()
        }
        hadKeyWindow = hasKey
    }
}
