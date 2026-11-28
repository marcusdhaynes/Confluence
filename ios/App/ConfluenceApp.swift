import SwiftUI
import UniformTypeIdentifiers
import CryptoKit
import Security
import ImageIO
import UIKit

struct PublicCertificate: FileDocument {
    static var readableContentTypes: [UTType] { [.data] }
    var data: Data
    init(data: Data) { self.data = data }
    init(configuration: ReadConfiguration) throws { data = configuration.file.regularFileContents ?? Data() }
    func fileWrapper(configuration: WriteConfiguration) throws -> FileWrapper { FileWrapper(regularFileWithContents: data) }
}

enum DeviceIdentity {
    static func directory() throws -> URL {
        let folder = try FileManager.default.url(for: .applicationSupportDirectory, in: .userDomainMask, appropriateFor: nil, create: true).appendingPathComponent("ConfluenceIdentity", isDirectory: true)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true, attributes: [.protectionKey: FileProtectionType.complete])
        var url = folder; var values = URLResourceValues(); values.isExcludedFromBackup = true
        try url.setResourceValues(values)
        return url
    }
    static func load() throws -> (Data, Data) {
        let folder = try directory()
        let cert = folder.appendingPathComponent("viewer.der"), key = folder.appendingPathComponent("viewer.key")
        let fm = FileManager.default
        if !fm.fileExists(atPath: cert.path) && !fm.fileExists(atPath: key.path) {
            guard cf_ios_generate(cert.path, key.path) == 0 else { throw CocoaError(.fileWriteUnknown) }
        }
        for url in [cert,key] { try fm.setAttributes([.protectionKey: FileProtectionType.complete], ofItemAtPath: url.path) }
        let c = try Data(contentsOf: cert), k = try Data(contentsOf: key)
        guard c.count <= 65536, k.count <= 65536, !k.isEmpty, valid(c) else { throw CocoaError(.fileReadCorruptFile) }
        return (c,k)
    }
    static func valid(_ data: Data) -> Bool {
        guard !data.isEmpty, data.count <= 65536, let cert = SecCertificateCreateWithData(nil, data as CFData) else { return false }
        return SecCertificateCopyData(cert) as Data == data
    }
    static func fingerprint(_ data: Data) -> String { SHA256.hash(data: data).map { String(format:"%02x",$0) }.joined() }
    static func importPin(_ url: URL) throws -> Data {
        let scoped = url.startAccessingSecurityScopedResource()
        defer { if scoped { url.stopAccessingSecurityScopedResource() } }
        let handle = try FileHandle(forReadingFrom: url); defer { try? handle.close() }
        let data = try handle.read(upToCount: 65537) ?? Data()
        guard valid(data) else { throw CocoaError(.fileReadCorruptFile) }
        return data
    }
}
enum JPEG {
    static func decode(_ data: Data) -> UIImage? {
        guard data.count > 4, data.count <= 2048000, data.prefix(2) == Data([255,216]), data.suffix(2) == Data([255,217]),
              let source = CGImageSourceCreateWithData(data as CFData, [kCGImageSourceShouldCache:false] as CFDictionary),
              let props = CGImageSourceCopyPropertiesAtIndex(source,0,nil) as? [CFString:Any],
              let w = props[kCGImagePropertyPixelWidth] as? Int, let h = props[kCGImagePropertyPixelHeight] as? Int,
              w > 0, h > 0, w <= 3840, h <= 2160, w*h <= 8294400 else { return nil }
        guard let image = CGImageSourceCreateThumbnailAtIndex(source,0,[
            kCGImageSourceCreateThumbnailFromImageAlways:true,kCGImageSourceThumbnailMaxPixelSize:1920,kCGImageSourceShouldCacheImmediately:true
        ] as CFDictionary) else { return nil }
        return UIImage(cgImage:image)
    }
}
// One pending encoded image and one pending decoded image, no unbounded main-queue work.
final class Session: @unchecked Sendable {
    private let lock = NSLock()
    private var stopped = false, decoding = false, posted = false
    private var generation:UInt64=0
    private var encoded: Data?, decoded: VideoFrame?
    private let decoder = DispatchQueue(label:"confluence.decode",qos:.userInitiated)
    var publish: ((VideoFrame)->Void)?
    let input:TouchState
    let wantsControl:Bool,wantsGamepad:Bool
    var audio:MobileAudio?
    var onControl:((Bool)->Void)?
    init(control:Bool=false,gamepad:Bool=false){wantsControl=control||gamepad;wantsGamepad=gamepad;input=TouchState(gamepad:gamepad)}
    var report: ((String)->Void)?
    func stop() { input.release();audio?.close();lock.lock(); stopped=true;encoded=nil;decoded=nil;lock.unlock() }
    func isStopped() -> Bool { lock.lock(); defer { lock.unlock() }; return stopped || input.failed }
    func clear() { input.grant(false);audio?.reset();lock.lock(); generation &+= 1;encoded=nil;decoded=nil;lock.unlock() }
    func submit(_ data: Data) {
        lock.lock()
        guard !stopped else { lock.unlock();return }
        encoded=data
        guard !decoding else { lock.unlock();return }
        decoding=true;lock.unlock()
        decoder.async { [self] in
            while true {
                lock.lock()
                guard !stopped,let data=encoded else { decoding=false;lock.unlock();return }
                let epoch=generation;encoded=nil;lock.unlock()
                let frame:VideoFrame?
                if let image=JPEG.decode(data){frame=VideoFrame(image:image)}
                else if let (sample,size)=AVC.sample(data){frame=VideoFrame(sample:sample,size:size)}
                else{frame=nil}
                if let image=frame {
                    lock.lock();if stopped { decoding=false;lock.unlock();return }
                    guard epoch==generation else { lock.unlock();continue }
                    decoded=image;let schedule = !posted;posted=true;lock.unlock()
                    if schedule { DispatchQueue.main.async { [self] in deliver() } }
                }
            }
        }
    }
    private func deliver() {
        lock.lock();let image=stopped ? nil : decoded;decoded=nil;posted=false;lock.unlock()
        if let image { publish?(image) }
    }
}
private let statusCallback: @convention(c) (UnsafeMutableRawPointer?, UnsafePointer<UInt8>?, Int) -> Void = { context,p,n in
    guard let context,let p,n>=0,n<=4096 else { return }
    let session=Unmanaged<Session>.fromOpaque(context).takeUnretainedValue()
    let message=String(decoding:UnsafeBufferPointer(start:p,count:n),as:UTF8.self)
    if message=="Reconnecting" { session.clear() }
    DispatchQueue.main.async { session.report?(message) }
}
private let frameCallback: @convention(c) (UnsafeMutableRawPointer?, UnsafePointer<UInt8>?, Int) -> Void = { context,p,n in
    guard let context,let p,n>0,n<=2048000 else { return }
    Unmanaged<Session>.fromOpaque(context).takeUnretainedValue().submit(Data(bytes:p,count:n))
}
private let stopCallback: @convention(c) (UnsafeMutableRawPointer?) -> Int32 = { context in
    guard let context else { return 1 }
    return Unmanaged<Session>.fromOpaque(context).takeUnretainedValue().isStopped() ? 1 : 0
}
private let wantsControlCallback:@convention(c)(UnsafeMutableRawPointer?)->Int32 = { ctx in
    guard let ctx else{return 0};return Unmanaged<Session>.fromOpaque(ctx).takeUnretainedValue().wantsControl ? 1:0
}
private let controlCallback:@convention(c)(UnsafeMutableRawPointer?,Int32)->Void = { ctx,granted in
    guard let ctx else{return};let s=Unmanaged<Session>.fromOpaque(ctx).takeUnretainedValue()
    s.input.grant(granted != 0);DispatchQueue.main.async{s.onControl?(granted != 0)}
}
private let pollCallback:@convention(c)(UnsafeMutableRawPointer?,UnsafeMutablePointer<UInt8>?,Int)->Int32 = { ctx,out,n in
    guard let ctx,let out,n>=40,let b=Unmanaged<Session>.fromOpaque(ctx).takeUnretainedValue().input.poll() else{return 0}
    for i in 0..<40{out[i]=b[i]};return 40
}
private let wantsGamepadCallback:@convention(c)(UnsafeMutableRawPointer?)->Int32 = { ctx in
    guard let ctx else{return 0};return Unmanaged<Session>.fromOpaque(ctx).takeUnretainedValue().wantsGamepad ? 1:0
}
private let audioCallback:@convention(c)(UnsafeMutableRawPointer?,UnsafePointer<UInt8>?,Int)->Void = { ctx,p,n in
    guard let ctx,let p,n>8,n<=1000 else{return};Unmanaged<Session>.fromOpaque(ctx).takeUnretainedValue().audio?.push(Data(bytes:p,count:n))
}
enum Native {
    static func run(address:String,token:String,pin:Data,cert:Data,key:Data,session:Session) -> Int32 {
        let retained=Unmanaged.passRetained(session);defer { retained.release() }
        var cb=CFCallbacks(context:retained.toOpaque(),status:statusCallback,frame:frameCallback,stopped:stopCallback,wants_control:wantsControlCallback,control:controlCallback,poll_input:pollCallback,wants_gamepad:wantsGamepadCallback,audio:audioCallback)
        return pin.withUnsafeBytes { h in cert.withUnsafeBytes { c in key.withUnsafeBytes { k in
            cf_ios_view(address,token,h.bindMemory(to:UInt8.self).baseAddress,h.count,c.bindMemory(to:UInt8.self).baseAddress,c.count,k.bindMemory(to:UInt8.self).baseAddress,k.count,&cb)
        }}}
    }
}
@MainActor final class ViewerModel: ObservableObject {
    @Published var status="Choose a trusted host certificate"
    @Published var frame:VideoFrame?
    @Published var controlGranted=false
    @Published var armed=false
    @Published var connected=false
    private var session:Session?
    private var physical:PhysicalInput?
    func start(address:String,token:String,pin:Data,mutual:Bool,control:Bool=false,gamepad:Bool=false,audio:Bool=false) {
        guard session==nil else { return }
        let identity:(Data,Data)
        do { identity = mutual ? try DeviceIdentity.load() : (Data(),Data()) }
        catch { status="Device identity unavailable";return }
        let s=Session(control:control,gamepad:gamepad);session=s;connected=true;frame=nil;controlGranted=false;armed=false
        if audio{s.audio=MobileAudio(fresh:{[weak s] in s?.input.fresh() ?? false},failure:{[weak self,weak s] in DispatchQueue.main.async{guard let self,let s,self.session===s else{return};self.status="Audio unavailable; video continues"}});s.audio?.start()}
        if control||gamepad{physical=PhysicalInput(state:s.input,pad:gamepad);physical?.start()}
        s.publish={ [weak self,weak s] frame in guard let self,let s,self.session===s,!s.isStopped() else { return }; self.frame=frame;self.armed=s.input.isArmed;if frame.image != nil{s.input.presented()} }
        s.report={ [weak self,weak s] message in guard let self,let s,self.session===s else { return };self.status=message;if message=="Reconnecting" { self.frame=nil;self.armed=false;self.controlGranted=false } }
        s.onControl={ [weak self,weak s] granted in guard let self,let s,self.session===s else{return};self.controlGranted=granted;self.armed=false }
        DispatchQueue.global(qos:.userInitiated).async { [weak self] in
            _=Native.run(address:address,token:token,pin:pin,cert:identity.0,key:identity.1,session:s)
            s.stop()
            DispatchQueue.main.async { guard let self,self.session===s else { return };self.physical?.stop();self.physical=nil;self.session=nil;self.connected=false;self.frame=nil;self.controlGranted=false;self.armed=false }
        }
    }
    func stop() { physical?.stop();physical=nil;session?.stop();frame=nil;armed=false;if connected {status="Disconnecting…"} }
    func presented(){session?.input.presented()}
    func arm(){if session?.input.isArmed == true{release()}else{armed=session?.input.arm() ?? false}}
    func release(){session?.input.release();armed=false}
    func move(_ point:CGPoint,view:CGSize){guard armed,let frame else{return};session?.input.move(TouchState.map(point,view:view,video:frame.size))}
    func up(){session?.input.up()}
}
struct Viewer: View {
    @Environment(\.scenePhase) private var phase
    @StateObject private var model=ViewerModel()
    @State private var address=""
    @State private var token=""
    @State private var pin:Data?
    @State private var mutual=true
    @State private var importing=false
    @State private var exporting=false
    @State private var confirm=false
    @State private var fullscreen=false
    @State private var requestControl=false
    @State private var requestGamepad=false
    @State private var receiveAudio=false
    @State private var certificate=PublicCertificate(data:Data())
    var body: some View {
        VStack(spacing:12) {
            if !fullscreen { Text("Confluence").font(.largeTitle.bold());Text(model.status).font(.subheadline) }
            if !model.connected {
                ScrollView { VStack(alignment:.leading,spacing:12) {
                    TextField("Host IPv4:port",text:$address).keyboardType(.numbersAndPunctuation).textInputAutocapitalization(.never).autocorrectionDisabled().textFieldStyle(.roundedBorder)
                    SecureField("64-character pairing token",text:$token).textContentType(.oneTimeCode).textFieldStyle(.roundedBorder)
                    Button("Choose trusted host DER certificate") { importing=true }
                    if let pin { Text(DeviceIdentity.fingerprint(pin)).font(.caption.monospaced()).textSelection(.enabled) }
                    Toggle("Use approved device identity",isOn:$mutual)
                    Toggle("Request touch / keyboard control (Windows host)",isOn:$requestControl)
                    Toggle("Request physical controller (host virtual driver)",isOn:$requestGamepad)
                    Toggle("Receive host audio",isOn:$receiveAudio)
                    Button("Create / export my public certificate") {
                        do { certificate=PublicCertificate(data:try DeviceIdentity.load().0);exporting=true }
                        catch { model.status="Identity creation failed" }
                    }
                    Text("Host: independent H.264 or MJPEG, recovery enabled, no timestamped A/V. Approve this device’s certificate when mutual authentication is enabled.").font(.caption)
                    Button("Connect") { confirm=true }.buttonStyle(.borderedProminent)
                        .disabled(pin==nil || address.isEmpty || token.count != 64)
                }.padding() }
            } else {
                GeometryReader { geometry in
                    ZStack { Color.black
                        AVCDisplay(frame:model.frame,presented:model.presented).allowsHitTesting(false)
                        if let image=model.frame?.image { Image(uiImage:image).resizable().scaledToFit().allowsHitTesting(false) }
                        if model.frame==nil { ProgressView().tint(.white) }
                    }.contentShape(Rectangle()).gesture(DragGesture(minimumDistance:0).onChanged{value in model.move(value.location,view:geometry.size)}.onEnded{_ in model.up()})
                    .onChange(of:geometry.size){_ in model.release()}
                    .onChange(of:model.frame?.size){_ in model.release()}
                }.frame(maxWidth:.infinity,maxHeight:.infinity)
                HStack { Button(fullscreen ? "Exit fullscreen":"Fullscreen") { model.release();fullscreen.toggle() };Spacer()
                    Button(model.armed ? "Release touch":"Arm touch"){model.arm()}.disabled(!model.controlGranted)
                    Button("Disconnect",role:.destructive) { model.stop();fullscreen=false }
                }.padding(.horizontal)
            }
        }.padding(fullscreen ? 0:12).background(Color(UIColor.systemBackground))
        .statusBarHidden(fullscreen)
        .fileImporter(isPresented:$importing,allowedContentTypes:[.data]) { result in
            do { pin=try DeviceIdentity.importPin(result.get());model.status="Verify host fingerprint before connecting" }
            catch { pin=nil;model.status="Invalid DER certificate" }
        }
        .fileExporter(isPresented:$exporting,document:certificate,contentType:.data,defaultFilename:"confluence-ios-public.der") { _ in }
        .alert("Verify host identity",isPresented:$confirm) {
            Button("Cancel",role:.cancel) {}
            Button("Connect") { if let pin { let secret=token;token="";model.start(address:address,token:secret,pin:pin,mutual:mutual,control:requestControl,gamepad:requestGamepad,audio:receiveAudio) } }
        } message: { Text("Independently confirm the host SHA-256 fingerprint:\n\n"+(pin.map(DeviceIdentity.fingerprint) ?? "")) }
        .onChange(of:phase) { state in if state != .active { model.stop();token="";fullscreen=false } }
        .onChange(of:model.connected) { active in if !active { fullscreen=false } }
    }
}
@main struct ConfluenceApp: App { var body: some Scene { WindowGroup { Viewer() } } }
