import Foundation
import ZIPFoundation

/// Port of `cactus/python/src/downloads.py`.
/// Downloads Cactus-Compute weight zips from HuggingFace and unpacks them.
public actor ModelDownloader {
    public enum Err: Error, CustomStringConvertible {
        case notFound(String)
        case rateLimited(TimeInterval)
        case corrupt
        case network(String)
        case disk(String)

        public var description: String {
            switch self {
            case .notFound(let u): "not found: \(u)"
            case .rateLimited(let s): "rate limited (\(Int(s))s)"
            case .corrupt: "corrupt archive"
            case .network(let m): "network: \(m)"
            case .disk(let m): "disk: \(m)"
            }
        }
    }

    public struct Progress: Equatable {
        public let bytesWritten: Int64
        public let totalBytes: Int64
        public var fraction: Double {
            totalBytes > 0 ? Double(bytesWritten) / Double(totalBytes) : 0
        }
    }

    public let baseDir: URL

    public init(baseDir: URL) {
        self.baseDir = baseDir
    }

    public static var defaultBaseDir: URL {
        let docs = try! FileManager.default.url(
            for: .documentDirectory, in: .userDomainMask,
            appropriateFor: nil, create: true
        )
        return docs.appendingPathComponent("cactus/weights", isDirectory: true)
    }

    /// Returns the directory containing extracted weights for `id`.
    /// Skips download if `config.txt` already present.
    public func ensureModel(
        id: String,
        precision: String = "INT4",
        onProgress: @Sendable (Progress) -> Void = { _ in }
    ) async throws -> URL {
        let dirName = (id.split(separator: "/").last.map(String.init) ?? id).lowercased()
        let targetDir = baseDir.appendingPathComponent(dirName, isDirectory: true)
        let configFile = targetDir.appendingPathComponent("config.txt")
        if FileManager.default.fileExists(atPath: configFile.path) {
            return targetDir
        }

        try FileManager.default.createDirectory(
            at: baseDir, withIntermediateDirectories: true
        )

        let repoName = String(id.split(separator: "/").last ?? "")
        guard let url = URL(
            string: "https://huggingface.co/Cactus-Compute/\(repoName)/resolve/main/\(precision).zip"
        ) else {
            throw Err.network("bad URL")
        }
        let zipURL = baseDir.appendingPathComponent("\(dirName).zip")

        try await stream(url: url, to: zipURL, onProgress: onProgress)
        try unzip(zipURL: zipURL, into: targetDir)
        try? FileManager.default.removeItem(at: zipURL)

        guard FileManager.default.fileExists(atPath: configFile.path) else {
            try? FileManager.default.removeItem(at: targetDir)
            throw Err.corrupt
        }
        return targetDir
    }

    private func stream(
        url: URL,
        to dest: URL,
        onProgress: @Sendable (Progress) -> Void
    ) async throws {
        var req = URLRequest(url: url)
        req.timeoutInterval = 60
        let (bytes, resp) = try await URLSession.shared.bytes(for: req)
        guard let http = resp as? HTTPURLResponse else {
            throw Err.network("non-HTTP response")
        }
        switch http.statusCode {
        case 200: break
        case 404: throw Err.notFound(url.absoluteString)
        case 429:
            let s = Double(http.value(forHTTPHeaderField: "Retry-After") ?? "") ?? 30
            throw Err.rateLimited(s)
        default:
            throw Err.network("status \(http.statusCode)")
        }

        let total = http.expectedContentLength
        try? FileManager.default.removeItem(at: dest)
        FileManager.default.createFile(atPath: dest.path, contents: nil)
        guard let handle = try? FileHandle(forWritingTo: dest) else {
            throw Err.disk("cannot open \(dest.path)")
        }
        defer { try? handle.close() }

        var buffer = Data()
        buffer.reserveCapacity(1 << 20)
        var written: Int64 = 0

        for try await byte in bytes {
            buffer.append(byte)
            if buffer.count >= (1 << 20) {
                try handle.write(contentsOf: buffer)
                written += Int64(buffer.count)
                onProgress(Progress(bytesWritten: written, totalBytes: total))
                buffer.removeAll(keepingCapacity: true)
            }
        }
        if !buffer.isEmpty {
            try handle.write(contentsOf: buffer)
            written += Int64(buffer.count)
            onProgress(Progress(bytesWritten: written, totalBytes: total))
        }
    }

    private func unzip(zipURL: URL, into dir: URL) throws {
        try FileManager.default.createDirectory(
            at: dir, withIntermediateDirectories: true
        )
        do {
            try FileManager.default.unzipItem(at: zipURL, to: dir)
        } catch {
            throw Err.corrupt
        }
    }
}
