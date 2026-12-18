import AppKit
import Foundation
import SwiftUI
import ScopeBarCore

@MainActor
final class AppModel: ObservableObject {
    @Published var events: [ActivityEvent] = []
    @Published var doctor = DoctorSnapshot()
    @Published var knight = KnightPresentation()
    @Published var notificationsPaused = false
    @Published var cliMissing = false
    @Published var launchAtLogin = false
    @Published var updateAvailable = false
    @Published var stampedCLIVersion: String?
    @Published var severityFilter: Set<Severity> = [.medium, .high, .severe]
    @Published var expandedID: String?
    /// Agents summary bar starts collapsed so Watch Log keeps vertical room.
    @Published var agentsExpanded = false
    @Published var followerLive = false
    @Published var now = Date()
    /// Last fresh high/severe event (drives the alert hero copy).
    @Published var alertEvent: ActivityEvent?
    /// Increments on each fresh high/severe event (drives the hero shake).
    @Published var alertPulse = 0
    /// Unacknowledged coalesced high/severe blocks (menu-bar badge until cleared).
    @Published var unacknowledgedBlocks = 0

    let home: String
    private var machine = KnightStateMachine()
    private var follower: ActivityFollower?
    private let notifier = AlertNotifier()
    private var knightTimer: Timer?
    private var doctorTimer: Timer?
    private var clockTimer: Timer?
    private let maxEvents = 1000
    private var started = false

    init(home: String = NSHomeDirectory()) {
        self.home = home
    }

    func start() {
        guard !started else { return }
        started = true
        AppBootstrap.shared.model = self
        notifier.setStateHandler { [weak self] state in
            Task { @MainActor in
                self?.unacknowledgedBlocks = state.count
            }
        }
        notifier.configure()
        refreshInstallMetadata()
        cliMissing = ScopeCLI.resolveBinary() == nil
        refreshDoctor()
        let log = ScopeCLI.defaultLogURL()
        ingest(JSONLParser.parseFile(at: log, limit: maxEvents), notify: false)
        let follower = ActivityFollower(url: log)
        self.follower = follower
        follower.start { [weak self] newEvents in
            Task { @MainActor in
                self?.ingest(newEvents, notify: true)
            }
        }
        followerLive = true
        // Knight timer only runs during overlay flash/decay; resting moods are static.
        syncKnightAnimationTimer()
        // `scope doctor --json` runs a live hook probe that is itself logged, so poll gently.
        doctorTimer = Timer.scheduledTimer(withTimeInterval: 300, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.refreshDoctor() }
        }
        clockTimer = Timer.scheduledTimer(withTimeInterval: 30, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.now = Date() }
        }
        syncLaunchAtLoginFromService()
    }

    func stop() {
        follower?.stop()
        followerLive = false
        knightTimer?.invalidate()
        knightTimer = nil
        doctorTimer?.invalidate()
        clockTimer?.invalidate()
    }

    // MARK: derived

    var hero: HeroStatus {
        HeroStatus.compute(presentation: knight, baseMood: machine.baseMood, doctor: doctor, cliMissing: cliMissing)
    }

    private var events24h: [ActivityEvent] {
        let cutoff = now.addingTimeInterval(-86_400)
        return events.filter { event in
            guard let date = EventHumanizer.date(from: event.ts) else { return true }
            return date >= cutoff
        }
    }

    var counts24h: SeverityCounts {
        var c = SeverityCounts()
        for e in events24h { c.add(e.severity) }
        return c
    }

    var blocked24h: Int {
        events24h.filter { $0.blocked }.count
    }

    var watchRows: [CollapsedEvent] {
        let visible = events24h.reversed().filter { severityFilter.contains($0.severity) }
        return Array(EventCollapser.collapse(Array(visible)).prefix(40))
    }

    /// Every agent reported by `scope doctor --json` (full adapter set from the CLI).
    var agentRows: [AgentStatus] {
        HeroStatus.agentRows(from: doctor)
    }

    var agentsSummary: AgentsBarSummary {
        AgentsBarSummary(rows: agentRows)
    }

    /// Fix notes under the expanded grid: skip the one the hero already shows, and skip "unknown"
    /// (the hero explains that once).
    var agentNotes: [AgentStatus] {
        guard agentsExpanded, !doctor.unknown, !cliMissing else { return [] }
        let bad = agentsSummary.problemAgents
        if case .inactive = hero, let first = bad.first {
            return bad.filter { $0.adapter != first.adapter }
        }
        return bad
    }

    func toggleAgentsExpanded() {
        withAnimation(.easeInOut(duration: 0.2)) {
            agentsExpanded.toggle()
        }
    }

    // MARK: actions

    func refreshDoctor() {
        let snap = ScopeCLI.doctorJSON()
        doctor = snap
        cliMissing = ScopeCLI.resolveBinary() == nil
        machine.setBaseMood(KnightStateMapper.baseMood(doctor: snap, cliMissing: cliMissing))
        knight = machine.presentation
        syncKnightAnimationTimer()
    }

    func toggleFilter(_ s: Severity) {
        if severityFilter.contains(s) { severityFilter.remove(s) } else { severityFilter.insert(s) }
    }

    func toggleExpanded(_ id: String) {
        withAnimation(.easeOut(duration: 0.15)) {
            expandedID = expandedID == id ? nil : id
        }
    }

    func togglePauseNotifications() {
        notificationsPaused.toggle()
        notifier.setPaused(notificationsPaused)
    }

    /// Clear the coalesced block alert (open popover / notification click).
    func acknowledgeBlockAlerts() {
        notifier.acknowledge()
        unacknowledgedBlocks = 0
    }

    func copy(_ text: String) {
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(text, forType: .string)
    }

    func reveal(_ path: String) {
        let url = URL(fileURLWithPath: path)
        guard FileManager.default.fileExists(atPath: url.path) else { return }
        NSWorkspace.shared.activateFileViewerSelecting([url])
    }

    func openWatchInTerminal() {
        let script = """
        tell application "Terminal"
          activate
          do script "scope watch"
        end tell
        """
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/osascript")
        process.arguments = ["-e", script]
        try? process.run()
    }

    func openLogsFolder() {
        NSWorkspace.shared.open(ScopeCLI.defaultLogsDirectory())
    }

    func runDoctor() {
        refreshDoctor()
    }

    func syncLaunchAtLoginFromService() {
        launchAtLogin = LaunchAtLogin.isEnabled
    }

    func refreshInstallMetadata() {
        stampedCLIVersion = ScopeCLI.stampedCLIVersion()
        updateAvailable = VersionCompare.updateAvailable(
            appVersion: VersionCompare.bundleShortVersion,
            cliVersion: stampedCLIVersion
        )
    }

    func toggleLaunchAtLogin() {
        do {
            try LaunchAtLogin.setEnabled(!LaunchAtLogin.isEnabled)
            syncLaunchAtLoginFromService()
        } catch {
            // Leave toggle unchanged on failure (permissions / unsigned).
        }
    }

    // MARK: ingest

    private func ingest(_ newEvents: [ActivityEvent], notify: Bool) {
        guard !newEvents.isEmpty else { return }
        let apply = {
            self.events.append(contentsOf: newEvents)
            if self.events.count > self.maxEvents {
                self.events = Array(self.events.suffix(self.maxEvents))
            }
        }
        if notify, !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion {
            withAnimation(.easeOut(duration: 0.25)) { apply() }
        } else {
            apply()
        }
        // Replayed history only fills the list/counts; only fresh events animate/notify.
        if notify {
            now = Date()
            for event in newEvents {
                machine.onEvent(event)
                notifier.consider(event)
                if event.severity >= .high {
                    alertEvent = event
                    alertPulse += 1
                }
            }
        }
        knight = machine.presentation
        syncKnightAnimationTimer()
    }

    private func tickKnight() {
        knight = machine.tick()
        syncKnightAnimationTimer()
    }

    /// Runs the 0.35s knight tick only while an overlay is decaying; invalidated at rest.
    private func syncKnightAnimationTimer() {
        if machine.isAnimating {
            guard knightTimer == nil else { return }
            knightTimer = Timer.scheduledTimer(withTimeInterval: 0.35, repeats: true) { [weak self] _ in
                Task { @MainActor in self?.tickKnight() }
            }
        } else {
            knightTimer?.invalidate()
            knightTimer = nil
        }
    }

    // MARK: fixtures (debug renders)

    func loadFixture(
        events: [ActivityEvent],
        doctor: DoctorSnapshot,
        cliMissing: Bool = false,
        now: Date,
        alert: ActivityEvent? = nil,
        expandedIndex: Int? = nil
    ) {
        self.events = events
        self.doctor = doctor
        self.cliMissing = cliMissing
        self.now = now
        followerLive = true
        machine = KnightStateMachine()
        machine.setBaseMood(KnightStateMapper.baseMood(doctor: doctor, cliMissing: cliMissing))
        if let alert {
            machine.onEvent(alert)
            alertEvent = alert
        }
        knight = machine.presentation
        if let expandedIndex, watchRows.indices.contains(expandedIndex) {
            expandedID = watchRows[expandedIndex].id
        }
    }
}
