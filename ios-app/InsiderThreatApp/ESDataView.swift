import Charts
import SwiftUI

struct ESDataView: View {
    @State private var stats: ESStatsFullResponse?
    @State private var loadError: String?

    var body: some View {
        GeometryReader { outerGeo in
            ScrollView {
                if let stats {
                    let spacing: CGFloat = 20
                    let contentWidth = outerGeo.size.width - 48 // minus the .padding(24) on both sides
                    let leftWidth = (contentWidth - spacing) * 0.6
                    let rightWidth = (contentWidth - spacing) * 0.4

                    HStack(alignment: .top, spacing: spacing) {
                        DataBrowserCard()
                            .frame(width: leftWidth, alignment: .top)

                        VStack(alignment: .leading, spacing: 20) {
                            groupSection(
                                title: "Insider Threat",
                                subtitle: "User behavior — logon, USB, file, email, web, LDAP",
                                color: AppTheme.accentGreen,
                                indices: stats.insider.indices,
                                totalDocs: stats.insider.totalDocs,
                                extraStats: [
                                    ("Distinct users", "\(stats.insider.distinctUsers)"),
                                    ("Date range", dateRangeText(stats.insider.dateRange)),
                                ],
                                showChart: true
                            )

                            groupSection(
                                title: "System Health",
                                subtitle: "Infrastructure logs — syslog, auth failure, crash",
                                color: AppTheme.accentBlue,
                                indices: stats.infra.indices,
                                totalDocs: stats.infra.totalDocs,
                                extraStats: [
                                    ("Distinct hosts", "\(stats.infra.distinctHosts)"),
                                    ("Date range", dateRangeText(stats.infra.dateRange)),
                                ],
                                showChart: false
                            )
                        }
                        .frame(width: rightWidth, alignment: .leading)
                    }
                    .padding(24)
                } else if let loadError {
                    VStack(spacing: 10) {
                        Image(systemName: "exclamationmark.triangle").font(.system(size: 30)).foregroundStyle(AppTheme.accentRed)
                        Text(loadError).font(.system(size: 12)).foregroundStyle(AppTheme.textSecondary)
                    }
                    .frame(maxWidth: .infinity, minHeight: 300)
                } else {
                    ProgressView().frame(maxWidth: .infinity, minHeight: 300)
                }
            }
        }
        .task { await load() }
    }

    private func load() async {
        do {
            stats = try await APIClient.esStatsFull()
        } catch {
            loadError = "Could not load data from the backend: \(error.localizedDescription)"
        }
    }

    private func dateRangeText(_ r: DateRange) -> String {
        guard let min = r.min, let max = r.max else { return "Unknown" }
        return "\(String(min.prefix(10))) → \(String(max.prefix(10)))"
    }

    private let palette: [Color] = [
        AppTheme.accentGreen, AppTheme.accentBlue, AppTheme.accentPurple, AppTheme.accentRed,
        .yellow, .orange, .cyan, .pink,
    ]

    @ViewBuilder
    private func groupSection(
        title: String, subtitle: String, color: Color,
        indices: [ESIndexStat], totalDocs: Int,
        extraStats: [(String, String)],
        showChart: Bool
    ) -> some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack(spacing: 8) {
                Circle().fill(color).frame(width: 8, height: 8)
                Text(title).font(.system(size: 18, weight: .bold)).foregroundStyle(AppTheme.textPrimary)
                Text("· \(subtitle)").font(.system(size: 12)).foregroundStyle(AppTheme.textTertiary)
                Spacer()
                Text("\(formatCount(totalDocs)) documents").font(.system(size: 12, weight: .semibold)).foregroundStyle(color)
            }

            HStack(alignment: .top, spacing: 0) {
                // Dashboard numbers, top-left.
                VStack(alignment: .leading, spacing: 22) {
                    VStack(alignment: .leading, spacing: 3) {
                        Text(formatCount(totalDocs)).font(.system(size: 26, weight: .heavy, design: .rounded)).foregroundStyle(AppTheme.textPrimary)
                        Text("Total documents").font(.system(size: 11)).foregroundStyle(AppTheme.textTertiary)
                    }
                    ForEach(extraStats, id: \.0) { label, value in
                        VStack(alignment: .leading, spacing: 3) {
                            Text(value).font(.system(size: 16, weight: .bold, design: .rounded)).foregroundStyle(AppTheme.textPrimary)
                            Text(label).font(.system(size: 10)).foregroundStyle(AppTheme.textTertiary)
                        }
                    }
                    Spacer(minLength: 0)
                    VStack(alignment: .leading, spacing: 8) {
                        ForEach(Array(indices.enumerated()), id: \.element.id) { i, stat in
                            HStack(spacing: 8) {
                                Circle().fill(palette[i % palette.count]).frame(width: 6, height: 6)
                                Text(stat.label)
                                    .font(.system(size: 10))
                                    .foregroundStyle(AppTheme.textSecondary)
                                    .lineLimit(1)
                                    .truncationMode(.tail)
                                Spacer(minLength: 20)
                                Text(formatCount(stat.count))
                                    .font(.system(size: 10, weight: .semibold))
                                    .foregroundStyle(AppTheme.textTertiary)
                                    .fixedSize(horizontal: true, vertical: false)
                            }
                        }
                    }
                }
                .frame(width: showChart ? 190 : nil, alignment: .leading)
                .frame(maxWidth: showChart ? nil : .infinity, alignment: .leading)

                // Reserved empty space between the stats and the chart so the two
                // columns don't look glued together.
                if showChart {
                    Spacer(minLength: 20)

                    PieChartWithHover(indices: indices, palette: palette)
                        .frame(minWidth: 170, maxWidth: .infinity)
                        .frame(height: 200)
                }
            }
            .padding(24)
            .frame(maxWidth: .infinity, alignment: .leading)
            .cardStyle()
        }
    }

    private func formatCount(_ n: Int) -> String {
        if n >= 1_000_000 { return String(format: "%.1fM", Double(n) / 1_000_000) }
        if n >= 1_000 { return String(format: "%.0fK", Double(n) / 1_000) }
        return "\(n)"
    }
}
