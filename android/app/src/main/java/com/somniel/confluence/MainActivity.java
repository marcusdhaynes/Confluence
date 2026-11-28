package com.somniel.confluence;
import android.app.Activity;
import android.app.AlertDialog;
import android.os.Bundle;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.graphics.SurfaceTexture;
import android.view.TextureView;
import android.view.Surface;
import android.view.MotionEvent;
import android.os.SystemClock;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.net.Uri;
import android.text.InputType;
import android.view.View;
import android.view.WindowManager;
import android.widget.*;
import java.io.*;
import java.security.MessageDigest;
import java.util.Arrays;
import java.util.concurrent.atomic.*;

public final class MainActivity extends Activity {
    private EditText address,token,relayAddress,relayKey;private Spinner routeMode;private TextView status,hostLabel;private Button connect,disconnect,choose,identity;
    private ImageView screen;private TextureView video;private FrameLayout display;private CheckBox mutual,control,audio,gamepad,sync;private LinearLayout setup,root;private Button arm,fullscreen;private boolean immersive;private volatile SurfaceTexture texture;
    private byte[] hostCert;private Session active;private File certFile,keyFile;
    private final CloudAccount account=new CloudAccount();private boolean cloudBusy,destroyed;private long cloudUntil;private Button cloud;private ScrollView scroll;
    private static final int OPEN=11,EXPORT=12;
    private TextView text(String s){TextView t=new TextView(this);t.setText(s);t.setTextColor(Color.WHITE);return t;}
    private Button button(String title,Runnable action){Button b=new Button(this);b.setText(title);b.setOnClickListener(v->action.run());return b;}
    private EditText input(String hint,boolean secret){EditText e=new EditText(this);e.setHint(hint);e.setSingleLine(true);e.setInputType(InputType.TYPE_CLASS_TEXT|(secret?InputType.TYPE_TEXT_VARIATION_PASSWORD:InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS));e.setSaveEnabled(false);return e;}
    @Override public void onCreate(Bundle state){
        super.onCreate(state);getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        certFile=new File(getNoBackupFilesDir(),"viewer-cert.der");keyFile=new File(getNoBackupFilesDir(),"viewer-key.der");
        root=new LinearLayout(this);root.setOrientation(LinearLayout.VERTICAL);root.setPadding(20,16,20,16);root.setBackgroundColor(0xff101a26);
        TextView title=text("CONFLUENCE");title.setTextSize(26);root.addView(title);
        status=text("Native Android preview · H.264 / MJPEG");root.addView(status);
        setup=new LinearLayout(this);setup.setOrientation(LinearLayout.VERTICAL);
        scroll=new ScrollView(this);scroll.addView(setup);root.addView(scroll,new LinearLayout.LayoutParams(-1,0,3));
        address=input("Host IPv4:port",false);token=input("64-character pairing token",true);
        cloud=button("Cloud devices / invitations",this::cloudMenu);setup.addView(cloud);
        setup.addView(button("Host Android screen",()->startActivity(new Intent(this,HostActivity.class))));
        setup.addView(address);setup.addView(token);
        choose=button("Choose trusted host certificate (.der)",()->pick(false));setup.addView(choose);
        hostLabel=text("No trusted host certificate selected");setup.addView(hostLabel);
        mutual=new CheckBox(this);mutual.setText("Use my approved device identity");setup.addView(mutual);
        identity=button("Create / Export my public certificate",this::exportIdentity);setup.addView(identity);
        control=new CheckBox(this);control.setText("Request touch / physical keyboard control (Windows host)");setup.addView(control);
        gamepad=new CheckBox(this);gamepad.setText("Request controller (requires host virtual gamepad driver)");setup.addView(gamepad);
        audio=new CheckBox(this);audio.setText("Receive host audio");setup.addView(audio);
        sync=new CheckBox(this);sync.setText("Timestamped A/V (match desktop host)");setup.addView(sync);
        sync.setOnCheckedChangeListener((v,on)->{if(on)audio.setChecked(true);});audio.setOnCheckedChangeListener((v,on)->{if(!on)sync.setChecked(false);});
        routeMode=new Spinner(this);routeMode.setAdapter(new ArrayAdapter<String>(this,android.R.layout.simple_spinner_dropdown_item,new String[]{"Direct","Auto (direct then relay)","Relay only"}));setup.addView(routeMode);
        relayAddress=input("Authorized relay IPv4:port",false);relayKey=input("Private viewer relay key (64 hex)",true);setup.addView(relayAddress);setup.addView(relayKey);
        setup.addView(text("Relay requires an operator-configured relay, fresh viewer key, mutual TLS and view-only mode."));
        setup.addView(text("Host: independent H.264 or MJPEG, recovery enabled. Match timestamped A/V on both peers. For mutual TLS, approve this device's exported public certificate."));
        connect=button("Connect",this::confirm);setup.addView(connect);
        disconnect=button("Disconnect",this::stop);root.addView(disconnect);disconnect.setEnabled(false);
        screen=new ImageView(this);screen.setScaleType(ImageView.ScaleType.FIT_CENTER);screen.setBackgroundColor(Color.BLACK);
        display=new FrameLayout(this);display.setBackgroundColor(Color.BLACK);
        display.addView(screen,new FrameLayout.LayoutParams(-1,-1));
        video=new TextureView(this);video.setSurfaceTextureListener(new TextureView.SurfaceTextureListener(){
            public void onSurfaceTextureAvailable(SurfaceTexture s,int w,int h){texture=s;}
            public void onSurfaceTextureSizeChanged(SurfaceTexture s,int w,int h){resizeVideo();}
            public boolean onSurfaceTextureDestroyed(SurfaceTexture s){texture=null;stop();return true;}
            public void onSurfaceTextureUpdated(SurfaceTexture s){}
        });
        display.addView(video,new FrameLayout.LayoutParams(-1,-1,android.view.Gravity.CENTER));video.setAlpha(0f);
        display.setOnTouchListener((v,e)->touch(e));
        display.addOnLayoutChangeListener((v,l,t,r,b,ol,ot,or,ob)->resizeVideo());
        root.addView(display,new LinearLayout.LayoutParams(-1,0,1));
        arm=button("Arm touch",()->{Session s=active;if(s!=null&&s.fresh()&&s.input.arm()){arm.setText("Release touch");}else if(s!=null){s.input.release();arm.setText("Arm touch");}});
        arm.setOnClickListener(v->{Session s=active;if(s==null)return;if(s.input.isArmed()){s.input.release();arm.setText("Arm touch");}else if(s.fresh()&&s.input.arm())arm.setText("Release touch");});
        arm.setEnabled(false);root.addView(arm);
        fullscreen=button("Fullscreen",this::toggleFullscreen);root.addView(fullscreen);fullscreen.setEnabled(false);
        setContentView(root);
    }
    private static byte[] bounded(InputStream in)throws IOException{
        try(InputStream source=in;ByteArrayOutputStream out=new ByteArrayOutputStream()){
            if(source==null)throw new IOException("File unavailable");
            byte[] buf=new byte[4096];int n;
            while((n=source.read(buf))!=-1){if(out.size()+n>65536)throw new IOException("Certificate exceeds 64 KiB");out.write(buf,0,n);}
            byte[] result=out.toByteArray();if(result.length==0||result[0]!=0x30)throw new IOException("Expected DER identity");return result;
        }
    }
    private static String fingerprint(byte[] data)throws Exception{
        byte[] hash=MessageDigest.getInstance("SHA-256").digest(data);StringBuilder b=new StringBuilder();
        for(byte x:hash)b.append(String.format(java.util.Locale.ROOT,"%02x",x&255));return b.toString();
    }
    private void pick(boolean export){
        Intent i=new Intent(export?Intent.ACTION_CREATE_DOCUMENT:Intent.ACTION_OPEN_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE);i.setType("application/octet-stream");
        if(export)i.putExtra(Intent.EXTRA_TITLE,"confluence-android-public.der");
        startActivityForResult(i,export?EXPORT:OPEN);
    }
    private byte[] localCert()throws Exception{
        if(!certFile.isFile()&&!keyFile.isFile()&&NativeClient.generate(certFile.getAbsolutePath(),keyFile.getAbsolutePath())!=0)throw new IOException("Identity creation failed");
        if(!certFile.isFile()||!keyFile.isFile())throw new IOException("Incomplete local identity");
        return bounded(new FileInputStream(certFile));
    }
    interface Work<T>{T run()throws Exception;}
    interface Result<T>{void accept(T result);}
    private <T> void cloudWork(Work<T> work,Result<T> result){
        if(cloudBusy||active!=null||destroyed)return;cloudBusy=true;cloud.setEnabled(false);connect.setEnabled(false);status.setText("Contacting Confluence account…");
        new Thread(()->{
            T value=null;String error=null;
            try{value=work.run();}catch(Exception e){error="Account operation failed. Check sign-in, identity, network and invitation validity.";}
            final T v=value;final String problem=error;
            runOnUiThread(()->{cloudBusy=false;if(destroyed){account.clear();return;}cloud.setEnabled(true);connect.setEnabled(true);
                if(problem!=null)status.setText(problem);else result.accept(v);});
        },"confluence-cloud").start();
    }
    private void cloudMenu(){
        if(!account.signedIn()){
            LinearLayout fields=new LinearLayout(this);fields.setOrientation(LinearLayout.VERTICAL);
            EditText email=input("Account email",false),password=input("Password",true);fields.addView(email);fields.addView(password);
            new AlertDialog.Builder(this).setTitle("Confluence account").setView(fields).setNegativeButton("Cancel",null)
                .setPositiveButton("Sign in",(d,w)->{String e=email.getText().toString(),p=password.getText().toString();password.setText("");
                    clearLoaded();cloudWork(()->{account.signIn(e,p);return true;},v->{status.setText("Signed in");cloudMenu();});}).show();
            return;
        }
        new AlertDialog.Builder(this).setTitle("Cloud devices").setItems(new String[]{"Register this phone","Find host invitations","Sign out"},(d,w)->{
            if(w==0){
                EditText name=input("Device name",false);name.setText("Android");
                new AlertDialog.Builder(this).setTitle("Register public certificate only").setMessage("Private key stays on this phone. Host must explicitly approve this identity.").setView(name).setNegativeButton("Cancel",null)
                    .setPositiveButton("Register",(dd,ww)->{String label=name.getText().toString();cloudWork(()->{byte[] cert=localCert(),key=bounded(new FileInputStream(keyFile));
                        try{return account.register(label,cert,key);}finally{Arrays.fill(key,(byte)0);}},v->{mutual.setChecked(true);status.setText("Phone registered. Approve it on the desktop host.");});}).show();
            }else if(w==1){
                clearLoaded();cloudWork(()->account.invitations(localCert()),invites->{
                    if(invites.isEmpty()){status.setText("No active invitations. Ask host to publish one.");return;}
                    String[] labels=invites.stream().map(Object::toString).toArray(String[]::new);
                    new AlertDialog.Builder(this).setTitle("Choose host invitation").setItems(labels,(dd,ww)->approveInvite(invites.get(ww))).show();
                });
            }else{clearLoaded();cloudWork(()->{account.signOut();return true;},v->status.setText("Signed out"));}
        }).show();
    }
    private void approveInvite(CloudAccount.Invite invite){
        new AlertDialog.Builder(this).setTitle("Confirm host fingerprint").setMessage("Confirm independently before claiming this one-time invitation:\n\n"+invite.fp)
            .setNegativeButton("Cancel",null).setPositiveButton("Claim",(d,w)->cloudWork(()->account.claim(invite,localCert()),c->{
                hostCert=c.cert;hostLabel.setText("SHA-256: "+invite.fp);address.setText(c.address);token.setText(c.token);mutual.setChecked(true);
                cloudUntil=SystemClock.elapsedRealtime()+20000;status.setText("Invitation loaded. Connect immediately.");
                long until=cloudUntil;token.postDelayed(()->{if(cloudUntil==until){clearLoaded();status.setText("Invitation cleared; request another if needed.");}},20000);
            })).show();
    }
    @Override protected void onDestroy(){destroyed=true;if(!cloudBusy)account.clear();super.onDestroy();}
    private void exportIdentity(){
        try{
            if(!certFile.isFile()&&!keyFile.isFile()&&NativeClient.generate(certFile.getAbsolutePath(),keyFile.getAbsolutePath())!=0)throw new IOException("Identity creation failed");
            if(!certFile.isFile()||!keyFile.isFile())throw new IOException("Incomplete local identity; clear app data to reset");
            pick(true);
        }catch(Exception e){status.setText(e.getMessage());}
    }
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(result!=RESULT_OK||data==null||data.getData()==null)return;
        Uri uri=data.getData();
        try{
            if(request==OPEN){clearLoaded();hostCert=bounded(getContentResolver().openInputStream(uri));hostLabel.setText("SHA-256: "+fingerprint(hostCert));}
            else if(request==EXPORT){try(OutputStream out=getContentResolver().openOutputStream(uri,"w")){if(out==null)throw new IOException("Export unavailable");out.write(bounded(new FileInputStream(certFile)));}status.setText("Public certificate exported. Private key remains in app storage.");}
        }catch(Exception e){status.setText(e.getMessage());}
    }
    private void clearLoaded(){if(cloudUntil!=0){cloudUntil=0;token.setText("");hostCert=null;hostLabel.setText("No trusted host certificate selected");}}
    private void confirm(){
        if(active!=null||cloudBusy)return;
        if(cloudUntil!=0&&SystemClock.elapsedRealtime()>=cloudUntil){clearLoaded();status.setText("Invitation expired locally; request a fresh invitation");return;}
        String endpoint=address.getText().toString().trim(),secret=token.getText().toString().trim();
        if(texture==null){status.setText("Video surface not ready");return;}
        final int routing=routeMode.getSelectedItemPosition();final String remote=relayAddress.getText().toString().trim(),relaySecret=relayKey.getText().toString().trim();
        final long inviteDeadline=cloudUntil;final byte[] approvedPin=hostCert==null?null:hostCert.clone();
        if(routing!=0&&(!mutual.isChecked()||control.isChecked()||gamepad.isChecked()||!relaySecret.matches("[a-fA-F0-9]{64}")||remote.isEmpty())){status.setText("Relay requires approved mutual TLS, view-only mode, endpoint and fresh viewer key");return;}
        if(hostCert==null||!secret.matches("[a-fA-F0-9]{64}")){status.setText("Select a host certificate and enter the pairing token");return;}
        try{
            byte[] cert=mutual.isChecked()?bounded(new FileInputStream(certFile)):new byte[0];
            byte[] key=mutual.isChecked()?bounded(new FileInputStream(keyFile)):new byte[0];
            new AlertDialog.Builder(this).setTitle("Verify host identity").setMessage("Confirm this SHA-256 fingerprint independently before connecting:\n\n"+fingerprint(hostCert))
                .setNegativeButton("Cancel",(d,w)->Arrays.fill(key,(byte)0))
                .setOnCancelListener(d->Arrays.fill(key,(byte)0))
                .setPositiveButton("Connect",(d,w)->{if(inviteDeadline!=0&&(cloudUntil!=inviteDeadline||SystemClock.elapsedRealtime()>=inviteDeadline)){Arrays.fill(key,(byte)0);clearLoaded();return;}token.setText("");relayKey.setText("");cloudUntil=0;start(endpoint,secret,approvedPin,cert,key,routing,remote,relaySecret);}).show();
        }catch(Exception e){status.setText(e.getMessage());}
    }
    private void start(String endpoint,String secret,byte[] pin,byte[] cert,byte[] key,int routing,String remote,String relaySecret){
        if(active!=null){Arrays.fill(key,(byte)0);return;}
        Session s=new Session(control.isChecked()||gamepad.isChecked(),gamepad.isChecked(),sync.isChecked());active=s;scroll.setVisibility(View.GONE);disconnect.setEnabled(true);fullscreen.setEnabled(true);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        if(audio.isChecked())s.audio=new OpusAudio(s.timed,s::fresh,message->runOnUiThread(()->{if(active==s)status.setText(message);}));
        Surface surface=new Surface(texture);
        Thread decoder=new Thread(()->{
            AvcDecoder avc=new AvcDecoder(surface,new AvcDecoder.Listener(){
                public void format(int w,int h,boolean hardware){s.width=w;s.height=h;s.input.release();runOnUiThread(()->{if(active==s){video.setAlpha(1f);screen.setVisibility(View.INVISIBLE);resizeVideo();status.setText(hardware?"H.264 hardware decoder":"H.264 software decoder");arm.setText("Arm touch");}});}
                public void presented(){s.lastFrame=SystemClock.elapsedRealtime();}
            });
            int mode=0;
            try{while(!s.stop.get()){
                byte[] data=s.encoded.getAndSet(null);
                if(data==null){if(mode==2)avc.drain();try{Thread.sleep(5);}catch(InterruptedException e){break;}continue;}
                boolean jpeg=data.length>=4&&(data[0]&255)==255&&(data[1]&255)==216;
                int next=jpeg?1:2;if(mode!=0&&mode!=next)throw new IOException("Codec changed; reconnect");mode=next;
                if(jpeg){
                    Bitmap bitmap=Frames.decode(data);
                    if(bitmap!=null){s.width=bitmap.getWidth();s.height=bitmap.getHeight();Bitmap previous=s.decoded.getAndSet(bitmap);if(previous!=null)previous.recycle();postFrame(s);}
                }else avc.feed(data);
            }}catch(Exception e){s.stop.set(true);runOnUiThread(()->{if(active==s)status.setText("Video decoder failed; reconnect with compatible encoder");});}
            finally{avc.close();surface.release();}
        },"confluence-decode");decoder.start();
        new Thread(()->{
            try{NativeClient.run(endpoint,secret,pin,cert,key,new NativeClient.Callbacks(){
                public boolean isStopped(){return s.stop.get()||s.input.isUnsafe();}
                public boolean wantsControl(){return s.requestControl;}
                public boolean wantsGamepad(){return s.requestGamepad;}
                public boolean wantsAudio(){return s.audio!=null;}
                public boolean wantsSync(){return s.timed;}
                public String relayMode(){return routing==1?"auto":routing==2?"relay-only":"direct";}
                public String relayAddress(){return remote;}
                public String relayKey(){return relaySecret;}
                public void onAudio(byte[] body){if(s.audio!=null)s.audio.push(body);}
                public void onControl(boolean granted){s.input.grant(granted);runOnUiThread(()->{if(active==s){arm.setEnabled(granted);arm.setText("Arm touch");}});}
                public byte[] pollInput(){if(!s.fresh())s.input.release();return s.input.poll(SystemClock.elapsedRealtime());}
                public void onFrame(byte[] data){if(!s.stop.get())s.encoded.set(data);}
                public void onStatus(String message){if(message.startsWith("Reconnecting")){s.lastFrame=0;s.encoded.set(null);s.input.release();if(s.audio!=null)s.audio.reset();}runOnUiThread(()->{if(active==s)status.setText(message);});}
            });}catch(Throwable e){runOnUiThread(()->{if(active==s)status.setText("Native client unavailable");});}
            finally{
                Arrays.fill(key,(byte)0);s.stop.set(true);if(s.audio!=null)s.audio.close();decoder.interrupt();
                try{decoder.join(1500);}catch(InterruptedException ignored){}
                Bitmap b=s.decoded.getAndSet(null);if(b!=null)b.recycle();
                runOnUiThread(()->{if(active==s){active=null;scroll.setVisibility(View.VISIBLE);disconnect.setEnabled(false);arm.setEnabled(false);fullscreen.setEnabled(false);if(immersive)toggleFullscreen();screen.setVisibility(View.VISIBLE);screen.setImageDrawable(null);video.setAlpha(0f);getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);}});
            }
        },"confluence-quic").start();
    }
    private void postFrame(Session s){
        if(!s.posted.compareAndSet(false,true))return;
        runOnUiThread(()->{
            Bitmap image=s.decoded.getAndSet(null);
            if(image!=null){if(active==s&&!s.stop.get()){screen.setImageBitmap(image);s.lastFrame=SystemClock.elapsedRealtime();}else image.recycle();}
            s.posted.set(false);
            if(s.decoded.get()!=null&&!s.stop.get())postFrame(s);
        });
    }
    private void resizeVideo(){
        Session s=active;if(s==null||s.width<1||s.height<1||display.getWidth()<1||display.getHeight()<1)return;
        double factor=Math.min((double)display.getWidth()/s.width,(double)display.getHeight()/s.height);
        int w=Math.max(1,(int)(s.width*factor)),h=Math.max(1,(int)(s.height*factor));
        android.view.ViewGroup.LayoutParams p=video.getLayoutParams();if(p.width!=w||p.height!=h){p.width=w;p.height=h;video.setLayoutParams(p);s.input.release();arm.setText("Arm touch");}
    }
    private boolean touch(MotionEvent e){
        Session s=active;if(s==null||!s.input.isArmed()||!s.fresh())return false;
        if(e.getPointerCount()!=1){s.input.release();arm.setText("Arm touch");return true;}
        int[] point=TouchInput.map(e.getX(),e.getY(),display.getWidth(),display.getHeight(),s.width,s.height);
        switch(e.getActionMasked()){
            case MotionEvent.ACTION_DOWN:s.input.press(point);break;
            case MotionEvent.ACTION_MOVE:s.input.move(point);break;
            case MotionEvent.ACTION_UP:s.input.up(point);break;
            case MotionEvent.ACTION_CANCEL:s.input.release();arm.setText("Arm touch");break;
        }
        return true;
    }
    private void toggleFullscreen(){
        immersive=!immersive;fullscreen.setText(immersive?"Exit fullscreen":"Fullscreen");
        if(active!=null)active.input.release();arm.setText("Arm touch");
        if(android.os.Build.VERSION.SDK_INT>=30){
            WindowInsetsController c=getWindow().getInsetsController();if(c!=null){if(immersive){c.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);c.hide(WindowInsets.Type.systemBars());}else c.show(WindowInsets.Type.systemBars());}
        }else getWindow().getDecorView().setSystemUiVisibility(immersive?5894:0);
        root.setPadding(immersive?0:20,immersive?0:16,immersive?0:20,immersive?0:16);
    }
    @Override public boolean dispatchKeyEvent(android.view.KeyEvent event){
        Session s=active;int code=event.getKeyCode();
        if(s!=null&&s.fresh()&&hasWindowFocus()){
            boolean down=event.getAction()==android.view.KeyEvent.ACTION_DOWN;
            if(code==android.view.KeyEvent.KEYCODE_ESCAPE){s.input.release();arm.setText("Arm touch");return true;}
            if(s.requestGamepad&&(event.getSource()&android.view.InputDevice.SOURCE_GAMEPAD)==android.view.InputDevice.SOURCE_GAMEPAD&&s.input.padKey(code,down))return true;
            if(s.input.key(code,down))return true;
        }
        return super.dispatchKeyEvent(event);
    }
    @Override public boolean onGenericMotionEvent(MotionEvent event){
        Session s=active;
        if(s!=null&&s.requestGamepad&&s.fresh()&&hasWindowFocus()&&(event.getSource()&android.view.InputDevice.SOURCE_JOYSTICK)==android.view.InputDevice.SOURCE_JOYSTICK){
            s.input.axes(event.getAxisValue(MotionEvent.AXIS_X),event.getAxisValue(MotionEvent.AXIS_Y),event.getAxisValue(MotionEvent.AXIS_Z),event.getAxisValue(MotionEvent.AXIS_RZ),
                Math.max(event.getAxisValue(MotionEvent.AXIS_LTRIGGER),event.getAxisValue(MotionEvent.AXIS_BRAKE)),
                Math.max(event.getAxisValue(MotionEvent.AXIS_RTRIGGER),event.getAxisValue(MotionEvent.AXIS_GAS)),event.getAxisValue(MotionEvent.AXIS_HAT_X),event.getAxisValue(MotionEvent.AXIS_HAT_Y));return true;
        }
        return super.onGenericMotionEvent(event);
    }
    @Override public void onWindowFocusChanged(boolean focused){super.onWindowFocusChanged(focused);if(!focused&&active!=null){active.input.release();arm.setText("Arm touch");}}
    private void stop(){if(active!=null){active.input.release();active.stop.set(true);status.setText("Disconnecting…");disconnect.setEnabled(false);screen.setImageDrawable(null);}}
    @Override protected void onStop(){stop();clearLoaded();relayKey.setText("");super.onStop();}
    private static final class Session{
        final AtomicBoolean stop=new AtomicBoolean(),posted=new AtomicBoolean();
        final AtomicReference<byte[]> encoded=new AtomicReference<>();
        final AtomicReference<Bitmap> decoded=new AtomicReference<>();
        final TouchInput input;final boolean requestControl,requestGamepad,timed;volatile int width,height;volatile long lastFrame;OpusAudio audio;
        Session(boolean control,boolean pad,boolean timed){requestControl=control;requestGamepad=pad;this.timed=timed;input=new TouchInput(pad);}
        boolean fresh(){return lastFrame>0&&SystemClock.elapsedRealtime()-lastFrame<500;}
    }
}
