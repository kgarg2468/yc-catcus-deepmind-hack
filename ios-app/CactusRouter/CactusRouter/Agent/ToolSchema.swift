import Foundation

/// Tool schema emitted to Gemma 4 E2B. 10 tools mirroring the Mac WDA proxy surface.
enum ToolSchema {
    static let systemPrompt = """
    You control an iPhone 17 Pro iOS simulator that is being driven remotely. \
    Each turn you receive the current foreground app's bundle id, a compact UI hierarchy, \
    and a screenshot. You must pick exactly ONE tool call per turn. \
    The user may speak informally — translate their intent into concrete UI actions. \
    When the task is done, call `done` with a one-sentence summary. \
    When you are stuck or need clarification, call `ask_user`. \
    Prefer `tap_by_id` when a stable element type exists; otherwise use `tap(x, y)` with \
    pixel coordinates you read from the screenshot.
    """

    static let json: String = """
    [
      {"type":"function","function":{
        "name":"tap",
        "description":"Tap at absolute pixel coordinates.",
        "parameters":{"type":"object","properties":{
          "x":{"type":"number"},"y":{"type":"number"}
        },"required":["x","y"]}}},
      {"type":"function","function":{
        "name":"tap_by_id",
        "description":"Tap a UI element by its accessibility id (type field on iOS).",
        "parameters":{"type":"object","properties":{
          "accessibility_id":{"type":"string"}
        },"required":["accessibility_id"]}}},
      {"type":"function","function":{
        "name":"swipe",
        "description":"Swipe between two absolute coordinates.",
        "parameters":{"type":"object","properties":{
          "x1":{"type":"number"},"y1":{"type":"number"},
          "x2":{"type":"number"},"y2":{"type":"number"},
          "duration_ms":{"type":"integer"}
        },"required":["x1","y1","x2","y2"]}}},
      {"type":"function","function":{
        "name":"type",
        "description":"Type text into the focused field.",
        "parameters":{"type":"object","properties":{
          "text":{"type":"string"}
        },"required":["text"]}}},
      {"type":"function","function":{
        "name":"key",
        "description":"Press a hardware / gesture key.",
        "parameters":{"type":"object","properties":{
          "which":{"type":"string","enum":["home","back","enter"]}
        },"required":["which"]}}},
      {"type":"function","function":{
        "name":"launch",
        "description":"Launch an app by bundle id (e.g. com.apple.mobilesafari).",
        "parameters":{"type":"object","properties":{
          "bundle_id":{"type":"string"}
        },"required":["bundle_id"]}}},
      {"type":"function","function":{
        "name":"wait",
        "description":"Wait for the given milliseconds.",
        "parameters":{"type":"object","properties":{
          "ms":{"type":"integer"}
        },"required":["ms"]}}},
      {"type":"function","function":{
        "name":"read_text",
        "description":"Return all visible text on screen.",
        "parameters":{"type":"object","properties":{}}}},
      {"type":"function","function":{
        "name":"ask_user",
        "description":"Ask the user a short clarifying question via voice.",
        "parameters":{"type":"object","properties":{
          "question":{"type":"string"}
        },"required":["question"]}}},
      {"type":"function","function":{
        "name":"done",
        "description":"Task complete. Summarize in one sentence.",
        "parameters":{"type":"object","properties":{
          "summary":{"type":"string"}
        },"required":["summary"]}}}
    ]
    """
}
