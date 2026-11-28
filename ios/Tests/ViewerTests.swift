import XCTest
import UIKit
@testable import Confluence
final class ViewerTests:XCTestCase {
    func testIdentityAndFingerprint() throws {
        let (cert,key)=try DeviceIdentity.load()
        XCTAssertTrue(DeviceIdentity.valid(cert));XCTAssertFalse(key.isEmpty)
        XCTAssertEqual(DeviceIdentity.fingerprint(cert).count,64)
        XCTAssertFalse(DeviceIdentity.valid(Data([0,1,2])))
        XCTAssertEqual(try DeviceIdentity.load().0,cert)
    }
    func testRealJPEGDecode() throws {
        let format=UIGraphicsImageRendererFormat();format.scale=1
        let image=UIGraphicsImageRenderer(size:CGSize(width:320,height:180),format:format).image { ctx in UIColor.red.setFill();ctx.fill(CGRect(x:0,y:0,width:320,height:180)) }
        let bytes=try XCTUnwrap(image.jpegData(compressionQuality:0.7))
        let decoded=try XCTUnwrap(JPEG.decode(bytes))
        XCTAssertEqual(decoded.cgImage?.width,320);XCTAssertEqual(decoded.cgImage?.height,180)
        XCTAssertNil(JPEG.decode(Data([255,216,255,217])))
    }
    func testLatestFrameAndStop() {
        let s=Session();let expectation=expectation(description:"Image delivered")
        s.publish={ _ in expectation.fulfill();s.stop() }
        let image=UIGraphicsImageRenderer(size:CGSize(width:80,height:40)).image { ctx in UIColor.blue.setFill();ctx.fill(CGRect(x:0,y:0,width:80,height:40)) }
        s.submit(image.jpegData(compressionQuality:0.7)!)
        wait(for:[expectation],timeout:5)
        XCTAssertTrue(s.isStopped());s.publish=nil
    }
}
