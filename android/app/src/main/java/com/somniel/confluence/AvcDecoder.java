package com.somniel.confluence;
import android.media.MediaCodec;
import android.media.MediaCodecInfo;
import android.media.MediaCodecList;
import android.media.MediaFormat;
import android.os.Build;
import android.view.Surface;
import java.nio.ByteBuffer;
import java.util.Arrays;

/** Independent Annex-B H.264 units, direct Surface output, no frame copies. */
final class AvcDecoder implements AutoCloseable {
    private MediaCodec codec;private byte[] sps,pps;private int width,height;private long pts;
    private boolean hardware;private final Surface surface;private final Listener listener;
    interface Listener {void format(int width,int height,boolean hardware);void presented();}
    AvcDecoder(Surface surface,Listener listener){this.surface=surface;this.listener=listener;}
    static byte[] nal(byte[] unit,int kind){
        int begin=-1,end=unit.length;
        for(int i=0;i+3<unit.length;){
            int n=unit[i]==0&&unit[i+1]==0&&unit[i+2]==0&&unit[i+3]==1?4:unit[i]==0&&unit[i+1]==0&&unit[i+2]==1?3:0;
            if(n==0){i++;continue;}
            if(begin>=0){end=i;break;}
            if(i+n<unit.length&&(unit[i+n]&31)==kind)begin=i+n;
            i+=n;
        }
        if(begin<0)return null;
        byte[] out=new byte[end-begin+4];out[3]=1;System.arraycopy(unit,begin,out,4,end-begin);return out;
    }
    static final class Bits {
        final byte[] b;int pos;
        Bits(byte[] nal){
            byte[] raw=new byte[nal.length];int n=0,zeros=0;
            for(int i=5;i<nal.length;i++){int v=nal[i]&255;if(zeros>=2&&v==3){zeros=0;continue;}raw[n++]=(byte)v;zeros=v==0?zeros+1:0;}
            b=Arrays.copyOf(raw,n);
        }
        int bit(){if(pos>=b.length*8)throw new IllegalArgumentException("Truncated SPS");return (b[pos/8]>>(7-pos++%8))&1;}
        int read(int n){int x=0;while(n-->0)x=(x<<1)|bit();return x;}
        int ue(){int z=0;while(bit()==0){if(++z>24)throw new IllegalArgumentException("Invalid SPS");}return (1<<z)-1+read(z);}
        int se(){int v=ue();return (v&1)==1?(v+1)/2:-v/2;}
    }
    static int[] dimensions(byte[] sps){
        Bits b=new Bits(sps);int profile=b.read(8);b.read(16);b.ue();int chroma=1,separate=0;
        if(Arrays.asList(100,110,122,244,44,83,86,118,128,138,139,134,135).contains(profile)){
            chroma=b.ue();if(chroma>3)throw new IllegalArgumentException("Invalid chroma format");if(chroma==3)separate=b.bit();
            b.ue();b.ue();b.bit();
            if(b.bit()==1)for(int i=0;i<(chroma==3?12:8);i++)if(b.bit()==1){
                int last=8,next=8;for(int j=0;j<(i<6?16:64);j++){if(next!=0)next=(last+b.se()+256)%256;last=next==0?last:next;}
            }
        }
        b.ue();int order=b.ue();
        if(order==0)b.ue();else if(order==1){b.bit();b.se();b.se();int n=b.ue();if(n>255)throw new IllegalArgumentException("Invalid SPS order");while(n-->0)b.se();}
        else if(order!=2)throw new IllegalArgumentException("Invalid SPS order");
        b.ue();b.bit();long w=(long)(b.ue()+1)*16;long h=(long)(b.ue()+1)*16;int frame=b.bit();h*=2-frame;
        if(frame==0)b.bit();b.bit();
        if(b.bit()==1){
            int c=separate==1?0:chroma;int sx=c==1||c==2?2:1,sy=c==1?2:1;
            w-=(long)(b.ue()+b.ue())*sx;h-=(long)(b.ue()+b.ue())*sy*(2-frame);
        }
        if(w<1||h<1||w>3840||h>2160||w*h>8294400L)throw new IllegalArgumentException("Unsupported AVC dimensions");
        return new int[]{(int)w,(int)h};
    }
    private void configure(byte[] a,byte[] b)throws Exception{
        close();int[] d=dimensions(a);width=d[0];height=d[1];
        MediaFormat fmt=MediaFormat.createVideoFormat(MediaFormat.MIMETYPE_VIDEO_AVC,width,height);
        fmt.setByteBuffer("csd-0",ByteBuffer.wrap(a));fmt.setByteBuffer("csd-1",ByteBuffer.wrap(b));
        fmt.setInteger(MediaFormat.KEY_MAX_INPUT_SIZE,2048000);
        if(Build.VERSION.SDK_INT>=30)fmt.setInteger(MediaFormat.KEY_LOW_LATENCY,1);
        Exception failure=null;
        MediaCodecInfo[] infos=new MediaCodecList(MediaCodecList.REGULAR_CODECS).getCodecInfos();
        for(int pass=0;pass<2;pass++)for(MediaCodecInfo info:infos){
            if(info.isEncoder()||!Arrays.asList(info.getSupportedTypes()).contains(MediaFormat.MIMETYPE_VIDEO_AVC))continue;
            boolean hw=Build.VERSION.SDK_INT>=29?info.isHardwareAccelerated():!info.getName().startsWith("OMX.google.");
            if(hw!=(pass==0))continue;
            MediaCodec candidate=null;
            try{candidate=MediaCodec.createByCodecName(info.getName());candidate.configure(fmt,surface,null,0);candidate.start();
                codec=candidate;hardware=hw;sps=a;pps=b;listener.format(width,height,hardware);return;
            }catch(Exception e){failure=e;if(candidate!=null)try{candidate.release();}catch(Exception ignored){}}
        }
        throw new IllegalStateException("No compatible AVC decoder",failure);
    }
    void feed(byte[] data)throws Exception{
        byte[] a=nal(data,7),b=nal(data,8);
        if(a==null||b==null)throw new IllegalArgumentException("Missing AVC parameters");
        if(codec==null||!Arrays.equals(a,sps)||!Arrays.equals(b,pps))configure(a,b);
        drain();
        int index=codec.dequeueInputBuffer(0);
        if(index<0)return;
        ByteBuffer buffer=codec.getInputBuffer(index);
        if(buffer==null||buffer.capacity()<data.length)throw new IllegalArgumentException("AVC input too large");
        buffer.clear();buffer.put(data);pts=Math.max(pts+1,System.nanoTime()/1000);
        codec.queueInputBuffer(index,0,data.length,pts,0);drain();
    }
    void drain(){
        if(codec==null)return;
        MediaCodec.BufferInfo info=new MediaCodec.BufferInfo();
        for(int n=0;n<8;n++){
            int index=codec.dequeueOutputBuffer(info,0);
            if(index==MediaCodec.INFO_OUTPUT_FORMAT_CHANGED){
                MediaFormat output=codec.getOutputFormat();width=output.getInteger(MediaFormat.KEY_WIDTH);height=output.getInteger(MediaFormat.KEY_HEIGHT);
                if(output.containsKey("crop-right")){width=output.getInteger("crop-right")-output.getInteger("crop-left")+1;height=output.getInteger("crop-bottom")-output.getInteger("crop-top")+1;}
                listener.format(width,height,hardware);continue;
            }
            if(index<0)break;
            boolean render=info.size>0&&(info.flags&MediaCodec.BUFFER_FLAG_CODEC_CONFIG)==0;
            codec.releaseOutputBuffer(index,render);if(render)listener.presented();
        }
    }
    public void close(){if(codec!=null){try{codec.stop();}catch(Exception ignored){}try{codec.release();}catch(Exception ignored){}codec=null;}}
}
