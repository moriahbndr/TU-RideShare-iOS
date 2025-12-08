//
//  UserManager.swift
//  TURideApp
//
//  Created by Anatole Dupuis on 11/9/25.
//

import SwiftUI
import Combine
import CoreLocation

class UserManager: ObservableObject {

    @Published var user: User?
    @Published var users: [User] = []
    @Published var isSharing = false
    @Published var isLookingForRides = false
    @Published var isLookingForRiders = false
    @Published var isLoading = false
    @Published var error: String?
    @Published var currentUser: LoginResponse = .init(success: false, user: nil)
    @Published var serverOnline: Bool = true
    @Published var sessionStatuses: [Int: SessionStatus] = [:]

    private let address = "http://localhost:3000"
    //turideserver.duckdns.org

    let savedUserKey = "savedUser"
    private var heartbeatTask: Task<Void, Never>?
    
    func pullUsers() {
     guard var components = URLComponents(string: "\(address)/users") else {
         error = "Invalid base address"
         return
     }
     components.queryItems = [URLQueryItem(name: "verified", value: "true")]
     guard let url = components.url else {
         error = "Invalid URL"
         return
     }

     isLoading = true
     let request = URLRequest(url: url)

     URLSession.shared.dataTask(with: request) { data, response, sessionError in
         func finish(_ message: String?) {
             DispatchQueue.main.async {
                 self.error = message
                 self.isLoading = false
             }
         }

         if let sessionError = sessionError {
             finish(sessionError.localizedDescription)
             return
         }

         guard
             let http = response as? HTTPURLResponse,
             200..<300 ~= http.statusCode,
             let data = data
         else {
             let code = (response as? HTTPURLResponse)?.statusCode ?? -1
             finish("Server returned \(code)")
             return
         }

         do {
             let decoded = try JSONDecoder().decode([User].self, from: data)
             DispatchQueue.main.async {
                 self.users = decoded
                 self.isLoading = false
             }
         } catch {
             finish("Decoding error: \(error.localizedDescription)")
         }
     }.resume()
    }
    
    // Guide-shaped fetchUsers that works with our current setup
    func fetchUsers(verified: Bool? = nil, sharing: Bool? = nil) async throws -> [User] {
        guard var components = URLComponents(string: "\(address)/users") else {
            throw URLError(.badURL)
        }
        var items: [URLQueryItem] = []
        if let verified = verified { items.append(.init(name: "verified", value: String(verified))) }
        if let sharing = sharing { items.append(.init(name: "isSharing", value: String(sharing))) }
        components.queryItems = items.isEmpty ? nil : items
        guard let url = components.url else { throw URLError(.badURL) }
        let req = URLRequest(url: url)
        let (data, response) = try await URLSession.shared.data(for: req)
        if let http = response as? HTTPURLResponse, !(200..<300).contains(http.statusCode) {
            let msg = String(data: data, encoding: .utf8) ?? "Unknown error"
            throw URLError(.badServerResponse, userInfo: [NSLocalizedDescriptionKey: "Fetch users failed: \(msg)"])
        }
        return try JSONDecoder().decode([User].self, from: data)
    }

    func user(withId id: Int) -> User? {
        users.first(where: { $0.id == id })
    }

    func upsertUser(_ user: User) {
        if let idx = users.firstIndex(where: { $0.id == user.id }) {
            users[idx] = user
        } else {
            users.append(user)
        }
    }

    func fetchUser(id: Int) async throws -> User {
        guard let url = URL(string: "\(address)/users/\(id)") else { throw URLError(.badURL) }
        let request = URLRequest(url: url)
        let (data, response) = try await URLSession.shared.data(for: request)
        if let http = response as? HTTPURLResponse, !(200..<300).contains(http.statusCode) {
            let message = String(data: data, encoding: .utf8) ?? "Unknown error"
            throw URLError(.badServerResponse, userInfo: [NSLocalizedDescriptionKey: "Fetch user failed: \(http.statusCode) \(message)"])
        }
        return try JSONDecoder().decode(User.self, from: data)
    }

    func fetchNextUserId() async throws -> Int {
        guard let url = URL(string: "\(address)/users/next-id") else {
            throw URLError(.badURL)
        }
        let request = URLRequest(url: url)
        let (data, response) = try await URLSession.shared.data(for: request)
        guard let http = response as? HTTPURLResponse, 200..<300 ~= http.statusCode else {
            let code = (response as? HTTPURLResponse)?.statusCode ?? -1
            throw URLError(.badServerResponse, userInfo: [NSLocalizedDescriptionKey: "Server returned \(code)"])
        }
        let payload = try JSONDecoder().decode([String: Int].self, from: data)
        guard let nextId = payload["nextId"] else {
            throw URLError(.cannotParseResponse)
        }
        return nextId
    }
    
    func updateLocation(id: Int, coordinate: Coordinate) async throws {
        guard let url = URL(string: "\(address)/users/\(id)/location") else { throw URLError(.badURL) }
        struct Payload: Codable { let latitude: Double; let longitude: Double }
        let body = try JSONEncoder().encode(Payload(latitude: coordinate.latitude, longitude: coordinate.longitude))
        var req = URLRequest(url: url)
        req.httpMethod = "PATCH"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = body
        let (data, response) = try await URLSession.shared.data(for: req)
        if let http = response as? HTTPURLResponse, !(200..<300).contains(http.statusCode) {
            let message = String(data: data, encoding: .utf8) ?? "Unknown error"
            throw URLError(.badServerResponse, userInfo: [NSLocalizedDescriptionKey: "Location update failed: \(http.statusCode) \(message)"])
        }
    }

    @MainActor
    func checkServerHealth() async -> Bool {
        guard let url = URL(string: "\(address)/health") else { return false }
        let request = URLRequest(url: url)
        do {
            let (data, response) = try await URLSession.shared.data(for: request)
            guard let http = response as? HTTPURLResponse, 200..<300 ~= http.statusCode else {
                return false
            }
            // Optionally inspect payload if needed
            _ = data
            return true
        } catch {
            return false
        }
    }
    
    // Model used by validation endpoints (from guide)
    struct Validation: Codable {
        let tuId: String
        let status: String
        let imageUrl: String?
        let submittedAt: String
        let completedAt: String?
    }
    
    struct SessionStatus: Codable {
        let userId: Int
        let loggedIn: Bool
        let timestamp: String?
    }
    
    // Optional validation request to mirror the guide API
    func submitValidationRequest(tuId: String, imageURL: String?) async throws {
        struct Payload: Codable { let tuId: String; let imageUrl: String? }
        let body = try JSONEncoder().encode(Payload(tuId: tuId, imageUrl: imageURL))
        guard let url = URL(string: "\(address)/requests") else { throw URLError(.badURL) }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = body
        let (data, response) = try await URLSession.shared.data(for: req)
        if let http = response as? HTTPURLResponse, !(200..<300).contains(http.statusCode) {
            let msg = String(data: data, encoding: .utf8) ?? "Unknown error"
            throw URLError(.badServerResponse, userInfo: [NSLocalizedDescriptionKey: "Submit validation failed: \(msg)"])
        }
    }
    
    // Fetch validations with optional filters (guide-style)
    func fetchValidations(status: String? = nil, hasImage: Bool? = nil) async throws -> [Validation] {
        guard var components = URLComponents(string: "\(address)/validations") else {
            throw URLError(.badURL)
        }
        var params: [URLQueryItem] = []
        if let status = status { params.append(.init(name: "status", value: status)) }
        if let hasImage = hasImage { params.append(.init(name: "hasImage", value: String(hasImage))) }
        components.queryItems = params.isEmpty ? nil : params
        guard let url = components.url else { throw URLError(.badURL) }
        let req = URLRequest(url: url)
        let (data, response) = try await URLSession.shared.data(for: req)
        if let http = response as? HTTPURLResponse, !(200..<300).contains(http.statusCode) {
            let msg = String(data: data, encoding: .utf8) ?? "Unknown error"
            throw URLError(.badServerResponse, userInfo: [NSLocalizedDescriptionKey: "Fetch validations failed: \(msg)"])
        }
        return try JSONDecoder().decode([Validation].self, from: data)
    }
    
    // MARK: - Session heartbeat
    
    func sendHeartbeat(loggedIn: Bool, userId: Int) async {
        guard let url = URL(string: "\(address)/sessions/heartbeat") else { return }
        struct Payload: Codable { let userId: Int; let loggedIn: Bool }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = try? JSONEncoder().encode(Payload(userId: userId, loggedIn: loggedIn))
        _ = try? await URLSession.shared.data(for: req)
    }
    
    func startHeartbeat(for userId: Int) {
        // Avoid spawning duplicate heartbeat loops
        if heartbeatTask != nil { return }
        heartbeatTask = Task.detached { [weak self] in
            guard let self else { return }
            while !Task.isCancelled {
                await self.sendHeartbeat(loggedIn: true, userId: userId)
                try? await Task.sleep(nanoseconds: 3_000_000_000) // every 3 seconds
            }
        }
    }
    
    func stopHeartbeat(sendLogout: Bool) {
        heartbeatTask?.cancel()
        heartbeatTask = nil
        if sendLogout, let id = currentUser.user?.id {
            Task { await sendHeartbeat(loggedIn: false, userId: id) }
        }
    }
    
    func refreshSessionStatus(for userId: Int) async {
        guard var components = URLComponents(string: "\(address)/sessions/status") else { return }
        components.queryItems = [.init(name: "userId", value: "\(userId)")]
        guard let url = components.url else { return }
        var req = URLRequest(url: url)
        req.setValue("application/json", forHTTPHeaderField: "Accept")
        do {
            let (data, response) = try await URLSession.shared.data(for: req)
            guard let http = response as? HTTPURLResponse, (200..<300).contains(http.statusCode) else { return }
            let decoder = JSONDecoder()
            let statuses = try decoder.decode([SessionStatus].self, from: data)
            let status = statuses.first
            await MainActor.run { sessionStatuses[userId] = status }
        } catch {
            // ignore failures; retry on next call
        }
    }
    
    // Bulk utility to generate missing validation requests for unverified users
    func generateMissingRequests(users: [User], validations: [Validation]) async {
        let pending = Dictionary(uniqueKeysWithValues: validations.map { ($0.tuId, $0) })
        await withTaskGroup(of: Void.self) { group in
            for user in users where !user.verified {
                let existing = pending[user.tuId]
                let needsRequest = existing == nil || existing?.imageUrl == nil
                if needsRequest {
                    group.addTask { [weak self] in
                        guard let self = self else { return }
                        try? await self.submitValidationRequest(tuId: user.tuId, imageURL: nil)
                    }
                }
            }
        }
    }
    
    func toggleIsSharing(_id : Int){
        
    }

    @MainActor
    func attemptLogin(tuId: String, password: String) async -> Bool {
        error = nil
        isLoading = true
        defer { isLoading = false }

        struct LoginPayload: Codable { let tuId: String; let password: String }

        guard let url = URL(string: "\(address)/login") else {
            error = "Invalid login URL"
            currentUser = LoginResponse(success: false, user: nil)
            return false
        }

        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try? JSONEncoder().encode(LoginPayload(tuId: tuId, password: password))

        do {
            let (data, response) = try await URLSession.shared.data(for: request)
            guard let http = response as? HTTPURLResponse, 200..<300 ~= http.statusCode else {
                let code = (response as? HTTPURLResponse)?.statusCode ?? -1
                error = "Login failed: \(code)"
                currentUser = LoginResponse(success: false, user: nil)
                return false
            }

            let login = try JSONDecoder().decode(LoginResponse.self, from: data)
            var enriched = login
            if let u = login.user {
                var mutableUser = u
                mutableUser.persistedPassword = password
                enriched.user = mutableUser
                saveUser(mutableUser) // persist with password for relogin
                startHeartbeat(for: mutableUser.id)
            }
            currentUser = enriched

            if login.success {
                error = nil
                return true
            } else {
                error = "Invalid credentials"
                return false
            }
        } catch {
            self.error = "Network/decoding error: \(error.localizedDescription)"
            currentUser = LoginResponse(success: false, user: nil)
            return false
        }
    }

    // MARK: - Persistence helpers (unchanged)

    func saveUser(_ user: User) {
     do {
         let data = try JSONEncoder().encode(user)
         UserDefaults.standard.set(data, forKey: savedUserKey)
     } catch {
         print("Failed to encode user: \(error)")
     }
    }

    func loadUser() -> User? {
     guard let data = UserDefaults.standard.data(forKey: savedUserKey) else {
         return nil
     }
     return try? JSONDecoder().decode(User.self, from: data)
    }

    func clearSavedUser() {
     UserDefaults.standard.removeObject(forKey: savedUserKey)
    }

    // MARK: - Session management

    /// Load a previously saved user from UserDefaults and set currentUser
    func restoreSessionIfAvailable() {
        if let saved = loadUser() {
            currentUser = LoginResponse(success: true, user: saved)
        }
    }
    
    /// Attempt to re-login with saved user credentials. Returns true on success.
    @MainActor
    func reloginWithSavedUser() async -> Bool {
        guard var saved = loadUser() else {
            currentUser = .init(success: false, user: nil)
            return false
        }
        // Prefer persistedPassword for relogin (we keep what was last used)
        let password = saved.persistedPassword ?? saved.password
        guard let pw = password else {
            currentUser = .init(success: false, user: saved)
            return false
        }
        // mark as not logged in until verified
        currentUser = .init(success: false, user: saved)
        let ok = await attemptLogin(tuId: saved.tuId, password: pw)
        if !ok {
            // Keep saved user for potential retry, but mark currentUser failure.
            currentUser = .init(success: false, user: saved)
        } else {
            // ensure we persist the working password for future retries
            saved.persistedPassword = pw
            saveUser(saved)
            startHeartbeat(for: saved.id)
        }
        return ok
    }

    /// Clear persisted user and reset relevant state
    @MainActor
    func logout() {
        clearSavedUser()
        currentUser = LoginResponse(success: false, user: nil)
        user = nil
        isSharing = false
        isLookingForRides = false
        stopHeartbeat(sendLogout: true)
    }

    @MainActor
    func createUser(_ payload: NewUserPayload, requestImage imageURL: String?) async throws -> User {
        var body = payload
        if body.id == nil {
            body.id = try await fetchNextUserId()
        }
        guard let url = URL(string: "\(address)/users") else { throw URLError(.badURL) }
        let req = URLRequest(url: url)
        var request = req
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try JSONEncoder().encode(body)
        let (data, response) = try await URLSession.shared.data(for: request)
        if let http = response as? HTTPURLResponse, !(200..<300).contains(http.statusCode) {
            let msg = String(data: data, encoding: .utf8) ?? "Unknown error"
            throw URLError(.badServerResponse, userInfo: [NSLocalizedDescriptionKey: "Create user failed: \(msg)"])
        }
        let user = try JSONDecoder().decode(User.self, from: data)
        if let imageURL = imageURL {
            try await submitValidationRequest(tuId: user.tuId, imageURL: imageURL)
        }
        if let idx = users.firstIndex(where: { $0.id == user.id }) {
            users[idx] = user
        } else {
            users.append(user)
        }
        return user
    }
}
