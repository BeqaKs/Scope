import AppKit
import Foundation
import SwiftUI
import ScopeBarCore

@MainActor
final class AppModel: ObservableObject {
    @Published var events: [ActivityEvent] = []
    @Published var doctor = DoctorSnapshot()
    @Published var knight = KnightPresentation()
    @Published var counts = SeverityCounts()
    @Published var notificationsPaused = false
    @Published var cliMissing = false
    @Published var launchAtLogin = false
    @Published var showHarmless = false

    private var machine = KnightStateMachine()
    private var follower: ActivityFollower?
    private let notifier = AlertNotifier()
    private var knightTimer: Timer?
    private var doctorTimer: Timer?
    private let maxEvents = 300
    private var started = false

    func start() {
        guard !started else { return }
        started = true
        notifier.configure()
        cliMissing = ScopeCLI.resolveBinary() == nil
        refreshDoctor()
        let log = ScopeCLI.defaultLogURL()
        let snap = JSONLParser.parseFile(at: log, limit: 200)
        ingest(snap, notify: false)
        let follower = ActivityFollower(url: log)
        self.follower = follower
        follower.start { [weak self] newEvents in
            Task { @MainActor in
                self?.ingest(newEvents, notify: true)
            }
        }
        knightTimer = Timer.scheduledTimer(withTimeInterval: 0.35, repeats: true) { [weak self] _ in
            Task { @MainActor in
                self?.tickKnight()
            }
        }
        doctorTimer = Timer.scheduledTimer(withTimeInterval: 20, repeats: true) { [weak self] _ in
            Task { @MainActor in
                self?.refreshDoctor()
            }
        }
        if #available(macOS 13.0, *) {
            launchAtLogin = LaunchAtLogin.isEnabled
        }
    }

    func stop() {
        follower?.stop()
        knightTimer?.invalidate()
        doctorTimer?.invalidate()
    }

    func refreshDoctor() {
        let snap = ScopeCLI.doctorJSON()
        doctor = snap
        cliMissing = ScopeCLI.resolveBinary() == nil
        machine.setBaseMood(KnightStateMapper.baseMood(doctor: snap, cliMissing: cliMissing))
        knight = machine.presentation
    }

    func togglePauseNotifications() {
        notificationsPaused.toggle()
        notifier.setPaused(notificationsPaused)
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

    func toggleLaunchAtLogin() {
        guard #available(macOS 13.0, *) else { return }
        do {
            try LaunchAtLogin.setEnabled(!LaunchAtLogin.isEnabled)
            launchAtLogin = LaunchAtLogin.isEnabled
        } catch {
            // Leave toggle unchanged on failure (permissions / unsigned).
        }
    }

    /// Header text matching what `groupedEvents` actually shows.
    var recentHeader: String {
        showHarmless ? "Recent (all)" : "Recent (medium+)"
    }

    var groupedEvents: [(Severity, [ActivityEvent])] {
        let order: [Severity] = showHarmless ? [.severe, .high, .medium, .harmless] : [.severe, .high, .medium]
        var buckets: [Severity: [ActivityEvent]] = [:]
        for event in events.reversed() {
            guard order.contains(event.severity) else { continue }
            buckets[event.severity, default: []].append(event)
        }
        return order.compactMap { sev in
            guard let list = buckets[sev], !list.isEmpty else { return nil }
            return (sev, Array(list.prefix(20)))
        }
    }

    private func ingest(_ newEvents: [ActivityEvent], notify: Bool) {
        for event in newEvents {
            events.append(event)
            counts.add(event.severity)
            // Replayed history only fills the list/counts; only fresh events animate/notify.
            if notify {
                machine.onEvent(event)
                notifier.consider(event)
            }
        }
        if events.count > maxEvents {
            events = Array(events.suffix(maxEvents))
        }
        // Base mood (idle/inactive/unknown) is owned by refreshDoctor(); fresh events overlay it
        // for a few seconds and the machine decays back on its own.
        knight = machine.presentation
    }

    private func tickKnight() {
        knight = machine.tick()
    }
}
