import Foundation

/// Turns one reading after another into what the menu shows. A panel that restarts, for an update for example, is silent for a moment, so it takes several
/// silent readings in a row before it is called down and the menu offers to restart it.
struct Watch {
    static let every: TimeInterval = 60
    static let sooner: TimeInterval = 20 // while it is not clear yet whether the panel is down
    static let silentReadings = 3
    static let silentFor: TimeInterval = 30 // opening the menu reads as well: three quick clicks are not three checks

    private(set) var phase = Phase.waiting
    private var silent = 0
    private var since: Date?
    private var restartFailed = false

    var isDown: Bool { if case .down = phase { return true } else { return false } }
    var next: TimeInterval { silent > 0 && !isDown ? Self.sooner : Self.every }

    mutating func saw(_ r: Reading, at now: Date) {
        guard case .silent = r else {
            (silent, since, restartFailed) = (0, nil, false)
            switch r {
            case let .summary(s): phase = .summary(s)
            case .old: phase = .old
            default: phase = .unreadable
            }
            return
        }
        silent += 1
        let first = since ?? now
        since = first
        if silent >= Self.silentReadings, now.timeIntervalSince(first) >= Self.silentFor { phase = .down(since: first, restartFailed: restartFailed) }
    }

    /// After sleep, silence from before it proves nothing.
    mutating func woke() { (silent, since) = (0, nil) }

    mutating func restarting() { phase = .restarting }

    /// ok: launchd has started the panel. Whether it answers is for the next readings to tell.
    mutating func restarted(ok: Bool, at now: Date) {
        restartFailed = !ok
        phase = ok ? .waiting : .down(since: since ?? now, restartFailed: true)
        if ok { (silent, since) = (0, nil) }
    }
}

struct Message: Equatable {
    let id, title, body, link: String
}

/// Decides what to tell: once when a problem appears and once when it is over. What was already there when the app started is not news.
struct News {
    private struct Entry {
        var seen = 0, gone = 0
        var told = false, quiet = false
        var over = ""
    }

    private static let sure = 2 // checks in a row, like the messages to the phone: a service that restarts is not an event
    private static let most = 3 // more messages than this at once become one

    private var entries: [String: Entry] = [:]
    private var started = false
    private var last: Int64 = 0
    private var down: Bool?

    mutating func saw(_ s: Summary, _ lang: Lang) -> [Message] {
        guard s.known, s.checked != last else { return [] }
        last = s.checked
        if !started {
            started = true
            for a in s.alerts { entries[a.id] = Entry(quiet: true) }
            return []
        }
        var new: [Message] = [], over: [Message] = []
        for a in s.alerts {
            var e = entries[a.id] ?? Entry()
            (e.seen, e.gone, e.over) = (e.seen + 1, 0, a.over)
            if !e.quiet, !e.told, e.seen >= Self.sure {
                e.told = true
                new.append(Message(id: a.id, title: a.title, body: a.detail, link: a.link))
            }
            entries[a.id] = e
        }
        let here = Set(s.alerts.map(\.id))
        for (id, var e) in entries.sorted(by: { $0.key < $1.key }) where !here.contains(id) {
            e.gone += 1
            entries[id] = e
            guard e.gone >= Self.sure || e.seen < Self.sure && !e.quiet else { continue }
            entries[id] = nil
            if e.told { over.append(Message(id: id, title: e.over, body: s.over, link: "#/ringkasan")) }
        }
        return Self.together(new, .manyNew, lang) + Self.together(over, .manyOver, lang)
    }

    /// The panel itself: Watch has already made sure.
    mutating func panel(down now: Bool, _ lang: Lang, _ cal: Calendar, since: Date?) -> [Message] {
        defer { down = now }
        guard let before = down, before != now else { return [] }
        if now { return [Message(id: "panel", title: Text.noAnswer(lang), body: Text.noAnswerSince(lang, ["time": clock(since ?? Date(), lang, cal)]), link: "")] }
        return [Message(id: "panel", title: Text.downOver(lang), body: "", link: "#/ringkasan")]
    }

    private static func together(_ m: [Message], _ t: Text, _ lang: Lang) -> [Message] {
        m.count <= most ? m : [Message(id: t.rawValue, title: t(lang, ["n": String(m.count)]), body: m.prefix(most).map(\.title).joined(separator: ", ") + ", …", link: "#/ringkasan")]
    }
}
