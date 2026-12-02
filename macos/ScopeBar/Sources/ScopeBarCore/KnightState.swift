import Foundation

/// Menu-bar knight mood — mirrors Phase 6 plan states; 6c sprites plug into KnightSprite.
public enum KnightMood: String, Equatable, Sendable {
    case idle
    case allow
    case block
    case severityFlash
    case inactive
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

public struct KnightStateMachine: Sendable {
    public var presentation: KnightPresentation
    public var inactiveProtection: Bool
    public var blockTicksRemaining: Int
    public var flashTicksRemaining: Int
    public var allowTicksRemaining: Int

    public init() {
        presentation = KnightPresentation()
        inactiveProtection = false
        blockTicksRemaining = 0
        flashTicksRemaining = 0
        allowTicksRemaining = 0
    }

    public mutating func setInactiveProtection(_ inactive: Bool) {
        inactiveProtection = inactive
        if inactive {
            presentation.mood = .inactive
            presentation.flashSeverity = nil
            blockTicksRemaining = 0
            flashTicksRemaining = 0
            allowTicksRemaining = 0
        } else if presentation.mood == .inactive {
            presentation.mood = .idle
        }
    }

    public mutating func onEvent(_ event: ActivityEvent) {
        if inactiveProtection {
            presentation.mood = .inactive
            return
        }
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
        if !event.blocked && event.severity == .harmless {
            presentation.mood = .allow
            presentation.flashSeverity = nil
            allowTicksRemaining = 6
            return
        }
    }

    public mutating func tick() -> KnightPresentation {
        if inactiveProtection {
            presentation.mood = .inactive
            presentation.frameIndex = (presentation.frameIndex + 1) % 2
            return presentation
        }
        if flashTicksRemaining > 0 {
            flashTicksRemaining -= 1
            presentation.mood = .severityFlash
            presentation.frameIndex = (presentation.frameIndex + 1) % 4
            if flashTicksRemaining == 0 {
                presentation.mood = blockTicksRemaining > 0 ? .block : .idle
                if flashTicksRemaining == 0 && blockTicksRemaining == 0 {
                    presentation.flashSeverity = nil
                }
            }
            return presentation
        }
        if blockTicksRemaining > 0 {
            blockTicksRemaining -= 1
            presentation.mood = .block
            presentation.frameIndex = (presentation.frameIndex + 1) % 4
            if blockTicksRemaining == 0 {
                presentation.mood = .idle
                presentation.flashSeverity = nil
            }
            return presentation
        }
        if allowTicksRemaining > 0 {
            allowTicksRemaining -= 1
            presentation.mood = .allow
            presentation.frameIndex = (presentation.frameIndex + 1) % 3
            if allowTicksRemaining == 0 {
                presentation.mood = .idle
            }
            return presentation
        }
        presentation.mood = .idle
        presentation.frameIndex = (presentation.frameIndex + 1) % 4
        return presentation
    }
}

public enum KnightStateMapper {
    /// Map doctor + latest event into the next knight input.
    public static func shouldForceInactive(doctor: DoctorSnapshot) -> Bool {
        doctor.anyInactive || doctor.agents.contains { $0.status == "inactive" || $0.status == "failed" }
    }
}
