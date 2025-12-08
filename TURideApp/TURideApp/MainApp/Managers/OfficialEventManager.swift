//
//  OfficialEventManager.swift
//  TURideApp
//
//  Created by Anatole Dupuis on 12/06/25.
//

import Foundation
import Combine

@MainActor
final class OfficialEventManager: ObservableObject {
    @Published var todayEvents: [OfficialEvent] = []
    @Published var isLoading = false
    @Published var error: String?

    private let address = "http://localhost:3000"
    private static let iso8601WithFractional: ISO8601DateFormatter = {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return formatter
    }()

    private let decoder: JSONDecoder = {
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .custom { decoder in
            let container = try decoder.singleValueContainer()
            let value = try container.decode(String.self)
            if let date = OfficialEventManager.iso8601WithFractional.date(from: value) {
                return date
            }
            if let fallback = ISO8601DateFormatter().date(from: value) {
                return fallback
            }
            throw DecodingError.dataCorruptedError(in: container, debugDescription: "Invalid ISO8601 date: \(value)")
        }
        return decoder
    }()

    func fetchTodayEvents() async {
        let start = Calendar.current.startOfDay(for: Date())
        guard let end = Calendar.current.date(byAdding: .day, value: 1, to: start) else { return }
        await fetchEvents(from: start, to: end)
    }

    private func fetchEvents(from start: Date, to end: Date) async {
        await MainActor.run {
            self.isLoading = true
            self.error = nil
        }

        var components = URLComponents(string: "\(address)/events")
        components?.queryItems = [
            .init(name: "start", value: OfficialEventManager.iso8601WithFractional.string(from: start)),
            .init(name: "end", value: OfficialEventManager.iso8601WithFractional.string(from: end))
        ]
        guard let url = components?.url else {
            await MainActor.run {
                self.error = "Invalid events URL"
                self.isLoading = false
            }
            return
        }

        do {
            let req = URLRequest(url: url)
            let (data, response) = try await URLSession.shared.data(for: req)
            if let http = response as? HTTPURLResponse, !(200..<300).contains(http.statusCode) {
                let message = String(data: data, encoding: .utf8) ?? "Unknown error"
                throw URLError(.badServerResponse, userInfo: [NSLocalizedDescriptionKey: "Events fetch failed: \(http.statusCode) \(message)"])
            }
            let events = try decoder.decode([OfficialEvent].self, from: data)
            await MainActor.run {
                self.todayEvents = events.sorted { $0.start < $1.start }
                self.isLoading = false
            }
        } catch {
            await MainActor.run {
                self.error = error.localizedDescription
                self.isLoading = false
            }
        }
    }
}
