import Foundation

// The app opens a site, a page of the panel, and the fixed address of the guide. It puts each address together itself: a link that came from the panel is only
// used when it looks exactly like a page of the panel.

func validSuffix(_ s: String) -> Bool {
    s.count <= 40 && s.wholeMatch(of: #/[a-z]([a-z0-9-]{0,18}[a-z0-9])?(\.[a-z]([a-z0-9-]{0,18}[a-z0-9])?){0,2}/#) != nil
}

private func address(_ host: String, _ page: String = "") -> URL? {
    guard let u = URL(string: "https://\(host)/\(page)"), u.scheme == "https", u.host == host, u.user == nil, u.port == nil else { return nil }
    return u
}

/// page: "#/backup", "#/website/toko".
func panelURL(_ page: String, suffix: String) -> URL? {
    guard validSuffix(suffix), page.wholeMatch(of: #/#\/[a-z]{1,30}(\/[a-z0-9-]{1,60}){0,3}/#) != nil else { return nil }
    return address("panel.\(suffix)", page)
}

func siteURL(_ name: String, suffix: String) -> URL? {
    guard validSuffix(suffix), name.wholeMatch(of: #/[a-z0-9]([a-z0-9-]{0,38}[a-z0-9])?/#) != nil else { return nil }
    return address("\(name).\(suffix)")
}

func guideURL(_ lang: Lang) -> URL {
    URL(string: "https://github.com/RafinityDigital/macpanel/blob/stable/docs/guide/\(lang == .en ? "en/" : "")10-pemecahan-masalah.md")!
}
