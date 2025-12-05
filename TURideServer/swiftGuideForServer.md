# Swift Guide for TURServer

This guide collects ready-to-use Swift snippets for the local dev API at `http://localhost:3000` (matches the current app code).

## Core Helpers

```swift
import Foundation

let baseURL = URL(string: "http://localhost:3000")!
let session = URLSession.shared

func request(_ path: String, method: String = "GET", body: Data? = nil) -> URLRequest {
    var req = URLRequest(url: baseURL.appendingPathComponent(path))
    req.httpMethod = method
    if let body = body {
        req.httpBody = body
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
    }
    return req
}
```

## Users

```swift
struct Coordinate: Codable { var longitude: Double; var latitude: Double }
enum AccountType: String, Codable { case DRIVER, RIDER, BOTH }

struct User: Codable, Identifiable {
    let id: Int
    let tuId: String
    let fName: String
    let lName: String
    let password: String?
    var isSharing: Bool
    var verified: Bool
    var location: Coordinate
    var userType: AccountType
    var profileImage: String?
}

struct NewUserPayload: Codable {
    var id: Int?
    let tuId: String
    let fName: String
    let lName: String
    let password: String
    var isSharing: Bool
    var verified: Bool
    var profileImage: String?
    var location: Coordinate
}

struct LoginResponse: Decodable {
    let success: Bool
    var user: User?
}
```

### Fetch
```swift
func fetchUsers(verified: Bool? = nil, sharing: Bool? = nil) async throws -> [User] {
    var components = URLComponents(url: baseURL.appendingPathComponent("/users"), resolvingAgainstBaseURL: false)!
    var params: [URLQueryItem] = []
    if let verified = verified { params.append(.init(name: "verified", value: String(verified))) }
    if let sharing = sharing { params.append(.init(name: "isSharing", value: String(sharing))) }
    components.queryItems = params.isEmpty ? nil : params
    let (data, _) = try await session.data(from: components.url!)
    return try JSONDecoder().decode([User].self, from: data)
}
```

### Create (with optional validation request)
```swift
func nextUserId() async throws -> Int {
    let (data, _) = try await session.data(from: baseURL.appendingPathComponent("/users/next-id"))
    return try JSONDecoder().decode([String: Int].self, from: data)["nextId"]!
}

@MainActor
func createUser(_ payload: NewUserPayload, requestImage imageURL: String?) async throws -> User {
    var body = payload
    if body.id == nil { body.id = try await nextUserId() }
    let req = request("/users", method: "POST", body: try JSONEncoder().encode(body))
    let (data, _) = try await session.data(for: req)
    let user = try JSONDecoder().decode(User.self, from: data)
    if let imageURL = imageURL {
        try await submitValidationRequest(tuId: user.tuId, imageURL: imageURL)
    }
    return user
}
```

## Validation Requests

```swift
struct Validation: Codable {
    let tuId: String
    let status: String
    let imageUrl: String?
    let submittedAt: String
    let completedAt: String?
}

func submitValidationRequest(tuId: String, imageURL: String?) async throws {
    struct Payload: Codable { let tuId: String; let imageUrl: String? }
    let req = request("/requests", method: "POST", body: try JSONEncoder().encode(Payload(tuId: tuId, imageUrl: imageURL)))
    _ = try await session.data(for: req)
}

func fetchValidations(status: String? = nil, hasImage: Bool? = nil) async throws -> [Validation] {
    var components = URLComponents(url: baseURL.appendingPathComponent("/validations"), resolvingAgainstBaseURL: false)!
    var params: [URLQueryItem] = []
    if let status = status { params.append(.init(name: "status", value: status)) }
    if let hasImage = hasImage { params.append(.init(name: "hasImage", value: String(hasImage))) }
    components.queryItems = params.isEmpty ? nil : params
    let (data, _) = try await session.data(from: components.url!)
    return try JSONDecoder().decode([Validation].self, from: data)
}
```

### Bulk generator example
```swift
func generateMissingRequests(users: [User], validations: [Validation]) async {
    let pending = Dictionary(uniqueKeysWithValues: validations.map { ($0.tuId, $0) })
    await withTaskGroup(of: Void.self) { group in
        for user in users where !user.verified {
            let existing = pending[user.tuId]
            let needsRequest = existing == nil || existing?.imageUrl == nil
            if needsRequest {
                group.addTask { try? await submitValidationRequest(tuId: user.tuId, imageURL: nil) }
            }
        }
    }
}
```

Use these snippets inside your SwiftUI view models to keep the app aligned with the current server contract.

## Login

```swift
struct LoginPayload: Codable { let tuId: String; let password: String }

@MainActor
func attemptLogin(tuId: String, password: String) async throws -> LoginResponse {
    let req = request("/login", method: "POST", body: try JSONEncoder().encode(LoginPayload(tuId: tuId, password: password)))
    let (data, response) = try await session.data(for: req)
    guard let http = response as? HTTPURLResponse, (200..<300).contains(http.statusCode) else {
        throw URLError(.badServerResponse)
    }
    return try JSONDecoder().decode(LoginResponse.self, from: data)
}
```
