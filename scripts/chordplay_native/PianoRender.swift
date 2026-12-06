import Foundation
import AVFoundation
import AudioToolbox

struct NoteEvent: Decodable {
    let start: Double
    let end: Double
    let pitch: UInt8
    let velocity: UInt8
    let channel: UInt8
}
struct RenderRequest: Decodable {
    let duration: Double
    let gain: Float
    let events: [NoteEvent]
}
struct Change {
    let frame: Int64
    let on: Bool
    let event: NoteEvent
}
func fail(_ message: String) -> Never {
    FileHandle.standardError.write(Data(("piano-render: " + message + "\n").utf8))
    exit(1)
}

do {
    guard CommandLine.arguments.count >= 3 else { fail("expected events.json output.wav [soundbank]") }
    let input = URL(fileURLWithPath: CommandLine.arguments[1])
    let output = URL(fileURLWithPath: CommandLine.arguments[2])
    let bankPath = CommandLine.arguments.count > 3 ? CommandLine.arguments[3] : "/System/Library/Components/CoreAudio.component/Contents/Resources/gs_instruments.dls"
    guard FileManager.default.fileExists(atPath: bankPath) else { fail("sound bank unavailable; supply --soundbank PATH") }
    let request = try JSONDecoder().decode(RenderRequest.self, from: Data(contentsOf: input))
    guard request.duration.isFinite, request.duration > 0, request.duration < 3600,
          request.gain.isFinite, request.gain >= 0, request.gain <= 1 else { fail("invalid duration or gain") }
    let engine = AVAudioEngine()
    let sampler = AVAudioUnitSampler()
    engine.attach(sampler)
    let format = AVAudioFormat(standardFormatWithSampleRate: 44100, channels: 2)!
    try sampler.loadSoundBankInstrument(at: URL(fileURLWithPath: bankPath), program: 0,
        bankMSB: UInt8(kAUSampler_DefaultMelodicBankMSB), bankLSB: 0)
    engine.connect(sampler, to: engine.mainMixerNode, format: format)
    engine.mainMixerNode.outputVolume = request.gain
    try engine.enableManualRenderingMode(.offline, format: format, maximumFrameCount: 1024)
    try engine.start()
    defer { engine.stop() }
    let settings: [String: Any] = [AVFormatIDKey: kAudioFormatLinearPCM,
        AVSampleRateKey: 44100.0, AVNumberOfChannelsKey: 2,
        AVLinearPCMBitDepthKey: 16, AVLinearPCMIsFloatKey: false,
        AVLinearPCMIsBigEndianKey: false, AVLinearPCMIsNonInterleaved: false]
    let file = try AVAudioFile(forWriting: output, settings: settings,
        commonFormat: .pcmFormatFloat32, interleaved: false)
    let buffer = AVAudioPCMBuffer(pcmFormat: engine.manualRenderingFormat, frameCapacity: 1024)!
    let total = Int64((request.duration * 44100).rounded())
    var changes: [Change] = []
    for n in request.events {
        guard n.start.isFinite, n.end.isFinite, n.start >= 0, n.end > n.start,
              n.pitch <= 127, n.velocity > 0, n.velocity <= 127, n.channel < 16 else { fail("invalid note event") }
        changes.append(Change(frame: Int64((n.start * 44100).rounded()), on: true, event: n))
        changes.append(Change(frame: Int64((n.end * 44100).rounded()), on: false, event: n))
    }
    changes.sort { a,b in
        if a.frame != b.frame { return a.frame < b.frame }
        if a.on != b.on { return !a.on }
        if a.event.channel != b.event.channel { return a.event.channel < b.event.channel }
        return a.event.pitch < b.event.pitch
    }
    var peak: Float = 0
    func render(until target: Int64) throws {
        var retries = 0
        while engine.manualRenderingSampleTime < min(target, total) {
            let frames = AVAudioFrameCount(min(1024, min(target, total) - engine.manualRenderingSampleTime))
            let status = try engine.renderOffline(frames, to: buffer)
            switch status {
            case .success:
                retries = 0
                if let samples = buffer.floatChannelData {
                    for channel in 0..<Int(buffer.format.channelCount) {
                        for frame in 0..<Int(buffer.frameLength) {
                            peak = max(peak, abs(samples[channel][frame]))
                        }
                    }
                }
                try file.write(from: buffer)
            case .cannotDoInCurrentContext:
                retries += 1
                if retries > 100 { fail("offline rendering stalled") }
            case .insufficientDataFromInputNode: fail("unexpected missing offline input")
            case .error: fail("offline render error")
            @unknown default: fail("unknown offline render status")
            }
        }
    }
    for change in changes where change.frame <= total {
        try render(until: change.frame)
        let n = change.event
        if change.on { sampler.startNote(n.pitch, withVelocity: n.velocity, onChannel: n.channel) }
        else { sampler.stopNote(n.pitch, onChannel: n.channel) }
    }
    try render(until: total)
    guard peak < 0.98 else { fail("preview reached clipping headroom; retry with lower --gain") }
    let summary: [String: Any] = ["frames": total, "sample_rate": 44100, "peak": peak,
        "soundbank": bankPath, "renderer": "AVAudioUnitSampler/offline", "program": 0]
    let data = try JSONSerialization.data(withJSONObject: summary, options: [.sortedKeys])
    print(String(data: data, encoding: .utf8)!)
} catch { fail(error.localizedDescription) }
