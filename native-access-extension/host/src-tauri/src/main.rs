//! Standalone extension-owned Windows native companion. No browser vault or
//! browser-specific command surface. A private parent pipe is the only IPC.
mod screen_access;
mod device_secrets;
use std::{io::{BufRead,Read,Write},sync::{Mutex,atomic::{AtomicBool,Ordering}}};
use serde_json::{json,Value};
use tauri::{AppHandle,Manager};
#[derive(Default)]
struct WebRequest(Mutex<Option<Value>>);
fn queue_web(app:&AppHandle,value:Value){
    if let Ok(mut pending)=app.state::<WebRequest>().0.lock(){*pending=Some(value);}
}
fn confluence_host_probe(app:&AppHandle,challenge:&str,generation:u64){
    if !screen_access::web_link_pending(app,generation){return;}
    queue_web(app,json!({"mode":"probe","url":format!("https://marcusdhaynes.github.io/Confluence/native-link.html#{challenge}"),
        "event":"confluence-native-connect","detail":challenge}));
}
fn confluence_host_login(app:&AppHandle,challenge:&str,generation:u64){
    if !screen_access::web_link_pending(app,generation){return;}
    queue_web(app,json!({"mode":"open","url":format!("https://marcusdhaynes.github.io/Confluence/?host_link={challenge}#account")}));
}
fn close_confluence_host_probe(app:&AppHandle,_generation:u64){
    queue_web(app,json!({"mode":"close"}));
}
static STARTED:AtomicBool=AtomicBool::new(false);
fn operation(app:&AppHandle,request:Value)->Result<Value,String>{
    let op=request.get("op").and_then(Value::as_str).unwrap_or("");
    if op=="start"{
        if !STARTED.swap(true,Ordering::AcqRel){screen_access::start(app.clone());}
    }else if !STARTED.load(Ordering::Acquire){return Err("Host not started".into());}
    let result=match op{
        "start"|"status"=>screen_access::action(app,"screen-access-get",&Value::Null),
        "connect"=>screen_access::connect_web(app),
        "pause"=>screen_access::action(app,"screen-access-set-enabled",&json!({"enabled":false,"consentVersion":3})),
        "disconnect"=>screen_access::action(app,"screen-access-sign-out",&Value::Null),
        _=>Err("Unsupported extension action".into())
    }?;
    let web=app.state::<WebRequest>().0.lock().map_err(|_|"Web request unavailable")?.take();
    Ok(json!({"ok":true,"state":result,"web":web}))
}
fn serve(app:AppHandle){
    let stdin=std::io::stdin();
    let mut input=stdin.lock();
    let stdout=std::io::stdout();
    let mut output=stdout.lock();
    loop{
        let mut line=String::new();
        let count=match (&mut input).take(65_537).read_line(&mut line){Ok(n)=>n,Err(_)=>break};
        if count==0||count>65_536{break;}
        let response=match serde_json::from_str::<Value>(&line){
            Ok(request)=>operation(&app,request).unwrap_or_else(|e|json!({"ok":false,"message":e})),
            Err(_)=>json!({"ok":false,"message":"Invalid extension command"})
        };
        if writeln!(output,"{}",response).and_then(|_|output.flush()).is_err(){break;}
    }
    // Parent owns the Windows kill-on-close job for this process and all
    // capture descendants. No host can survive extension disable/browser exit.
    std::process::exit(0);
}
fn main(){
    if !std::env::args().any(|a|a=="--extension-host-v1"){return;}
    tauri::Builder::default()
        .manage(screen_access::ScreenAccessState::default())
        .manage(WebRequest::default())
        .setup(|app|{
            let handle=app.handle().clone();std::thread::spawn(move||serve(handle));Ok(())
        })
        .build(tauri::generate_context!()).expect("Confluence companion startup failed")
        .run(|_,event|{if let tauri::RunEvent::ExitRequested{api,..}=event{api.prevent_exit();}});
}
fn confluence_ffmpeg() -> Option<std::ffi::OsString> {
    use std::process::{Command,Stdio};
    let mut candidates=vec![std::ffi::OsString::from("ffmpeg")];
    #[cfg(windows)]
    {
        if let Some(root)=std::env::var_os("ProgramFiles"){
            candidates.push(std::path::PathBuf::from(root).join("ffmpeg").join("bin").join("ffmpeg.exe").into_os_string());
        }
        if let Some(root)=std::env::var_os("ProgramData"){
            candidates.push(std::path::PathBuf::from(root).join("chocolatey").join("bin").join("ffmpeg.exe").into_os_string());
        }
        if let Some(root)=std::env::var_os("LOCALAPPDATA"){
            candidates.push(std::path::PathBuf::from(root).join("Microsoft").join("WinGet").join("Links").join("ffmpeg.exe").into_os_string());
        }
    }
    for candidate in candidates {
        let mut c=Command::new(&candidate);
        c.arg("-version").stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null());
        #[cfg(windows)]{
            use std::os::windows::process::CommandExt;
            c.creation_flags(0x08000000); // CREATE_NO_WINDOW
        }
        if c.status().is_ok_and(|s|s.success()){return Some(candidate);}
    }
    None
}


fn confluence_cached_ffmpeg(cache:&std::path::Path)->Option<std::ffi::OsString>{
    let executable=cache.join("ffmpeg.exe");
    if executable.is_file(){Some(executable.into_os_string())}
    else{confluence_ffmpeg()}
}
// Download the pinned LGPL/GPL multimedia engine only for codecs that need it.
// This keeps Minternet itself a standalone, sub-50MB EXE. It downloads from
// the Windows FFmpeg distributor over TLS; hash verification is mandatory.
// A corrupt archive is never executed. No user media is uploaded.
pub(crate) fn confluence_ensure_ffmpeg(cache:&std::path::Path)->Result<std::ffi::OsString,String>{
    use std::io::{Read,Write};
    use sha2::{Digest,Sha256};
    static INSTALL_LOCK:Mutex<()> = Mutex::new(());
    if let Some(path)=confluence_cached_ffmpeg(cache){return Ok(path);}
    let _guard=INSTALL_LOCK.lock().map_err(|e|e.to_string())?;
    if let Some(path)=confluence_cached_ffmpeg(cache){return Ok(path);}
    std::fs::create_dir_all(cache).map_err(|e|e.to_string())?;
    const URL:&str="https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-9.0.2-essentials_build.zip";
    const SHA256:&str="60f467265b1e312373dbcd92200c2618a74850f98d3d078e94296bb3fa2047ba";
    let archive=cache.join("ffmpeg-package.download");
    let outcome=(|| ->Result<std::ffi::OsString,String>{
        // Independent upstream mirror, same pinned bytes. No TLS/checksum bypass.
        const MIRROR:&str="https://github.com/GyanD/codexffmpeg/releases/download/9.0.2/ffmpeg-9.0.2-essentials_build.zip";
        let mut response=None;
        for url in [URL,MIRROR]{
            if let Ok(r)=ureq::get(url)
                .set("User-Agent","ConfluenceNativeHost/2.0 local-codec-support")
                .timeout(std::time::Duration::from_secs(180)).call(){
                response=Some(r);break;
            }
        }
        let response=response.ok_or("Both verified codec download sources are unavailable")?;
        let mut source=response.into_reader();
        let mut target=std::fs::File::create(&archive).map_err(|e|e.to_string())?;
        let mut digest=Sha256::new();
        let mut bytes=0u64;
        let mut buf=[0u8;64*1024];
        loop{
            let n=source.read(&mut buf).map_err(|e|format!("Codec download interrupted: {e}"))?;
            if n==0{break;}
            bytes+=n as u64;
            if bytes>150_000_000{return Err("Unexpected codec archive size".into());}
            digest.update(&buf[..n]);
            target.write_all(&buf[..n]).map_err(|e|e.to_string())?;
        }
        target.flush().map_err(|e|e.to_string())?;
        drop(target);
        if format!("{:x}",digest.finalize())!=SHA256{
            return Err("Codec download failed SHA-256 verification; installation cancelled".into());
        }
        // Extract one exact file only; never trust ZIP entry paths for writes.
        let source=std::fs::File::open(&archive).map_err(|e|e.to_string())?;
        let mut zipped=zip::ZipArchive::new(source).map_err(|e|e.to_string())?;
        let mut extracted=false;
        let temporary=cache.join("ffmpeg.exe.partial");
        for i in 0..zipped.len(){
            let mut file=zipped.by_index(i).map_err(|e|e.to_string())?;
            let entry=file.name().map_err(|e|e.to_string())?.replace('\\',"/").to_ascii_lowercase();
            if !entry.ends_with("/bin/ffmpeg.exe") || file.is_dir(){continue;}
            if file.size()>240_000_000{
                return Err("Decoded FFmpeg binary exceeds safety size limit".into());
            }
            let mut output=std::fs::File::create(&temporary)
                .map_err(|e|e.to_string())?;
            let written=std::io::copy(&mut file,&mut output).map_err(|e|e.to_string())?;
            if written==0 || written>240_000_000{
                return Err("Codec executable size was invalid".into());
            }
            output.flush().map_err(|e|e.to_string())?;
            drop(output);
            let destination=cache.join("ffmpeg.exe");
            std::fs::rename(&temporary,&destination).map_err(|e|e.to_string())?;
            extracted=true;
            break;
        }
        if !extracted {return Err("Verified codec archive has no ffmpeg.exe".into());}
        std::fs::write(cache.join("FFMPEG-SOURCE.txt"),
            "FFmpeg 9.0.2 essentials Windows build from https://www.gyan.dev/ffmpeg/builds/\nSource code: https://ffmpeg.org/download.html\nLicense: https://ffmpeg.org/legal.html\nDownloaded on demand; no personal media is uploaded.\n")
            .ok();
        Ok(cache.join("ffmpeg.exe").into_os_string())
    })();
    std::fs::remove_file(&archive).ok();
    if outcome.is_err(){std::fs::remove_file(cache.join("ffmpeg.exe.partial")).ok();}
    outcome
}

