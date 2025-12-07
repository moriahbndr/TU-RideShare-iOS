import Foundation
import Combine

final class AppState: ObservableObject {
    @Published var selectedTab: Int = 0
    @Published var shareMode: Bool = false
    @Published var driverSearchTrigger: UUID?

    func requestDriverSearch() {
        driverSearchTrigger = UUID()
    }
}
