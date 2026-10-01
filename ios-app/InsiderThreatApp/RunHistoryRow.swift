import SwiftUI

struct RunHistoryRow: View {
    let run: RecentRun
    @State private var expanded = false

    private static let vnTimeFormatter: DateFormatter = {
        let f = DateFormatter()
        f.dateFormat = "dd/MM/yyyy HH:mm:ss"
        f.timeZone = TimeZone(identifier: "Asia/Ho_Chi_Minh")
        return f
    }()

    private var vnTimeText: String { Self.vnTimeFormatter.string(from: run.timestamp) }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Button {
                withAnimation(.easeInOut(duration: 0.15)) { expanded.toggle() }
            } label: {
                HStack(spacing: 10) {
                    StatusDot(kind: verdictKind)
                    Text(run.question)
                        .font(.system(size: 12))
                        .foregroundStyle(AppTheme.textPrimary)
                        .lineLimit(expanded ? nil : 1)
                    Spacer()
                    Text(vnTimeText).font(.system(size: 9.5)).foregroundStyle(AppTheme.textTertiary)
                    if !run.category.isEmpty {
                        Text(run.category)
                            .font(.system(size: 9, weight: .semibold))
                            .foregroundStyle(AppTheme.textTertiary)
                            .padding(.horizontal, 6).padding(.vertical, 2)
                            .background(Color.white.opacity(0.06), in: .capsule)
                    }
                    Text("\(run.totalTokens) tok").font(.system(size: 10)).foregroundStyle(AppTheme.textTertiary)
                    Image(systemName: expanded ? "chevron.up" : "chevron.down")
                        .font(.system(size: 9))
                        .foregroundStyle(AppTheme.textTertiary)
                }
            }
            .buttonStyle(.plain)

            if expanded {
                VStack(alignment: .leading, spacing: 10) {
                    detailBlock(title: "Agent\u{27}s answer", text: run.answer, color: AppTheme.textPrimary)

                    if let expected = run.expectedFactsDisplay {
                        detailBlock(title: "Expected result (ground truth)", text: expected, color: AppTheme.accentBlue, monospaced: true)
                    }
                    if !run.gradingReason.isEmpty {
                        detailBlock(title: "Actual result (agent answered)", text: run.gradingReason, color: verdictColor, monospaced: true)
                    }

                    if !run.toolCalls.isEmpty {
                        VStack(alignment: .leading, spacing: 6) {
                            Text("BẰNG CHỨNG (TOOL ĐÃ GỌI)").font(.system(size: 9, weight: .bold)).foregroundStyle(AppTheme.textTertiary)
                            ForEach(run.toolCalls) { tc in
                                VStack(alignment: .leading, spacing: 4) {
                                    Text(tc.tool)
                                        .font(.system(size: 10, weight: .bold, design: .monospaced))
                                        .foregroundStyle(.white)
                                        .padding(.horizontal, 6).padding(.vertical, 2)
                                        .background(AppTheme.accentBlue, in: .capsule)
                                    EvidenceView(toolCall: tc)
                                }
                            }
                        }
                    }

                    HStack(spacing: 20) {
                        stat("Run at", vnTimeText)
                        stat("Prompt", "\(run.promptTokens)")
                        stat("Completion", "\(run.completionTokens)")
                        stat("Total tokens", "\(run.totalTokens)")
                        stat("Processing time", "\(run.elapsedMs) ms")
                        stat("Source", run.source)
                    }
                }
                .padding(.leading, 17)
                .padding(.top, 2)
            }
        }
        .padding(.vertical, 8)
    }

    private func detailBlock(title: String, text: String, color: Color, monospaced: Bool = false) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title.uppercased()).font(.system(size: 9, weight: .bold)).foregroundStyle(AppTheme.textTertiary)
            if text.count > 800 {
                ScrollView {
                    Text(text)
                        .font(monospaced ? .system(size: 11, design: .monospaced) : .system(size: 12))
                        .foregroundStyle(color)
                        .textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
                .frame(maxHeight: 220)
            } else {
                Text(text)
                    .font(monospaced ? .system(size: 11, design: .monospaced) : .system(size: 12))
                    .foregroundStyle(color)
                    .textSelection(.enabled)
            }
        }
    }

    private func stat(_ label: String, _ value: String) -> some View {
        VStack(alignment: .leading, spacing: 1) {
            Text(value).font(.system(size: 12, weight: .bold, design: .rounded)).foregroundStyle(AppTheme.textPrimary)
            Text(label).font(.system(size: 9)).foregroundStyle(AppTheme.textTertiary)
        }
    }

    private var verdictKind: StatusDot.Kind {
        switch run.verdict {
        case "correct": return .good
        case "wrong": return .bad
        default: return .neutral
        }
    }

    private var verdictColor: Color {
        switch run.verdict {
        case "correct": return AppTheme.accentGreen
        case "wrong": return AppTheme.accentRed
        case "partial": return AppTheme.accentBlue
        default: return AppTheme.textSecondary
        }
    }
}
