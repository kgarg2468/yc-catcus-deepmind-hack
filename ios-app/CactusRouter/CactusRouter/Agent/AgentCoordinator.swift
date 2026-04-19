import Foundation
import SwiftUI

struct LogLine: Identifiable, Equatable {
    enum Kind: Equatable { case info, user, assistant, tool, error }
    let id = UUID()
    let kind: Kind
    let text: String
    let ts: Date = .init()
}

enum AppPhase: Equatable {
    case bootstrapping(String)
    case downloadingModels(fractionWhisper: Double, fractionAgent: Double, active: String)
    case ready
    case recording(secondsElapsed: Int)
    case transcribing
    case running
    case error(String)
}

@MainActor
final class AgentCoordinator: ObservableObject {
    @Published private(set) var phase: AppPhase = .bootstrapping("starting")
    @Published private(set) var log: [LogLine] = []
    @Published private(set) var transcript: String = ""

    private let whisperID = "openai/whisper-small"
    private let agentID   = "google/gemma-4-E2B-it"

    private let downloader = ModelDownloader(baseDir: ModelDownloader.defaultBaseDir)
    private let whisper = CactusWhisper()
    private let agent = CactusAgent()
    private let voice = VoiceCapture()
    private let proxy = MacProxyClient(
        baseURL: ProxyConfig.baseURL,
        token: ProxyConfig.token
    )

    private var runTask: Task<Void, Never>?
    private var recordingTick: Task<Void, Never>?

    init() {}

    // MARK: Bootstrap

    func bootstrap() async {
        append(.info, "Cactus Router starting.")
        append(.info, "Mac proxy: \(ProxyConfig.baseURL.absoluteString)")

        // Quick healthz to confirm LAN/Tailnet reachability
        do {
            let ok = try await proxy.healthz()
            append(.info, ok ? "Mac proxy OK" : "Mac proxy responded but not OK")
        } catch {
            append(.error, "Mac proxy unreachable: \(error)")
        }

        await downloadAndLoadModels()
    }

    private func downloadAndLoadModels() async {
        var wFrac = 0.0, aFrac = 0.0

        phase = .downloadingModels(
            fractionWhisper: 0, fractionAgent: 0, active: "whisper-small"
        )
        append(.info, "Downloading \(whisperID) (~150 MB)…")
        let whisperDir: URL
        do {
            whisperDir = try await downloader.ensureModel(id: whisperID) { p in
                wFrac = p.fraction
                Task { @MainActor in
                    self.phase = .downloadingModels(
                        fractionWhisper: wFrac, fractionAgent: aFrac, active: "whisper-small"
                    )
                }
            }
            append(.info, "whisper ready: \(whisperDir.lastPathComponent)")
        } catch {
            append(.error, "whisper download: \(error)")
            phase = .error("whisper download failed")
            return
        }

        phase = .downloadingModels(
            fractionWhisper: 1, fractionAgent: 0, active: "gemma-4-E2B"
        )
        append(.info, "Downloading \(agentID) (~1.5 GB)…")
        let agentDir: URL
        do {
            agentDir = try await downloader.ensureModel(id: agentID) { p in
                aFrac = p.fraction
                Task { @MainActor in
                    self.phase = .downloadingModels(
                        fractionWhisper: 1, fractionAgent: aFrac, active: "gemma-4-E2B"
                    )
                }
            }
            append(.info, "gemma ready: \(agentDir.lastPathComponent)")
        } catch {
            append(.error, "gemma download: \(error)")
            phase = .error("gemma download failed")
            return
        }

        phase = .bootstrapping("loading models")
        do {
            try await whisper.load(weightsDir: whisperDir)
            append(.info, "whisper loaded")
            try await agent.load(weightsDir: agentDir)
            append(.info, "gemma loaded")
            phase = .ready
            append(.info, "Ready. Hold the record button and speak.")
        } catch {
            append(.error, "load failed: \(error)")
            phase = .error("model load failed")
        }
    }

    // MARK: Record → transcribe → agent

    func startRecording() {
        guard phase == .ready else { return }
        Task {
            do {
                try await voice.start()
                phase = .recording(secondsElapsed: 0)
                recordingTick = Task { [weak self] in
                    let started = Date()
                    while let self, await self.voice.isRunning {
                        try? await Task.sleep(nanoseconds: 200_000_000)
                        let s = Int(Date().timeIntervalSince(started))
                        await MainActor.run { self.phase = .recording(secondsElapsed: s) }
                    }
                }
            } catch {
                append(.error, "record start: \(error)")
                phase = .ready
            }
        }
    }

    func stopRecordingAndRun() {
        recordingTick?.cancel()
        recordingTick = nil
        Task {
            let pcm: Data
            do {
                pcm = try await voice.stop()
            } catch {
                append(.error, "record stop: \(error)")
                phase = .ready
                return
            }
            if pcm.isEmpty {
                phase = .ready
                return
            }
            await transcribeAndRun(pcm: pcm)
        }
    }

    private func transcribeAndRun(pcm: Data) async {
        phase = .transcribing
        let t0 = Date()
        let text: String
        do {
            text = try await whisper.transcribe(pcm: pcm)
        } catch {
            append(.error, "whisper: \(error)")
            phase = .ready
            return
        }
        let ms = Int(Date().timeIntervalSince(t0) * 1000)
        transcript = text
        append(.user, "🎙 [\(ms)ms] \(text)")

        if text.isEmpty {
            append(.info, "no transcript; skipping")
            phase = .ready
            return
        }

        phase = .running
        let loop = AgentLoop(
            agent: agent,
            proxy: proxy,
            onStep: { [weak self] step in
                await MainActor.run {
                    self?.append(.tool, "→ [\(step.index)] \(step.tool)(\(step.argsPreview))  \(step.result) \(step.latencyMs)ms")
                }
            },
            onThought: { [weak self] line in
                await MainActor.run { self?.append(.assistant, line) }
            }
        )

        let result = await loop.run(goal: text)
        switch result {
        case .success(let summary): append(.info, "✅ \(summary)")
        case .maxSteps:             append(.info, "⚠ max steps")
        case .stuck:                append(.info, "⚠ stuck")
        case .cancelled:            append(.info, "cancelled")
        case .error(let m):         append(.error, "⛔ \(m)")
        }
        phase = .ready
    }

    func cancelRun() {
        runTask?.cancel()
        phase = .ready
    }

    // MARK: Log helpers

    private func append(_ kind: LogLine.Kind, _ text: String) {
        log.append(LogLine(kind: kind, text: text))
        if log.count > 500 { log.removeFirst(log.count - 500) }
    }
}
