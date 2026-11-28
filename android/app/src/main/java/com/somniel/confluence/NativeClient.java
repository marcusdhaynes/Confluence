package com.somniel.confluence;
public final class NativeClient {
    static { System.loadLibrary("confluence_mobile"); }
    private NativeClient() {}
    public interface Callbacks {
        void onStatus(String message);
        void onFrame(byte[] data);
        boolean isStopped();
        default boolean wantsControl(){return false;}
        default boolean wantsGamepad(){return false;}
        default boolean wantsAudio(){return false;}
        default boolean wantsSync(){return false;}
        default String relayAddress(){return "";}
        default String relayKey(){return "";}
        default String relayMode(){return "direct";}
        default void onAudio(byte[] body){}
        default void onControl(boolean granted){}
        default byte[] pollInput(){return null;}
    }
    public static native int run(String address,String token,byte[] host,byte[] viewerCert,byte[] viewerKey,Callbacks callbacks);
    public interface HostCallbacks {
        boolean isStopped();byte[] pollFrame();void onReady(String endpoint,String token);void onStatus(String message);
    }
    public static native int host(String bind,byte[] cert,byte[] key,byte[] approvedViewer,HostCallbacks callbacks);
    public static native int generate(String certificatePath,String keyPath);
}
