import Foundation

// Mac Tailscale IP + port. Phone must be on the same Tailnet.
// Rebuild + reinstall if Mac's Tailscale IP changes.
enum ProxyConfig {
    static let baseURL = URL(string: "http://100.105.123.71:8788")!
    static let token   = "16c62042b0936f08efb808afab2de11dded3c2f8820aff659cd0db492e6494d6"
}
