import Foundation

/// What the panel answers on its socket (internal/menubar/summary.go). menubar/Tests/summary.json holds both sides to the same shape.
struct Summary: Decodable, Equatable {
    /// The newest shape that this app can read.
    static let api = 1

    struct Alert: Decodable, Equatable {
        let id, level, title, detail, link, over: String
    }

    struct Site: Decodable, Equatable {
        let name, state: String
    }

    struct Backup: Decodable, Equatable {
        let state: String
        let at: Int64
    }

    struct Update: Decodable, Equatable {
        let known: Bool
        let to: String
    }

    let api: Int
    let version, tld: String
    let now, checked: Int64
    let known: Bool
    let alerts: [Alert]
    let over: String
    let sites: [Site]
    let mem, disk: Int?
    let backup: Backup
    let update: Update
}

/// What one look at the panel gave.
enum Reading: Equatable {
    case summary(Summary)
    case old // the panel runs, but it is from before the socket existed
    case unreadable // the panel runs, but its answer makes no sense to this app
    case silent
}

private struct Shape: Decodable { let api: Int }

func read(_ body: Data) -> Reading {
    guard let shape = try? JSONDecoder().decode(Shape.self, from: body), shape.api == Summary.api,
          let s = try? JSONDecoder().decode(Summary.self, from: body), validSuffix(s.tld) else { return .unreadable }
    return .summary(s)
}

/// The first release with the socket is v1.10.0. A version that is not a release (a build by hand) is not called old.
func isBeforeSocket(_ version: String) -> Bool {
    guard let m = version.prefixMatch(of: #/v([0-9]{1,4})\.([0-9]{1,4})\.[0-9]/#), let major = Int(m.1), let minor = Int(m.2) else { return false }
    return (major, minor) < (1, 10)
}
