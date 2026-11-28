package com.somniel.confluence;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import android.os.Bundle;
import android.util.Base64;
import android.graphics.Bitmap;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.Test;
import org.junit.runner.RunWith;
import static org.junit.Assert.*;
@RunWith(AndroidJUnit4.class)
public class NativeSessionTest {
    @Test public void realAvcSurfaceDecode() throws Exception {
        byte[] unit=Base64.decode(InstrumentationRegistry.getArguments().getString("avc"),Base64.DEFAULT);
        byte[] sps=AvcDecoder.nal(unit,7);assertNotNull(sps);assertArrayEquals(new int[]{320,180},AvcDecoder.dimensions(sps));
        android.media.ImageReader reader=android.media.ImageReader.newInstance(320,180,android.graphics.ImageFormat.PRIVATE,3);
        android.os.HandlerThread thread=new android.os.HandlerThread("avc-test");thread.start();
        AtomicInteger rendered=new AtomicInteger(),received=new AtomicInteger();
        reader.setOnImageAvailableListener(r->{try(android.media.Image i=r.acquireLatestImage()){if(i!=null)received.incrementAndGet();}},new android.os.Handler(thread.getLooper()));
        try(AvcDecoder decoder=new AvcDecoder(reader.getSurface(),new AvcDecoder.Listener(){
            public void format(int w,int h,boolean hardware){assertEquals(320,w);assertEquals(180,h);}
            public void presented(){rendered.incrementAndGet();}
        })){
            long deadline=android.os.SystemClock.elapsedRealtime()+8000;
            while(android.os.SystemClock.elapsedRealtime()<deadline&&(rendered.get()<3||received.get()<1)){
                decoder.feed(unit);decoder.drain();Thread.sleep(30);
            }
            assertTrue("Expected MediaCodec output",rendered.get()>=3);
            assertTrue("Expected actual surface image",received.get()>=1);
        }finally{reader.close();thread.quitSafely();thread.join(1000);}
    }
    @Test public void realOpusDecodeAndInputStates() throws Exception{
        byte[] packet=Base64.decode(InstrumentationRegistry.getArguments().getString("opus"),Base64.DEFAULT);
        AtomicInteger bytes=new AtomicInteger();
        try(OpusAudio.Decoder decoder=new OpusAudio.Decoder()){
            long end=android.os.SystemClock.elapsedRealtime()+5000;
            while(bytes.get()<3840&&android.os.SystemClock.elapsedRealtime()<end){
                decoder.feed(packet);decoder.drain(pcm->bytes.addAndGet(pcm.length));Thread.sleep(20);
            }
            assertTrue("Real Opus PCM output required",bytes.get()>=3840);
        }
        TouchInput input=new TouchInput(true);input.grant(true);assertTrue(input.arm());
        assertTrue(input.key(android.view.KeyEvent.KEYCODE_A,true));byte[] key=input.poll(100);
        assertEquals(1,key[0]);assertEquals(2,key[16]&2);
        input.axes(0,0,0,0,0,0,0,0);
        assertTrue(input.padKey(android.view.KeyEvent.KEYCODE_BUTTON_A,true));
        byte[] pad=input.poll(101);assertEquals(3,pad[0]);assertEquals(16,pad[4]&255);
        input.release();assertEquals(0,input.poll(102)[16]);assertEquals(0,input.poll(103)[4]);
    }
    @Test public void touchRequiresArmingAndPreservesTransitions(){
        TouchInput input=new TouchInput();assertFalse(input.arm());input.grant(true);assertTrue(input.arm());
        assertNull(TouchInput.map(0,0,100,100,160,90));int[] p=TouchInput.map(50,50,100,100,160,90);assertNotNull(p);
        input.press(p);input.up(p);assertEquals(1,input.poll(100)[2]);assertEquals(0,input.poll(101)[2]);input.release();assertFalse(input.isArmed());
        assertEquals(0,input.poll(102)[1]);input.grant(false);assertNull(input.poll(200));
    }
    @Test public void authenticatesAndDecodesDesktopFrames() {
        Bundle args=InstrumentationRegistry.getArguments();
        String address=args.getString("endpoint"),token=args.getString("token");
        assertNotNull(address);assertNotNull(token);
        byte[] host=Base64.decode(args.getString("hostCert"),Base64.DEFAULT);
        byte[] cert=Base64.decode(args.getString("viewerCert"),Base64.DEFAULT);
        byte[] key=Base64.decode(args.getString("viewerKey"),Base64.DEFAULT);
        AtomicInteger frames=new AtomicInteger(),audio=new AtomicInteger();AtomicBoolean stop=new AtomicBoolean();
        NativeClient.Callbacks cb=new NativeClient.Callbacks(){
            public void onStatus(String message){}
            public boolean isStopped(){return stop.get();}
            public boolean wantsControl(){return true;}
            public boolean wantsAudio(){return true;}
            public void onAudio(byte[] body){assertTrue(body.length>8);audio.incrementAndGet();if(frames.get()>=3)stop.set(true);}
            public void onControl(boolean granted){assertFalse("Linux test host must deny input",granted);}
            public void onFrame(byte[] data){
                Bitmap bitmap=Frames.decode(data);
                if(bitmap!=null){bitmap.recycle();if(frames.incrementAndGet()>=3&&audio.get()>0)stop.set(true);}
            }
        };
        String wrong=(token.charAt(0)=='a'?"b":"a")+token.substring(1);
        assertNotEquals(0,NativeClient.run(address,wrong,host,cert,key,cb));
        assertEquals(0,frames.get());
        assertEquals(0,NativeClient.run(address,token,host,cert,key,cb));
        assertTrue(frames.get()>=3);assertTrue(audio.get()>0);
    }
}
