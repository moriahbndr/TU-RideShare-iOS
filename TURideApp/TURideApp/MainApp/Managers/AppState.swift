import Foundation
import Combine

final class AppState: ObservableObject {
    @Published var selectedTab: Int = 0
}
