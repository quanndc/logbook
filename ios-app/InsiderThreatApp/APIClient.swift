import Foundation

enum APIClient {
    // iOS Simulator can reach the Mac's own localhost directly.
    static let baseURL = URL(string: "http://127.0.0.1:5050")!

    private struct AskRequest: Encodable {
        let question: String
        let category: String?
        let expectedFacts: [String: JSONValue]?
        let source: String
        enum CodingKeys: String, CodingKey { case question, category, source; case expectedFacts = "expected_facts" }
    }

    static func ask(_ question: String, category: String? = nil, expectedFacts: [String: JSONValue]? = nil, source: String = "chat") async throws -> AskResponse {
        var request = URLRequest(url: baseURL.appendingPathComponent("api/ask"))
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try JSONEncoder().encode(AskRequest(question: question, category: category, expectedFacts: expectedFacts, source: source))
        request.timeoutInterval = 180

        let (data, response) = try await URLSession.shared.data(for: request)
        guard let http = response as? HTTPURLResponse, (200...299).contains(http.statusCode) else {
            throw APIError.badStatus
        }
        return try JSONDecoder().decode(AskResponse.self, from: data)
    }

    static func health() async throws -> Bool {
        var request = URLRequest(url: baseURL.appendingPathComponent("api/health"))
        request.timeoutInterval = 5
        let (_, response) = try await URLSession.shared.data(for: request)
        guard let http = response as? HTTPURLResponse else { return false }
        return (200...299).contains(http.statusCode)
    }

    static func esStats() async throws -> ESStatsResponse {
        var request = URLRequest(url: baseURL.appendingPathComponent("api/es-stats"))
        request.timeoutInterval = 10
        let (data, response) = try await URLSession.shared.data(for: request)
        guard let http = response as? HTTPURLResponse, (200...299).contains(http.statusCode) else {
            throw APIError.badStatus
        }
        return try JSONDecoder().decode(ESStatsResponse.self, from: data)
    }

    static func esStatsFull() async throws -> ESStatsFullResponse {
        var request = URLRequest(url: baseURL.appendingPathComponent("api/es-stats-full"))
        request.timeoutInterval = 15
        let (data, response) = try await URLSession.shared.data(for: request)
        guard let http = response as? HTTPURLResponse, (200...299).contains(http.statusCode) else {
            throw APIError.badStatus
        }
        return try JSONDecoder().decode(ESStatsFullResponse.self, from: data)
    }

    static func evalQuestions(limit: Int? = nil) async throws -> [EvalQuestion] {
        var url = baseURL.appendingPathComponent("api/eval-questions")
        if let limit {
            url = URL(string: url.absoluteString + "?limit=\(limit)")!
        }
        var request = URLRequest(url: url)
        request.timeoutInterval = 15
        let (data, response) = try await URLSession.shared.data(for: request)
        guard let http = response as? HTTPURLResponse, (200...299).contains(http.statusCode) else {
            throw APIError.badStatus
        }
        return try JSONDecoder().decode([EvalQuestion].self, from: data)
    }

    static func resultsSummary(sources: [String]? = nil) async throws -> ResultsSummaryResponse {
        var components = URLComponents(url: baseURL.appendingPathComponent("api/results-summary"), resolvingAgainstBaseURL: false)!
        if let sources, !sources.isEmpty {
            components.queryItems = [URLQueryItem(name: "sources", value: sources.joined(separator: ","))]
        }
        var request = URLRequest(url: components.url!)
        request.timeoutInterval = 15
        let (data, response) = try await URLSession.shared.data(for: request)
        guard let http = response as? HTTPURLResponse, (200...299).contains(http.statusCode) else {
            throw APIError.badStatus
        }
        return try JSONDecoder().decode(ResultsSummaryResponse.self, from: data)
    }

    static func esIndicesList() async throws -> [ESIndexStat] {
        var request = URLRequest(url: baseURL.appendingPathComponent("api/es-indices"))
        request.timeoutInterval = 10
        let (data, response) = try await URLSession.shared.data(for: request)
        guard let http = response as? HTTPURLResponse, (200...299).contains(http.statusCode) else {
            throw APIError.badStatus
        }
        struct Row: Decodable { let index: String; let label: String }
        let rows = try JSONDecoder().decode([Row].self, from: data)
        return rows.map { ESIndexStat(index: $0.index, label: $0.label, count: 0) }
    }

    static func esBrowse(index: String, page: Int, pageSize: Int, q: String = "", filters: [FilterCondition] = []) async throws -> ESBrowseResponse {
        var components = URLComponents(url: baseURL.appendingPathComponent("api/es-browse"), resolvingAgainstBaseURL: false)!
        var items = [
            URLQueryItem(name: "index", value: index),
            URLQueryItem(name: "page", value: "\(page)"),
            URLQueryItem(name: "page_size", value: "\(pageSize)"),
        ]
        if !q.isEmpty { items.append(URLQueryItem(name: "q", value: q)) }
        let activeFilters = filters.filter { !$0.field.isEmpty && !$0.value.isEmpty }
        if !activeFilters.isEmpty {
            let payload = activeFilters.map { ["field": $0.field, "value": $0.value] }
            if let data = try? JSONSerialization.data(withJSONObject: payload),
               let json = String(data: data, encoding: .utf8) {
                items.append(URLQueryItem(name: "filters", value: json))
            }
        }
        components.queryItems = items

        var request = URLRequest(url: components.url!)
        request.timeoutInterval = 20
        let (data, response) = try await URLSession.shared.data(for: request)
        guard let http = response as? HTTPURLResponse, (200...299).contains(http.statusCode) else {
            throw APIError.badStatus
        }
        return try JSONDecoder().decode(ESBrowseResponse.self, from: data)
    }

    static func esFacet(index: String, q: String = "", filters: [FilterCondition] = []) async throws -> ESFacetResponse {
        var components = URLComponents(url: baseURL.appendingPathComponent("api/es-facet"), resolvingAgainstBaseURL: false)!
        var items = [URLQueryItem(name: "index", value: index)]
        if !q.isEmpty { items.append(URLQueryItem(name: "q", value: q)) }
        let activeFilters = filters.filter { !$0.field.isEmpty && !$0.value.isEmpty }
        if !activeFilters.isEmpty {
            let payload = activeFilters.map { ["field": $0.field, "value": $0.value] }
            if let data = try? JSONSerialization.data(withJSONObject: payload),
               let json = String(data: data, encoding: .utf8) {
                items.append(URLQueryItem(name: "filters", value: json))
            }
        }
        components.queryItems = items
        var request = URLRequest(url: components.url!)
        request.timeoutInterval = 15
        let (data, response) = try await URLSession.shared.data(for: request)
        guard let http = response as? HTTPURLResponse, (200...299).contains(http.statusCode) else {
            throw APIError.badStatus
        }
        return try JSONDecoder().decode(ESFacetResponse.self, from: data)
    }

    /// Fetches a further page of raw records for a search_* tool call, replaying
    /// the exact args the agent originally called it with but at a different
    /// offset - lets the evidence table browse past the small sample the agent
    /// itself fetched (which may cover only a fraction of `total_matched`).
    static func toolEvidencePage(tool: String, args: [String: AnyCodable], page: Int, pageSize: Int) async throws -> ToolEvidencePageResponse {
        struct Body: Encodable {
            let tool: String
            let args: [String: AnyCodable]
            let page: Int
            let pageSize: Int
            enum CodingKeys: String, CodingKey { case tool, args, page; case pageSize = "page_size" }
        }
        var request = URLRequest(url: baseURL.appendingPathComponent("api/tool-evidence-page"))
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try JSONEncoder().encode(Body(tool: tool, args: args, page: page, pageSize: pageSize))
        request.timeoutInterval = 20

        let (data, response) = try await URLSession.shared.data(for: request)
        guard let http = response as? HTTPURLResponse, (200...299).contains(http.statusCode) else {
            throw APIError.badStatus
        }
        return try JSONDecoder().decode(ToolEvidencePageResponse.self, from: data)
    }

    static func esFields(index: String) async throws -> [String] {
        var components = URLComponents(url: baseURL.appendingPathComponent("api/es-fields"), resolvingAgainstBaseURL: false)!
        components.queryItems = [URLQueryItem(name: "index", value: index)]
        var request = URLRequest(url: components.url!)
        request.timeoutInterval = 10
        let (data, response) = try await URLSession.shared.data(for: request)
        guard let http = response as? HTTPURLResponse, (200...299).contains(http.statusCode) else {
            throw APIError.badStatus
        }
        return try JSONDecoder().decode([String].self, from: data)
    }
}

enum APIError: LocalizedError {
    case badStatus
    var errorDescription: String? { "Could not connect to the backend (check that the server is running at localhost:5050)." }
}
