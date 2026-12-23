// SPDX-License-Identifier: MPL-2.0
// Decode only a local, known Keynote test export. Write anonymous per-frame samples.
import Foundation
import AVFoundation
import CoreVideo

func fail(_ why:String) -> Never {
    FileHandle.standardError.write(Data((why + "\n").utf8)); exit(2)
}
let arguments=CommandLine.arguments
guard arguments.count==3 else {fail("movie_samples LOCAL.mov NEW_DIRECTORY")}
let source=URL(fileURLWithPath:arguments[1])
let folder=URL(fileURLWithPath:arguments[2],isDirectory:true).resolvingSymlinksInPath()
let fileManager=FileManager.default
guard !fileManager.fileExists(atPath:folder.path),
      !folder.pathComponents.contains(where:{$0.lowercased().hasSuffix(".key")}) else {fail("Use a fresh folder outside any package")}
let asset=AVURLAsset(url:source)
let video=asset.tracks(withMediaType:.video)
guard video.count==1,asset.duration.seconds.isFinite,asset.duration.seconds<=60 else {fail("Expected a test video of 60 seconds or less")}
let reader=try AVAssetReader(asset:asset)
let output=AVAssetReaderTrackOutput(track:video[0],outputSettings:[
    kCVPixelBufferPixelFormatTypeKey as String:kCVPixelFormatType_32BGRA])
output.alwaysCopiesSampleData=false
reader.add(output)
guard reader.startReading() else {fail("Cannot read movie")}
try fileManager.createDirectory(at:folder,withIntermediateDirectories:false,attributes:[.posixPermissions:0o700])
let columns=128,rows=96
var times=[Double]()
var bytes=Data()
var width=0,height=0
while let sample=output.copyNextSampleBuffer() {
    try autoreleasepool {
        guard let px=CMSampleBufferGetImageBuffer(sample) else {fail("Missing pixel buffer")}
        let t=CMSampleBufferGetPresentationTimeStamp(sample).seconds
        let w=CVPixelBufferGetWidth(px),h=CVPixelBufferGetHeight(px)
        if width==0 {width=w;height=h}
        guard width==w && height==h && w>0 && h>0 && w<=1920 && h<=1080 && times.count<2000 else { fail("Unexpected frame shape or length") }
        CVPixelBufferLockBaseAddress(px,.readOnly)
        defer {CVPixelBufferUnlockBaseAddress(px,.readOnly)}
        guard let base=CVPixelBufferGetBaseAddress(px) else {fail("Missing pixels")}
        let stride=CVPixelBufferGetBytesPerRow(px)
        let pixels=base.assumingMemoryBound(to:UInt8.self)
        var gray=[UInt8](repeating:0,count:columns*rows)
        for y in 0..<rows {
            let p=(y*2+1)*h/(rows*2)*stride
            for x in 0..<columns {
                let i=p+(x*2+1)*w/(columns*2)*4
                let n=Int(pixels[i])*29+Int(pixels[i+1])*150+Int(pixels[i+2])*77
                gray[y*columns+x]=UInt8(n>>8)
            }
        }
        bytes.append(contentsOf:gray)
        times.append(t)
    }
}
guard reader.status == .completed && times.count>0 else {fail("Decode failed")}
let meta:[String:Any]=["samples":times,"width":width,"height":height,"duration":asset.duration.seconds,
                       "columns":columns,"rows":rows,"fps":video[0].nominalFrameRate]
try JSONSerialization.data(withJSONObject:meta,options:[.sortedKeys]).write(to:folder.appendingPathComponent("samples.json"),options:.withoutOverwriting)
try bytes.write(to:folder.appendingPathComponent("luma.raw"),options:.withoutOverwriting)
print("\(width)×\(height), \(times.count) decoded frames, \(asset.duration.seconds) s")
