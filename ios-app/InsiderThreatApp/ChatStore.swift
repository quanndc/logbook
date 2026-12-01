import Foundation

/// Owns all chat state as an ObservableObject instead of `@State` inside
/// ChatTabView - a plain View struct gets destroyed and recreated every time
/// SwiftUI's tab `switch` moves away from `.chat` and back, which was wiping
/// the in-progress conversation. This object is held by ContentView (which
/// never gets torn down), so it survives tab switches.
@MainActor
final class ChatStore: ObservableObject {
    @Published var messages: [ChatMessage] = []
    @Published var input: String = ""
    @Published var isSending = false
    @Published var loadingPhraseIndex = 0
    @Published var isLoadingHistory = true

    private var loadingTask: Task<Void, Never>?
    private var didLoadHistory = false

    /// "Clear chat" does NOT delete the server-side records (they also feed the Results
    /// stats and are the only copy of past runs). It stores a cutoff time instead, and
    /// restore below only shows exchanges newer than it - so the chat stays empty after
    /// an app restart while the data stays intact.
    private static let clearedAtKey = "chatClearedAt"
    private var clearedAt: Date {
        let t = UserDefaults.standard.double(forKey: Self.clearedAtKey)
        return t > 0 ? Date(timeIntervalSince1970: t) : .distantPast
    }

    func clearHistory() {
        guard !isSending else { return }
        UserDefaults.standard.set(Date().timeIntervalSince1970, forKey: Self.clearedAtKey)
        messages = []
        didLoadHistory = true   // don't re-fetch and bring the hidden history back
        isLoadingHistory = false
    }

    /// Chat exchanges are persisted server-side (source='chat' in ClickHouse) so
    /// this history survives app restarts too - restore it as user/agent message
    /// pairs, oldest first. Only runs once per app launch (guarded), so switching
    /// back to the tab doesn't re-fetch and clobber messages sent in the meantime.
    func loadHistoryIfNeeded() async {
        guard !didLoadHistory else { return }
        didLoadHistory = true
        defer { isLoadingHistory = false }
        guard let data = try? await APIClient.resultsSummary(sources: ["chat"]) else { return }
        let cutoff = clearedAt
        let chronological = data.recent.filter { $0.timestamp > cutoff }.sorted { $0.ts < $1.ts }
        var restored: [ChatMessage] = []
        for run in chronological {
            let t = run.timestamp
            restored.append(ChatMessage(role: .user, text: run.question, sentAt: t))
            restored.append(ChatMessage(role: .agent, text: run.answer, response: run.asAskResponse, sentAt: t, respondedAt: t))
        }
        messages = restored
    }

    func send() {
        let text = input.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { return }
        input = ""
        messages.append(ChatMessage(role: .user, text: text))
        let agentIdx = messages.count
        messages.append(ChatMessage(role: .agent, text: "", isLoading: true))
        isSending = true
        startLoadingAnimation()

        Task {
            do {
                let resp = try await APIClient.ask(text, source: "chat")
                messages[agentIdx] = ChatMessage(role: .agent, text: resp.answer, response: resp, respondedAt: Date())
            } catch {
                messages[agentIdx] = ChatMessage(role: .agent, text: "Error: \(error.localizedDescription)", respondedAt: Date())
            }
            isSending = false
            stopLoadingAnimation()
        }
    }

    private func startLoadingAnimation() {
        loadingPhraseIndex = 0
        loadingTask?.cancel()
        loadingTask = Task {
            while !Task.isCancelled {
                try? await Task.sleep(nanoseconds: 1_600_000_000)
                guard !Task.isCancelled else { break }
                loadingPhraseIndex += 1
            }
        }
    }

    private func stopLoadingAnimation() {
        loadingTask?.cancel()
        loadingTask = nil
    }
}
