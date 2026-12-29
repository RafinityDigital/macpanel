import Foundation

// The rules of the app, without a window. cli/tests/test_menubar_app.py builds this together with menubar/Sources (all but App.swift and main.swift) and runs it.
//   tests <summary.json>           run everything
//   tests --look <home> <port>     print what the app would make of the panel there

var failed = 0
func check(_ ok: Bool, _ what: String, line: Int = #line) {
    if !ok {
        failed += 1
        print("FAIL line \(line): \(what)")
    }
}

func same<T: Equatable>(_ got: T, _ want: T, _ what: String, line: Int = #line) { check(got == want, "\(what): \(got), want \(want)", line: line) }

let args = CommandLine.arguments
if args.count == 4, args[1] == "--look" {
    let began = Date()
    let r = look(Files(home: URL(fileURLWithPath: args[2])), .en, port: UInt16(args[3])!)
    switch r {
    case let .summary(s): print("summary \(s.version) \(s.alerts.count)")
    default: print(r)
    }
    print(Date().timeIntervalSince(began) < 6 ? "in time" : "too slow")
    exit(0)
}

let t0 = Sample.now
func at(_ s: TimeInterval) -> Date { t0.addingTimeInterval(s) }
func menu(_ p: Phase, _ sw: Switches = Switches(login: true), _ lang: Lang = .id) -> Menu { buildMenu(p, sw, lang: lang, now: t0, calendar: Sample.calendar) }
func all(_ rows: [Row]) -> [Row] { rows.flatMap { [$0] + all($0.rows ?? []) } }

// ---- the same shape as the panel
do {
    let r = read(try! Data(contentsOf: URL(fileURLWithPath: args[1])))
    guard case let .summary(s) = r else { fatalError("menubar/Tests/summary.json: \(r)") }
    same([s.alerts[0].id, s.alerts[0].over, s.sites[0].state, s.update.to], ["svc-mariadb", "MacPanel pulih: MariaDB tidak berjalan", "up", "v1.10.1"], "fields")
    same(s.mem, 62, "mem")
    same(s.disk, nil, "null is not 0")
    let text = String(decoding: try! Data(contentsOf: URL(fileURLWithPath: args[1])), as: UTF8.self)
    same(read(Data(text.replacingOccurrences(of: "\"api\": 1", with: "\"api\": 2").utf8)), .unreadable, "a newer shape")
    same(read(Data(text.replacingOccurrences(of: "\"tld\": \"lab\"", with: "\"tld\": \"example.com/x\"").utf8)), .unreadable, "a suffix that is none")
    same(read(Data("[]".utf8)), .unreadable, "nonsense")
}

// ---- addresses
for (page, want) in ["#/backup": "https://panel.lab/#/backup", "#/website/toko": "https://panel.lab/#/website/toko", "#/pembaruan/macpanel": "https://panel.lab/#/pembaruan/macpanel"] {
    same(panelURL(page, suffix: "lab")?.absoluteString, want, page)
}
for page in ["", "backup", "/backup", "#/", "#/Backup", "#/backup?x=1", "#/backup/../x", "#//evil", "https://example.com/#/backup", "#/a/b/c/d/e", "#/backup\n", "javascript:alert(1)", "#/backup@example.com", "file:///etc/hosts"] {
    same(panelURL(page, suffix: "lab"), nil, "page \(page)")
}
same(siteURL("toko", suffix: "home.arpa")?.absoluteString, "https://toko.home.arpa/", "site")
for name in ["", "a.b", "toko/x", "toko@evil", "-toko", "toko-", "Toko", "toko:8080", "toko#x", "toko\n", String(repeating: "a", count: 41)] { same(siteURL(name, suffix: "lab"), nil, "site \(name)") }
for s in ["", "com/evil", "a.b.c.d", "1ab", "lab.", "lab:80", "lab@x", "lab\n"] {
    same(siteURL("toko", suffix: s), nil, "suffix \(s)")
    same(panelURL("#/backup", suffix: s), nil, "suffix \(s)")
}

// ---- texts
let hole = #/\{[a-z]+\}/#
for t in Text.allCases {
    let (id, en) = t.both
    check(!id.isEmpty && !en.isEmpty, "\(t) is empty")
    same(id.matches(of: hole).map { String($0.output) }, en.matches(of: hole).map { String($0.output) }, "\(t): the same holes in both languages")
}
same([["id-ID", "en"], ["in"], ["en-ID"], ["id"], []].map { LangChoice.auto.lang(preferred: $0) }, [.id, .en, .en, .id, .en], "automatic")
same(LangChoice.en.lang(preferred: ["id"]), .en, "chosen")
same([0, 59, 60, 119, 120, 3600, 86400, 200_000].map { ago(at(-$0), now: t0, .en) }, ["just now", "just now", "1 minute ago", "1 minute ago", "2 minutes ago", "1 hour ago", "1 day ago", "2 days ago"], "ago")
same([0, -3600 * 17, -86400 * 3].map { day(at($0), now: t0, .id, Sample.calendar) }, ["hari ini 16.20", "kemarin 23.20", "3 hari lalu"], "day")
same(day(t0, now: t0, .en, Sample.calendar), "today 16:20", "day en")

// ---- the menu
for lang in Lang.allCases {
    for (name, phase) in Sample.phases(lang) {
        let m = menu(phase, Switches(login: true), lang)
        let rows = all(m.rows), kinds = rows.compactMap { $0.action?.kind }
        for k in [Action.Kind.notify, .login, .language, .quit] { check(kinds.contains(k), "\(name): \(k) is always there") }
        same(kinds.contains(.restart), { if case .down = phase { return true } else { return false } }(), "\(name): restart only when the panel is down")
        check(!rows.contains { ($0.text + ($0.detail ?? "") + ($0.value ?? "")).contains("{") }, "\(name): a hole was not filled")
        check(m.rows.first?.kind == .title && m.rows.last?.action?.kind == .quit && !m.label.isEmpty, "\(name): begins with the title, ends with Quit")
        check(!zip(m.rows, m.rows.dropFirst()).contains { $0.kind == .line && $1.kind == .line }, "\(name): two lines in a row")
    }
}
do {
    let m = menu(Sample.phases(.id)["many"]!)
    let a = m.rows.filter { $0.kind == .alert }
    same(a.map(\.text), ["site-7", "site-1", "site-2", "site-3", "site-4"], "five at most, the bad ones first")
    same(m.rows.first { $0.text == "2 lainnya" }?.action, Action(kind: .page, target: "#/ringkasan"), "the others")
    same(m.badge, "7", "the badge counts all of them")

    let bad = menu(Sample.phases(.id)["badlink"]!)
    same(all(bad.rows).filter { $0.kind == .alert || $0.text.contains("example") }.map(\.action), [nil, nil, nil], "a link that is not a page of the panel, and a name that is no site")

    let u = menu(Sample.phases(.id)["unknown"]!)
    same(u.badge, "?", "unknown is not normal")
    check(!u.rows.contains { $0.text == Text.normal(.id) || $0.value == "0%" }, "unknown must not look normal")
    same(["Pembaruan", "Memori", "Disk internal", "Backup terakhir"].map { t in u.rows.first { $0.text == t }?.value }, ["belum dicek", "tidak diketahui", "tidak diketahui", "tidak diketahui"], "unknown is written out")
    let e = menu(Sample.phases(.id)["empty"]!)
    same(e.rows.first { $0.text == "Website" }?.rows?.map(\.text), ["Belum ada situs"], "no sites")
    same(e.rows.first { $0.text == "Backup terakhir" }?.value, "belum pernah", "no backup")
    let n = menu(Sample.phases(.id)["normal"]!)
    same(n.rows.first { $0.text == "Website" }?.rows?.map { $0.value ?? "" }, ["berjalan", "tidak menjawab", "dijeda", "menunggu Docker", "mode perawatan", "belum dicek"], "states")
}
do {
    func row(_ sw: Switches, _ k: Action.Kind) -> Row? { menu(.waiting, sw).rows.first { $0.action?.kind == k } }
    same(row(Switches(notify: true, login: false), .notify)?.checked, true, "on")
    same(row(Switches(notify: true, login: false), .login)?.checked, false, "off")
    let denied = row(Switches(notify: true, notifyDenied: true, login: true), .notify)
    same(denied?.checked, false, "denied is not on")
    check(denied?.detail?.contains("System Settings > Notifications") == true, "denied tells where to allow it")
    same(menu(.waiting, Switches(login: nil)).rows.first { $0.text == "Buka saat login" }?.action, nil, "without a LaunchAgent there is nothing to switch")
}

// ---- down, or only silent for a moment
do {
    var w = Watch()
    w.saw(.summary(Sample.summary()), at: at(0))
    for s in [60.0, 61, 62, 63] { w.saw(.silent, at: at(s)) }
    check(!w.isDown, "opening the menu four times in a row is not four checks")
    same(w.phase, .summary(Sample.summary()), "the last answer stays, with its age")
    same(w.next, Watch.sooner, "looks again sooner")
    w.saw(.silent, at: at(90))
    same(w.phase, .down(since: at(60), restartFailed: false), "down since the first silence")
    same(w.next, Watch.every, "every minute")
    w.saw(.unreadable, at: at(100))
    check(!w.isDown, "an answer that cannot be read is an answer")

    var two = Watch()
    two.saw(.silent, at: at(0))
    two.saw(.silent, at: at(600))
    check(!two.isDown, "two silent readings are not enough")
    two.woke()
    two.saw(.silent, at: at(1200))
    check(!two.isDown, "sleep starts the count again")

    var r = w
    for s in [200.0, 220, 240] { r.saw(.silent, at: at(s)) }
    check(r.isDown, "down again")
    r.restarting()
    r.restarted(ok: false, at: at(250))
    same(r.phase, .down(since: at(200), restartFailed: true), "a restart that failed says so")
    r.restarting()
    r.restarted(ok: true, at: at(260))
    same(r.phase, .waiting, "started: the next readings tell")
}

// ---- messages
do {
    func s(_ n: Int64, _ ids: [String], known: Bool = true) -> Summary { Sample.summary(alerts: ids.map { Sample.alert($0) }, known: known, checked: n) }
    var n = News()
    same(n.saw(s(1, ["old"]), .id), [], "what was there at the start is not news")
    same(n.saw(s(2, ["old", "a"]), .id), [], "once can be chance")
    same(n.saw(s(2, ["old", "a"]), .id), [], "the same check again counts once")
    same(n.saw(s(3, ["old", "a"]), .id).map(\.id), ["a"], "a problem is told")
    same(n.saw(s(4, ["old", "a"]), .id) + n.saw(s(5, ["old", "a"]), .id), [], "and not repeated")
    same(n.saw(s(6, [], known: false), .id), [], "alerts that are not known have not ended")
    same(n.saw(s(7, []), .id), [], "gone once can be chance")
    same(n.saw(s(8, []), .id).map(\.title), ["over a"], "its end is told once, and nothing about the one that was never told")
    same(n.saw(s(9, []), .id) + n.saw(s(10, []), .id), [], "not repeated")
    same(n.saw(s(11, ["old"]), .id) + n.saw(s(12, ["old"]), .id).map { Message(id: $0.id, title: "", body: "", link: "") }, [Message(id: "old", title: "", body: "", link: "")], "the old one comes back: that is news")
    same(n.saw(s(13, ["old", "x"]), .id) + n.saw(s(14, ["old"]), .id) + n.saw(s(15, ["old", "x"]), .id), [], "one that flickers")
    let many = ["old", "1", "2", "3", "4", "5"]
    _ = n.saw(s(16, many), .id)
    same(n.saw(s(17, many), .id).map(\.title), ["5 hal baru perlu diperhatikan"].map { $0 }, "many at once are one message")

    var p = News()
    same(p.panel(down: true, .id, Sample.calendar, since: t0), [], "already down at the start")
    same(p.panel(down: false, .id, Sample.calendar, since: nil).map(\.title), ["MacPanel menjawab lagi"], "answers")
    same(p.panel(down: true, .id, Sample.calendar, since: t0).map(\.body), ["Sejak 16.20. Situs Anda mungkin tetap berjalan."], "down")
    same(p.panel(down: true, .id, Sample.calendar, since: t0), [], "once")
}

// ---- permission for messages
final class FakeCenter: NoticeCenter {
    var state = Permission.unasked, answer = Permission.granted, asked = 0, sent: [String] = []
    func permission(_ done: @escaping (Permission) -> Void) { done(state) }
    func ask(_ done: @escaping (Permission) -> Void) {
        asked += 1
        state = answer
        done(state)
    }

    func send(_ m: Message) { sent.append(m.id) }
}

do {
    let m = [Message(id: "a", title: "", body: "", link: "")]
    let c = FakeCenter(), n = Notices(c, wanted: false)
    n.look {}
    n.tell(m)
    same(c.asked, 0, "macOS is not asked at the start")
    same(c.sent, [], "nothing without the switch")
    n.turn {}
    check(n.on && c.asked == 1, "asked when the switch is turned on")
    n.tell(m)
    same(c.sent, ["a"], "sent")
    n.turn {}
    n.tell(m)
    check(!n.on && c.asked == 1 && c.sent == ["a"], "turned off without a question")

    let d = FakeCenter(), no = Notices(d, wanted: true) // the setting is from before the permission was taken away
    no.look {}
    no.tell(m)
    check(d.asked == 0 && d.sent.isEmpty && !no.on, "wanted, but not allowed: no question at the start and nothing sent")
    d.answer = .denied
    no.turn {}
    check(no.denied && !no.on && !no.wanted, "denied")
}

// ---- files, in a home folder of its own
let home = URL(fileURLWithPath: NSTemporaryDirectory()).appendingPathComponent("menubar-\(UUID().uuidString)")
let files = Files(home: home)
defer { try? FileManager.default.removeItem(at: home) }
func put(_ u: URL, _ text: String) {
    try! FileManager.default.createDirectory(at: u.deletingLastPathComponent(), withIntermediateDirectories: true)
    try! text.write(to: u, atomically: true, encoding: .utf8)
}

func agent(_ label: String) -> String {
    "<?xml version=\"1.0\"?><plist version=\"1.0\"><dict><key>Label</key><string>\(label)</string><key>ProgramArguments</key><array><string>/x</string></array><key>RunAtLoad</key><true/></dict></plist>"
}

do {
    same(Settings.load(files), Settings(), "no file yet")
    same(Settings().knownSuffix(files), "lab", "default suffix")
    put(files.suffix, "home.arpa\n")
    same(Settings().knownSuffix(files), "home.arpa", "suffix from the file")
    put(files.suffix, "evil.com/x")
    same(Settings().knownSuffix(files), "lab", "a suffix that is none")
    var s = Settings()
    (s.language, s.notify, s.suffix) = (.en, true, "test")
    s.save(files)
    same(Settings.load(files), s, "saved")
    same((try! FileManager.default.attributesOfItem(atPath: files.settings.path))[.posixPermissions] as? Int, 0o600, "settings are private")
    put(files.settings, "{\"notify\":true,\"later\":1}")
    same([Settings.load(files).notify, Settings.load(files).language == .auto], [true, true], "a file from another version")

    same(LoginAgent.opens(files), nil, "no agent")
    put(files.agent, agent("com.example.other"))
    LoginAgent.set(false, files)
    same(LoginAgent.opens(files), nil, "an agent of somebody else")
    check(try! String(contentsOf: files.agent, encoding: .utf8) == agent("com.example.other"), "is not written to")
    put(files.agent, agent(appLabel))
    same(LoginAgent.opens(files), true, "opens at login")
    LoginAgent.set(false, files)
    same(LoginAgent.opens(files), false, "does not")
    check(try! String(contentsOf: files.agent, encoding: .utf8).contains("/x"), "the rest of the agent stays")
}

// ---- launchctl, never the real one
do {
    var calls: [[String]] = []
    var results: [String: [Int32]] = [:]
    func run(_ a: [String]) -> Int32 {
        calls.append(a)
        guard var r = results[a[0]], !r.isEmpty else { return a[0] == "print" ? 113 : 0 }
        let x = r.removeFirst()
        results[a[0]] = r
        return x
    }
    func restart(_ silent: Bool) -> Bool? { restartPanel(files, uid: 501, stillSilent: { silent }, run: run, pause: { _ in }) }

    same(restart(true), false, "the panel is not installed")
    put(files.panelAgent, agent(panelLabel))
    same(restart(false), nil, "it answers after all")
    same(calls, [], "so nothing was stopped")
    results = ["print": [0, 0, 113], "bootstrap": [5, 0]]
    same(restart(true), true, "started at the second try")
    let job = "gui/501/com.macminiops.panel", start = ["bootstrap", "gui/501", files.panelAgent.path]
    same(calls, [["bootout", job], ["print", job], ["print", job], ["print", job], start, start], "waits until the old one is gone")
    results = ["bootstrap": [5, 5, 5, 5]]
    same(restart(true), false, "gives up")

    calls = []
    results = [:]
    same(handOver(files, env: ["XPC_SERVICE_NAME": appLabel], uid: 501, run: run), false, "launchd started this copy")
    same(calls, [], "nothing to do")
    same(handOver(files, env: ["XPC_SERVICE_NAME": "application.\(appLabel).1.2"], uid: 501, run: run), true, "opened from the Finder")
    same(calls, [["kickstart", "gui/501/\(appLabel)"]], "launchd starts it")
    results = ["kickstart": [113]]
    same(handOver(files, env: [:], uid: 501, run: run), false, "not loaded: this copy stays")
    try! FileManager.default.removeItem(at: files.agent)
    same(handOver(files, env: [:], uid: 501, run: run), false, "no agent")
}

same(["v1.9.1", "v1.10.0", "v1.9.0-3-gabcdef0", "v2.0.0", "v0.12.3", "dev", "", "v1.10.0-dirty"].map(isBeforeSocket), [true, false, true, false, true, false, false, false], "before the socket")

print(failed == 0 ? "ok" : "\(failed) failed")
exit(failed == 0 ? 0 : 1)
