import SwiftUI

/// Lets the user browse raw Elasticsearch records: pick an index, combine several
/// field filters (AND'ed together) plus free-text search, and page through
/// results - a lightweight Kibana-Discover-style panel embedded in the dashboard.
struct DataBrowserCard: View {
    @State private var indices: [ESIndexStat] = []
    @State private var selectedIndex: String = "insider-logon"
    @State private var availableFields: [String] = []
    @State private var filters: [FilterCondition] = []
    @State private var searchText: String = ""
    @State private var page = 1
    @State private var pageSize = 20
    @State private var result: ESBrowseResponse?
    @State private var isLoading = false
    @State private var loadError: String?

    private var totalPages: Int {
        guard let result, result.total > 0 else { return 1 }
        return max(1, Int(ceil(Double(result.total) / Double(pageSize))))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                Text("Browse Data").font(.system(size: 15, weight: .semibold)).foregroundStyle(AppTheme.textPrimary)
                Spacer()
                if let result {
                    Text("\(result.total) records").font(.system(size: 11, weight: .semibold)).foregroundStyle(AppTheme.accentGreen)
                }
            }

            indexAndSearchRow
            filtersSection

            // Fixed height regardless of how many rows the current page has, so
            // paginating never changes this card's size - that size change was
            // what shifted the outer ScrollView's offset and threw the user back
            // to the top of the tab.
            Group {
                if isLoading {
                    ProgressView().frame(maxWidth: .infinity)
                } else if let loadError {
                    Text(loadError).font(.system(size: 11)).foregroundStyle(AppTheme.accentRed)
                } else if let result, !result.rows.isEmpty {
                    ScrollView {
                        RecordsTable(rows: JSONValue.tableRows(from: result.rows))
                    }
                } else {
                    Text("No matching records.").font(.system(size: 11)).foregroundStyle(AppTheme.textTertiary)
                }
            }
            .frame(maxWidth: .infinity, minHeight: 420, maxHeight: 420, alignment: .top)

            if result != nil {
                paginationRow
            }
        }
        .padding(20)
        .frame(maxWidth: .infinity, alignment: .leading)
        .cardStyle()
        .task {
            indices = (try? await APIClient.esIndicesList()) ?? []
            await loadFields()
            await search()
        }
    }

    // MARK: - Index picker + free text search

    private var indexAndSearchRow: some View {
        HStack(spacing: 10) {
            Picker("", selection: $selectedIndex) {
                ForEach(indices) { idx in
                    Text(idx.label).tag(idx.index)
                }
            }
            .labelsHidden()
            .frame(width: 160)
            .onChange(of: selectedIndex) { _, _ in
                filters = []
                page = 1
                Task { await loadFields(); await search() }
            }

            TextField("Free-text search (all fields)...", text: $searchText)
                .textFieldStyle(.plain)
                .font(.system(size: 12))
                .foregroundStyle(AppTheme.textPrimary)
                .padding(.horizontal, 10).padding(.vertical, 7)
                .background(Color.white.opacity(0.06), in: RoundedRectangle(cornerRadius: 8))
                .onSubmit { page = 1; Task { await search() } }

            Button {
                page = 1
                Task { await search() }
            } label: {
                Image(systemName: "magnifyingglass").font(.system(size: 12, weight: .semibold))
            }
            .buttonStyle(.plain)
            .foregroundStyle(AppTheme.accentGreen)
        }
    }

    // MARK: - Multi-condition filters

    private var filtersSection: some View {
        VStack(alignment: .leading, spacing: 8) {
            ForEach($filters) { $filter in
                HStack(spacing: 8) {
                    Picker("", selection: $filter.field) {
                        Text("Choose field").tag("")
                        ForEach(availableFields, id: \.self) { f in
                            Text(f).tag(f)
                        }
                    }
                    .labelsHidden()
                    .frame(width: 130)

                    TextField("Value...", text: $filter.value)
                        .textFieldStyle(.plain)
                        .font(.system(size: 12))
                        .foregroundStyle(AppTheme.textPrimary)
                        .padding(.horizontal, 10).padding(.vertical, 6)
                        .background(Color.white.opacity(0.06), in: RoundedRectangle(cornerRadius: 8))
                        .onSubmit { page = 1; Task { await search() } }

                    Button(action: { removeFilter(filter.id) }) {
                        Image(systemName: "xmark.circle.fill").font(.system(size: 13)).foregroundStyle(AppTheme.textTertiary)
                    }
                    .buttonStyle(.plain)
                }
            }

            HStack(spacing: 14) {
                Button(action: addFilter) {
                    HStack(spacing: 4) { Image(systemName: "plus"); Text("Add condition") }
                        .font(.system(size: 11, weight: .semibold))
                        .foregroundStyle(AppTheme.accentBlue)
                }
                .buttonStyle(.plain)
                .disabled(availableFields.isEmpty)

                if !filters.isEmpty {
                    Button("Apply") { page = 1; Task { await search() } }
                        .buttonStyle(.plain)
                        .font(.system(size: 11, weight: .semibold))
                        .foregroundStyle(AppTheme.accentGreen)

                    Button("Clear all") { filters = []; page = 1; Task { await search() } }
                        .buttonStyle(.plain)
                        .font(.system(size: 11))
                        .foregroundStyle(AppTheme.textTertiary)
                }
            }
        }
    }

    private func addFilter() {
        filters.append(FilterCondition(field: availableFields.first ?? ""))
    }

    private func removeFilter(_ id: UUID) {
        filters.removeAll { $0.id == id }
        page = 1
        Task { await search() }
    }

    // MARK: - Pagination

    private var paginationRow: some View {
        HStack {
            Text("Trang \(page)/\(totalPages)").font(.system(size: 11)).foregroundStyle(AppTheme.textTertiary)
            Spacer()
            Button(action: { changePage(page - 1) }) {
                Image(systemName: "chevron.left").font(.system(size: 11, weight: .bold))
            }
            .buttonStyle(.plain)
            .disabled(page <= 1)
            .foregroundStyle(page <= 1 ? AppTheme.textTertiary : AppTheme.accentGreen)

            Button(action: { changePage(page + 1) }) {
                Image(systemName: "chevron.right").font(.system(size: 11, weight: .bold))
            }
            .buttonStyle(.plain)
            .disabled(page >= totalPages)
            .foregroundStyle(page >= totalPages ? AppTheme.textTertiary : AppTheme.accentGreen)
        }
        .padding(.top, 4)
    }

    private func changePage(_ newPage: Int) {
        guard newPage >= 1, newPage <= totalPages else { return }
        page = newPage
        Task { await search() }
    }

    // MARK: - Networking

    private func loadFields() async {
        availableFields = (try? await APIClient.esFields(index: selectedIndex)) ?? []
    }

    private func search() async {
        isLoading = true
        loadError = nil
        defer { isLoading = false }
        do {
            result = try await APIClient.esBrowse(index: selectedIndex, page: page, pageSize: pageSize, q: searchText, filters: filters)
        } catch {
            loadError = "Query error: \(error.localizedDescription)"
        }
    }
}
