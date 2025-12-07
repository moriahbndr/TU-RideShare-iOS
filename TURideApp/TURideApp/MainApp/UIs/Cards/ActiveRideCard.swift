import SwiftUI

struct ActiveRideCard: View {
    let user: User
    var showUnreadDot: Bool = false
    
    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("Active Ride")
                .font(.caption.weight(.semibold))
                .padding(.horizontal, 10)
                .padding(.vertical, 4)
                .background(Color.yellow)
                .foregroundColor(.white)
                .clipShape(Capsule())
            
            HStack(spacing: 12) {
                Circle()
                    .fill(Color.yellow.opacity(0.2))
                    .frame(width: 50, height: 50)
                    .overlay(
                        Text(String(user.fName.prefix(1)))
                            .font(.headline)
                            .foregroundColor(.yellow)
                    )
                
                VStack(alignment: .leading, spacing: 2) {
                    Text(user.fullName)
                        .font(.headline)
                        .foregroundColor(.primary)
                    Text("Tap to view active ride messages")
                        .font(.subheadline)
                        .foregroundColor(.green)
                }
                
                Spacer()
                
                if showUnreadDot {
                    Circle()
                        .fill(Color.blue)
                        .frame(width: 10, height: 10)
                }
            }
        }
        .padding()
        .background(Color.yellow.opacity(0.12))
        .cornerRadius(14)
    }
}
