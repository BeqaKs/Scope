import AppKit
import SwiftUI
import ScopeBarCore

// MARK: severity tiles

struct SeverityTiles: View {
    @ObservedObject var model: AppModel

    var body: some View {
        HStack(spacing: 8) {
            ForEach(Severity.allCases, id: \.self) { sev in
                SeverityTile(
                    severity: sev,
                    count: model.counts24h.value(sev),
                    active: model.severityFilter.contains(sev)
                ) { model.toggleFilter(sev) }
            }
        }
    }
}

extension SeverityCounts {
    func value(_ s: Severity) -> Int {
        switch s {
        case .harmless: return harmless
        case .medium: return medium
        case .high: return high
        case .severe: return severe
        }
    }
}

struct SeverityTile: View {
    var severity: Severity
    var count: Int
    var active: Bool
    var action: () -> Void

    private var color: Color { Theme.severity(severity) }

    var body: some View {
        Button(action: action) {
            VStack(alignment: .leading, spacing: 8) {
                HStack(alignment: .top, spacing: 0) {
                    numeral
                    Spacer(minLength: 0)
                    if !active {
                        Image(systemName: "eye.slash")
                            .font(.system(size: 10, weight: .medium))
                            .foregroundStyle(Theme.textTertiary)
                    }
                }
                Text(Theme.severityName(severity))
                    .font(.system(size: 11, weight: .medium))
                    .foregroundStyle(active ? color : Theme.textTertiary)
                    .lineLimit(1)
            }
            .padding(.horizontal, 8)
            .padding(.vertical, 8)
            .frame(maxWidth: .infinity, minHeight: 56, alignment: .leading)
            .background(NotchedRect(step: 2).fill(active ? color.opacity(0.12) : Color.white.opacity(0.03)))
            .overlay(NotchedRect(step: 2).stroke(active ? color.opacity(0.45) : Theme.hairline, lineWidth: 1))
            .opacity(count == 0 ? 0.5 : 1)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .help(active ? "Hide \(Theme.severityName(severity).lowercased()) events" : "Show \(Theme.severityName(severity).lowercased()) events")
        .accessibilityLabel("\(Theme.severityName(severity)), \(count) in 24 hours, \(active ? "shown" : "hidden")")
    }

    private var numeral: some View {
        RollingPixelNumber(value: count, color: active ? Theme.textPrimary : Theme.textSecondary)
    }
}

// MARK: agents

/// Collapsible 1-row agents summary (default collapsed) that expands into a 2-column grid.
struct AgentPills: View {
    @ObservedObject var model: AppModel
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private let expandedColumns = [
        GridItem(.flexible(minimum: 120), spacing: 8, alignment: .leading),
        GridItem(.flexible(minimum: 120), spacing: 8, alignment: .leading),
    ]

    private var summary: AgentsBarSummary { model.agentsSummary }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Button {
                model.toggleAgentsExpanded()
            } label: {
                collapsedRow
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .help(model.agentsExpanded ? "Collapse agents" : "Expand agents")
            .accessibilityLabel(accessibilityLabel)
            .accessibilityHint("Shows or hides the full agent list")

            if model.agentsExpanded {
                LazyVGrid(columns: expandedColumns, alignment: .leading, spacing: 8) {
                    ForEach(summary.expandedRows, id: \.adapter) { agent in
                        HStack(spacing: 6) {
                            Rectangle().fill(color(agent.status)).frame(width: 6, height: 6)
                            Text(EventHumanizer.agentName(agent.adapter))
                                .font(.system(size: 12, weight: .medium))
                                .foregroundStyle(Theme.textPrimary)
                                .lineLimit(1)
                                .minimumScaleFactor(0.85)
                        }
                        .padding(.horizontal, 10)
                        .frame(maxWidth: .infinity, minHeight: 24, alignment: .leading)
                        .background(Capsule().fill(Color.white.opacity(0.05)))
                        .overlay(Capsule().stroke(Theme.cardStroke, lineWidth: 1))
                        .help(agent.detail.isEmpty ? agent.status : agent.detail)
                    }
                }
                .transition(.opacity.combined(with: .move(edge: .top)))

                ForEach(model.agentNotes, id: \.adapter) { agent in
                    if let note = EventHumanizer.fixNote(for: agent) {
                        HStack(alignment: .firstTextBaseline, spacing: 6) {
                            Rectangle().fill(color(agent.status)).frame(width: 4, height: 4)
                                .alignmentGuide(.firstTextBaseline) { d in d[.bottom] + 3 }
                            CommandText.make(note, size: 11)
                                .font(.system(size: 11))
                                .foregroundStyle(Theme.textSecondary)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        .help(agent.detail)
                    }
                }
            }
        }
        .animation(reduceMotion ? nil : .easeInOut(duration: 0.2), value: model.agentsExpanded)
    }

    private var collapsedRow: some View {
        HStack(spacing: 8) {
            if summary.allProtected {
                Rectangle().fill(Theme.ok).frame(width: 6, height: 6)
                Text(summary.healthyCaption)
                    .font(.system(size: 12, weight: .medium))
                    .foregroundStyle(Theme.textPrimary)
                    .monospacedDigit()
                    .lineLimit(1)
            } else if summary.problemAgents.isEmpty {
                Rectangle().fill(Theme.neutral).frame(width: 6, height: 6)
                Text("Agents · \(summary.ratioCaption)")
                    .font(.system(size: 12, weight: .medium))
                    .foregroundStyle(Theme.textPrimary)
                    .monospacedDigit()
                    .lineLimit(1)
            } else {
                HStack(spacing: 6) {
                    ForEach(summary.inlineProblems, id: \.adapter) { agent in
                        problemPill(agent)
                    }
                    if summary.moreProblemCount > 0 {
                        Text("+\(summary.moreProblemCount) more")
                            .font(.system(size: 11, weight: .medium))
                            .foregroundStyle(Theme.textSecondary)
                            .lineLimit(1)
                    }
                }
                if let remainder = summary.protectedRemainderCaption {
                    Text(remainder)
                        .font(.system(size: 11, weight: .medium))
                        .foregroundStyle(Theme.textTertiary)
                        .monospacedDigit()
                        .lineLimit(1)
                }
            }
            Spacer(minLength: 4)
            Image(systemName: model.agentsExpanded ? "chevron.up" : "chevron.down")
                .font(.system(size: 10, weight: .semibold))
                .foregroundStyle(Theme.textTertiary)
        }
        .padding(.horizontal, 10)
        .frame(maxWidth: .infinity, minHeight: 32, maxHeight: 34, alignment: .leading)
        .background(
            RoundedRectangle(cornerRadius: 8, style: .continuous)
                .fill(Color.white.opacity(0.05))
        )
        .overlay(
            RoundedRectangle(cornerRadius: 8, style: .continuous)
                .stroke(Theme.cardStroke, lineWidth: 1)
        )
    }

    private func problemPill(_ agent: AgentStatus) -> some View {
        HStack(spacing: 4) {
            Circle().fill(color(agent.status)).frame(width: 6, height: 6)
            Text(EventHumanizer.agentName(agent.adapter))
                .font(.system(size: 11, weight: .semibold))
                .foregroundStyle(Theme.textPrimary)
                .lineLimit(1)
        }
        .padding(.horizontal, 8)
        .frame(height: 22)
        .background(Capsule().fill(color(agent.status).opacity(0.16)))
        .overlay(Capsule().stroke(color(agent.status).opacity(0.35), lineWidth: 1))
        .help(agent.detail.isEmpty ? agent.status : agent.detail)
    }

    private var accessibilityLabel: String {
        if summary.allProtected {
            return summary.healthyCaption
        }
        let names = summary.problemAgents.map { EventHumanizer.agentName($0.adapter) }.joined(separator: ", ")
        return "Agents exposed: \(names). \(summary.protectedCount) of \(summary.totalCount) protected"
    }

    private func color(_ status: String) -> Color {
        switch status {
        case "ok": return Theme.ok
        case "inactive": return Theme.warn
        case "failed": return Theme.danger
        default: return Theme.neutral
        }
    }
}

// MARK: watch log

struct WatchLog: View {
    @ObservedObject var model: AppModel
    @Environment(\.snapshotMode) private var snapshotMode
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 8) {
                SectionLabel(text: "Watch log")
                Text("24H")
                    .font(PixelFont.font(11, .semibold))
                    .foregroundStyle(Theme.textTertiary.opacity(0.7))
                Spacer()
                if model.followerLive {
                    HStack(spacing: 4) {
                        Rectangle().fill(Theme.ok).frame(width: 6, height: 6)
                        Text("LIVE")
                            .font(PixelFont.font(11, .semibold))
                            .foregroundStyle(Theme.ok)
                    }
                    .help("Following \(EventHumanizer.abbreviate(path: ScopeCLI.defaultLogURL().path))")
                }
            }
            if snapshotMode {
                rows
                    .frame(minHeight: 0, maxHeight: .infinity, alignment: .top)
                    .clipped()
            } else {
                ScrollViewReader { proxy in
                    ScrollView(.vertical, showsIndicators: false) { rows }
                        .onChange(of: model.expandedID) { id in
                            guard let id else { return }
                            withAnimation(reduceMotion ? nil : .easeOut(duration: 0.2)) {
                                proxy.scrollTo(id, anchor: .top)
                            }
                        }
                }
            }
        }
    }

    private var rows: some View {
        LazyVStack(alignment: .leading, spacing: 4) {
            if model.watchRows.isEmpty {
                Text(emptyText)
                    .font(.system(size: 12))
                    .foregroundStyle(Theme.textTertiary)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.vertical, 16)
            }
            ForEach(model.watchRows) { row in
                EventCard(model: model, row: row, expanded: model.expandedID == row.id)
                    .id(row.id)
                    .transition(reduceMotion ? .opacity : .move(edge: .top).combined(with: .opacity))
            }
        }
    }

    private var emptyText: String {
        model.severityFilter.isEmpty ? "All severities hidden. Tap a tile above to show them."
            : "Nothing in the last 24 hours at this level."
    }
}

struct EventCard: View {
    @ObservedObject var model: AppModel
    var row: CollapsedEvent
    var expanded: Bool

    private var event: ActivityEvent { row.event }
    private var color: Color { Theme.severity(event.severity) }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Button {
                model.toggleExpanded(row.id)
            } label: {
                summary.contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            if expanded {
                detail
                    .padding(.top, 8)
                    .transition(.opacity)
            }
        }
        .padding(8)
        .background(RoundedRectangle(cornerRadius: 6).fill(expanded ? Color.white.opacity(0.07) : Color.white.opacity(0.035)))
        .overlay(RoundedRectangle(cornerRadius: 6).stroke(expanded ? Theme.cardStroke : Color.clear, lineWidth: 1))
    }

    private var summary: some View {
        HStack(alignment: .top, spacing: 8) {
            PixelIconView(kind: EventHumanizer.kind(of: event), color: color)
                .frame(width: 24, height: 24)
                .background(RoundedRectangle(cornerRadius: 4).fill(color.opacity(0.14)))
            VStack(alignment: .leading, spacing: 2) {
                HStack(alignment: .firstTextBaseline, spacing: 6) {
                    Text(EventHumanizer.title(for: event))
                        .font(.system(size: 12, weight: .semibold))
                        .foregroundStyle(Theme.textPrimary)
                        .lineLimit(1)
                    Spacer(minLength: 4)
                    if row.count > 1 {
                        Text("×\(row.count)")
                            .font(PixelFont.font(11, .semibold))
                            .foregroundStyle(Theme.textSecondary)
                    }
                    SeverityBadge(severity: event.severity)
                }
                if let target = targetText {
                    Text(target)
                        .font(.system(size: 11, design: .monospaced))
                        .foregroundStyle(Theme.textSecondary)
                        .lineLimit(1)
                }
                Text(metaText)
                    .font(.system(size: 11))
                    .foregroundStyle(Theme.textTertiary)
                    .lineLimit(1)
            }
        }
    }

    private var targetText: String? {
        if let path = event.path, !path.isEmpty {
            return EventHumanizer.middleTruncate(EventHumanizer.abbreviate(path: path, home: model.home), max: 42)
        }
        if let cmd = event.command, !cmd.isEmpty {
            return EventHumanizer.middleTruncate(EventHumanizer.abbreviate(path: cmd, home: model.home)
                .replacingOccurrences(of: model.home + "/", with: "~/"), max: 42)
        }
        return nil
    }

    private var metaText: String {
        let agent = EventHumanizer.agentName(event.adapter)
        let rel = EventHumanizer.relativeTime(from: EventHumanizer.date(from: event.ts), now: model.now)
        return rel.isEmpty ? agent : "\(agent) · \(rel)"
    }

    private var detail: some View {
        VStack(alignment: .leading, spacing: 8) {
            Rectangle().fill(Theme.hairline).frame(height: 1)
            Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 8, verticalSpacing: 4) {
                detailRow("When", whenText)
                detailRow("Action", EventHumanizer.actionLabel(for: event))
                detailRow("Rule", event.ruleId ?? event.type ?? "—", mono: true)
                detailRow("Why", (event.reason ?? "—").replacingOccurrences(of: model.home + "/", with: "~/"))
                if let path = event.path, !path.isEmpty {
                    detailRow("Path", EventHumanizer.abbreviate(path: path, home: model.home), mono: true)
                } else if let cmd = event.command, !cmd.isEmpty {
                    detailRow("Command", cmd, mono: true)
                }
            }
            HStack(spacing: 8) {
                if let path = event.path, !path.isEmpty {
                    SmallButton(title: "Copy path", symbol: "doc.on.doc") { model.copy(path) }
                    SmallButton(title: "Reveal", symbol: "arrow.up.forward.square") { model.reveal(path) }
                        .disabled(!FileManager.default.fileExists(atPath: path))
                }
                SmallButton(title: "Open in watch", symbol: "terminal") { model.openWatchInTerminal() }
                Spacer(minLength: 0)
            }
        }
    }

    private var whenText: String {
        guard let date = EventHumanizer.date(from: event.ts) else { return event.ts ?? "—" }
        let f = DateFormatter()
        f.dateFormat = Calendar.current.isDate(date, inSameDayAs: model.now) ? "HH:mm:ss" : "MMM d, HH:mm:ss"
        let rel = EventHumanizer.relativeTime(from: date, now: model.now)
        return "\(f.string(from: date)) · \(rel)"
    }

    @ViewBuilder
    private func detailRow(_ label: String, _ value: String, mono: Bool = false) -> some View {
        GridRow {
            Text(label)
                .font(.system(size: 11))
                .foregroundStyle(Theme.textTertiary)
                .frame(width: 56, alignment: .leading)
            Text(value)
                .font(mono ? .system(size: 11, design: .monospaced) : .system(size: 11))
                .foregroundStyle(Theme.textPrimary)
                .textSelection(.enabled)
                .fixedSize(horizontal: false, vertical: true)
        }
    }
}

struct SeverityBadge: View {
    var severity: Severity

    var body: some View {
        Text(Theme.severityName(severity).uppercased())
            .font(PixelFont.font(10, .semibold))
            .foregroundStyle(Theme.severity(severity))
            .padding(.horizontal, 4)
            .frame(height: 16)
            .background(NotchedRect(step: 1).fill(Theme.severity(severity).opacity(0.14)))
            .fixedSize()
    }
}

struct SmallButton: View {
    var title: String
    var symbol: String
    var action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: 4) {
                Image(systemName: symbol).font(.system(size: 10, weight: .medium))
                Text(title).font(.system(size: 11, weight: .medium))
            }
            .foregroundStyle(Theme.textPrimary)
            .padding(.horizontal, 8)
            .frame(height: 22)
            .background(RoundedRectangle(cornerRadius: 5).fill(Color.white.opacity(0.08)))
        }
        .buttonStyle(.plain)
    }
}

// MARK: dock

struct Dock: View {
    @ObservedObject var model: AppModel
    @Environment(\.snapshotMode) private var snapshotMode

    private var needsDoctor: Bool {
        switch model.hero {
        case .unknown, .inactive: return true
        default: return false
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            if model.updateAvailable {
                Text("Update available — run brew upgrade")
                    .font(.system(size: 11))
                    .foregroundStyle(Theme.textTertiary)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .accessibilityLabel("Update available. Run brew upgrade.")
            }

            HStack(spacing: 4) {
                Button {
                    needsDoctor ? model.runDoctor() : model.openWatchInTerminal()
                } label: {
                    HStack(spacing: 8) {
                        Text(needsDoctor ? "Run doctor" : "Open Watch")
                            .font(.system(size: 12, weight: .semibold))
                        if !needsDoctor {
                            Text("⌘W")
                                .font(.system(size: 11, weight: .medium))
                                .foregroundStyle(Color.white.opacity(0.6))
                        }
                    }
                    .foregroundStyle(.white)
                    .padding(.horizontal, 14)
                    .frame(height: 32)
                    .background(Capsule().fill(Theme.primary))
                }
                .buttonStyle(.plain)
                .keyboardShortcut(needsDoctor ? "d" : "w", modifiers: .command)

                Spacer(minLength: 4)

                DockIcon(symbol: model.notificationsPaused ? "bell.slash" : "bell",
                         help: model.notificationsPaused ? "Resume notifications" : "Pause notifications",
                         active: model.notificationsPaused) { model.togglePauseNotifications() }
                DockIcon(symbol: "folder", help: "Open logs folder") { model.openLogsFolder() }
                if needsDoctor {
                    DockIcon(symbol: "terminal", help: "Open scope watch") { model.openWatchInTerminal() }
                } else {
                    DockIcon(symbol: "checkmark.shield", help: "Run doctor") { model.runDoctor() }
                }
                if snapshotMode {
                    DockIcon(symbol: "ellipsis", help: "More") {}
                } else {
                    Menu {
                        Toggle("Start at login", isOn: Binding(
                            get: { model.launchAtLogin },
                            set: { _ in model.toggleLaunchAtLogin() }
                        ))
                        Divider()
                        Button("Quit Scope Guard") { NSApplication.shared.terminate(nil) }
                            .keyboardShortcut("q")
                    } label: {
                        Image(systemName: "ellipsis")
                            .font(.system(size: 13, weight: .medium))
                            .foregroundStyle(Theme.textSecondary)
                            .frame(width: 32, height: 32)
                            .contentShape(Rectangle())
                    }
                    .menuStyle(.borderlessButton)
                    .menuIndicator(.hidden)
                    .fixedSize()
                    .help("More")
                }
            }
            .padding(4)
            .background(Capsule().fill(Color.white.opacity(0.06)))
            .overlay(Capsule().stroke(Theme.cardStroke, lineWidth: 1))
        }
    }
}

struct DockIcon: View {
    var symbol: String
    var help: String
    var active: Bool = false
    var action: () -> Void

    var body: some View {
        Button(action: action) {
            Image(systemName: symbol)
                .font(.system(size: 13, weight: .medium))
                .foregroundStyle(active ? Theme.warn : Theme.textSecondary)
                .frame(width: 32, height: 32)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .help(help)
        .accessibilityLabel(help)
    }
}
