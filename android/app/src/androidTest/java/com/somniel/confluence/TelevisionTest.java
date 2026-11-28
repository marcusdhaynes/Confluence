package com.somniel.confluence;
import android.app.Instrumentation;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.view.KeyEvent;
import android.view.View;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import org.junit.Test;
import org.junit.runner.RunWith;
import static org.junit.Assert.*;
@RunWith(AndroidJUnit4.class)
public class TelevisionTest {
    @Test public void televisionLauncherAndDpadNavigation(){
        Instrumentation i=InstrumentationRegistry.getInstrumentation();
        android.content.Context context=i.getTargetContext();
        assertTrue(TvUi.isTelevision(context));
        Intent leanback=context.getPackageManager().getLeanbackLaunchIntentForPackage(context.getPackageName());
        assertNotNull(leanback);leanback.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        MainActivity a=(MainActivity)i.startActivitySync(leanback);
        try{
            i.waitForIdleSync();
            View cloud=a.getWindow().getDecorView().findViewWithTag("cloud");
            View address=a.getWindow().getDecorView().findViewWithTag("address");
            View connect=a.getWindow().getDecorView().findViewWithTag("connect");
            assertNotNull(cloud);assertNotNull(address);assertNotNull(connect);
            i.runOnMainSync(()->assertTrue(cloud.requestFocus()));i.waitForIdleSync();
            i.sendKeyDownUpSync(KeyEvent.KEYCODE_DPAD_DOWN);i.waitForIdleSync();
            i.runOnMainSync(()->assertTrue(address.hasFocus()));
            i.sendKeyDownUpSync(KeyEvent.KEYCODE_DPAD_UP);i.waitForIdleSync();
            i.runOnMainSync(()->assertTrue(cloud.hasFocus()));
            i.sendKeyDownUpSync(KeyEvent.KEYCODE_DPAD_CENTER);i.waitForIdleSync();
            i.sendKeyDownUpSync(KeyEvent.KEYCODE_BACK);i.waitForIdleSync();
            i.runOnMainSync(()->{assertFalse(a.isFinishing());assertTrue(cloud.isShown());});
        }finally{i.runOnMainSync(a::finish);i.waitForIdleSync();}
    }
    @Test public void localControllerResetNeutralizesHeldKeys(){
        TouchInput s=new TouchInput(true);s.grant(true);assertTrue(s.arm());
        s.axes(0,0,0,0,0,0,0,0);s.padKey(KeyEvent.KEYCODE_BUTTON_A,true);
        assertEquals(16,s.poll(100)[4]);
        s.resetController();assertFalse(s.isArmed());
        byte[] keyboard=s.poll(200),pad=s.poll(201);
        assertEquals(1,keyboard[0]);assertEquals(3,pad[0]);assertEquals(0,pad[4]);
        assertEquals(13,TouchInput.virtualKey(KeyEvent.KEYCODE_DPAD_CENTER));
    }
}
