import Foundation
import UIKit

/// Wraps Gemma 4 E2B for tool-calling ReAct loops.
public actor CactusAgent {
    public enum Err: Error, CustomStringConvertible {
        case notLoaded, underlying(String), parse(String)
        public var description: String {
            switch self {
            case .notLoaded: "agent not loaded"
            case .underlying(let m): "agent: \(m)"
            case .parse(let m): "agent parse: \(m)"
            }
        }
    }

    public struct Options: Encodable, Sendable {
        public let max_tokens: Int
        public let temperature: Double
        public let top_p: Double
        public init(max_tokens: Int = 512, temperature: Double = 0.2, top_p: Double = 0.9) {
            self.max_tokens = max_tokens; self.temperature = temperature; self.top_p = top_p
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

    /// `messagesJson`, `toolsJson` already serialized by caller (so we can
    /// inline vision/image content without an extra type layer).
    public func complete(
        messagesJson: String,
        toolsJson: String?,
        options: Options = .init()
    ) throws -> String {
        guard let h = handle else { throw Err.notLoaded }
        let optJson = try JSONEncoder().encode(options)
        let optStr = String(data: optJson, encoding: .utf8)
        do {
            return try cactusComplete(h, messagesJson, optStr, toolsJson, nil, nil)
        } catch {
            throw Err.underlying(cactusGetLastError())
        }
    }
}
