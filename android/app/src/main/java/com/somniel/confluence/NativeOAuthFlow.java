package com.somniel.confluence;
import android.net.Uri;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.*;

/** Single process-only pending native authorization. No account or pairing secrets cross the browser. */
final class NativeOAuthFlow {
    static final NativeOAuthFlow SHARED=new NativeOAuthFlow();
    static final String LAUNCH="https://marcusdhaynes.github.io/Confluence/native-auth-launch.html";
    static final String SCHEME="com.somniel.confluence";
    static final long MAX_AGE=300000;
    static final class Pending {
        final String provider,nonce,verifier;final long started;
        Pending(String p,String n,String v,long t){provider=p;nonce=n;verifier=v;started=t;}
    }
    static final class Result {
        final String code,verifier;final boolean cancelled;
        Result(String c,String v,boolean x){code=c;verifier=v;cancelled=x;}
    }
    private Pending pending;
    static String b64(byte[] b){return Base64.getUrlEncoder().withoutPadding().encodeToString(b);}
    static String random(int n){byte[] b=new byte[n];new SecureRandom().nextBytes(b);return b64(b);}
    synchronized Uri begin(String provider,long now)throws Exception{
        if(!NativeProviderPolicy.GOOGLE.equals(provider)&&!NativeProviderPolicy.TELEGRAM.equals(provider))throw new SecurityException("Unsupported provider");
        String nonce=random(24),verifier=random(32);
        String challenge=b64(MessageDigest.getInstance("SHA-256").digest(verifier.getBytes(StandardCharsets.UTF_8)));
        pending=new Pending(provider,nonce,verifier,now);
        return Uri.parse(LAUNCH).buildUpon().encodedFragment("nonce="+nonce+"&challenge="+challenge+"&provider="+Uri.encode(provider)).build();
    }
    synchronized void cancel(){pending=null;}
    private boolean valid(Uri uri,long now){
        if(pending==null)return false;
        if(now<pending.started||now-pending.started>MAX_AGE){pending=null;return false;}
        if(uri==null||!SCHEME.equals(uri.getScheme())||!"auth".equals(uri.getEncodedAuthority())||!"/return".equals(uri.getEncodedPath())||uri.getEncodedFragment()!=null)return false;
        try{
            Set<String> names=uri.getQueryParameterNames();
            if(names.size()!=2||!names.contains("nonce")||!(names.contains("code")^names.contains("error")))return false;
            if(uri.getQueryParameters("nonce").size()!=1||!pending.nonce.equals(uri.getQueryParameter("nonce")))return false;
            if(names.contains("error"))return uri.getQueryParameters("error").size()==1&&"cancelled".equals(uri.getQueryParameter("error"));
            if(uri.getQueryParameters("code").size()!=1)return false;
            String code=uri.getQueryParameter("code");
            return code!=null&&code.matches("[A-Za-z0-9._~+/=-]{1,2048}");
        }catch(Exception bad){return false;}
    }
    synchronized boolean matches(Uri uri,long now){return valid(uri,now);}
    synchronized Result consume(Uri uri,long now){
        if(!valid(uri,now))return null;
        Pending p=pending;pending=null;
        boolean cancelled=uri.getQueryParameter("error")!=null;
        return new Result(cancelled?null:uri.getQueryParameter("code"),cancelled?null:p.verifier,cancelled);
    }
}
