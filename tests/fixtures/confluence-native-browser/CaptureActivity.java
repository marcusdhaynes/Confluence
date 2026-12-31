package org.somniel.confluence.qualification.browser;
import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.widget.TextView;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import org.json.JSONObject;
// Disposable test emulator only. No INTERNET permission, no credential access.
public final class CaptureActivity extends Activity {
 @Override public void onCreate(Bundle b){super.onCreate(b);capture(getIntent());}
 @Override public void onNewIntent(Intent i){super.onNewIntent(i);setIntent(i);capture(i);}
 private void capture(Intent intent){
  TextView text=new TextView(this);text.setText("Synthetic external browser fixture: awaiting Confluence identity launch");setContentView(text);
  try{
   Uri u=intent.getData();if(u==null||!"https".equals(u.getScheme())||!"marcusdhaynes.github.io".equals(u.getHost())||!"/Confluence/native-auth-launch.html".equals(u.getPath())||u.getQuery()!=null||u.getPort()!=-1||u.getFragment()==null)return;
   Uri q=Uri.parse("https://fixture.invalid/?"+u.getEncodedFragment());
   if(q.getQueryParameterNames().size()!=3||q.getQueryParameters("nonce").size()!=1||q.getQueryParameters("challenge").size()!=1||q.getQueryParameters("provider").size()!=1)return;
   String nonce=q.getQueryParameter("nonce"),challenge=q.getQueryParameter("challenge"),provider=q.getQueryParameter("provider");
   if(nonce==null||!nonce.matches("[A-Za-z0-9_-]{32}")||challenge==null||!challenge.matches("[A-Za-z0-9_-]{43}")||!("google".equals(provider)||"custom:telegram".equals(provider)))return;
   JSONObject result=new JSONObject().put("nonce",nonce).put("challenge",challenge).put("provider",provider);
   try(FileOutputStream out=openFileOutput("launch.json",MODE_PRIVATE)){out.write(result.toString().getBytes(StandardCharsets.UTF_8));}
   text.setText("Synthetic external browser fixture: received exact Confluence "+provider+" authorization launch");
  }catch(Exception ignored){text.setText("Synthetic External Browser Fixture: invalid launch");}
 }
}
