import Foundation

let appLabel = "com.macminiops.menubar"
let panelLabel = "com.macminiops.panel"

/// The files of this app and of the panel that it uses. home is a parameter so that the tests never touch the real one.
struct Files {
    let home: URL

    var socket: String { home.appendingPathComponent(".config/macminiops/menubar.sock").path }
    var settings: URL { home.appendingPathComponent(".config/macminiops/menubar.json") }
    var agent: URL { home.appendingPathComponent("Library/LaunchAgents/\(appLabel).plist") }
    var panelAgent: URL { home.appendingPathComponent("Library/LaunchAgents/\(panelLabel).plist") }
    var log: URL { home.appendingPathComponent("Library/Logs/panel.log") }
    var suffix: URL { home.appendingPathComponent("MacPanel/server/tld") }
}

/// No Keychain and no UserDefaults: one file next to the other settings of MacPanel, which `macpanel app remove menubar` deletes with the rest.
struct Settings: Codable, Equatable {
    var language = LangChoice.auto
    var notify = false
    var suffix = "" // the domain suffix of the last answer, to open the panel when it does not say

    init() {}

    /// A key that is missing, because the file is from another version, keeps its default and does not cost the others.
    init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        language = (try? c.decode(LangChoice.self, forKey: .language)) ?? .auto
        notify = (try? c.decode(Bool.self, forKey: .notify)) ?? false
        suffix = (try? c.decode(String.self, forKey: .suffix)) ?? ""
    }

    static func load(_ f: Files) -> Settings { (try? JSONDecoder().decode(Settings.self, from: Data(contentsOf: f.settings))) ?? Settings() }

    func save(_ f: Files) {
        guard let data = try? JSONEncoder().encode(self) else { return }
        try? FileManager.default.createDirectory(at: f.settings.deletingLastPathComponent(), withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        try? data.write(to: f.settings, options: .atomic)
        try? FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: f.settings.path)
    }

    func knownSuffix(_ f: Files) -> String {
        if validSuffix(suffix) { return suffix }
        let s = ((try? String(contentsOf: f.suffix, encoding: .utf8)) ?? "").trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        return validSuffix(s) ? s : "lab"
    }
}

/// "Open at login" is RunAtLoad in the LaunchAgent. launchd reads the file at the next login, so nothing has to be loaded again and the app keeps running.
enum LoginAgent {
    private static func plist(_ f: Files) -> [String: Any]? {
        guard let data = try? Data(contentsOf: f.agent), let d = try? PropertyListSerialization.propertyList(from: data, format: nil) as? [String: Any],
              d["Label"] as? String == appLabel else { return nil }
        return d
    }

    static func opens(_ f: Files) -> Bool? { plist(f).map { $0["RunAtLoad"] as? Bool ?? false } }

    static func set(_ on: Bool, _ f: Files) {
        guard var d = plist(f) else { return }
        d["RunAtLoad"] = on
        guard let data = try? PropertyListSerialization.data(fromPropertyList: d, format: .xml, options: 0) else { return }
        try? data.write(to: f.agent, options: .atomic)
        try? FileManager.default.setAttributes([.posixPermissions: 0o644], ofItemAtPath: f.agent.path)
    }
}

/// launchctl, or a stand-in in the tests: its exit code.
typealias Launchctl = ([String]) -> Int32

func launchctl(_ args: [String]) -> Int32 {
    let p = Process()
    p.executableURL = URL(fileURLWithPath: "/bin/launchctl")
    p.arguments = args
    (p.standardInput, p.standardOutput, p.standardError) = (FileHandle.nullDevice, FileHandle.nullDevice, FileHandle.nullDevice)
    guard (try? p.run()) != nil else { return -1 }
    p.waitUntilExit()
    return p.terminationStatus
}

/// Starts the panel again, only when it still does not answer. bootout and bootstrap like cli/labcli/launchd.py: `kickstart -k` fails after a new build.
/// nil = it answers by itself.
func restartPanel(_ f: Files, uid: uid_t, stillSilent: () -> Bool, run: Launchctl, pause: (TimeInterval) -> Void) -> Bool? {
    guard stillSilent() else { return nil }
    guard FileManager.default.fileExists(atPath: f.panelAgent.path) else { return false }
    let domain = "gui/\(uid)", job = "\(domain)/\(panelLabel)"
    _ = run(["bootout", job])
    var waits = 0
    while waits < 40, run(["print", job]) == 0 {
        pause(0.25)
        waits += 1
    }
    for attempt in 0..<4 {
        if run(["bootstrap", domain, f.panelAgent.path]) == 0 { return true }
        if attempt < 3 { pause(1) }
    }
    return false
}

/// Opened from the Finder: launchd starts the app instead, so that there is one copy and an update can replace it. true = this copy can go.
func handOver(_ f: Files, env: [String: String], uid: uid_t, run: Launchctl) -> Bool {
    guard env["XPC_SERVICE_NAME"] != appLabel, LoginAgent.opens(f) != nil else { return false }
    return run(["kickstart", "gui/\(uid)/\(appLabel)"]) == 0
}
