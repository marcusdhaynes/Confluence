fn main(){
    use std::io::Write;
    let dir=std::path::Path::new("icons");
    std::fs::create_dir_all(dir).unwrap();
    let mut f=std::fs::File::create(dir.join("icon.ico")).unwrap();
    // A standard 32x32, 32-bit ICO; generated reproducibly for Windows resources.
    let mut bytes=vec![0,0,1,0,1,0,32,32,0,0,1,0,32,0];
    let size=40u32+32*32*4+32*4;
    bytes.extend(size.to_le_bytes());bytes.extend(22u32.to_le_bytes());
    bytes.extend(40u32.to_le_bytes());bytes.extend(32i32.to_le_bytes());bytes.extend(64i32.to_le_bytes());
    bytes.extend(1u16.to_le_bytes());bytes.extend(32u16.to_le_bytes());
    bytes.extend([0u8;24]);
    for y in 0..32{for x in 0..32{
        let edge=x>=5&&x<=26&&y>=7&&y<=24&&(x==5||x==26||y==7||y==24);
        bytes.extend(if edge{[240,211,173,255]}else{[72,45,32,255]});
    }}
    bytes.extend([0u8;128]);f.write_all(&bytes).unwrap();
    tauri_build::build();
}
