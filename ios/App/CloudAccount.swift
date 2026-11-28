import Foundation
import SwiftUI

enum CloudError:Error {case invalid,signIn,expired}
struct Invitation:Identifiable,Equatable {
    let id:String,host:String,fingerprint:String,name:String
    init(_ row:[String:Any]) throws {
        id=try CloudAccount.uuid(row["id"]);host=try CloudAccount.uuid(row["host_id"]);fingerprint=try CloudAccount.digest(row["host_fingerprint"])
        guard let n=row["host_name"] as? String,!n.isEmpty,n.count<=120 else{throw CloudError.invalid};name=n
    }
}
struct CloudConnection {let address:String,token:String,pin:Data,deadline:TimeInterval}
final class NoRedirect:NSObject,URLSessionTaskDelegate {
    func urlSession(_ session:URLSession,task:URLSessionTask,willPerformHTTPRedirection response:HTTPURLResponse,newRequest request:URLRequest,completionHandler:@escaping(URLRequest?)->Void){completionHandler(nil)}
}
actor CloudAccount {
    typealias Transport = (String,[String:Any],String?) async throws -> Any
    private let transport:Transport
    private var access:String?,refresh:String?,expires:TimeInterval=0
    init(transport:@escaping Transport=CloudAccount.request){self.transport=transport}
    static func request(_ path:String,_ body:[String:Any],_ token:String?) async throws -> Any {
        let base="https://tbrqqjrzknhdnwcpkqro.supabase.co"
        guard let url=URL(string:base+path),url.host=="tbrqqjrzknhdnwcpkqro.supabase.co",url.scheme=="https" else{throw CloudError.invalid}
        let cfg=URLSessionConfiguration.ephemeral;cfg.timeoutIntervalForRequest=15;cfg.timeoutIntervalForResource=20;cfg.httpShouldSetCookies=false;cfg.urlCache=nil
        let session=URLSession(configuration:cfg,delegate:NoRedirect(),delegateQueue:nil);defer{session.invalidateAndCancel()}
        var req=URLRequest(url:url);req.httpMethod="POST";req.setValue("application/json",forHTTPHeaderField:"Content-Type");req.setValue("no-store",forHTTPHeaderField:"Cache-Control")
        req.setValue("sb_publishable_BlALANbrrBPf_0IHiuL7HQ_55P6XiTS",forHTTPHeaderField:"apikey")
        if let token{req.setValue("Bearer "+token,forHTTPHeaderField:"Authorization")}
        req.httpBody=try JSONSerialization.data(withJSONObject:body)
        let (bytes,response)=try await session.bytes(for:req)
        guard let http=response as? HTTPURLResponse,(200..<300).contains(http.statusCode),http.expectedContentLength<=1048576 else{throw CloudError.invalid}
        var data=Data();for try await b in bytes{guard data.count<1048576 else{throw CloudError.invalid};data.append(b)}
        return data.isEmpty ? NSNull():try JSONSerialization.jsonObject(with:data,options:.fragmentsAllowed)
    }
    private func set(_ raw:Any)throws{
        guard let o=raw as? [String:Any],let a=o["access_token"] as? String,let r=o["refresh_token"] as? String,!a.isEmpty,!r.isEmpty,let seconds=o["expires_in"] as? Double,seconds>0,seconds<=86400 else{throw CloudError.invalid}
        access=a;refresh=r;expires=ProcessInfo.processInfo.systemUptime+seconds
    }
    func clear(){access=nil;refresh=nil;expires=0}
    func signIn(email:String,password:String)async throws{
        clear();guard !email.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty,!password.isEmpty else{throw CloudError.signIn}
        try set(await transport("/auth/v1/token?grant_type=password",["email":email.trimmingCharacters(in:.whitespacesAndNewlines),"password":password],nil))
    }
    func signOut()async throws{let token=access;clear();if let token{_=try await transport("/auth/v1/logout?scope=local",[:],token)}}
    private func rpc(_ name:String,_ args:[String:Any]=[:])async throws->Any{
        guard access != nil else{throw CloudError.signIn}
        if ProcessInfo.processInfo.systemUptime+30>=expires{
            guard let refresh else{throw CloudError.signIn}
            do{try set(await transport("/auth/v1/token?grant_type=refresh_token",["refresh_token":refresh],nil))}catch{clear();throw error}
        }
        return try await transport("/rest/v1/rpc/confluence_"+name,args,access)
    }
    static func uuid(_ raw:Any?)throws->String{guard let s=raw as? String,let u=UUID(uuidString:s) else{throw CloudError.invalid};return u.uuidString.lowercased()}
    static func digest(_ raw:Any?)throws->String{guard let s=raw as? String,s.utf8.count==64,s.utf8.allSatisfy({(48...57).contains($0)||(97...102).contains($0)}) else{throw CloudError.invalid};return s}
    static func hex(_ data:Data)->String{data.map{String(format:"%02x",$0)}.joined()}
    static func unhex(_ raw:Any?)throws->Data{
        guard let s=raw as? String,s.utf8.count>=2,s.utf8.count<=131072,s.utf8.count%2==0 else{throw CloudError.invalid}
        let chars=Array(s.utf8);func digit(_ c:UInt8)throws->UInt8{if (48...57).contains(c){return c-48};if (97...102).contains(c){return c-87};throw CloudError.invalid}
        var data=Data();for i in stride(from:0,to:chars.count,by:2){data.append(try digit(chars[i])*16+digit(chars[i+1]))};return data
    }
    static func rows(_ raw:Any,limit:Int)throws->[[String:Any]]{guard let rows=raw as? [[String:Any]],rows.count<=limit else{throw CloudError.invalid};return rows}
    static func endpoint(_ raw:Any?,_ port:Any?)throws->String{
        guard let ip=raw as? String,let p=port as? Int,(1...65535).contains(p) else{throw CloudError.invalid}
        let parts=ip.split(separator:".",omittingEmptySubsequences:false);guard parts.count==4 else{throw CloudError.invalid}
        let a=parts.compactMap{UInt8($0)};guard a.count==4,a.map({String($0)}).joined(separator:".")==ip,
            a[0]==10 || a[0]==172&&(16...31).contains(a[1]) || a[0]==192&&a[1]==168 || a[0]==100&&(64...127).contains(a[1]) else{throw CloudError.invalid}
        return ip+":"+String(p)
    }
    private func viewer(_ cert:Data)async throws->String{
        let fp=DeviceIdentity.fingerprint(cert)
        let rows=try Self.rows(await rpc("list_native_certificates"),limit:100)
        let matches=try rows.filter{try Self.digest($0["public_key_fingerprint"])==fp}
        guard matches.count==1 else{throw CloudError.invalid};return try Self.uuid(matches[0]["id"])
    }
    func register(name:String,cert:Data,key:Data)async throws->String{
        let name=name.trimmingCharacters(in:.whitespacesAndNewlines)
        guard !name.isEmpty,name.count<=120,DeviceIdentity.valid(cert),cert.count<=65536,key.count<=65536 else{throw CloudError.invalid}
        let valid=cert.withUnsafeBytes{c in key.withUnsafeBytes{k in cf_ios_check_identity(c.bindMemory(to:UInt8.self).baseAddress,c.count,k.bindMemory(to:UInt8.self).baseAddress,k.count)}}
        guard valid==0 else{throw CloudError.invalid}
        return try Self.uuid(await rpc("register_native_certificate",["p_name":name,"p_certificate_hex":Self.hex(cert)]))
    }
    func invitations(cert:Data)async throws->[Invitation]{
        let id=try await viewer(cert)
        return try Self.rows(await rpc("list_native_invites",["p_viewer":id]),limit:5).map(Invitation.init)
    }
    func claim(_ invite:Invitation,cert:Data)async throws->CloudConnection{
        let viewer=try await viewer(cert)
        let pins=try Self.rows(await rpc("read_native_certificate",["p_id":invite.host]),limit:1)
        guard let pin=pins.first,try Self.uuid(pin["id"])==invite.host,try Self.digest(pin["public_key_fingerprint"])==invite.fingerprint else{throw CloudError.invalid}
        let raw=try Self.unhex(pin["certificate_hex"])
        guard DeviceIdentity.valid(raw),DeviceIdentity.fingerprint(raw)==invite.fingerprint else{throw CloudError.invalid}
        let rows=try Self.rows(await rpc("claim_native_invite",["p_id":invite.id,"p_viewer":viewer]),limit:1)
        guard let row=rows.first,try Self.uuid(row["host_id"])==invite.host,try Self.digest(row["host_fingerprint"])==invite.fingerprint else{throw CloudError.expired}
        return CloudConnection(address:try Self.endpoint(row["endpoint"],row["port"]),token:try Self.digest(row["pairing_token"]),pin:raw,deadline:ProcessInfo.processInfo.systemUptime+20)
    }
}
@MainActor final class CloudModel:ObservableObject {
    @Published var signedIn=false
    @Published var busy=false
    @Published var status="Use your existing Confluence account."
    @Published var invites=[Invitation]()
    let account=CloudAccount()
    private var generation=0
    var currentGeneration:Int{generation}
    func cancel(){generation+=1;invites=[];signedIn=false;status="Sign in again";Task{await account.clear()}}
    func work(_ action:@escaping()async throws->Void){
        guard !busy else{return};busy=true;let current=generation
        Task{do{try await action();if generation==current{status="Ready"}}catch{if generation==current{status="Account operation failed. Check sign-in, identity, network or invitation."}}
            if generation != current{await account.clear();signedIn=false;invites=[]}
            busy=false
        }
    }
}
struct CloudPanel:View{
    @ObservedObject var model:CloudModel
    @Environment(\.dismiss) private var dismiss
    @State private var email=""
    @State private var password=""
    @State private var name="Apple mobile"
    @State private var selected:Invitation?
    @State private var confirm=false
    let loaded:(CloudConnection)->Void
    var body:some View{
        NavigationStack{
            Form{
                Text(model.status)
                if model.signedIn{
                    TextField("Device name",text:$name)
                    Button("Register this device"){let label=name;model.work{let (c,k)=try DeviceIdentity.load();_=try await model.account.register(name:label,cert:c,key:k)}}
                    Button("Find invitations"){model.work{let c=try DeviceIdentity.load().0;model.invites=try await model.account.invitations(cert:c)}}
                    ForEach(model.invites){invite in Button{selected=invite;confirm=true}label:{VStack(alignment:.leading){Text(invite.name);Text(invite.fingerprint).font(.caption.monospaced())}}}
                    Button("Sign out",role:.destructive){model.work{model.signedIn=false;model.invites=[];try await model.account.signOut()}}
                }else{
                    TextField("Email",text:$email).keyboardType(.emailAddress).textInputAutocapitalization(.never).autocorrectionDisabled()
                    SecureField("Password",text:$password)
                    Button("Sign in"){let secret=password,login=email;password="";model.work{try await model.account.signIn(email:login,password:secret);model.signedIn=true}}
                }
                if model.busy{ProgressView()}
            }.disabled(model.busy).navigationTitle("Cloud devices").toolbar{ToolbarItem(placement:.cancellationAction){Button("Done"){dismiss()}.disabled(model.busy)}}
            .alert("Confirm host fingerprint",isPresented:$confirm){
                Button("Cancel",role:.cancel){}
                Button("Claim"){if let invite=selected{let generation=model.currentGeneration;model.work{let c=try DeviceIdentity.load().0;let connection=try await model.account.claim(invite,cert:c);guard model.currentGeneration==generation else{return};loaded(connection);dismiss()}}}
            }message:{Text("Verify independently before claiming:\n"+(selected?.fingerprint ?? ""))}
        }.interactiveDismissDisabled(model.busy)
    }
}
