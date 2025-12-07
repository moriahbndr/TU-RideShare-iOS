import Foundation
import Combine

final class ChatManager: ObservableObject {
    @Published var messages: [Message] = []
    @Published var activePeer: User?
    @Published var threads: [ChatThread] = []
    @Published var isLoading = false
    @Published var error: String?
    
    private let address = "http://localhost:3000"
    private static let iso8601WithFractional: ISO8601DateFormatter = {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return f
    }()
    
    private let decoder: JSONDecoder = {
        let d = JSONDecoder()
        d.dateDecodingStrategy = .custom { decoder in
            let container = try decoder.singleValueContainer()
            let value = try container.decode(String.self)
            if let date = ChatManager.iso8601WithFractional.date(from: value) {
                return date
            }
            if let fallback = ISO8601DateFormatter().date(from: value) {
                return fallback
            }
            throw DecodingError.dataCorruptedError(in: container, debugDescription: "Invalid ISO8601 date: \(value)")
        }
        return d
    }()
    private let encoder: JSONEncoder = {
        let e = JSONEncoder()
        e.dateEncodingStrategy = .custom { date, encoder in
            var container = encoder.singleValueContainer()
            try container.encode(ChatManager.iso8601WithFractional.string(from: date))
        }
        return e
    }()
    
    func loadConversation(userId: Int, peerId: Int) async {
        isLoading = true
        error = nil
        do {
            let msgs = try await fetchMessages(userA: userId, userB: peerId)
            await MainActor.run {
                self.messages = msgs
                self.isLoading = false
            }
        } catch {
            await MainActor.run {
                self.error = error.localizedDescription
                self.isLoading = false
            }
        }
    }
    
    func loadThreads(for userId: Int, peers: [User]) async {
        isLoading = true
        error = nil
        do {
            let conversations = try await withThrowingTaskGroup(of: (User, [Message]).self) { group in
                for peer in peers {
                    group.addTask {
                        let msgs = try await self.fetchMessages(userA: userId, userB: peer.id)
                        return (peer, msgs)
                    }
                }
                var result: [(User, [Message])] = []
                for try await item in group { result.append(item) }
                return result
            }
            let mapped: [ChatThread] = conversations.compactMap { (peer, msgs) in
                guard let last = msgs.last else { return nil }
                return ChatThread(
                    id: peer.id,
                    participants: [String(userId), String(peer.id)],
                    lastMsg: last.message,
                    unreadCount: 0
                )
            }
            await MainActor.run {
                self.threads = mapped.sorted { $0.lastMsg < $1.lastMsg }
                self.isLoading = false
            }
        } catch {
            await MainActor.run {
                self.error = error.localizedDescription
                self.isLoading = false
            }
        }
    }
    
    @discardableResult
    func sendMessage(from sender: Int, to receiver: Int, body: String) async -> Message? {
        guard !body.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return nil }
        do {
            let msg = try await postMessage(senderId: sender, receiverId: receiver, content: body)
            await MainActor.run {
                messages.append(msg)
                error = nil
            }
            return msg
        } catch {
            await MainActor.run {
                self.error = error.localizedDescription
            }
            return nil
        }
    }
    
    private func fetchMessages(userA: Int, userB: Int) async throws -> [Message] {
        guard var components = URLComponents(string: "\(address)/messages") else { throw URLError(.badURL) }
        components.queryItems = [
            .init(name: "userA", value: "\(userA)"),
            .init(name: "userB", value: "\(userB)")
        ]
        guard let url = components.url else { throw URLError(.badURL) }
        let (data, response) = try await URLSession.shared.data(for: URLRequest(url: url))
        if let http = response as? HTTPURLResponse, !(200..<300).contains(http.statusCode) {
            let message = String(data: data, encoding: .utf8) ?? "Unknown error"
            throw URLError(.badServerResponse, userInfo: [NSLocalizedDescriptionKey: "Fetch messages failed: \(http.statusCode) \(message)"])
        }
        return try decoder.decode([Message].self, from: data)
    }
    
    private func postMessage(senderId: Int, receiverId: Int, content: String) async throws -> Message {
        guard let url = URL(string: "\(address)/messages") else { throw URLError(.badURL) }
        struct Payload: Codable { let senderId: Int; let receiverId: Int; let message: String }
        let body = try encoder.encode(Payload(senderId: senderId, receiverId: receiverId, message: content))
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = body
        let (data, response) = try await URLSession.shared.data(for: request)
        if let http = response as? HTTPURLResponse, !(200..<300).contains(http.statusCode) {
            let message = String(data: data, encoding: .utf8) ?? "Unknown error"
            throw URLError(.badServerResponse, userInfo: [NSLocalizedDescriptionKey: "Send message failed: \(http.statusCode) \(message)"])
        }
        return try decoder.decode(Message.self, from: data)
    }
}
