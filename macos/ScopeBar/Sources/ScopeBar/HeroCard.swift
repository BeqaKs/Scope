import SwiftUI
import ScopeBarCore

struct Shake: GeometryEffect {
    var travel: CGFloat = 3
    var animatableData: CGFloat

    func effectValue(size: CGSize) -> ProjectionTransform {
        ProjectionTransform(CGAffineTransform(translationX: travel * sin(animatableData * .pi * 4), y: 0))
    }
}

struct HeroCard: View {
    @ObservedObject var model: AppModel
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.snapshotMode) private var snapshotMode
    @State private var shakes: CGFloat = 0

    private var status: HeroStatus { model.hero }

    var body: some View {
        HStack(alignment: .center, spacing: 16) {
            ZStack {
                Reticle(color: accent, animate: !reduceMotion && !snapshotMode)
                KnightPixelView(pose: pose, accent: accent, dim: isDown, scale: 4)
            }
            .frame(width: 88, height: 88)

            VStack(alignment: .leading, spacing: 8) {
                Text(headline)
                    .font(PixelFont.font(22, .bold))
                    .foregroundStyle(headlineColor)
                    .lineLimit(1)
                    .minimumScaleFactor(0.8)
                StatusCapsule(text: capsuleText, dot: dotColor)
                speech
            }
            Spacer(minLength: 0)
        }
        .padding(16)
        .background(NotchedRect(step: 3).fill(cardFill))
        .overlay(NotchedRect(step: 3).stroke(cardStroke, lineWidth: 1))
        .modifier(Shake(animatableData: shakes))
        .onChange(of: model.alertPulse) { _ in
            guard !reduceMotion else { return }
            shakes = 0
            withAnimation(.linear(duration: 0.36)) { shakes = 1 }
        }
        .accessibilityElement(children: .combine)
        .accessibilityLabel("\(headline). \(capsuleText). \(speechText)")
    }

    // MARK: state → presentation

    private var isDown: Bool {
        if case .inactive = status { return true }
        return false
    }

    private var pose: PixelKnight.Pose {
        switch status {
        case .protected: return .rest
        case .inactive: return .down
        case .unknown: return .unsure
        case .alert: return .shieldUp
        }
    }

    private var accent: Color {
        switch status {
        case .protected: return Theme.ok
        case .inactive: return Theme.danger
        case .unknown: return Theme.neutral
        case .alert(let sev): return Theme.severity(sev)
        }
    }

    private var headline: String {
        switch status {
        case .protected: return "ON GUARD"
        case .inactive: return "SHIELD DOWN"
        case .unknown: return "CAN'T SEE"
        case .alert: return "HOLD THE LINE!"
        }
    }

    private var headlineColor: Color {
        switch status {
        case .protected: return Theme.textPrimary
        case .inactive: return Theme.danger
        case .unknown: return Theme.textSecondary
        case .alert(let sev): return Theme.severity(sev)
        }
    }

    private var capsuleText: String {
        switch status {
        case let .protected(ok, total): return "Protected · \(ok) of \(total) agents"
        case let .inactive(_, ok, total):
            if model.doctor.installUnhealthy {
                return "Install unhealthy · \(ok) of \(total) agents"
            }
            return "Exposed · \(ok) of \(total) agents"
        case .unknown: return "Status unknown"
        case .alert(let sev): return "\(Theme.severityName(sev)) · blocked just now"
        }
    }

    private var dotColor: Color {
        switch status {
        case .protected: return Theme.ok
        case .inactive: return Theme.danger
        case .unknown: return Theme.neutral
        case .alert(let sev): return Theme.severity(sev)
        }
    }

    private var cardFill: Color {
        switch status {
        case .inactive: return Theme.danger.opacity(0.10)
        case .alert(let sev): return Theme.severity(sev).opacity(0.12)
        default: return Theme.card
        }
    }

    private var cardStroke: Color {
        switch status {
        case .inactive: return Theme.danger.opacity(0.35)
        case .alert(let sev): return Theme.severity(sev).opacity(0.40)
        default: return Theme.cardStroke
        }
    }

    private var speechText: String {
        switch status {
        case .protected:
            let n = model.blocked24h
            return n == 0 ? "All quiet on the wall." : "Turned back \(n) attempt\(n == 1 ? "" : "s") in the last 24h."
        case let .inactive(fix, _, _):
            return fix
        case .unknown:
            return model.cliMissing ? "Can't find the scope CLI." : "Scope CLI is too old to report status."
        case .alert:
            guard let e = model.alertEvent else { return "Something risky was just blocked." }
            return "\(EventHumanizer.title(for: e)) — \(EventHumanizer.agentName(e.adapter))."
        }
    }

    @ViewBuilder
    private var speech: some View {
        switch status {
        case .unknown:
            VStack(alignment: .leading, spacing: 4) {
                Text(speechText)
                    .font(.system(size: 12))
                    .foregroundStyle(Theme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                CodeChip(text: model.cliMissing ? "brew install beqaks/tap/scope-guard" : "brew upgrade scope-guard")
                if !model.cliMissing {
                    Text("or reinstall with uv / pipx")
                        .font(.system(size: 11))
                        .foregroundStyle(Theme.textTertiary)
                }
            }
        default:
            CommandText.make(speechText)
                .font(.system(size: 12))
                .foregroundStyle(Theme.textSecondary)
                .lineLimit(2)
                .fixedSize(horizontal: false, vertical: true)
        }
    }
}

struct StatusCapsule: View {
    var text: String
    var dot: Color

    var body: some View {
        HStack(spacing: 6) {
            Rectangle().fill(dot).frame(width: 6, height: 6)
            Text(text)
                .font(.system(size: 11, weight: .medium))
                .foregroundStyle(Theme.textPrimary)
                .lineLimit(1)
        }
        .padding(.horizontal, 8)
        .frame(height: 20)
        .background(Capsule().fill(Color.white.opacity(0.07)))
        .overlay(Capsule().stroke(Theme.cardStroke, lineWidth: 1))
    }
}

struct CodeChip: View {
    var text: String

    var body: some View {
        Text(text)
            .font(.system(size: 11, design: .monospaced))
            .foregroundStyle(Theme.textPrimary)
            .padding(.horizontal, 6)
            .frame(height: 18)
            .background(RoundedRectangle(cornerRadius: 4).fill(Color.black.opacity(0.35)))
            .textSelection(.enabled)
            .lineLimit(1)
    }
}
