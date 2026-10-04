import SwiftUI

/// One message card in the chat: user messages align right (simple bubble),
/// agent messages align left as an expandable card. Collapsed, it only shows
/// the answer text; expanded, it also shows tool calls/evidence and token stats
/// - the same detail DetailView shows, just tucked behind a disclosure here.
struct ChatMessageRow: View {
    let message: ChatMessage
    var loadingPhrase: String = LoadingPhrases.phrases[0]
    @State private var expanded = false

    private static let timeFormatter: DateFormatter = {
        let f = DateFormatter()
        f.dateFormat = "HH:mm:ss"
        f.timeZone = TimeZone(identifier: "Asia/Ho_Chi_Minh")
        return f
    }()

    private func timeText(_ date: Date) -> String { Self.timeFormatter.string(from: date) }

    var body: some View {
        HStack {
            if message.role == .agent {
                agentCard
                Spacer(minLength: 80)
            } else {
                Spacer(minLength: 80)
                userBubble
            }
        }
    }

    private var userBubble: some View {
        VStack(alignment: .trailing, spacing: 4) {
            Text(message.text)
                .font(.system(size: 13.5))
                .foregroundStyle(Color.black)
                .padding(.horizontal, 14).padding(.vertical, 10)
                .background(AppTheme.accentGreen, in: RoundedRectangle(cornerRadius: 16))
            Text(timeText(message.sentAt))
                .font(.system(size: 9))
                .foregroundStyle(AppTheme.textTertiary)
        }
    }

    private var agentCard: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 6) {
                Image(systemName: "cpu").font(.system(size: 10)).foregroundStyle(AppTheme.accentBlue)
                Text("Agent").font(.system(size: 10, weight: .bold)).foregroundStyle(AppTheme.textTertiary)
                // Only show a time once the answer is actually in - while loading
                // there's no meaningful timestamp yet (it's not "sent" like a chat
                // message, it's a result that doesn't exist until it completes).
                if let respondedAt = message.respondedAt {
                    Text("· \(timeText(respondedAt))").font(.system(size: 9)).foregroundStyle(AppTheme.textTertiary)
                }
                Spacer()
            }

            if message.isLoading {
                loadingContent
            } else {
                answerText

                if let resp = message.response {
                    Button {
                        withAnimation(.easeInOut(duration: 0.15)) { expanded.toggle() }
                    } label: {
                        HStack(spacing: 4) {
                            Text(expanded ? "Collapse" : "View details (tools, evidence, tokens)")
                            Image(systemName: expanded ? "chevron.up" : "chevron.down")
                        }
                        .font(.system(size: 10.5, weight: .semibold))
                        .foregroundStyle(AppTheme.accentBlue)
                    }
                    .buttonStyle(.plain)

                    if expanded {
                        expandedDetail(resp)
                    }
                }
            }
        }
        .padding(14)
        .frame(maxWidth: 620, alignment: .leading)
        .cardStyle(radius: 16)
    }

    /// A short answer just shows full text as before; a long one (the model
    /// listing many records in prose) gets capped and scrolls internally instead
    /// of stretching the card indefinitely down the whole chat.
    private var answerText: some View {
        Group {
            if message.text.count > 800 {
                ScrollView {
                    Text(message.text)
                        .font(.system(size: 13.5))
                        .foregroundStyle(AppTheme.textPrimary)
                        .textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
                .frame(maxHeight: 240)
            } else {
                Text(message.text)
                    .font(.system(size: 13.5))
                    .foregroundStyle(AppTheme.textPrimary)
                    .textSelection(.enabled)
            }
        }
    }

    private var loadingContent: some View {
        HStack(spacing: 8) {
            ProgressView().scaleEffect(0.7)
            Text(loadingPhrase)
                .font(.system(size: 12.5))
                .foregroundStyle(AppTheme.textSecondary)
                .contentTransition(.opacity)
        }
    }

    private func expandedDetail(_ resp: AskResponse) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            if let steps = resp.steps, !steps.isEmpty {
                VStack(alignment: .leading, spacing: 8) {
                    Text("HOW THE ANSWER WAS PRODUCED (STEP BY STEP)")
                        .font(.system(size: 9, weight: .bold)).foregroundStyle(AppTheme.textTertiary)
                    ForEach(Array(steps.enumerated()), id: \.element.id) { idx, step in
                        stepRow(step, isLast: idx == steps.count - 1)
                    }
                }
            }

            if !resp.toolCalls.isEmpty {
                VStack(alignment: .leading, spacing: 8) {
                    Text("TOOLS CALLED & EVIDENCE").font(.system(size: 9, weight: .bold)).foregroundStyle(AppTheme.textTertiary)
                    ForEach(resp.toolCalls) { tc in
                        VStack(alignment: .leading, spacing: 4) {
                            Text(tc.tool)
                                .font(.system(size: 11, weight: .bold, design: .monospaced))
                                .foregroundStyle(.white)
                                .padding(.horizontal, 7).padding(.vertical, 3)
                                .background(AppTheme.accentBlue, in: .capsule)
                            EvidenceView(toolCall: tc)
                        }
                    }
                }
            }

            HStack(spacing: 20) {
                stat("Prompt", "\(resp.totalPromptTokens)")
                stat("Completion", "\(resp.totalCompletionTokens)")
                stat("Total", "\(resp.totalTokens)")
                if let respondedAt = message.respondedAt {
                    stat("Responded at", timeText(respondedAt))
                }
            }
        }
        .padding(.top, 4)
    }

    private func stat(_ label: String, _ value: String) -> some View {
        VStack(alignment: .leading, spacing: 1) {
            Text(value).font(.system(size: 12, weight: .bold, design: .rounded)).foregroundStyle(AppTheme.textPrimary)
            Text(label).font(.system(size: 9)).foregroundStyle(AppTheme.textTertiary)
        }
    }

    // MARK: - Pipeline step timeline

    private func stepRow(_ step: PipelineStep, isLast: Bool) -> some View {
        HStack(alignment: .top, spacing: 10) {
            // Left rail: icon dot + connecting line.
            VStack(spacing: 0) {
                ZStack {
                    Circle().fill(stepColor(step.stage).opacity(0.18)).frame(width: 22, height: 22)
                    Image(systemName: stepIcon(step.stage))
                        .font(.system(size: 10, weight: .bold))
                        .foregroundStyle(stepColor(step.stage))
                }
                if !isLast {
                    Rectangle().fill(AppTheme.textTertiary.opacity(0.25))
                        .frame(width: 1.5).frame(maxHeight: .infinity)
                }
            }
            .frame(width: 22)

            VStack(alignment: .leading, spacing: 2) {
                Text(step.title)
                    .font(.system(size: 11.5, weight: .semibold))
                    .foregroundStyle(AppTheme.textPrimary)
                if let reason = step.reason, !reason.isEmpty {
                    (Text("Why: ").font(.system(size: 10.5, weight: .semibold)).foregroundStyle(stepColor(step.stage))
                     + Text(reason).font(.system(size: 10.5)).foregroundStyle(AppTheme.textSecondary))
                        .fixedSize(horizontal: false, vertical: true)
                        .textSelection(.enabled)
                }
                Text(step.detail)
                    .font(.system(size: 11, design: step.stage == "tool" ? .monospaced : .default))
                    .foregroundStyle(AppTheme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .textSelection(.enabled)
                    .padding(.bottom, isLast ? 0 : 8)
            }
        }
    }

    private func stepIcon(_ stage: String) -> String {
        switch stage {
        case "intent": return "brain"
        case "planning": return "list.bullet.rectangle"
        case "tool": return "magnifyingglass"
        case "completeness": return "checkmark.seal"
        case "synthesis": return "text.bubble"
        default: return "circle"
        }
    }

    private func stepColor(_ stage: String) -> Color {
        switch stage {
        case "intent": return AppTheme.accentBlue
        case "planning": return AppTheme.accentPurple
        case "tool": return AppTheme.accentGreen
        case "completeness": return AppTheme.accentOrange
        case "synthesis": return AppTheme.accentBlue
        default: return AppTheme.textTertiary
        }
    }
}

/// Fake-progress phrases cycled by the parent view's timer while waiting on the
/// blocking /api/ask call - the backend doesn't stream intermediate steps, so
/// this just gives the user a sense that something is happening.
enum LoadingPhrases {
    static let phrases = [
        "Analyzing the question...",
        "Choosing the right tool...",
        "Querying Elasticsearch...",
        "Compiling evidence...",
        "Drafting the answer...",
    ]
}
