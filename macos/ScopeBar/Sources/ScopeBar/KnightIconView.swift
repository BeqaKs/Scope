import SwiftUI
import ScopeBarCore

struct KnightIconView: View {
    var presentation: KnightPresentation

    var body: some View {
        Image(systemName: KnightSprite.symbolName(for: presentation))
            .symbolRenderingMode(.hierarchical)
            .foregroundStyle(color)
            .font(.system(size: 14, weight: .semibold))
            .frame(width: 18, height: 18)
            .accessibilityLabel("Scope Guard \(presentation.mood.rawValue)")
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
