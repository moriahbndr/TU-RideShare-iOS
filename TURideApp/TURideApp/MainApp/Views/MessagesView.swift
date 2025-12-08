import SwiftUI
import Combine

struct MessagesView: View {
    @EnvironmentObject var userManager: UserManager
    @EnvironmentObject var rideManager: RideManager
    
    @State private var currentUserId: Int?
    @State private var activeRide: Ride?
    @State private var chatPartner: User?
    @State private var conversations: [User] = []
    @State private var allUsers: [User] = []
    @State private var unreadPartnerIds: Set<Int> = []
    @State private var unreadPoller = Timer.publish(every: 4.0, on: .main, in: .common).autoconnect()
    
    @State private var searchText: String = ""
    
    var body: some View {
        NavigationView {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    
                    TextField("Search users…", text: $searchText)
                        .padding(10)
                        .background(Color(.systemGray6))
                        .cornerRadius(12)
                        .textInputAutocapitalization(.none)
                    
                    if !trimmedSearchText.isEmpty {
                        VStack(spacing: 0) {
                            ForEach(filteredUsers) { user in
                                Button {
                                    addConversation(user)
                                    searchText = ""
                                } label: {
                                    MessageCard(user: user, subtitle: "Add to messages")
                                        .padding(.vertical, 6)
                                }
                                .buttonStyle(.plain)
                            }
                        }
                        .padding(.vertical, 4)
                    }
                    
                    Group {
                        if let _ = activeRide, let partner = chatPartner {
                            NavigationLink(
                                destination: ChatView(initialPartner: partner, onMarkRead: markConversationRead)
                                    .environmentObject(userManager)
                                    .environmentObject(rideManager)
                            ) {
                                ActiveRideCard(
                                    user: partner,
                                    showUnreadDot: unreadPartnerIds.contains(partner.id)
                                )
                            }
                            .buttonStyle(.plain)
                        } else if activeRide != nil {
                            ProgressView("Loading active ride…")
                        } else {
                            Text("No active ride to message.")
                                .foregroundColor(.gray)
                        }
                    }
                    
                    Divider()
                        .padding(.vertical, 4)
                    
                    if conversationsExcludingActive.isEmpty {
                        HStack {
                            Spacer()
                            Text("No chats")
                                .foregroundColor(.gray)
                            Spacer()
                        }
                    } else {
                        ForEach(conversationsExcludingActive) { user in
                            HStack(spacing: 8) {
                                NavigationLink(
                                    destination: ChatView(initialPartner: user, onMarkRead: markConversationRead)
                                        .environmentObject(userManager)
                                        .environmentObject(rideManager)
                                ) {
                                    MessageCard(user: user, showUnreadDot: unreadPartnerIds.contains(user.id))
                                        .frame(maxWidth: .infinity, alignment: .leading)
                                }
                                .buttonStyle(.plain)
                                
                                Button {
                                    removeConversation(user)
                                } label: {
                                    Image(systemName: "trash")
                                        .foregroundColor(.red)
                                        .padding(.trailing, 4)
                                }
                                .buttonStyle(.borderless)
                            }
                            .padding(.vertical, 4)
                        }
                    }
                }
                .padding()
            }
            .navigationTitle("Messages")
            .onAppear {
                activeRide = nil
                chatPartner = nil
                resolveCurrentUserAndRefresh()
            }
            .onChange(of: userManager.currentUser.user?.id, initial: false) { _,_ in
                resolveCurrentUserAndRefresh()
            }
            .onReceive(unreadPoller) { _ in
                refreshUnreadForConversations()
            }
        }
    }
    
    private var trimmedSearchText: String {
        searchText.trimmingCharacters(in: .whitespacesAndNewlines)
    }
    
    private var filteredUsers: [User] {
        guard !trimmedSearchText.isEmpty else { return [] }
        guard let currentUserId else { return [] }
        
        return allUsers.filter { user in
            user.id != currentUserId &&
            user.fullName.lowercased().contains(trimmedSearchText.lowercased())
        }
    }
    
    private var conversationsExcludingActive: [User] {
        conversations.filter { $0.id != chatPartner?.id }
    }
    
    private func resolveCurrentUserAndRefresh() {
        currentUserId = userManager.currentUser.user?.id ?? userManager.user?.id
        guard currentUserId != nil else { return }
        loadActiveRide()
        fetchAllUsers()
        refreshUnreadForConversations()
    }
    
    private func addConversation(_ user: User) {
        guard let currentUserId else { return }
        guard user.id != currentUserId else { return }
        guard user.id != chatPartner?.id else { return }
        if !conversations.contains(where: { $0.id == user.id }) {
            conversations.insert(user, at: 0)
            refreshUnread(for: user)
        }
    }
    
    private func removeConversation(_ user: User) {
        guard user.id != chatPartner?.id else { return }
        conversations.removeAll { $0.id == user.id }
        unreadPartnerIds.remove(user.id)
    }
    
    private func fetchAllUsers() {
        guard let url = URL(string: "http://localhost:3000/users") else { return }
        
        URLSession.shared.dataTask(with: url) { data, _, _ in
            if let data = data,
               let users = try? JSONDecoder().decode([User].self, from: data) {
                DispatchQueue.main.async {
                    self.allUsers = users
                }
            }
        }.resume()
    }

    private func lastReadKey(partnerId: Int) -> String {
        guard let currentUserId else { return "lastRead_0_\(partnerId)" }
        return "lastRead_\(currentUserId)_\(partnerId)"
    }
    
    private func lastReadId(for partnerId: Int) -> Int {
        let key = lastReadKey(partnerId: partnerId)
        return UserDefaults.standard.integer(forKey: key)
    }
    
    private func markConversationRead(partnerId: Int, lastMessageId: Int) {
        let key = lastReadKey(partnerId: partnerId)
        UserDefaults.standard.set(lastMessageId, forKey: key)
        unreadPartnerIds.remove(partnerId)
    }
    
    private func refreshUnreadForConversations() {
        if let partner = chatPartner {
            refreshUnread(for: partner)
        }
        conversationsExcludingActive.forEach { partner in
            refreshUnread(for: partner)
        }
    }
    
    private func refreshUnread(for user: User) {
        guard let currentUserId,
              let url = URL(string: "http://localhost:3000/messages?userA=\(currentUserId)&userB=\(user.id)") else { return }
        
        URLSession.shared.dataTask(with: url) { data, _, _ in
            guard let data = data,
                  let decoded = try? JSONDecoder().decode([Message].self, from: data),
                  let latest = decoded.last else {
                DispatchQueue.main.async {
                    self.unreadPartnerIds.remove(user.id)
                }
                return
            }
            let lastRead = lastReadId(for: user.id)
            let hasUnread = latest.id > lastRead && latest.senderId != currentUserId
            DispatchQueue.main.async {
                if hasUnread {
                    self.unreadPartnerIds.insert(user.id)
                } else {
                    self.unreadPartnerIds.remove(user.id)
                }
            }
        }.resume()
    }
    
    private func loadActiveRide() {
        guard let currentUserId,
              let url = URL(string: "http://localhost:3000/rides?userId=\(currentUserId)") else { return }
        
        URLSession.shared.dataTask(with: url) { data, _, _ in
            if let data = data,
               let rides = try? JSONDecoder().decode([Ride].self, from: data) {
                
                // Consider a ride "active for chat" if not searching/complete/canceled
                let chatEligible = rides.first { ride in
                    let status = ride.status.lowercased()
                    return status != "searching" &&
                    status != "complete" &&
                    status != "completed" &&
                    status != "canceled" &&
                    status != "cancelled"
                }
                
                if let active = chatEligible {
                    DispatchQueue.main.async {
                        self.activeRide = active
                        self.determinePartner(ride: active)
                    }
                } else {
                    DispatchQueue.main.async {
                        self.activeRide = nil
                        self.chatPartner = nil
                    }
                }
            } else {
                DispatchQueue.main.async {
                    self.activeRide = nil
                    self.chatPartner = nil
                }
            }
        }.resume()
    }
    
    private func determinePartner(ride: Ride) {
        guard let currentUserId else { return }
        let otherUserId = (ride.riderId == currentUserId) ? ride.sharerId : ride.riderId
        
        guard let targetId = otherUserId else {
            chatPartner = nil
            return
        }
        
        guard let userURL = URL(string: "http://localhost:3000/users/\(targetId)") else { return }
        
        URLSession.shared.dataTask(with: userURL) { data, _, _ in
            guard let data = data else { return }
            DispatchQueue.main.async {
                if let partner = try? JSONDecoder().decode(User.self, from: data) {
                    self.chatPartner = partner
                    self.refreshUnread(for: partner)
                }
            }
        }.resume()
    }
}

#Preview {
    MessagesView()
        .environmentObject(UserManager())
        .environmentObject(RideManager())
}
