import Foundation
import CoreGraphics
final class TouchState {
    private let lock=NSLock()
    private var granted=false,armed=false,down=false,unsafe=false
    private var point:(UInt16,UInt16)?
    private var critical=[[UInt8]]()
    private var keys=Set<Int>()
    private var pad=[UInt8](repeating:0,count:40),padReady=false,padTurn=false
    private let padEnabled:Bool
    init(gamepad:Bool=false){padEnabled=gamepad;pad[0]=3}
    private var freshAt:TimeInterval=0,lastSent:TimeInterval=0
    var isArmed:Bool{lock.lock();defer{lock.unlock()};return armed}
    var failed:Bool{lock.lock();defer{lock.unlock()};return unsafe}
    func grant(_ value:Bool){lock.lock();defer{lock.unlock()};granted=value;armed=false;down=false;point=nil;keys.removeAll();padReady=false;pad=[UInt8](repeating:0,count:40);pad[0]=3;critical.removeAll();freshAt=0}
    func fresh()->Bool{lock.lock();defer{lock.unlock()};return freshAt>0 && ProcessInfo.processInfo.systemUptime-freshAt<0.5}
    func presented(){lock.lock();freshAt=ProcessInfo.processInfo.systemUptime;lock.unlock()}
    func arm()->Bool{lock.lock();defer{lock.unlock()};guard granted,!unsafe,ProcessInfo.processInfo.systemUptime-freshAt<0.5 else{return false};armed=true;padReady=false;return true}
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
        if armed{for k in keys{b[8+k/8] |= UInt8(1<<(k%8))}}
        return b
    }
    private func enqueue(_ b:[UInt8]){if critical.count>=16{unsafe=true;armed=false;down=false;critical.removeAll()}else{critical.append(b)}}
    static func virtualKey(_ hid:Int)->Int?{
        if (4...29).contains(hid){return 65+hid-4}
        if (30...38).contains(hid){return 49+hid-30}
        if (58...69).contains(hid){return 112+hid-58}
        return [39:48,40:13,41:27,42:8,43:9,44:32,45:189,46:187,47:219,48:221,49:220,51:186,52:222,53:192,54:188,55:190,56:191,73:45,74:36,75:33,76:46,77:35,78:34,79:39,80:37,81:40,82:38,224:17,225:16,226:18,228:17,229:16,230:18][hid]
    }
    func key(hid:Int,pressed:Bool){
        lock.lock();defer{lock.unlock()};guard armed,!unsafe,let k=Self.virtualKey(hid) else{return}
        if pressed{if !keys.insert(k).inserted{return}}else{if keys.remove(k)==nil{return}}
        enqueue(packet(down ? point:nil,down))
    }
    static func gamepad(buttons:UInt16,lt:Float,rt:Float,lx:Float,ly:Float,rx:Float,ry:Float)->[UInt8]{
        func axis(_ x:Float)->UInt16{let v=x.isFinite ? x:0;return UInt16(bitPattern:Int16(abs(v)<0.18 ? 0:(max(-1,min(1,v))*32767).rounded()))}
        func trigger(_ x:Float)->UInt8{let v=x.isFinite ? x:0;return UInt8(v<0.12 ? 0:(max(0,min(1,v))*255).rounded())}
        var b=[UInt8](repeating:0,count:40);b[0]=3;let mask=buttons&0xf3ff
        b[4]=UInt8(mask>>8);b[5]=UInt8(truncatingIfNeeded:mask);b[6]=trigger(lt);b[7]=trigger(rt)
        for (i,v) in [lx,ly,rx,ry].enumerated(){let a=axis(v);b[8+i*2]=UInt8(a>>8);b[9+i*2]=UInt8(truncatingIfNeeded:a)}
        return b
    }
    func controller(_ state:[UInt8]){
        lock.lock();defer{lock.unlock()};guard padEnabled,state.count==40,state[0]==3 else{return}
        let old=pad;pad=state
        guard armed,!unsafe else{return}
        if !padReady{if state.dropFirst().allSatisfy({$0==0}){padReady=true};return}
        if old[4] != state[4] || old[5] != state[5]{enqueue(state)}
    }
    private func padPacket()->[UInt8]{if armed&&padReady{return pad};var b=[UInt8](repeating:0,count:40);b[0]=3;return b}
    private func releaseLocked(){if armed{armed=false;down=false;point=nil;keys.removeAll();padReady=false;critical.removeAll();enqueue(packet(nil,false));if padEnabled{enqueue(padPacket())}}}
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
        guard now-lastSent>=(padEnabled ? 0.016:0.033) else{return nil};lastSent=now
        if padEnabled{padTurn.toggle();if padTurn{return padPacket()}}
        return packet(armed&&down ? point:nil,armed&&down)
    }
}
