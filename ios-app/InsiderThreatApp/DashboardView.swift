import Charts
import SwiftUI
import UniformTypeIdentifiers

/// Lenient shape for importing a question-set JSON file: only `question` is
/// required, `category`/`expected_facts` are optional (present only for
/// graded sets like eval/test_set.json).
private struct ImportedQuestion: Decodable {
    let question: String
    let category: String?
    let expectedFacts: [String: JSONValue]?
    enum CodingKeys: String, CodingKey { case question, category; case expectedFacts = "expected_facts" }
}

struct DashboardView: View {
    @Binding var items: [QAItem]
    let backendOnline: Bool
    let onRun: (QAItem) -> Void
    let onRunMany: ([QAItem]) -> Void

    @State private var selectedID: UUID?
    @State private var checkedIDs: Set<UUID> = []
    @State private var isLoadingEvalSet = false
    @State private var isImporting = false
    @State private var importError: String?
    @State private var resultsRefreshTrigger = 0

    private var selectedItem: QAItem? { items.first(where: { $0.id == selectedID }) }
    private var doneCount: Int { items.filter { if case .done = $0.state { return true }; return false }.count }
    private var checkedItems: [QAItem] { items.filter { checkedIDs.contains($0.id) } }
    private var allChecked: Bool { !items.isEmpty && checkedIDs.count == items.count }

    var body: some View {
        ScrollView {
            VStack(spacing: 20) {
                questionSetsCard

                HStack(spacing: 16) {
                    questionListPane
                    DetailView(item: selectedItem, onRun: onRun)
                        .frame(maxWidth: .infinity)
                        .cardStyle()
                }
                .frame(height: 560)

                VStack(alignment: .leading, spacing: 14) {
                    HStack {
                        VStack(alignment: .leading, spacing: 2) {
                            Text("Run History (Debug)")
                                .font(.system(size: 15, weight: .semibold))
                                .foregroundStyle(AppTheme.textPrimary)
                            Text("Only counts runs from the question sets/Debug above, excludes free-form chat.")
                                .font(.system(size: 11))
                                .foregroundStyle(AppTheme.textTertiary)
                        }
                        Spacer()
                        Button(action: { resultsRefreshTrigger += 1 }) {
                            HStack(spacing: 6) {
                                Image(systemName: "arrow.clockwise")
                                Text("Reload")
                            }
                            .font(.system(size: 11.5, weight: .semibold))
                            .foregroundStyle(AppTheme.accentGreen)
                        }
                        .buttonStyle(.plain)
                        .help("Reload data from ClickHouse - use this when a background job (e.g. the 100-question eval) is writing new data.")
                    }
                    ResultsView(sources: ["debug"], refreshTrigger: resultsRefreshTrigger)
                }
            }
            .padding(24)
        }
        .fileImporter(isPresented: $isImporting, allowedContentTypes: [.json]) { result in
            handleImport(result)
        }
        .onAppear {
            if selectedID == nil { selectedID = items.first?.id }
        }
    }

    // MARK: - Question sets

    private var questionSetsCard: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("Question sets").font(.system(size: 14, weight: .semibold)).foregroundStyle(AppTheme.textPrimary)
                Spacer()
                Text("\(items.count) questions · \(doneCount) done").font(.system(size: 11)).foregroundStyle(AppTheme.textTertiary)
            }

            VStack(spacing: 8) {
                datasetRow(
                    title: "20 general questions",
                    subtitle: "Natural-language questions, testing language understanding",
                    action: { items.append(contentsOf: SampleQuestions.general.map { QAItem(question: $0) }) }
                )
                datasetRow(
                    title: "100 graded questions",
                    subtitle: "Eval set, auto-graded correct/wrong",
                    isLoading: isLoadingEvalSet,
                    action: loadEvalSet
                )
                datasetRow(
                    title: "Import file JSON...",
                    subtitle: "[{\"question\": \"...\"}] optionally with category/expected_facts",
                    icon: "square.and.arrow.down",
                    action: { isImporting = true }
                )
            }

            if let importError {
                Text(importError).font(.system(size: 11)).foregroundStyle(AppTheme.accentRed)
            }

            Divider().opacity(0.15)

            HStack(spacing: 14) {
                Button(action: { onRunMany(items) }) {
                    HStack(spacing: 6) { Image(systemName: "play.circle.fill"); Text("Run all \(items.count) questions") }
                        .font(.system(size: 12, weight: .semibold))
                        .foregroundStyle(backendOnline ? AppTheme.accentGreen : AppTheme.textTertiary)
                }
                .buttonStyle(.plain)
                .disabled(!backendOnline || items.isEmpty)

                if !checkedIDs.isEmpty {
                    Button(action: { onRunMany(checkedItems) }) {
                        HStack(spacing: 6) { Image(systemName: "checkmark.circle.fill"); Text("Run \(checkedIDs.count) selected") }
                            .font(.system(size: 12, weight: .semibold))
                            .foregroundStyle(backendOnline ? AppTheme.accentBlue : AppTheme.textTertiary)
                    }
                    .buttonStyle(.plain)
                    .disabled(!backendOnline)
                }
            }
        }
        .padding(16)
        .frame(maxWidth: .infinity, alignment: .leading)
        .cardStyle()
    }

    private func datasetRow(title: String, subtitle: String, icon: String = "plus.circle", isLoading: Bool = false, action: @escaping () -> Void) -> some View {
        HStack(spacing: 10) {
            VStack(alignment: .leading, spacing: 2) {
                Text(title).font(.system(size: 12.5, weight: .semibold)).foregroundStyle(AppTheme.textPrimary)
                Text(subtitle).font(.system(size: 10.5)).foregroundStyle(AppTheme.textTertiary)
            }
            Spacer()
            Button(action: action) {
                if isLoading { ProgressView().scaleEffect(0.6) } else { Image(systemName: icon).font(.system(size: 13)) }
            }
            .buttonStyle(.plain)
            .foregroundStyle(AppTheme.accentGreen)
            .disabled(isLoading)
        }
        .padding(10)
        .background(Color.white.opacity(0.04), in: RoundedRectangle(cornerRadius: 10))
    }

    // MARK: - Question list

    private var questionListPane: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text("List").font(.system(size: 12, weight: .semibold)).foregroundStyle(AppTheme.textSecondary)
                Spacer()
                if !items.isEmpty {
                    Button(allChecked ? "Deselect" : "Select all") {
                        checkedIDs = allChecked ? [] : Set(items.map(\.id))
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 10.5, weight: .semibold))
                    .foregroundStyle(AppTheme.accentBlue)
                }
            }
            if items.isEmpty {
                Text("No questions yet — load a question set or type a question above.")
                    .font(.system(size: 11.5))
                    .foregroundStyle(AppTheme.textTertiary)
                    .frame(maxWidth: .infinity, minHeight: 120, alignment: .center)
                    .multilineTextAlignment(.center)
            } else {
                ScrollView {
                    LazyVStack(spacing: 2) {
                        ForEach(items) { item in
                            QuestionListRow(
                                item: item,
                                isSelected: item.id == selectedID,
                                isChecked: checkedIDs.contains(item.id),
                                onSelect: { selectedID = item.id },
                                onToggleCheck: { toggleCheck(item.id) },
                                onRun: { onRun(item) }
                            )
                        }
                    }
                }
            }
        }
        .padding(14)
        .frame(width: 340)
        .frame(maxHeight: .infinity)
        .cardStyle()
    }

    private func toggleCheck(_ id: UUID) {
        if checkedIDs.contains(id) { checkedIDs.remove(id) } else { checkedIDs.insert(id) }
    }

    // MARK: - Loading sets

    private func loadEvalSet() {
        isLoadingEvalSet = true
        Task {
            if let evalQs = try? await APIClient.evalQuestions(limit: 100) {
                items.append(contentsOf: evalQs.map { QAItem(eval: $0) })
            }
            isLoadingEvalSet = false
        }
    }

    private func handleImport(_ result: Result<URL, Error>) {
        importError = nil
        switch result {
        case .failure(let error):
            importError = "Import failed: \(error.localizedDescription)"
        case .success(let url):
            guard url.startAccessingSecurityScopedResource() else {
                importError = "No permission to read the file."
                return
            }
            defer { url.stopAccessingSecurityScopedResource() }
            do {
                let data = try Data(contentsOf: url)
                let decoded = try JSONDecoder().decode([ImportedQuestion].self, from: data)
                let newItems = decoded.map { QAItem(question: $0.question, category: $0.category, expectedFacts: $0.expectedFacts) }
                items.append(contentsOf: newItems)
            } catch {
                importError = "Malformed JSON file: \(error.localizedDescription)"
            }
        }
    }
}
