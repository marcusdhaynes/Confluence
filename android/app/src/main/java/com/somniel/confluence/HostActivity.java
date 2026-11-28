package com.somniel.confluence;
import android.app.*;
import android.content.*;
import android.media.projection.MediaProjectionManager;
import android.os.*;
import android.view.WindowManager;
import android.widget.*;
import java.io.*;

public final class HostActivity extends Activity {
    private EditText bind;private TextView status,identity,viewerLabel,details;
    private Button start;private byte[] viewer;private String approvedBind;private byte[] approvedViewer;
    private final Handler ui=new Handler(Looper.getMainLooper());
    private static final int CHOOSE=21,EXPORT=22,CONSENT=23,NOTIFY=24;
    private File cert,key;
    private final Runnable tick=new Runnable(){public void run(){
        status.setText(ScreenHostService.status);
        details.setText(ScreenHostService.running?"Endpoint: "+ScreenHostService.endpoint+"\nPairing token: "+ScreenHostService.token:"");
        start.setEnabled(!ScreenHostService.running);ui.postDelayed(this,300);
    }};
    private TextView text(String s){TextView v=new TextView(this);v.setText(s);return v;}
    private Button button(String s,Runnable r){Button b=new Button(this);b.setText(s);b.setOnClickListener(v->r.run());return b;}
    @Override public void onCreate(Bundle b){
        super.onCreate(b);getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        cert=new File(getNoBackupFilesDir(),"viewer-cert.der");key=new File(getNoBackupFilesDir(),"viewer-key.der");
        LinearLayout layout=new LinearLayout(this);layout.setOrientation(LinearLayout.VERTICAL);layout.setPadding(24,24,24,24);
        layout.addView(text("Host Android Screen · private network · view only"));
        layout.addView(text("Enter this phone's reachable private IPv4 address and UDP port. Approve exactly one viewer certificate. Screen sharing starts only after Android's permission prompt."));
        bind=new EditText(this);bind.setSingleLine(true);bind.setHint("192.168.x.x:45455");bind.setSaveEnabled(false);layout.addView(bind);
        layout.addView(button("Create / export my public certificate",()->pick(true)));
        identity=text("");layout.addView(identity);
        layout.addView(button("Choose approved viewer certificate",()->pick(false)));viewerLabel=text("No viewer approved");layout.addView(viewerLabel);
        start=button("Start screen sharing",this::consent);layout.addView(start);
        layout.addView(button("Stop screen sharing",()->stopService(new Intent(this,ScreenHostService.class))));
        status=text(ScreenHostService.status);details=text("");details.setTextIsSelectable(true);details.setSaveEnabled(false);layout.addView(status);layout.addView(details);
        ScrollView scroll=new ScrollView(this);scroll.addView(layout);setContentView(scroll);
        try{if(cert.isFile())identity.setText("Host SHA-256: "+CloudAccount.fingerprint(read(new FileInputStream(cert))));}catch(Exception ignored){}
    }
    static byte[] read(InputStream raw)throws IOException{
        if(raw==null)throw new IOException("File unavailable");
        try(InputStream in=raw;ByteArrayOutputStream out=new ByteArrayOutputStream()){
            byte[] b=new byte[4096];int n;while((n=in.read(b))!=-1){if(out.size()+n>65536)throw new IOException("Identity too large");out.write(b,0,n);}
            byte[] data=out.toByteArray();if(data.length==0)throw new IOException("Identity empty");return data;
        }
    }
    private void ensureIdentity()throws Exception{
        if(!cert.isFile()&&!key.isFile()&&NativeClient.generate(cert.getAbsolutePath(),key.getAbsolutePath())!=0)throw new IOException("Identity creation failed");
        if(!cert.isFile()||!key.isFile())throw new IOException("Incomplete identity");
        byte[] privateKey=read(new FileInputStream(key));
        try{CloudAccount.verifyLocal(read(new FileInputStream(cert)),privateKey);}finally{java.util.Arrays.fill(privateKey,(byte)0);}
        identity.setText("Host SHA-256: "+CloudAccount.fingerprint(read(new FileInputStream(cert))));
    }
    private void pick(boolean export){
        try{
            if(export)ensureIdentity();
            Intent i=new Intent(export?Intent.ACTION_CREATE_DOCUMENT:Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("application/octet-stream");
            if(export)i.putExtra(Intent.EXTRA_TITLE,"confluence-android-host.der");
            startActivityForResult(i,export?EXPORT:CHOOSE);
        }catch(Exception e){new AlertDialog.Builder(this).setMessage("Identity operation failed").setPositiveButton("OK",null).show();}
    }
    private void consent(){
        if(ScreenHostService.running)return;
        try{
            if(android.os.Build.VERSION.SDK_INT>=33&&checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS)!=android.content.pm.PackageManager.PERMISSION_GRANTED){
                requestPermissions(new String[]{android.Manifest.permission.POST_NOTIFICATIONS},NOTIFY);return;
            }
            if(viewer==null)throw new IOException("Choose an approved viewer certificate");
            ensureIdentity();CloudAccount.certificate(viewer);
            String address=bind.getText().toString().trim();int colon=address.lastIndexOf(':');if(colon<1)throw new IOException("Enter private IP:port");
            String endpoint=CloudAccount.endpoint(address.substring(0,colon),Integer.parseInt(address.substring(colon+1)));
            byte[] pin=viewer.clone();
            new AlertDialog.Builder(this).setTitle("Approve this viewer").setMessage("Confirm viewer SHA-256 independently:\n\n"+CloudAccount.fingerprint(pin)+"\n\nShare screen without audio or remote control?")
                .setNegativeButton("Cancel",null).setPositiveButton("Continue",(d,w)->{
                    approvedBind=endpoint;approvedViewer=pin;
                    MediaProjectionManager manager=getSystemService(MediaProjectionManager.class);startActivityForResult(manager.createScreenCaptureIntent(),CONSENT);
                }).show();
        }catch(Exception e){new AlertDialog.Builder(this).setMessage("Check the private endpoint and viewer identity. Notifications must be enabled.").setPositiveButton("OK",null).show();}
    }
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(result!=RESULT_OK||data==null){if(request==CONSENT){approvedBind=null;approvedViewer=null;}return;}
        try{
            if(request==CHOOSE){byte[] raw=read(getContentResolver().openInputStream(data.getData()));CloudAccount.certificate(raw);viewer=raw;viewerLabel.setText("Viewer SHA-256: "+CloudAccount.fingerprint(raw));}
            else if(request==EXPORT){try(OutputStream out=getContentResolver().openOutputStream(data.getData(),"w")){if(out==null)throw new IOException();out.write(read(new FileInputStream(cert)));}}
            else if(request==CONSENT&&approvedBind!=null&&approvedViewer!=null&&!ScreenHostService.running){
                Intent i=new Intent(this,ScreenHostService.class).putExtra("projection",data).putExtra("result",result).putExtra("bind",approvedBind).putExtra("viewer",approvedViewer);
                approvedBind=null;approvedViewer=null;startForegroundService(i);
            }
        }catch(Exception e){new AlertDialog.Builder(this).setMessage("Screen hosting operation failed").setPositiveButton("OK",null).show();}
    }
    @Override protected void onStart(){super.onStart();ui.post(tick);}
    @Override protected void onStop(){ui.removeCallbacks(tick);details.setText("");super.onStop();}
}
