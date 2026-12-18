import Foundation

/// Menu-bar knight mood — mirrors Phase 6 plan states; 6c sprites plug into KnightSprite.
public enum KnightMood: String, Equatable, Sendable {
    /// Protected / resting — single still frame in the menu bar.
    case idle
    case allow
    case block
    case severityFlash
    /// Protection gap confirmed by `doctor` (single still frame).
    case inactive
    /// Doctor result unavailable (CLI missing/too old) — neutral still frame.
    case unknown
}

public struct KnightPresentation: Equatable, Sendable {
    public var mood: KnightMood
    public var flashSeverity: Severity?
    public var frameIndex: Int

    public init(mood: KnightMood = .idle, flashSeverity: Severity? = nil, frameIndex: Int = 0) {
        self.mood = mood
        self.flashSeverity = flashSeverity
        self.frameIndex = frameIndex
    }
}

/// Mood = transient overlay (allow nod / block / severity flash from fresh events) on top of a
/// *base* mood (idle, inactive or unknown). Overlays always decay back to the base mood.
public struct KnightStateMachine: Sendable {
    public var presentation: KnightPresentation
    /// One of `.idle`, `.inactive`, `.unknown`.
    public private(set) var baseMood: KnightMood
    public var blockTicksRemaining: Int
    public var flashTicksRemaining: Int
    public var allowTicksRemaining: Int

    public var inactiveProtection: Bool { baseMood == .inactive }

    public init() {
        presentation = KnightPresentation()
        baseMood = .idle
        blockTicksRemaining = 0
        flashTicksRemaining = 0
        allowTicksRemaining = 0
    }

    /// True while a deny flash / block / allow nod is decaying — drives the menu-bar tick timer.
    public var isAnimating: Bool {
        blockTicksRemaining > 0 || flashTicksRemaining > 0 || allowTicksRemaining > 0
    }

    /// Set the resting mood. A running overlay (fresh deny) is NOT cut short.
    public mutating func setBaseMood(_ mood: KnightMood) {
        let resolved: KnightMood = (mood == .inactive || mood == .unknown) ? mood : .idle
        baseMood = resolved
        if !isAnimating {
            presentation.mood = resolved
            presentation.flashSeverity = nil
            presentation.frameIndex = 0
        }
    }

    public mutating func setInactiveProtection(_ inactive: Bool) {
        if inactive {
            setBaseMood(.inactive)
        } else if baseMood == .inactive {
            setBaseMood(.idle)
        }
    }

    public mutating func setUnknownProtection(_ unknown: Bool) {
        if unknown {
            setBaseMood(.unknown)
        } else if baseMood == .unknown {
            setBaseMood(.idle)
        }
    }

    public mutating func onEvent(_ event: ActivityEvent) {
        if event.severity == .severe {
            presentation.mood = .severityFlash
            presentation.flashSeverity = .severe
            flashTicksRemaining = 16
            blockTicksRemaining = 0
            allowTicksRemaining = 0
            return
        }
        if event.blocked && event.severity >= .medium {
            presentation.mood = .block
            presentation.flashSeverity = event.severity
            blockTicksRemaining = 12
            flashTicksRemaining = event.severity >= .high ? 8 : 0
            allowTicksRemaining = 0
            return
        }
        // Harmless nod only when nothing louder is showing and we're in a normal state.
        if !event.blocked && event.severity == .harmless && baseMood == .idle
            && blockTicksRemaining == 0 && flashTicksRemaining == 0
        {
            presentation.mood = .allow
            presentation.flashSeverity = nil
            allowTicksRemaining = 6
        }
    }

    public mutating func tick() -> KnightPresentation {
        if flashTicksRemaining > 0 {
            flashTicksRemaining -= 1
            presentation.mood = .severityFlash
            presentation.frameIndex = (presentation.frameIndex + 1) % 4
            if flashTicksRemaining == 0 {
                if blockTicksRemaining > 0 {
                    presentation.mood = .block
                } else {
                    returnToBase()
                }
            }
            return presentation
        }
        if blockTicksRemaining > 0 {
            blockTicksRemaining -= 1
            presentation.mood = .block
            presentation.frameIndex = (presentation.frameIndex + 1) % 4
            if blockTicksRemaining == 0 {
                returnToBase()
            }
            return presentation
        }
        if allowTicksRemaining > 0 {
            allowTicksRemaining -= 1
            presentation.mood = .allow
            presentation.frameIndex = (presentation.frameIndex + 1) % 3
            if allowTicksRemaining == 0 {
                returnToBase()
            }
            return presentation
        }
        presentation.mood = baseMood
        presentation.frameIndex = 0
        return presentation
    }

    private mutating func returnToBase() {
        presentation.mood = baseMood
        presentation.flashSeverity = nil
        presentation.frameIndex = 0
    }
}

public enum KnightStateMapper {
    /// Doctor/status says a protection gap or critical install-health failure exists.
    public static func shouldForceInactive(doctor: DoctorSnapshot) -> Bool {
        !doctor.unknown
            && (doctor.installUnhealthy
                || doctor.anyInactive
                || doctor.agents.contains { $0.status == "inactive" || $0.status == "failed" })
    }

    /// Resting mood from doctor + CLI availability. Unknown (can't tell) beats inactive.
    public static func baseMood(doctor: DoctorSnapshot, cliMissing: Bool) -> KnightMood {
        if cliMissing || doctor.unknown { return .unknown }
        if shouldForceInactive(doctor: doctor) { return .inactive }
        return .idle
    }
}
