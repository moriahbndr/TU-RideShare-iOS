//
//  ChatThread.swift
//  
//
//  Created by Jumoke Omoshebi on 11/5/25.
//
import Combine


struct ChatThread: Identifiable, Codable {
    var id: Int
    var participants: [String]
    var lastMsg: String
    var unreadCount: Int
    
}

struct Message: Codable, Identifiable {
    let id: Int
    let senderId: Int
    let receiverId: Int
    let message: String
    let timestamp: String
}
