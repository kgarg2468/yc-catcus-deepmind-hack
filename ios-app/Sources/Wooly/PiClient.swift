import Foundation

struct PiResponse: Decodable {
    let transcript: String
    let function_calls: [FunctionCall]?
    let response: String?
    let confidence: Double?
    let used_cloud: Bool?
    let transcribe_ms: Int?
    let intent_ms: Int?
    let total_ms: Int?
    let forwarded: Bool?
    let mac_result: MacResult?
    let forward_ms: Int?

    struct FunctionCall: Decodable {
        let name: String
        let arguments: [String: AnyCodable]?
    }

    struct MacResult: Decodable {
        let action: String?
        let success: Bool?
        let error: String?
        let duration_ms: Int?
    }
}

struct AnyCodable: Decodable {
    let value: Any
    init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if let s = try? c.decode(String.self) { value = s; return }
        if let i = try? c.decode(Int.self) { value = i; return }
        if let d = try? c.decode(Double.self) { value = d; return }
        if let b = try? c.decode(Bool.self) { value = b; return }
        if let a = try? c.decode([String: AnyCodable].self) { value = a; return }
        if let l = try? c.decode([AnyCodable].self) { value = l; return }
        value = NSNull()
    }
}

enum PiClientError: Error, LocalizedError {
    case http(Int, String)
    case noAudio
    case decode(String)

    var errorDescription: String? {
        switch self {
        case .http(let code, let body): return "HTTP \(code): \(body.prefix(200))"
        case .noAudio: return "no audio file to upload"
        case .decode(let msg): return "decode failed: \(msg)"
        }
    }
}

actor PiClient {
    private let session: URLSession
    init() {
        let cfg = URLSessionConfiguration.default
        cfg.timeoutIntervalForRequest = 60
        cfg.timeoutIntervalForResource = 120
        self.session = URLSession(configuration: cfg)
    }

    func uploadAudioIntent(wavURL: URL, baseURL: URL, bearer: String) async throws -> PiResponse {
        let endpoint = baseURL.appendingPathComponent("v1/audio/intent")
        var req = URLRequest(url: endpoint)
        req.httpMethod = "POST"
        let boundary = "wooly-\(UUID().uuidString)"
        req.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
        if !bearer.isEmpty {
            req.setValue("Bearer \(bearer)", forHTTPHeaderField: "Authorization")
        }

        let toolsJSON = #"[{"type":"function","function":{"name":"run_mobile_use_goal","description":"Run a goal","parameters":{"type":"object","properties":{"goal":{"type":"string"}},"required":["goal"]}}}]"#

        var body = Data()
        let crlf = "\r\n"

        body.append("--\(boundary)\(crlf)".data(using: .utf8)!)
        body.append("Content-Disposition: form-data; name=\"tools\"\(crlf)\(crlf)\(toolsJSON)\(crlf)".data(using: .utf8)!)

        let audioData = try Data(contentsOf: wavURL)
        body.append("--\(boundary)\(crlf)".data(using: .utf8)!)
        body.append("Content-Disposition: form-data; name=\"audio\"; filename=\"clip.wav\"\(crlf)".data(using: .utf8)!)
        body.append("Content-Type: audio/wav\(crlf)\(crlf)".data(using: .utf8)!)
        body.append(audioData)
        body.append(crlf.data(using: .utf8)!)

        body.append("--\(boundary)--\(crlf)".data(using: .utf8)!)

        req.httpBody = body

        let (data, resp) = try await session.data(for: req)
        guard let http = resp as? HTTPURLResponse else {
            throw PiClientError.http(-1, "no http response")
        }
        if http.statusCode >= 300 {
            let body = String(data: data, encoding: .utf8) ?? ""
            throw PiClientError.http(http.statusCode, body)
        }
        do {
            return try JSONDecoder().decode(PiResponse.self, from: data)
        } catch {
            let body = String(data: data, encoding: .utf8) ?? ""
            throw PiClientError.decode("\(error) — body=\(body.prefix(300))")
        }
    }
}
