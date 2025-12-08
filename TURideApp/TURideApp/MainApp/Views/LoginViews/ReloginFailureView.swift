import SwiftUI
import Combine

struct ReloginFailureView: View {
    @EnvironmentObject var userManager: UserManager
    let savedUser: User
    let errorMessage: String?
    let onRetry: () async -> Void
    let onLogout: () -> Void
    @State private var isRetrying = false
    @State private var timer = Timer.publish(every: 1, on: .main, in: .common).autoconnect()
    
    var body: some View {
        VStack(spacing: 20) {
            ServerHealthIndicator().environmentObject(userManager)
            Spacer()
            Image("TowsonLogoandName").resizable().scaledToFit()
            HStack{
                Spacer()
                Text("Attempting to login")
                    .multilineTextAlignment(.leading)
                    .font(.largeTitle)
            }
            
            
            HStack{
                Spacer()
                Text("\(savedUser.fullname)")
                    .multilineTextAlignment(.trailing)
                    .font(.largeTitle).bold()
            }
            HStack{
                Spacer()
                Text("\(savedUser.tuId)")
                    .multilineTextAlignment(.trailing)
                    .font(.largeTitle).bold()
            }
            if isRetrying {
                ProgressView("Retrying login…")
            }
            if let errorMessage {
                Text(errorMessage)
                    .foregroundColor(.red)
                    .font(.subheadline)
                    .multilineTextAlignment(.center)
            }
            
            
            Spacer()
            
            Button("Log out") {
                onLogout()
            }
            .buttonStyle(.bordered).foregroundStyle(Color.red)
            
        }
        .padding()
        .onReceive(timer) { _ in
            Task { await triggerRetry() }
        }
    }
    
    @MainActor
    private func triggerRetry() async {
        guard !isRetrying else { return }
        isRetrying = true
        await onRetry()
        // Keep spinner visible briefly even on fast failures so the user sees activity.
        try? await Task.sleep(nanoseconds: 300_000_000)
        isRetrying = false
    }
}

#Preview {
    let manager = UserManager()
    manager.currentUser = .init(success: false, user: nil)
    return ReloginFailureView(
        savedUser: User(
            id: 1,
            fName: "Ada",
            lName: "Lovelace",
            tuId: "0766253",
            password: "password",
            isSharing: false,
            verified: true,
            location: Coordinate(longitude: -76.6, latitude: 39.3),
            userType: .RIDER,
            profileImage: nil,
            persistedPassword: "password"
        ),
        errorMessage: "Server unreachable",
        onRetry: {},
        onLogout: {}
    )
    .environmentObject(manager)
}
