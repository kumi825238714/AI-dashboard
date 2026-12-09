// Local inference only. No player, microphone, export session, network or media output.
import Foundation
import AVFoundation
import SoundAnalysis
import Accelerate

// Normalized autocorrelation on one 50 ms block. Reject weak periodicity.
// Only speech-dominant blocks are included in the final report.
func periodicity(_ block: [Float], _ level: Double) -> Double? {
    guard level > -60, block.count == 800 else { return nil }
    let mean = vDSP.mean(block)
    let centered = vDSP.add(-mean, block)
    return centered.withUnsafeBufferPointer { buffer -> Double? in
        guard let p = buffer.baseAddress else { return nil }
        var scores = [Float](repeating: 0, count: 231)
        var best: Float = 0
        for lag in 34...230 {
            var product: Float = 0, a: Float = 0, b: Float = 0
            let count = vDSP_Length(buffer.count - lag)
            vDSP_dotpr(p, 1, p + lag, 1, &product, count)
            vDSP_svesq(p, 1, &a, count)
            vDSP_svesq(p + lag, 1, &b, count)
            scores[lag] = product / max(1e-12, (a * b).squareRoot())
            best = max(best, scores[lag])
        }
        for lag in 35...229 where scores[lag] >= max(0.70, 0.9 * best)
             && scores[lag] > scores[lag-1] && scores[lag] >= scores[lag+1] {
            return 16000 / Double(lag)
        }
        return nil
    }
}

final class Results: NSObject, SNResultsObserving {
    var rows = [[String: Any]]()
    var failed = false
    var finished = false
    let markers: Set<String> = ["speech", "whispering", "shout", "yell", "laughter", "chatter",
        "music", "singing", "choir_singing", "guitar", "piano", "flute", "percussion", "drum", "saxophone", "silence"]
    func request(_ request: SNRequest, didProduce result: SNResult) {
        guard let r = result as? SNClassificationResult else { failed = true; return }
        var scores = [String: Double]()
        for item in r.classifications where markers.contains(item.identifier) {
            scores[item.identifier] = item.confidence
        }
        rows.append(["start": r.timeRange.start.seconds, "end": r.timeRange.end.seconds, "scores": scores])
    }
    func requestDidComplete(_ request: SNRequest) { finished = true }
    func request(_ request: SNRequest, didFailWithError error: Error) { failed = true }
}

enum Failure: Error { case source, duration, continuity, model }

func inspect(_ url: URL, expected: Double, tolerance: Double) throws {
    let asset = AVURLAsset(url: url, options: [
        AVURLAssetReferenceRestrictionsKey: AVAssetReferenceRestrictions.forbidAll.rawValue,
        AVURLAssetPreferPreciseDurationAndTimingKey: true
    ])
    let tracks = asset.tracks(withMediaType: .audio)
    guard tracks.count == 1, !asset.hasProtectedContent, let track = tracks.first else { throw Failure.source }
    let span = asset.duration.seconds
    guard span.isFinite, abs(span - expected) <= tolerance, span >= 1, span <= 1801 else { throw Failure.duration }
    let reader = try AVAssetReader(asset: asset)
    let output = AVAssetReaderTrackOutput(track: track, outputSettings: [
        AVFormatIDKey: kAudioFormatLinearPCM, AVLinearPCMIsFloatKey: true, AVLinearPCMBitDepthKey: 32,
        AVLinearPCMIsNonInterleaved: true, AVLinearPCMIsBigEndianKey: false, AVNumberOfChannelsKey: 1,
        AVSampleRateKey: 16000
    ])
    guard reader.canAdd(output) else { throw Failure.source }
    reader.add(output)
    guard reader.startReading() else { throw Failure.source }
    let model = try SNClassifySoundRequest(classifierIdentifier: .version1)
    model.windowDuration = CMTime(seconds: 0.975, preferredTimescale: 48000)
    model.overlapFactor = 0.75
    let observer = Results()
    let format = AVAudioFormat(standardFormatWithSampleRate: 16000, channels: 1)!
    let analyzer = SNAudioStreamAnalyzer(format: format)
    try analyzer.add(model, withObserver: observer)
    var position: Int64 = 0
    let size = Int((model.windowDuration.seconds * 16000).rounded())
    var tail = [Float]()
    var energy = [Double]()
    var periodic = [Double?]()
    var block = [Float]()
    block.reserveCapacity(800)
    var sum = 0.0, n = 0
    while let sample = output.copyNextSampleBuffer() {
        try autoreleasepool {
            let count = CMSampleBufferGetNumSamples(sample)
            let pts = CMSampleBufferGetPresentationTimeStamp(sample).seconds
            guard count > 0, count <= 160000, pts.isFinite, abs(pts - Double(position)/16000) < 0.08,
                  Double(position + Int64(count))/16000 <= span + 0.1,
                  let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: AVAudioFrameCount(count))
                  else { throw Failure.continuity }
            buffer.frameLength = AVAudioFrameCount(count)
            guard CMSampleBufferCopyPCMDataIntoAudioBufferList(sample, at: 0, frameCount: Int32(count),
                into: buffer.mutableAudioBufferList) == noErr else { throw Failure.source }
            guard let channel = buffer.floatChannelData?[0] else { throw Failure.source }
            let samples = UnsafeBufferPointer(start: channel, count: count)
            // Keep only the last model window in RAM for the end-aligned check.
            tail.append(contentsOf: samples.suffix(size))
            if tail.count > size { tail.removeFirst(tail.count - size) }
            for value in samples {
                block.append(value)
                sum += Double(value * value)
                n += 1
                if n == 800 {
                    let level = max(-120, 10 * log10(max(1e-12, sum / 800)))
                    energy.append(level)
                    periodic.append(periodicity(block, level))
                    block.removeAll(keepingCapacity: true)
                    sum = 0
                    n = 0
                }
            }
            analyzer.analyze(buffer, atAudioFramePosition: position)
            position += Int64(count)
        }
    }
    let decoded = Double(position)/16000
    guard reader.status == .completed, abs(decoded - span) <= 0.1 else { throw Failure.continuity }
    analyzer.completeAnalysis()
    guard observer.finished, !observer.failed, !observer.rows.isEmpty else { throw Failure.model }
    guard let end = observer.rows.last?["end"] as? Double else { throw Failure.model }
    if end < decoded - 0.001 {
        guard tail.count == size, let final = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: AVAudioFrameCount(size)),
              let channel = final.floatChannelData?[0] else { throw Failure.continuity }
        final.frameLength = AVAudioFrameCount(size)
        tail.withUnsafeBufferPointer { channel.update(from: $0.baseAddress!, count: size) }
        let last = Results()
        let check = SNAudioStreamAnalyzer(format: format)
        let request = try SNClassifySoundRequest(classifierIdentifier: .version1)
        request.windowDuration = model.windowDuration
        try check.add(request, withObserver: last)
        check.analyze(final, atAudioFramePosition: 0)
        check.completeAnalysis()
        guard last.finished, !last.failed, var row = last.rows.first,
              let extent = row["end"] as? Double, abs(extent - model.windowDuration.seconds) < 0.001
              else { throw Failure.model }
        row["start"] = decoded - model.windowDuration.seconds
        row["end"] = decoded
        observer.rows.append(row)
    }
    // Only signal-level statistics and model probabilities leave this process.
    let result: [String: Any] = ["duration": decoded, "windows": observer.rows, "levels": energy, "periodic": periodic]
    FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: result))
}
do {
    let args = CommandLine.arguments
    guard args.count == 4, let duration = Double(args[2]), let tolerance = Double(args[3]) else { exit(2) }
    try inspect(URL(fileURLWithPath: args[1]), expected: duration, tolerance: tolerance)
} catch Failure.source { exit(20) }
  catch Failure.duration { exit(21) }
  catch Failure.continuity { exit(22) }
  catch { exit(23) }
