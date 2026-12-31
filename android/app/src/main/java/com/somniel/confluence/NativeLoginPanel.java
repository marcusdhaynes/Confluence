package com.somniel.confluence;
import android.app.Activity;
import android.app.AlertDialog;
import android.graphics.Color;
import android.net.Uri;
import android.view.WindowManager;
import android.webkit.*;
import android.widget.LinearLayout;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.function.Consumer;

/** Static offline rendering of the current canonical panel. No scripting, bridge, network or credential form. */
final class NativeLoginPanel {
    private final Activity activity;private final WebView view;private AlertDialog dialog;private boolean closed;
    private NativeProviderPolicy.Availability availability=new NativeProviderPolicy.Availability(false,false);
    private final String template;
    private NativeLoginPanel(Activity a,boolean tv,Consumer<String> choose)throws Exception{
        activity=a;
        try(InputStream in=a.getAssets().open("native-somniel-login.html");ByteArrayOutputStream out=new ByteArrayOutputStream()){
            byte[] buf=new byte[4096];int n;while((n=in.read(buf))!=-1){if(out.size()+n>65536)throw new IOException("Invalid local sign-in panel");out.write(buf,0,n);}
            template=new String(out.toByteArray(),StandardCharsets.UTF_8);
        }
        view=new WebView(a);view.setBackgroundColor(Color.rgb(16,26,38));WebSettings s=view.getSettings();
        s.setJavaScriptEnabled(false);s.setDomStorageEnabled(false);s.setAllowFileAccess(false);s.setAllowContentAccess(false);
        s.setBlockNetworkLoads(true);s.setSupportMultipleWindows(false);s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        s.setSaveFormData(false);
        view.setWebViewClient(new WebViewClient(){
            @Override public boolean shouldOverrideUrlLoading(WebView v,WebResourceRequest request){
                if(closed||!request.isForMainFrame()||!request.hasGesture())return true;
                Uri u=request.getUrl();
                if(!"confluence-login-action".equals(u.getScheme())||!"provider".equals(u.getEncodedAuthority())||u.getEncodedQuery()!=null||u.getEncodedFragment()!=null)return true;
                String id="/google".equals(u.getEncodedPath())?NativeProviderPolicy.GOOGLE:"/telegram".equals(u.getEncodedPath())?NativeProviderPolicy.TELEGRAM:null;
                if(id!=null&&availability.enabled(id)){close();choose.accept(id);}
                return true;
            }
            @Override public WebResourceResponse shouldInterceptRequest(WebView v,WebResourceRequest request){
                // loadDataWithBaseURL supplies the only document; all subresource requests are denied.
                return new WebResourceResponse("text/plain","utf-8",new ByteArrayInputStream(new byte[0]));
            }
        });
        LinearLayout holder=new LinearLayout(a);holder.setOrientation(LinearLayout.VERTICAL);
        int height=(int)Math.min(a.getResources().getDisplayMetrics().heightPixels*.72,600*a.getResources().getDisplayMetrics().density);
        holder.addView(view,new LinearLayout.LayoutParams(-1,height));
        dialog=new AlertDialog.Builder(a).setTitle("Somniel Login").setView(holder).setNegativeButton("Cancel",null).create();
        dialog.setOnDismissListener(d->{if(!closed){closed=true;view.destroy();}});
        render(tv?"Android TV external sign-in is not yet qualified. Existing trusted manual connections remain available.":"Checking sign-in options…");
        if(dialog.getWindow()!=null)dialog.getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        dialog.show();if(dialog.getWindow()!=null)dialog.getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        if(!tv)new Thread(()->{
            NativeProviderPolicy.Availability p=NativeProviderPolicy.fetch();
            a.runOnUiThread(()->{
                if(closed||a.isFinishing()||a.isDestroyed())return;
                availability=p;render(p.google||p.telegram?"Choose an enabled provider. Approval happens in your system browser.":"Sign-in options unavailable. Check your connection and reopen this panel.");
            });
        },"confluence-provider-policy").start();
    }
    static NativeLoginPanel show(Activity a,boolean tv,Consumer<String> choose)throws Exception{return new NativeLoginPanel(a,tv,choose);}
    private String provider(String html,String marker,String provider,String id,String display){
        boolean enabled=availability.enabled(provider);
        String open=enabled?"<a id=\"oauth-"+id+"\" class=\"social-circle\" role=\"button\" aria-label=\"Continue with "+display+"\" href=\"confluence-login-action://provider/"+id+"\">":"<button id=\"oauth-"+id+"\" class=\"social-circle\" type=\"button\" aria-label=\"Continue with "+display+"\" disabled>";
        return html.replace("<!--"+marker+"_OPEN-->",open).replace("<!--"+marker+"_CLOSE-->",enabled?"</a>":"</button>");
    }
    private void render(String status){
        if(closed)return;
        String html=provider(provider(template,"GOOGLE",NativeProviderPolicy.GOOGLE,"google","Google"),"TELEGRAM",NativeProviderPolicy.TELEGRAM,"telegram","Telegram")
            .replace("<!--NATIVE_STATUS-->",status);
        view.loadDataWithBaseURL("https://confluence-native-login.invalid/",html,"text/html","UTF-8",null);
    }
    void close(){if(!closed){dialog.dismiss();if(!closed){closed=true;view.destroy();}}}
}
