package com.somniel.confluence;
import android.app.Activity;
import android.app.AlertDialog;
import android.os.Bundle;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Color;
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
    private EditText address,token;private TextView status,hostLabel;private Button connect,disconnect,choose,identity;
    private ImageView screen;private CheckBox mutual;private LinearLayout setup;
    private byte[] hostCert;private Session active;private File certFile,keyFile;
    private static final int OPEN=11,EXPORT=12;
    private TextView text(String s){TextView t=new TextView(this);t.setText(s);t.setTextColor(Color.WHITE);return t;}
    private Button button(String title,Runnable action){Button b=new Button(this);b.setText(title);b.setOnClickListener(v->action.run());return b;}
    private EditText input(String hint,boolean secret){EditText e=new EditText(this);e.setHint(hint);e.setSingleLine(true);e.setInputType(InputType.TYPE_CLASS_TEXT|(secret?InputType.TYPE_TEXT_VARIATION_PASSWORD:InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS));e.setSaveEnabled(false);return e;}
    @Override public void onCreate(Bundle state){
        super.onCreate(state);getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        certFile=new File(getNoBackupFilesDir(),"viewer-cert.der");keyFile=new File(getNoBackupFilesDir(),"viewer-key.der");
        LinearLayout root=new LinearLayout(this);root.setOrientation(LinearLayout.VERTICAL);root.setPadding(20,16,20,16);root.setBackgroundColor(0xff101a26);
        TextView title=text("CONFLUENCE");title.setTextSize(26);root.addView(title);
        status=text("Native Android preview · MJPEG view only");root.addView(status);
        setup=new LinearLayout(this);setup.setOrientation(LinearLayout.VERTICAL);
        ScrollView scroll=new ScrollView(this);scroll.addView(setup);root.addView(scroll,new LinearLayout.LayoutParams(-1,-2));
        address=input("Host IPv4:port",false);token=input("64-character pairing token",true);
        setup.addView(address);setup.addView(token);
        choose=button("Choose trusted host certificate (.der)",()->pick(false));setup.addView(choose);
        hostLabel=text("No trusted host certificate selected");setup.addView(hostLabel);
        mutual=new CheckBox(this);mutual.setText("Use my approved device identity");setup.addView(mutual);
        identity=button("Create / Export my public certificate",this::exportIdentity);setup.addView(identity);
        setup.addView(text("Host: MJPEG encoder, recovery enabled, timestamped A/V disabled. For mutual TLS, approve this device's exported public certificate."));
        connect=button("Connect",this::confirm);setup.addView(connect);
        disconnect=button("Disconnect",this::stop);root.addView(disconnect);disconnect.setEnabled(false);
        screen=new ImageView(this);screen.setScaleType(ImageView.ScaleType.FIT_CENTER);screen.setBackgroundColor(Color.BLACK);
        root.addView(screen,new LinearLayout.LayoutParams(-1,0,1));setContentView(root);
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
            if(request==OPEN){hostCert=bounded(getContentResolver().openInputStream(uri));hostLabel.setText("SHA-256: "+fingerprint(hostCert));}
            else if(request==EXPORT){try(OutputStream out=getContentResolver().openOutputStream(uri,"w")){if(out==null)throw new IOException("Export unavailable");out.write(bounded(new FileInputStream(certFile)));}status.setText("Public certificate exported. Private key remains in app storage.");}
        }catch(Exception e){status.setText(e.getMessage());}
    }
    private void confirm(){
        if(active!=null)return;
        String endpoint=address.getText().toString().trim(),secret=token.getText().toString().trim();
        if(hostCert==null||!secret.matches("[a-fA-F0-9]{64}")){status.setText("Select a host certificate and enter the pairing token");return;}
        try{
            byte[] cert=mutual.isChecked()?bounded(new FileInputStream(certFile)):new byte[0];
            byte[] key=mutual.isChecked()?bounded(new FileInputStream(keyFile)):new byte[0];
            new AlertDialog.Builder(this).setTitle("Verify host identity").setMessage("Confirm this SHA-256 fingerprint independently before connecting:\n\n"+fingerprint(hostCert))
                .setNegativeButton("Cancel",(d,w)->Arrays.fill(key,(byte)0))
                .setOnCancelListener(d->Arrays.fill(key,(byte)0))
                .setPositiveButton("Connect",(d,w)->{token.setText("");start(endpoint,secret,hostCert.clone(),cert,key);}).show();
        }catch(Exception e){status.setText(e.getMessage());}
    }
    private void start(String endpoint,String secret,byte[] pin,byte[] cert,byte[] key){
        if(active!=null){Arrays.fill(key,(byte)0);return;}
        Session s=new Session();active=s;setup.setVisibility(View.GONE);disconnect.setEnabled(true);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        Thread decoder=new Thread(()->{
            while(!s.stop.get()){
                byte[] data=s.encoded.getAndSet(null);
                if(data==null){try{Thread.sleep(5);}catch(InterruptedException e){break;}continue;}
                Bitmap bitmap=Frames.decode(data);
                if(bitmap!=null){Bitmap previous=s.decoded.getAndSet(bitmap);if(previous!=null)previous.recycle();postFrame(s);}
            }
        },"confluence-decode");decoder.start();
        new Thread(()->{
            try{NativeClient.run(endpoint,secret,pin,cert,key,new NativeClient.Callbacks(){
                public boolean isStopped(){return s.stop.get();}
                public void onFrame(byte[] data){if(!s.stop.get())s.encoded.set(data);}
                public void onStatus(String message){runOnUiThread(()->{if(active==s)status.setText(message);});}
            });}catch(Throwable e){runOnUiThread(()->{if(active==s)status.setText("Native client unavailable");});}
            finally{
                Arrays.fill(key,(byte)0);s.stop.set(true);decoder.interrupt();
                try{decoder.join(1500);}catch(InterruptedException ignored){}
                Bitmap b=s.decoded.getAndSet(null);if(b!=null)b.recycle();
                runOnUiThread(()->{if(active==s){active=null;setup.setVisibility(View.VISIBLE);disconnect.setEnabled(false);screen.setImageDrawable(null);getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);}});
            }
        },"confluence-quic").start();
    }
    private void postFrame(Session s){
        if(!s.posted.compareAndSet(false,true))return;
        runOnUiThread(()->{
            Bitmap image=s.decoded.getAndSet(null);
            if(image!=null){if(active==s&&!s.stop.get())screen.setImageBitmap(image);else image.recycle();}
            s.posted.set(false);
            if(s.decoded.get()!=null&&!s.stop.get())postFrame(s);
        });
    }
    private void stop(){if(active!=null){active.stop.set(true);status.setText("Disconnecting…");disconnect.setEnabled(false);screen.setImageDrawable(null);}}
    @Override protected void onStop(){stop();super.onStop();}
    private static final class Session{
        final AtomicBoolean stop=new AtomicBoolean(),posted=new AtomicBoolean();
        final AtomicReference<byte[]> encoded=new AtomicReference<>();
        final AtomicReference<Bitmap> decoded=new AtomicReference<>();
    }
}
