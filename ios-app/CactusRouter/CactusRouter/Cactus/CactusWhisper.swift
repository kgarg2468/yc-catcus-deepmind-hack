import Foundation

public actor CactusWhisper {
    public enum Err: Error, CustomStringConvertible {
        case notLoaded, underlying(String)
        public var description: String {
            switch self {
            case .notLoaded: "whisper not loaded"
            case .underlying(let m): "whisper: \(m)"
            }
        }
    }

    private var handle: CactusModelT?
    public init() {}

    public var isLoaded: Bool { handle != nil }

    public func load(weightsDir: URL) throws {
        if handle != nil { return }
        do {
            handle = try cactusInit(weightsDir.path, nil, false)
        } catch {
            throw Err.underlying(cactusGetLastError())
        }
    }

    public func unload() {
        if let h = handle { cactusDestroy(h); handle = nil }
    }

    /// Transcribe 16 kHz mono Int16 PCM.
    public func transcribe(pcm: Data, language: String? = nil) throws -> String {
        let raw = try transcribeRaw(pcm: pcm, language: language)
        return Self.parseText(raw)
    }

    /// Returns the raw JSON string from `cactusTranscribe` for diagnostics.
    public func transcribeRaw(pcm: Data, language: String? = nil) throws -> String {
        guard let h = handle else { throw Err.notLoaded }
        var opts: String? = nil
        if let language {
            opts = "{\"language\":\"\(language)\"}"
        }
        do {
            return try cactusTranscribe(h, nil, nil, opts, nil, pcm)
        } catch {
            throw Err.underlying(cactusGetLastError())
        }
    }

    public static func parseText(_ json: String) -> String {
        guard let d = json.data(using: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: d) as? [String: Any]
        else { return "" }
        if let text = obj["text"] as? String {
            return text.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        if let segs = obj["segments"] as? [[String: Any]] {
            return segs.compactMap { $0["text"] as? String }
                .joined(separator: " ")
                .trimmingCharacters(in: .whitespacesAndNewlines)
        }
        return ""
    }
}
