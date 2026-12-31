package com.somniel.confluence;
import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.os.SystemClock;

/** Narrow exported callback; unknown/expired/replayed requests never disturb MainActivity. */
public final class NativeAuthReturnActivity extends Activity {
    @Override protected void onCreate(Bundle state){
        super.onCreate(state);
        Uri data=getIntent()==null?null:getIntent().getData();
        if(NativeOAuthFlow.SHARED.matches(data,SystemClock.elapsedRealtime())){
            Intent target=new Intent(this,MainActivity.class).setAction(Intent.ACTION_VIEW).setData(data);
            target.addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP|Intent.FLAG_ACTIVITY_SINGLE_TOP);
            startActivity(target);
        }
        finish();
    }
}
