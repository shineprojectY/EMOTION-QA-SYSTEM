import CoreGraphics
import Foundation
import PDFKit
import Vision

struct OcrPage: Codable {
    let page: Int
    let text: String
}

let args = CommandLine.arguments
guard args.count == 3 || args.count == 5,
      let document = PDFDocument(url: URL(fileURLWithPath: args[1])) else {
    FileHandle.standardError.write(Data("Usage: ocr_pdf INPUT OUTPUT [FIRST_PAGE LAST_PAGE]\n".utf8))
    exit(2)
}

let first = args.count == 5 ? Int(args[3]) ?? 0 : 1
let last = args.count == 5 ? Int(args[4]) ?? 0 : document.pageCount
guard first >= 1, last >= first, last <= document.pageCount else { exit(2) }

let request = VNRecognizeTextRequest()
request.recognitionLevel = .accurate
request.recognitionLanguages = ["zh-Hans", "en-US"]
request.usesLanguageCorrection = true

var pages: [OcrPage] = []
for number in first...last {
    try autoreleasepool {
        guard let page = document.page(at: number - 1),
              let reference = page.pageRef else { throw CocoaError(.fileReadCorruptFile) }
        let box = page.bounds(for: .cropBox)
        let scale = 1550 / max(box.width, box.height)
        let width = Int(ceil(box.width * scale))
        let height = Int(ceil(box.height * scale))
        guard let context = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8,
                                      bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
                                      bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else {
            throw CocoaError(.fileReadUnknown)
        }
        let canvas = CGRect(x: 0, y: 0, width: width, height: height)
        context.setFillColor(CGColor(gray: 1, alpha: 1))
        context.fill(canvas)
        context.concatenate(reference.getDrawingTransform(.cropBox, rect: canvas, rotate: 0, preserveAspectRatio: true))
        context.drawPDFPage(reference)
        guard let image = context.makeImage() else { throw CocoaError(.fileReadUnknown) }
        try VNImageRequestHandler(cgImage: image).perform([request])
        let lines = (request.results ?? []).compactMap { $0.topCandidates(1).first?.string }
        pages.append(OcrPage(page: number, text: lines.joined(separator: "\n")))
    }
    if number % 50 == 0 {
        FileHandle.standardError.write(Data("OCR \(number)/\(last)\n".utf8))
    }
}
try JSONEncoder().encode(pages).write(to: URL(fileURLWithPath: args[2]), options: .atomic)
