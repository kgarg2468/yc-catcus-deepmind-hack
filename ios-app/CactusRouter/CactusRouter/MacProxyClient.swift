import Foundation

public enum KeyName: String, Codable, Sendable {
    case home, back, enter
}

public enum MacProxyError: Error, Equatable, Sendable {
    case unauthorized
    case simulatorDown
    case timeout
    case http(status: Int, body: String)
    case decode(String)
    case network(String)
}

public struct ScreenshotResp: Codable, Sendable {
    public let pngB64: String
    public let width: Int
    public let height: Int
    public let scale: Double
    enum CodingKeys: String, CodingKey {
        case pngB64 = "png_b64"
        case width, height, scale
    }
}

public struct UITreeResp: Codable, Sendable {
    public let accessibilityJSON: [[String: AnyJSON]]
    enum CodingKeys: String, CodingKey { case accessibilityJSON = "accessibility_json" }

    public var elements: [[String: Any]] {
        accessibilityJSON.map { dict in
            var out: [String: Any] = [:]
            for (k, v) in dict { out[k] = v.value }
            return out
        }
    }
}

public struct StateResp: Codable, Sendable {
    public let bundleID: String?
    public let simID: String?
    enum CodingKeys: String, CodingKey {
        case bundleID = "bundle_id"
        case simID = "sim_id"
    }
}

public struct ActionResp: Codable, Sendable {
    public let ok: Bool
    public let detail: String?
}

// MARK: Client

public actor MacProxyClient {
    public let baseURL: URL
    public let token: String
    private let session: URLSession
    private let timeout: TimeInterval

    public init(baseURL: URL, token: String, timeout: TimeInterval = 15) {
        self.baseURL = baseURL
        self.token = token
        self.timeout = timeout
        let cfg = URLSessionConfiguration.ephemeral
        cfg.timeoutIntervalForRequest = timeout
        cfg.timeoutIntervalForResource = timeout
        self.session = URLSession(configuration: cfg)
    }

    public func healthz() async throws -> Bool {
        struct H: Codable { let ok: Bool }
        return try await send(method: "GET", path: "/healthz", body: nil as EmptyBody?, authed: false, as: H.self).ok
    }

    public func screenshot() async throws -> ScreenshotResp {
        try await send(method: "POST", path: "/screenshot", body: nil as EmptyBody?, authed: true, as: ScreenshotResp.self)
    }

    public func uiTree() async throws -> UITreeResp {
        try await send(method: "GET", path: "/ui_tree", body: nil as EmptyBody?, authed: true, as: UITreeResp.self)
    }

    public func state() async throws -> StateResp {
        try await send(method: "GET", path: "/state", body: nil as EmptyBody?, authed: true, as: StateResp.self)
    }

    public func tap(x: Double, y: Double) async throws {
        struct Req: Codable { let x: Double; let y: Double }
        _ = try await send(method: "POST", path: "/action/tap", body: Req(x: x, y: y), authed: true, as: ActionResp.self)
    }

    public func tapById(_ id: String) async throws {
        struct Req: Codable { let accessibility_id: String }
        _ = try await send(method: "POST", path: "/action/tap_by_id", body: Req(accessibility_id: id), authed: true, as: ActionResp.self)
    }

    public func swipe(x1: Double, y1: Double, x2: Double, y2: Double, durationMs: Int = 400) async throws {
        struct Req: Codable { let x1, y1, x2, y2: Double; let duration_ms: Int }
        _ = try await send(method: "POST", path: "/action/swipe", body: Req(x1: x1, y1: y1, x2: x2, y2: y2, duration_ms: durationMs), authed: true, as: ActionResp.self)
    }

    public func type(_ text: String) async throws {
        struct Req: Codable { let text: String }
        _ = try await send(method: "POST", path: "/action/type", body: Req(text: text), authed: true, as: ActionResp.self)
    }

    public func key(_ which: KeyName) async throws {
        struct Req: Codable { let which: String }
        _ = try await send(method: "POST", path: "/action/key", body: Req(which: which.rawValue), authed: true, as: ActionResp.self)
    }

    public func launch(bundleID: String) async throws {
        struct Req: Codable { let bundle_id: String }
        _ = try await send(method: "POST", path: "/action/launch", body: Req(bundle_id: bundleID), authed: true, as: ActionResp.self)
    }

    public func wait(ms: Int) async throws {
        struct Req: Codable { let ms: Int }
        _ = try await send(method: "POST", path: "/action/wait", body: Req(ms: ms), authed: true, as: ActionResp.self)
    }

    // MARK: Internals

    private struct EmptyBody: Codable {}

    private func send<B: Encodable, R: Decodable>(
        method: String, path: String, body: B?, authed: Bool, as: R.Type
    ) async throws -> R {
        var req = URLRequest(url: baseURL.appendingPathComponent(path))
        req.httpMethod = method
        req.timeoutInterval = timeout
        if authed {
            req.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        }
        req.setValue(UUID().uuidString, forHTTPHeaderField: "X-Trace-Id")
        if let body {
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
            req.httpBody = try JSONEncoder().encode(body)
        }

        let data: Data
        let resp: URLResponse
        do {
            (data, resp) = try await session.data(for: req)
        } catch {
            let ns = error as NSError
            if ns.domain == NSURLErrorDomain && ns.code == NSURLErrorTimedOut {
                throw MacProxyError.timeout
            }
            throw MacProxyError.network(error.localizedDescription)
        }
        guard let http = resp as? HTTPURLResponse else {
            throw MacProxyError.network("non-HTTP response")
        }
        switch http.statusCode {
        case 200:
            do { return try JSONDecoder().decode(R.self, from: data) }
            catch { throw MacProxyError.decode(String(describing: error)) }
        case 401: throw MacProxyError.unauthorized
        case 503: throw MacProxyError.simulatorDown
        default:
            throw MacProxyError.http(
                status: http.statusCode,
                body: String(data: data, encoding: .utf8) ?? ""
            )
        }
    }
}

// MARK: Dynamic JSON

public enum AnyJSON: Codable, Sendable {
    case null, bool(Bool), number(Double), string(String)
    case array([AnyJSON]), object([String: AnyJSON])

    public var value: Any {
        switch self {
        case .null: return NSNull()
        case .bool(let b): return b
        case .number(let n): return n
        case .string(let s): return s
        case .array(let a): return a.map { $0.value }
        case .object(let o):
            var d: [String: Any] = [:]
            for (k, v) in o { d[k] = v.value }
            return d
        }
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if c.decodeNil() { self = .null; return }
        if let b = try? c.decode(Bool.self) { self = .bool(b); return }
        if let n = try? c.decode(Double.self) { self = .number(n); return }
        if let s = try? c.decode(String.self) { self = .string(s); return }
        if let a = try? c.decode([AnyJSON].self) { self = .array(a); return }
        if let o = try? c.decode([String: AnyJSON].self) { self = .object(o); return }
        throw DecodingError.dataCorruptedError(in: c, debugDescription: "unknown")
    }

    public func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        switch self {
        case .null: try c.encodeNil()
        case .bool(let v): try c.encode(v)
        case .number(let v): try c.encode(v)
        case .string(let v): try c.encode(v)
        case .array(let v): try c.encode(v)
        case .object(let v): try c.encode(v)
        }
    }
}
