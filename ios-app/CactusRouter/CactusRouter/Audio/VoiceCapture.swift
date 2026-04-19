import Foundation
import AVFoundation

/// Captures 16 kHz mono Int16 PCM with hard duration cap + min length floor.
/// Call `start()` on button press, `stop()` on release (or it auto-stops at cap).
public actor VoiceCapture {
    public struct Config: Sendable {
        public var maxDurationSec: Int
        public var minDurationMs: Int
        public var sampleRate: Double
        public init(
            maxDurationSec: Int = 30,
            minDurationMs: Int = 300,
            sampleRate: Double = 16000
        ) {
            self.maxDurationSec = maxDurationSec
            self.minDurationMs = minDurationMs
            self.sampleRate = sampleRate
        }
    }

    public enum Err: Error, CustomStringConvertible {
        case permissionDenied, tooShort, underlying(String)
        public var description: String {
            switch self {
            case .permissionDenied: "microphone permission denied"
            case .tooShort: "recording too short"
            case .underlying(let m): "audio: \(m)"
            }
        }
    }

    public let config: Config
    private let engine = AVAudioEngine()
    private var pcm = Data()
    private var startedAt: Date?
    private var capTask: Task<Void, Never>?
    private var running = false

    public init(config: Config = .init()) { self.config = config }

    public var isRunning: Bool { running }

    public func start() async throws {
        guard !running else { return }
        try await Self.ensurePermission()

        let session = AVAudioSession.sharedInstance()
        try session.setCategory(.record, mode: .measurement, options: [.duckOthers])
        try session.setActive(true, options: [])

        pcm.removeAll(keepingCapacity: true)
        startedAt = .init()

        let input = engine.inputNode
        let inputFormat = input.outputFormat(forBus: 0)
        let targetFormat = AVAudioFormat(
            commonFormat: .pcmFormatInt16,
            sampleRate: config.sampleRate,
            channels: 1,
            interleaved: true
        )!
        guard let converter = AVAudioConverter(from: inputFormat, to: targetFormat) else {
            throw Err.underlying("no converter \(inputFormat) -> \(targetFormat)")
        }

        input.installTap(onBus: 0, bufferSize: 4096, format: inputFormat) { [weak self] buf, _ in
            guard let self else { return }
            let outCap = AVAudioFrameCount(
                Double(buf.frameLength) * targetFormat.sampleRate / inputFormat.sampleRate
            ) + 128
            guard let out = AVAudioPCMBuffer(pcmFormat: targetFormat, frameCapacity: outCap) else {
                return
            }
            var consumed = false
            var cErr: NSError?
            let status = converter.convert(to: out, error: &cErr) { _, inputStatus in
                if consumed {
                    inputStatus.pointee = .endOfStream
                    return nil
                }
                consumed = true
                inputStatus.pointee = .haveData
                return buf
            }
            if status == .error || cErr != nil { return }
            if let chan = out.int16ChannelData?.pointee {
                let byteCount = Int(out.frameLength) * MemoryLayout<Int16>.size
                let bytes = Data(bytes: chan, count: byteCount)
                Task { await self.append(bytes) }
            }
        }

        engine.prepare()
        try engine.start()
        running = true

        capTask = Task { [weak self] in
            guard let self else { return }
            let deadline = UInt64(config.maxDurationSec) * 1_000_000_000
            try? await Task.sleep(nanoseconds: deadline)
            _ = try? await self.stop()
        }
    }

    fileprivate func append(_ bytes: Data) {
        pcm.append(bytes)
    }

    @discardableResult
    public func stop() async throws -> Data {
        guard running else { return pcm }
        running = false
        capTask?.cancel()
        capTask = nil
        engine.inputNode.removeTap(onBus: 0)
        engine.stop()
        try? AVAudioSession.sharedInstance().setActive(false, options: [.notifyOthersOnDeactivation])

        let ms = Int((Date().timeIntervalSince(startedAt ?? .init())) * 1000)
        if ms < config.minDurationMs {
            pcm.removeAll(keepingCapacity: true)
            throw Err.tooShort
        }
        return pcm
    }

    public func currentDurationSeconds() -> Double {
        guard let s = startedAt else { return 0 }
        return Date().timeIntervalSince(s)
    }

    private static func ensurePermission() async throws {
        let session = AVAudioApplication.shared
        if session.recordPermission == .granted { return }
        if session.recordPermission == .denied { throw Err.permissionDenied }
        let granted = await AVAudioApplication.requestRecordPermission()
        if !granted { throw Err.permissionDenied }
    }
}
