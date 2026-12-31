package com.somniel.confluence;
import android.net.Uri;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.concurrent.atomic.AtomicInteger;
import static org.junit.Assert.*;

@RunWith(AndroidJUnit4.class)
public class NativeOAuthTest {
    private static String query(Uri launch,String key){return Uri.parse("https://fixture.invalid/?"+launch.getEncodedFragment()).getQueryParameter(key);}
    private static Uri callback(String nonce,String code){return Uri.parse("com.somniel.confluence://auth/return").buildUpon().appendQueryParameter("nonce",nonce).appendQueryParameter("code",code).build();}
    @Test public void providerPolicyFailClosed()throws Exception{
        String p="{\"schemaVersion\":1,\"disabled\":[],\"enabledCustom\":[\"custom:telegram\"]}";
        NativeProviderPolicy.Availability a=NativeProviderPolicy.parse("{\"external\":{\"google\":true}}",p);
        assertTrue(a.enabled("google"));assertTrue(a.enabled("custom:telegram"));assertFalse(a.enabled("apple"));
        a=NativeProviderPolicy.parse("{\"external\":{\"google\":true}}",p.replace("[]","[\"google\",\"custom:telegram\"]"));
        assertFalse(a.google);assertFalse(a.telegram);
        for(String bad:new String[]{"{}","{\"schemaVersion\":1,\"schemaVersion\":1,\"disabled\":[],\"enabledCustom\":[]}",p.replace("\"custom:telegram\"","\"custom:telegram\",\"custom:telegram\"")})try{NativeProviderPolicy.parse("{\"external\":{\"google\":true}}",bad);fail("Invalid policy accepted");}catch(Exception expected){}
        assertFalse(NativeProviderPolicy.parse("{\"external\":{\"google\":\"true\"}}",p).google);
    }
    @Test public void nativeStateChallengeWrongNonceExpiryReplayAndCancel()throws Exception{
        for(String provider:new String[]{"google","custom:telegram"}){
            NativeOAuthFlow f=new NativeOAuthFlow();Uri launch=f.begin(provider,1000);String nonce=query(launch,"nonce"),challenge=query(launch,"challenge");
            assertEquals(NativeOAuthFlow.LAUNCH,launch.buildUpon().fragment(null).build().toString());
            assertEquals(provider,query(launch,"provider"));assertTrue(nonce.matches("[A-Za-z0-9_-]{32}"));assertTrue(challenge.matches("[A-Za-z0-9_-]{43}"));
            assertNull(f.consume(callback("x".repeat(32),"synthetic"),1001));
            assertNull(f.consume(Uri.parse(callback(nonce,"synthetic").toString()+"&code=duplicate"),1001));
            assertNull(f.consume(Uri.parse("https://auth/return?nonce="+nonce+"&code=synthetic"),1001));
            assertTrue(f.matches(callback(nonce,"synthetic"),1001));
            NativeOAuthFlow.Result r=f.consume(callback(nonce,"synthetic"),1001);assertNotNull(r);assertFalse(r.cancelled);
            assertEquals(challenge,NativeOAuthFlow.b64(MessageDigest.getInstance("SHA-256").digest(r.verifier.getBytes(StandardCharsets.UTF_8))));
            assertNull(f.consume(callback(nonce,"synthetic"),1002));
            nonce=query(f.begin(provider,1000),"nonce");assertNull(f.consume(callback(nonce,"synthetic"),301001));
            nonce=query(f.begin(provider,1000),"nonce");r=f.consume(Uri.parse("com.somniel.confluence://auth/return?nonce="+nonce+"&error=cancelled"),1001);
            assertTrue(r.cancelled);assertNull(r.verifier);assertNull(r.code);assertNull(f.consume(callback(nonce,"synthetic"),1002));
        }
    }
    @Test public void onlyVerifiedOwnAccountCanBecomeSignedIn()throws Exception{
        final String uid="00000000-0000-4000-8000-000000000001";AtomicInteger tokenPosts=new AtomicInteger(),userReads=new AtomicInteger();
        CloudAccount account=new CloudAccount(new CloudAccount.Transport(){
            public Object post(String path,JSONObject body,String bearer)throws Exception{
                assertEquals("/auth/v1/token?grant_type=pkce",path);assertEquals("synthetic",body.getString("auth_code"));assertEquals("v".repeat(43),body.getString("code_verifier"));assertNull(bearer);tokenPosts.incrementAndGet();
                return new JSONObject().put("access_token","synthetic-access").put("refresh_token","synthetic-refresh").put("expires_in",3600).put("user",new JSONObject().put("id",uid));
            }
            public Object get(String path,String bearer)throws Exception{
                assertEquals("/auth/v1/user",path);assertEquals("synthetic-access",bearer);userReads.incrementAndGet();return new JSONObject().put("id",uid);
            }
        });
        assertFalse(account.signedIn());account.exchangeNativeCode("synthetic","v".repeat(43));assertTrue(account.signedIn());assertEquals(1,tokenPosts.get());assertEquals(1,userReads.get());account.clear();assertFalse(account.signedIn());
        CloudAccount mismatch=new CloudAccount(new CloudAccount.Transport(){
            public Object post(String path,JSONObject body,String bearer)throws Exception{return new JSONObject().put("access_token","synthetic-access").put("refresh_token","synthetic-refresh").put("expires_in",3600).put("user",new JSONObject().put("id",uid));}
            public Object get(String path,String bearer)throws Exception{return new JSONObject().put("id","00000000-0000-4000-8000-000000000002");}
        });
        try{mismatch.exchangeNativeCode("synthetic","v".repeat(43));fail("Mismatched verified user accepted");}catch(Exception expected){}
        assertFalse(mismatch.signedIn());
    }
}
