//
//  RideManager.swift
//  TURideApp
//
//  Created by Anatole Dupuis on 2/10/24.
//

import Foundation
import CoreLocation
import Combine

struct RideSummary: Identifiable, Codable {
    let id: Int
    let riderId: Int
    let sharerId: Int?
    let pickup: Coordinate
    let destination: Coordinate
    let price: Double
    let status: RideStatus
    let createdAt: Date
    let updatedAt: Date
}

enum RideStatus: String, Codable {
    case searching, offered, accepted, sharing, enroute, arrived, complete, canceled
}

struct RideMetrics {
    let ridesNearby: Int
    let averageWaitSeconds: TimeInterval?
    let averagePrice: Double?
    let busySharers: Set<Int>
    
    var averageWaitMinutes: Int? {
        guard let averageWaitSeconds else { return nil }
        return Int(averageWaitSeconds / 60)
    }
}

final class RideManager: ObservableObject {
    
    @Published var rides: [RideSummary] = []
    @Published var currentRide: RideSummary?
    @Published var history: [RideSummary] = []
    @Published var isLoading = false
    @Published var error: String?
    
    private let acknowledgedRideKey = "acknowledgedRideId"
    
    private let address = "http://localhost:3000"
    private let decoder: JSONDecoder = {
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .iso8601
        return decoder
    }()
    
    private var isFetching = false
    private let encoder: JSONEncoder = {
        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .iso8601
        return encoder
    }()
    
    func refreshRides(activeOnly: Bool = true) async {
        if isFetching { return }
        isFetching = true
        defer { isFetching = false }
        do {
            let fetched = try await fetchRides(activeOnly: activeOnly)
            await MainActor.run {
                self.rides = fetched
                if let currentId = self.currentRide?.id {
                    self.currentRide = fetched.first(where: { $0.id == currentId })
                }
                self.error = nil
            }
        } catch {
            await MainActor.run {
                self.error = error.localizedDescription
            }
        }
    }

    func refreshRideHistory() async throws -> [RideSummary] {
        guard var components = URLComponents(string: "\(address)/rides/history") else {
            throw URLError(.badURL)
        }
        guard let url = components.url else { throw URLError(.badURL) }
        let request = URLRequest(url: url)
        let (data, response) = try await URLSession.shared.data(for: request)
        if let http = response as? HTTPURLResponse, !(200..<300).contains(http.statusCode) {
            let message = String(data: data, encoding: .utf8) ?? "Unknown error"
            throw URLError(.badServerResponse, userInfo: [NSLocalizedDescriptionKey: "Fetch ride history failed: \(http.statusCode) \(message)"])
        }
        let fetched = try decoder.decode([RideSummary].self, from: data)
        await MainActor.run {
            self.history = fetched
        }
        return fetched
    }
    
    func fetchRides(activeOnly: Bool = true) async throws -> [RideSummary] {
        var components = URLComponents(string: "\(address)/rides")
        var items: [URLQueryItem] = []
        if activeOnly { items.append(.init(name: "active", value: "true")) }
        if !items.isEmpty { components?.queryItems = items }
        guard let url = components?.url else { throw URLError(.badURL) }
        var request = URLRequest(url: url)
        request.setValue("1", forHTTPHeaderField: "x-tur-auto-refresh")
        let (data, response) = try await URLSession.shared.data(for: request)
        if let http = response as? HTTPURLResponse, !(200..<300).contains(http.statusCode) {
            let message = String(data: data, encoding: .utf8) ?? "Unknown error"
            throw URLError(.badServerResponse, userInfo: [NSLocalizedDescriptionKey: "Fetch rides failed: \(http.statusCode) \(message)"])
        }
        return try decoder.decode([RideSummary].self, from: data)
    }
    
    @discardableResult
    func searchRide(
        riderId: Int,
        pickup: Coordinate,
        destination: Coordinate,
        price: Double = 0
    ) async throws -> RideSummary {
        guard let url = URL(string: "\(address)/rides/search") else { throw URLError(.badURL) }
        struct Payload: Codable {
            let riderId: Int
            let pickup: Coordinate
            let destination: Coordinate
            let price: Double
        }
        let body = try encoder.encode(Payload(riderId: riderId, pickup: pickup, destination: destination, price: price))
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = body
        let (data, response) = try await URLSession.shared.data(for: request)
        if let http = response as? HTTPURLResponse, !(200..<300).contains(http.statusCode) {
            let message = String(data: data, encoding: .utf8) ?? "Unknown error"
            throw URLError(.badServerResponse, userInfo: [NSLocalizedDescriptionKey: "Ride search failed: \(http.statusCode) \(message)"])
        }
        let ride = try decoder.decode(RideSummary.self, from: data)
        await MainActor.run {
            currentRide = ride
            if let idx = rides.firstIndex(where: { $0.id == ride.id }) {
                rides[idx] = ride
            } else {
                rides.append(ride)
            }
        }
        return ride
    }
    
    func markRideAcknowledged(_ id: Int) {
        UserDefaults.standard.set(id, forKey: acknowledgedRideKey)
    }
    
    func isRideAcknowledged(_ id: Int) -> Bool {
        UserDefaults.standard.integer(forKey: acknowledgedRideKey) == id
    }
    
    func cancelRide(_ id: Int) async throws {
        guard let url = URL(string: "\(address)/rides/\(id)/cancel") else { throw URLError(.badURL) }
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        let (data, response) = try await URLSession.shared.data(for: request)
        if let http = response as? HTTPURLResponse, !(200..<300).contains(http.statusCode) {
            let message = String(data: data, encoding: .utf8) ?? "Unknown error"
            throw URLError(.badServerResponse, userInfo: [NSLocalizedDescriptionKey: "Cancel ride failed: \(http.statusCode) \(message)"])
        }
        _ = data
        await MainActor.run {
            currentRide = nil
            rides.removeAll(where: { $0.id == id })
        }
    }
    
    func markArrived(rideId: Int, sharerId: Int?) async throws -> RideSummary {
        guard let url = URL(string: "\(address)/rides/\(rideId)/arrived") else { throw URLError(.badURL) }
        struct Payload: Codable { let sharerId: Int? }
        let body = try encoder.encode(Payload(sharerId: sharerId))
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = body
        let (data, response) = try await URLSession.shared.data(for: request)
        if let http = response as? HTTPURLResponse, !(200..<300).contains(http.statusCode) {
            let message = String(data: data, encoding: .utf8) ?? "Unknown error"
            throw URLError(.badServerResponse, userInfo: [NSLocalizedDescriptionKey: "Arrived failed: \(http.statusCode) \(message)"])
        }
        let ride = try decoder.decode(RideSummary.self, from: data)
        await MainActor.run {
            currentRide = ride
            if let idx = rides.firstIndex(where: { $0.id == ride.id }) {
                rides[idx] = ride
            } else {
                rides.append(ride)
            }
        }
        return ride
    }
    
    func finishRide(rideId: Int, sharerId: Int?) async throws -> RideSummary {
        guard let url = URL(string: "\(address)/rides/\(rideId)/finish") else { throw URLError(.badURL) }
        struct Payload: Codable { let sharerId: Int? }
        let body = try encoder.encode(Payload(sharerId: sharerId))
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = body
        let (data, response) = try await URLSession.shared.data(for: request)
        if let http = response as? HTTPURLResponse, !(200..<300).contains(http.statusCode) {
            let message = String(data: data, encoding: .utf8) ?? "Unknown error"
            throw URLError(.badServerResponse, userInfo: [NSLocalizedDescriptionKey: "Finish ride failed: \(http.statusCode) \(message)"])
        }
        let ride = try decoder.decode(RideSummary.self, from: data)
        await MainActor.run {
            if ride.status == .complete {
                currentRide = nil
                rides.removeAll(where: { $0.id == rideId })
            } else {
                currentRide = ride
                if let idx = rides.firstIndex(where: { $0.id == ride.id }) {
                    rides[idx] = ride
                } else {
                    rides.append(ride)
                }
            }
        }
        return ride
    }
    
    @discardableResult
    func acceptRide(rideId: Int, sharerId: Int) async throws -> RideSummary {
        guard let url = URL(string: "\(address)/rides/\(rideId)/accept") else { throw URLError(.badURL) }
        struct Payload: Codable { let sharerId: Int }
        let body = try encoder.encode(Payload(sharerId: sharerId))
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = body
        let (data, response) = try await URLSession.shared.data(for: request)
        if let http = response as? HTTPURLResponse, !(200..<300).contains(http.statusCode) {
            let message = String(data: data, encoding: .utf8) ?? "Unknown error"
            throw URLError(.badServerResponse, userInfo: [NSLocalizedDescriptionKey: "Accept ride failed: \(http.statusCode) \(message)"])
        }
        let ride = try decoder.decode(RideSummary.self, from: data)
        await MainActor.run {
            currentRide = ride
            if let idx = rides.firstIndex(where: { $0.id == ride.id }) {
                rides[idx] = ride
            } else {
                rides.append(ride)
            }
        }
        return ride
    }
    
    func metrics(near location: CLLocationCoordinate2D?, radius: CLLocationDistance = 5_000) -> RideMetrics {
        let active = rides.filter { ride in
            switch ride.status {
            case .searching, .offered, .accepted, .sharing, .enroute, .arrived:
                return true
            case .complete, .canceled:
                return false
            }
        }
        let busySharers = Set(active.compactMap { $0.sharerId })
        
        guard let location else {
            let waitSeconds = averageWaitSeconds(for: active)
            let averagePrice = averagePrice(for: active)
            return .init(
                ridesNearby: active.count,
                averageWaitSeconds: waitSeconds,
                averagePrice: averagePrice,
                busySharers: busySharers
            )
        }
        
        let origin = CLLocation(latitude: location.latitude, longitude: location.longitude)
        let nearby = active.filter { ride in
            let pickup = CLLocation(latitude: ride.pickup.latitude, longitude: ride.pickup.longitude)
            return pickup.distance(from: origin) <= radius
        }
        let waitSeconds = averageWaitSeconds(for: nearby)
        let averagePrice = averagePrice(for: nearby)
        return .init(
            ridesNearby: nearby.count,
            averageWaitSeconds: waitSeconds,
            averagePrice: averagePrice,
            busySharers: busySharers
        )
    }
    
    private func averageWaitSeconds(for rides: [RideSummary]) -> TimeInterval? {
        guard !rides.isEmpty else { return nil }
        let total = rides.reduce(0.0) { partial, ride in
            partial + Date().timeIntervalSince(ride.createdAt)
        }
        return total / Double(rides.count)
    }
    
    private func averagePrice(for rides: [RideSummary]) -> Double? {
        guard !rides.isEmpty else { return nil }
        let total = rides.reduce(0.0) { partial, ride in
            partial + ride.price
        }
        return total / Double(rides.count)
    }
    
    func acceptedRide(for riderId: Int) -> RideSummary? {
        rides.first(where: { ride in
            ride.riderId == riderId &&
            (ride.status == .accepted || ride.status == .enroute || ride.status == .sharing || ride.status == .arrived)
        })
    }
    
    func pendingRidesForSharer(sharerId: Int) -> [RideSummary] {
        rides.filter { ride in
            (ride.status == .searching || ride.status == .offered) &&
            (ride.sharerId == nil || ride.sharerId == sharerId) &&
            ride.riderId != sharerId
        }
    }
}
