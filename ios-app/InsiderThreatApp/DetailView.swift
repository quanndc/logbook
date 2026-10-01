import SwiftUI

struct DetailView: View {
    let item: QAItem?
    let onRun: (QAItem) -> Void

    var body: some View {
        if let item {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    header(for: item)

                    switch item.state {
                    case .idle:
                        emptyState(
                            icon: "play.circle",
                            title: "Not run yet",
                            subtitle: "Press \"Run question\" for the agent to query the data and answer."
                        )
                    case .loading:
                        emptyState(icon: "hourglass", title: "Processing...", subtitle: "The agent is calling tools and composing the answer.", showSpinner: true)
                    case .done(let resp):
                        answerSection(resp)
                    case .error(let msg):
                        emptyState(icon: "exclamationmark.triangle", title: "Error", subtitle: msg)
                    }

                    Spacer()
                }
                .padding(24)
                .frame(maxWidth: .infinity, alignment: .leading)
            }
        } else {
            emptyState(icon: "sidebar.left", title: "Select a question", subtitle: "Pick a question from the list on the left to see the agent's full response.")
                .frame(maxWidth: .infinity, maxHeight: .infinity)
        }
    }

    private func header(for item: QAItem) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(item.question)
                .font(.system(size: 19, weight: .semibold))
                .foregroundStyle(AppTheme.textPrimary)
                .fixedSize(horizontal: false, vertical: true)

            HStack {
                Button {
                    onRun(item)
                } label: {
                    HStack(spacing: 6) {
                        Image(systemName: "play.fill")
                        Text(runButtonTitle(item.state))
                    }
                    .font(.system(size: 12, weight: .semibold))
                    .foregroundStyle(Color.black)
                    .padding(.horizontal, 14).padding(.vertical, 9)
                    .background(AppTheme.accentGreen, in: Capsule())
                }
                .buttonStyle(.plain)
                .disabled(isLoading(item.state))
                .opacity(isLoading(item.state) ? 0.5 : 1)

                Spacer()
            }
        }
        .padding(20)
        .frame(maxWidth: .infinity, alignment: .leading)
        .cardStyle()
    }

    private func runButtonTitle(_ state: AskState) -> String {
        switch state {
        case .idle: return "Run question"
        case .loading: return "Running..."
        case .done, .error: return "Run again"
        }
    }

    private func isLoading(_ state: AskState) -> Bool {
        if case .loading = state { return true }
        return false
    }

    private func answerSection(_ resp: AskResponse) -> some View {
        VStack(alignment: .leading, spacing: 16) {
            sectionCard(title: "Answer", icon: "text.bubble") {
                if resp.answer.count > 800 {
                    ScrollView {
                        Text(resp.answer)
                            .font(.system(size: 14))
                            .foregroundStyle(AppTheme.textPrimary)
                            .lineSpacing(4)
                            .textSelection(.enabled)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    .frame(maxHeight: 260)
                } else {
                    Text(resp.answer)
                        .font(.system(size: 14))
                        .foregroundStyle(AppTheme.textPrimary)
                        .lineSpacing(4)
                        .textSelection(.enabled)
                }
            }

            if !resp.toolCalls.isEmpty {
                sectionCard(title: "Tools called & evidence (\(resp.toolCalls.count))", icon: "checkmark.seal") {
                    VStack(alignment: .leading, spacing: 14) {
                        ForEach(resp.toolCalls) { tc in
                            VStack(alignment: .leading, spacing: 6) {
                                HStack(spacing: 8) {
                                    Text(tc.tool)
                                        .font(.system(size: 12, weight: .bold, design: .monospaced))
                                        .foregroundStyle(.white)
                                        .padding(.horizontal, 8).padding(.vertical, 3)
                                        .background(AppTheme.accentBlue, in: .capsule)
                                    if !tc.args.isEmpty {
                                        Text(tc.args.map { "\($0.key)=\($0.value.displayString)" }.sorted().joined(separator: "  ·  "))
                                            .font(.system(size: 11, design: .monospaced))
                                            .foregroundStyle(AppTheme.textTertiary)
                                    }
                                }
                                EvidenceView(toolCall: tc)
                            }
                        }
                    }
                }
            }

            sectionCard(title: "Statistics", icon: "chart.bar") {
                HStack(spacing: 28) {
                    stat("Prompt tokens", "\(resp.totalPromptTokens)")
                    stat("Completion tokens", "\(resp.totalCompletionTokens)")
                    stat("Total tokens", "\(resp.totalTokens)")
                }
            }
        }
    }

    private func stat(_ label: String, _ value: String) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(value).font(.system(size: 18, weight: .bold, design: .rounded)).foregroundStyle(AppTheme.textPrimary)
            Text(label).font(.system(size: 11)).foregroundStyle(AppTheme.textTertiary)
        }
    }

    private func sectionCard<Content: View>(title: String, icon: String, @ViewBuilder content: () -> Content) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(spacing: 6) {
                Image(systemName: icon)
                Text(title)
            }
            .font(.system(size: 11, weight: .bold))
            .foregroundStyle(AppTheme.textTertiary)
            .textCase(.uppercase)
            content()
        }
        .padding(18)
        .frame(maxWidth: .infinity, alignment: .leading)
        .cardStyle()
    }

    private func emptyState(icon: String, title: String, subtitle: String, showSpinner: Bool = false) -> some View {
        VStack(spacing: 12) {
            if showSpinner {
                ProgressView().scaleEffect(1.2)
            } else {
                Image(systemName: icon)
                    .font(.system(size: 36))
                    .foregroundStyle(AppTheme.textTertiary)
            }
            Text(title).font(.system(size: 15, weight: .semibold)).foregroundStyle(AppTheme.textPrimary)
            Text(subtitle)
                .font(.system(size: 12))
                .foregroundStyle(AppTheme.textSecondary)
                .multilineTextAlignment(.center)
                .frame(maxWidth: 320)
        }
        .padding(40)
        .frame(maxWidth: .infinity)
    }
}
