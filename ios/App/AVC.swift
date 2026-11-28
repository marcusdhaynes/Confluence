import Foundation
import AVFoundation
import CoreMedia
import UIKit
import SwiftUI

// An independent Annex-B access unit is converted to one AVCC sample. The
// system display layer chooses its video decoder; no application RGB copy.
enum AVC {
    static func units(_ data:Data)->[Data] {
        let b=[UInt8](data);var starts:[(Int,Int)]=[];var i=0
        while i+3<b.count {
            let n=b[i]==0 && b[i+1]==0 && b[i+2]==0 && b[i+3]==1 ? 4 :
                b[i]==0 && b[i+1]==0 && b[i+2]==1 ? 3:0
            if n==0 {i+=1;continue}
            starts.append((i,i+n));i+=n
            if starts.count>256{return []}
        }
        guard starts.first?.0==0 else{return []}
        return starts.indices.compactMap{j in
            let begin=starts[j].1,end=j+1<starts.count ? starts[j+1].0:b.count
            return begin<end ? Data(b[begin..<end]):nil
        }
    }
    static func sample(_ data:Data)->(CMSampleBuffer,CGSize)? {
        guard data.count<=2048000 else{return nil}
        let nals=units(data)
        guard ((nals.first?.first ?? 0)&31)==9,
              let sps=nals.first(where:{($0.first ?? 0)&31==7}),
              let pps=nals.first(where:{($0.first ?? 0)&31==8}),
              sps.count<=4096,pps.count<=4096,
              nals.contains(where:{($0.first ?? 0)&31==5}),
              !nals.contains(where:{(1...4).contains(($0.first ?? 0)&31)}) else{return nil}
        var description:CMFormatDescription?
        let status=sps.withUnsafeBytes { a in pps.withUnsafeBytes { b in
            let pointers:[UnsafePointer<UInt8>]=[a.bindMemory(to:UInt8.self).baseAddress!,b.bindMemory(to:UInt8.self).baseAddress!]
            let sizes=[sps.count,pps.count]
            return pointers.withUnsafeBufferPointer { p in sizes.withUnsafeBufferPointer { s in
                CMVideoFormatDescriptionCreateFromH264ParameterSets(allocator:kCFAllocatorDefault,parameterSetCount:2,parameterSetPointers:p.baseAddress!,parameterSetSizes:s.baseAddress!,nalUnitHeaderLength:4,formatDescriptionOut:&description)
            }}
        }}
        guard status==noErr,let format=description else{return nil}
        let d=CMVideoFormatDescriptionGetDimensions(format)
        guard d.width>0,d.height>0,d.width<=3840,d.height<=2160,Int64(d.width)*Int64(d.height)<=8294400 else{return nil}
        var avcc=Data()
        for nal in nals where (nal.first ?? 0)&31==5 || (nal.first ?? 0)&31==6 {
            var size=UInt32(nal.count).bigEndian
            withUnsafeBytes(of:&size){avcc.append(contentsOf:$0)}
            avcc.append(nal)
        }
        guard !avcc.isEmpty else{return nil}
        var block:CMBlockBuffer?
        guard CMBlockBufferCreateWithMemoryBlock(allocator:kCFAllocatorDefault,memoryBlock:nil,blockLength:avcc.count,blockAllocator:kCFAllocatorDefault,customBlockSource:nil,offsetToData:0,dataLength:avcc.count,flags:0,blockBufferOut:&block)==kCMBlockBufferNoErr,let buffer=block else{return nil}
        let copied=avcc.withUnsafeBytes { CMBlockBufferReplaceDataBytes(with:$0.baseAddress!,blockBuffer:buffer,offsetIntoDestination:0,dataLength:avcc.count) }
        guard copied==kCMBlockBufferNoErr else{return nil}
        var timing=CMSampleTimingInfo(duration:.invalid,presentationTimeStamp:CMClockGetTime(CMClockGetHostTimeClock()),decodeTimeStamp:.invalid)
        var size=avcc.count;var result:CMSampleBuffer?
        guard CMSampleBufferCreateReady(allocator:kCFAllocatorDefault,dataBuffer:buffer,formatDescription:format,sampleCount:1,sampleTimingEntryCount:1,sampleTimingArray:&timing,sampleSizeEntryCount:1,sampleSizeArray:&size,sampleBufferOut:&result)==noErr,let sample=result else{return nil}
        if let attachments=CMSampleBufferGetSampleAttachmentsArray(sample,createIfNecessary:true),CFArrayGetCount(attachments)>0 {
            let dict=unsafeBitCast(CFArrayGetValueAtIndex(attachments,0),to:CFMutableDictionary.self)
            CFDictionarySetValue(dict,Unmanaged.passUnretained(kCMSampleAttachmentKey_DisplayImmediately).toOpaque(),Unmanaged.passUnretained(kCFBooleanTrue).toOpaque())
        }
        return (sample,CGSize(width:Int(d.width),height:Int(d.height)))
    }
}
struct VideoFrame {
    let id=UUID()
    let image:UIImage?
    let sample:CMSampleBuffer?
    let size:CGSize
    init(image:UIImage){self.image=image;sample=nil;size=image.size}
    init(sample:CMSampleBuffer,size:CGSize){image=nil;self.sample=sample;self.size=size}
}
final class VideoSurface:UIView {
    override class var layerClass:AnyClass{AVSampleBufferDisplayLayer.self}
    var video:AVSampleBufferDisplayLayer{layer as! AVSampleBufferDisplayLayer}
    var last:UUID?
    override init(frame:CGRect){super.init(frame:frame);video.videoGravity = .resizeAspect;backgroundColor = .black}
    required init?(coder:NSCoder){fatalError("Not supported")}
}
struct AVCDisplay:UIViewRepresentable {
    let frame:VideoFrame?
    let presented:()->Void
    func makeUIView(context:Context)->VideoSurface{VideoSurface(frame:.zero)}
    func updateUIView(_ view:VideoSurface,context:Context){
        guard let frame,let sample=frame.sample else { if view.last != nil {view.video.flushAndRemoveImage();view.last=nil};return }
        guard view.last != frame.id else{return}
        view.last=frame.id
        if view.video.status == .failed {view.video.flushAndRemoveImage();return}
        guard view.video.isReadyForMoreMediaData else{return}
        view.video.enqueue(sample)
        if view.video.status == .rendering {presented()}
    }
    static func dismantleUIView(_ uiView:VideoSurface,coordinator:()){uiView.video.flushAndRemoveImage()}
}
