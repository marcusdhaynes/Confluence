package com.somniel.confluence;
public final class NativeClient {
    static { System.loadLibrary("confluence_mobile"); }
    private NativeClient() {}
    public interface Callbacks {
        void onStatus(String message);
        void onFrame(byte[] data);
        boolean isStopped();
    }
    public static native int run(String address,String token,byte[] host,byte[] viewerCert,byte[] viewerKey,Callbacks callbacks);
    public static native int generate(String certificatePath,String keyPath);
}
