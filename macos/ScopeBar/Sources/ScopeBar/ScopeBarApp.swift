import SwiftUI

@main
struct ScopeBarApp: App {
    @StateObject private var model = AppModel()

    var body: some Scene {
        MenuBarExtra {
            PopoverView(model: model)
        } label: {
            KnightIconView(presentation: model.knight)
                .onAppear {
                    // Label appears at launch — start data loop even before popover opens.
                    model.start()
                }
        }
        .menuBarExtraStyle(.window)
    }
}
