import Foundation
import UIKit
import CryptoKit

public struct AgentStep: Sendable {
    public let index: Int
    public let tool: String
    public let argsPreview: String
    public let result: String
    public let latencyMs: Int
}

public enum AgentOutcome: Sendable {
    case success(String)
    case maxSteps
    case stuck
    case cancelled
    case error(String)
}

public actor AgentLoop {
    public struct Config: Sendable {
        public var maxSteps: Int = 20
        public var screenshotMaxDim: Int = 768
        public var historyMaxTurns: Int = 6
        public init() {}
    }

    private let agent: CactusAgent
    private let proxy: MacProxyClient
    private let config: Config
    private let onStep: @Sendable (AgentStep) async -> Void
    private let onThought: @Sendable (String) async -> Void

    public init(
        agent: CactusAgent,
        proxy: MacProxyClient,
        config: Config = .init(),
        onStep: @escaping @Sendable (AgentStep) async -> Void = { _ in },
        onThought: @escaping @Sendable (String) async -> Void = { _ in }
    ) {
        self.agent = agent
        self.proxy = proxy
        self.config = config
        self.onStep = onStep
        self.onThought = onThought
    }

    public func run(goal: String) async -> AgentOutcome {
        var history: [[String: Any]] = [
            ["role": "system", "content": ToolSchema.systemPrompt],
            ["role": "user", "content": goal],
        ]
        var lastHash: String? = nil
        var stuckCount = 0

        for step in 0..<config.maxSteps {
            if Task.isCancelled { return .cancelled }

            let perceptionStart = Date()
            let (bundleID, treeCompact, shotPath) = await perceive()
            let h = await shotPath.map(fileSha256Prefix16) ?? ""
            if h == lastHash { stuckCount += 1 } else { stuckCount = 0 }
            if stuckCount >= 3 { return .stuck }
            lastHash = h

            var userContent: [[String: Any]] = [
                ["type": "text",
                 "text": "App: \(bundleID ?? "?")\nUI hierarchy (compact):\n\(treeCompact)"]
            ]
            if let shotPath {
                userContent.append(["type": "image_url",
                                    "image_url": ["url": "file://" + shotPath]])
            }
            history.append(["role": "user", "content": userContent])
            history = trimHistory(history, maxTurns: config.historyMaxTurns)

            // Stringify
            guard
                let msgData = try? JSONSerialization.data(withJSONObject: history, options: []),
                let msgJson = String(data: msgData, encoding: .utf8)
            else {
                return .error("history serialization failed")
            }

            let genStart = Date()
            let resp: String
            do {
                resp = try await agent.complete(
                    messagesJson: msgJson,
                    toolsJson: ToolSchema.json
                )
            } catch {
                return .error("gemma: \(error)")
            }
            await onThought("[step \(step)] perc=\(ms(since: perceptionStart))ms gen=\(ms(since: genStart))ms")

            let call: ToolCall
            do {
                call = try ToolCallParser.parse(resp)
            } catch {
                // one retry nudge
                history.append([
                    "role": "user",
                    "content": "Your last reply was not a valid tool call. Emit exactly one tool call as JSON."
                ])
                continue
            }

            if call.name == "done" {
                let summary = call.args["summary"]?.stringValue ?? "done"
                await onStep(AgentStep(
                    index: step, tool: "done", argsPreview: summary,
                    result: "ok", latencyMs: ms(since: genStart)
                ))
                return .success(summary)
            }

            let dispatchStart = Date()
            let result = await dispatch(call: call)
            await onStep(AgentStep(
                index: step,
                tool: call.name,
                argsPreview: previewArgs(call.args),
                result: result,
                latencyMs: ms(since: dispatchStart)
            ))

            history.append(["role": "assistant", "content": resp])
            history.append([
                "role": "tool",
                "content": "{\"name\":\"\(call.name)\",\"result\":\"\(result)\"}"
            ])
        }
        return .maxSteps
    }

    private func perceive() async -> (bundle: String?, tree: String, shot: String?) {
        async let state = try? await proxy.state()
        async let shotResp = try? await proxy.screenshot()
        async let treeResp = try? await proxy.uiTree()

        let stateVal = await state
        let shot = await shotResp
        let tree = await treeResp

        let treeCompact = compactTree(tree?.accessibilityJSON ?? [])
        let shotPath: String? = {
            guard let b64 = shot?.pngB64,
                  let data = Data(base64Encoded: b64)
            else { return nil }
            let tmp = FileManager.default.temporaryDirectory
                .appendingPathComponent("wda-\(UUID().uuidString.prefix(8)).png")
            try? data.write(to: tmp)
            return tmp.path
        }()

        return (stateVal?.bundleID, treeCompact, shotPath)
    }

    private func compactTree(_ elems: [[String: Any]]) -> String {
        let max = 40
        let rows = elems.prefix(max).compactMap { e -> String? in
            let type = (e["type"] as? String) ?? "?"
            let label = (e["label"] as? String) ?? (e["value"] as? String) ?? ""
            let bounds = (e["bounds"] as? String) ?? ""
            if label.isEmpty && bounds.isEmpty { return nil }
            return "\(type) \"\(label)\" \(bounds)"
        }
        let more = elems.count > max ? "\n…\(elems.count - max) more" : ""
        return rows.joined(separator: "\n") + more
    }

    private func dispatch(call: ToolCall) async -> String {
        do {
            switch call.name {
            case "tap":
                let x = call.args["x"]?.numberValue ?? 0
                let y = call.args["y"]?.numberValue ?? 0
                try await proxy.tap(x: x, y: y)
                return "ok"
            case "tap_by_id":
                let id = call.args["accessibility_id"]?.stringValue ?? ""
                try await proxy.tapById(id)
                return "ok"
            case "swipe":
                let x1 = call.args["x1"]?.numberValue ?? 0
                let y1 = call.args["y1"]?.numberValue ?? 0
                let x2 = call.args["x2"]?.numberValue ?? 0
                let y2 = call.args["y2"]?.numberValue ?? 0
                let dur = Int(call.args["duration_ms"]?.numberValue ?? 400)
                try await proxy.swipe(x1: x1, y1: y1, x2: x2, y2: y2, durationMs: dur)
                return "ok"
            case "type":
                let t = call.args["text"]?.stringValue ?? ""
                try await proxy.type(t)
                return "ok"
            case "key":
                let w = call.args["which"]?.stringValue ?? ""
                guard let k = KeyName(rawValue: w) else { return "unknown key: \(w)" }
                try await proxy.key(k)
                return "ok"
            case "launch":
                let b = call.args["bundle_id"]?.stringValue ?? ""
                try await proxy.launch(bundleID: b)
                return "ok"
            case "wait":
                let ms = Int(call.args["ms"]?.numberValue ?? 500)
                try await proxy.wait(ms: ms)
                return "ok"
            case "read_text":
                let tree = try await proxy.uiTree()
                let texts = tree.accessibilityJSON.compactMap { ($0["label"] as? String) ?? ($0["value"] as? String) }
                    .filter { !$0.isEmpty }
                return texts.joined(separator: " | ").prefix(400).description
            case "ask_user":
                // v1: record the question; coordinator handles follow-up voice input
                return "asked: \(call.args["question"]?.stringValue ?? "")"
            default:
                return "unknown tool: \(call.name)"
            }
        } catch let e as MacProxyError {
            return "proxy \(String(describing: e))"
        } catch {
            return "err: \(error)"
        }
    }

    // MARK: helpers

    private func trimHistory(_ h: [[String: Any]], maxTurns: Int) -> [[String: Any]] {
        guard h.count > maxTurns + 2 else { return h }
        var out = Array(h.prefix(2))                      // system + goal
        out.append(contentsOf: h.suffix(maxTurns))        // recent
        return out
    }

    private func previewArgs(_ args: [String: AnyCodable]) -> String {
        args.prefix(3).map { "\($0.key)=\(snippet($0.value))" }.joined(separator: " ")
    }

    private func snippet(_ v: AnyCodable) -> String {
        switch v {
        case .string(let s): return "\"\(s.prefix(24))\""
        case .number(let n): return String(n)
        case .bool(let b): return String(b)
        case .null: return "null"
        }
    }

    private func ms(since: Date) -> Int {
        Int(Date().timeIntervalSince(since) * 1000)
    }

    private nonisolated func fileSha256Prefix16(path: String) -> String {
        guard let data = try? Data(contentsOf: URL(fileURLWithPath: path)) else { return "" }
        let d = SHA256.hash(data: data)
        return d.prefix(8).map { String(format: "%02x", $0) }.joined()
    }
}
