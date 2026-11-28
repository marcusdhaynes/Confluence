import ReplayKit
import Foundation
import CoreMedia
import CoreVideo

final class SampleHandler:RPBroadcastSampleHandler {
    private let lock=NSLock()
    private var pipe:HostPipe?
    private var paused=false,connected=false,finished=false
    override func broadcastStarted(withSetupInfo setupInfo:[String:NSObject]?){
        do{
            let config=try BroadcastConfig.consume(BroadcastConfig.folder())
            let p=HostPipe();lock.lock();pipe=p;paused=false;connected=false;finished=false;lock.unlock()
            p.onReady={_,_ in} // Never expose the pre-approved token inside a captured frame.
            p.onStatus={[weak self,weak p] status in
                guard let self,let p else{return}
                self.lock.lock();defer{self.lock.unlock()}
                guard self.pipe===p,!self.finished else{return}
                self.connected=status=="Approved viewer connected";p.gate(self.connected && !self.paused)
            }
            DispatchQueue.global(qos:.userInitiated).async{[weak self] in
                _=NativeHost.run(bind:config.bind,cert:config.certificate,key:config.privateKey,viewer:config.viewer,pipe:p,prepared:config.token)
                p.stop()
                DispatchQueue.main.async{[weak self] in self?.endIfRunning()}
            }
        }catch{finishBroadcastWithError(NSError(domain:"Confluence.Broadcast",code:1,userInfo:[NSLocalizedDescriptionKey:"No valid approved broadcast preparation. Open Confluence and prepare again."]))}
    }
    private func endIfRunning(){
        lock.lock();let active = !finished;finished=true;let p=pipe;pipe=nil;lock.unlock();p?.stop()
        if active{finishBroadcastWithError(NSError(domain:"Confluence.Broadcast",code:2,userInfo:[NSLocalizedDescriptionKey:"Confluence sharing ended. Prepare a new broadcast to reconnect."]))}
    }
    override func broadcastPaused(){lock.lock();paused=true;pipe?.gate(false);lock.unlock()}
    override func broadcastResumed(){lock.lock();paused=false;pipe?.gate(connected && !finished);lock.unlock()}
    override func broadcastFinished(){lock.lock();finished=true;connected=false;let p=pipe;pipe=nil;lock.unlock();p?.stop()}
    override func processSampleBuffer(_ sampleBuffer:CMSampleBuffer,with sampleBufferType:RPSampleBufferType){
        guard sampleBufferType == .video,let pixel=CMSampleBufferGetImageBuffer(sampleBuffer) else{return}
        lock.lock();let p=(!finished && !paused && connected) ? pipe:nil;lock.unlock()
        autoreleasepool{p?.capture(pixel)}
    }
}
