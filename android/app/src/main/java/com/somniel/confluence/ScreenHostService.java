package com.somniel.confluence;
import android.app.*;
import android.content.*;
import android.content.pm.ServiceInfo;
import android.graphics.*;
import android.hardware.display.*;
import android.media.*;
import android.media.projection.*;
import android.os.*;
import android.util.DisplayMetrics;
import java.io.*;
import java.util.Arrays;
import java.util.concurrent.atomic.*;

public final class ScreenHostService extends Service {
    static volatile boolean running;
    static volatile String status="Not hosting",endpoint="",token="";
    private final AtomicBoolean stop=new AtomicBoolean();
    private final AtomicReference<byte[]> latest=new AtomicReference<>();
    private final Handler main=new Handler(Looper.getMainLooper());
    private HandlerThread captureThread;private ImageReader reader;private VirtualDisplay display;private MediaProjection projection;
    private Thread network;private long lastCapture;
    private static final String CHANNEL="confluence-sharing";
    @Override public IBinder onBind(Intent i){return null;}
    private Notification notification(){
        NotificationManager manager=getSystemService(NotificationManager.class);
        manager.createNotificationChannel(new NotificationChannel(CHANNEL,"Screen sharing",NotificationManager.IMPORTANCE_LOW));
        PendingIntent halt=PendingIntent.getService(this,1,new Intent(this,ScreenHostService.class).setAction("STOP"),PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);
        PendingIntent open=PendingIntent.getActivity(this,2,new Intent(this,HostActivity.class),PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);
        return new Notification.Builder(this,CHANNEL).setSmallIcon(android.R.drawable.ic_menu_camera).setContentTitle("Confluence is sharing your screen")
            .setContentText("One approved viewer · tap Stop to end sharing").setOngoing(true).setContentIntent(open)
            .addAction(new Notification.Action.Builder(null,"Stop",halt).build()).build();
    }
    @Override public int onStartCommand(Intent intent,int flags,int id){
        if(intent==null||"STOP".equals(intent.getAction())){stopSelf();return START_NOT_STICKY;}
        if(running)return START_NOT_STICKY;
        running=true;status="Starting approved screen sharing";endpoint="";token="";
        try{
            if(Build.VERSION.SDK_INT>=29)startForeground(71,notification(),ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION);
            else startForeground(71,notification());
            byte[] viewer=intent.getByteArrayExtra("viewer");String bind=intent.getStringExtra("bind");
            if(viewer==null||bind==null||intent.getIntExtra("result",0)!=Activity.RESULT_OK)throw new IOException("Consent missing");
            Intent data=Build.VERSION.SDK_INT>=33?intent.getParcelableExtra("projection",Intent.class):intent.getParcelableExtra("projection");
            if(data==null)throw new IOException("Consent missing");
            CloudAccount.certificate(viewer);
            byte[] cert=HostActivity.read(new FileInputStream(new File(getNoBackupFilesDir(),"viewer-cert.der")));
            byte[] key=HostActivity.read(new FileInputStream(new File(getNoBackupFilesDir(),"viewer-key.der")));
            try{
                CloudAccount.verifyLocal(cert,key);
                projection=getSystemService(MediaProjectionManager.class).getMediaProjection(Activity.RESULT_OK,data);
                if(projection==null)throw new IOException("Screen permission unavailable");
                projection.registerCallback(new MediaProjection.Callback(){public void onStop(){stopSelf();}},main);
                DisplayMetrics dm=getResources().getDisplayMetrics();double scale=Math.min(1,960.0/Math.max(dm.widthPixels,dm.heightPixels));
                int w=Math.max(2,((int)(dm.widthPixels*scale))&~1),h=Math.max(2,((int)(dm.heightPixels*scale))&~1);
                captureThread=new HandlerThread("confluence-screen");captureThread.start();
                Handler handler=new Handler(captureThread.getLooper());
                reader=ImageReader.newInstance(w,h,PixelFormat.RGBA_8888,2);
                reader.setOnImageAvailableListener(r->capture(r,w,h),handler);
                display=projection.createVirtualDisplay("Confluence",w,h,dm.densityDpi,DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,reader.getSurface(),null,handler);
                if(display==null)throw new IOException("Virtual display unavailable");
                network=new Thread(()->{
                    try{NativeClient.host(bind,cert,key,viewer,new NativeClient.HostCallbacks(){
                        public boolean isStopped(){return stop.get();}
                        public byte[] pollFrame(){return latest.getAndSet(null);}
                        public void onReady(String address,String secret){if(!stop.get()){endpoint=address;token=secret;status="Waiting for approved viewer (60 seconds)";}}
                        public void onStatus(String s){if(!stop.get())status=s;}
                    });}catch(Throwable e){status="Native host unavailable";}
                    finally{Arrays.fill(key,(byte)0);main.post(()->stopSelf());}
                },"confluence-host");network.start();
            }catch(Exception|LinkageError e){Arrays.fill(key,(byte)0);throw e;}
        }catch(Exception|LinkageError e){status="Screen hosting could not start";stopSelf();}
        return START_NOT_STICKY;
    }
    private void capture(ImageReader source,int w,int h){
        try(Image image=source.acquireLatestImage()){
            if(image==null||stop.get())return;
            long now=SystemClock.elapsedRealtime();if(now-lastCapture<66)return;lastCapture=now;
            Image.Plane plane=image.getPlanes()[0];
            int pixel=plane.getPixelStride(),row=plane.getRowStride();
            if(pixel!=4||row<w*4||row%4!=0||row/4>w+1024)return;
            int padded=row/4;java.nio.ByteBuffer src=plane.getBuffer();
            // Last row need not include stride padding; copy valid pixels only.
            int[] pixels=new int[w*h];int start=src.position();
            for(int y=0;y<h;y++)for(int x=0;x<w;x++){
                int at=start+y*row+x*4;if(at+3>=src.limit())return;
                pixels[y*w+x]=0xff000000|((src.get(at)&255)<<16)|((src.get(at+1)&255)<<8)|(src.get(at+2)&255);
            }
            Bitmap bitmap=Bitmap.createBitmap(pixels,w,h,Bitmap.Config.ARGB_8888);
            try(ByteArrayOutputStream out=new ByteArrayOutputStream()){
                if(bitmap.compress(Bitmap.CompressFormat.JPEG,65,out)&&out.size()<=2048000&&!stop.get())latest.set(out.toByteArray());
            }finally{bitmap.recycle();}
        }catch(Exception e){if(!stop.get()){status="Screen capture ended";main.post(()->stopSelf());}}
    }
    @Override public void onTaskRemoved(Intent root){stopSelf();super.onTaskRemoved(root);}
    @Override public void onDestroy(){
        stop.set(true);latest.set(null);endpoint="";token="";
        if(display!=null){display.release();display=null;}
        if(projection!=null){projection.stop();projection=null;}
        if(reader!=null){reader.setOnImageAvailableListener(null,null);reader.close();reader=null;}
        if(captureThread!=null){captureThread.quitSafely();captureThread=null;}
        stopForeground(STOP_FOREGROUND_REMOVE);running=false;
        if(!status.contains("failed")&&!status.contains("could not"))status="Hosting stopped";
        super.onDestroy();
    }
}
