// SPDX-License-Identifier: MPL-2.0
// Conservative font-metric review for explicitly styled Keynote composition text.
// Does not emulate Keynote or change any geometry. Input and output stay local.
import Foundation
import CoreText
struct Item: Decodable {
    let id: String
    let text: String
    let face: String
    let size: Double
    let width: Double
    let height: Double
    let spaceBefore: Double
}
struct Result: Encodable {
    let id: String
    let height: Double
    let minimumHeight: Double
    let status: String
}
let raw = FileHandle.standardInput.readDataToEndOfFile()
let items = try JSONDecoder().decode([Item].self, from: raw)
var results = [Result]()
for item in items {
    let font = CTFontCreateWithName(item.face as CFString, item.size, nil)
    guard CTFontCopyPostScriptName(font) as String == item.face else {
        results.append(Result(id:item.id,height:item.height,minimumHeight:0,status:"font-unavailable"))
        continue
    }
    let attrs = [kCTFontAttributeName as NSAttributedString.Key: font]
    let text = NSAttributedString(string:item.text, attributes:attrs)
    let framesetter = CTFramesetterCreateWithAttributedString(text)
    let lineHeight = CTFontGetAscent(font) + CTFontGetDescent(font) + CTFontGetLeading(font)
    // Native text box margins: allow 5 pt each side and another 4 pt vertical safety.
    let usableWidth = max(1, item.width - 10)
    let measured = CTFramesetterSuggestFrameSizeWithConstraints(framesetter,CFRangeMake(0,0),nil,CGSize(width:usableWidth,height:CGFloat.greatestFiniteMagnitude),nil)
    let paragraphs = item.text.components(separatedBy:"\n").count
    let minimum = ceil(max(measured.height,lineHeight*Double(paragraphs)) + 14 + item.spaceBefore*Double(paragraphs))
    results.append(Result(id:item.id,height:item.height,minimumHeight:minimum,status:item.height >= minimum ? "ok" : "tight"))
}
FileHandle.standardOutput.write(try JSONEncoder().encode(results))
