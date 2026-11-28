import Foundation
import CoreGraphics
final class TouchState {
    private let lock=NSLock()
    private var granted=false,armed=false,down=false,unsafe=false
    private var point:(UInt16,UInt16)?
    private var critical=[[UInt8]]()
    private var freshAt:TimeInterval=0,lastSent:TimeInterval=0
    var isArmed:Bool{lock.lock();defer{lock.unlock()};return armed}
    var failed:Bool{lock.lock();defer{lock.unlock()};return unsafe}
    func grant(_ value:Bool){lock.lock();defer{lock.unlock()};granted=value;armed=false;down=false;point=nil;critical.removeAll();freshAt=0}
    func presented(){lock.lock();freshAt=ProcessInfo.processInfo.systemUptime;lock.unlock()}
    func arm()->Bool{lock.lock();defer{lock.unlock()};guard granted,!unsafe,ProcessInfo.processInfo.systemUptime-freshAt<0.5 else{return false};armed=true;return true}
    static func map(_ p:CGPoint,view:CGSize,video:CGSize)->(UInt16,UInt16)?{
        guard view.width>0,view.height>0,video.width>0,video.height>0 else{return nil}
        let s=min(view.width/video.width,view.height/video.height),w=video.width*s,h=video.height*s
        let x=p.x-(view.width-w)/2,y=p.y-(view.height-h)/2
        guard x>=0,y>=0,x<w,y<h else{return nil}
        return (UInt16((min(1,x/max(1,w-1))*65535).rounded()),UInt16((min(1,y/max(1,h-1))*65535).rounded()))
    }
    private func packet(_ p:(UInt16,UInt16)?,_ pressed:Bool)->[UInt8]{
        var b=[UInt8](repeating:0,count:40);b[0]=1
        if let p {b[1]=1;b[2]=pressed ? 1:0;b[4]=UInt8(p.0>>8);b[5]=UInt8(truncatingIfNeeded:p.0);b[6]=UInt8(p.1>>8);b[7]=UInt8(truncatingIfNeeded:p.1)}
        return b
    }
    private func enqueue(_ b:[UInt8]){if critical.count>=16{unsafe=true;armed=false;down=false;critical.removeAll()}else{critical.append(b)}}
    private func releaseLocked(){if armed{armed=false;down=false;point=nil;critical.removeAll();enqueue(packet(nil,false))}}
    func release(){lock.lock();releaseLocked();lock.unlock()}
    func move(_ p:(UInt16,UInt16)?){lock.lock();defer{lock.unlock()};guard armed,!unsafe else{return}
        guard let p else{releaseLocked();return}
        point=p;if !down{down=true;enqueue(packet(p,true))}
    }
    func up(){lock.lock();defer{lock.unlock()};if armed&&down{down=false;enqueue(packet(point,false));point=nil}}
    func poll()->[UInt8]?{
        lock.lock();defer{lock.unlock()};guard granted,!unsafe else{return nil}
        let now=ProcessInfo.processInfo.systemUptime
        if now-freshAt>=0.5{releaseLocked()}
        if !critical.isEmpty{lastSent=now;return critical.removeFirst()}
        guard now-lastSent>=0.033 else{return nil};lastSent=now
        return packet(armed&&down ? point:nil,armed&&down)
    }
}
