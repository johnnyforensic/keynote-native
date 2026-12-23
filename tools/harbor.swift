// SPDX-License-Identifier: MPL-2.0
// Deterministic nautical illustration and a silent, moving synthetic video.
// swift tools/harbor.swift NEW_DIRECTORY
import Foundation
import AppKit
import AVFoundation
import CoreVideo
import CoreGraphics
import ImageIO
import UniformTypeIdentifiers

func require(_ condition: Bool, _ reason: String) {
    if !condition {
        FileHandle.standardError.write((reason+"\n").data(using:.utf8)!)
        exit(2)
    }
}
require(CommandLine.arguments.count==2,"Give a new output folder.")
let folder=URL(fileURLWithPath:CommandLine.arguments[1],isDirectory:true)
require(!FileManager.default.fileExists(atPath:folder.path) &&
        !folder.resolvingSymlinksInPath().pathComponents.contains(where:{$0.lowercased().hasSuffix(".key")}),
        "Choose a new folder outside a presentation.")
try FileManager.default.createDirectory(at:folder,withIntermediateDirectories:false,attributes:[.posixPermissions:0o700])
func target(_ name:String)->URL {folder.appendingPathComponent(name)}
let space=CGColorSpace(name:CGColorSpace.sRGB)!
func color(_ hex:UInt32,_ alpha:Double=1)->CGColor {
    return CGColor(colorSpace:space,components:[Double((hex>>16)&255)/255,Double((hex>>8)&255)/255,
                    Double(hex&255)/255,alpha])!
}
func paint(_ c:CGContext, frame:Double, height:Double,day:Bool=false) {
    func rect(_ x:Double,_ y:Double,_ w:Double,_ h:Double,_ tint:UInt32,_ alpha:Double=1){
        c.setFillColor(color(tint,alpha)); c.fill(CGRect(x:x,y:y,width:w,height:h))
    }
    func poly(_ points:[(Double,Double)],_ tint:UInt32,_ alpha:Double=1){
        c.beginPath()
        for (i,p) in points.enumerated() {
            if i==0 {c.move(to:CGPoint(x:p.0,y:p.1))} else {c.addLine(to:CGPoint(x:p.0,y:p.1))}
        }
        c.closePath(); c.setFillColor(color(tint,alpha)); c.fillPath()
    }
    func disk(_ x:Double,_ y:Double,_ r:Double,_ tint:UInt32,_ alpha:Double=1){
        c.setFillColor(color(tint,alpha));c.fillEllipse(in:CGRect(x:x-r,y:y-r,width:r*2,height:r*2))
    }
    func gradient(_ bottom:Double,_ top:Double,_ values:[UInt32],_ loc:[CGFloat]){
        let list=values.map{color($0)} as CFArray
        let g=CGGradient(colorsSpace:space,colors:list,locations:loc)!
        c.drawLinearGradient(g,start:CGPoint(x:0,y:bottom),end:CGPoint(x:0,y:top),options:[])
    }
    var seed:UInt64=28391
    func random()->Double {
        seed=seed &* 6364136223846793005 &+ 1442695040888963407
        return Double((seed>>33)&0x7fffffff)/2147483648.0
    }
    if day {
        let sky:[UInt32] = frame==0 ? [0x8fbec4,0xffeacf,0xa1d9e2,0x467d9a] :
            [0x88a7bb,0xffd7ae,0xd5d4d5,0x7e93b1]
        gradient(0,height,sky,[0,0.245,0.68,1])
        for (x,y,scale) in [(142.0,495.0,1.2),(540.0,642.0,0.7),(864.0,510.0,0.38)] {
            let tint:UInt32=0xfff8e5
            c.saveGState()
            c.translateBy(x:x,y:y);c.scaleBy(x:scale,y:scale)
            c.beginPath();c.move(to:CGPoint(x:-174,y:0))
            c.addCurve(to:CGPoint(x:-40,y:18),control1:CGPoint(x:-130,y:26),control2:CGPoint(x:-98,y:4))
            c.addCurve(to:CGPoint(x:80,y:35),control1:CGPoint(x:-10,y:78),control2:CGPoint(x:56,y:76))
            c.addCurve(to:CGPoint(x:204,y:0),control1:CGPoint(x:156,y:36),control2:CGPoint(x:166,y:6))
            c.closePath();c.setFillColor(color(tint,0.88));c.fillPath();c.restoreGState()
        }
        for (x,y) in [(259.0,355.0),(317.0,385.0),(380.0,364.0)] {
            c.beginPath();c.move(to:CGPoint(x:x-20,y:y+6))
            c.addQuadCurve(to:CGPoint(x:x,y:y),control:CGPoint(x:x-6,y:y+7))
            c.addQuadCurve(to:CGPoint(x:x+20,y:y+8),control:CGPoint(x:x+4,y:y+8))
            c.setLineWidth(4.5);c.setStrokeColor(color(0x183a52));c.strokePath()
        }
    } else {
    gradient(0,height,[0x193b56,0xfbb271,0xbe7076,0x394669,0x142d4a,0x0a1e38],
             [0,168/height,235/height,369/height,488/height,1])
    // A deterministic scattering of small stars. Leave the heading area quiet.
    for _ in 0..<130{
        let x=random()*1024,y=365+random()*(height-365)
        if y>485 && x<620 {continue}
        disk(x,y,0.35+random()*0.85,0xf1f3d8,0.32+0.63*random())
    }
    disk(253,200,66,0xffd08b,0.17);disk(253,200,49,0xffd08b,0.4)
    disk(253,200,43,0xffdea1)
    }
    // Distant islands and plateau.
    poly([(0,142),(0,183),(73,201),(104,192),(157,185),(208,167),(263,171),(296,163),(385,164),
          (451,181),(486,177),(540,185),(604,166),(702,191),(854,179),(912,191),(1024,211),(1024,135)],0x754d66)
    poly([(0,129),(0,172),(136,145),(237,151),(277,143),(379,156),(455,152),(531,170),(596,165),
          (632,172),(997,155),(1024,182),(1024,137)],0x394260)
    gradient(0,143,day ? [0x1b6473,0x348593,0x63a6b4] : [0x082037,0x16395a,0x47627a],[0,0.72,1])
    for i in 0..<300 {
        let y=random()*142.0
        let wave = sin(y*0.17+frame*Double.pi*2.0+Double(i))*4.0
        let x=random()*1024+wave
        let w=4.0+pow(1-y/145,0.7)*42.0*random()
        rect(x,y,w,0.55+random()*1.25,0x81c7ca,0.08+random()*0.25)
    }
    if !day { for i in 0..<46 {
        let y=139.0-Double(i)*2.76
        let width=10+random()*(36+(139-y)*0.78)
        let x=249.0-width/2+(random()-0.5)*40+sin(frame*2*Double.pi+Double(i)*0.51)*9
        rect(x,y,width,1+0.8*random(),0xffb575,0.62-y*0.0016)
    }
    }
    let stone:UInt32=0x091d32
    poly([(385,0),(447,45),(529,57),(565,84),(638,75),(705,121),(789,140),(897,130),
          (939,113),(994,119),(1024,112),(1024,0)],stone)
    poly([(556,35),(618,59),(647,58),(688,90),(757,112),(809,110),(742,91),(702,64),(661,43)],0x1c3951)
    // Lighthouse keeper's cottage.
    rect(838,137,83,52,0xecba8e);rect(878,137,43,52,0x875563)
    poly([(822,187),(859,217),(908,217),(937,187)],stone)
    rect(853,146,12,22,stone);rect(887,152,18,15,0xffd894)
    let lampX=775.0, lampY=384.0
    let turn=2*Double.pi*frame
    let angle=sin(turn)*0.21
    let strength=(cos(turn)+1)/2
    let endY=lampY+angle*700
    if !day {
    poly([(lampX,lampY+7),(-35,endY+72),(-35,endY-52),(lampX,lampY-5)],0xffdc93,0.065+0.18*strength)
    poly([(lampX,lampY+3),(-35,endY+20),(-35,endY-13),(lampX,lampY-3)],0xffdf9c,0.06+0.19*strength)
    }
    poly([(713,128),(838,128),(807,345),(743,345)],0xffdfac)
    poly([(800,128),(838,128),(807,345),(786,345)],0xad7170)
    poly([(732,262),(820,262),(813,308),(738,308)],0xb84e48)
    poly([(720,173),(830,173),(824,216),(725,216)],0xb84e48)
    rect(742,129,19,34,stone)
    for y in [233.0,279,315] {rect(758,y,10,17,stone)}
    rect(705,121,140,12,stone);rect(724,341,102,11,stone)
    rect(729,358,92,6,stone)
    for x in stride(from:730.0,through:821.0,by:10.0){rect(x,346,2,18,stone)}
    rect(746,363,58,39,day ? 0x71a8bb : 0xffc66f)
    for x in [745.0,772,800]{rect(x,363,5,40,stone)}
    rect(739,402,72,6,stone)
    poly([(739,408),(775,433),(811,408)],stone);rect(773,428,4,15,stone);disk(775,444,3,stone)
    if !day {
    for r in stride(from:45.0,through:9.0,by:-4.0){disk(762,384,r,0xffdf83,0.025+0.065*strength)}
    disk(762,384,8+3*strength,0xfff4bf)
    }
    // Near silhouette.
    poly([(0,0),(0,51),(52,56),(81,39),(148,29),(192,5),(258,0)],stone)
    for i in 0...8 {
        let x=44.0+Double(i)*17
        rect(x,5,3,22+random()*18,stone)
    }
}
func scene(width:Int,height:Int,phase:Double,day:Bool=false)->CGImage{
    let ctx=CGContext(data:nil,width:width,height:height,bitsPerComponent:8,bytesPerRow:0,space:space,
                      bitmapInfo:CGImageAlphaInfo.noneSkipLast.rawValue)!
    let scale=Double(width)/1024
    ctx.scaleBy(x:scale,y:scale);paint(ctx,frame:phase,height:Double(height)/scale,day:day)
    return ctx.makeImage()!
}
func png(_ name:String,_ image:CGImage){
    let out=CGImageDestinationCreateWithURL(target(name) as CFURL,UTType.png.identifier as CFString,1,nil)!
    CGImageDestinationAddImage(out,image,nil)
    require(CGImageDestinationFinalize(out),"Cannot write PNG")
}
png("Harbor.png",scene(width:2048,height:1536,phase:0.05))
png("Dusk-wide.png",scene(width:2560,height:1440,phase:0.77))
png("Dusk-HD.png",scene(width:3840,height:2160,phase:0.77))
png("Daymark.png",scene(width:1536,height:1152,phase:0,day:true))
// Alternate inputs for direct picture replacement and shared-data isolation.
png("Haze.png",scene(width:1536,height:1152,phase:0.48,day:true))
png("Beacon-4x3.png",scene(width:2048,height:1536,phase:0.26))
png("Beacon-16x9.png",scene(width:2560,height:1440,phase:0.26))
png("Beacon-HD.png",scene(width:3840,height:2160,phase:0.26))
png("Sweep-poster.png",scene(width:768,height:432,phase:0))
var mediaBox=CGRect(x:0,y:0,width:512,height:384)
let info=[kCGPDFContextTitle:"Harbor at sunset",kCGPDFContextAuthor:"Synthetic study"] as CFDictionary
let pdf=CGContext(target("Harbor-print.pdf") as CFURL,mediaBox:&mediaBox,info)!
pdf.beginPDFPage(nil);pdf.scaleBy(x:0.5,y:0.5);paint(pdf,frame:0.05,height:768);pdf.endPDFPage();pdf.closePDF()

// An original, single-page vector illustration of one four-second cycle.
let clockInfo=[kCGPDFContextTitle:"One cycle",kCGPDFContextAuthor:"Synthetic study"] as CFDictionary
let dial=CGContext(target("Interval.pdf") as CFURL,mediaBox:&mediaBox,clockInfo)!
dial.beginPDFPage(nil)
func roundel(_ r:Double,_ tint:UInt32) {
    dial.setFillColor(color(tint)); dial.fillEllipse(in:CGRect(x:-r,y:-r,width:2*r,height:2*r))
}
dial.setFillColor(color(0xfcf6e8));dial.fill(mediaBox)
dial.translateBy(x:256,y:180)
dial.setLineWidth(7);dial.setStrokeColor(color(0x102940));dial.strokeEllipse(in:CGRect(x:-16,y:164,width:32,height:32))
dial.setFillColor(color(0x102940));dial.fill(CGRect(x:-13,y:149,width:26,height:26))
roundel(161,0x102940);roundel(151,0xe8b970);roundel(146,0x102940);roundel(131,0x183953)
for i in 0..<60 {
    dial.saveGState();dial.rotate(by:Double(i)*Double.pi/30)
    if i%15==0 {
        dial.translateBy(x:0,y:116);roundel(8.6,i==0 ? 0xff8469 : 0xffd996)
    } else {
        let long=i%5==0
        dial.setFillColor(color(0x97c9c8,long ? 1.0 : 0.7))
        dial.fill(CGRect(x:long ? -2 : -1,y:long ? 106 : 112,width:long ? 4 : 2,height:long ? 15 : 9))
    }
    dial.restoreGState()
}
dial.setStrokeColor(color(0x467181));dial.setLineWidth(2)
dial.strokeEllipse(in:CGRect(x:-89,y:-89,width:178,height:178))
dial.setStrokeColor(color(0xffd996));dial.setLineWidth(5)
dial.beginPath();dial.addArc(center:.zero,radius:89,startAngle:Double.pi*0.45,endAngle:-Double.pi*1.36,clockwise:true);dial.strokePath()
dial.setFillColor(color(0xffd996));dial.beginPath()
dial.move(to:CGPoint(x:-6,y:85));dial.addLine(to:CGPoint(x:-25,y:91));dial.addLine(to:CGPoint(x:-20,y:74));dial.closePath();dial.fillPath()
dial.fill(CGRect(x:-3,y:-26,width:6,height:126));roundel(15,0xffd996);roundel(8,0xb34035)
dial.endPDFPage();dial.closePDF()

let width=768,height=432
let writer=try AVAssetWriter(outputURL:target("Sweep.mp4"),fileType:.mp4)
let input=AVAssetWriterInput(mediaType:.video,outputSettings:[
    AVVideoCodecKey:AVVideoCodecType.h264,AVVideoWidthKey:width,AVVideoHeightKey:height,
    AVVideoCompressionPropertiesKey:[AVVideoAverageBitRateKey:1800000,AVVideoMaxKeyFrameIntervalKey:24]])
input.expectsMediaDataInRealTime=false
let adaptor=AVAssetWriterInputPixelBufferAdaptor(assetWriterInput:input,sourcePixelBufferAttributes:[
    kCVPixelBufferPixelFormatTypeKey as String:kCVPixelFormatType_32BGRA,
    kCVPixelBufferWidthKey as String:width,kCVPixelBufferHeightKey as String:height])
require(writer.canAdd(input),"No local H.264 encoder")
writer.add(input)
require(writer.startWriting(),"Video writer failed to start")
writer.startSession(atSourceTime:.zero)
for index in 0..<96{
    autoreleasepool {
        let deadline=Date().addingTimeInterval(10)
        while !input.isReadyForMoreMediaData && Date()<deadline {Thread.sleep(forTimeInterval:0.01)}
        require(input.isReadyForMoreMediaData,"Video encoder stalled")
        var px:CVPixelBuffer?
        require(CVPixelBufferPoolCreatePixelBuffer(nil,adaptor.pixelBufferPool!,&px)==kCVReturnSuccess,"Frame allocation failed")
        let buf=px!
        CVPixelBufferLockBaseAddress(buf,[])
        let ctx=CGContext(data:CVPixelBufferGetBaseAddress(buf),width:width,height:height,bitsPerComponent:8,
                          bytesPerRow:CVPixelBufferGetBytesPerRow(buf),space:space,
                          bitmapInfo:CGImageAlphaInfo.premultipliedFirst.rawValue|CGBitmapInfo.byteOrder32Little.rawValue)!
        ctx.scaleBy(x:0.75,y:0.75)
        paint(ctx,frame:Double(index)/96.0,height:576)
        CVPixelBufferUnlockBaseAddress(buf,[])
        require(adaptor.append(buf,withPresentationTime:CMTime(value:Int64(index),timescale:24)),"Video frame failed")
    }
}
input.markAsFinished()
writer.endSession(atSourceTime:CMTime(value:96,timescale:24))
let done=DispatchSemaphore(value:0)
writer.finishWriting{done.signal()}
require(done.wait(timeout:.now()+30) == .success && writer.status == .completed,"Video encoding did not complete")
print("Created 4:3 and 16:9 artwork, two one-page vector PDFs, movie poster and four-second silent H.264 clip.")
