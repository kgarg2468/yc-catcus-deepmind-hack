import SwiftUI

@main
struct WoolyApp: App {
    @State private var didReturnFromIsland: Date?

    var body: some Scene {
        WindowGroup {
            ContentView(didReturnFromIsland: $didReturnFromIsland)
                .onOpenURL { url in
                    guard url.scheme == WoolyDeepLink.scheme else { return }
                    didReturnFromIsland = Date()
                }
        }
    }
}
