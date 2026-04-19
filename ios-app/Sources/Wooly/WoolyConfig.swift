import Foundation

enum WoolyConfig {
    static let piURLKey = "wooly.pi.url"
    static let bearerKey = "wooly.pi.bearer"

    static var piURL: URL {
        get {
            let s = UserDefaults.standard.string(forKey: piURLKey) ?? "http://100.85.125.15:9100"
            return URL(string: s)!
        }
        set { UserDefaults.standard.set(newValue.absoluteString, forKey: piURLKey) }
    }

    static var piURLString: String {
        get { UserDefaults.standard.string(forKey: piURLKey) ?? "http://100.85.125.15:9100" }
        set { UserDefaults.standard.set(newValue, forKey: piURLKey) }
    }

    static var bearer: String {
        get { UserDefaults.standard.string(forKey: bearerKey) ?? "" }
        set { UserDefaults.standard.set(newValue, forKey: bearerKey) }
    }
}
