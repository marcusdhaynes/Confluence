import Foundation
import SwiftUI
import ReplayKit
import CoreImage
import CoreMedia
import CoreVideo
import UIKit

enum ScreenJPEG {
    static func encode(_ pixel:CVPixelBuffer,context:CIContext)->Data?{
        let w=CVPixelBufferGetWidth(pixel),h=CVPixelBufferGetHeight(pixel)
        guard w>0,h>0,w<=8192,h<=8192,Int64(w)*Int64(h)<=33554432 else{return nil}
        let scale=min(1.0,960.0/Double(max(w,h)))
        let image=CIImage(cvPixelBuffer:pixel).transformed(by:CGAffineTransform(scaleX:scale,y:scale))
        guard let cg=context.createCGImage(image,from:image.extent.integral),
              let data=UIImage(cgImage:cg).jpegData(compressionQuality:0.65),data.count<=2048000 else{return nil}
        return data
    }
}
// Single pending encoded frame. Capture callbacks do not queue raw pixel buffers.
final class HostPipe:@unchecked Sendable {
    private let lock=NSLock()
    private var stopped=false,enabled=false,encoding=false,epoch:UInt64=0,last:TimeInterval=0
    private var latest:Data?
    private let context=CIContext(options:[.cacheIntermediates:false])
    var onReady:((String,String)->Void)?
    var onStatus:((String)->Void)?
    func isStopped()->Bool{lock.lock();defer{lock.unlock()};return stopped}
    func stop(){lock.lock();stopped=true;enabled=false;latest=nil;epoch &+= 1;lock.unlock()}
    func gate(_ value:Bool){lock.lock();enabled=value && !stopped;latest=nil;epoch &+= 1;lock.unlock()}
    func capture(_ pixel:CVPixelBuffer){
        let now=ProcessInfo.processInfo.systemUptime
        lock.lock()
        guard enabled,!stopped,!encoding,now-last>=1.0/15 else{lock.unlock();return}
        encoding=true;last=now;let generation=epoch;lock.unlock()
        let data=ScreenJPEG.encode(pixel,context:context)
        lock.lock();if !stopped && enabled && generation==epoch{latest=data};encoding=false;lock.unlock()
    }
    func poll()->Data?{lock.lock();defer{lock.unlock()};guard !stopped,enabled else{return nil};let data=latest;latest=nil;return data}
}
private let hostStopped:@convention(c)(UnsafeMutableRawPointer?)->Int32 = {ctx in
    guard let ctx else{return 1};return Unmanaged<HostPipe>.fromOpaque(ctx).takeUnretainedValue().isStopped() ? 1:0
}
private let hostPoll:@convention(c)(UnsafeMutableRawPointer?,UnsafeMutablePointer<UInt8>?,Int)->Int = {ctx,out,capacity in
    guard let ctx,let out,capacity>0,let data=Unmanaged<HostPipe>.fromOpaque(ctx).takeUnretainedValue().poll(),data.count<=capacity else{return 0}
    data.copyBytes(to:out,count:data.count);return data.count
}
private let hostReady:@convention(c)(UnsafeMutableRawPointer?,UnsafePointer<UInt8>?,Int,UnsafePointer<UInt8>?,Int)->Void = {ctx,a,an,t,tn in
    guard let ctx,let a,let t,an>0,an<=128,tn==64 else{return}
    let pipe=Unmanaged<HostPipe>.fromOpaque(ctx).takeUnretainedValue()
    let address=String(decoding:UnsafeBufferPointer(start:a,count:an),as:UTF8.self),token=String(decoding:UnsafeBufferPointer(start:t,count:tn),as:UTF8.self)
    DispatchQueue.main.async{pipe.onReady?(address,token)}
}
private let hostStatus:@convention(c)(UnsafeMutableRawPointer?,UnsafePointer<UInt8>?,Int)->Void = {ctx,p,n in
    guard let ctx,let p,n>0,n<=1024 else{return}
    let pipe=Unmanaged<HostPipe>.fromOpaque(ctx).takeUnretainedValue()
    let message=String(decoding:UnsafeBufferPointer(start:p,count:n),as:UTF8.self)
    // Immediately disable capture until the main UI has hidden pairing details.
    pipe.gate(false);DispatchQueue.main.async{pipe.onStatus?(message)}
}
enum NativeHost {
    static func run(bind:String,cert:Data,key:Data,viewer:Data,pipe:HostPipe)->Int32{
        let retained=Unmanaged.passRetained(pipe);defer{retained.release()}
        var cb=CFHostCallbacks(context:retained.toOpaque(),stopped:hostStopped,poll_frame:hostPoll,ready:hostReady,status:hostStatus)
        return cert.withUnsafeBytes{c in key.withUnsafeBytes{k in viewer.withUnsafeBytes{v in
            cf_ios_host(bind,c.bindMemory(to:UInt8.self).baseAddress,c.count,k.bindMemory(to:UInt8.self).baseAddress,k.count,v.bindMemory(to:UInt8.self).baseAddress,v.count,&cb)
        }}}
    }
}
@MainActor final class ScreenHostModel:ObservableObject {
    @Published private(set) var running=false
    @Published private(set) var status="Not sharing"
    @Published private(set) var endpoint=""
    @Published private(set) var token=""
    @Published private(set) var sharing=false
    private var pipe:HostPipe?
    private var stopping=false,starting=false,network=false,captureStarted=false
    private let recorder=RPScreenRecorder.shared()
    func start(bind:String,viewer:Data){
        guard pipe==nil,!running,!recorder.isRecording,recorder.isAvailable else{status="ReplayKit unavailable or already active";return}
        do{
            let parts=bind.split(separator:":",omittingEmptySubsequences:false)
            guard parts.count==2,let port=Int(parts[1]),try CloudAccount.endpoint(String(parts[0]),port)==bind,DeviceIdentity.valid(viewer) else{throw CloudError.invalid}
            let (cert,key)=try DeviceIdentity.load()
            guard cert != viewer else{throw CloudError.invalid}
            let valid=cert.withUnsafeBytes{c in key.withUnsafeBytes{k in cf_ios_check_identity(c.bindMemory(to:UInt8.self).baseAddress,c.count,k.bindMemory(to:UInt8.self).baseAddress,k.count)}}
            guard valid==0 else{throw CloudError.invalid}
            let p=HostPipe();pipe=p;running=true;starting=true;stopping=false;network=false;captureStarted=false;sharing=false;status="Awaiting ReplayKit consent"
            p.onReady={[weak self,weak p] address,secret in
                guard let self,let p,self.pipe===p,!p.isStopped() else{return};self.endpoint=address;self.token=secret;self.status="Waiting for approved viewer (60 seconds)"
            }
            p.onStatus={[weak self,weak p] message in
                guard let self,let p,self.pipe===p,!p.isStopped() else{return}
                self.status=message
                if message=="Approved viewer connected"{
                    self.token="";self.endpoint="";self.sharing=true
                    // No samples are sent while the pairing token is visible.
                    DispatchQueue.main.asyncAfter(deadline:.now()+0.35){[weak self,weak p] in
                        guard let self,let p,self.pipe===p,self.sharing,self.status==message,!p.isStopped() else{return};p.gate(true)
                    }
                }else{self.sharing=false}
            }
            recorder.isMicrophoneEnabled=false
            recorder.startCapture(handler:{[weak self,weak p] sample,type,error in
                guard let p,!p.isStopped() else{return}
                if error != nil{DispatchQueue.main.async{if self?.pipe===p{self?.stop(reason:"ReplayKit capture interrupted")}};return}
                guard type == .video,let pixel=CMSampleBufferGetImageBuffer(sample) else{return}
                p.capture(pixel)
            },completionHandler:{[self,p] error in
                DispatchQueue.main.async{
                    guard self.pipe===p else{if error==nil{self.recorder.stopCapture(handler:nil)};return}
                    self.starting=false
                    if error != nil{self.stop(reason:"ReplayKit permission declined or unavailable");return}
                    self.captureStarted=true
                    if p.isStopped(){self.finishCapture();return}
                    self.status="Starting encrypted host";self.network=true
                    DispatchQueue.global(qos:.userInitiated).async{
                        let result=NativeHost.run(bind:bind,cert:cert,key:key,viewer:viewer,pipe:p)
                        DispatchQueue.main.async{[weak self] in
                            guard let self,self.pipe===p else{return}
                            self.network=false;self.stop(reason:result==0 ? "Hosting stopped":"Hosting ended; check approved identity and network")
                        }
                    }
                }
            })
        }catch{status="Enter this device’s private IPv4 endpoint and a valid, separate approved viewer certificate"}
    }
    func stop(reason:String="Hosting stopped"){
        guard let p=pipe else{return}
        p.stop();token="";endpoint="";sharing=false;status=reason
        if !starting{finishCapture()}
    }
    private func finishCapture(){
        guard !stopping else{return}
        if captureStarted || recorder.isRecording{
            stopping=true;recorder.stopCapture{[self] error in DispatchQueue.main.async{
                self.captureStarted=false;self.stopping=false
                if error != nil && self.recorder.isRecording { self.status="Capture stop reported an error; use the system recording control";return }
                self.cleanup()
            }}
        }else{cleanup()}
    }
    private func cleanup(){if !network && !starting && !stopping{pipe=nil;running=false}}
}
struct ScreenHostPanel:View {
    @Environment(\.dismiss) private var dismiss
    @Environment(\.scenePhase) private var phase
    @StateObject private var model=ScreenHostModel()
    @State private var address=""
    @State private var viewer:Data?
    @State private var importing=false
    @State private var exporting=false
    @State private var confirming=false
    @State private var certificate=PublicCertificate(data:Data())
    @State private var color=0
    var body:some View{
        NavigationStack{
            ScrollView{
                VStack(alignment:.leading,spacing:16){
                    Text("Share Confluence's screen").font(.title2.bold())
                    Text("In-app ReplayKit preview. Shares only this app, not other apps or the home screen. One approved viewer, video only.").font(.subheadline)
                    if !model.running{
                        TextField("This device’s private IPv4:port",text:$address).textFieldStyle(.roundedBorder).keyboardType(.numbersAndPunctuation).autocorrectionDisabled()
                        Button("Export my host public certificate"){do{certificate=PublicCertificate(data:try DeviceIdentity.load().0);exporting=true}catch{}}
                        Button("Choose approved viewer DER certificate"){importing=true}
                        if let viewer{Text(DeviceIdentity.fingerprint(viewer)).font(.caption.monospaced()).textSelection(.enabled)}
                        Button("Start sharing"){confirming=true}.buttonStyle(.borderedProminent).disabled(viewer==nil || address.isEmpty)
                    }else{
                        Label(model.sharing ? "Sharing in-app video":"Hosting session active",systemImage:"record.circle.fill").foregroundColor(.red)
                        if !model.token.isEmpty{
                            Text("Give these details only to the approved viewer. They disappear when connected.").font(.caption)
                            Text(model.endpoint).textSelection(.enabled)
                            Text(model.token).font(.caption.monospaced()).textSelection(.enabled)
                        }
                        Button("Stop sharing",role:.destructive){model.stop()}.buttonStyle(.borderedProminent)
                        if model.sharing{
                            RoundedRectangle(cornerRadius:14).fill([Color.blue,.green,.orange,.purple][color]).frame(height:180).overlay(Text("Live test surface").foregroundColor(.white))
                            Button("Change test surface"){color=(color+1)%4}
                        }
                    }
                    Text(model.status).font(.footnote)
                }.padding()
            }.navigationTitle("Screen host").toolbar{ToolbarItem(placement:.cancellationAction){Button("Done"){model.stop();dismiss()}.disabled(model.running)}}
            .fileImporter(isPresented:$importing,allowedContentTypes:[.data]){r in viewer=try? DeviceIdentity.importPin(r.get())}
            .fileExporter(isPresented:$exporting,document:certificate,contentType:.data,defaultFilename:"confluence-ios-host.der"){_ in}
            .alert("Approve this viewer",isPresented:$confirming){
                Button("Cancel",role:.cancel){}
                Button("Continue to ReplayKit"){if let viewer{model.start(bind:address,viewer:viewer)}}
            }message:{Text("Independently confirm SHA-256:\n"+(viewer.map(DeviceIdentity.fingerprint) ?? "")+"\nShare this app's video only?")}
            .onChange(of:phase){state in if state == .background{model.stop(reason:"Stopped on backgrounding")}}
            .onDisappear{model.stop()}
        }.interactiveDismissDisabled(model.running)
    }
}
