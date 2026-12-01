import SwiftUI

/// The "Overview" tab is now a plain chat screen: centered message column,
/// input bar pinned at the bottom-center. Question-set management/import/batch
/// runs live in the separate Debug tab instead. All state lives in `store`
/// (owned by ContentView) so it survives this view being torn down on tab switch.
struct ChatTabView: View {
    @ObservedObject var store: ChatStore
    @State private var confirmClear = false

    var body: some View {
        VStack(spacing: 0) {
            headerBar

            ScrollViewReader { proxy in
                ScrollView {
                    VStack(spacing: 14) {
                        if store.isLoadingHistory {
                            ProgressView().frame(maxWidth: .infinity, minHeight: 120)
                        } else if store.messages.isEmpty {
                            emptyState
                        }
                        ForEach(store.messages) { msg in
                            ChatMessageRow(
                                message: msg,
                                loadingPhrase: LoadingPhrases.phrases[store.loadingPhraseIndex % LoadingPhrases.phrases.count]
                            )
                            .id(msg.id)
                        }
                    }
                    .frame(maxWidth: 900)
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 20)
                }
                .onChange(of: store.messages.count) { _, _ in
                    if let last = store.messages.last {
                        withAnimation { proxy.scrollTo(last.id, anchor: .bottom) }
                    }
                }
            }

            inputBar
        }
        .background(AppTheme.pageBackground)
        .task { await store.loadHistoryIfNeeded() }
    }

    /// Top bar with the "Clear chat" button. Disabled while a question is in flight or
    /// when there is nothing to clear.
    private var headerBar: some View {
        HStack {
            Spacer()
            Button {
                confirmClear = true
            } label: {
                Label("Clear chat", systemImage: "trash")
                    .font(.system(size: 11.5, weight: .semibold))
                    .foregroundStyle(AppTheme.textSecondary)
                    .padding(.horizontal, 10).padding(.vertical, 6)
                    .background(Color.white.opacity(0.06), in: RoundedRectangle(cornerRadius: 8))
            }
            .buttonStyle(.plain)
            .disabled(store.messages.isEmpty || store.isSending)
            .opacity(store.messages.isEmpty || store.isSending ? 0.4 : 1)
            .confirmationDialog("Clear the chat history?", isPresented: $confirmClear, titleVisibility: .visible) {
                Button("Clear chat", role: .destructive) { store.clearHistory() }
                Button("Cancel", role: .cancel) {}
            } message: {
                Text("This empties the conversation. The records stay in the database (Results/Debug stats are not affected).")
            }
        }
        .padding(.horizontal, 20)
        .padding(.vertical, 8)
        .frame(maxWidth: 900)
        .frame(maxWidth: .infinity)
    }

    private var emptyState: some View {
        VStack(spacing: 10) {
            Image(systemName: "bubble.left.and.bubble.right").font(.system(size: 34)).foregroundStyle(AppTheme.textTertiary)
            Text("Ask the agent anything about insider threats or the system")
                .font(.system(size: 13)).foregroundStyle(AppTheme.textSecondary)
        }
        .frame(maxWidth: .infinity, minHeight: 240)
    }

    private var inputBar: some View {
        HStack(spacing: 10) {
            TextField("Type a question...", text: $store.input, axis: .vertical)
                .textFieldStyle(.plain)
                .font(.system(size: 13.5))
                .foregroundStyle(AppTheme.textPrimary)
                .padding(.horizontal, 16).padding(.vertical, 12)
                .background(Color.white.opacity(0.06), in: RoundedRectangle(cornerRadius: 16))
                .lineLimit(1...4)
                .onSubmit { store.send() }
                .disabled(store.isSending)

            Button(action: { store.send() }) {
                Image(systemName: "arrow.up")
                    .font(.system(size: 14, weight: .bold))
                    .foregroundStyle(Color.black)
                    .padding(12)
                    .background(AppTheme.accentGreen, in: Circle())
            }
            .buttonStyle(.plain)
            .disabled(store.input.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || store.isSending)
            .opacity(store.isSending ? 0.5 : 1)
        }
        .padding(.horizontal, 20)
        .padding(.vertical, 16)
        .frame(maxWidth: 900)
        .frame(maxWidth: .infinity)
        .background(AppTheme.panelBackground)
    }
}
