//
//  OfficialEvent.swift
//  TURideApp
//
//  Created by Anatole Dupuis on 12/06/25.
//

import Foundation

struct OfficialEvent: Identifiable, Codable, Hashable {
    let id: Int
    let name: String
    let description: String
    let host: String
    let location: String
    let latitude: Double
    let longitude: Double
    let start: Date
    let end: Date
    let source: String?

    var coordinate: Coordinate {
        .init(longitude: longitude, latitude: latitude)
    }

    var hasFinished: Bool {
        end <= Date()
    }

    var formattedRange: String {
        OfficialEvent.displayFormatter.string(from: start)
    }

    private static let displayFormatter: DateFormatter = {
        let df = DateFormatter()
        df.dateStyle = .medium
        df.timeStyle = .short
        return df
    }()
}
