import SwiftUI
import WidgetKit

@main
struct WoolyWidgetBundle: WidgetBundle {
    var body: some Widget {
        if #available(iOS 16.2, *) {
            WoolyLiveActivity()
        }
    }
}
