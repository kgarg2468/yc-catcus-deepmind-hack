import ActivityKit
import Foundation

@available(iOS 16.2, *)
public struct WoolyActivityAttributes: ActivityAttributes {
    public typealias ContentStateLatest = ContentState

    public struct ContentState: Codable, Hashable {
        public var phase: Phase
        public var transcript: String
        public var summary: String
        public var success: Bool
        public var durationMs: Int
        public var stepsDone: Int
        public var stepsTotal: Int

        public enum Phase: String, Codable, Hashable {
            case listening
            case sending
            case done
            case error
        }

        public init(
            phase: Phase,
            transcript: String = "",
            summary: String = "",
            success: Bool = false,
            durationMs: Int = 0,
            stepsDone: Int = 0,
            stepsTotal: Int = 0
        ) {
            self.phase = phase
            self.transcript = transcript
            self.summary = summary
            self.success = success
            self.durationMs = durationMs
            self.stepsDone = stepsDone
            self.stepsTotal = stepsTotal
        }
    }

    public var startedAt: Date

    public init(startedAt: Date = Date()) {
        self.startedAt = startedAt
    }
}

public enum WoolyDeepLink {
    public static let scheme = "wooly"
    public static let returnHost = "done"
    public static let returnURL = URL(string: "\(scheme)://\(returnHost)")!
}
