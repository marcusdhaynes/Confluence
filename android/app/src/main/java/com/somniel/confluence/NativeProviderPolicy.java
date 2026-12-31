package com.somniel.confluence;
import org.json.*;
import java.net.URL;
import javax.net.ssl.HttpsURLConnection;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.regex.Pattern;

/** Fresh, fail-closed provider availability; only qualified native identity providers. */
final class NativeProviderPolicy {
    static final String GOOGLE="google",TELEGRAM="custom:telegram";
    static final String POLICY="https://marcusdhaynes.github.io/Somniel/somniel-login/provider-availability.json";
    static final String SETTINGS=CloudAccount.PROJECT+"/auth/v1/settings";
    static final class Availability {
        final boolean google,telegram;
        Availability(boolean g,boolean t){google=g;telegram=t;}
        boolean enabled(String id){return GOOGLE.equals(id)?google:TELEGRAM.equals(id)&&telegram;}
    }
    private static final Pattern ID=Pattern.compile("(?:custom:)?[a-z][a-z0-9_-]{0,47}");
    private static final Pattern PROPERTY=Pattern.compile("\"(?:[^\"\\\\]|\\\\.)*\"\\s*:");
    private static Set<String> ids(JSONArray a,boolean custom)throws Exception{
        if(a.length()>64)throw new IOException("Invalid sign-in policy");
        Set<String> result=new HashSet<>();
        for(int i=0;i<a.length();i++){
            Object value=a.get(i);
            if(!(value instanceof String))throw new IOException("Invalid sign-in policy");
            String id=(String)value;if(!ID.matcher(id).matches()||(custom&&!id.startsWith("custom:"))||!result.add(id))throw new IOException("Invalid sign-in policy");
        }
        return result;
    }
    static Availability parse(String settings,String policy)throws Exception{
        if(settings.length()>65536||policy.length()>8192)throw new IOException("Invalid sign-in policy");
        JSONObject p=new JSONObject(policy);int props=0;java.util.regex.Matcher m=PROPERTY.matcher(policy);while(m.find())props++;
        if(p.length()!=3||props!=3||!p.has("disabled")||!p.has("enabledCustom")||!(p.get("schemaVersion") instanceof Number)||p.getDouble("schemaVersion")!=1)throw new IOException("Invalid sign-in policy");
        Set<String> disabled=ids(p.getJSONArray("disabled"),false),custom=ids(p.getJSONArray("enabledCustom"),true);
        JSONObject external=new JSONObject(settings).getJSONObject("external");
        return new Availability(!disabled.contains(GOOGLE)&&Boolean.TRUE.equals(external.opt(GOOGLE)),!disabled.contains(TELEGRAM)&&custom.contains(TELEGRAM));
    }
    private static String get(String exact,boolean project,int max)throws Exception{
        HttpsURLConnection c=(HttpsURLConnection)new URL(exact).openConnection();
        try{
            c.setConnectTimeout(8000);c.setReadTimeout(8000);c.setInstanceFollowRedirects(false);c.setUseCaches(false);
            c.setRequestMethod("GET");c.setRequestProperty("Cache-Control","no-store");c.setRequestProperty("Accept","application/json");
            if(project)c.setRequestProperty("apikey",CloudAccount.KEY);
            if(c.getResponseCode()!=200||!exact.equals(c.getURL().toString()))throw new IOException("Sign-in policy unavailable");
            try(InputStream in=c.getInputStream();ByteArrayOutputStream out=new ByteArrayOutputStream()){
                byte[] buf=new byte[4096];int n;while((n=in.read(buf))!=-1){if(out.size()+n>max)throw new IOException("Sign-in policy too large");out.write(buf,0,n);}
                return new String(out.toByteArray(),StandardCharsets.UTF_8);
            }
        }finally{c.disconnect();}
    }
    static Availability fetch(){
        try{return parse(get(SETTINGS,true,65536),get(POLICY+"?v="+System.currentTimeMillis(),false,8192));}
        catch(Exception e){return new Availability(false,false);}
    }
}
