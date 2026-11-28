package com.somniel.confluence;
import java.util.ArrayDeque;
import java.util.Arrays;
import android.view.KeyEvent;
/** Explicitly armed single-pointer snapshots; critical transitions never silently drop. */
final class TouchInput {
    private final ArrayDeque<byte[]> transitions=new ArrayDeque<>(16);
    private boolean granted,armed,down,unsafe,padReady,padTurn;private int x,y;private long heartbeat;
    private final byte[] keys=new byte[32];private final boolean padEnabled;
    private int padButtons,hat,lt,rt,lx,ly,rx,ry;
    TouchInput(){this(false);}
    TouchInput(boolean pad){padEnabled=pad;}
    synchronized void grant(boolean value){granted=value;armed=false;down=false;padReady=false;padButtons=hat=lt=rt=lx=ly=rx=ry=0;Arrays.fill(keys,(byte)0);transitions.clear();heartbeat=0;}
    synchronized boolean arm(){if(!granted||unsafe)return false;armed=true;down=false;padReady=false;return true;}
    synchronized boolean isArmed(){return armed;}
    synchronized boolean isUnsafe(){return unsafe;}
    static int[] map(float x,float y,int width,int height,int videoWidth,int videoHeight){
        if(width<=0||height<=0||videoWidth<=0||videoHeight<=0)return null;
        double scale=Math.min((double)width/videoWidth,(double)height/videoHeight);
        double w=videoWidth*scale,h=videoHeight*scale,left=(width-w)/2,top=(height-h)/2;
        if(x<left||x>=left+w||y<top||y>=top+h)return null;
        return new int[]{(int)Math.round(Math.min(1,(x-left)/Math.max(1,w-1))*65535),
                         (int)Math.round(Math.min(1,(y-top)/Math.max(1,h-1))*65535)};
    }
    private byte[] state(boolean point,boolean pressed){
        byte[] b=new byte[40];b[0]=1;b[1]=(byte)(point?1:0);b[2]=(byte)(pressed?1:0);
        if(point){b[4]=(byte)(x>>8);b[5]=(byte)x;b[6]=(byte)(y>>8);b[7]=(byte)y;}if(armed)System.arraycopy(keys,0,b,8,32);return b;
    }
    private void critical(byte[] b){
        if(transitions.size()>=16){unsafe=true;armed=false;down=false;transitions.clear();return;}
        transitions.add(b);
    }
    synchronized void press(int[] p){if(!armed||p==null)return;x=p[0];y=p[1];down=true;critical(state(true,true));}
    synchronized void move(int[] p){if(!armed||!down)return;if(p==null){release();return;}x=p[0];y=p[1];}
    synchronized void up(int[] p){if(!armed||!down)return;if(p!=null){x=p[0];y=p[1];}down=false;critical(state(true,false));}
    static int virtualKey(int code){
        if(code>=KeyEvent.KEYCODE_A&&code<=KeyEvent.KEYCODE_Z)return 65+code-KeyEvent.KEYCODE_A;
        if(code>=KeyEvent.KEYCODE_0&&code<=KeyEvent.KEYCODE_9)return 48+code-KeyEvent.KEYCODE_0;
        if(code>=KeyEvent.KEYCODE_F1&&code<=KeyEvent.KEYCODE_F12)return 112+code-KeyEvent.KEYCODE_F1;
        switch(code){
            case KeyEvent.KEYCODE_DEL:return 8;case KeyEvent.KEYCODE_TAB:return 9;case KeyEvent.KEYCODE_ENTER:case KeyEvent.KEYCODE_DPAD_CENTER:return 13;
            case KeyEvent.KEYCODE_SHIFT_LEFT:case KeyEvent.KEYCODE_SHIFT_RIGHT:return 16;
            case KeyEvent.KEYCODE_CTRL_LEFT:case KeyEvent.KEYCODE_CTRL_RIGHT:return 17;
            case KeyEvent.KEYCODE_ALT_LEFT:case KeyEvent.KEYCODE_ALT_RIGHT:return 18;
            case KeyEvent.KEYCODE_SPACE:return 32;case KeyEvent.KEYCODE_PAGE_UP:return 33;case KeyEvent.KEYCODE_PAGE_DOWN:return 34;
            case KeyEvent.KEYCODE_MOVE_END:return 35;case KeyEvent.KEYCODE_MOVE_HOME:return 36;case KeyEvent.KEYCODE_DPAD_LEFT:return 37;
            case KeyEvent.KEYCODE_DPAD_UP:return 38;case KeyEvent.KEYCODE_DPAD_RIGHT:return 39;case KeyEvent.KEYCODE_DPAD_DOWN:return 40;
            case KeyEvent.KEYCODE_INSERT:return 45;case KeyEvent.KEYCODE_FORWARD_DEL:return 46;
            case KeyEvent.KEYCODE_SEMICOLON:return 186;case KeyEvent.KEYCODE_EQUALS:return 187;case KeyEvent.KEYCODE_COMMA:return 188;
            case KeyEvent.KEYCODE_MINUS:return 189;case KeyEvent.KEYCODE_PERIOD:return 190;case KeyEvent.KEYCODE_SLASH:return 191;
            case KeyEvent.KEYCODE_GRAVE:return 192;case KeyEvent.KEYCODE_LEFT_BRACKET:return 219;case KeyEvent.KEYCODE_BACKSLASH:return 220;
            case KeyEvent.KEYCODE_RIGHT_BRACKET:return 221;case KeyEvent.KEYCODE_APOSTROPHE:return 222;
            default:return 0;
        }
    }
    synchronized boolean key(int code,boolean pressed){
        int k=virtualKey(code);if(!armed||k==0)return false;
        int mask=1<<(k%8),slot=k/8;boolean old=(keys[slot]&mask)!=0;
        if(old!=pressed){keys[slot]=(byte)(pressed?keys[slot]|mask:keys[slot]&~mask);critical(state(down,down));}
        return true;
    }
    static int padMask(int key){
        switch(key){
            case KeyEvent.KEYCODE_DPAD_UP:return 1;case KeyEvent.KEYCODE_DPAD_DOWN:return 2;
            case KeyEvent.KEYCODE_DPAD_LEFT:return 4;case KeyEvent.KEYCODE_DPAD_RIGHT:return 8;
            case KeyEvent.KEYCODE_BUTTON_START:return 16;case KeyEvent.KEYCODE_BUTTON_SELECT:return 32;
            case KeyEvent.KEYCODE_BUTTON_THUMBL:return 64;case KeyEvent.KEYCODE_BUTTON_THUMBR:return 128;
            case KeyEvent.KEYCODE_BUTTON_L1:return 256;case KeyEvent.KEYCODE_BUTTON_R1:return 512;
            case KeyEvent.KEYCODE_BUTTON_A:return 4096;case KeyEvent.KEYCODE_BUTTON_B:return 8192;
            case KeyEvent.KEYCODE_BUTTON_X:return 16384;case KeyEvent.KEYCODE_BUTTON_Y:return 32768;
            default:return 0;
        }
    }
    private boolean neutral(){return (padButtons|hat|lt|rt|lx|ly|rx|ry)==0;}
    private byte[] padState(){
        byte[] b=new byte[40];b[0]=3;
        if(!armed||!padReady)return b;
        int buttons=padButtons|hat;b[4]=(byte)(buttons>>8);b[5]=(byte)buttons;b[6]=(byte)lt;b[7]=(byte)rt;
        int[] axes={lx,ly,rx,ry};for(int i=0;i<4;i++){b[8+2*i]=(byte)(axes[i]>>8);b[9+2*i]=(byte)axes[i];}return b;
    }
    synchronized boolean padKey(int code,boolean pressed){
        int mask=padMask(code);if(!padEnabled||mask==0)return false;
        int old=padButtons;padButtons=pressed?old|mask:old&~mask;
        if(armed&&padReady&&old!=padButtons)critical(padState());
        if(armed&&!padReady&&neutral())padReady=true;
        return true;
    }
    synchronized void resetController(){release();padButtons=hat=lt=rt=lx=ly=rx=ry=0;padReady=false;}
    static int axis(float n){return Math.abs(n)<.18f?0:Math.round(Math.max(-1,Math.min(1,n))*32767);}
    static int trigger(float n){return n<.12f?0:Math.round(Math.max(0,Math.min(1,n))*255);}
    synchronized void axes(float x,float y,float z,float rz,float left,float right,float hx,float hy){
        if(!padEnabled)return;lx=axis(x);ly=axis(-y);rx=axis(z);ry=axis(-rz);lt=trigger(left);rt=trigger(right);
        int old=hat;hat=(hy<-.5?1:hy>.5?2:0)|(hx<-.5?4:hx>.5?8:0);
        if(armed&&padReady&&old!=hat)critical(padState());
        if(armed&&!padReady&&neutral())padReady=true;
    }
    synchronized void release(){
        if(granted&&armed){down=false;armed=false;padReady=false;Arrays.fill(keys,(byte)0);transitions.clear();critical(state(false,false));if(padEnabled)critical(padState());}
        else{armed=false;down=false;padReady=false;Arrays.fill(keys,(byte)0);}
    }
    synchronized byte[] poll(long now){
        if(!granted||unsafe)return null;
        byte[] critical=transitions.poll();if(critical!=null){heartbeat=now;return critical;}
        if(now-heartbeat<(padEnabled?16:33))return null;heartbeat=now;
        if(padEnabled){padTurn=!padTurn;if(padTurn)return padState();}
        return state(armed&&down,armed&&down);
    }
}
