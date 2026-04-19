import ActivityKit
import SwiftUI
import WidgetKit

@available(iOS 16.2, *)
struct WoolyLiveActivity: Widget {
    var body: some WidgetConfiguration {
        ActivityConfiguration(for: WoolyActivityAttributes.self) { ctx in
            // Lock screen / banner
            LockScreenView(state: ctx.state)
                .activityBackgroundTint(Color.black.opacity(0.85))
                .activitySystemActionForegroundColor(.white)
        } dynamicIsland: { ctx in
            DynamicIsland {
                DynamicIslandExpandedRegion(.leading) {
                    LeadingBadge(state: ctx.state)
                }
                DynamicIslandExpandedRegion(.trailing) {
                    TrailingChip(state: ctx.state)
                }
                DynamicIslandExpandedRegion(.center) {
                    CenterStatus(state: ctx.state)
                }
                DynamicIslandExpandedRegion(.bottom) {
                    Link(destination: WoolyDeepLink.returnURL) {
                        ReturnButton(state: ctx.state)
                    }
                }
            } compactLeading: {
                CompactLeading(state: ctx.state)
            } compactTrailing: {
                CompactTrailing(state: ctx.state)
            } minimal: {
                MinimalGlyph(state: ctx.state)
            }
            .widgetURL(WoolyDeepLink.returnURL)
            .keylineTint(keyline(for: ctx.state.phase))
        }
    }

    private func keyline(for phase: WoolyActivityAttributes.ContentState.Phase) -> Color {
        switch phase {
        case .listening: return .pink
        case .sending:   return .cyan
        case .done:      return .green
        case .error:     return .orange
        }
    }
}

// MARK: - Compact

@available(iOS 16.2, *)
private struct CompactLeading: View {
    let state: WoolyActivityAttributes.ContentState
    var body: some View {
        Image(systemName: glyph)
            .foregroundStyle(tint)
            .font(.system(size: 14, weight: .heavy))
            .symbolEffect(.pulse, options: state.phase == .sending ? .repeating : .nonRepeating, value: state.phase)
    }
    private var glyph: String {
        switch state.phase {
        case .listening: return "waveform"
        case .sending: return "arrow.up.circle.fill"
        case .done: return "checkmark.circle.fill"
        case .error: return "exclamationmark.triangle.fill"
        }
    }
    private var tint: Color {
        switch state.phase {
        case .listening: return .pink
        case .sending: return .cyan
        case .done: return .green
        case .error: return .orange
        }
    }
}

@available(iOS 16.2, *)
private struct CompactTrailing: View {
    let state: WoolyActivityAttributes.ContentState
    var body: some View {
        switch state.phase {
        case .listening:
            Text("•••")
                .font(.system(size: 13, weight: .heavy, design: .rounded))
                .foregroundStyle(.pink)
        case .sending:
            ProgressView().scaleEffect(0.55).tint(.cyan)
        case .done:
            if state.stepsTotal > 0 {
                Text("\(state.stepsDone)/\(state.stepsTotal)")
                    .font(.system(size: 12, weight: .bold, design: .rounded).monospacedDigit())
                    .foregroundStyle(.green)
            } else {
                Image(systemName: "checkmark").foregroundStyle(.green).font(.system(size: 13, weight: .black))
            }
        case .error:
            Image(systemName: "xmark").foregroundStyle(.orange).font(.system(size: 13, weight: .black))
        }
    }
}

@available(iOS 16.2, *)
private struct MinimalGlyph: View {
    let state: WoolyActivityAttributes.ContentState
    var body: some View {
        Image(systemName: minimalGlyph)
            .foregroundStyle(minimalTint)
            .font(.system(size: 13, weight: .heavy))
    }
    private var minimalGlyph: String {
        switch state.phase {
        case .listening: return "waveform"
        case .sending: return "arrow.up"
        case .done: return "checkmark"
        case .error: return "exclamationmark"
        }
    }
    private var minimalTint: Color {
        switch state.phase {
        case .listening: return .pink
        case .sending: return .cyan
        case .done: return .green
        case .error: return .orange
        }
    }
}

// MARK: - Expanded

@available(iOS 16.2, *)
private struct LeadingBadge: View {
    let state: WoolyActivityAttributes.ContentState
    var body: some View {
        ZStack {
            Circle()
                .fill(LinearGradient(
                    colors: [.purple, .cyan],
                    startPoint: .topLeading, endPoint: .bottomTrailing
                ))
                .frame(width: 30, height: 30)
            Image(systemName: "waveform")
                .font(.system(size: 14, weight: .black))
                .foregroundStyle(.white)
        }
    }
}

@available(iOS 16.2, *)
private struct TrailingChip: View {
    let state: WoolyActivityAttributes.ContentState
    var body: some View {
        HStack(spacing: 4) {
            Image(systemName: chipGlyph).font(.system(size: 10, weight: .bold))
            Text(chipText).font(.system(size: 11, weight: .heavy, design: .rounded))
        }
        .foregroundStyle(.white)
        .padding(.horizontal, 8)
        .padding(.vertical, 4)
        .background(chipColor.opacity(0.85), in: Capsule())
    }
    private var chipGlyph: String {
        switch state.phase {
        case .listening: return "mic.fill"
        case .sending: return "arrow.up.circle.fill"
        case .done: return "checkmark.seal.fill"
        case .error: return "exclamationmark.triangle.fill"
        }
    }
    private var chipText: String {
        switch state.phase {
        case .listening: return "LIVE"
        case .sending: return "SEND"
        case .done: return state.durationMs > 0 ? "\(state.durationMs)ms" : "DONE"
        case .error: return "FAIL"
        }
    }
    private var chipColor: Color {
        switch state.phase {
        case .listening: return .pink
        case .sending: return .blue
        case .done: return .green
        case .error: return .orange
        }
    }
}

@available(iOS 16.2, *)
private struct CenterStatus: View {
    let state: WoolyActivityAttributes.ContentState
    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            Text("Wooly")
                .font(.system(size: 13, weight: .heavy, design: .rounded))
                .foregroundStyle(.white)
            Text(headline)
                .font(.system(size: 11, weight: .medium))
                .foregroundStyle(.white.opacity(0.65))
                .lineLimit(1)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
    private var headline: String {
        switch state.phase {
        case .listening: return "Listening…"
        case .sending: return state.transcript.isEmpty ? "Sending…" : "“\(state.transcript)”"
        case .done: return state.summary.isEmpty ? "Task complete" : state.summary
        case .error: return state.summary.isEmpty ? "Failed" : state.summary
        }
    }
}

@available(iOS 16.2, *)
private struct ReturnButton: View {
    let state: WoolyActivityAttributes.ContentState
    var body: some View {
        HStack(spacing: 10) {
            Image(systemName: state.success ? "checkmark.seal.fill" : (state.phase == .error ? "exclamationmark.triangle.fill" : "waveform"))
                .font(.system(size: 18, weight: .heavy))
                .foregroundStyle(.white)
                .padding(8)
                .background(buttonAccent.opacity(0.35), in: Circle())
            VStack(alignment: .leading, spacing: 1) {
                Text(state.phase == .done ? "Tap to return to Wooly" : "Open Wooly")
                    .font(.system(size: 14, weight: .heavy, design: .rounded))
                    .foregroundStyle(.white)
                if state.phase == .done && state.stepsTotal > 0 {
                    Text("\(state.stepsDone)/\(state.stepsTotal) steps · \(state.durationMs)ms")
                        .font(.system(size: 11, weight: .medium, design: .rounded).monospacedDigit())
                        .foregroundStyle(.white.opacity(0.7))
                } else if state.phase == .done {
                    Text("done in \(state.durationMs)ms")
                        .font(.system(size: 11, weight: .medium, design: .rounded).monospacedDigit())
                        .foregroundStyle(.white.opacity(0.7))
                }
            }
            Spacer()
            Image(systemName: "chevron.forward")
                .foregroundStyle(.white.opacity(0.6))
                .font(.system(size: 13, weight: .bold))
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 10)
        .background(
            RoundedRectangle(cornerRadius: 16, style: .continuous)
                .fill(LinearGradient(
                    colors: [buttonAccent.opacity(0.55), buttonAccent.opacity(0.25)],
                    startPoint: .topLeading, endPoint: .bottomTrailing
                ))
        )
        .overlay(
            RoundedRectangle(cornerRadius: 16, style: .continuous)
                .stroke(buttonAccent.opacity(0.6), lineWidth: 1)
        )
    }
    private var buttonAccent: Color {
        switch state.phase {
        case .listening: return .pink
        case .sending: return .cyan
        case .done: return .green
        case .error: return .orange
        }
    }
}

// MARK: - Lock screen

@available(iOS 16.2, *)
private struct LockScreenView: View {
    let state: WoolyActivityAttributes.ContentState
    var body: some View {
        Link(destination: WoolyDeepLink.returnURL) {
            HStack(spacing: 12) {
                LeadingBadge(state: state)
                CenterStatus(state: state)
                Spacer(minLength: 4)
                TrailingChip(state: state)
            }
            .padding(14)
        }
    }
}
