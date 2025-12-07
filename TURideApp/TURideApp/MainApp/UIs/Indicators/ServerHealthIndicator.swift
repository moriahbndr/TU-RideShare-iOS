import SwiftUI

struct ServerHealthIndicator: View {
    @EnvironmentObject var userManager: UserManager
    @State private var isHealthy: Bool?
    
    var body: some View {
        HStack(spacing: 8) {
            Circle()
                .fill(color)
                .frame(width: 10, height: 10)
            Text(label)
                .font(.caption)
                .foregroundColor(.secondary)
        }
        .onAppear {
            Task {
                let ok = await userManager.checkServerHealth()
                await MainActor.run { isHealthy = ok }
            }
        }
    }
    
    private var color: Color {
        switch isHealthy {
        case .some(true): return .green
        case .some(false): return .red
        case .none: return .gray
        }
    }
    
    private var label: String {
        switch isHealthy {
        case .some(true): return "Server: up"
        case .some(false): return "Server: down"
        case .none: return "Checking…"
        }
    }
}
