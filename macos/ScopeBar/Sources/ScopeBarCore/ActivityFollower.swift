import Foundation
import Dispatch

/// Tail `activity.jsonl` with DispatchSource file monitoring (read-only).
public final class ActivityFollower: @unchecked Sendable {
    public let url: URL
    private var offset: UInt64 = 0
    private var source: DispatchSourceFileSystemObject?
    private var fileDescriptor: Int32 = -1
    private let queue = DispatchQueue(label: "scope.activity.follower")
    private var onEvents: (([ActivityEvent]) -> Void)?

    public init(url: URL) {
        self.url = url
    }

    public func start(onEvents: @escaping ([ActivityEvent]) -> Void) {
        self.onEvents = onEvents
        queue.async { [weak self] in
            self?.openAndWatch()
            self?.pollNewLines()
        }
    }

    public func stop() {
        queue.async { [weak self] in
            self?.source?.cancel()
            self?.source = nil
            if let self, self.fileDescriptor >= 0 {
                close(self.fileDescriptor)
                self.fileDescriptor = -1
            }
        }
    }

    public func reloadSnapshot(limit: Int = 200) -> [ActivityEvent] {
        // Include rotated peers after rename-rotation of activity.jsonl.
        JSONLParser.parseLogSet(primary: url, limit: limit)
    }

    private func openAndWatch() {
        source?.cancel()
        if fileDescriptor >= 0 {
            close(fileDescriptor)
            fileDescriptor = -1
        }
        let path = url.path
        let dir = url.deletingLastPathComponent().path
        // Read-only: never create the log or parent dirs.
        let fd = open(path, O_EVTONLY)
        // If missing, watch the directory for creation (dir must already exist).
        let watchFd = fd >= 0 ? fd : open(dir, O_EVTONLY)
        guard watchFd >= 0 else { return }
        fileDescriptor = watchFd
        let src = DispatchSource.makeFileSystemObjectSource(
            fileDescriptor: watchFd,
            eventMask: [.write, .extend, .rename, .delete, .attrib],
            queue: queue
        )
        src.setEventHandler { [weak self] in
            self?.pollNewLines()
        }
        src.setCancelHandler {
            close(watchFd)
        }
        source = src
        src.resume()
        if fd >= 0, fd != watchFd {
            close(fd)
        }
        // Start at EOF so we only emit new lines after launch (snapshot loaded separately).
        if let attrs = try? FileManager.default.attributesOfItem(atPath: path),
           let size = attrs[.size] as? NSNumber
        {
            offset = size.uint64Value
        } else {
            offset = 0
        }
    }

    private func pollNewLines() {
        let path = url.path
        guard FileManager.default.fileExists(atPath: path) else {
            offset = 0
            return
        }
        guard let handle = try? FileHandle(forReadingFrom: url) else { return }
        defer { try? handle.close() }
        let size = (try? FileManager.default.attributesOfItem(atPath: path)[.size] as? NSNumber)?.uint64Value ?? 0
        // Truncation or rename-rotate (new empty/smaller live file): restart at BOF.
        if size < offset {
            offset = 0
        }
        do {
            try handle.seek(toOffset: offset)
        } catch {
            return
        }
        let data = handle.readDataToEndOfFile()
        offset += UInt64(data.count)
        guard let text = String(data: data, encoding: .utf8), !text.isEmpty else { return }
        var events: [ActivityEvent] = []
        // Keep incomplete trailing line buffered by only splitting complete lines.
        let parts = text.split(separator: "\n", omittingEmptySubsequences: false)
        let complete: ArraySlice<Substring>
        if text.hasSuffix("\n") {
            // "a\nb\n".split -> ["a","b",""]; drop trailing empty.
            complete = parts.dropLast()
        } else {
            // Incomplete final chunk — rewind offset for the partial bytes.
            if let last = parts.last {
                let partial = String(last).data(using: .utf8)?.count ?? 0
                if partial > 0, offset >= UInt64(partial) {
                    offset -= UInt64(partial)
                }
            }
            complete = parts.dropLast()
        }
        for line in complete {
            if let event = JSONLParser.parseLine(String(line)) {
                events.append(event)
            }
        }
        if !events.isEmpty {
            onEvents?(events)
        }
    }
}
