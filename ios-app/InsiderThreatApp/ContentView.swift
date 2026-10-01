import SwiftUI

struct ContentView: View {
    @State private var items: [QAItem] = []
    @State private var selectedTab: AppTab = .chat
    @State private var isRunningAll = false
    @State private var autoRun = false
    @State private var backendOnline = true
    @StateObject private var chatStore = ChatStore()

    var body: some View {
        HStack(spacing: 0) {
            AppSidebar(selectedTab: $selectedTab, backendOnline: backendOnline)

            VStack(spacing: 0) {
                if selectedTab != .chat {
                    AppTopBar(eyebrow: selectedTab.eyebrow, title: selectedTab.rawValue, autoRun: $autoRun)
                }

                Group {
                    switch selectedTab {
                    case .chat:
                        ChatTabView(store: chatStore)
                    case .debug:
                        DashboardView(
                            items: $items,
                            backendOnline: backendOnline,
                            onRun: run,
                            onRunMany: { subset in Task { await runMany(subset) } }
                        )
                    case .esData:
                        ESDataView()
                    }
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
        }
        .background(AppTheme.pageBackground)
        .preferredColorScheme(.dark)
        .task { await checkHealth() }
    }

    private func checkHealth() async {
        while true {
            backendOnline = (try? await APIClient.health()) ?? false
            try? await Task.sleep(nanoseconds: 8_000_000_000)
        }
    }

    private func run(_ item: QAItem) {
        guard let idx = items.firstIndex(where: { $0.id == item.id }) else { return }
        items[idx].state = .loading
        Task {
            do {
                // "debug" covers every run started from the Debug tab, whether it's
                // an ungraded question or a graded eval_set one (that distinction
                // already lives in the `category`/`expected_facts` columns).
                let resp = try await APIClient.ask(
                    item.question,
                    category: item.category,
                    expectedFacts: item.expectedFacts,
                    source: "debug"
                )
                if let i = items.firstIndex(where: { $0.id == item.id }) {
                    items[i].state = .done(resp)
                }
                backendOnline = true
            } catch {
                if let i = items.firstIndex(where: { $0.id == item.id }) {
                    items[i].state = .error(error.localizedDescription)
                }
                backendOnline = false
            }
        }
    }

    /// Runs a chosen subset of items sequentially (the local model handles one
    /// request at a time). Used for both "Run all" and "Run selected".
    private func runMany(_ subset: [QAItem]) async {
        isRunningAll = true
        defer { isRunningAll = false }
        for item in subset {
            if case .loading = item.state { continue }
            run(item)
            while true {
                try? await Task.sleep(nanoseconds: 500_000_000)
                if let current = items.first(where: { $0.id == item.id }),
                   current.state != .loading {
                    break
                }
            }
        }
    }
}

#Preview {
    ContentView()
}
