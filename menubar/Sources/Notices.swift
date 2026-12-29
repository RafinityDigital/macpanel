import Foundation

enum Permission { case unasked, granted, denied }

/// The part of UNUserNotificationCenter that is used here, so that the rules can be tested without the dialog of macOS.
protocol NoticeCenter: AnyObject {
    func permission(_ done: @escaping (Permission) -> Void)
    func ask(_ done: @escaping (Permission) -> Void)
    func send(_ m: Message)
}

/// macOS is asked for permission only when the user turns the switch on, never when the app starts.
final class Notices {
    private let center: NoticeCenter
    private(set) var wanted: Bool
    private(set) var permission = Permission.unasked
    var denied: Bool { permission == .denied }
    var on: Bool { wanted && permission == .granted }

    init(_ center: NoticeCenter, wanted: Bool) { (self.center, self.wanted) = (center, wanted) }

    /// The user can change the permission in System Settings at any time.
    func look(_ done: @escaping () -> Void) {
        center.permission { [weak self] in
            self?.permission = $0
            done()
        }
    }

    func turn(_ done: @escaping () -> Void) {
        if on {
            wanted = false
            done()
            return
        }
        center.ask { [weak self] in
            self?.permission = $0
            self?.wanted = $0 == .granted
            done()
        }
    }

    func tell(_ all: [Message]) {
        guard on else { return }
        all.forEach(center.send)
    }
}
