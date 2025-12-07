import SwiftUI

struct UserPresenceIndicator: View {
    var isOnline: Bool
    
    var body: some View {
        Circle()
            .fill(isOnline ? Color.green : Color.gray)
            .frame(width: 12, height: 12)
    }
}

#Preview {
    HStack(spacing: 12) {
        UserPresenceIndicator(isOnline: true)
        UserPresenceIndicator(isOnline: false)
    }
}
