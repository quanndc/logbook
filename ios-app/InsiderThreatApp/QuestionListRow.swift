import SwiftUI

struct QuestionListRow: View {
    let item: QAItem
    let isSelected: Bool
    let isChecked: Bool
    let onSelect: () -> Void
    let onToggleCheck: () -> Void
    let onRun: () -> Void

    var body: some View {
        Button(action: onSelect) {
            HStack(spacing: 10) {
                Button(action: onToggleCheck) {
                    Image(systemName: isChecked ? "checkmark.square.fill" : "square")
                        .font(.system(size: 13))
                        .foregroundStyle(isChecked ? AppTheme.accentGreen : AppTheme.textTertiary)
                }
                .buttonStyle(.plain)

                statusIcon.frame(width: 16)
                Text(item.question)
                    .font(.system(size: 12.5))
                    .foregroundStyle(AppTheme.textPrimary)
                    .lineLimit(2)
                    .multilineTextAlignment(.leading)
                Spacer(minLength: 4)
                if case .idle = item.state {
                    Button(action: onRun) {
                        Image(systemName: "play.fill")
                            .font(.system(size: 9))
                            .foregroundStyle(AppTheme.textSecondary)
                            .padding(6)
                            .background(Color.white.opacity(0.06), in: Circle())
                    }
                    .buttonStyle(.plain)
                }
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 10)
            .background(
                isSelected ? AppTheme.accentGreen.opacity(0.12) : Color.clear,
                in: RoundedRectangle(cornerRadius: 12)
            )
        }
        .buttonStyle(.plain)
    }

    @ViewBuilder
    private var statusIcon: some View {
        Group {
            switch item.state {
            case .idle:
                Image(systemName: "circle.dashed").foregroundStyle(AppTheme.textTertiary)
            case .loading:
                ProgressView().scaleEffect(0.5)
            case .done(let resp):
                Image(systemName: "checkmark.circle.fill").foregroundStyle(verdictColor(resp.verdict))
            case .error:
                Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(AppTheme.accentRed)
            }
        }
        .font(.system(size: 12))
    }

    private func verdictColor(_ verdict: String?) -> Color {
        switch verdict {
        case "correct": return AppTheme.accentGreen
        case "partial": return AppTheme.accentBlue
        case "wrong": return AppTheme.accentRed
        default: return AppTheme.accentGreen
        }
    }
}
