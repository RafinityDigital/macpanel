import Foundation

/// Made-up data for --dump-menu and the tests.
enum Sample {
    static let now = Date(timeIntervalSince1970: 1_798_536_000) // 2026-12-29 16:20 in UTC+7
    static let calendar: Calendar = {
        var c = Calendar(identifier: .gregorian)
        c.timeZone = TimeZone(secondsFromGMT: 7 * 3600)!
        return c
    }()

    static let sites = [("toko", "up"), ("api", "down"), ("blog", "paused"), ("kasir", "docker"), ("arsip", "maint"), ("baru", "unknown")].map { Summary.Site(name: $0.0, state: $0.1) }

    static func summary(alerts: [Summary.Alert] = [], sites: [Summary.Site] = sites, known: Bool = true, checked: Int64 = 1_798_535_920, mem: Int? = 62, disk: Int? = 41,
                        backup: Summary.Backup = .init(state: "ok", at: 1_798_486_200), update: Summary.Update = .init(known: true, to: "")) -> Summary {
        Summary(api: Summary.api, version: "v1.10.0", tld: "lab", now: Int64(now.timeIntervalSince1970), checked: checked, known: known, alerts: alerts, over: "", sites: sites,
                mem: mem, disk: disk, backup: backup, update: update)
    }

    static func alert(_ id: String, _ level: String = "warn", _ title: String? = nil, _ detail: String = "", link: String = "#/aplikasi") -> Summary.Alert {
        .init(id: id, level: level, title: title ?? id, detail: detail, link: link, over: "over \(title ?? id)")
    }

    static func alerts(_ lang: Lang) -> [Summary.Alert] {
        lang == .id
            ? [alert("backup-sched", "warn", "Backup terjadwal terlambat", "Yang terakhir 49 jam lalu.", link: "#/backup"), alert("svc-mariadb", "bad", "MariaDB tidak berjalan", "Status: berhenti")]
            : [alert("backup-sched", "warn", "The scheduled backup is late", "The last one was 49 hours ago.", link: "#/backup"), alert("svc-mariadb", "bad", "MariaDB is not running", "Status: stopped")]
    }

    static func phases(_ lang: Lang) -> [String: Phase] {
        [
            "normal": .summary(summary(update: .init(known: true, to: "v1.10.1"))),
            "attention": .summary(summary(alerts: alerts(lang))),
            "many": .summary(summary(alerts: (1...7).map { alert("site-\($0)", $0 == 7 ? "bad" : "warn", link: "#/website/toko") })),
            "badlink": .summary(summary(alerts: [alert("x", link: "https://example.com/"), alert("y", link: "#/backup/../../x")], sites: [.init(name: "x.example.com/", state: "up")])),
            "down": .down(since: now.addingTimeInterval(-360), restartFailed: false),
            "restartFailed": .down(since: now.addingTimeInterval(-360), restartFailed: true),
            "restarting": .restarting,
            "empty": .summary(summary(sites: [], backup: .init(state: "none", at: 0))),
            "unknown": .summary(summary(known: false, checked: 0, mem: nil, disk: nil, backup: .init(state: "unknown", at: 0), update: .init(known: false, to: ""))),
            "old": .old, "unreadable": .unreadable, "waiting": .waiting,
        ]
    }
}

private struct Dump: Encodable {
    let lang: Lang
    let menus: [String: Menu]
}

func dumpMenus(to file: String, _ lang: Lang) throws {
    let sw = Switches(language: .auto, notify: true, login: true)
    let menus = Sample.phases(lang).mapValues { buildMenu($0, sw, lang: lang, now: Sample.now, calendar: Sample.calendar) }
    let e = JSONEncoder()
    e.outputFormatting = [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]
    try e.encode(Dump(lang: lang, menus: menus)).write(to: URL(fileURLWithPath: file), options: .atomic)
}
