package com.somniel.confluence;
import android.media.*;
import android.os.SystemClock;
import java.nio.*;
import java.util.*;
import java.util.function.Consumer;
import java.util.function.BooleanSupplier;

/** Existing CFA1 48 kHz stereo Opus datagrams; bounded, non-blocking audio output. */
final class OpusAudio implements AutoCloseable {
    static final int PCM_BYTES=3840;
    static final class Decoder implements AutoCloseable {
        private MediaCodec codec;private long pts;
        Decoder()throws Exception{
            MediaFormat f=MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_OPUS,48000,2);
            ByteBuffer head=ByteBuffer.allocate(19).order(ByteOrder.LITTLE_ENDIAN);
            head.put(new byte[]{79,112,117,115,72,101,97,100,1,2}).putShort((short)0).putInt(48000).putShort((short)0).put((byte)0).flip();
            f.setByteBuffer("csd-0",head);
            ByteBuffer delay=ByteBuffer.allocate(8).order(ByteOrder.nativeOrder());delay.putLong(0L);delay.flip();
            ByteBuffer preroll=ByteBuffer.allocate(8).order(ByteOrder.nativeOrder());preroll.putLong(80000000L);preroll.flip();
            f.setByteBuffer("csd-1",delay);f.setByteBuffer("csd-2",preroll);
            f.setInteger(MediaFormat.KEY_PCM_ENCODING,AudioFormat.ENCODING_PCM_16BIT);
            codec=MediaCodec.createDecoderByType(MediaFormat.MIMETYPE_AUDIO_OPUS);
            try{codec.configure(f,null,null,0);codec.start();}catch(Exception e){close();throw e;}
        }
        boolean feed(byte[] data){
            int i=codec.dequeueInputBuffer(0);if(i<0)return false;
            ByteBuffer b=codec.getInputBuffer(i);
            if(b==null||data.length>b.capacity())throw new IllegalArgumentException("Opus packet too large");
            b.clear();b.put(data);codec.queueInputBuffer(i,0,data.length,pts,0);pts+=20000;return true;
        }
        void drain(Consumer<byte[]> out){
            MediaCodec.BufferInfo info=new MediaCodec.BufferInfo();
            for(int n=0;n<8;n++){
                int i=codec.dequeueOutputBuffer(info,0);
                if(i==MediaCodec.INFO_OUTPUT_FORMAT_CHANGED){
                    MediaFormat fmt=codec.getOutputFormat();
                    if(fmt.getInteger(MediaFormat.KEY_SAMPLE_RATE)!=48000||fmt.getInteger(MediaFormat.KEY_CHANNEL_COUNT)!=2||
                        (fmt.containsKey(MediaFormat.KEY_PCM_ENCODING)&&fmt.getInteger(MediaFormat.KEY_PCM_ENCODING)!=AudioFormat.ENCODING_PCM_16BIT))
                        throw new IllegalStateException("Unexpected Opus output format");
                    continue;
                }
                if(i<0)break;
                ByteBuffer b=codec.getOutputBuffer(i);
                try{if(b!=null&&info.size>0&&info.size<=PCM_BYTES&&(info.size%4)==0){
                    byte[] pcm=new byte[info.size];b.position(info.offset);b.limit(info.offset+info.size);b.get(pcm);out.accept(pcm);
                }}finally{codec.releaseOutputBuffer(i,false);}
            }
        }
        public void close(){if(codec!=null){try{codec.stop();}catch(Exception ignored){}try{codec.release();}catch(Exception ignored){}codec=null;}}
    }
    static final class Queue {
        private final TreeMap<Long,byte[]> packets=new TreeMap<>();
        private long next;private boolean started;private int generation;
        private final int startup;
        Queue(){this(false);}
        Queue(boolean timed){startup=timed?1:3;}
        synchronized void push(byte[] body){
            if(body.length<=8||body.length>1000)return;
            long seq=ByteBuffer.wrap(body).getLong();if(seq<=0||seq>Long.MAX_VALUE-100||started&&seq<next)return;
            if(started&&seq>=next+8){packets.clear();started=false;generation++;}
            packets.putIfAbsent(seq,Arrays.copyOfRange(body,8,body.length));
            if(packets.size()>5){while(packets.size()>3)packets.pollFirstEntry();started=false;generation++;}
        }
        synchronized byte[] pop(){
            if(!started){if(packets.size()<startup)return null;next=packets.firstKey();started=true;}
            if(!packets.isEmpty()&&packets.firstKey()>=next+8){started=false;generation++;return null;}
            byte[] data=packets.remove(next++);if(data==null&&packets.isEmpty()){started=false;generation++;}
            return data;
        }
        synchronized void clear(){packets.clear();started=false;generation++;}
        synchronized int generation(){return generation;}
    }
    private final Queue queue;private final Thread worker;
    private volatile boolean stop;private final BooleanSupplier videoFresh;private final Consumer<String> failure;
    OpusAudio(boolean timed,BooleanSupplier fresh,Consumer<String> failure){
        queue=new Queue(timed);videoFresh=fresh;this.failure=failure;worker=new Thread(this::run,"confluence-opus");worker.start();
    }
    void push(byte[] body){if(!stop)queue.push(body);}
    void reset(){queue.clear();}
    private void run(){
        AudioTrack track=null;Decoder decoder=null;
        try{
            int min=AudioTrack.getMinBufferSize(48000,AudioFormat.CHANNEL_OUT_STEREO,AudioFormat.ENCODING_PCM_16BIT);
            if(min<=0)throw new IllegalStateException("Audio device unavailable");
            track=new AudioTrack.Builder().setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_MOVIE).build())
                .setAudioFormat(new AudioFormat.Builder().setSampleRate(48000).setChannelMask(AudioFormat.CHANNEL_OUT_STEREO).setEncoding(AudioFormat.ENCODING_PCM_16BIT).build())
                .setBufferSizeInBytes(Math.max(min,PCM_BYTES*3)).setTransferMode(AudioTrack.MODE_STREAM)
                .setPerformanceMode(AudioTrack.PERFORMANCE_MODE_LOW_LATENCY).build();
            if(track.getState()!=AudioTrack.STATE_INITIALIZED)throw new IllegalStateException("AudioTrack initialization failed");
            final AudioTrack output=track;int generation=-1;boolean live=false;long deadline=SystemClock.elapsedRealtime();
            while(!stop){
                boolean fresh=videoFresh.getAsBoolean();
                if(!fresh){
                    if(live){track.pause();track.flush();queue.clear();if(decoder!=null){decoder.close();decoder=null;}live=false;}
                    deadline=SystemClock.elapsedRealtime();Thread.sleep(10);continue;
                }
                if(!live){track.play();live=true;deadline=SystemClock.elapsedRealtime();}
                int current=queue.generation();
                if(decoder==null||current!=generation){
                    if(decoder!=null)decoder.close();
                    track.pause();track.flush();track.play();decoder=new Decoder();generation=current;
                }
                byte[] packet=queue.pop();final boolean[] wrote={false};
                if(packet!=null)decoder.feed(packet);
                decoder.drain(pcm->{if(!stop){int count=output.write(pcm,0,pcm.length,AudioTrack.WRITE_NON_BLOCKING);if(count<0)throw new IllegalStateException("Audio output failed");wrote[0]=count>0;}});
                if(!wrote[0])track.write(new byte[PCM_BYTES],0,PCM_BYTES,AudioTrack.WRITE_NON_BLOCKING);
                deadline+=20;long now=SystemClock.elapsedRealtime();if(deadline<now-40)deadline=now;
                Thread.sleep(Math.max(1,deadline-now));
            }
        }catch(InterruptedException ignored){}catch(Exception e){if(!stop)failure.accept("Audio unavailable; video continues");}
        finally{stop=true;if(decoder!=null)decoder.close();if(track!=null){try{track.pause();track.flush();}catch(Exception ignored){}track.release();}}
    }
    public void close(){stop=true;worker.interrupt();try{worker.join(1500);}catch(InterruptedException ignored){}}
}
