import Foundation
import AVFoundation
import AudioToolbox

// Apple system Opus decode; the decoder is deliberately isolated from QUIC.
final class OpusDecoder {
    let converter:AVAudioConverter
    let input:AVAudioFormat
    let output:AVAudioFormat
    init?(){
        var desc=AudioStreamBasicDescription(mSampleRate:48000,mFormatID:kAudioFormatOpus,mFormatFlags:0,mBytesPerPacket:0,mFramesPerPacket:960,mBytesPerFrame:0,mChannelsPerFrame:2,mBitsPerChannel:0,mReserved:0)
        guard let source=AVAudioFormat(streamDescription:&desc),let dest=AVAudioFormat(standardFormatWithSampleRate:48000,channels:2),let c=AVAudioConverter(from:source,to:dest) else{return nil}
        input=source;output=dest;converter=c
    }
    func decode(_ packet:Data)->AVAudioPCMBuffer?{
        guard !packet.isEmpty,packet.count<=992,let pcm=AVAudioPCMBuffer(pcmFormat:output,frameCapacity:960) else{return nil}
        let compressed=AVAudioCompressedBuffer(format:input,packetCapacity:1,maximumPacketSize:992)
        packet.copyBytes(to:compressed.data.assumingMemoryBound(to:UInt8.self),count:packet.count)
        compressed.byteLength=UInt32(packet.count);compressed.packetCount=1
        compressed.packetDescriptions?[0]=AudioStreamPacketDescription(mStartOffset:0,mVariableFramesInPacket:960,mDataByteSize:UInt32(packet.count))
        var supplied=false;var error:NSError?
        let result=converter.convert(to:pcm,error:&error){_,status in
            if supplied{status.pointee = .noDataNow;return nil}
            supplied=true;status.pointee = .haveData;return compressed
        }
        guard result != .error,error==nil,pcm.frameLength>0,pcm.frameLength<=960 else{return nil}
        return pcm
    }
}
final class AudioMailbox {
    private let lock=NSLock()
    private var packets=[UInt64:Data](),next:UInt64?,epoch:UInt64=0
    private let startup:Int
    init(timed:Bool=false){startup=timed ? 1:3}
    func push(_ body:Data){
        guard body.count>8,body.count<=1000 else{return}
        let seq=body.prefix(8).reduce(UInt64(0)){($0<<8)|UInt64($1)}
        guard seq>0,seq<UInt64.max-100 else{return}
        lock.lock();defer{lock.unlock()}
        if let n=next{if seq<n{return};if seq>=n+8{packets.removeAll();next=nil;epoch &+= 1}}
        if packets[seq]==nil{packets[seq]=Data(body.dropFirst(8))}
        if packets.count>5{while packets.count>3{packets.removeValue(forKey:packets.keys.min()!)};next=nil;epoch &+= 1}
    }
    func clear(){lock.lock();packets.removeAll();next=nil;epoch &+= 1;lock.unlock()}
    func pop()->(UInt64,Data?){
        lock.lock();defer{lock.unlock()}
        if next==nil{guard packets.count>=startup else{return (epoch,nil)};next=packets.keys.min()}
        guard let n=next else{return(epoch,nil)}
        let packet=packets.removeValue(forKey:n);next=n+1
        if packet==nil&&packets.isEmpty{next=nil;epoch &+= 1}
        return (epoch,packet)
    }
}
final class MobileAudio:@unchecked Sendable {
    private let queue=DispatchQueue(label:"confluence.audio",qos:.userInitiated)
    private let mailbox:AudioMailbox
    private let fresh:()->Bool
    private let failure:()->Void
    private var timer:DispatchSourceTimer?
    private var engine:AVAudioEngine?,player:AVAudioPlayerNode?,decoder:OpusDecoder?
    private var generation:UInt64=0,scheduled=0,playEpoch:UInt64=0
    private var live=false,closed=false
    init(timed:Bool=false,fresh:@escaping()->Bool,failure:@escaping()->Void){mailbox=AudioMailbox(timed:timed);self.fresh=fresh;self.failure=failure}
    func start(){queue.async{[self] in
        guard !closed else{return}
        let t=DispatchSource.makeTimerSource(queue:queue);timer=t;t.schedule(deadline:.now(),repeating:.milliseconds(20),leeway:.milliseconds(2))
        t.setEventHandler{[weak self] in self?.tick()};t.resume()
    }}
    func push(_ body:Data){mailbox.push(body)}
    func reset(){mailbox.clear()}
    private func halt(){
        playEpoch &+= 1;scheduled=0;player?.stop();engine?.stop();engine=nil;player=nil;decoder=nil;live=false
    }
    private func tick(){
        guard !closed else{return}
        guard fresh() else{if live{halt();mailbox.clear()};return}
        if !live{
            do{
                let session=AVAudioSession.sharedInstance();try session.setCategory(.playback,mode:.moviePlayback);try session.setPreferredIOBufferDuration(0.02);try session.setActive(true)
                guard let d=OpusDecoder() else{throw CocoaError(.featureUnsupported)}
                let e=AVAudioEngine(),p=AVAudioPlayerNode();e.attach(p);e.connect(p,to:e.mainMixerNode,format:d.output);try e.start();p.play()
                engine=e;player=p;decoder=d;live=true
            }catch{failure();closeOnQueue();return}
        }
        let (epoch,packet)=mailbox.pop()
        if generation != epoch{
            generation=epoch;playEpoch &+= 1;scheduled=0;player?.stop();player?.play();decoder=OpusDecoder()
        }
        guard let decoder,let player,scheduled<3 else{return}
        let buffer:AVAudioPCMBuffer
        if let packet,let decoded=decoder.decode(packet){buffer=decoded}
        else{guard let silent=AVAudioPCMBuffer(pcmFormat:decoder.output,frameCapacity:960) else{return};silent.frameLength=960
            if let channels=silent.floatChannelData{for c in 0..<2{for i in 0..<960{channels[c][i]=0}}};buffer=silent}
        let id=playEpoch;scheduled+=1
        player.scheduleBuffer(buffer,completionCallbackType:.dataPlayedBack){[weak self] _ in
            guard let self else{return};self.queue.async{if self.playEpoch==id{self.scheduled=max(0,self.scheduled-1)}}
        }
    }
    private func closeOnQueue(){closed=true;timer?.cancel();timer=nil;halt();mailbox.clear();try? AVAudioSession.sharedInstance().setActive(false,options:.notifyOthersOnDeactivation)}
    func close(){queue.async{[self] in closeOnQueue()}}
}
