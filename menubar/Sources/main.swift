import AppKit

let args = Array(CommandLine.arguments.dropFirst())

if !args.isEmpty {
    // The mode for the tests: no window, no icon, nothing of this Mac is read.
    guard args.count == 4, args[0] == "--dump-menu", args[2] == "--lang", let lang = Lang(rawValue: args[3]) else {
        FileHandle.standardError.write(Data("usage: MacPanel --dump-menu <file.json> --lang id|en\n".utf8))
        exit(2)
    }
    do { try dumpMenus(to: args[1], lang) } catch {
        FileHandle.standardError.write(Data("\(error.localizedDescription)\n".utf8))
        exit(1)
    }
    exit(0)
}

let files = Files(home: FileManager.default.homeDirectoryForCurrentUser)
if handOver(files, env: ProcessInfo.processInfo.environment, uid: getuid(), run: launchctl) { exit(0) }
if let id = Bundle.main.bundleIdentifier, NSRunningApplication.runningApplications(withBundleIdentifier: id).contains(where: { $0 != .current }) { exit(0) }

let delegate = App(files)
NSApplication.shared.delegate = delegate
NSApplication.shared.setActivationPolicy(.accessory)
NSApplication.shared.run()
