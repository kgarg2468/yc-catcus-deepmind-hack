import Foundation
import ZipArchive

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
    private let session: URLSession

    public init(baseDir: URL) {
        self.baseDir = baseDir
        let cfg = URLSessionConfiguration.default
        cfg.timeoutIntervalForRequest = 300      // 5 min between bytes
        cfg.timeoutIntervalForResource = 3600    // 60 min total per resource
        cfg.waitsForConnectivity = true
        cfg.allowsExpensiveNetworkAccess = true
        cfg.allowsConstrainedNetworkAccess = false
        self.session = URLSession(configuration: cfg)
    }

    public static var defaultBaseDir: URL {
        let docs = try! FileManager.default.url(
            for: .documentDirectory, in: .userDomainMask,
            appropriateFor: nil, create: true
        )
        return docs.appendingPathComponent("cactus/weights", isDirectory: true)
    }

    /// Sentinel written after a successful extract. Bumping this invalidates
    /// prior extractions (e.g. from the old ZIPFoundation flow that missed
    /// files on >4GB Zip64 archives).
    private static let extractorVersion = "v3-sszip"

    /// Returns the directory containing extracted weights for `id`.
    /// Skips download if `config.txt` + valid extractor sentinel are both present.
    public func ensureModel(
        id: String,
        precision: String = "INT4",
        onProgress: @Sendable (Progress) -> Void = { _ in }
    ) async throws -> URL {
        let dirName = (id.split(separator: "/").last.map(String.init) ?? id).lowercased()
        let targetDir = baseDir.appendingPathComponent(dirName, isDirectory: true)
        let configFile = targetDir.appendingPathComponent("config.txt")
        let sentinel = targetDir.appendingPathComponent(".cactus-extract.ok")
        if FileManager.default.fileExists(atPath: configFile.path),
           let stamp = try? String(contentsOf: sentinel, encoding: .utf8),
           stamp.trimmingCharacters(in: .whitespacesAndNewlines) == Self.extractorVersion {
            return targetDir
        }
        // Stale / incomplete extract — nuke dir AND any prior partial zip
        // (earlier versions could leave an over-sized, corrupt zip on disk).
        try? FileManager.default.removeItem(at: targetDir)
        let zipURL = baseDir.appendingPathComponent("\(dirName).zip")
        try? FileManager.default.removeItem(at: zipURL)

        try FileManager.default.createDirectory(
            at: baseDir, withIntermediateDirectories: true
        )

        let repoName = String(id.split(separator: "/").last ?? "")
        let precLower = precision.lowercased()
        let candidates = [
            "weights/\(dirName)-\(precLower)-apple.zip",
            "weights/\(dirName)-\(precLower).zip",
        ]

        var lastErr: Error?
        var downloaded = false
        for rel in candidates {
            guard let url = URL(
                string: "https://huggingface.co/Cactus-Compute/\(repoName)/resolve/main/\(rel)"
            ) else { continue }
            do {
                try await stream(url: url, to: zipURL, onProgress: onProgress)
                downloaded = true
                break
            } catch Err.notFound {
                lastErr = Err.notFound(rel)
                continue
            } catch {
                lastErr = error
                continue
            }
        }
        if !downloaded {
            throw lastErr ?? Err.notFound("no candidate resolved")
        }
        try unzip(zipURL: zipURL, into: targetDir)
        try? FileManager.default.removeItem(at: zipURL)

        guard FileManager.default.fileExists(atPath: configFile.path) else {
            try? FileManager.default.removeItem(at: targetDir)
            throw Err.corrupt
        }
        try? Self.extractorVersion.write(
            to: sentinel, atomically: true, encoding: .utf8
        )
        return targetDir
    }

    /// Retry-with-Range wrapper. Keeps partial bytes on disk between attempts
    /// so connection drops on 4GB+ downloads resume instead of starting over.
    private func stream(
        url: URL,
        to dest: URL,
        onProgress: @Sendable (Progress) -> Void
    ) async throws {
        let maxAttempts = 8
        var attempt = 0
        var total: Int64 = -1
        var written: Int64 = {
            let a = try? dest.resourceValues(forKeys: [.fileSizeKey])
            return Int64(a?.fileSize ?? 0)
        }()

        while true {
            attempt += 1
            do {
                let got = try await streamOnce(
                    url: url, dest: dest,
                    from: written, expectedTotal: total,
                    onProgress: onProgress
                )
                written = got.written
                total = got.total
                if total > 0, written >= total { break }
                if total <= 0 { break }  // server gave no length; trust EOF
            } catch let e as Err {
                throw e                          // 404 / 429 — don't retry
            } catch {
                if attempt >= maxAttempts {
                    try? FileManager.default.removeItem(at: dest)
                    throw Err.network("gave up after \(attempt) attempts: \(error.localizedDescription)")
                }
                let backoff = UInt64(min(30, 2 << min(attempt, 5))) * 1_000_000_000
                try? await Task.sleep(nanoseconds: backoff)
                // re-read what's on disk in case partial chunk flushed
                if let a = try? dest.resourceValues(forKeys: [.fileSizeKey]),
                   let sz = a.fileSize {
                    written = Int64(sz)
                }
                continue
            }
        }

        if total > 0, written < total {
            try? FileManager.default.removeItem(at: dest)
            throw Err.network("truncated: \(written)/\(total) bytes")
        }
    }

    private struct StreamResult { let written: Int64; let total: Int64 }

    private func streamOnce(
        url: URL,
        dest: URL,
        from: Int64,
        expectedTotal: Int64,
        onProgress: @Sendable (Progress) -> Void
    ) async throws -> StreamResult {
        var req = URLRequest(url: url)
        req.timeoutInterval = 300
        if from > 0 {
            req.setValue("bytes=\(from)-", forHTTPHeaderField: "Range")
        }
        let (bytes, resp) = try await session.bytes(for: req)
        guard let http = resp as? HTTPURLResponse else {
            throw Err.network("non-HTTP response")
        }
        var fromEffective = from
        switch http.statusCode {
        case 200:
            // Server ignored Range (or we asked for 0-). If we had a partial,
            // its bytes can't be reused without corruption — wipe and restart.
            if from > 0 {
                try? FileManager.default.removeItem(at: dest)
                fromEffective = 0
            }
        case 206: break
        case 404: throw Err.notFound(url.absoluteString)
        case 429:
            let s = Double(http.value(forHTTPHeaderField: "Retry-After") ?? "") ?? 30
            throw Err.rateLimited(s)
        case 416:
            return StreamResult(written: from, total: from)
        default:
            throw Err.network("status \(http.statusCode)")
        }

        // Parse Content-Range: "bytes START-END/TOTAL"
        var crStart: Int64 = -1
        var total: Int64 = expectedTotal
        if let cr = http.value(forHTTPHeaderField: "Content-Range") {
            let stripped = cr.replacingOccurrences(of: "bytes ", with: "")
            let sides = stripped.split(separator: "/", maxSplits: 1)
            if sides.count == 2, let t = Int64(sides[1]) { total = t }
            if let range = sides.first {
                let pair = range.split(separator: "-", maxSplits: 1)
                if let s = pair.first, let v = Int64(s) { crStart = v }
            }
        } else if http.statusCode == 200 {
            total = http.expectedContentLength
            crStart = 0
        } else if total <= 0 {
            total = http.expectedContentLength
            if fromEffective > 0, total > 0 { total += fromEffective }
        }

        // 206 with a start offset we didn't ask for → untrusted; wipe + restart.
        if http.statusCode == 206, crStart >= 0, crStart != fromEffective {
            try? FileManager.default.removeItem(at: dest)
            fromEffective = 0
        }

        if !FileManager.default.fileExists(atPath: dest.path) {
            FileManager.default.createFile(atPath: dest.path, contents: nil)
        }
        guard let handle = try? FileHandle(forWritingTo: dest) else {
            throw Err.disk("cannot open \(dest.path)")
        }
        defer { try? handle.close() }
        if fromEffective == 0 {
            try handle.truncate(atOffset: 0)
        } else {
            try handle.seekToEnd()
        }

        var buffer = Data()
        buffer.reserveCapacity(4 << 20)
        var written = fromEffective

        for try await byte in bytes {
            // Hard cap so a misbehaving CDN can't overshoot Content-Length.
            if total > 0, written + Int64(buffer.count) >= total { break }
            buffer.append(byte)
            if buffer.count >= (4 << 20) {
                try handle.write(contentsOf: buffer)
                written += Int64(buffer.count)
                onProgress(Progress(bytesWritten: written, totalBytes: total))
                buffer.removeAll(keepingCapacity: true)
            }
        }
        if !buffer.isEmpty {
            // Trim the tail buffer so we don't exceed `total`.
            if total > 0, written + Int64(buffer.count) > total {
                let trim = Int(total - written)
                if trim > 0 { buffer = buffer.prefix(trim) } else { buffer.removeAll() }
            }
            if !buffer.isEmpty {
                try handle.write(contentsOf: buffer)
                written += Int64(buffer.count)
                onProgress(Progress(bytesWritten: written, totalBytes: total))
            }
        }

        return StreamResult(written: written, total: total)
    }

    private func unzip(zipURL: URL, into dir: URL) throws {
        try FileManager.default.createDirectory(
            at: dir, withIntermediateDirectories: true
        )
        // SSZipArchive handles Zip64 >4GB archives reliably.
        do {
            try SSZipArchive.unzipFile(
                atPath: zipURL.path,
                toDestination: dir.path,
                overwrite: true,
                password: nil
            )
        } catch {
            throw Err.corrupt
        }
    }
}
