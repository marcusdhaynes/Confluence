package com.somniel.confluence;
import android.app.UiModeManager;
import android.content.Context;
import android.content.res.Configuration;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.StateListDrawable;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import java.util.ArrayList;
final class TvUi {
    static boolean isTelevision(Context c){
        UiModeManager manager=(UiModeManager)c.getSystemService(Context.UI_MODE_SERVICE);
        return c.getPackageManager().hasSystemFeature(PackageManager.FEATURE_LEANBACK) ||
            manager!=null&&manager.getCurrentModeType()==Configuration.UI_MODE_TYPE_TELEVISION;
    }
    static int dp(Context c,int n){return Math.round(n*c.getResources().getDisplayMetrics().density);}
    static GradientDrawable bg(Context c,int color,int stroke){
        GradientDrawable d=new GradientDrawable();d.setColor(color);d.setCornerRadius(dp(c,8));
        if(stroke!=0)d.setStroke(dp(c,3),stroke);return d;
    }
    static void button(Button b){
        Context c=b.getContext();StateListDrawable d=new StateListDrawable();
        d.addState(new int[]{-android.R.attr.state_enabled},bg(c,0xff203044,0));
        d.addState(new int[]{android.R.attr.state_pressed},bg(c,0xff30638d,0xffa8e4ff));
        d.addState(new int[]{android.R.attr.state_focused},bg(c,0xff294e70,0xff8bdbff));
        d.addState(new int[]{},bg(c,0xff24364b,0));b.setBackground(d);
        b.setTextColor(Color.WHITE);b.setTextSize(18);b.setAllCaps(false);b.setMinHeight(dp(c,48));
        b.setPadding(dp(c,12),dp(c,8),dp(c,12),dp(c,8));b.setFocusable(true);
    }
    static void wire(LinearLayout panel,boolean horizontal){
        ArrayList<View> fields=new ArrayList<>();
        for(int i=0;i<panel.getChildCount();i++){
            View v=panel.getChildAt(i);
            if(horizontal){v.setNextFocusLeftId(View.NO_ID);v.setNextFocusRightId(View.NO_ID);}
            else{v.setNextFocusUpId(View.NO_ID);v.setNextFocusDownId(View.NO_ID);}
            if(v.getVisibility()==View.VISIBLE&&v.isFocusable()&&v.isEnabled()){
                if(v.getId()==View.NO_ID)v.setId(View.generateViewId());
                fields.add(v);
            }
        }
        for(int i=0;i<fields.size();i++){
            View v=fields.get(i);int before=fields.get((i+fields.size()-1)%fields.size()).getId(),after=fields.get((i+1)%fields.size()).getId();
            if(horizontal){v.setNextFocusLeftId(before);v.setNextFocusRightId(after);}
            else{v.setNextFocusUpId(before);v.setNextFocusDownId(after);}
        }
    }
    static boolean move(LinearLayout panel,View focused,boolean forward){
        if(focused==null||focused.getParent()!=panel)return false;
        int id=forward?focused.getNextFocusDownId():focused.getNextFocusUpId();
        View next=panel.findViewById(id);return next!=null&&next.isEnabled()&&next.requestFocus();
    }
    static boolean gamepad(android.view.KeyEvent event){
        android.view.InputDevice d=event.getDevice();
        return (event.getSource()&android.view.InputDevice.SOURCE_GAMEPAD)==android.view.InputDevice.SOURCE_GAMEPAD ||
            d!=null&&d.supportsSource(android.view.InputDevice.SOURCE_GAMEPAD)&&
            (event.getSource()&android.view.InputDevice.SOURCE_DPAD)==android.view.InputDevice.SOURCE_DPAD;
    }
}
