//! Real QUIC loopback diagnostic. No capture, remote input or public listener.
use anyhow::{ensure, Context, Result};
use bytes::Bytes;
use confluence_engine::packet::{fragment, Assembler, Packet};
use quinn::{ClientConfig, Endpoint, ServerConfig};
use rustls::pki_types::{CertificateDer, PrivatePkcs8KeyDer};
use std::{net::{Ipv4Addr,SocketAddr},sync::Arc,time::{Duration,Instant}};
use tokio::time::timeout;

fn endpoints()->Result<(Endpoint,Endpoint)>{
    let generated=rcgen::generate_simple_self_signed(vec!["localhost".into()])?;
    let cert:CertificateDer<'static>=generated.cert.der().clone();
    let key=PrivatePkcs8KeyDer::from(generated.key_pair.serialize_der());
    let server_config=ServerConfig::with_single_cert(vec![cert.clone()],key.into())?;
    let addr=SocketAddr::from((Ipv4Addr::LOCALHOST,0));
    let server=Endpoint::server(server_config,addr)?;
    // Trust only the certificate generated for this local diagnostic.
    let mut roots=rustls::RootCertStore::empty();
    roots.add(cert)?;
    let mut client=Endpoint::client(addr)?;
    client.set_default_client_config(ClientConfig::with_root_certificates(Arc::new(roots))?);
    Ok((server,client))
}
async fn probe()->Result<()>{
    let (server,client)=endpoints()?;
    let address=server.local_addr()?;
    let accepted=async{let incoming=server.accept().await.context("server closed")?;Ok::<_,anyhow::Error>(incoming.await?)};
    let connected=async{Ok::<_,anyhow::Error>(client.connect(address,"localhost")?.await?)};
    let (host,viewer)=tokio::try_join!(accepted,connected)?;
    // Reliable control stream with protocol version negotiation.
    let control_host=async{
        let (mut send,mut recv)=host.accept_bi().await?;
        let request=recv.read_to_end(32).await?;
        ensure!(request==b"CONFLUENCE/1","protocol mismatch");
        send.write_all(b"OK/1").await?;send.finish()?;
        Ok::<_,anyhow::Error>(())
    };
    let control_viewer=async{
        let (mut send,mut recv)=viewer.open_bi().await?;
        send.write_all(b"CONFLUENCE/1").await?;send.finish()?;
        ensure!(recv.read_to_end(32).await?==b"OK/1","invalid response");
        Ok::<_,anyhow::Error>(())
    };
    tokio::try_join!(control_host,control_viewer)?;
    let original:Vec<u8>=(0..2500).map(|i|(i%251) as u8).collect();
    let packets=fragment(1,&original,true).map_err(|e|anyhow::anyhow!("fragment: {e:?}"))?;
    let max=host.max_datagram_size().context("datagrams not negotiated")?;
    let start=Instant::now();
    // Drop shard 1 deliberately; remaining packets travel over real QUIC datagrams.
    for (index,packet) in packets.iter().enumerate(){
        if index==1{continue;}
        let bytes=packet.encode().map_err(|e|anyhow::anyhow!("encode: {e:?}"))?;
        ensure!(bytes.len()<=max,"path datagram budget too small");
        host.send_datagram(Bytes::from(bytes))?;
        let received=viewer.read_datagram().await?;
        ensure!(received.len()<=max,"invalid datagram");
        // Confirm each send to keep this diagnostic deterministic on loopback.
        viewer.send_datagram(received)?;
        let echoed=host.read_datagram().await?;
        ensure!(echoed.as_ref()==packet.encode().map_err(|e|anyhow::anyhow!("{e:?}"))?.as_slice(),"echo mismatch");
    }
    // Second pass exercises live receive/reassembly with an intentional erasure.
    let mut assembler=Assembler::new(3000);
    let mut recovered=None;
    for (index,packet) in packets.into_iter().enumerate(){
        if index==1{continue;}
        host.send_datagram(Bytes::from(packet.encode().map_err(|e|anyhow::anyhow!("{e:?}"))?))?;
        let received=viewer.read_datagram().await?;
        let p=Packet::decode(&received).map_err(|e|anyhow::anyhow!("{e:?}"))?;
        recovered=assembler.push(p,start.elapsed().as_millis() as u64).map_err(|e|anyhow::anyhow!("{e:?}"))?.or(recovered);
    }
    ensure!(recovered.as_deref()==Some(original.as_slice()),"frame recovery mismatch");
    println!("PASS: TLS-validated QUIC, reliable control, datagrams, one erased shard recovered; elapsed {:?} (loopback diagnostic, not video latency)",start.elapsed());
    host.close(0u32.into(),b"done");viewer.close(0u32.into(),b"done");
    server.wait_idle().await;client.wait_idle().await;
    Ok(())
}
#[tokio::main]
async fn main()->Result<()>{timeout(Duration::from_secs(15),probe()).await.context("diagnostic timed out")??;Ok(())}
#[cfg(test)]
mod tests{
    #[tokio::test]
    async fn encrypted_loopback(){tokio::time::timeout(std::time::Duration::from_secs(15),super::probe()).await.unwrap().unwrap();}
}
