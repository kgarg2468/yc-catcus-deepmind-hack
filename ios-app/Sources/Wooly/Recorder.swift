import AVFoundation
import Foundation
import SwiftUI

@MainActor
final class Recorder: ObservableObject {
    @Published private(set) var isRecording = false
    @Published private(set) var error: String?
    @Published private(set) var lastDurationS: Double = 0
    @Published private(set) var level: Float = 0  // 0.0–1.0, smoothed

    private var recorder: AVAudioRecorder?
    private var fileURL: URL?
    private var startedAt: Date?
    private var meterTimer: Timer?

    var permissionState: AVAudioApplication.recordPermission { AVAudioApplication.shared.recordPermission }

    var permissionLabel: String {
        switch AVAudioApplication.shared.recordPermission {
        case .granted: return "granted"
        case .denied: return "denied"
        case .undetermined: return "undetermined"
        @unknown default: return "unknown"
        }
    }

    func start() {
        error = nil
        let perm = AVAudioApplication.shared.recordPermission
        if perm == .denied {
            error = "Microphone denied. Open Settings → Wooly → Microphone."
            return
        }
        if perm == .undetermined {
            // fire request — first call returns immediately, prompt shown OS-side
            AVAudioApplication.requestRecordPermission { _ in }
            error = "Granting mic — tap mic again."
            return
        }
        do {
            let session = AVAudioSession.sharedInstance()
            try session.setCategory(.record, mode: .default)
            try session.setActive(true)

            let url = FileManager.default.temporaryDirectory
                .appendingPathComponent("wooly-\(Int(Date().timeIntervalSince1970)).wav")
            let settings: [String: Any] = [
                AVFormatIDKey: Int(kAudioFormatLinearPCM),
                AVSampleRateKey: 16_000,
                AVNumberOfChannelsKey: 1,
                AVLinearPCMBitDepthKey: 16,
                AVLinearPCMIsBigEndianKey: false,
                AVLinearPCMIsFloatKey: false,
            ]
            let r = try AVAudioRecorder(url: url, settings: settings)
            r.isMeteringEnabled = true
            r.prepareToRecord()
            if !r.record() {
                throw NSError(domain: "wooly", code: 1, userInfo: [NSLocalizedDescriptionKey: "AVAudioRecorder.record() returned false"])
            }
            recorder = r
            fileURL = url
            startedAt = Date()
            isRecording = true
            startMeterPolling()
        } catch {
            self.error = "record start failed: \(error.localizedDescription)"
        }
    }

    func stop() -> URL? {
        guard let r = recorder else { return nil }
        r.stop()
        isRecording = false
        lastDurationS = Date().timeIntervalSince(startedAt ?? Date())
        try? AVAudioSession.sharedInstance().setActive(false)
        let url = fileURL
        recorder = nil
        fileURL = nil
        startedAt = nil
        stopMeterPolling()
        return url
    }

    private func startMeterPolling() {
        meterTimer?.invalidate()
        let timer = Timer.scheduledTimer(withTimeInterval: 1.0 / 30.0, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.sampleMeter() }
        }
        RunLoop.main.add(timer, forMode: .common)
        meterTimer = timer
    }

    private func stopMeterPolling() {
        meterTimer?.invalidate()
        meterTimer = nil
        // Decay back to zero
        Task { @MainActor in
            withAnimation(.easeOut(duration: 0.25)) { self.level = 0 }
        }
    }

    private func sampleMeter() {
        guard let r = recorder else { return }
        r.updateMeters()
        let dB = r.averagePower(forChannel: 0)  // typically -160 (silent) to 0 (max)
        // Normalize: clamp -50 dB → 0, 0 dB → 1
        let clamped = max(-50.0, min(0.0, Double(dB)))
        let lin = Float(pow(10.0, clamped / 20.0))  // perceptually closer to amplitude
        // Smooth (low-pass) so the orb breathes instead of jittering
        let alpha: Float = 0.35
        level = level * (1 - alpha) + lin * alpha
    }

    static func requestMicPermission() async -> Bool {
        await withCheckedContinuation { cont in
            AVAudioApplication.requestRecordPermission { ok in cont.resume(returning: ok) }
        }
    }
}
