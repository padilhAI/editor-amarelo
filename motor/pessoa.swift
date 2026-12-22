// Recorte de pessoa quadro a quadro (Vision, só no macOS), para o cartão que fica atrás da cabeça.
// uso: pessoa <base.mp4> <saida.gray> <ini>-<fim>[,<ini>-<fim>…]     (quadros contados a partir de 1)
// Grava em <saida.gray> a máscara 1080x1920 de 8 bits de cada quadro pedido, em ordem, e imprime "<quadro> <topo>":
// a primeira linha em que há pessoa (1920 = ninguém). Fora dos trechos, mede só 1 quadro a cada 6, sem gravar.
import AVFoundation
import CoreImage
import Vision

let W = 1080, H = 1920
let arg = CommandLine.arguments
guard arg.count == 4 else { FileHandle.standardError.write("uso: pessoa base.mp4 saida.gray ini-fim,...\n".data(using: .utf8)!); exit(2) }
let trechos = arg[3].split(separator: ",").map { $0.split(separator: "-").map { Int($0)! } }
let fim = DispatchSemaphore(value: 0)
Task {
  do {
    let asset = AVURLAsset(url: URL(fileURLWithPath: arg[1]))
    let trilha = try await asset.loadTracks(withMediaType: .video)[0]
    let leitor = try AVAssetReader(asset: asset)
    let saida = AVAssetReaderTrackOutput(track: trilha, outputSettings: [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA])
    leitor.add(saida)
    guard leitor.startReading() else { throw leitor.error ?? CocoaError(.fileReadUnknown) }
    FileManager.default.createFile(atPath: arg[2], contents: nil)
    let arquivo = FileHandle(forWritingAtPath: arg[2])!
    let pedido = VNGeneratePersonSegmentationRequest()
    pedido.qualityLevel = .accurate
    pedido.outputPixelFormat = kCVPixelFormatType_OneComponent8
    let vision = VNSequenceRequestHandler()
    let ctx = CIContext(options: [.workingColorSpace: NSNull()])
    var n = 0
    while let amostra = saida.copyNextSampleBuffer() {
      guard let quadro = CMSampleBufferGetImageBuffer(amostra) else { continue }
      n += 1
      let grava = trechos.contains { n >= $0[0] && n <= $0[1] }
      if !grava && n % 6 != 1 { continue }
      try autoreleasepool {
        try vision.perform([pedido], on: quadro)
        let m = CIImage(cvPixelBuffer: pedido.results!.first!.pixelBuffer, options: [.colorSpace: NSNull()])
        let cheia = m.transformed(by: CGAffineTransform(scaleX: CGFloat(W) / m.extent.width, y: CGFloat(H) / m.extent.height))
        var buf = Data(count: W * H)
        buf.withUnsafeMutableBytes {
          ctx.render(cheia, toBitmap: $0.baseAddress!, rowBytes: W, bounds: CGRect(x: 0, y: 0, width: W, height: H), format: .R8, colorSpace: nil)
        }
        let topo = buf.withUnsafeBytes { (p: UnsafeRawBufferPointer) -> Int in
          for y in 0..<H { var c = 0; for x in stride(from: 0, to: W, by: 4) where p[y * W + x] > 127 { c += 1 }; if c >= 10 { return y } }
          return H
        }
        if grava { arquivo.write(buf) }
        print(n, topo)
      }
    }
    if leitor.status == .failed { throw leitor.error ?? CocoaError(.fileReadUnknown) }
    exit(0)
  } catch { FileHandle.standardError.write("\(error)\n".data(using: .utf8)!); exit(1) }
}
fim.wait()
