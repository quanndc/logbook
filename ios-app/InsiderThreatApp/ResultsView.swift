import Charts
import SwiftUI

struct ResultsView: View {
    /// Restricts the history to these `source` values (e.g. ["questions", "eval_set"]
    /// for the Debug tab, excluding free-form chat runs). nil = show everything.
    var sources: [String]? = nil
    /// Bumping this from the parent (e.g. a "Reload" button in the Debug tab's
    /// dashboard header) re-runs `load()` - `.task(id:)` re-fires whenever the id
    /// it's keyed on changes, which a plain `.task {}` would not do on its own.
    var refreshTrigger: Int = 0

    @State private var data: ResultsSummaryResponse?
    @State private var loadError: String?

    /// No `ScrollView` here - this view is always embedded inside a parent that
    /// already scrolls (the Debug tab), so nesting one would just fight it for
    /// the scroll gesture.
    var body: some View {
        Group {
            if let data {
                VStack(alignment: .leading, spacing: 16) {
                    HStack(spacing: 16) {
                        metricCard("Total runs", "\(data.summary.totalRuns)", AppTheme.textPrimary)
                        metricCard("Graded", "\(data.summary.gradedRuns)", AppTheme.accentBlue)
                        accuracyCard
                        metricCard("Avg tokens", "\(data.summary.avgTokens)", AppTheme.accentPurple)
                        metricCard("Avg time", "\(data.summary.avgElapsedMs) ms", AppTheme.textSecondary)
                    }

                    HStack(alignment: .top, spacing: 16) {
                        verdictBreakdownCard
                        toolFrequencyCard
                    }

                    if !data.byCategory.isEmpty {
                        categoryTableCard
                    }

                    if !data.recent.isEmpty {
                        recentRunsCard
                    }
                }
            } else if let loadError {
                Text(loadError).foregroundStyle(AppTheme.accentRed).frame(maxWidth: .infinity, minHeight: 300)
            } else {
                ProgressView().frame(maxWidth: .infinity, minHeight: 300)
            }
        }
        .task(id: refreshTrigger) { await load() }
    }

    private func load() async {
        do {
            data = try await APIClient.resultsSummary(sources: sources)
        } catch {
            loadError = "Could not load history from ClickHouse: \(error.localizedDescription)"
        }
    }

    private func metricCard(_ label: String, _ value: String, _ color: Color) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(value).font(.system(size: 22, weight: .bold, design: .rounded)).foregroundStyle(color)
            Text(label).font(.system(size: 11)).foregroundStyle(AppTheme.textTertiary)
        }
        .padding(16)
        .frame(maxWidth: .infinity, alignment: .leading)
        .cardStyle()
    }

    private var accuracyCard: some View {
        VStack(alignment: .leading, spacing: 6) {
            if let acc = data?.summary.accuracy {
                Text("\(Int(acc * 100))%").font(.system(size: 22, weight: .bold, design: .rounded)).foregroundStyle(AppTheme.accentGreen)
            } else {
                Text("—").font(.system(size: 22, weight: .bold, design: .rounded)).foregroundStyle(AppTheme.textTertiary)
            }
            Text("Accuracy").font(.system(size: 11)).foregroundStyle(AppTheme.textTertiary)
        }
        .padding(16)
        .frame(maxWidth: .infinity, alignment: .leading)
        .cardStyle()
    }

    private var verdictBreakdownCard: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("Correct / Wrong").font(.system(size: 13, weight: .semibold)).foregroundStyle(AppTheme.textPrimary)
            if let s = data?.summary, s.gradedRuns > 0 {
                Chart {
                    BarMark(x: .value("Correct", s.correct), y: .value("", "Verdict"))
                        .foregroundStyle(AppTheme.accentGreen)
                    BarMark(x: .value("Partial", s.partial), y: .value("", "Verdict"))
                        .foregroundStyle(AppTheme.accentBlue)
                    BarMark(x: .value("Wrong", s.wrong), y: .value("", "Verdict"))
                        .foregroundStyle(AppTheme.accentRed)
                }
                .chartLegend(.visible)
                .chartXAxis(.hidden)
                .chartYAxis(.hidden)
                .frame(height: 60)

                HStack(spacing: 16) {
                    legendDot(AppTheme.accentGreen, "Correct \(s.correct)")
                    legendDot(AppTheme.accentBlue, "Partial \(s.partial)")
                    legendDot(AppTheme.accentRed, "Wrong \(s.wrong)")
                }
            } else {
                Text("No questions graded yet — run the 100-question graded set.")
                    .font(.system(size: 11)).foregroundStyle(AppTheme.textTertiary)
                    .frame(maxWidth: .infinity, minHeight: 60)
            }
        }
        .padding(18)
        .frame(maxWidth: .infinity, alignment: .leading)
        .cardStyle()
    }

    private func legendDot(_ color: Color, _ text: String) -> some View {
        HStack(spacing: 5) {
            Circle().fill(color).frame(width: 7, height: 7)
            Text(text).font(.system(size: 11)).foregroundStyle(AppTheme.textSecondary)
        }
    }

    private var toolFrequencyCard: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("Tool call frequency").font(.system(size: 13, weight: .semibold)).foregroundStyle(AppTheme.textPrimary)
            if let tools = data?.toolFrequency, !tools.isEmpty {
                Chart(tools) { t in
                    BarMark(x: .value("Count", t.count), y: .value("Tool", t.tool))
                        .foregroundStyle(AppTheme.accentPurple.gradient)
                }
                .chartXAxis(.hidden)
                .chartYAxis { AxisMarks { _ in AxisValueLabel().foregroundStyle(AppTheme.textSecondary) } }
                .frame(height: CGFloat((data?.toolFrequency.count ?? 1) * 26 + 20))
            } else {
                Text("No data yet.").font(.system(size: 11)).foregroundStyle(AppTheme.textTertiary)
            }
        }
        .padding(18)
        .frame(maxWidth: .infinity, alignment: .leading)
        .cardStyle()
    }

    private var categoryTableCard: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Theo category").font(.system(size: 13, weight: .semibold)).foregroundStyle(AppTheme.textPrimary)
            VStack(spacing: 0) {
                ForEach(data!.byCategory) { c in
                    HStack {
                        Text(c.category).font(.system(size: 12)).foregroundStyle(AppTheme.textPrimary)
                        Spacer()
                        Text("\(c.correct)/\(c.n) correct").font(.system(size: 11)).foregroundStyle(AppTheme.accentGreen)
                        Text("\(c.avgTokens) tok").font(.system(size: 11)).foregroundStyle(AppTheme.textTertiary).frame(width: 60, alignment: .trailing)
                    }
                    .padding(.vertical, 8)
                    Divider().opacity(0.1)
                }
            }
        }
        .padding(18)
        .frame(maxWidth: .infinity, alignment: .leading)
        .cardStyle()
    }

    private var recentRunsCard: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Recent history").font(.system(size: 13, weight: .semibold)).foregroundStyle(AppTheme.textPrimary)
            VStack(spacing: 0) {
                ForEach(data!.recent) { r in
                    RunHistoryRow(run: r)
                    Divider().opacity(0.08)
                }
            }
        }
        .padding(18)
        .frame(maxWidth: .infinity, alignment: .leading)
        .cardStyle()
    }
}
