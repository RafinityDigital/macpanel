import Foundation

// The menu as data. App.swift only turns it into an NSMenu, so what the menu says and does can be tested without a screen (--dump-menu).

struct Action: Codable, Equatable {
    /// All that this app can do. There is no action that starts or stops a service or a site.
    enum Kind: String, Codable { case page, site, restart, log, guide, notify, login, language, quit }

    let kind: Kind
    var target = ""
}

struct Row: Codable, Equatable {
    enum Kind: String, Codable { case title, item, alert, line }

    let kind: Kind
    var text = ""
    var detail: String? // a second line, smaller
    var value: String? // at the right side
    var level: String? // alert: bad | warn
    var key: String? // the shortcut, with Command
    var checked: Bool?
    var action: Action? // nil = cannot be chosen
    var rows: [Row]? // a submenu

    static let line = Row(kind: .line)
}

struct Menu: Codable, Equatable {
    let badge: String // next to the icon
    let label: String // what VoiceOver says for the icon
    let rows: [Row]
}

enum Phase: Equatable {
    case waiting
    case summary(Summary)
    case old
    case unreadable
    case down(since: Date, restartFailed: Bool)
    case restarting
}

struct Switches: Equatable {
    var language = LangChoice.auto
    var notify = false
    var notifyDenied = false
    var login: Bool? // nil = there is no LaunchAgent
}

let mostAlerts = 5

func buildMenu(_ phase: Phase, _ sw: Switches, lang: Lang, now: Date, calendar: Calendar) -> Menu {
    let open = Row(kind: .item, text: Text.open(lang), key: "o", action: Action(kind: .page, target: "#/ringkasan"))
    let help = [Row(kind: .item, text: Text.log(lang), action: Action(kind: .log)), Row(kind: .item, text: Text.guide(lang), action: Action(kind: .guide))]
    func title(_ t: Text, _ detail: String?) -> [Row] { [Row(kind: .title, text: t(lang), detail: detail), .line] }

    var badge = "", said: String, rows: [Row]
    switch phase {
    case .waiting:
        rows = title(.waiting, Text.waitingHint(lang)) + [open]
        (badge, said) = ("", Text.waiting(lang))
    case .restarting:
        rows = title(.restarting, nil) + help
        (badge, said) = ("!", Text.restarting(lang))
    case .old:
        rows = title(.old, Text.oldHint(lang)) + [open, Row(kind: .item, text: Text.updates(lang), action: Action(kind: .page, target: "#/pembaruan/macpanel"))]
        (badge, said) = ("?", Text.old(lang))
    case .unreadable:
        rows = title(.unreadable, Text.unreadableHint(lang)) + [open] + help
        (badge, said) = ("?", Text.unreadable(lang))
    case let .down(since, failed):
        let detail = failed ? Text.restartFailed(lang) : Text.noAnswerSince(lang, ["time": clock(since, lang, calendar)])
        rows = title(.noAnswer, detail) + [Row(kind: .item, text: Text.restart(lang), action: Action(kind: .restart))] + help
        (badge, said) = ("!", Text.noAnswer(lang))
    case let .summary(s):
        (badge, said, rows) = summaryRows(s, open, lang, now, calendar)
    }
    rows += [.line, Row(kind: .item, text: Text.notify(lang), detail: sw.notifyDenied ? Text.notifyDenied(lang) : nil, checked: sw.notify && !sw.notifyDenied, action: Action(kind: .notify)),
             Row(kind: .item, text: Text.login(lang), detail: sw.login == nil ? Text.loginMissing(lang) : nil, checked: sw.login ?? false, action: sw.login == nil ? nil : Action(kind: .login)),
             Row(kind: .item, text: Text.language(lang), rows: LangChoice.allCases.map {
                 Row(kind: .item, text: [.auto: Text.auto(lang), .id: "Indonesia", .en: "English"][$0]!, checked: sw.language == $0, action: Action(kind: .language, target: $0.rawValue))
             }),
             .line, Row(kind: .item, text: Text.quit(lang), key: "q", action: Action(kind: .quit))]
    return Menu(badge: badge, label: "MacPanel: \(said)", rows: rows)
}

private func summaryRows(_ s: Summary, _ open: Row, _ lang: Lang, _ now: Date, _ cal: Calendar) -> (String, String, [Row]) {
    func page(_ link: String) -> Action? { panelURL(link, suffix: s.tld) == nil ? nil : Action(kind: .page, target: link) }
    func info(_ t: Text, _ value: String, _ link: String) -> Row { Row(kind: .item, text: t(lang), value: value, action: page(link)) }

    let alerts = s.alerts.filter { $0.level == "bad" } + s.alerts.filter { $0.level != "bad" }
    var badge = alerts.isEmpty ? "" : String(alerts.count)
    var head = alerts.isEmpty ? Text.normal(lang) : count(alerts.count, .attention, .attentionOne, lang)
    if !s.known { (badge, head) = ("?", Text.unknownState(lang)) }
    let checked = s.checked == 0 ? Text.checkedNever(lang) : Text.checked(lang, ["ago": ago(Date(timeIntervalSince1970: Double(s.checked)), now: now, lang)])

    var rows = [Row(kind: .title, text: head, detail: checked), .line]
    for a in alerts.prefix(mostAlerts) {
        rows.append(Row(kind: .alert, text: a.title, detail: a.detail.isEmpty ? nil : a.detail, level: a.level == "bad" ? "bad" : "warn", action: page(a.link)))
    }
    if alerts.count > mostAlerts { rows.append(Row(kind: .item, text: Text.more(lang, ["n": String(alerts.count - mostAlerts)]), action: open.action)) }
    if !alerts.isEmpty { rows.append(.line) }

    let states: [String: Text] = ["up": .siteUp, "down": .siteDown, "docker": .siteDocker, "paused": .sitePaused, "maint": .siteMaint]
    let sites = s.sites.map {
        Row(kind: .item, text: $0.name, value: (states[$0.state] ?? .notChecked)(lang), action: siteURL($0.name, suffix: s.tld) == nil ? nil : Action(kind: .site, target: $0.name))
    }
    let new = s.update.to.isEmpty ? (s.update.known ? nil : Text.notChecked(lang)) : Text.available(lang, ["version": String(s.update.to.drop(while: { $0 == "v" }))])
    rows += [open, Row(kind: .item, text: Text.sites(lang), rows: sites.isEmpty ? [Row(kind: .item, text: Text.noSites(lang))] : sites),
             Row(kind: .item, text: Text.updates(lang), value: new, action: page(s.update.to.isEmpty ? "#/pembaruan" : "#/pembaruan/macpanel")), .line,
             info(.memory, s.mem.map { "\($0)%" } ?? Text.unknown(lang), "#/pantau"), info(.disk, s.disk.map { "\($0)%" } ?? Text.unknown(lang), "#/pantau")]
    if alerts.isEmpty {
        let last: String
        switch s.backup.state {
        case "ok": last = day(Date(timeIntervalSince1970: Double(s.backup.at)), now: now, lang, cal)
        case "none": last = Text.never(lang)
        default: last = Text.unknown(lang)
        }
        rows.append(info(.backup, last, "#/backup"))
    }
    return (badge, s.known ? head : Text.badgeUnknown(lang), rows)
}
