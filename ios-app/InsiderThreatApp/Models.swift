import Foundation

struct ToolCall: Decodable, Identifiable {
    let id = UUID()
    let tool: String
    let args: [String: AnyCodable]
    let result: JSONValue

    enum CodingKeys: String, CodingKey { case tool, args, result }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        tool = try c.decode(String.self, forKey: .tool)
        args = try c.decodeIfPresent([String: AnyCodable].self, forKey: .args) ?? [:]
        // Older history rows (logged before evidence support was added) have no
        // `result` key at all - default to .null instead of failing the whole decode.
        result = try c.decodeIfPresent(JSONValue.self, forKey: .result) ?? .null
    }
}

/// Loosely-typed JSON value so we can decode the tool `args` dict (mixed string/int/bool)
/// without hand-writing a case for every possible shape. Also re-encodable, so the
/// same args a tool call was originally made with can be replayed against the
/// evidence-paging endpoint to fetch further pages of the same query.
struct AnyCodable: Codable {
    let value: Any

    init(from decoder: Decoder) throws {
        let container = try decoder.singleValueContainer()
        if let v = try? container.decode(String.self) { value = v }
        else if let v = try? container.decode(Int.self) { value = v }
        else if let v = try? container.decode(Double.self) { value = v }
        else if let v = try? container.decode(Bool.self) { value = v }
        else { value = "null" }
    }

    func encode(to encoder: Encoder) throws {
        var container = encoder.singleValueContainer()
        switch value {
        case let v as String: try container.encode(v)
        case let v as Int: try container.encode(v)
        case let v as Double: try container.encode(v)
        case let v as Bool: try container.encode(v)
        default: try container.encodeNil()
        }
    }

    var displayString: String {
        switch value {
        case let s as String: return s
        case let i as Int: return "\(i)"
        case let d as Double: return "\(d)"
        case let b as Bool: return b ? "true" : "false"
        default: return "\(value)"
        }
    }
}

/// One stage in the agent's A->Z pipeline, shown as a timeline in the UI.
struct PipelineStep: Decodable, Identifiable {
    let id = UUID()
    let stage: String   // intent | planning | tool | completeness | synthesis
    let title: String
    let detail: String
    let reason: String?
    enum CodingKeys: String, CodingKey { case stage, title, detail, reason }
}

struct AskResponse: Decodable {
    let question: String
    let answer: String
    let toolCalls: [ToolCall]
    let steps: [PipelineStep]?
    let totalPromptTokens: Int
    let totalCompletionTokens: Int
    let totalTokens: Int
    let verdict: String?
    let gradingReason: String?

    enum CodingKeys: String, CodingKey {
        case question, answer, verdict, steps
        case toolCalls = "tool_calls"
        case totalPromptTokens = "total_prompt_tokens"
        case totalCompletionTokens = "total_completion_tokens"
        case totalTokens = "total_tokens"
        case gradingReason = "grading_reason"
    }
}

/// Fully general JSON value - used to pass `expected_facts` through opaquely
/// (decoded from /api/eval-questions, re-encoded verbatim into /api/ask).
indirect enum JSONValue: Codable {
    case string(String), int(Int), double(Double), bool(Bool)
    case object([String: JSONValue]), array([JSONValue]), null

    init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if let v = try? c.decode(Int.self) { self = .int(v) }
        else if let v = try? c.decode(Double.self) { self = .double(v) }
        else if let v = try? c.decode(Bool.self) { self = .bool(v) }
        else if let v = try? c.decode(String.self) { self = .string(v) }
        else if let v = try? c.decode([String: JSONValue].self) { self = .object(v) }
        else if let v = try? c.decode([JSONValue].self) { self = .array(v) }
        else { self = .null }
    }

    func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        switch self {
        case .string(let v): try c.encode(v)
        case .int(let v): try c.encode(v)
        case .double(let v): try c.encode(v)
        case .bool(let v): try c.encode(v)
        case .object(let v): try c.encode(v)
        case .array(let v): try c.encode(v)
        case .null: try c.encodeNil()
        }
    }

    /// Short human-readable rendering for a scalar, used for table cells.
    var displayString: String {
        switch self {
        case .string(let v): return v
        case .int(let v): return "\(v)"
        case .double(let v): return "\(v)"
        case .bool(let v): return v ? "true" : "false"
        case .null: return "—"
        case .array(let v): return "[\(v.count)]"
        case .object: return "{…}"
        }
    }

    subscript(key: String) -> JSONValue? {
        if case .object(let dict) = self { return dict[key] }
        return nil
    }

    /// The tool result's natural-language summary line, if present.
    var summaryText: String? {
        if case .string(let s)? = self["summary"] { return s }
        return nil
    }

    /// The true total ES hit count a search_* tool found, independent of how many
    /// sample rows it actually returned in `events`.
    var totalMatched: Int? {
        if case .int(let n)? = self["total_matched"] { return n }
        return nil
    }

    /// The raw sample records a search_* tool returned (its `events` array),
    /// each as an ordered [(field, value)] list so evidence renders as a table.
    var evidenceRows: [[(String, String)]] {
        guard case .array(let events)? = self["events"] else { return [] }
        return JSONValue.tableRows(from: events)
    }

    /// Converts a flat array of JSON objects (e.g. raw ES `_source` docs from the
    /// browse endpoint) into ordered [(field, value)] rows for generic table display.
    static func tableRows(from objects: [JSONValue]) -> [[(String, String)]] {
        objects.compactMap { obj in
            guard case .object(let fields) = obj else { return nil }
            return fields.sorted(by: { $0.key < $1.key }).map { ($0.key, $0.value.displayString) }
        }
    }

    /// Pretty-printed fallback for tool results with no `events` (e.g. risk score, aggregates).
    var prettyPrinted: String {
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
        guard let data = try? encoder.encode(self), let s = String(data: data, encoding: .utf8) else { return "" }
        return s
    }
}

struct EvalQuestion: Decodable, Identifiable {
    let id: Int
    let category: String
    let question: String
    let expectedFacts: [String: JSONValue]
    let groundTruthSource: String

    enum CodingKeys: String, CodingKey {
        case id, category, question
        case expectedFacts = "expected_facts"
        case groundTruthSource = "ground_truth_source"
    }
}

enum AskState: Equatable {
    case idle
    case loading
    case done(AskResponse)
    case error(String)

    static func == (lhs: AskState, rhs: AskState) -> Bool {
        switch (lhs, rhs) {
        case (.idle, .idle), (.loading, .loading): return true
        case (.error(let a), .error(let b)): return a == b
        case (.done(let a), .done(let b)): return a.answer == b.answer
        default: return false
        }
    }
}

struct QAItem: Identifiable {
    let id = UUID()
    let question: String
    var state: AskState = .idle
    var category: String? = nil
    var expectedFacts: [String: JSONValue]? = nil

    init(question: String, category: String? = nil, expectedFacts: [String: JSONValue]? = nil) {
        self.question = question
        self.category = category
        self.expectedFacts = expectedFacts
    }

    init(eval q: EvalQuestion) {
        self.question = q.question
        self.category = q.category
        self.expectedFacts = q.expectedFacts
    }
}

struct ESIndexStat: Decodable, Identifiable {
    var id: String { index }
    let index: String
    let label: String
    let count: Int
}

struct FilterCondition: Identifiable {
    let id = UUID()
    var field: String
    var value: String = ""
}

struct FacetBucket: Decodable {
    let key: String
    let count: Int
}

struct ESFacetResponse: Decodable {
    let field: String
    let buckets: [FacetBucket]

    /// Reuses PieChartWithHover (which plots [ESIndexStat]) for facet buckets too.
    var asIndexStats: [ESIndexStat] {
        buckets.map { ESIndexStat(index: $0.key, label: $0.key, count: $0.count) }
    }
}

/// Response from /api/tool-evidence-page - one further page of raw records for a
/// search_* tool call, fetched directly from ES with the same args the agent
/// originally called the tool with (so the evidence table can browse past the
/// small sample the agent kept for itself).
struct ToolEvidencePageResponse: Decodable {
    let total: Int
    let page: Int
    let pageSize: Int
    let events: [JSONValue]

    enum CodingKeys: String, CodingKey {
        case total, page, events
        case pageSize = "page_size"
    }
}

struct ESBrowseResponse: Decodable {
    let total: Int
    let page: Int
    let pageSize: Int
    let rows: [JSONValue]

    enum CodingKeys: String, CodingKey {
        case total, page, rows
        case pageSize = "page_size"
    }
}

struct ESStatsResponse: Decodable {
    let indices: [ESIndexStat]
    let totalDocs: Int

    enum CodingKeys: String, CodingKey {
        case indices
        case totalDocs = "total_docs"
    }
}

struct DateRange: Decodable {
    let min: String?
    let max: String?
}

struct TopUserStat: Decodable, Identifiable {
    var id: String { user }
    let user: String
    let totalEvents: Int
    enum CodingKeys: String, CodingKey { case user; case totalEvents = "total_events" }
}

struct InsiderStatsGroup: Decodable {
    let indices: [ESIndexStat]
    let totalDocs: Int
    let distinctUsers: Int
    let dateRange: DateRange
    let topUsers: [TopUserStat]

    enum CodingKeys: String, CodingKey {
        case indices
        case totalDocs = "total_docs"
        case distinctUsers = "distinct_users"
        case dateRange = "date_range"
        case topUsers = "top_users"
    }
}

struct InfraStatsGroup: Decodable {
    let indices: [ESIndexStat]
    let totalDocs: Int
    let distinctHosts: Int
    let dateRange: DateRange
    let severityBreakdown: [String: Int]

    enum CodingKeys: String, CodingKey {
        case indices
        case totalDocs = "total_docs"
        case distinctHosts = "distinct_hosts"
        case dateRange = "date_range"
        case severityBreakdown = "severity_breakdown"
    }
}

struct ESStatsFullResponse: Decodable {
    let insider: InsiderStatsGroup
    let infra: InfraStatsGroup
}

struct ResultsSummary: Decodable {
    let totalRuns: Int
    let gradedRuns: Int
    let correct: Int
    let partial: Int
    let wrong: Int
    let accuracy: Double?
    let totalTokens: Int
    let avgTokens: Int
    let avgElapsedMs: Int

    enum CodingKeys: String, CodingKey {
        case totalRuns = "total_runs"
        case gradedRuns = "graded_runs"
        case correct, partial, wrong, accuracy
        case totalTokens = "total_tokens"
        case avgTokens = "avg_tokens"
        case avgElapsedMs = "avg_elapsed_ms"
    }
}

struct CategoryResult: Decodable, Identifiable {
    var id: String { category }
    let category: String
    let n: Int
    let correct: Int
    let partial: Int
    let wrong: Int
    let avgTokens: Int
    enum CodingKeys: String, CodingKey { case category, n, correct, partial, wrong; case avgTokens = "avg_tokens" }
}

struct ToolFrequency: Decodable, Identifiable {
    var id: String { tool }
    let tool: String
    let count: Int
}

struct RecentRun: Decodable, Identifiable {
    var id: String { ts + question }
    let ts: String
    let source: String
    let category: String
    let question: String
    let answer: String
    let verdict: String
    let totalTokens: Int
    let promptTokens: Int
    let completionTokens: Int
    let elapsedMs: Int
    let expectedFacts: String   // raw JSON string, '' if not graded
    let gradingReason: String   // e.g. "expected=6, found 6 (exact match)", '' if not graded
    let toolCalls: [ToolCall]

    enum CodingKeys: String, CodingKey {
        case ts, source, category, question, answer, verdict
        case totalTokens = "total_tokens"
        case promptTokens = "prompt_tokens"
        case completionTokens = "completion_tokens"
        case elapsedMs = "elapsed_ms"
        case expectedFacts = "expected_facts"
        case gradingReason = "grading_reason"
        case toolCalls = "tool_calls"
    }

    /// Pretty-prints the raw expected_facts JSON for display, or nil if not graded.
    var expectedFactsDisplay: String? {
        guard !expectedFacts.isEmpty, let data = expectedFacts.data(using: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: data),
              let pretty = try? JSONSerialization.data(withJSONObject: obj, options: [.prettyPrinted, .sortedKeys]) else {
            return expectedFacts.isEmpty ? nil : expectedFacts
        }
        return String(data: pretty, encoding: .utf8)
    }

    private static let tsFormatter: DateFormatter = {
        let f = DateFormatter()
        f.dateFormat = "yyyy-MM-dd'T'HH:mm:ss.SSSSSS"
        f.timeZone = TimeZone(identifier: "UTC")
        return f
    }()

    /// ClickHouse timestamps come back as UTC ISO strings with microseconds.
    var timestamp: Date { Self.tsFormatter.date(from: ts) ?? Date() }

    /// Reconstructs an `AskResponse` from a persisted history row - lets chat
    /// history restored from the DB reuse the exact same detail/evidence UI as a
    /// live answer.
    var asAskResponse: AskResponse {
        AskResponse(
            question: question, answer: answer, toolCalls: toolCalls, steps: nil,
            totalPromptTokens: promptTokens, totalCompletionTokens: completionTokens,
            totalTokens: totalTokens, verdict: verdict.isEmpty ? nil : verdict,
            gradingReason: gradingReason.isEmpty ? nil : gradingReason
        )
    }
}

struct ResultsSummaryResponse: Decodable {
    let summary: ResultsSummary
    let byCategory: [CategoryResult]
    let toolFrequency: [ToolFrequency]
    let recent: [RecentRun]

    enum CodingKeys: String, CodingKey {
        case summary
        case byCategory = "by_category"
        case toolFrequency = "tool_frequency"
        case recent
    }
}

struct ChatMessage: Identifiable {
    let id = UUID()
    let role: Role
    var text: String
    var response: AskResponse?
    var isLoading: Bool
    let sentAt: Date
    var respondedAt: Date?

    enum Role { case user, agent }

    init(role: Role, text: String, response: AskResponse? = nil, isLoading: Bool = false,
         sentAt: Date = Date(), respondedAt: Date? = nil) {
        self.role = role
        self.text = text
        self.response = response
        self.isLoading = isLoading
        self.sentAt = sentAt
        self.respondedAt = respondedAt
    }
}
