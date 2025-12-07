import SwiftUI

struct ChatView: View {
    @EnvironmentObject var rideManager: RideManager
    @EnvironmentObject var userManager: UserManager
    
    /// Optional partner to pre-fill when navigating from MessagesView
    let initialPartner: User?
    
    init(initialPartner: User? = nil) {
        self.initialPartner = initialPartner
    }
    
    @State private var messages: [Message] = []
    @State private var text: String = ""
    @State private var currentUserId: Int?
    @State private var partner: User?
    
    var body: some View {
        VStack {
            // ---- Message List ----
            ScrollView {
                VStack(alignment: .leading) {
                    ForEach(messages) { msg in
                        ChatBubble(message: msg, currentUserId: currentUserId ?? 0)
                    }
                }
                .padding(.horizontal)
                .padding(.top)
            }
            
            // ---- Message Input ----
            HStack {
                TextField("Message…", text: $text)
                    .textFieldStyle(RoundedBorderTextFieldStyle())
                
                Button("Send") {
                    sendMessage()
                }
                .disabled(currentUserId == nil || partner == nil)
            }
            .padding()
        }
        .navigationTitle(partner?.fullName ?? "Chat")
        .onAppear {
            resolveParticipants()
        }
        .onChange(of: rideManager.currentRide?.id, initial: false) { _,_ in
            resolveParticipants()
        }
    }
    
    private func resolveParticipants() {
        currentUserId = userManager.currentUser.user?.id ?? userManager.user?.id
        guard let currentId = currentUserId else { return }
        
        if let preset = initialPartner {
            partner = preset
            loadMessages(currentId: currentId, otherId: preset.id)
            return
        }
        
        guard let ride = rideManager.currentRide else { return }
        let otherId = ride.riderId == currentId ? ride.sharerId : ride.riderId
        guard let targetId = otherId else { return }
        
        if let found = userManager.users.first(where: { $0.id == targetId }) {
            partner = found
            loadMessages(currentId: currentId, otherId: targetId)
        } else {
            fetchUser(id: targetId) { user in
                guard let user else { return }
                self.partner = user
                self.loadMessages(currentId: currentId, otherId: targetId)
            }
        }
    }
    
    private func fetchUser(id: Int, completion: @escaping (User?) -> Void) {
        guard let url = URL(string: "http://localhost:3000/users/\(id)") else {
            completion(nil)
            return
        }
        
        URLSession.shared.dataTask(with: url) { data, _, _ in
            if let data = data,
               let user = try? JSONDecoder().decode(User.self, from: data) {
                DispatchQueue.main.async {
                    completion(user)
                }
            } else {
                DispatchQueue.main.async {
                    completion(nil)
                }
            }
        }.resume()
    }
    
    private func loadMessages(currentId: Int, otherId: Int) {
        guard let url = URL(string: "http://localhost:3000/messages?userA=\(currentId)&userB=\(otherId)") else { return }
        
        URLSession.shared.dataTask(with: url) { data, _, _ in
            if let data = data,
               let decoded = try? JSONDecoder().decode([Message].self, from: data) {
                DispatchQueue.main.async {
                    self.messages = decoded
                }
            }
        }.resume()
    }
    
    private func sendMessage() {
        guard let currentId = currentUserId,
              let partner = partner else { return }
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        guard let url = URL(string: "http://localhost:3000/messages") else { return }
        
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        let body: [String: Any] = [
            "senderId": currentId,
            "receiverId": partner.id,
            "message": trimmed
        ]
        request.httpBody = try? JSONSerialization.data(withJSONObject: body)
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        
        URLSession.shared.dataTask(with: request) { _, _, _ in
            DispatchQueue.main.async {
                self.text = ""
                self.loadMessages(currentId: currentId, otherId: partner.id)
            }
        }.resume()
    }
}

#Preview {
    ChatView(initialPartner: nil)
        .environmentObject(RideManager())
        .environmentObject(UserManager())
}
