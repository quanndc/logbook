import SwiftUI

/// Circular ring gauge, e.g. "Processor 48°" in the reference dashboard.
struct GaugeRing: View {
    let progress: Double // 0...1
    let valueText: String
    let unitText: String
    var color: Color = AppTheme.accentBlue

    var body: some View {
        ZStack {
            Circle()
                .stroke(Color.white.opacity(0.08), lineWidth: 8)
            Circle()
                .trim(from: 0, to: max(0.02, min(1, progress)))
                .stroke(color, style: StrokeStyle(lineWidth: 8, lineCap: .round))
                .rotationEffect(.degrees(-90))
            VStack(spacing: 0) {
                Text(valueText)
                    .font(.system(size: 20, weight: .bold, design: .rounded))
                    .foregroundStyle(AppTheme.textPrimary)
                Text(unitText)
                    .font(.system(size: 10))
                    .foregroundStyle(AppTheme.textTertiary)
            }
        }
        .frame(width: 74, height: 74)
    }
}

/// A labelled horizontal progress bar, e.g. "Utilization 87%".
struct LabeledBar: View {
    let label: String
    let progress: Double // 0...1
    var color: Color = AppTheme.textPrimary

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text(label).font(.system(size: 11)).foregroundStyle(AppTheme.textSecondary)
                Spacer()
                Text("\(Int(progress * 100))%").font(.system(size: 11, weight: .semibold)).foregroundStyle(AppTheme.textPrimary)
            }
            GeometryReader { geo in
                ZStack(alignment: .leading) {
                    Capsule().fill(Color.white.opacity(0.08))
                    Capsule().fill(color).frame(width: geo.size.width * max(0.02, min(1, progress)))
                }
            }
            .frame(height: 5)
        }
    }
}

/// A small stat card: "Processor / RAM / Storage"-style top-level dashboard tile.
struct StatCard<Trailing: View>: View {
    let title: String
    let subtitle: String
    let statusKind: StatusDot.Kind
    let statusText: String
    @ViewBuilder var trailing: Trailing

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack(alignment: .top) {
                VStack(alignment: .leading, spacing: 3) {
                    Text(title).font(.system(size: 15, weight: .semibold)).foregroundStyle(AppTheme.textPrimary)
                    Text(subtitle).font(.system(size: 11)).foregroundStyle(AppTheme.textTertiary)
                    HStack(spacing: 5) {
                        StatusDot(kind: statusKind)
                        Text(statusText).font(.system(size: 11, weight: .medium)).foregroundStyle(AppTheme.textSecondary)
                    }
                    .padding(.top, 2)
                }
                Spacer()
                trailing
            }
            Spacer(minLength: 0)
        }
        .padding(16)
        .frame(maxWidth: .infinity, alignment: .leading)
        .frame(height: 150)
        .cardStyle()
    }
}

/// Row inside the big "welcome" card: colored dot + title + sublabel, like
/// "Temperatures / Optimal", "Drivers / Need to update".
struct InfoRow: View {
    let title: String
    let subtitle: String
    let kind: StatusDot.Kind

    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            StatusDot(kind: kind).padding(.top, 5)
            VStack(alignment: .leading, spacing: 1) {
                Text(title).font(.system(size: 13, weight: .semibold)).foregroundStyle(AppTheme.textPrimary)
                Text(subtitle).font(.system(size: 11)).foregroundStyle(AppTheme.textTertiary)
            }
        }
    }
}

/// Wide action card: "Performance Analyzer / Optimization"-style tile with a
/// pill button at the bottom.
struct ActionCard: View {
    let title: String
    let subtitle: String
    let statusKind: StatusDot.Kind
    let statusText: String
    let buttonLabel: String
    var prominent: Bool = false
    let action: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            VStack(alignment: .leading, spacing: 4) {
                Text(title).font(.system(size: 17, weight: .bold)).foregroundStyle(AppTheme.textPrimary)
                Text(subtitle).font(.system(size: 12)).foregroundStyle(AppTheme.textTertiary)
                HStack(spacing: 5) {
                    StatusDot(kind: statusKind)
                    Text(statusText).font(.system(size: 12, weight: .medium)).foregroundStyle(AppTheme.textSecondary)
                }
                .padding(.top, 2)
            }
            Spacer(minLength: 0)
            Button(action: action) {
                HStack(spacing: 4) {
                    Text(buttonLabel)
                    Image(systemName: "chevron.right")
                }
                .font(.system(size: 12, weight: .semibold))
                .foregroundStyle(prominent ? Color.black : AppTheme.textPrimary)
                .padding(.horizontal, 14)
                .padding(.vertical, 9)
                .background(prominent ? AppTheme.accentGreen : Color.white.opacity(0.08), in: Capsule())
            }
            .buttonStyle(.plain)
        }
        .padding(18)
        .frame(maxWidth: .infinity, minHeight: 170, alignment: .leading)
        .cardStyle()
    }
}

/// Small pill-shaped toggle indicator used in the top bar.
struct PillToggle: View {
    let title: String
    let subtitle: String
    @Binding var isOn: Bool

    var body: some View {
        HStack(spacing: 12) {
            VStack(alignment: .leading, spacing: 1) {
                Text(title).font(.system(size: 11, weight: .semibold)).foregroundStyle(AppTheme.textPrimary)
                Text(subtitle).font(.system(size: 9)).foregroundStyle(AppTheme.textTertiary)
            }
            Toggle("", isOn: $isOn)
                .labelsHidden()
                .toggleStyle(.switch)
                .tint(AppTheme.accentGreen)
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 8)
        .cardStyle(radius: 14)
    }
}

struct SettingsToggleRow: View {
    let title: String
    @Binding var isOn: Bool

    var body: some View {
        HStack {
            Text(title).font(.system(size: 13)).foregroundStyle(AppTheme.textPrimary)
            Spacer()
            Toggle("", isOn: $isOn)
                .labelsHidden()
                .toggleStyle(.switch)
                .tint(AppTheme.accentGreen)
        }
    }
}
