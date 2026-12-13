import SwiftUI
import ScopeBarCore

struct KnightIconView: View {
    var presentation: KnightPresentation
    /// Unacknowledged coalesced blocks — stays until the popover is opened.
    var badgeCount: Int = 0

    var body: some View {
        ZStack(alignment: .topTrailing) {
            Image(systemName: KnightSprite.symbolName(for: presentation))
                .symbolRenderingMode(.hierarchical)
                .foregroundStyle(color)
                .font(.system(size: 14, weight: .semibold))
                .frame(width: 18, height: 18)
            if badgeCount > 0 {
                Text(badgeCount > 9 ? "9+" : "\(badgeCount)")
                    .font(.system(size: 8, weight: .bold))
                    .foregroundStyle(.white)
                    .padding(.horizontal, badgeCount > 9 ? 2 : 3)
                    .padding(.vertical, 1)
                    .background(Capsule().fill(Color.red.opacity(0.92)))
                    .offset(x: 6, y: -5)
                    .accessibilityHidden(true)
            }
        }
        .accessibilityLabel(
            badgeCount > 0
                ? "Scope Guard \(presentation.mood.rawValue), \(badgeCount) blocked"
                : "Scope Guard \(presentation.mood.rawValue)"
        )
    }

    private var color: Color {
        switch presentation.mood {
        case .inactive:
            return .gray
        case .unknown:
            return .secondary
        case .block:
            return flashColor(presentation.flashSeverity ?? .medium)
        case .severityFlash:
            return flashColor(presentation.flashSeverity ?? .severe)
        case .allow:
            return Color(red: 0.49, green: 0.61, blue: 0.54)
        case .idle:
            return .primary
        }
    }

    private func flashColor(_ severity: Severity) -> Color {
        switch severity {
        case .harmless:
            return Color(red: 0.49, green: 0.61, blue: 0.54)
        case .medium:
            return Color(red: 0.83, green: 0.63, blue: 0.09)
        case .high:
            return Color(red: 0.83, green: 0.33, blue: 0.0)
        case .severe:
            return Color(red: 0.75, green: 0.22, blue: 0.17)
        }
    }
}
