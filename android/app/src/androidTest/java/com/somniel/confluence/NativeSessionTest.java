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
        AtomicInteger frames=new AtomicInteger();AtomicBoolean stop=new AtomicBoolean();
        NativeClient.Callbacks cb=new NativeClient.Callbacks(){
            public void onStatus(String message){}
            public boolean isStopped(){return stop.get();}
            public boolean wantsControl(){return true;}
            public void onControl(boolean granted){assertFalse("Linux test host must deny input",granted);}
            public void onFrame(byte[] data){
                Bitmap bitmap=Frames.decode(data);
                if(bitmap!=null){bitmap.recycle();if(frames.incrementAndGet()>=3)stop.set(true);}
            }
        };
        String wrong=(token.charAt(0)=='a'?"b":"a")+token.substring(1);
        assertNotEquals(0,NativeClient.run(address,wrong,host,cert,key,cb));
        assertEquals(0,frames.get());
        assertEquals(0,NativeClient.run(address,token,host,cert,key,cb));
        assertTrue(frames.get()>=3);
    }
}
