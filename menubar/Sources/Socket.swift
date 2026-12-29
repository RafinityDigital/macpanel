import Foundation

// One question to the panel, with short time limits. It never runs on the main thread, so a panel that hangs cannot freeze the menu.

private let answerLimit = 1 << 20
private let patience: TimeInterval = 4 // for the whole answer

private func ask(_ family: Int32, _ address: UnsafePointer<sockaddr>, _ size: socklen_t, host: String, path: String, sameUser: Bool) -> (status: Int, body: Data)? {
    let fd = socket(family, SOCK_STREAM, 0)
    guard fd >= 0 else { return nil }
    defer { close(fd) }
    var one: Int32 = 1, wait = timeval(tv_sec: 2, tv_usec: 0)
    setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &one, socklen_t(MemoryLayout<Int32>.size))
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &wait, socklen_t(MemoryLayout<timeval>.size))
    setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &wait, socklen_t(MemoryLayout<timeval>.size))
    guard connect(fd, address, size) == 0 else { return nil }
    if sameUser {
        var uid: uid_t = 0, gid: gid_t = 0
        guard getpeereid(fd, &uid, &gid) == 0, uid == getuid() else { return nil }
    }
    let request = Array("GET \(path) HTTP/1.0\r\nHost: \(host)\r\nUser-Agent: MacPanel-menubar\r\n\r\n".utf8)
    guard send(fd, request, request.count, 0) == request.count else { return nil }

    let end = Date().addingTimeInterval(patience)
    var answer = Data(), piece = [UInt8](repeating: 0, count: 16384)
    while true {
        let n = recv(fd, &piece, piece.count, 0)
        if n == 0 { break }
        guard n > 0, answer.count + n <= answerLimit, Date() < end else { return nil }
        answer.append(contentsOf: piece[0..<n])
    }
    guard let split = answer.range(of: Data("\r\n\r\n".utf8)) else { return nil }
    let first = String(decoding: answer[..<split.lowerBound].prefix(while: { $0 != 13 }), as: UTF8.self).split(separator: " ")
    guard first.count >= 2, first[0].hasPrefix("HTTP/1."), let status = Int(first[1]) else { return nil }
    return (status, Data(answer[split.upperBound...]))
}

func askSocket(_ file: String, _ path: String) -> (status: Int, body: Data)? {
    var a = sockaddr_un()
    a.sun_family = sa_family_t(AF_UNIX)
    let name = Array(file.utf8CString)
    guard name.count <= MemoryLayout.size(ofValue: a.sun_path) else { return nil }
    withUnsafeMutableBytes(of: &a.sun_path) { $0.copyBytes(from: name.map { UInt8(bitPattern: $0) }) }
    return withUnsafePointer(to: &a) {
        $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { ask(AF_UNIX, $0, socklen_t(MemoryLayout<sockaddr_un>.size), host: "menubar", path: path, sameUser: true) }
    }
}

/// The panel tells its version only to a request with a loopback address as Host.
func askLoopback(_ port: UInt16, _ path: String) -> (status: Int, body: Data)? {
    var a = sockaddr_in()
    a.sin_family = sa_family_t(AF_INET)
    a.sin_port = port.bigEndian
    a.sin_addr.s_addr = inet_addr("127.0.0.1")
    return withUnsafePointer(to: &a) {
        $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { ask(AF_INET, $0, socklen_t(MemoryLayout<sockaddr_in>.size), host: "127.0.0.1:\(port)", path: path, sameUser: false) }
    }
}

private struct Health: Decodable { let version: String }

/// The socket first. Without it /healthz, which every version has, tells a panel that is older than this app from one that does not run.
func look(_ f: Files, _ lang: Lang, port: UInt16 = 9100) -> Reading {
    if let r = askSocket(f.socket, "/v1/summary?lang=\(lang.rawValue)") { return r.status == 200 ? read(r.body) : .unreadable }
    guard let r = askLoopback(port, "/healthz"), r.status == 200 else { return .silent }
    let version = (try? JSONDecoder().decode(Health.self, from: r.body))?.version ?? ""
    return isBeforeSocket(version) ? .old : .unreadable
}
