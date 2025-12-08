//
//  ConversationView.swift
//  TURideApp
//
//  Created by Anatole Dupuis on 2/11/25.
//

import SwiftUI
import Combine

/// Conversation view with optimistic sending (pending/failed) and live polling every second.
struct LegacyConversationView: View {
    @EnvironmentObject var chatManager: ChatManager
    @EnvironmentObject var userManager: UserManager
    let peer: User
    @State private var messageText: String = ""
    @State private var keyboardHeight: CGFloat = 0
    @FocusState private var isFieldFocused: Bool
    @State private var localOutgoing: [LocalOutgoing] = []
    @State private var pollTask: Task<Void, Never>?
    @State private var presenceTask: Task<Void, Never>?
    
    var body: some View {
        VStack {
            if let me = userManager.currentUser.user {
                ScrollViewReader { proxy in
                    ScrollView {
                        LazyVStack(alignment: .leading, spacing: 8) {
                            ForEach(displayMessages(me: me)) { item in
                                LegacyChatBubble(
                                    text: item.text,
                                    isMe: item.isMe,
                                    status: item.status,
                                    showStatus: item.showStatus,
                                    onRetry: item.status == .failed ? { retry(localId: item.localId) } : nil,
                                    onDelete: item.status == .failed ? { delete(localId: item.localId) } : nil
                                )
                                .id(item.id)
                            }
                            Color.clear.frame(height: 1).id("bottom")
                        }
                        .padding(.horizontal)
                    }
                    .onAppear {
                        chatManager.activePeer = peer
                        localOutgoing.removeAll()
                        Task {
                            await chatManager.loadConversation(userId: me.id, peerId: peer.id)
                            withAnimation { proxy.scrollTo("bottom", anchor: .bottom) }
                        }
                        DispatchQueue.main.asyncAfter(deadline: .now() + 0.1) {
                            withAnimation { proxy.scrollTo("bottom", anchor: .bottom) }
                        }
                    }
                    .onChange(of: chatManager.messages.count) { _, _ in
                        withAnimation { proxy.scrollTo("bottom", anchor: .bottom) }
                    }
                    .gesture(
                        DragGesture().onChanged { _ in
                            if isFieldFocused {
                                isFieldFocused = false
                                UIApplication.shared.endEditing()
                            }
                        }
                    )
                }
            } else {
                Text("Log in to view chats.")
                    .foregroundColor(.secondary)
            }
        }
        .navigationTitle(peer.fullname)
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .navigationBarTrailing) {
                UserPresenceIndicator(isOnline: userManager.sessionStatuses[peer.id]?.loggedIn ?? false)
            }
        }
        .safeAreaInset(edge: .bottom) {
            inputBar
                .padding(.bottom, max(0, keyboardHeight - 8))
        }
        .onReceive(keyboardWillShow) { height in
            withAnimation(.easeInOut(duration: 0.2)) { keyboardHeight = height }
        }
        .onReceive(keyboardWillHide) { _ in
            withAnimation(.easeInOut(duration: 0.2)) { keyboardHeight = 0 }
        }
        .onAppear {
            startPolling()
        }
        .onDisappear {
            stopPolling()
            localOutgoing.removeAll()
        }
    }
    
    private var keyboardWillShow: AnyPublisher<CGFloat, Never> {
        NotificationCenter.default.publisher(for: UIResponder.keyboardWillShowNotification)
            .compactMap { note in
                (note.userInfo?[UIResponder.keyboardFrameEndUserInfoKey] as? CGRect)?.height
            }
            .eraseToAnyPublisher()
    }
    
    private var keyboardWillHide: AnyPublisher<Void, Never> {
        NotificationCenter.default.publisher(for: UIResponder.keyboardWillHideNotification)
            .map { _ in () }
            .eraseToAnyPublisher()
    }
    
    private var inputBar: some View {
        HStack(spacing: 10) {
            TextField("Message", text: $messageText, axis: .vertical)
                .focused($isFieldFocused)
                .textFieldStyle(.roundedBorder)
                .lineLimit(1...4)
                .onTapGesture { isFieldFocused = true }
                .submitLabel(.send)
                .onSubmit { sendMessage() }
            
            Button(action: { sendMessage() }) {
                Image(systemName: "arrow.up")
                    .foregroundColor(.white)
                    .padding(10)
                    .background(Circle().fill(Color.blue))
            }
            .disabled(messageText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
        }
        .padding(.horizontal)
        .padding(.vertical, 8)
    }
    
    private func sendMessage() {
        guard let me = userManager.currentUser.user else { return }
        let text = messageText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { return }
        Task {
            let pending = LocalOutgoing(id: UUID(), text: text, status: .sending, timestamp: Date())
            await MainActor.run {
                localOutgoing.append(pending)
                messageText = ""
            }
            Task.detached {
                try? await Task.sleep(nanoseconds: 5_000_000_000)
                await MainActor.run {
                    if let idx = localOutgoing.firstIndex(where: { $0.id == pending.id && $0.status == .sending }) {
                        localOutgoing[idx].status = .failed
                    }
                }
            }
            let msg = await chatManager.sendMessage(from: me.id, to: peer.id, body: text)
            if msg != nil {
                await chatManager.loadConversation(userId: me.id, peerId: peer.id)
                await reconcilePendingWithServer()
                await MainActor.run { localOutgoing.removeAll { $0.id == pending.id } }
            } else {
                await MainActor.run {
                    if let idx = localOutgoing.firstIndex(where: { $0.id == pending.id }) {
                        localOutgoing[idx].status = .failed
                    }
                }
            }
        }
    }
    
    private func displayMessages(me: User) -> [DisplayMessage] {
        let serverItems: [DisplayMessage] = chatManager.messages.compactMap { msg in
            guard let legacy = LegacyMessage(from: msg) else { return nil }
            return .init(
                id: "server-\(legacy.id)",
                text: legacy.message,
                isMe: legacy.senderId == me.id,
                status: legacy.senderId == me.id ? .sent : .none,
                showStatus: false,
                localId: nil,
                timestamp: legacy.timestamp
            )
        }
        let localItems: [DisplayMessage] = localOutgoing.map { local in
            .init(
                id: "local-\(local.id.uuidString)",
                text: local.text,
                isMe: true,
                status: local.status,
                showStatus: true,
                localId: local.id,
                timestamp: local.timestamp
            )
        }
        return (serverItems + localItems).sorted { lhs, rhs in
            if lhs.timestamp != rhs.timestamp {
                return lhs.timestamp < rhs.timestamp
            }
            return lhs.id < rhs.id
        }
    }
    
    private func retry(localId: UUID?) {
        guard let localId, let me = userManager.currentUser.user else { return }
        guard let pending = localOutgoing.first(where: { $0.id == localId }) else { return }
        Task {
            await MainActor.run {
                if let idx = localOutgoing.firstIndex(where: { $0.id == localId }) {
                    localOutgoing[idx].status = .sending
                }
            }
            let msg = await chatManager.sendMessage(from: me.id, to: peer.id, body: pending.text)
            if msg != nil {
                await chatManager.loadConversation(userId: me.id, peerId: peer.id)
                await MainActor.run { localOutgoing.removeAll { $0.id == localId } }
            } else {
                await MainActor.run {
                    if let idx = localOutgoing.firstIndex(where: { $0.id == localId }) {
                        localOutgoing[idx].status = .failed
                    }
                }
            }
        }
    }
    
    private func delete(localId: UUID?) {
        guard let localId else { return }
        localOutgoing.removeAll { $0.id == localId }
    }
    
    private func refreshConversation() async {
        guard let me = userManager.currentUser.user else { return }
        await chatManager.loadConversation(userId: me.id, peerId: peer.id)
        await reconcilePendingWithServer()
    }
    
    private func reconcilePendingWithServer() async {
        await MainActor.run {
            guard let meId = userManager.currentUser.user?.id else { return }
            let serverSent = chatManager.messages.filter { $0.senderId == meId }
            localOutgoing.removeAll { pending in
                serverSent.contains { $0.message == pending.text }
            }
        }
    }
    
    private func startPolling() {
        stopPolling()
        pollTask = Task {
            while !Task.isCancelled {
                await refreshConversation()
                try? await Task.sleep(nanoseconds: 1_000_000_000)
            }
        }
        presenceTask = Task {
            while !Task.isCancelled {
                await userManager.refreshSessionStatus(for: peer.id)
                try? await Task.sleep(nanoseconds: 1_000_000_000)
            }
        }
    }
    
    private func stopPolling() {
        pollTask?.cancel()
        pollTask = nil
        presenceTask?.cancel()
        presenceTask = nil
    }
}

private struct LocalOutgoing: Identifiable {
    let id: UUID
    let text: String
    var status: ChatStatus
    let timestamp: Date
}

private struct DisplayMessage: Identifiable {
    let id: String
    let text: String
    let isMe: Bool
    let status: ChatStatus
    let showStatus: Bool
    let localId: UUID?
    let timestamp: Date
}

#Preview {
    let chatManager = ChatManager()
    let userManager = UserManager()
    userManager.currentUser = .init(success: true, user: User(
        id: 1,
        fName: "Ada",
        lName: "Lovelace",
        tuId: "0766253",
        password: nil,
        isSharing: false,
        verified: true,
        location: Coordinate(longitude: -76.6, latitude: 39.3),
        userType: .RIDER,
        profileImage: nil,
        persistedPassword: nil
    ))
    let formatter = LegacyMessage.iso8601WithFractional
    chatManager.messages = [
        Message(id: 1, senderId: 1, receiverId: 2, message: "Hey there", timestamp: formatter.string(from: Date())),
        Message(id: 2, senderId: 2, receiverId: 1, message: "Hi!", timestamp: formatter.string(from: Date()))
    ]
    chatManager.activePeer = User(
        id: 2,
        fName: "Alan",
        lName: "Turing",
        tuId: "0824491",
        password: nil,
        isSharing: true,
        verified: true,
        location: Coordinate(longitude: -76.62, latitude: 39.31),
        userType: .DRIVER,
        profileImage: nil,
        persistedPassword: nil
    )
    return LegacyConversationView(peer: chatManager.activePeer!)
        .environmentObject(chatManager)
        .environmentObject(userManager)
}

private extension UIApplication {
    func endEditing() {
        sendAction(#selector(UIResponder.resignFirstResponder), to: nil, from: nil, for: nil)
    }
}
