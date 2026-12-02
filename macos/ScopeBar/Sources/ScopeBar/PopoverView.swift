import AppKit
import SwiftUI
import ScopeBarCore

struct PopoverView: View {
    @ObservedObject var model: AppModel
    @State private var started = false

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            header
            countsRow
            Divider()
            agentStatus
            Divider()
            eventsList
            Divider()
            actions
        }
        .padding(12)
        .frame(width: 360, height: 480)
        .onAppear {
            guard !started else { return }
            started = true
            model.start()
        }
    }

    private var header: some View {
        HStack {
            KnightIconView(presentation: model.knight)
            VStack(alignment: .leading, spacing: 2) {
                Text("Scope Guard")
                    .font(.headline)
                Text(model.cliMissing ? "scope CLI missing — install / PATH" : "Local · read-only")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                if !model.cliMissing, model.doctor.unknown {
                    Text(model.doctor.hint ?? DoctorSnapshot.cliTooOldHint)
                        .font(.caption)
                        .foregroundStyle(.orange)
                        .lineLimit(2)
                }
            }
            Spacer()
        }
    }

    private var countsRow: some View {
        HStack(spacing: 8) {
            countChip("H", model.counts.harmless, .secondary)
            countChip("M", model.counts.medium, Color(red: 0.83, green: 0.63, blue: 0.09))
            countChip("Hi", model.counts.high, Color(red: 0.83, green: 0.33, blue: 0.0))
            countChip("S", model.counts.severe, Color(red: 0.75, green: 0.22, blue: 0.17))
            Spacer()
        }
    }

    private func countChip(_ label: String, _ value: Int, _ color: Color) -> some View {
        Text("\(label):\(value)")
            .font(.caption.monospacedDigit())
            .padding(.horizontal, 6)
            .padding(.vertical, 2)
            .background(color.opacity(0.15))
            .clipShape(RoundedRectangle(cornerRadius: 4))
    }

    private var agentStatus: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text("Agents")
                .font(.subheadline.weight(.semibold))
            ForEach(model.doctor.agents, id: \.adapter) { agent in
                HStack {
                    Text(agent.adapter)
                    Spacer()
                    Text(agent.status.uppercased())
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(agentColor(agent.status))
                }
                if !agent.detail.isEmpty {
                    Text(agent.detail)
                        .font(.caption2)
                        .foregroundStyle(.secondary)
                        .lineLimit(2)
                }
            }
            if model.doctor.agents.isEmpty {
                Text(model.doctor.unknown ? "Protection status unknown" : "No doctor data yet")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
        }
    }

    private func agentColor(_ status: String) -> Color {
        switch status {
        case "ok": return .green
        case "inactive": return .orange
        case "failed": return .red
        default: return .secondary
        }
    }

    private var eventsList: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text(model.recentHeader)
                    .font(.subheadline.weight(.semibold))
                Spacer()
                Toggle("harmless", isOn: $model.showHarmless)
                    .toggleStyle(.checkbox)
                    .font(.caption)
            }
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 8) {
                    ForEach(Array(model.groupedEvents.enumerated()), id: \.offset) { _, group in
                        Text(group.0.rawValue.uppercased())
                            .font(.caption.weight(.bold))
                            .foregroundStyle(.secondary)
                        ForEach(Array(group.1.enumerated()), id: \.offset) { _, event in
                            VStack(alignment: .leading, spacing: 2) {
                                Text("\(event.adapter ?? "?") · \(event.ruleId ?? event.type ?? "?")")
                                    .font(.caption.weight(.semibold))
                                Text(event.reason ?? event.path ?? event.command ?? "")
                                    .font(.caption2)
                                    .foregroundStyle(.secondary)
                                    .lineLimit(2)
                            }
                        }
                    }
                    if model.groupedEvents.isEmpty {
                        Text(model.showHarmless ? "No events yet" : "No medium/high/severe events yet")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                }
            }
        }
        .frame(maxHeight: 200)
    }

    private var actions: some View {
        VStack(spacing: 6) {
            Button("Open scope watch") { model.openWatchInTerminal() }
            Button(model.notificationsPaused ? "Resume notifications" : "Pause notifications") {
                model.togglePauseNotifications()
            }
            Button("Open logs folder") { model.openLogsFolder() }
            Button("Run doctor") { model.runDoctor() }
            Toggle("Launch at login", isOn: Binding(
                get: { model.launchAtLogin },
                set: { _ in model.toggleLaunchAtLogin() }
            ))
            .toggleStyle(.checkbox)
            Button("Quit Scope Guard") {
                NSApplication.shared.terminate(nil)
            }
        }
        .buttonStyle(.borderless)
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}
