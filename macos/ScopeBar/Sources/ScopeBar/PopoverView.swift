import SwiftUI
import ScopeBarCore

struct PopoverView: View {
    @ObservedObject var model: AppModel
    /// Debug renders only: show a taller window to capture a fully expanded card.
    var height: CGFloat = Theme.height
    @Environment(\.snapshotMode) private var snapshotMode
    @State private var started = false
    @StateObject private var presentationMonitor = PresentationMonitorBridge()

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HeroCard(model: model)
            VStack(alignment: .leading, spacing: 8) {
                SectionLabel(text: "Last 24 hours")
                SeverityTiles(model: model)
            }
            AgentPills(model: model)
            WatchLog(model: model)
                .frame(minHeight: 0, maxHeight: .infinity, alignment: .top)
                .layoutPriority(-1)
            Dock(model: model)
        }
        .padding(16)
        .frame(width: Theme.width, height: height)
        .background(background)
        .environment(\.colorScheme, .dark)
        .onAppear {
            guard !snapshotMode else { return }
            // onAppear alone only fires once while MenuBarExtra's window stays alive.
            // Key-window nil→non-nil clears the badge on every subsequent open (D088).
            // Keep the observer for the process lifetime — onDisappear is also unreliable here.
            presentationMonitor.attach {
                model.acknowledgeBlockAlerts()
            }
            guard !started else { return }
            started = true
            model.start()
        }
    }

    @ViewBuilder
    private var background: some View {
        if snapshotMode {
            Theme.snapshotBackground
        } else {
            VibrancyBackground()
        }
    }
}

/// SwiftUI-owned wrapper around `PopoverPresentationMonitor` (key-window observe).
@MainActor
private final class PresentationMonitorBridge: ObservableObject {
    private let monitor = PopoverPresentationMonitor()

    func attach(onPresented: @escaping @MainActor () -> Void) {
        monitor.start(onPresented: onPresented)
    }

    func detach() {
        monitor.stop()
    }
}
