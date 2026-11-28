//! Explicitly pinned mutual TLS identities, using the TLS handshake's proof
//! of possession rather than a separate custom signature protocol.
use anyhow::{ensure,Context,Result};
use quinn::{ClientConfig,ServerConfig,Connection,crypto::rustls::{QuicClientConfig,QuicServerConfig}};
use rustls::{RootCertStore,pki_types::{CertificateDer,PrivateKeyDer}};
use std::sync::Arc;
use super::{load_certs,load_key};

pub fn pin(path:&str)->Result<CertificateDer<'static>>{
    let cert=load_certs(path)?.remove(0);
    ensure!(cert.as_ref().len()<=65536,"certificate exceeds 64 KiB");
    Ok(cert)
}
pub fn validate_public(path:&str)->Result<()>{let cert=pin(path)?;roots(&cert)?;Ok(())}
fn roots(cert:&CertificateDer<'static>)->Result<Arc<RootCertStore>>{
    let mut store=RootCertStore::empty();
    store.add(cert.clone())?;
    Ok(Arc::new(store))
}
pub fn server(cert:&str,key:&str,viewer:Option<&CertificateDer<'static>>)->Result<ServerConfig>{
    let certs=load_certs(cert)?;
    let key=load_key(key)?;
    match viewer{
        None=>Ok(ServerConfig::with_single_cert(certs,key)?),
        Some(viewer)=>mutual_server(certs,key,viewer),
    }
}
fn mutual_server(certs:Vec<CertificateDer<'static>>,key:PrivateKeyDer<'static>,viewer:&CertificateDer<'static>)->Result<ServerConfig>{
    let verifier=rustls::server::WebPkiClientVerifier::builder(roots(viewer)?).build()?;
    let mut tls=rustls::ServerConfig::builder()
        .with_client_cert_verifier(verifier)
        .with_single_cert(certs,key)?;
    // Require a full authenticated handshake, including on recovery.
    tls.send_tls13_tickets=0;
    tls.session_storage=Arc::new(rustls::server::NoServerSessionStorage{});
    Ok(ServerConfig::with_crypto(Arc::new(QuicServerConfig::try_from(tls)?)))
}
pub fn client(host:&CertificateDer<'static>,viewer:Option<(&str,&str)>)->Result<ClientConfig>{
    match viewer{
        None=>Ok(ClientConfig::with_root_certificates(roots(host)?)?),
        Some((cert,key))=>{
            let mut tls=rustls::ClientConfig::builder()
                .with_root_certificates(roots(host)?)
                .with_client_auth_cert(load_certs(cert)?,load_key(key)?)?;
            tls.resumption=rustls::client::Resumption::disabled();
            Ok(ClientConfig::new(Arc::new(QuicClientConfig::try_from(tls)?)))
        }
    }
}
pub fn check(c:&Connection,expected:&CertificateDer<'static>)->Result<()>{
    let identity=c.peer_identity().context("peer did not supply a certificate")?;
    let chain=identity.downcast::<Vec<CertificateDer<'static>>>()
        .map_err(|_|anyhow::anyhow!("unexpected peer identity type"))?;
    // Root validation alone would also allow a descendant certificate.
    // Require the exact explicitly trusted leaf, not just a trusted issuer.
    ensure!(chain.len()==1&&chain[0].as_ref()==expected.as_ref(),"peer certificate does not match approved device");
    Ok(())
}
