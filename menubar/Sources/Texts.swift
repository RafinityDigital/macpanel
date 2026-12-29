import Foundation

enum Lang: String, Codable, CaseIterable { case id, en }

/// What the user chose; auto follows macOS.
enum LangChoice: String, Codable, CaseIterable {
    case auto, id, en

    func lang(preferred: [String]) -> Lang {
        switch self {
        case .id: return .id
        case .en: return .en
        case .auto: return preferred.first.map { $0 == "id" || $0.hasPrefix("id-") || $0.hasPrefix("id_") } == true ? .id : .en
        }
    }
}

/// Every text of the app itself. The sentences of the alerts come from the panel.
enum Text: String, CaseIterable {
    case normal, attention, attentionOne, unknownState, checked, checkedNever, noAnswer, noAnswerSince, restarting, restartFailed, waiting, waitingHint
    case old, oldHint, unreadable, unreadableHint
    case open, sites, noSites, updates, available, notChecked, memory, disk, backup, never, unknown, more
    case restart, log, guide, notify, notifyDenied, login, loginMissing, language, auto, quit
    case today, yesterday, now, minutes, minutesOne, hours, hoursOne, days, daysOne
    case siteUp, siteDown, siteDocker, sitePaused, siteMaint
    case downOver, manyNew, manyOver, badgeUnknown

    var both: (id: String, en: String) {
        switch self {
        case .normal: return ("Semua berjalan normal", "Everything is running normally")
        case .attention: return ("{n} hal perlu diperhatikan", "{n} things need attention")
        case .attentionOne: return ("{n} hal perlu diperhatikan", "{n} thing needs attention")
        case .unknownState: return ("Keadaan belum diketahui", "Status not known yet")
        case .checked: return ("Dicek {ago}", "Checked {ago}")
        case .checkedNever: return ("MacPanel baru mulai memeriksa.", "MacPanel has just started checking.")
        case .noAnswer: return ("MacPanel tidak menjawab", "MacPanel is not responding")
        case .noAnswerSince: return ("Sejak {time}. Situs Anda mungkin tetap berjalan.", "Since {time}. Your sites may still be running.")
        case .restarting: return ("Menjalankan ulang MacPanel…", "Restarting MacPanel…")
        case .restartFailed: return ("Gagal dijalankan ulang. Buka panduan di bawah.", "The restart failed. Open the guide below.")
        case .waiting: return ("Menghubungi MacPanel…", "Contacting MacPanel…")
        case .waitingHint: return ("Belum ada jawaban.", "No answer yet.")
        case .old: return ("MacPanel perlu diperbarui", "MacPanel needs an update")
        case .oldHint: return ("Versinya lebih lama daripada aplikasi ini.", "It is older than this app.")
        case .unreadable: return ("Data MacPanel tidak terbaca", "The data from MacPanel cannot be read")
        case .unreadableHint: return ("Buka MacPanel untuk melihat keadaannya.", "Open MacPanel to see the status.")
        case .open: return ("Buka MacPanel", "Open MacPanel")
        case .sites: return ("Website", "Websites")
        case .noSites: return ("Belum ada situs", "No sites yet")
        case .updates: return ("Pembaruan", "Updates")
        case .available: return ("{version} tersedia", "{version} available")
        case .notChecked: return ("belum dicek", "not checked yet")
        case .memory: return ("Memori", "Memory")
        case .disk: return ("Disk internal", "Internal disk")
        case .backup: return ("Backup terakhir", "Last backup")
        case .never: return ("belum pernah", "never")
        case .unknown: return ("tidak diketahui", "unknown")
        case .more: return ("{n} lainnya", "{n} more")
        case .restart: return ("Jalankan ulang MacPanel", "Restart MacPanel")
        case .log: return ("Lihat log panel", "View the panel log")
        case .guide: return ("Panduan pemecahan masalah", "Troubleshooting guide")
        case .notify: return ("Pemberitahuan di Mac ini", "Notifications on this Mac")
        case .notifyDenied:
            return ("Izinkan dulu di System Settings > Notifications > MacPanel.", "Allow them first in System Settings > Notifications > MacPanel.")
        case .login: return ("Buka saat login", "Open at login")
        case .loginMissing: return ("Pasang ulang dari halaman Aplikasi.", "Install it again from the Apps page.")
        case .language: return ("Bahasa", "Language")
        case .auto: return ("Otomatis", "Automatic")
        case .quit: return ("Keluar", "Quit")
        case .today: return ("hari ini {time}", "today {time}")
        case .yesterday: return ("kemarin {time}", "yesterday {time}")
        case .now: return ("baru saja", "just now")
        case .minutes: return ("{n} menit lalu", "{n} minutes ago")
        case .minutesOne: return ("{n} menit lalu", "{n} minute ago")
        case .hours: return ("{n} jam lalu", "{n} hours ago")
        case .hoursOne: return ("{n} jam lalu", "{n} hour ago")
        case .days: return ("{n} hari lalu", "{n} days ago")
        case .daysOne: return ("{n} hari lalu", "{n} day ago")
        case .siteUp: return ("berjalan", "running")
        case .siteDown: return ("tidak menjawab", "not responding")
        case .siteDocker: return ("menunggu Docker", "waiting for Docker")
        case .sitePaused: return ("dijeda", "paused")
        case .siteMaint: return ("mode perawatan", "maintenance mode")
        case .downOver: return ("MacPanel menjawab lagi", "MacPanel is responding again")
        case .manyNew: return ("{n} hal baru perlu diperhatikan", "{n} new things need attention")
        case .manyOver: return ("{n} hal sudah pulih", "{n} things have recovered")
        case .badgeUnknown: return ("keadaan belum diketahui", "status not known")
        }
    }

    func callAsFunction(_ lang: Lang, _ values: [String: String] = [:]) -> String {
        values.reduce(lang == .id ? both.id : both.en) { $0.replacingOccurrences(of: "{\($1.key)}", with: $1.value) }
    }
}

/// "3 menit lalu", with the singular that English needs.
func count(_ n: Int, _ many: Text, _ one: Text, _ lang: Lang) -> String { (n == 1 ? one : many)(lang, ["n": String(n)]) }

func ago(_ at: Date, now: Date, _ lang: Lang) -> String {
    let s = Int(now.timeIntervalSince(at))
    switch s {
    case ..<60: return Text.now(lang)
    case ..<3600: return count(s / 60, .minutes, .minutesOne, lang)
    case ..<86400: return count(s / 3600, .hours, .hoursOne, lang)
    default: return count(s / 86400, .days, .daysOne, lang)
    }
}

/// "02.30" in Indonesian, "02:30" in English.
func clock(_ at: Date, _ lang: Lang, _ cal: Calendar) -> String {
    let c = cal.dateComponents([.hour, .minute], from: at)
    return String(format: lang == .id ? "%02d.%02d" : "%02d:%02d", c.hour ?? 0, c.minute ?? 0)
}

/// "hari ini 02.30", "kemarin 02.30", "3 hari lalu".
func day(_ at: Date, now: Date, _ lang: Lang, _ cal: Calendar) -> String {
    let n = cal.dateComponents([.day], from: cal.startOfDay(for: at), to: cal.startOfDay(for: now)).day ?? 0
    switch n {
    case ...0: return Text.today(lang, ["time": clock(at, lang, cal)])
    case 1: return Text.yesterday(lang, ["time": clock(at, lang, cal)])
    default: return count(n, .days, .daysOne, lang)
    }
}
