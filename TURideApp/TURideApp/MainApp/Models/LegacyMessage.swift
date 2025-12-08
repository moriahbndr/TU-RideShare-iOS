import Foundation

struct LegacyMessage: Identifiable, Codable {
    let id: Int
    let senderId: Int
    let receiverId: Int
    let message: String
    let timestamp: Date

    private enum CodingKeys: String, CodingKey {
        case id, senderId, receiverId, message, timestamp
    }

    static let iso8601WithFractional: ISO8601DateFormatter = {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return formatter
    }()

    init(id: Int, senderId: Int, receiverId: Int, message: String, timestamp: Date) {
        self.id = id
        self.senderId = senderId
        self.receiverId = receiverId
        self.message = message
        self.timestamp = timestamp
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        id = try container.decode(Int.self, forKey: .id)
        senderId = try container.decode(Int.self, forKey: .senderId)
        receiverId = try container.decode(Int.self, forKey: .receiverId)
        message = try container.decode(String.self, forKey: .message)

        if let date = try? container.decode(Date.self, forKey: .timestamp) {
            timestamp = date
        } else {
            let timestampString = try container.decode(String.self, forKey: .timestamp)
            timestamp = try LegacyMessage.parseTimestamp(timestampString, container: container, key: .timestamp)
        }
    }

    func encode(to encoder: Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(id, forKey: .id)
        try container.encode(senderId, forKey: .senderId)
        try container.encode(receiverId, forKey: .receiverId)
        try container.encode(message, forKey: .message)
        let stringValue = LegacyMessage.iso8601WithFractional.string(from: timestamp)
        try container.encode(stringValue, forKey: .timestamp)
    }

    init?(from message: Message) {
        guard let parsedDate = LegacyMessage.iso8601WithFractional.date(from: message.timestamp) ??
                ISO8601DateFormatter().date(from: message.timestamp) else {
            return nil
        }
        self.init(
            id: message.id,
            senderId: message.senderId,
            receiverId: message.receiverId,
            message: message.message,
            timestamp: parsedDate
        )
    }

    private static func parseTimestamp(_ value: String, container: KeyedDecodingContainer<CodingKeys>, key: CodingKeys) throws -> Date {
        if let parsed = iso8601WithFractional.date(from: value) {
            return parsed
        }
        if let fallback = ISO8601DateFormatter().date(from: value) {
            return fallback
        }
        throw DecodingError.dataCorruptedError(
            forKey: key,
            in: container,
            debugDescription: "Invalid ISO8601 timestamp: \(value)"
        )
    }
}
