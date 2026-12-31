package com.somniel.confluence;
import android.os.SystemClock;
import org.json.*;
import java.net.URL;
import javax.net.ssl.HttpsURLConnection;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.security.cert.*;
import java.security.spec.PKCS8EncodedKeySpec;
import java.util.*;

final class CloudAccount {
    static final String PROJECT="https://tbrqqjrzknhdnwcpkqro.supabase.co";
    static final String KEY="sb_publishable_BlALANbrrBPf_0IHiuL7HQ_55P6XiTS";
    interface Transport {Object post(String path,JSONObject body,String token)throws Exception;default Object get(String path,String token)throws Exception{throw new IOException("Account verification unavailable");}}
    private final Transport transport;
    private String access,refresh;private long expires;
    CloudAccount(){this(new Transport(){public Object post(String path,JSONObject body,String token)throws Exception{return https(path,body,token);}public Object get(String path,String token)throws Exception{return https(path,null,token);}});}
    CloudAccount(Transport t){transport=t;}
    static JSONObject obj(String... pairs)throws JSONException{
        JSONObject o=new JSONObject();for(int i=0;i<pairs.length;i+=2)o.put(pairs[i],pairs[i+1]);return o;
    }
    private static Object https(String path,JSONObject body,String token)throws Exception{
        HttpsURLConnection c=(HttpsURLConnection)new URL(PROJECT+path).openConnection();
        try{
            c.setConnectTimeout(10000);c.setReadTimeout(10000);c.setInstanceFollowRedirects(false);c.setUseCaches(false);
            if(body==null&&!"/auth/v1/user".equals(path))throw new IOException("Invalid account verification request");
            c.setRequestMethod(body==null?"GET":"POST");c.setDoOutput(body!=null);c.setRequestProperty("apikey",KEY);c.setRequestProperty("Content-Type","application/json");c.setRequestProperty("Cache-Control","no-store");
            if(token!=null)c.setRequestProperty("Authorization","Bearer "+token);
            if(body!=null){byte[] data=body.toString().getBytes(StandardCharsets.UTF_8);c.setFixedLengthStreamingMode(data.length);
            try(OutputStream out=c.getOutputStream()){out.write(data);}}
            int code=c.getResponseCode();if(code<200||code>=300)throw new IOException("Account request failed ("+code+")");
            try(InputStream in=c.getInputStream();ByteArrayOutputStream out=new ByteArrayOutputStream()){
                byte[] buf=new byte[4096];int n;while((n=in.read(buf))!=-1){if(out.size()+n>1048576)throw new IOException("Response too large");out.write(buf,0,n);}
                if(out.size()==0)return JSONObject.NULL;
                return new JSONTokener(out.toString("UTF-8")).nextValue();
            }
        }finally{c.disconnect();}
    }
    synchronized boolean signedIn(){return access!=null;}
    synchronized void clear(){access=null;refresh=null;expires=0;}
    private void set(Object response)throws Exception{
        JSONObject o=(JSONObject)response;String a=o.getString("access_token"),r=o.getString("refresh_token");long seconds=o.getLong("expires_in");
        if(a.isEmpty()||r.isEmpty()||seconds<1||seconds>86400)throw new IOException("Invalid session");
        access=a;refresh=r;expires=SystemClock.elapsedRealtime()+seconds*1000;
    }
    synchronized void signIn(String email,String password)throws Exception{
        clear();if(email.trim().isEmpty()||password.isEmpty())throw new IOException("Enter email and password");
        set(transport.post("/auth/v1/token?grant_type=password",obj("email",email.trim(),"password",password),null));
    }
    synchronized void exchangeNativeCode(String code,String verifier)throws Exception{
        clear();
        try{
            if(code==null||!code.matches("[A-Za-z0-9._~+/=-]{1,2048}")||verifier==null||!verifier.matches("[A-Za-z0-9_-]{43}"))throw new IOException("Invalid sign-in return");
            Object response=transport.post("/auth/v1/token?grant_type=pkce",obj("auth_code",code,"code_verifier",verifier),null);
            if(!(response instanceof JSONObject))throw new IOException("Invalid session");
            JSONObject session=(JSONObject)response;Object token=session.opt("access_token");
            if(!(token instanceof String)||((String)token).isEmpty()||((String)token).length()>32768||((String)token).matches(".*\\s.*"))throw new IOException("Invalid session");
            Object verified=transport.get("/auth/v1/user",(String)token);
            if(!(verified instanceof JSONObject))throw new IOException("Unverified account");
            String uid=id(((JSONObject)verified).getString("id"));
            JSONObject claimed=session.optJSONObject("user");
            if(claimed!=null&&!uid.equals(id(claimed.getString("id"))))throw new IOException("Account identity mismatch");
            set(response);
        }catch(Exception e){clear();throw e;}
    }
    synchronized void signOut()throws Exception{
        String previous=access;clear();if(previous!=null)transport.post("/auth/v1/logout?scope=local",new JSONObject(),previous);
    }
    private Object rpc(String name,JSONObject args)throws Exception{
        if(access==null)throw new IOException("Sign in first");
        if(SystemClock.elapsedRealtime()+30000>=expires){
            try{set(transport.post("/auth/v1/token?grant_type=refresh_token",obj("refresh_token",refresh),null));}
            catch(Exception e){clear();throw e;}
        }
        return transport.post("/rest/v1/rpc/confluence_"+name,args,access);
    }
    static String hex(byte[] bytes){StringBuilder b=new StringBuilder(bytes.length*2);for(byte x:bytes)b.append(String.format(Locale.ROOT,"%02x",x&255));return b.toString();}
    static String fingerprint(byte[] data)throws Exception{return hex(MessageDigest.getInstance("SHA-256").digest(data));}
    static byte[] unhex(String value)throws IOException{
        if(value.length()<2||value.length()>131072||value.length()%2!=0||!value.matches("[0-9a-f]+"))throw new IOException("Invalid certificate bytes");
        byte[] b=new byte[value.length()/2];for(int i=0;i<b.length;i++)b[i]=(byte)Integer.parseInt(value.substring(i*2,i*2+2),16);return b;
    }
    static X509Certificate certificate(byte[] raw)throws Exception{
        if(raw.length<1||raw.length>65536)throw new IOException("Invalid certificate size");
        ByteArrayInputStream in=new ByteArrayInputStream(raw);
        X509Certificate cert=(X509Certificate)CertificateFactory.getInstance("X.509").generateCertificate(in);
        if(in.available()!=0||!Arrays.equals(cert.getEncoded(),raw))throw new IOException("Expected exact DER certificate");
        cert.checkValidity();return cert;
    }
    static void verifyLocal(byte[] cert,byte[] key)throws Exception{
        X509Certificate parsed=certificate(cert);
        PrivateKey privateKey=KeyFactory.getInstance("EC").generatePrivate(new PKCS8EncodedKeySpec(key));
        byte[] challenge=new byte[32];new SecureRandom().nextBytes(challenge);
        Signature signature=Signature.getInstance("SHA256withECDSA");signature.initSign(privateKey);signature.update(challenge);byte[] proof=signature.sign();
        signature.initVerify(parsed.getPublicKey());signature.update(challenge);
        if(!signature.verify(proof))throw new IOException("Local identity key mismatch");
    }
    static String id(String v){return UUID.fromString(v).toString();}
    static String digest(String v)throws IOException{if(!v.matches("[a-f0-9]{64}"))throw new IOException("Invalid fingerprint");return v;}
    static JSONArray rows(Object value,int limit)throws IOException{
        if(!(value instanceof JSONArray)||((JSONArray)value).length()>limit)throw new IOException("Invalid account response");return (JSONArray)value;
    }
    private String viewer(byte[] cert)throws Exception{
        String fp=fingerprint(cert),found=null;
        JSONArray rows=rows(rpc("list_native_certificates",new JSONObject()),100);
        for(int i=0;i<rows.length();i++){JSONObject o=rows.getJSONObject(i);String uid=id(o.getString("id"));if(fp.equals(digest(o.getString("public_key_fingerprint")))){if(found!=null)throw new IOException("Duplicate local device");found=uid;}}
        if(found==null)throw new IOException("Register this device first");return found;
    }
    synchronized String register(String name,byte[] cert,byte[] key)throws Exception{
        verifyLocal(cert,key);name=name.trim();if(name.isEmpty()||name.length()>120)throw new IOException("Enter a device name");
        return id((String)rpc("register_native_certificate",obj("p_name",name,"p_certificate_hex",hex(cert))));
    }
    static final class Invite{
        final String id,host,fp,name;Invite(JSONObject o)throws Exception{
            id=CloudAccount.id(o.getString("id"));host=CloudAccount.id(o.getString("host_id"));fp=digest(o.getString("host_fingerprint"));name=o.getString("host_name");
            if(name.isEmpty()||name.length()>120)throw new IOException("Invalid host name");
        }
        public String toString(){return name+" · "+fp.substring(0,16);}
    }
    synchronized List<Invite> invitations(byte[] cert)throws Exception{
        JSONArray a=rows(rpc("list_native_invites",obj("p_viewer",viewer(cert))),5);
        ArrayList<Invite> result=new ArrayList<>();for(int i=0;i<a.length();i++)result.add(new Invite(a.getJSONObject(i)));return result;
    }
    static String endpoint(String ip,int port)throws IOException{
        String[] octets=ip.split("\\.",-1);if(octets.length!=4||port<1||port>65535)throw new IOException("Invalid private endpoint");
        int[] a=new int[4];for(int i=0;i<4;i++){if(!octets[i].matches("0|[1-9][0-9]{0,2}"))throw new IOException("Invalid IPv4");a[i]=Integer.parseInt(octets[i]);if(a[i]>255)throw new IOException("Invalid IPv4");}
        if(!(a[0]==10||a[0]==172&&a[1]>=16&&a[1]<=31||a[0]==192&&a[1]==168||a[0]==100&&a[1]>=64&&a[1]<=127))throw new IOException("Private LAN/VPN only");
        return ip+":"+port;
    }
    static final class Connection{final String address,token;final byte[] cert;Connection(String a,String t,byte[] c){address=a;token=t;cert=c;}}
    synchronized Connection claim(Invite invite,byte[] local)throws Exception{
        String viewer=viewer(local);
        JSONArray pins=rows(rpc("read_native_certificate",obj("p_id",invite.host)),1);
        if(pins.length()!=1)throw new IOException("Host revoked or unavailable");
        JSONObject pin=pins.getJSONObject(0);byte[] cert=unhex(pin.getString("certificate_hex"));
        if(!invite.host.equals(id(pin.getString("id")))||!invite.fp.equals(digest(pin.getString("public_key_fingerprint")))||!invite.fp.equals(fingerprint(cert)))throw new IOException("Host fingerprint changed");
        certificate(cert);
        JSONArray claims=rows(rpc("claim_native_invite",obj("p_id",invite.id,"p_viewer",viewer)),1);
        if(claims.length()!=1)throw new IOException("Invitation expired or already claimed");
        JSONObject c=claims.getJSONObject(0);
        if(!invite.host.equals(id(c.getString("host_id")))||!invite.fp.equals(digest(c.getString("host_fingerprint"))))throw new IOException("Invitation identity mismatch");
        return new Connection(endpoint(c.getString("endpoint"),c.getInt("port")),digest(c.getString("pairing_token")),cert);
    }
}
