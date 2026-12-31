import assert from 'node:assert/strict';
import { chromium } from 'playwright';
import { readFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
const origin='https://marcusdhaynes.github.io',home=origin+'/Confluence/',api='https://tbrqqjrzknhdnwcpkqro.supabase.co';
const browser=await chromium.launch({headless:true});
try {
 for(const [id,provider] of [['google','google'],['telegram','custom:telegram']]){
  const context=await browser.newContext({serviceWorkers:'block'});
  let authorize,exchange;
  await context.route(origin+'/**',async route=>{
   const u=new URL(route.request().url());
   if(u.pathname==='/Somniel/somniel-login/provider-availability.json')return route.fulfill({json:{schemaVersion:1,disabled:[],enabledCustom:['custom:telegram']}});
   if(u.pathname.startsWith('/Confluence/')){
    const name=u.pathname.slice('/Confluence/'.length)||'index.html';
    const mime=name.endsWith('.mjs')?'text/javascript':name.endsWith('.css')?'text/css':name.endsWith('.svg')?'image/svg+xml':'text/html';
    try{return await route.fulfill({contentType:mime,body:await readFile(new URL('../web/'+name,import.meta.url))});}catch{}
   }
   return route.fulfill({status:404,body:'Not found'});
  });
  await context.route(api+'/**',async route=>{
   const req=route.request(),u=new URL(req.url()),headers={'access-control-allow-origin':origin,'access-control-allow-headers':'apikey,authorization,content-type','access-control-allow-methods':'GET,POST,OPTIONS'};
   const json=body=>route.fulfill({headers,json:body});
   if(req.method()==='OPTIONS')return route.fulfill({status:204,headers});
   if(u.pathname==='/auth/v1/settings')return json({external:{google:true}});
   if(u.pathname==='/auth/v1/authorize'){
    authorize=u;assert.equal(u.searchParams.get('redirect_to'),home);assert.equal(u.searchParams.get('provider'),provider);assert.equal(u.searchParams.get('code_challenge_method'),'s256');
    return route.fulfill({status:302,headers:{...headers,location:home+'?code=synthetic-'+id}});
   }
   if(u.pathname==='/auth/v1/token'&&u.searchParams.get('grant_type')==='pkce'){
    exchange=req.postDataJSON();assert.equal(exchange.auth_code,'synthetic-'+id);assert.equal(createHash('sha256').update(exchange.code_verifier).digest('base64url'),authorize.searchParams.get('code_challenge'));
    return json({access_token:'synthetic-access',refresh_token:'synthetic-refresh',expires_in:3600});
   }
   if(u.pathname==='/auth/v1/user')return json({id:'synthetic-owner',email:'synthetic@example.invalid'});
   if(u.pathname==='/rest/v1/somniel_usernames')return json([{username:'synthetic'}]);
   return json([]);
  });
  try{
   const page=await context.newPage();
   await page.goto(home+'#account');
   const button=page.locator('#oauth-'+id);
   await button.waitFor({state:'visible'});
   await page.waitForFunction(id=>!document.getElementById('oauth-'+id).disabled,id);
   await button.click();
   for(let i=0;i<100&&!exchange;i++)await page.waitForTimeout(100);
   await page.waitForFunction(()=>!location.search.includes('code='),null,{timeout:15000});
   assert.ok(exchange,'actual hosted app exchanged code');assert.ok(authorize);
   assert.equal(new URL(page.url()).origin+new URL(page.url()).pathname,home);
   console.log('PASS actual hosted Confluence '+id+' button and synthetic PKCE callback; no real identity or messaging accessed');
  }finally{await context.close();}
 }
}finally{await browser.close();}
