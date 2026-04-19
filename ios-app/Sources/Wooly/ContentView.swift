import SwiftUI

#if canImport(UIKit)
import UIKit
#endif

#if canImport(ActivityKit)
import ActivityKit
#endif

struct ContentView: View {
    @Binding var didReturnFromIsland: Date?

    @StateObject private var recorder = Recorder()
    @State private var status: String = "Hold to talk"
    @State private var lastResponse: PiResponse?
    @State private var sending = false
    @State private var showSettings = false
    @State private var piURLString = WoolyConfig.piURLString
    @State private var bearer = WoolyConfig.bearer
    @State private var lastError: String?
    @State private var islandFlash = false

    private let client = PiClient()
    private let activityMgr = LiveActivityManager()

    init(didReturnFromIsland: Binding<Date?> = .constant(nil)) {
        self._didReturnFromIsland = didReturnFromIsland
    }

    var body: some View {
        ZStack {
            AnimatedBackground().ignoresSafeArea()

            VStack(spacing: 0) {
                header.padding(.horizontal, 20).padding(.top, 8)
                Spacer(minLength: 0)
                orb
                statusBlock
                Spacer(minLength: 0)
                responseArea.padding(.horizontal, 16).padding(.bottom, 12)
            }

            if islandFlash {
                IslandReturnFlash()
                    .transition(.scale(scale: 0.85).combined(with: .opacity))
                    .allowsHitTesting(false)
            }
        }
        .preferredColorScheme(.dark)
        .sheet(isPresented: $showSettings) {
            SettingsSheet(piURLString: $piURLString, bearer: $bearer)
                .presentationDetents([.medium])
                .presentationDragIndicator(.visible)
        }
        .task { _ = await Recorder.requestMicPermission() }
        .onChange(of: didReturnFromIsland) { _, _ in
            // User tapped DI / Live Activity → flash a "welcome back" pulse
            withAnimation(.spring(response: 0.4, dampingFraction: 0.7)) { islandFlash = true }
            DispatchQueue.main.asyncAfter(deadline: .now() + 1.2) {
                withAnimation(.easeOut(duration: 0.25)) { islandFlash = false }
            }
            haptic(notify: .success)
            Task { await activityMgr.endIfRunning() }
        }
    }

    // MARK: - Header

    private var header: some View {
        HStack(spacing: 10) {
            ZStack {
                Circle()
                    .fill(LinearGradient(
                        colors: [Color(red: 0.6, green: 0.4, blue: 1.0),
                                 Color(red: 0.1, green: 0.75, blue: 0.95)],
                        startPoint: .topLeading, endPoint: .bottomTrailing
                    ))
                    .frame(width: 32, height: 32)
                Image(systemName: "waveform")
                    .font(.system(size: 16, weight: .black))
                    .foregroundStyle(.white)
            }
            Text("Wooly")
                .font(.system(.title, design: .rounded, weight: .heavy))
                .foregroundStyle(LinearGradient(
                    colors: [.white, .white.opacity(0.75)],
                    startPoint: .top, endPoint: .bottom
                ))
            Spacer()
            Button { showSettings.toggle() } label: {
                Image(systemName: "gearshape.fill")
                    .font(.system(size: 16, weight: .semibold))
                    .foregroundStyle(.white.opacity(0.7))
                    .frame(width: 38, height: 38)
                    .background(.ultraThinMaterial, in: Circle())
                    .overlay(Circle().stroke(.white.opacity(0.08), lineWidth: 1))
            }
        }
    }

    // MARK: - Orb

    private var orb: some View {
        MicOrb(state: orbState, level: recorder.level)
            .contentShape(Rectangle())
            .simultaneousGesture(
                DragGesture(minimumDistance: 0)
                    .onChanged { _ in
                        if !recorder.isRecording && !sending {
                            haptic(.soft)
                            recorder.start()
                            withAnimation(.easeInOut(duration: 0.2)) {
                                status = "Listening…"
                                lastError = nil
                            }
                            Task { await activityMgr.start() }
                        }
                    }
                    .onEnded { _ in
                        guard let url = recorder.stop() else {
                            status = "Hold to talk"; return
                        }
                        haptic(.rigid)
                        Task { await uploadAndShow(url: url) }
                    }
            )
    }

    private var orbState: MicOrb.State {
        if sending { return .sending }
        if recorder.isRecording { return .listening }
        if lastError != nil { return .error }
        return .idle
    }

    // MARK: - Status

    private var statusBlock: some View {
        VStack(spacing: 6) {
            Text(status)
                .font(.system(.title3, design: .rounded, weight: .medium))
                .foregroundStyle(.white)
                .contentTransition(.opacity)
                .multilineTextAlignment(.center)
                .padding(.horizontal)

            HStack(spacing: 6) {
                Circle()
                    .fill(recorder.permissionState == .granted ? Color.green : .orange)
                    .frame(width: 6, height: 6)
                Text("mic \(recorder.permissionLabel)")
                    .font(.caption2.monospaced())
                    .foregroundStyle(.white.opacity(0.5))
            }
        }
        .padding(.vertical, 18)
    }

    // MARK: - Response

    @ViewBuilder
    private var responseArea: some View {
        if let r = lastResponse {
            ResponseCard(resp: r)
                .transition(.asymmetric(
                    insertion: .move(edge: .bottom).combined(with: .opacity),
                    removal: .opacity
                ))
        } else if let e = lastError {
            ErrorCard(message: e)
                .transition(.opacity)
        }
    }

    // MARK: - Network

    private func uploadAndShow(url: URL) async {
        await MainActor.run {
            sending = true
            withAnimation(.easeInOut(duration: 0.2)) {
                status = "Sending to Pi…"
            }
        }
        await activityMgr.transitionToSending()
        do {
            let baseURL = URL(string: piURLString) ?? WoolyConfig.piURL
            let resp = try await client.uploadAudioIntent(wavURL: url, baseURL: baseURL, bearer: bearer)
            await MainActor.run {
                withAnimation(.spring(response: 0.55, dampingFraction: 0.78)) {
                    lastResponse = resp
                    lastError = nil
                }
                status = "Done. Hold to talk again."
                sending = false
            }
            await activityMgr.transitionToDone(from: resp)
            haptic(notify: .success)
        } catch {
            await MainActor.run {
                withAnimation(.easeOut(duration: 0.25)) {
                    lastError = error.localizedDescription
                    lastResponse = nil
                }
                status = "Error. Hold to retry."
                sending = false
            }
            await activityMgr.transitionToError(message: error.localizedDescription)
            haptic(notify: .error)
        }
    }

    // MARK: - Haptics

    #if canImport(UIKit)
    private func haptic(_ style: UIImpactFeedbackGenerator.FeedbackStyle) {
        UIImpactFeedbackGenerator(style: style).impactOccurred()
    }
    private func haptic(notify type: UINotificationFeedbackGenerator.FeedbackType) {
        UINotificationFeedbackGenerator().notificationOccurred(type)
    }
    #else
    private func haptic(_ style: Any) {}
    private func haptic(notify type: Any) {}
    #endif
}

// MARK: - Animated background

private struct AnimatedBackground: View {
    var body: some View {
        ZStack {
            LinearGradient(
                colors: [Color(red: 0.05, green: 0.02, blue: 0.13),
                         Color(red: 0.10, green: 0.04, blue: 0.22),
                         Color(red: 0.02, green: 0.01, blue: 0.07)],
                startPoint: .top, endPoint: .bottom
            )

            TimelineView(.animation) { tl in
                let t = tl.date.timeIntervalSinceReferenceDate
                Canvas { ctx, size in
                    let blobs: [(hue: Double, scale: Double, freq: Double, phase: Double)] = [
                        (0.72, 0.55, 0.18, 0.0),
                        (0.58, 0.50, 0.13, 1.7),
                        (0.84, 0.45, 0.21, 3.4),
                    ]
                    for blob in blobs {
                        let x = size.width / 2 + sin(t * blob.freq + blob.phase) * size.width * 0.32
                        let y = size.height / 2 + cos(t * blob.freq * 0.83 + blob.phase) * size.height * 0.32
                        let r = size.width * blob.scale
                        let rect = CGRect(x: x - r, y: y - r, width: r * 2, height: r * 2)
                        let color = Color(hue: blob.hue, saturation: 0.85, brightness: 0.55).opacity(0.55)
                        ctx.addFilter(.blur(radius: 90))
                        ctx.fill(Path(ellipseIn: rect), with: .color(color))
                    }
                }
                .blendMode(.screen)
            }
            .opacity(0.8)
        }
    }
}

// MARK: - Mic Orb

private struct MicOrb: View {
    enum State { case idle, listening, sending, error }
    let state: State
    let level: Float

    var body: some View {
        TimelineView(.animation) { tl in
            let t = tl.date.timeIntervalSinceReferenceDate
            ZStack {
                if state == .listening { pulseRings(t: t) }

                Circle()
                    .fill(RadialGradient(
                        colors: haloColors,
                        center: .center, startRadius: 5, endRadius: 200
                    ))
                    .frame(width: 320, height: 320)
                    .blur(radius: 30)
                    .opacity(0.85)

                ZStack {
                    Circle()
                        .fill(LinearGradient(
                            colors: orbColors,
                            startPoint: .topLeading, endPoint: .bottomTrailing
                        ))
                    Circle()
                        .stroke(
                            LinearGradient(
                                colors: [.white.opacity(0.45), .white.opacity(0.05)],
                                startPoint: .topLeading, endPoint: .bottomTrailing
                            ),
                            lineWidth: 1.5
                        )
                    Circle()
                        .fill(RadialGradient(
                            colors: [.white.opacity(0.35), .clear],
                            center: UnitPoint(x: 0.32, y: 0.28),
                            startRadius: 0, endRadius: 90
                        ))
                }
                .frame(width: 220, height: 220)
                .scaleEffect(breatheScale(t))
                .shadow(color: shadowColor.opacity(0.55), radius: 28, y: 12)

                if state == .sending {
                    Circle()
                        .trim(from: 0, to: 0.72)
                        .stroke(
                            LinearGradient(
                                colors: [Color.cyan, Color.purple, Color.cyan.opacity(0.0)],
                                startPoint: .topLeading, endPoint: .bottomTrailing
                            ),
                            style: StrokeStyle(lineWidth: 4, lineCap: .round)
                        )
                        .frame(width: 244, height: 244)
                        .rotationEffect(.degrees(t * 240))
                }

                Image(systemName: iconName)
                    .font(.system(size: 76, weight: .heavy))
                    .foregroundStyle(.white)
                    .shadow(color: .black.opacity(0.35), radius: 4, y: 2)
                    .scaleEffect(state == .listening ? 1.0 + CGFloat(level) * 0.10 : 1.0)
                    .animation(.easeOut(duration: 0.08), value: level)
            }
            .frame(width: 320, height: 320)
        }
    }

    private func pulseRings(t: Double) -> some View {
        let cycle = 1.6
        return ZStack {
            ForEach(0..<3, id: \.self) { i in
                let phase = (t + Double(i) * cycle / 3).truncatingRemainder(dividingBy: cycle) / cycle
                let baseSize: CGFloat = 220
                let extra: CGFloat = 220 * (0.6 + CGFloat(level) * 1.8)
                let ringSize = baseSize + extra * CGFloat(phase)
                Circle()
                    .stroke(
                        Color(red: 1.0, green: 0.32, blue: 0.45)
                            .opacity(max(0, 0.55 * (1.0 - Double(phase)))),
                        lineWidth: 3
                    )
                    .frame(width: ringSize, height: ringSize)
            }
        }
    }

    private var iconName: String {
        switch state {
        case .idle: return "mic.fill"
        case .listening: return "waveform"
        case .sending: return "paperplane.fill"
        case .error: return "exclamationmark.triangle.fill"
        }
    }

    private var orbColors: [Color] {
        switch state {
        case .idle:
            return [Color(red: 0.42, green: 0.30, blue: 0.95),
                    Color(red: 0.18, green: 0.55, blue: 0.95)]
        case .listening:
            return [Color(red: 1.00, green: 0.30, blue: 0.45),
                    Color(red: 0.78, green: 0.12, blue: 0.55)]
        case .sending:
            return [Color(red: 0.18, green: 0.55, blue: 0.95),
                    Color(red: 0.05, green: 0.85, blue: 0.95)]
        case .error:
            return [Color(red: 0.95, green: 0.50, blue: 0.20),
                    Color(red: 0.75, green: 0.15, blue: 0.15)]
        }
    }

    private var haloColors: [Color] {
        switch state {
        case .idle:
            return [Color(red: 0.5, green: 0.35, blue: 1.0).opacity(0.75),
                    Color(red: 0.2, green: 0.5, blue: 1.0).opacity(0.30),
                    .clear]
        case .listening:
            return [Color(red: 1.0, green: 0.32, blue: 0.45).opacity(0.85),
                    Color.pink.opacity(0.40),
                    .clear]
        case .sending:
            return [Color.cyan.opacity(0.85),
                    Color.blue.opacity(0.40),
                    .clear]
        case .error:
            return [Color.orange.opacity(0.7), Color.red.opacity(0.35), .clear]
        }
    }

    private var shadowColor: Color {
        switch state {
        case .idle: return Color(red: 0.3, green: 0.2, blue: 0.85)
        case .listening: return Color(red: 1.0, green: 0.2, blue: 0.4)
        case .sending: return Color.cyan
        case .error: return Color.orange
        }
    }

    private func breatheScale(_ t: Double) -> CGFloat {
        switch state {
        case .idle:
            return 1.0 + CGFloat(sin(t * 1.4) * 0.025)
        case .listening:
            return 1.0 + CGFloat(level) * 0.18 + CGFloat(sin(t * 5) * 0.015)
        case .sending:
            return 1.0 + CGFloat(sin(t * 2.4) * 0.02)
        case .error:
            return 1.0 + CGFloat(sin(t * 8) * 0.012)
        }
    }
}

// MARK: - Cards

struct ResponseCard: View {
    let resp: PiResponse

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 6) {
                Image(systemName: "ear.fill")
                Text("Heard")
            }
            .font(.caption.bold())
            .foregroundStyle(.white.opacity(0.6))

            if resp.transcript.isEmpty {
                Label("(silence — check mic, speak louder)", systemImage: "speaker.slash.fill")
                    .font(.body)
                    .foregroundStyle(.orange)
            } else {
                Text("\u{201C}\(resp.transcript)\u{201D}")
                    .font(.system(.body, design: .rounded))
                    .foregroundStyle(.white)
                    .fixedSize(horizontal: false, vertical: true)
            }

            if let mr = resp.mac_result {
                Divider().background(.white.opacity(0.1))
                HStack(spacing: 6) {
                    Image(systemName: "iphone.gen3")
                    Text("Sim action")
                    Spacer()
                    if let d = mr.duration_ms {
                        Text("\(d)ms")
                            .font(.caption.monospacedDigit())
                            .foregroundStyle(.white.opacity(0.5))
                    }
                }
                .font(.caption.bold())
                .foregroundStyle(.white.opacity(0.6))

                HStack(spacing: 8) {
                    Image(systemName: (mr.success ?? false) ? "checkmark.seal.fill" : "xmark.octagon.fill")
                        .foregroundStyle((mr.success ?? false) ? .green : .red)
                        .imageScale(.large)
                    Text(mr.action ?? "?")
                        .font(.system(.body, design: .monospaced).weight(.medium))
                        .foregroundStyle(.white)
                    Spacer()
                }
                if let err = mr.error, !(mr.success ?? false) {
                    Text(err)
                        .font(.caption2.monospaced())
                        .foregroundStyle(.red)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }

            Divider().background(.white.opacity(0.1))

            HStack(spacing: 10) {
                if let s = resp.transcribe_ms { stat("STT", "\(s)ms") }
                if let s = resp.intent_ms { stat("Intent", "\(s)ms") }
                if let s = resp.forward_ms { stat("Fwd", "\(s)ms") }
                if let s = resp.total_ms { stat("Total", "\(s)ms", emphasis: true) }
            }
        }
        .padding(16)
        .background {
            RoundedRectangle(cornerRadius: 22, style: .continuous)
                .fill(.ultraThinMaterial)
                .overlay(
                    RoundedRectangle(cornerRadius: 22, style: .continuous)
                        .stroke(LinearGradient(
                            colors: [.white.opacity(0.20), .white.opacity(0.04)],
                            startPoint: .topLeading, endPoint: .bottomTrailing
                        ), lineWidth: 1)
                )
        }
        .shadow(color: .black.opacity(0.35), radius: 20, y: 8)
    }

    private func stat(_ name: String, _ value: String, emphasis: Bool = false) -> some View {
        VStack(spacing: 2) {
            Text(name).font(.caption2).foregroundStyle(.white.opacity(0.45))
            Text(value)
                .font(.caption.monospacedDigit().weight(emphasis ? .bold : .regular))
                .foregroundStyle(emphasis ? .white : .white.opacity(0.78))
        }
        .frame(maxWidth: .infinity)
    }
}

struct ErrorCard: View {
    let message: String
    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: "exclamationmark.triangle.fill")
                .foregroundStyle(.orange)
                .imageScale(.large)
            VStack(alignment: .leading, spacing: 4) {
                Text("Failed").font(.caption.bold()).foregroundStyle(.orange)
                Text(message)
                    .font(.footnote)
                    .foregroundStyle(.white.opacity(0.85))
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(14)
        .background {
            RoundedRectangle(cornerRadius: 18, style: .continuous)
                .fill(.ultraThinMaterial)
                .overlay(
                    RoundedRectangle(cornerRadius: 18, style: .continuous)
                        .stroke(Color.orange.opacity(0.35), lineWidth: 1)
                )
        }
    }
}

// MARK: - Settings

struct SettingsSheet: View {
    @Binding var piURLString: String
    @Binding var bearer: String
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField("Pi URL", text: $piURLString, prompt: Text("http://100.85.125.15:9100"))
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .keyboardType(.URL)
                    TextField("Bearer (optional)", text: $bearer)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                } header: {
                    Text("Raspberry Pi")
                } footer: {
                    Text("Audio is uploaded over Tailscale to the Pi for STT + intent.")
                }
            }
            .navigationTitle("Settings")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") {
                        WoolyConfig.piURLString = piURLString
                        WoolyConfig.bearer = bearer
                        dismiss()
                    }
                    .fontWeight(.semibold)
                }
            }
        }
    }
}

#Preview { ContentView() }

// MARK: - Live Activity manager

final class LiveActivityManager {
    #if canImport(ActivityKit)
    @available(iOS 16.2, *)
    private var activity: Activity<WoolyActivityAttributes>? {
        get { _activity as? Activity<WoolyActivityAttributes> }
        set { _activity = newValue }
    }
    private var _activity: Any?
    #endif

    func start() async {
        #if canImport(ActivityKit)
        guard #available(iOS 16.2, *) else { return }
        guard ActivityAuthorizationInfo().areActivitiesEnabled else { return }
        await endIfRunning()
        let attrs = WoolyActivityAttributes(startedAt: Date())
        let initial = WoolyActivityAttributes.ContentState(phase: .listening)
        do {
            activity = try Activity.request(
                attributes: attrs,
                content: .init(state: initial, staleDate: Date().addingTimeInterval(120)),
                pushType: nil
            )
        } catch {
            // Live Activities disabled or quota — silently ignore; main UI still works.
        }
        #endif
    }

    func transitionToSending() async {
        #if canImport(ActivityKit)
        guard #available(iOS 16.2, *), let a = activity else { return }
        var s = a.content.state
        s.phase = .sending
        await a.update(.init(state: s, staleDate: Date().addingTimeInterval(120)))
        #endif
    }

    func transitionToDone(from resp: PiResponse) async {
        #if canImport(ActivityKit)
        guard #available(iOS 16.2, *), let a = activity else { return }
        let mr = resp.mac_result
        let success = mr?.success ?? true
        let durationMs = resp.total_ms ?? mr?.duration_ms ?? 0
        let stepsTotal = 0
        let stepsDone = 0
        let summary = makeSummary(transcript: resp.transcript, action: mr?.action, success: success)
        let s = WoolyActivityAttributes.ContentState(
            phase: success ? .done : .error,
            transcript: resp.transcript,
            summary: summary,
            success: success,
            durationMs: durationMs,
            stepsDone: stepsDone,
            stepsTotal: stepsTotal
        )
        let alert = AlertConfiguration(
            title: success ? "Wooly · done" : "Wooly · failed",
            body: summary.isEmpty ? "Tap to return" : "\(summary). Tap to return.",
            sound: .default
        )
        await a.update(.init(state: s, staleDate: Date().addingTimeInterval(60)), alertConfiguration: alert)
        // Auto-end after 12s if user hasn't tapped (system also dismisses).
        Task { [weak self] in
            try? await Task.sleep(nanoseconds: 12_000_000_000)
            await self?.endIfRunning()
        }
        #endif
    }

    func transitionToError(message: String) async {
        #if canImport(ActivityKit)
        guard #available(iOS 16.2, *), let a = activity else { return }
        let s = WoolyActivityAttributes.ContentState(
            phase: .error, summary: String(message.prefix(80)), success: false
        )
        await a.update(.init(state: s, staleDate: Date().addingTimeInterval(60)))
        Task { [weak self] in
            try? await Task.sleep(nanoseconds: 8_000_000_000)
            await self?.endIfRunning()
        }
        #endif
    }

    func endIfRunning() async {
        #if canImport(ActivityKit)
        guard #available(iOS 16.2, *), let a = activity else { return }
        await a.end(nil, dismissalPolicy: .immediate)
        activity = nil
        #endif
    }

    private func makeSummary(transcript: String, action: String?, success: Bool) -> String {
        let act = action ?? "?"
        if !success { return "\(act) failed" }
        let trimmedTranscript = transcript.trimmingCharacters(in: .whitespacesAndNewlines)
        if !trimmedTranscript.isEmpty {
            return String(trimmedTranscript.prefix(60))
        }
        return act
    }
}

// MARK: - Island return flash

private struct IslandReturnFlash: View {
    var body: some View {
        VStack {
            Spacer()
            HStack(spacing: 10) {
                Image(systemName: "checkmark.seal.fill")
                    .foregroundStyle(.green)
                Text("Welcome back")
                    .font(.system(.body, design: .rounded, weight: .heavy))
                    .foregroundStyle(.white)
            }
            .padding(.horizontal, 18)
            .padding(.vertical, 12)
            .background(.ultraThinMaterial, in: Capsule())
            .overlay(Capsule().stroke(.green.opacity(0.6), lineWidth: 1))
            .shadow(color: .green.opacity(0.4), radius: 18, y: 4)
            Spacer().frame(height: 90)
        }
    }
}
