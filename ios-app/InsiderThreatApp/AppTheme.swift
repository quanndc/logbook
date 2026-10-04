import SwiftUI

enum AppTheme {
    static let pageBackground = Color(red: 0.02, green: 0.02, blue: 0.03)
    static let panelBackground = Color(red: 0.055, green: 0.055, blue: 0.06)
    static let cardBackground = Color(red: 0.08, green: 0.08, blue: 0.09)
    static let cardBorder = Color.white.opacity(0.06)
    static let sidebarBackground = Color(red: 0.05, green: 0.05, blue: 0.055)

    static let textPrimary = Color.white
    static let textSecondary = Color.white.opacity(0.55)
    static let textTertiary = Color.white.opacity(0.35)

    static let accentGreen = Color(red: 0.16, green: 0.85, blue: 0.65)
    static let accentBlue = Color(red: 0.35, green: 0.65, blue: 1.0)
    static let accentPurple = Color(red: 0.62, green: 0.45, blue: 0.95)
    static let accentRed = Color(red: 0.95, green: 0.35, blue: 0.35)
    static let accentOrange = Color(red: 0.95, green: 0.6, blue: 0.3)

    static let cardRadius: CGFloat = 20
    static let panelRadius: CGFloat = 24
}

struct CardBackground: ViewModifier {
    var radius: CGFloat = AppTheme.cardRadius
    func body(content: Content) -> some View {
        content
            .background(AppTheme.cardBackground, in: RoundedRectangle(cornerRadius: radius, style: .continuous))
            .overlay(
                RoundedRectangle(cornerRadius: radius, style: .continuous)
                    .strokeBorder(AppTheme.cardBorder, lineWidth: 1)
            )
    }
}

extension View {
    func cardStyle(radius: CGFloat = AppTheme.cardRadius) -> some View {
        modifier(CardBackground(radius: radius))
    }
}

struct StatusDot: View {
    enum Kind { case good, bad, neutral }
    let kind: Kind

    var color: Color {
        switch kind {
        case .good: return AppTheme.accentGreen
        case .bad: return AppTheme.accentRed
        case .neutral: return AppTheme.textTertiary
        }
    }

    var body: some View {
        Circle().fill(color).frame(width: 7, height: 7)
    }
}
