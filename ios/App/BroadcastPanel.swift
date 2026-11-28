import SwiftUI
import ReplayKit
import UniformTypeIdentifiers
import UIKit

struct SystemBroadcastPicker:UIViewRepresentable {
    func makeUIView(context:Context)->RPSystemBroadcastPickerView{
        let picker=RPSystemBroadcastPickerView(frame:CGRect(x:0,y:0,width:60,height:60))
        picker.preferredExtension=BroadcastConfig.extensionID;picker.showsMicrophoneButton=false
        return picker
    }
    func updateUIView(_ view:RPSystemBroadcastPickerView,context:Context){}
}
struct BroadcastPanel:View {
    @Environment(\.dismiss) private var dismiss
    @State private var bind=""
    @State private var viewer:Data?
    @State private var importing=false
    @State private var exporting=false
    @State private var confirming=false
    @State private var publicCert=PublicCertificate(data:Data())
    @State private var draft:BroadcastConfig?
    @State private var armed=false
    @State private var deadline:TimeInterval=0
    @State private var status="Prepare a single approved viewer before opening the system broadcast picker."
    var body:some View{
        NavigationStack{
            ScrollView{VStack(alignment:.leading,spacing:16){
                Text("Share the entire device").font(.title2.bold())
                Text("ReplayKit system broadcast. Other apps may be visible to the approved viewer. Do not open sensitive content while sharing. Stop through iOS Control Center or its recording indicator. Audio and remote control are disabled.").font(.subheadline)
                if !armed && draft==nil{
                    TextField("This device’s private IPv4:port",text:$bind).textFieldStyle(.roundedBorder).keyboardType(.numbersAndPunctuation).autocorrectionDisabled()
                    Button("Choose approved viewer certificate"){importing=true}
                    if let viewer{Text(BroadcastConfig.fingerprint(viewer)).font(.caption.monospaced()).textSelection(.enabled)}
                    Button("Prepare broadcast"){confirming=true}.buttonStyle(.borderedProminent).disabled(viewer==nil || !BroadcastConfig.endpoint(bind))
                }
                if let draft,!armed{
                    Text("Give the following details and exported temporary public certificate only to the approved viewer. They will disappear before broadcasting.")
                    Text(draft.bind).textSelection(.enabled)
                    Text(draft.token).font(.caption.monospaced()).textSelection(.enabled)
                    Text(BroadcastConfig.fingerprint(draft.certificate)).font(.caption.monospaced()).textSelection(.enabled)
                    Button("Export temporary host public certificate"){publicCert=PublicCertificate(data:draft.certificate);exporting=true}
                    Button("Arm system broadcast"){stage(draft)}.buttonStyle(.borderedProminent)
                    Button("Discard",role:.destructive){cancel()}
                }
                if armed{
                    Text("Start using the system broadcast button within 90 seconds. Select Confluence Broadcast and confirm Start Broadcast.")
                    SystemBroadcastPicker().frame(width:60,height:60).accessibilityLabel("Open system broadcast picker")
                    Button("Cancel unused preparation",role:.destructive){cancel()}
                    Text("Once started, use the system recording indicator or Control Center to stop. Canceling preparation does not stop an already running broadcast.").font(.caption)
                }
                Text(status).font(.footnote)
            }.padding()}.navigationTitle("Device broadcast").toolbar{ToolbarItem(placement:.cancellationAction){Button("Done"){dismiss()}}}
            .fileImporter(isPresented:$importing,allowedContentTypes:[.data]){result in viewer=try? DeviceIdentity.importPin(result.get())}
            .fileExporter(isPresented:$exporting,document:publicCert,contentType:.data,defaultFilename:"confluence-broadcast-host.der"){_ in}
            .alert("Approve viewer",isPresented:$confirming){
                Button("Cancel",role:.cancel){}
                Button("Prepare"){prepare()}
            }message:{Text("Independently verify this viewer fingerprint:\n"+(viewer.map(BroadcastConfig.fingerprint) ?? "")+"\nThe approved viewer can see your entire device during broadcasting.")}
        }
    }
    private func prepare(){
        do{
            guard let viewer,BroadcastConfig.endpoint(bind),BroadcastConfig.validDER(viewer) else{throw BroadcastError.invalid}
            _=try BroadcastConfig.folder()
            let dir=FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString,isDirectory:true)
            try FileManager.default.createDirectory(at:dir,withIntermediateDirectories:false,attributes:[.protectionKey:FileProtectionType.complete])
            defer{try? FileManager.default.removeItem(at:dir)}
            let c=dir.appendingPathComponent("host.der"),k=dir.appendingPathComponent("host.key")
            guard cf_ios_generate(c.path,k.path)==0 else{throw BroadcastError.unavailable}
            let cert=try Data(contentsOf:c),key=try Data(contentsOf:k)
            let config=BroadcastConfig(bind:bind,certificate:cert,privateKey:key,viewer:viewer,token:try BroadcastConfig.randomToken(),created:Date().timeIntervalSince1970)
            try config.validate();draft=config;status="Temporary identity prepared. Export public certificate and share pairing details."
        }catch{status="Broadcast preparation failed. A signed app and shared App Group are required."}
    }
    private func stage(_ config:BroadcastConfig){
        do{
            // Refresh only the short handoff deadline, not identity or token. Discard old drafts.
            guard Date().timeIntervalSince1970-config.created<=300 else{throw BroadcastError.expired}
            let fresh=BroadcastConfig(bind:config.bind,certificate:config.certificate,privateKey:config.privateKey,viewer:config.viewer,token:config.token,created:Date().timeIntervalSince1970)
            try fresh.stage(BroadcastConfig.folder());draft=nil;publicCert=PublicCertificate(data:Data());armed=true;deadline=fresh.created+BroadcastConfig.lifetime
            status="Prepared for the system picker. No capture has started."
            let expiry=deadline
            Task{@MainActor in try? await Task.sleep(nanoseconds:90_000_000_000);if deadline==expiry && armed{cancel();status="Preparation expired. If already broadcasting, use the system stop control."}}
        }catch{cancel();status="Preparation expired or could not be written. Prepare again."}
    }
    private func cancel(){
        if let folder=try? BroadcastConfig.folder(){BroadcastConfig.cancel(folder)}
        draft=nil;publicCert=PublicCertificate(data:Data());armed=false;deadline=0
    }
}
