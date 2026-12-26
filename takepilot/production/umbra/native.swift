// Run from the repository root with the system Swift interpreter on macOS.
// No player, display surface or audio device is created.
import AVFoundation
import CryptoKit
import Foundation

let root = URL(fileURLWithPath: FileManager.default.currentDirectoryPath)
    .appendingPathComponent("output/umbra")
let source = root.appendingPathComponent("UMBRA.mp4")
let target = root.appendingPathComponent("reports/native.json")
let cuts = [288, 96, 384, 192]

struct CheckError: Error, CustomStringConvertible {
    let description: String
    init(_ message: String) { description = message }
}

func check(_ value: Bool, _ message: String) throws {
    if !value { throw CheckError(message) }
}

func hex(_ digest: SHA256.Digest) -> String {
    digest.map { String(format: "%02x", $0) }.joined()
}

// Hash the visible luminance plane only. The decoder can vary row padding.
func luma(_ image: CVPixelBuffer) throws -> String {
    try check(CVPixelBufferLockBaseAddress(image, .readOnly) == kCVReturnSuccess, "Pixel access")
    defer { CVPixelBufferUnlockBaseAddress(image, .readOnly) }
    guard let base = CVPixelBufferGetBaseAddressOfPlane(image, 0) else { throw CheckError("No luma plane") }
    let stride = CVPixelBufferGetBytesPerRowOfPlane(image, 0)
    var hash = SHA256()
    for y in 0..<CVPixelBufferGetHeightOfPlane(image, 0) {
        hash.update(bufferPointer: UnsafeRawBufferPointer(start: base.advanced(by: y * stride),
            count: CVPixelBufferGetWidthOfPlane(image, 0)))
    }
    return hex(hash.finalize())
}

func decode(_ asset: AVAsset, _ track: AVAssetTrack, _ settings: [String: Any],
            range: CMTimeRange? = nil, receive: (CMSampleBuffer) throws -> Void) throws {
    let reader = try AVAssetReader(asset: asset)
    if let range = range { reader.timeRange = range }
    let output = AVAssetReaderTrackOutput(track: track, outputSettings: settings)
    output.alwaysCopiesSampleData = false
    try check(reader.canAdd(output), "Unsupported native decoding settings")
    reader.add(output)
    guard reader.startReading() else { throw reader.error ?? CheckError("Reader failed to start") }
    while let sample = output.copyNextSampleBuffer() {
        try receive(sample)
    }
    guard reader.status == .completed else { throw reader.error ?? CheckError("Decode incomplete") }
}

func inspect() async throws -> [String: Any] {
    let asset = AVURLAsset(url: source, options: [AVURLAssetPreferPreciseDurationAndTimingKey: true])
    let duration = try await asset.load(.duration).seconds
    let video = try await asset.loadTracks(withMediaType: .video)
    let audio = try await asset.loadTracks(withMediaType: .audio)
    try check(video.count == 1 && audio.count == 1, "Expected a single video and audio pair")
    try check(abs(duration - 20) < 0.001, "Expected 20 seconds, got \(duration)")
    let settings = [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange]
    var count = 0
    var frames = [Int: String]()
    try decode(asset, video[0], settings) { sample in
        guard let image = sample.imageBuffer else { throw CheckError("Missing decoded image") }
        try check(CVPixelBufferGetWidth(image) == 1920 && CVPixelBufferGetHeight(image) == 1080, "Dimensions")
        try check(abs(sample.presentationTimeStamp.seconds - Double(count) / 24) < 0.0001,
                  "Unexpected frame timestamp at \(count)")
        if cuts.contains(count) { frames[count] = try luma(image) }
        count += 1
    }
    try check(count == 480, "Decoded \(count) frames")

    var positions = [[String: Any]]()
    for index in cuts {
        let start = CMTime(value: Int64(index), timescale: 24)
        let range = CMTimeRange(start: start, duration: CMTime(value: 1, timescale: 24))
        var found = 0
        try decode(asset, video[0], settings, range: range) { sample in
            guard let image = sample.imageBuffer else { throw CheckError("No image at cut") }
            try check(CMTimeCompare(sample.presentationTimeStamp, start) == 0, "Wrong seek timestamp")
            let hash = try luma(image)
            try check(hash == frames[index], "Seek disagrees with sequential decode at \(index)")
            positions.append(["frame": index, "seconds": start.seconds, "luma_sha256": hash,
                              "matches_sequential": true])
            found += 1
        }
        try check(found == 1, "Seek returned \(found) frames at \(index)")
    }

    let pcm: [String: Any] = [AVFormatIDKey: kAudioFormatLinearPCM, AVLinearPCMBitDepthKey: 16,
                             AVLinearPCMIsFloatKey: false, AVLinearPCMIsNonInterleaved: false]
    var decoded = 0, available = 0
    try decode(asset, audio[0], pcm) { sample in
        guard let format = sample.formatDescription,
              let audio = CMAudioFormatDescriptionGetStreamBasicDescription(format)?.pointee else {
            throw CheckError("Missing PCM data")
        }
        try check(audio.mSampleRate == 48000 && audio.mChannelsPerFrame == 2, "PCM format")
        try check(sample.totalSampleSize >= sample.numSamples * 4, "Short PCM buffer")
        decoded += sample.numSamples
        let start = Int((sample.presentationTimeStamp.seconds * 48000).rounded())
        let lo = max(0, start), hi = min(960000, start + sample.numSamples)
        if hi > lo {
            try check(lo == available, "Audio gap or overlap at \(available), next \(lo)")
            available = hi
        }
    }
    try check(available == 960000, "Expected 960000 playable samples per channel, got \(available)")
    let sha = hex(SHA256.hash(data: try Data(contentsOf: source, options: .mappedIfSafe)))
    return ["sha256": sha, "seconds": duration, "video_tracks": video.count, "audio_tracks": audio.count,
            "dimensions": [1920, 1080], "fps": 24, "decoded_frames": count, "seeks": positions,
            "sample_rate_hz": 48000, "channels": 2, "decoded_samples_per_channel": decoded,
            "playable_samples_per_channel": available, "playable_stereo_samples": available * 2]
}

var report: [String: Any] = ["file": source.lastPathComponent, "decoder": "AVFoundation AVAssetReader",
                            "system": ProcessInfo.processInfo.operatingSystemVersionString]
do {
    report.merge(try await inspect()) { _, new in new }
    report["passed"] = true
} catch {
    report["passed"] = false
    report["error"] = String(describing: error)
}
let result = try JSONSerialization.data(withJSONObject: report, options: [.prettyPrinted, .sortedKeys])
try result.write(to: target, options: .atomic)
print(String(decoding: result, as: UTF8.self))
if report["passed"] as? Bool != true { exit(1) }
