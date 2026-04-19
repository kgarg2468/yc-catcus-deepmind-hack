import SwiftUI

struct RootView: View {
    @StateObject private var coord = AgentCoordinator()

    var body: some View {
        ZStack {
            Color.black.ignoresSafeArea()
            VStack(spacing: 16) {
                header
                Divider().background(.white.opacity(0.08))
                logView
                Spacer(minLength: 0)
                recordButton
                    .padding(.bottom, 24)
            }
            .padding(.horizontal, 16)
            .padding(.top, 12)
        }
        .preferredColorScheme(.dark)
        .task { await coord.bootstrap() }
    }

    // MARK: Header

    private var header: some View {
        HStack(alignment: .center, spacing: 10) {
            Circle()
                .fill(statusColor)
                .frame(width: 10, height: 10)
            VStack(alignment: .leading, spacing: 2) {
                Text("Cactus Router")
                    .font(.headline.monospaced())
                    .foregroundStyle(.white)
                Text(statusLine)
                    .font(.caption.monospaced())
                    .foregroundStyle(.white.opacity(0.55))
            }
            Spacer()
            Text(ProxyConfig.baseURL.host() ?? "")
                .font(.caption2.monospaced())
                .foregroundStyle(.white.opacity(0.35))
        }
    }

    private var statusColor: Color {
        switch coord.phase {
        case .bootstrapping, .downloadingModels: .yellow
        case .ready: .green
        case .recording: .red
        case .transcribing, .running: .blue
        case .error: .pink
        }
    }

    private var statusLine: String {
        switch coord.phase {
        case .bootstrapping(let s): "booting · \(s)"
        case .downloadingModels(let w, let a, let name):
            "downloading \(name) · whisper \(pct(w)) · gemma \(pct(a))"
        case .ready: "ready"
        case .recording(let s): "recording · \(s)s"
        case .transcribing: "transcribing"
        case .running: "agent running"
        case .error(let m): "error · \(m)"
        }
    }

    private func pct(_ f: Double) -> String {
        "\(Int((f * 100).rounded()))%"
    }

    // MARK: Log

    private var logView: some View {
        ScrollViewReader { sv in
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 4) {
                    ForEach(coord.log) { line in
                        logRow(line)
                            .id(line.id)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.vertical, 8)
            }
            .onChange(of: coord.log.last?.id) { _, new in
                guard let new else { return }
                withAnimation(.easeOut(duration: 0.12)) {
                    sv.scrollTo(new, anchor: .bottom)
                }
            }
        }
    }

    private func logRow(_ line: LogLine) -> some View {
        HStack(alignment: .top, spacing: 8) {
            Text(timeString(line.ts))
                .font(.system(.caption2, design: .monospaced))
                .foregroundStyle(.white.opacity(0.25))
                .frame(width: 56, alignment: .leading)
            Text(line.text)
                .font(.system(.footnote, design: .monospaced))
                .foregroundStyle(color(for: line.kind))
                .frame(maxWidth: .infinity, alignment: .leading)
                .textSelection(.enabled)
        }
    }

    private func color(for kind: LogLine.Kind) -> Color {
        switch kind {
        case .info: .white.opacity(0.7)
        case .user: .cyan
        case .assistant: .white.opacity(0.55)
        case .tool: .green.opacity(0.85)
        case .error: .pink
        }
    }

    private func timeString(_ d: Date) -> String {
        let f = DateFormatter()
        f.dateFormat = "HH:mm:ss"
        return f.string(from: d)
    }

    // MARK: Record button

    private var recordButton: some View {
        let enabled: Bool = {
            if case .ready = coord.phase { return true }
            if case .recording = coord.phase { return true }
            return false
        }()
        let recording: Bool = { if case .recording = coord.phase { true } else { false } }()

        return ZStack {
            Circle()
                .fill(recording ? Color.red : Color.white.opacity(0.08))
                .frame(width: 110, height: 110)
                .overlay(
                    Circle()
                        .strokeBorder(enabled ? Color.white.opacity(0.7) : Color.white.opacity(0.15),
                                      lineWidth: 2)
                )
                .shadow(color: recording ? .red.opacity(0.5) : .clear, radius: 18)
            Image(systemName: recording ? "stop.fill" : "mic.fill")
                .font(.system(size: 38, weight: .semibold))
                .foregroundStyle(recording ? .white : .white.opacity(enabled ? 0.95 : 0.3))
        }
        .contentShape(Circle())
        .gesture(DragGesture(minimumDistance: 0)
            .onChanged { _ in
                if enabled, case .ready = coord.phase { coord.startRecording() }
            }
            .onEnded { _ in
                if case .recording = coord.phase { coord.stopRecordingAndRun() }
            }
        )
        .opacity(enabled ? 1 : 0.45)
        .animation(.easeInOut(duration: 0.15), value: recording)
    }
}

#Preview {
    RootView()
}
