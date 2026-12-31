// The part for the Mac: films the screen and its sound with Apple's own recorder, listens for the key, and keeps the icon in
// the menu bar. app.py starts it, tells it what to do in lines of text, and hears back in lines of text. It ends when the app does.
import AppKit
import AVFoundation
import Carbon.HIToolbox
import ScreenCaptureKit
import VideoToolbox

let out = DispatchQueue(label: "out")
func say(_ text: String) { out.async { FileHandle.standardOutput.write((text.replacingOccurrences(of: "\n", with: " ") + "\n").data(using: .utf8)!) } }

/// Writes what it's given in pieces of a second, each a file of its own. The first one, "-start", belongs in front of any of the others.
final class Pieces: NSObject, AVAssetWriterDelegate {
    let writer: AVAssetWriter, folder: URL, name: String
    var inputs: [AVAssetWriterInput] = [], count = 0, begun = false

    init(folder: URL, name: String, inputs: [AVAssetWriterInput]) {
        self.folder = folder; self.name = name; self.inputs = inputs
        writer = AVAssetWriter(contentType: .mpeg4Movie)
        super.init()
        writer.outputFileTypeProfile = .mpeg4AppleHLS
        writer.preferredOutputSegmentInterval = CMTime(seconds: 1, preferredTimescale: 600)
        writer.delegate = self
        for input in inputs { input.expectsMediaDataInRealTime = true; writer.add(input) }
    }

    func begin(_ at: CMTime) -> Bool {
        if begun { return true }
        writer.initialSegmentStartTime = at
        guard writer.startWriting() else { say("failed \(writer.error?.localizedDescription ?? "it couldn't write")"); return false }
        writer.startSession(atSourceTime: at)
        begun = true
        return true
    }

    func add(_ buffer: CMSampleBuffer, to input: AVAssetWriterInput) {
        if writer.status == .writing && input.isReadyForMoreMediaData { input.append(buffer) }
        else if writer.status == .failed { say("failed \(writer.error?.localizedDescription ?? "it stopped writing")") }
    }

    func assetWriter(_ writer: AVAssetWriter, didOutputSegmentData data: Data, segmentType: AVAssetSegmentType, segmentReport: AVAssetSegmentReport?) {
        let first = segmentType == .initialization
        let file = first ? "\(name)-start.mp4" : String(format: "%@-%06d.m4s", name, count)
        do { try data.write(to: folder.appendingPathComponent(file)) } catch { say("failed \(error.localizedDescription)"); return }
        if first { say("begin \(name) \(file)"); return }
        count += 1
        let tracks = segmentReport?.trackReports ?? []
        guard let track = tracks.first(where: { $0.mediaType == .video }) ?? tracks.first else { return }
        // from the clock of the recording to the one on the wall
        let off = Date().timeIntervalSince1970 - CMClockGetTime(CMClockGetHostTimeClock()).seconds
        let start = track.earliestPresentationTimeStamp.seconds + off
        say(String(format: "piece %@ %@ %.6f %.6f", name, file, start, start + track.duration.seconds))
    }
}

final class Filmer: NSObject, SCStreamOutput, SCStreamDelegate {
    var stream: SCStream?, main: Pieces?, mic: Pieces?, picture: AVAssetWriterInput?, sound: AVAssetWriterInput?, voice: AVAssetWriterInput?
    let queue = DispatchQueue(label: "film", qos: .userInteractive)
    var last: CMSampleBuffer?, lastAt = CMTime.zero, repeater: DispatchSourceTimer?, turn = 0

    func start(folder: URL, fps: Int, screen: Int, microphone: Bool, run: Int, steps: Int) async {
        do {
            let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
            guard !content.displays.isEmpty else { say("failed There's no screen to record."); return }
            let display = content.displays.first { Int($0.displayID) == screen } ?? content.displays[0]
            let filter = SCContentFilter(display: display, excludingWindows: [])
            let mode = CGDisplayCopyDisplayMode(display.displayID)
            let w = (mode?.pixelWidth ?? display.width) / 2 * 2, h = (mode?.pixelHeight ?? display.height) / 2 * 2
            let want = SCStreamConfiguration()
            want.width = w; want.height = h; want.minimumFrameInterval = CMTime(value: 1, timescale: CMTimeScale(fps))
            want.pixelFormat = kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange; want.queueDepth = 6; want.showsCursor = true
            want.colorSpaceName = CGColorSpace.sRGB; want.colorMatrix = CGDisplayStream.yCbCrMatrix_ITU_R_709_2
            want.capturesAudio = true; want.sampleRate = 48000; want.channelCount = 2; want.excludesCurrentProcessAudio = true
            let video = AVAssetWriterInput(mediaType: .video, outputSettings: [AVVideoCodecKey: AVVideoCodecType.h264, AVVideoWidthKey: w, AVVideoHeightKey: h,
                AVVideoColorPropertiesKey: [AVVideoColorPrimariesKey: AVVideoColorPrimaries_ITU_R_709_2, AVVideoTransferFunctionKey: AVVideoTransferFunction_ITU_R_709_2, AVVideoYCbCrMatrixKey: AVVideoYCbCrMatrix_ITU_R_709_2],
                AVVideoCompressionPropertiesKey: [AVVideoAverageBitRateKey: min(120_000_000, (w * h * fps / 5) >> steps), AVVideoExpectedSourceFrameRateKey: fps,
                                                  AVVideoMaxKeyFrameIntervalDurationKey: 1, AVVideoAllowFrameReorderingKey: false, AVVideoProfileLevelKey: AVVideoProfileLevelH264HighAutoLevel]])
            let aac: [String: Any] = [AVFormatIDKey: kAudioFormatMPEG4AAC, AVSampleRateKey: 48000, AVNumberOfChannelsKey: 2, AVEncoderBitRateKey: 256_000]
            let heard = AVAssetWriterInput(mediaType: .audio, outputSettings: aac)
            main = Pieces(folder: folder, name: "\(run)s", inputs: [video, heard]); picture = video; sound = heard
            let made = SCStream(filter: filter, configuration: want, delegate: self)
            try made.addStreamOutput(self, type: .screen, sampleHandlerQueue: queue)
            try made.addStreamOutput(self, type: .audio, sampleHandlerQueue: queue)
            if microphone {
                if #available(macOS 15.0, *) {
                    if await AVCaptureDevice.requestAccess(for: .audio) {
                        want.captureMicrophone = true
                        let own = AVAssetWriterInput(mediaType: .audio, outputSettings: [AVFormatIDKey: kAudioFormatMPEG4AAC, AVSampleRateKey: 48000, AVNumberOfChannelsKey: 1, AVEncoderBitRateKey: 96_000])
                        mic = Pieces(folder: folder, name: "\(run)m", inputs: [own]); voice = own
                        try await made.updateConfiguration(want)
                        try made.addStreamOutput(self, type: .microphone, sampleHandlerQueue: queue)
                    } else { say("note Allow it under System Settings > Privacy & Security > Microphone to record your voice.") }
                } else { say("note Recording the microphone needs macOS 15 or newer.") }
            }
            try await made.startCapture()
            stream = made
            // A screen where nothing moves sends nothing. Its last picture is written again then, so that the video goes on.
            let timer = DispatchSource.makeTimerSource(queue: queue)
            timer.schedule(deadline: .now() + 0.25, repeating: 0.1)
            timer.setEventHandler { [weak self] in
                guard let self, let last = self.last, let main = self.main, let picture = self.picture else { return }
                let now = CMClockGetTime(CMClockGetHostTimeClock())
                guard (now - self.lastAt).seconds > 0.2 else { return }
                var timing = CMSampleTimingInfo(duration: .invalid, presentationTimeStamp: now, decodeTimeStamp: .invalid), again: CMSampleBuffer?
                CMSampleBufferCreateCopyWithNewTiming(allocator: nil, sampleBuffer: last, sampleTimingEntryCount: 1, sampleTimingArray: &timing, sampleBufferOut: &again)
                if let again { main.add(again, to: picture); self.lastAt = now }
            }
            timer.resume(); repeater = timer
            say("filming \(w) \(h)")
        } catch {
            let code = (error as NSError).code
            say(code == -3801 || !CGPreflightScreenCaptureAccess() ? "forbidden" : "failed \(error.localizedDescription)")
        }
    }

    func stop() async {
        repeater?.cancel(); repeater = nil
        if let stream { self.stream = nil; try? await stream.stopCapture() }
        queue.sync { last = nil; main = nil; mic = nil }
    }

    func stream(_ stream: SCStream, didStopWithError error: Error) { self.stream = nil; say("stopped \(error.localizedDescription)") }

    func stream(_ stream: SCStream, didOutputSampleBuffer buffer: CMSampleBuffer, of type: SCStreamOutputType) {
        guard buffer.isValid else { return }
        let at = buffer.presentationTimeStamp
        if type == .screen {
            guard let main, let picture, let about = (CMSampleBufferGetSampleAttachmentsArray(buffer, createIfNecessary: false) as? [[SCStreamFrameInfo: Any]])?.first,
                  let status = about[.status] as? Int, status == SCFrameStatus.complete.rawValue, buffer.imageBuffer != nil else { return }
            guard main.begin(at), at > lastAt else { return }
            main.add(buffer, to: picture); last = buffer; lastAt = at
        } else if type == .audio {
            if let main, let sound, main.begun { main.add(buffer, to: sound) }
        } else if let mic, let voice, mic.begin(at) { mic.add(buffer, to: voice) }
    }
}

/// The key that works everywhere, and the icon in the menu bar.
final class Desk: NSObject, NSApplicationDelegate {
    var hot: EventHotKeyRef?, item: NSStatusItem?

    func applicationDidFinishLaunching(_: Notification) {
        var kind = EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
        InstallEventHandler(GetApplicationEventTarget(), { _, _, _ in say("pressed"); return noErr }, 1, &kind, nil, nil)
        say("ready")
    }

    func key(_ code: UInt32?, _ held: UInt32) {
        if let hot { UnregisterEventHotKey(hot); self.hot = nil }
        guard let code else { return }
        let failed = RegisterEventHotKey(code, held, EventHotKeyID(signature: 0x434C4950, id: 1), GetApplicationEventTarget(), 0, &hot)
        if failed != noErr { say("taken") }
    }

    func icon(_ path: String) {
        let made = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
        let image = NSImage(contentsOfFile: path) ?? NSImage()
        image.size = NSSize(width: 20, height: 20)
        made.button?.image = image
        let menu = NSMenu()
        for (title, word) in [("Open", "open"), ("Save a clip", "save"), ("Quit", "quit")] {
            let entry = NSMenuItem(title: title, action: #selector(picked(_:)), keyEquivalent: ""); entry.representedObject = word; entry.target = self; menu.addItem(entry)
        }
        made.menu = menu
        item = made
    }
    @objc func picked(_ from: NSMenuItem) { say("menu \(from.representedObject as? String ?? "")") }
}

let filmer = Filmer(), desk = Desk(), app = NSApplication.shared
app.setActivationPolicy(.accessory)
app.delegate = desk

func obey(_ line: String) {
    let words = line.split(separator: "\t").map(String.init)
    switch words.first {
    case "start": Task { await filmer.start(folder: URL(fileURLWithPath: words[1]), fps: Int(words[2]) ?? 60, screen: Int(words[3]) ?? 0, microphone: words[4] == "1", run: Int(words[5]) ?? 1, steps: words.count > 6 ? Int(words[6]) ?? 0 : 0) }
    case "stop": Task { await filmer.stop(); say("ended") }
    case "ask": CGRequestScreenCaptureAccess()
    case "key": DispatchQueue.main.async { desk.key(UInt32(words[1]), UInt32(words[2]) ?? 0) }
    case "nokey": DispatchQueue.main.async { desk.key(nil, 0) }
    case "icon": DispatchQueue.main.async { desk.icon(words[1]) }
    default: break
    }
}
Thread.detachNewThread {
    while let line = readLine() { obey(line) }
    exit(0)                    // the app is gone
}
app.run()
