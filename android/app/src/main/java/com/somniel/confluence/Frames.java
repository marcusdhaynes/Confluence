package com.somniel.confluence;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
final class Frames {
    static Bitmap decode(byte[] data) {
        if(data==null || data.length<4 || data.length>2048000) return null;
        BitmapFactory.Options o=new BitmapFactory.Options();
        o.inJustDecodeBounds=true;BitmapFactory.decodeByteArray(data,0,data.length,o);
        if(o.outWidth<1 || o.outHeight<1 || o.outWidth>3840 || o.outHeight>2160 ||
           (long)o.outWidth*o.outHeight>8294400L || !"image/jpeg".equals(o.outMimeType)) return null;
        o.inJustDecodeBounds=false;o.inSampleSize=1;
        while(o.outWidth/o.inSampleSize>1920 || o.outHeight/o.inSampleSize>1080) o.inSampleSize*=2;
        o.inPreferredConfig=Bitmap.Config.ARGB_8888;
        return BitmapFactory.decodeByteArray(data,0,data.length,o);
    }
}
