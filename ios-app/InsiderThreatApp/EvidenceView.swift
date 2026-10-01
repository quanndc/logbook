import SwiftUI

/// Renders the raw data a tool call returned, as proof behind the agent's prose
/// answer - a summary line plus a small table of the actual matched records
/// (or pretty-printed JSON for tools like compute_risk_score with no `events`).
struct EvidenceView: View {
    let toolCall: ToolCall
    @State private var expanded = false

    private var rows: [[(String, String)]] { toolCall.result.evidenceRows }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Button {
                withAnimation(.easeInOut(duration: 0.15)) { expanded.toggle() }
            } label: {
                HStack(spacing: 6) {
                    Image(systemName: "checkmark.seal.fill").font(.system(size: 10)).foregroundStyle(AppTheme.accentGreen)
                    Text(toolCall.result.summaryText ?? "View evidence")
                        .font(.system(size: 11))
                        .foregroundStyle(AppTheme.textSecondary)
                        .multilineTextAlignment(.leading)
                        .fixedSize(horizontal: false, vertical: true)
                    Spacer()
                    Image(systemName: expanded ? "chevron.up" : "chevron.down")
                        .font(.system(size: 8))
                        .foregroundStyle(AppTheme.textTertiary)
                }
            }
            .buttonStyle(.plain)

            if expanded {
                if case .null = toolCall.result {
                    Text("Old record, no detailed evidence data was saved.")
                        .font(.system(size: 10.5))
                        .foregroundStyle(AppTheme.textTertiary)
                } else if !rows.isEmpty {
                    let total = toolCall.result.totalMatched ?? rows.count
                    let source: RecordsTable.ExtendedSource? =
                        (total > rows.count && EvidenceView.pagingSupportedTools.contains(toolCall.tool))
                        ? RecordsTable.ExtendedSource(tool: toolCall.tool, args: toolCall.args, totalMatched: total)
                        : nil
                    RecordsTable(rows: rows, extendedSource: source)
                } else {
                    let pretty = toolCall.result.prettyPrinted
                    if !pretty.isEmpty {
                        // No `events` array here (e.g. compute_risk_score, aggregate_by_user)
                        // so there's nothing to paginate - just cap the height and let it
                        // scroll internally instead of growing the card indefinitely.
                        ScrollView {
                            Text(pretty)
                                .font(.system(size: 10, design: .monospaced))
                                .foregroundStyle(AppTheme.textSecondary)
                                .textSelection(.enabled)
                                .frame(maxWidth: .infinity, alignment: .leading)
                        }
                        .frame(maxHeight: 260)
                        .padding(10)
                        .background(Color.black.opacity(0.2), in: RoundedRectangle(cornerRadius: 8))
                    }
                }
            }
        }
    }

    /// Tool names the backend's /api/tool-evidence-page endpoint knows how to
    /// re-run with a different offset - must match ui/server.py's EVIDENCE_HANDLERS.
    private static let pagingSupportedTools: Set<String> = [
        "search_logon_events", "search_device_events", "search_file_events",
        "search_email_events", "search_http_events", "search_system_events",
    ]
}

/// Generic table renderer for an array of [(field, value)] rows - used to show
/// both tool-call evidence and raw records browsed from Elasticsearch. Paginates
/// client-side at 10 rows/page so a big sample doesn't turn into one giant
/// unscrollable wall of rows. When `extendedSource` is set, paging past the rows
/// already in hand fetches further pages straight from ES instead of stopping at
/// whatever small sample the agent itself kept.
struct RecordsTable: View {
    let rows: [[(String, String)]]
    var extendedSource: ExtendedSource? = nil
    private let pageSize = 10

    struct ExtendedSource {
        let tool: String
        let args: [String: AnyCodable]
        let totalMatched: Int
    }

    @State private var page = 1
    @State private var fetchedPages: [Int: [[(String, String)]]] = [:]
    @State private var isLoadingPage = false
    @State private var pageLoadError: String?

    /// How many pages the `rows` already in hand cover on their own, with no fetch.
    private var localPageCount: Int { max(1, Int(ceil(Double(rows.count) / Double(pageSize)))) }

    private var totalPages: Int {
        let total = extendedSource?.totalMatched ?? rows.count
        return max(1, Int(ceil(Double(total) / Double(pageSize))))
    }

    private var pagedRows: [[(String, String)]] {
        if page <= localPageCount {
            let start = (page - 1) * pageSize
            let end = min(start + pageSize, rows.count)
            guard start < end else { return [] }
            return Array(rows[start..<end])
        }
        return fetchedPages[page] ?? []
    }

    /// Some fields (like ES doc `id`) are much longer than others - give each
    /// named column its own minimum width instead of one-size-fits-all, and add
    /// real spacing between columns so values don't run into each other.
    private func columnWidth(_ name: String) -> CGFloat {
        switch name.lowercased() {
        case "id": return 230
        case "date", "ts", "@timestamp", "start", "end": return 150
        case "message", "content", "answer", "url": return 260
        default: return 110
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            let columns = rows.first?.map { $0.0 } ?? []
            ScrollView(.horizontal, showsIndicators: false) {
                VStack(alignment: .leading, spacing: 0) {
                    // Header stays put; only the data rows below scroll vertically,
                    // so within a page you can also just scroll instead of paging.
                    HStack(spacing: 24) {
                        ForEach(columns, id: \.self) { col in
                            Text(col.uppercased())
                                .font(.system(size: 9, weight: .bold))
                                .foregroundStyle(AppTheme.textTertiary)
                                .lineLimit(1)
                                .truncationMode(.tail)
                                .frame(width: columnWidth(col), alignment: .leading)
                        }
                    }
                    .padding(.bottom, 6)
                    Divider().opacity(0.15)

                    ScrollView(.vertical, showsIndicators: true) {
                        VStack(alignment: .leading, spacing: 0) {
                            if isLoadingPage && pagedRows.isEmpty {
                                HStack { Spacer(); ProgressView().scaleEffect(0.7); Spacer() }
                                    .padding(.vertical, 20)
                            } else {
                                ForEach(Array(pagedRows.enumerated()), id: \.offset) { _, row in
                                    HStack(spacing: 24) {
                                        ForEach(row, id: \.0) { field in
                                            Text(field.1)
                                                .font(.system(size: 10.5, design: .monospaced))
                                                .foregroundStyle(AppTheme.textPrimary)
                                                .lineLimit(1)
                                                .truncationMode(.tail)
                                                .help(field.1)
                                                .frame(width: columnWidth(field.0), alignment: .leading)
                                        }
                                    }
                                    .padding(.vertical, 6)
                                    Divider().opacity(0.08)
                                }
                            }
                        }
                    }
                    // When there's more than one page, force a fixed (not just capped)
                    // height so the card's total size never changes between pages - a
                    // partial last page or the loading spinner would otherwise shrink
                    // it, which shifts everything below and throws the enclosing tab's
                    // scroll position back to the top. Sized to roughly fit exactly one
                    // full page (10 rows) so a partial last page leaves as little unused
                    // space as possible. A single-page table still just shrinks to fit
                    // its (small) content as before.
                    .frame(minHeight: totalPages > 1 ? 270 : nil, maxHeight: 270)
                }
            }

            if let pageLoadError {
                Text(pageLoadError).font(.system(size: 9.5)).foregroundStyle(AppTheme.accentRed)
            }

            if totalPages > 1 {
                HStack {
                    let countLabel = extendedSource != nil ? "\(extendedSource!.totalMatched) rows" : "\(rows.count) rows"
                    Text("Trang \(page)/\(totalPages) · \(countLabel)").font(.system(size: 9.5)).foregroundStyle(AppTheme.textTertiary)
                    Spacer()
                    Button(action: { goToPage(page - 1) }) {
                        Image(systemName: "chevron.left").font(.system(size: 10, weight: .bold))
                    }
                    .buttonStyle(.plain)
                    .disabled(page <= 1)
                    .foregroundStyle(page <= 1 ? AppTheme.textTertiary : AppTheme.accentGreen)

                    Button(action: { goToPage(page + 1) }) {
                        Image(systemName: "chevron.right").font(.system(size: 10, weight: .bold))
                    }
                    .buttonStyle(.plain)
                    .disabled(page >= totalPages)
                    .foregroundStyle(page >= totalPages ? AppTheme.textTertiary : AppTheme.accentGreen)
                }
            }
        }
        .padding(10)
        .background(Color.black.opacity(0.2), in: RoundedRectangle(cornerRadius: 8))
    }

    private func goToPage(_ newPage: Int) {
        guard newPage >= 1, newPage <= totalPages else { return }
        page = newPage
        guard let source = extendedSource, page > localPageCount, fetchedPages[page] == nil else { return }
        pageLoadError = nil
        Task {
            isLoadingPage = true
            defer { isLoadingPage = false }
            do {
                let resp = try await APIClient.toolEvidencePage(tool: source.tool, args: source.args, page: page, pageSize: pageSize)
                fetchedPages[page] = JSONValue.tableRows(from: resp.events)
            } catch {
                pageLoadError = "Could not load page \(page): \(error.localizedDescription)"
            }
        }
    }
}
