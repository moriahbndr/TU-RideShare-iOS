//
//  ChatListView.swift
//  TURideApp
//
//  Created by Anatole Dupuis on 11/9/25.
//

import SwiftUI
import Combine

struct ChatListView: View {
    @EnvironmentObject var chatManager: ChatManager
    @EnvironmentObject var userManager: UserManager
    @State private var pollTask: Task<Void, Never>?
    
    var body: some View {
        Group {
            if let me = userManager.currentUser.user {
                content(for: me)
            } else {
                Text("Log in to view chats.")
                    .foregroundColor(.secondary)
            }
        }
        .refreshable { await loadThreads() }
        .onAppear { startPolling() }
        .onDisappear { stopPolling() }
    }
    
    @ViewBuilder
    private func content(for me: User) -> some View {
        if displayPeers(me: me).isEmpty {
            VStack(spacing: 12) {
                Text("No conversations yet")
                    .foregroundColor(.secondary)
                if chatManager.isLoading {
                    ProgressView()
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .center)
        } else {
            List(displayPeers(me: me)) { peer in
                NavigationLink {
                    LegacyConversationView(peer: peer)
                } label: {
                    HStack(spacing: 10) {
                        UserPresenceIndicator(isOnline: userManager.sessionStatuses[peer.id]?.loggedIn ?? false)
                        VStack(alignment: .leading) {
                            Text(peer.fullname)
                                .font(.headline)
                            if let thread = chatManager.threads.first(where: { Int($0.participants.last ?? "") == peer.id }) {
                                Text(thread.lastMsg)
                                    .font(.subheadline)
                                    .foregroundColor(.secondary)
                                    .lineLimit(1)
                            }
                        }
                    }
                }
                .task { await userManager.refreshSessionStatus(for: peer.id) }
            }
        }
    }
    
    private func displayPeers(me: User) -> [User] {
        let threadPeers: [User] = chatManager.threads.compactMap { thread in
            guard let peerId = thread.participants.compactMap({ Int($0) }).first(where: { $0 != me.id }) else { return nil }
            return userManager.users.first(where: { $0.id == peerId })
        }
        return threadPeers
    }
    
    private func loadThreads() async {
        let info = await MainActor.run { () -> (Int, [User])? in
            guard let me = userManager.currentUser.user else { return nil }
            let peers = userManager.users.filter { $0.id != me.id }
            return (me.id, peers)
        }
        guard let (meId, initialPeers) = info else { return }
        var peers = initialPeers
        if peers.isEmpty {
            if let fetched = try? await userManager.fetchUsers(verified: true, sharing: nil) {
                await MainActor.run { userManager.users = fetched }
                peers = fetched.filter { $0.id != meId }
            }
        }
        await chatManager.loadThreads(for: meId, peers: peers)
    }
    
    private func startPolling() {
        stopPolling()
        pollTask = Task {
            while !Task.isCancelled {
                await loadThreads()
                try? await Task.sleep(nanoseconds: 1_000_000_000)
            }
        }
    }
    
    private func stopPolling() {
        pollTask?.cancel()
        pollTask = nil
    }
}

#Preview {
    let chatManager = ChatManager()
    let userManager = UserManager()
    userManager.users = [
        User(id: 1, fName: "Ada", lName: "Lovelace", tuId: "0766253", password: nil, isSharing: false, verified: true, location: Coordinate(longitude: -76.6, latitude: 39.3), userType: .RIDER, profileImage: nil, persistedPassword: nil),
        User(id: 2, fName: "Alan", lName: "Turing", tuId: "0824491", password: nil, isSharing: true, verified: true, location: Coordinate(longitude: -76.62, latitude: 39.31), userType: .DRIVER, profileImage: nil, persistedPassword: nil)
    ]
    userManager.currentUser = .init(success: true, user: userManager.users.first)
    chatManager.threads = [
        ChatThread(id: 2, participants: ["1", "2"], lastMsg: "Hello from Alan", unreadCount: 0)
    ]
    return NavigationStack {
        ChatListView()
            .environmentObject(chatManager)
            .environmentObject(userManager)
    }
}
