package com.somniel.confluence;
import java.util.ArrayDeque;
/** Explicitly armed single-pointer snapshots; critical transitions never silently drop. */
final class TouchInput {
    private final ArrayDeque<byte[]> transitions=new ArrayDeque<>(16);
    private boolean granted,armed,down,unsafe;private int x,y;private long heartbeat;
    synchronized void grant(boolean value){granted=value;armed=false;down=false;transitions.clear();heartbeat=0;}
    synchronized boolean arm(){if(!granted||unsafe)return false;armed=true;down=false;return true;}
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
        if(point){b[4]=(byte)(x>>8);b[5]=(byte)x;b[6]=(byte)(y>>8);b[7]=(byte)y;}return b;
    }
    private void critical(byte[] b){
        if(transitions.size()>=16){unsafe=true;armed=false;down=false;transitions.clear();return;}
        transitions.add(b);
    }
    synchronized void press(int[] p){if(!armed||p==null)return;x=p[0];y=p[1];down=true;critical(state(true,true));}
    synchronized void move(int[] p){if(!armed||!down)return;if(p==null){release();return;}x=p[0];y=p[1];}
    synchronized void up(int[] p){if(!armed||!down)return;if(p!=null){x=p[0];y=p[1];}down=false;critical(state(true,false));}
    synchronized void release(){if(granted&&armed){down=false;armed=false;critical(state(false,false));}else{armed=false;down=false;}}
    synchronized byte[] poll(long now){
        if(!granted||unsafe)return null;
        byte[] critical=transitions.poll();if(critical!=null){heartbeat=now;return critical;}
        if(now-heartbeat<33)return null;heartbeat=now;
        return state(armed&&down,armed&&down);
    }
}
