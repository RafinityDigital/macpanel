import AppKit
import UserNotifications

/// UNUserNotificationCenter behind the rules of Notices.
final class SystemNotices: NSObject, NoticeCenter, UNUserNotificationCenterDelegate {
    private let center = UNUserNotificationCenter.current()
    var opened: (String) -> Void = { _ in }

    override init() {
        super.init()
        center.delegate = self
    }

    func permission(_ done: @escaping (Permission) -> Void) {
        center.getNotificationSettings { s in
            let p: Permission = s.authorizationStatus == .notDetermined ? .unasked : s.authorizationStatus == .denied ? .denied : .granted
            DispatchQueue.main.async { done(p) }
        }
    }

    func ask(_ done: @escaping (Permission) -> Void) {
        center.requestAuthorization(options: [.alert, .sound]) { [weak self] _, _ in self?.permission(done) }
    }

    func send(_ m: Message) {
        let c = UNMutableNotificationContent()
        (c.title, c.body, c.sound, c.userInfo) = (m.title, m.body, .default, ["link": m.link])
        center.add(UNNotificationRequest(identifier: m.id, content: c, trigger: nil)) // the same id: the message that it is over replaces the one that it began
    }

    func userNotificationCenter(_: UNUserNotificationCenter, willPresent _: UNNotification, withCompletionHandler done: @escaping (UNNotificationPresentationOptions) -> Void) {
        done([.banner, .sound])
    }

    func userNotificationCenter(_: UNUserNotificationCenter, didReceive r: UNNotificationResponse, withCompletionHandler done: @escaping () -> Void) {
        let link = r.notification.request.content.userInfo["link"] as? String ?? ""
        DispatchQueue.main.async { self.opened(link) }
        done()
    }
}

final class App: NSObject, NSApplicationDelegate, NSMenuDelegate {
    private let files: Files
    private let queue = DispatchQueue(label: appLabel) // one question at a time, off the main thread
    private var settings: Settings
    private var watch = Watch(), news = News()
    private var item: NSStatusItem!
    private let menu = NSMenu()
    private var timer: Timer?
    private var asking = false, asleep = false
    private var notices: Notices!

    init(_ files: Files) {
        self.files = files
        settings = Settings.load(files)
    }

    private var lang: Lang { settings.language.lang(preferred: Locale.preferredLanguages) }

    func applicationDidFinishLaunching(_: Notification) {
        let center = SystemNotices()
        center.opened = { [weak self] in self?.openPage($0) }
        notices = Notices(center, wanted: settings.notify)
        item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        item.button?.image = Self.icon
        item.button?.imagePosition = .imageLeading
        menu.delegate = self
        menu.autoenablesItems = false
        item.menu = menu
        let ws = NSWorkspace.shared.notificationCenter
        ws.addObserver(self, selector: #selector(willSleep), name: NSWorkspace.willSleepNotification, object: nil)
        ws.addObserver(self, selector: #selector(didWake), name: NSWorkspace.didWakeNotification, object: nil)
        notices.look { [weak self] in self?.show() }
        show()
        check()
    }

    // ---- looking

    @objc private func willSleep() {
        asleep = true
        timer?.invalidate()
    }

    @objc private func didWake() {
        asleep = false
        watch.woke()
        check()
    }

    @objc private func check() {
        guard !asking, !asleep else { return }
        asking = true
        let (files, lang) = (self.files, self.lang)
        queue.async {
            let r = look(files, lang)
            DispatchQueue.main.async { self.saw(r, lang) }
        }
    }

    private func saw(_ r: Reading, _ lang: Lang) {
        asking = false
        watch.saw(r, at: Date())
        if case let .summary(s) = r {
            if settings.suffix != s.tld {
                settings.suffix = s.tld
                settings.save(files)
            }
            notices.tell(news.saw(s, lang))
        }
        var since: Date?
        if case let .down(at, _) = watch.phase { since = at }
        if r != .silent || watch.isDown { notices.tell(news.panel(down: watch.isDown, lang, .current, since: since)) }
        show()
        again()
    }

    private func again() {
        timer?.invalidate()
        guard !asleep else { return }
        let t = Timer(timeInterval: watch.next, target: self, selector: #selector(check), userInfo: nil, repeats: false)
        t.tolerance = watch.next / 10
        RunLoop.main.add(t, forMode: .common) // also while the menu is open
        timer = t
    }

    // ---- showing

    func menuWillOpen(_: NSMenu) {
        show()
        check()
        notices.look { [weak self] in self?.show() }
    }

    private func show() {
        let sw = Switches(language: settings.language, notify: notices.on, notifyDenied: notices.denied, login: LoginAgent.opens(files))
        let m = buildMenu(watch.phase, sw, lang: lang, now: Date(), calendar: .current)
        item.button?.title = m.badge.isEmpty ? "" : " " + m.badge
        item.button?.toolTip = m.label
        item.button?.setAccessibilityLabel(m.label)
        fill(menu, m.rows)
    }

    /// Items stay where they are, so that the menu does not jump when an answer arrives while it is open.
    private func fill(_ menu: NSMenu, _ rows: [Row]) {
        for (i, row) in rows.enumerated() {
            if i < menu.items.count, menu.items[i].isSeparatorItem == (row.kind == .line) {
                if row.kind != .line { dress(menu.items[i], row) }
                continue
            }
            let new = row.kind == .line ? NSMenuItem.separator() : NSMenuItem()
            if row.kind != .line { dress(new, row) }
            menu.insertItem(new, at: i)
        }
        while menu.items.count > rows.count { menu.removeItem(at: menu.items.count - 1) }
    }

    private func dress(_ i: NSMenuItem, _ row: Row) {
        i.title = row.text
        i.attributedTitle = Self.styled(row)
        i.state = row.checked == true ? .on : .off
        i.keyEquivalent = row.key ?? ""
        i.representedObject = row.action
        (i.target, i.action) = row.action == nil ? (nil, nil) : (self, #selector(chosen(_:)))
        i.isEnabled = row.action != nil || row.rows != nil
        i.image = row.kind == .alert ? Self.mark(row.level == "bad") : nil
        i.setAccessibilityLabel([row.text, row.value, row.detail].compactMap { $0 }.joined(separator: ", "))
        guard let rows = row.rows else {
            i.submenu = nil
            return
        }
        let sub = i.submenu ?? NSMenu()
        sub.autoenablesItems = false
        fill(sub, rows)
        i.submenu = sub
    }

    private static func styled(_ row: Row) -> NSAttributedString? {
        guard row.kind == .title || row.detail != nil || row.value != nil else { return nil }
        let size = NSFont.systemFontSize, small = NSFont.smallSystemFontSize
        let s = NSMutableAttributedString(string: row.text, attributes: [.font: row.kind == .title ? NSFont.boldSystemFont(ofSize: size) : NSFont.menuFont(ofSize: size)])
        if row.kind == .title { s.addAttribute(.foregroundColor, value: NSColor.labelColor, range: NSRange(location: 0, length: s.length)) }
        if let v = row.value {
            let p = NSMutableParagraphStyle()
            p.tabStops = [NSTextTab(textAlignment: .right, location: 270)]
            s.append(NSAttributedString(string: "\t" + v, attributes: [.font: NSFont.menuFont(ofSize: size), .foregroundColor: NSColor.secondaryLabelColor]))
            s.addAttribute(.paragraphStyle, value: p, range: NSRange(location: 0, length: s.length))
        }
        if let d = row.detail {
            s.append(NSAttributedString(string: "\n" + d, attributes: [.font: NSFont.menuFont(ofSize: small), .foregroundColor: NSColor.secondaryLabelColor]))
        }
        return s
    }

    /// Two shapes, so that the level does not depend on the colour alone.
    private static func mark(_ bad: Bool) -> NSImage? {
        NSImage(systemSymbolName: bad ? "exclamationmark.octagon.fill" : "exclamationmark.triangle.fill", accessibilityDescription: nil)?
            .withSymbolConfiguration(.init(paletteColors: [.white, bad ? .systemRed : .systemOrange]))
    }

    /// The sign of MacPanel, one colour: macOS makes it dark or light.
    private static let icon: NSImage = {
        let i = NSImage(size: NSSize(width: 18, height: 18), flipped: true) { _ in
            NSColor.black.setStroke()
            let p = NSBezierPath(roundedRect: NSRect(x: 2.5, y: 3.5, width: 13, height: 11), xRadius: 2, yRadius: 2)
            p.move(to: NSPoint(x: 2.5, y: 7.2))
            p.line(to: NSPoint(x: 15.5, y: 7.2))
            p.move(to: NSPoint(x: 6.6, y: 7.2))
            p.line(to: NSPoint(x: 6.6, y: 14.5))
            p.lineWidth = 1.5
            p.stroke()
            return true
        }
        i.isTemplate = true
        return i
    }()

    // ---- doing

    @objc private func chosen(_ i: NSMenuItem) {
        guard let a = i.representedObject as? Action else { return }
        switch a.kind {
        case .page: openPage(a.target)
        case .site: siteURL(a.target, suffix: settings.knownSuffix(files)).map { _ = NSWorkspace.shared.open($0) }
        case .guide: NSWorkspace.shared.open(guideURL(lang))
        case .log: NSWorkspace.shared.open(files.log)
        case .restart: restart()
        case .notify: turnNotices()
        case .login: LoginAgent.opens(files).map { LoginAgent.set(!$0, files) }
        case .language:
            settings.language = LangChoice(rawValue: a.target) ?? .auto
            settings.save(files)
            check() // the alerts come in the language of the question
        case .quit: NSApp.terminate(nil)
        }
        show()
    }

    private func openPage(_ link: String) {
        panelURL(link, suffix: settings.knownSuffix(files)).map { _ = NSWorkspace.shared.open($0) }
    }

    private func turnNotices() {
        notices.turn { [weak self] in
            guard let self else { return }
            settings.notify = notices.wanted
            settings.save(files)
            show()
            guard notices.denied else { return }
            let box = NSAlert()
            (box.messageText, box.informativeText) = (Text.notify(lang), Text.notifyDenied(lang))
            NSApp.activate(ignoringOtherApps: true)
            box.runModal()
        }
    }

    private func restart() {
        guard watch.isDown else { return }
        watch.restarting()
        let (files, lang) = (self.files, self.lang)
        queue.async {
            let ok = restartPanel(files, uid: getuid(), stillSilent: { look(files, lang) == .silent }, run: launchctl, pause: Thread.sleep(forTimeInterval:))
            DispatchQueue.main.async {
                self.watch.restarted(ok: ok ?? true, at: Date())
                self.show()
                DispatchQueue.main.asyncAfter(deadline: .now() + 2) { self.check() }
            }
        }
    }
}
