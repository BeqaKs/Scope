import SwiftUI
import ScopeBarCore

struct PopoverView: View {
    @ObservedObject var model: AppModel
    /// Debug renders only: show a taller window to capture a fully expanded card.
    var height: CGFloat = Theme.height
    @Environment(\.snapshotMode) private var snapshotMode
    @State private var started = false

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
            if !snapshotMode {
                // Opening the popover acknowledges the coalesced block alert (D088).
                model.acknowledgeBlockAlerts()
            }
            guard !snapshotMode, !started else { return }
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
