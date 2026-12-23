// SPDX-License-Identifier: MPL-2.0
// Read page geometry and text from a local Keynote export. Output goes to the caller's pipe.
import Foundation
import PDFKit

func stop() -> Never { exit(2) }
// PDFKit sometimes associates a synthetic space between two labels with the
// following character index. Ignore a wide gap only after drawing its interior.
func blankGap(_ page:PDFPage, _ r:CGRect) -> Bool {
    guard r.width > 2*r.height, r.width >= 14, r.height >= 5, r.height < 150, r.width < 8192 else { return false }
    let interior = r.insetBy(dx:2,dy:2)
    let w=Int(interior.width.rounded(.down)), h=Int(interior.height.rounded(.down))
    guard w>0, h>0, let c=CGContext(data:nil,width:w,height:h,bitsPerComponent:8,bytesPerRow:4*w,
          space:CGColorSpaceCreateDeviceRGB(),bitmapInfo:CGImageAlphaInfo.premultipliedLast.rawValue)
          else { return false }
    c.setFillColor(CGColor(gray:1,alpha:1))
    c.fill(CGRect(x:0,y:0,width:w,height:h))
    c.translateBy(x:-interior.minX,y:-interior.minY)
    page.draw(with:.mediaBox,to:c)
    c.flush()
    guard let p=c.data?.assumingMemoryBound(to:UInt32.self) else { return false }
    // The two labels may sit on different solid rectangles. In that case
    // a column still has no vertical variation from painted glyphs.
    return (w..<(w*h)).allSatisfy { p[$0]==p[$0 % w] }
}
let args = CommandLine.arguments
guard args.count == 3, let limit = Int(args[2]), limit > 0 && limit <= 1000,
      let pdf = PDFDocument(url: URL(fileURLWithPath: args[1])),
      !pdf.isLocked, pdf.pageCount == limit else { stop() }
var total = 0
for i in 0..<pdf.pageCount {
    guard let page = pdf.page(at:i), page.rotation == 0 else { stop() }
    let b = page.bounds(for:.mediaBox)
    guard b.width > 0, b.height > 0, b.width <= 8192, b.height <= 8192 else { stop() }
    let text = (page.string ?? "") as NSString
    total += text.length
    guard text.length <= 250000, total <= 1000000, text.length == page.numberOfCharacters else { stop() }
    var glyphs = [[Double]]()
    var gaps = 0
    for j in 0..<text.length {
        let r = page.characterBounds(at:j)
        if r.isEmpty || r.isNull || r.isInfinite { continue }
        if gaps < 500 && blankGap(page,r) { gaps += 1; continue }
        glyphs.append([r.minX-b.minX,b.maxY-r.maxY,r.width,r.height])
    }
    // PDFKit's characterBounds indices can drift from NSString positions at
    // synthesized line breaks. Preserve the ink checks above independently.
    // Ask for each composed UTF-16 range to associate its text with a location.
    var ranges = [[Any]]()
    var offset = 0
    while offset < text.length {
        let range = text.rangeOfComposedCharacterSequence(at:offset)
        offset = NSMaxRange(range)
        let part = text.substring(with:range)
        if part.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty ||
            part == "\u{fffc}" || part == "•" { continue }
        guard let selection = page.selection(for:range),
              let selected = selection.string?.precomposedStringWithCompatibilityMapping,
              selected.contains(part.precomposedStringWithCompatibilityMapping) else { stop() }
        let r = selection.bounds(for:page)
        guard !r.isEmpty, !r.isNull, !r.isInfinite else { stop() }
        // A selection can expand to a whole ligature. Emit the source slice
        // once per range even when adjacent ranges have identical bounds.
        ranges.append([part, r.minX-b.minX, b.maxY-r.maxY, r.width, r.height])
    }
    let record:[String:Any] = ["page":i+1, "size":[b.width,b.height], "text":text,
                              "ranges":ranges, "bounds":glyphs, "blank_gaps":gaps]
    let line = try JSONSerialization.data(withJSONObject:record,options:[])
    FileHandle.standardOutput.write(line)
    FileHandle.standardOutput.write(Data([10]))
}
