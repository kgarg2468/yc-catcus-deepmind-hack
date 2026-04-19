import Foundation

public struct ToolCall: Equatable, Sendable {
    public let name: String
    public let args: [String: AnyCodable]
}

public enum AnyCodable: Equatable, Sendable {
    case string(String), number(Double), bool(Bool), null

    public var stringValue: String? { if case .string(let s) = self { s } else { nil } }
    public var numberValue: Double? { if case .number(let n) = self { n } else { nil } }
    public var boolValue: Bool? { if case .bool(let b) = self { b } else { nil } }
}

/// Parses Cactus's tool-call responses. Handles two formats:
///   - plain JSON: `{"name": "tap", "arguments": {"x": 10, "y": 20}}`
///   - wrapped:    `{"tool_calls":[{"function":{"name":"...","arguments":"{...}"}}]}`
///   - legacy:     `<|tool_call_start|>name(k="v", n=10)<|tool_call_end|>`
enum ToolCallParser {
    static func parse(_ raw: String) throws -> ToolCall {
        let text = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        if let c = try? parseJSON(text) { return c }
        if let c = try? parseLegacy(text) { return c }
        throw CactusAgent.Err.parse("no tool call in: \(text.prefix(200))")
    }

    // MARK: JSON shapes

    private static func parseJSON(_ text: String) throws -> ToolCall {
        // Some models wrap the JSON object in prose; grab the first {...} blob.
        guard let range = firstJSONObjectRange(in: text),
              let data = String(text[range]).data(using: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
        else { throw CactusAgent.Err.parse("no json object") }

        if let tc = obj["tool_calls"] as? [[String: Any]],
           let first = tc.first,
           let fn = first["function"] as? [String: Any],
           let name = fn["name"] as? String {
            let argsRaw = fn["arguments"]
            let args = try normalizeArgs(argsRaw)
            return ToolCall(name: name, args: args)
        }
        if let name = obj["name"] as? String {
            let argsRaw = obj["arguments"] ?? obj["parameters"] ?? [:]
            let args = try normalizeArgs(argsRaw)
            return ToolCall(name: name, args: args)
        }
        throw CactusAgent.Err.parse("no name in json")
    }

    private static func normalizeArgs(_ raw: Any?) throws -> [String: AnyCodable] {
        let dict: [String: Any]
        if let s = raw as? String {
            guard let d = s.data(using: .utf8),
                  let parsed = try? JSONSerialization.jsonObject(with: d) as? [String: Any]
            else { throw CactusAgent.Err.parse("arguments string not json") }
            dict = parsed
        } else if let d = raw as? [String: Any] {
            dict = d
        } else {
            dict = [:]
        }
        var out: [String: AnyCodable] = [:]
        for (k, v) in dict {
            if let s = v as? String { out[k] = .string(s) }
            else if let b = v as? Bool { out[k] = .bool(b) }
            else if let n = v as? NSNumber { out[k] = .number(n.doubleValue) }
            else if v is NSNull { out[k] = .null }
            else if let nested = v as? [String: Any] {
                // Flatten nested objects to string for now
                if let data = try? JSONSerialization.data(withJSONObject: nested),
                   let s = String(data: data, encoding: .utf8) {
                    out[k] = .string(s)
                }
            }
        }
        return out
    }

    private static func firstJSONObjectRange(in s: String) -> Range<String.Index>? {
        guard let start = s.firstIndex(of: "{") else { return nil }
        var depth = 0
        var inStr = false
        var escape = false
        var i = start
        while i < s.endIndex {
            let c = s[i]
            if inStr {
                if escape { escape = false }
                else if c == "\\" { escape = true }
                else if c == "\"" { inStr = false }
            } else {
                if c == "\"" { inStr = true }
                else if c == "{" { depth += 1 }
                else if c == "}" {
                    depth -= 1
                    if depth == 0 {
                        return start...i as? Range<String.Index> ?? start..<s.index(after: i)
                    }
                }
            }
            i = s.index(after: i)
        }
        return nil
    }

    // MARK: Legacy `<|tool_call_start|>name(arg="val", n=10)<|tool_call_end|>`

    private static func parseLegacy(_ text: String) throws -> ToolCall {
        let startTag = "<|tool_call_start|>"
        let endTag = "<|tool_call_end|>"
        guard let sr = text.range(of: startTag),
              let er = text.range(of: endTag, range: sr.upperBound..<text.endIndex)
        else { throw CactusAgent.Err.parse("no legacy tags") }
        let inner = String(text[sr.upperBound..<er.lowerBound]).trimmingCharacters(in: .whitespaces)
        guard let paren = inner.firstIndex(of: "(") else {
            throw CactusAgent.Err.parse("no '(' in legacy call")
        }
        let name = String(inner[..<paren]).trimmingCharacters(in: .whitespaces)
        guard inner.last == ")" else { throw CactusAgent.Err.parse("no ')' at end") }
        let argsStr = String(inner[inner.index(after: paren)..<inner.index(before: inner.endIndex)])
        var args: [String: AnyCodable] = [:]
        for pair in splitArgs(argsStr) {
            guard let eq = pair.firstIndex(of: "=") else { continue }
            let k = String(pair[..<eq]).trimmingCharacters(in: .whitespaces)
            var v = String(pair[pair.index(after: eq)...]).trimmingCharacters(in: .whitespaces)
            if v.hasPrefix("\""), v.hasSuffix("\""), v.count >= 2 {
                v = String(v.dropFirst().dropLast()).replacingOccurrences(of: "\\\"", with: "\"")
                args[k] = .string(v)
            } else if let d = Double(v) {
                args[k] = .number(d)
            } else if v == "true" || v == "false" {
                args[k] = .bool(v == "true")
            } else {
                args[k] = .string(v)
            }
        }
        return ToolCall(name: name, args: args)
    }

    private static func splitArgs(_ s: String) -> [String] {
        var parts: [String] = []
        var cur = ""
        var inStr = false
        var escape = false
        for c in s {
            if inStr {
                cur.append(c)
                if escape { escape = false }
                else if c == "\\" { escape = true }
                else if c == "\"" { inStr = false }
            } else {
                if c == "\"" { inStr = true; cur.append(c) }
                else if c == "," {
                    parts.append(cur); cur = ""
                } else { cur.append(c) }
            }
        }
        if !cur.trimmingCharacters(in: .whitespaces).isEmpty { parts.append(cur) }
        return parts
    }
}
