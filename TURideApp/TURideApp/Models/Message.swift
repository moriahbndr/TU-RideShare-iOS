import Foundation

struct Message: Identifiable, Codable {
    let id: Int
    let senderId: Int
    let receiverId: Int
    let message: String
    let timestamp: String
}
