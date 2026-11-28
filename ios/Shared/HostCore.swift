import Foundation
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
    static func run(bind:String,cert:Data,key:Data,viewer:Data,pipe:HostPipe,prepared:String?=nil)->Int32{
        let retained=Unmanaged.passRetained(pipe);defer{retained.release()}
        var cb=CFHostCallbacks(context:retained.toOpaque(),stopped:hostStopped,poll_frame:hostPoll,ready:hostReady,status:hostStatus)
        return cert.withUnsafeBytes{c in key.withUnsafeBytes{k in viewer.withUnsafeBytes{v in
            if let prepared{return prepared.withCString{token in
                cf_ios_host(bind,c.bindMemory(to:UInt8.self).baseAddress,c.count,k.bindMemory(to:UInt8.self).baseAddress,k.count,v.bindMemory(to:UInt8.self).baseAddress,v.count,token,&cb)
            }}
            return cf_ios_host(bind,c.bindMemory(to:UInt8.self).baseAddress,c.count,k.bindMemory(to:UInt8.self).baseAddress,k.count,v.bindMemory(to:UInt8.self).baseAddress,v.count,nil,&cb)
        }}}
    }
}
