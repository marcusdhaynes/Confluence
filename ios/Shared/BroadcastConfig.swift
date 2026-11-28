import Foundation
import Security
import CryptoKit

enum BroadcastError:Error {case invalid,unavailable,expired}
struct BroadcastConfig:Codable {
    let bind:String
    let certificate:Data
    let privateKey:Data
    let viewer:Data
    let token:String
    let created:TimeInterval
    static let group="group.com.somniel.confluence"
    static let extensionID="com.somniel.confluence.ios.broadcast"
    static let lifetime:TimeInterval=90
    static func folder()throws->URL{
        guard let root=FileManager.default.containerURL(forSecurityApplicationGroupIdentifier:group) else{throw BroadcastError.unavailable}
        let dir=root.appendingPathComponent("Broadcast",isDirectory:true)
        try FileManager.default.createDirectory(at:dir,withIntermediateDirectories:true,attributes:[.protectionKey:FileProtectionType.complete])
        var mutable=dir;var values=URLResourceValues();values.isExcludedFromBackup=true;try mutable.setResourceValues(values)
        return dir
    }
    static func endpoint(_ value:String)->Bool{
        let parts=value.split(separator:":",omittingEmptySubsequences:false)
        guard parts.count==2,let port=Int(parts[1]),(1...65535).contains(port),String(port)==parts[1] else{return false}
        let octets=parts[0].split(separator:".",omittingEmptySubsequences:false)
        let a=octets.compactMap{UInt8($0)}
        return octets.count==4 && a.count==4 && a.map{String($0)}.joined(separator:".")==parts[0] &&
            (a[0]==10 || a[0]==172 && (16...31).contains(a[1]) || a[0]==192 && a[1]==168 || a[0]==100 && (64...127).contains(a[1]))
    }
    static func validDER(_ data:Data)->Bool{
        guard !data.isEmpty,data.count<=65536,let c=SecCertificateCreateWithData(nil,data as CFData) else{return false}
        return SecCertificateCopyData(c) as Data == data
    }
    static func fingerprint(_ data:Data)->String{SHA256.hash(data:data).map{String(format:"%02x",$0)}.joined()}
    func validate(now:TimeInterval=Date().timeIntervalSince1970)throws{
        guard created.isFinite,now>=created,now-created<=Self.lifetime else{throw BroadcastError.expired}
        guard Self.endpoint(bind),Self.validDER(certificate),Self.validDER(viewer),certificate != viewer,
              !privateKey.isEmpty,privateKey.count<=65536,token.utf8.count==64,
              token.utf8.allSatisfy({(48...57).contains($0)||(97...102).contains($0)}) else{throw BroadcastError.invalid}
        let valid=certificate.withUnsafeBytes{c in privateKey.withUnsafeBytes{k in
            cf_ios_check_identity(c.bindMemory(to:UInt8.self).baseAddress,c.count,k.bindMemory(to:UInt8.self).baseAddress,k.count)
        }}
        guard valid==0 else{throw BroadcastError.invalid}
    }
    static func randomToken()throws->String{
        var bytes=[UInt8](repeating:0,count:32)
        let result=bytes.withUnsafeMutableBytes{SecRandomCopyBytes(kSecRandomDefault,$0.count,$0.baseAddress!)}
        guard result==errSecSuccess else{throw BroadcastError.unavailable}
        return bytes.map{String(format:"%02x",$0)}.joined()
    }
    static func pending(_ dir:URL)->URL{dir.appendingPathComponent("pending.json")}
    static func cancel(_ dir:URL){try? FileManager.default.removeItem(at:pending(dir))}
    func stage(_ dir:URL)throws{
        try validate()
        let data=try JSONEncoder().encode(self);guard data.count<=300000 else{throw BroadcastError.invalid}
        // Atomic write into the protected app group. Only the signed companion extension may consume it.
        try data.write(to:Self.pending(dir),options:[.atomic,.completeFileProtection])
    }
    static func consume(_ dir:URL,now:TimeInterval=Date().timeIntervalSince1970)throws->BroadcastConfig{
        let claimed=dir.appendingPathComponent("claimed-"+UUID().uuidString+".json")
        // Rename is atomic within this container: a second invocation cannot consume the same item.
        try FileManager.default.moveItem(at:pending(dir),to:claimed)
        defer{try? FileManager.default.removeItem(at:claimed)}
        let handle=try FileHandle(forReadingFrom:claimed);defer{try? handle.close()}
        let data=try handle.read(upToCount:300001) ?? Data()
        guard data.count<=300000 else{throw BroadcastError.invalid}
        let config=try JSONDecoder().decode(BroadcastConfig.self,from:data);try config.validate(now:now);return config
    }
}
