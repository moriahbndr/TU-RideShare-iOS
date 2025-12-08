import SwiftUI
import SocketIO
import Combine

struct ChatView: View {
    @EnvironmentObject var rideManager: RideManager
    @EnvironmentObject var userManager: UserManager
    
    /// Optional partner to pre-fill when navigating from MessagesView
    let initialPartner: User?
    let onMarkRead: ((Int, Int) -> Void)?
    
    init(initialPartner: User? = nil, onMarkRead: ((Int, Int) -> Void)? = nil) {
        self.initialPartner = initialPartner
        self.onMarkRead = onMarkRead
    }
    
    @State private var messages: [Message] = []
    @State private var text: String = ""
    @State private var currentUserId: Int?
    @State private var partner: User?
    @State private var socketManager: SocketManager?
    @State private var socket: SocketIOClient?
    @State private var messagePoller = Timer.publish(every: 3.0, on: .main, in: .common).autoconnect()
    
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
        .onDisappear {
            disconnectSocket()
        }
        .onReceive(messagePoller) { _ in
            guard let currentId = currentUserId, let partner else { return }
            loadMessages(currentId: currentId, otherId: partner.id)
        }
    }
    
    private func resolveParticipants() {
        currentUserId = userManager.currentUser.user?.id ?? userManager.user?.id
        guard let currentId = currentUserId else { return }
        ensureSocket(userId: currentId)
        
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
                    if let last = decoded.last {
                        self.onMarkRead?(otherId, last.id)
                    }
                    if let last = decoded.last {
                        self.onMarkRead?(otherId, last.id)
                    }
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
    
    private func ensureSocket(userId: Int) {
        guard socket == nil else { return }
        guard let url = URL(string: "http://localhost:3000") else { return }
        let manager = SocketManager(
            socketURL: url,
            config: [
                .log(false),
                .compress,
                .connectParams(["userId": userId]),
                .forceWebsockets(false)
            ]
        )
        let client = manager.defaultSocket
        
        client.on(clientEvent: .connect) { _, _ in
            // Connected
        }
        
        client.on("message:new") { data, _ in
            guard
                let first = data.first,
                let dict = first as? [String: Any],
                let raw = try? JSONSerialization.data(withJSONObject: dict),
                let incoming = try? JSONDecoder().decode(Message.self, from: raw),
                let me = self.currentUserId,
                let partnerId = self.partner?.id
            else { return }
            
            let participants = [incoming.senderId, incoming.receiverId]
            guard participants.contains(me) && participants.contains(partnerId) else { return }
            
            DispatchQueue.main.async {
                if !self.messages.contains(where: { $0.id == incoming.id }) {
                    self.messages.append(incoming)
                    self.onMarkRead?(partnerId, incoming.id)
                }
            }
        }
        
        client.connect()
        socketManager = manager
        socket = client
    }
    
    private func disconnectSocket() {
        socket?.off("message:new")
        socket?.disconnect()
        socketManager?.disconnect()
        socket = nil
        socketManager = nil
    }
}

#Preview {
    ChatView(initialPartner: nil)
        .environmentObject(RideManager())
        .environmentObject(UserManager())
}
