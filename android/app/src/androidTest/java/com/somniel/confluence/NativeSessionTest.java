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
    @Test public void timestampedDesktopStreamDeliversBothTracks(){
        Bundle a=InstrumentationRegistry.getArguments();
        byte[] h=Base64.decode(a.getString("hostCert"),Base64.DEFAULT),c=Base64.decode(a.getString("viewerCert"),Base64.DEFAULT),k=Base64.decode(a.getString("viewerKey"),Base64.DEFAULT);
        AtomicInteger frames=new AtomicInteger(),audio=new AtomicInteger();AtomicBoolean stop=new AtomicBoolean();
        long deadline=android.os.SystemClock.elapsedRealtime()+12000;
        int code=NativeClient.run(a.getString("timedEndpoint"),a.getString("timedToken"),h,c,k,new NativeClient.Callbacks(){
            public boolean isStopped(){return stop.get()||android.os.SystemClock.elapsedRealtime()>=deadline;}
            public boolean wantsAudio(){return true;}
            public boolean wantsSync(){return true;}
            public void onStatus(String message){}
            public void onFrame(byte[] data){Bitmap b=Frames.decode(data);if(b!=null){b.recycle();frames.incrementAndGet();if(audio.get()>=3&&frames.get()>=3)stop.set(true);}}
            public void onAudio(byte[] body){assertTrue(body.length>8);assertFalse(body.length>=12&&body[8]=='C'&&body[9]=='F'&&body[10]=='A'&&body[11]=='2');audio.incrementAndGet();if(audio.get()>=3&&frames.get()>=3)stop.set(true);}
        });
        assertEquals(0,code);assertTrue(frames.get()>=3);assertTrue(audio.get()>=3);
    }
    @Test public void androidHostAuthenticatesAndStreams() throws Exception{
        Bundle a=InstrumentationRegistry.getArguments();
        byte[] hc=Base64.decode(a.getString("hostCert"),Base64.DEFAULT),hk=Base64.decode(a.getString("hostKey"),Base64.DEFAULT);
        byte[] vc=Base64.decode(a.getString("viewerCert"),Base64.DEFAULT),vk=Base64.decode(a.getString("viewerKey"),Base64.DEFAULT);
        Bitmap bitmap=Bitmap.createBitmap(160,90,Bitmap.Config.ARGB_8888);bitmap.eraseColor(0xff345678);
        java.io.ByteArrayOutputStream out=new java.io.ByteArrayOutputStream();bitmap.compress(Bitmap.CompressFormat.JPEG,65,out);bitmap.recycle();byte[] jpeg=out.toByteArray();
        AtomicBoolean stop=new AtomicBoolean(),viewerStop=new AtomicBoolean();
        java.util.concurrent.CountDownLatch ready=new java.util.concurrent.CountDownLatch(1);
        java.util.concurrent.atomic.AtomicReference<String> endpoint=new java.util.concurrent.atomic.AtomicReference<>(),token=new java.util.concurrent.atomic.AtomicReference<>();
        AtomicInteger hostResult=new AtomicInteger(-1),frames=new AtomicInteger();
        Thread host=new Thread(()->hostResult.set(NativeClient.host("127.0.0.1:0",hc,hk,vc,new NativeClient.HostCallbacks(){
            public boolean isStopped(){return stop.get();}
            public byte[] pollFrame(){try{Thread.sleep(25);}catch(InterruptedException ignored){}return jpeg;}
            public void onReady(String address,String secret){endpoint.set(address);token.set(secret);ready.countDown();}
            public void onStatus(String message){}
        })));host.start();
        try{
            assertTrue(ready.await(10,java.util.concurrent.TimeUnit.SECONDS));
            NativeClient.Callbacks cb=new NativeClient.Callbacks(){
                public boolean isStopped(){return viewerStop.get();}
                public boolean wantsControl(){return true;}
                public void onControl(boolean granted){assertFalse(granted);}
                public void onStatus(String s){}
                public void onFrame(byte[] data){Bitmap b=Frames.decode(data);if(b!=null){b.recycle();if(frames.incrementAndGet()>=3)viewerStop.set(true);}}
            };
            String secret=token.get();String wrong=(secret.charAt(0)=='a'?"b":"a")+secret.substring(1);
            assertNotEquals(0,NativeClient.run(endpoint.get(),wrong,hc,vc,vk,cb));assertEquals(0,frames.get());
            assertEquals(0,NativeClient.run(endpoint.get(),secret,hc,vc,vk,cb));assertTrue(frames.get()>=3);
        }finally{stop.set(true);host.join(10000);}
        assertFalse(host.isAlive());assertEquals(0,hostResult.get());
    }
    @Test public void cloudInvitationValidatesCertificateBeforeClaim() throws Exception {
        Bundle args=InstrumentationRegistry.getArguments();
        byte[] host=Base64.decode(args.getString("hostCert"),Base64.DEFAULT),local=Base64.decode(args.getString("viewerCert"),Base64.DEFAULT),key=Base64.decode(args.getString("viewerKey"),Base64.DEFAULT);
        CloudAccount.verifyLocal(local,key);
        String viewer="00000000-0000-4000-8000-000000000001",hid="00000000-0000-4000-8000-000000000002",iid="00000000-0000-4000-8000-000000000003";
        String fp=CloudAccount.fingerprint(host),vf=CloudAccount.fingerprint(local);
        AtomicInteger claims=new AtomicInteger();AtomicBoolean tamper=new AtomicBoolean(true);
        CloudAccount account=new CloudAccount((path,body,token)->{
            if(path.contains("grant_type=password"))return new org.json.JSONObject().put("access_token","test").put("refresh_token","refresh").put("expires_in",3600);
            assertEquals("test",token);
            if(path.endsWith("list_native_certificates"))return new org.json.JSONArray().put(CloudAccount.obj("id",viewer,"public_key_fingerprint",vf));
            if(path.endsWith("list_native_invites")){assertEquals(viewer,body.getString("p_viewer"));return new org.json.JSONArray().put(CloudAccount.obj("id",iid,"host_id",hid,"host_fingerprint",fp,"host_name","Test host"));}
            if(path.endsWith("read_native_certificate"))return new org.json.JSONArray().put(CloudAccount.obj("id",hid,"public_key_fingerprint",fp,"certificate_hex",CloudAccount.hex(tamper.get()?local:host)));
            if(path.endsWith("claim_native_invite")){
                claims.incrementAndGet();return new org.json.JSONArray().put(CloudAccount.obj("host_id",hid,"host_fingerprint",fp,"endpoint","192.168.1.2","pairing_token","aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa").put("port",45455));
            }
            throw new AssertionError("Unexpected route");
        });
        account.signIn("test@example.invalid","password");CloudAccount.Invite invitation=account.invitations(local).get(0);
        try{account.claim(invitation,local);fail("Tampered cert accepted");}catch(java.io.IOException expected){}
        assertEquals(0,claims.get());tamper.set(false);
        CloudAccount.Connection connection=account.claim(invitation,local);assertEquals("192.168.1.2:45455",connection.address);assertArrayEquals(host,connection.cert);assertEquals(1,claims.get());
        try{CloudAccount.endpoint("8.8.8.8",443);fail("Public endpoint accepted");}catch(java.io.IOException expected){}
    }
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
        frames.set(0);audio.set(0);stop.set(false);
        AtomicBoolean routed=new AtomicBoolean();
        NativeClient.Callbacks fallback=new NativeClient.Callbacks(){
            public boolean isStopped(){return stop.get();}
            public boolean wantsAudio(){return true;}
            public String relayMode(){return "auto";}
            public String relayAddress(){return args.getString("relayAddress");}
            public String relayKey(){return args.getString("relayKey");}
            public void onStatus(String message){if(message.startsWith("Connected via relay"))routed.set(true);}
            public void onAudio(byte[] body){audio.incrementAndGet();if(frames.get()>=3)stop.set(true);}
            public void onFrame(byte[] data){Bitmap b=Frames.decode(data);if(b!=null){b.recycle();if(frames.incrementAndGet()>=3&&audio.get()>0)stop.set(true);}}
        };
        assertEquals(0,NativeClient.run("127.0.0.1:1",token,host,cert,key,fallback));
        assertTrue(routed.get());assertTrue(frames.get()>=3);assertTrue(audio.get()>0);
    }
}
