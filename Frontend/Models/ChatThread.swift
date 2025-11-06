//
//  ChatThread.swift
//  
//
//  Created by Jumoke Omoshebi on 11/5/25.
//

struct ChatThread: Identifiable, Codable {
    var id: String
    var participants: [String]
    var lastMsg: String
    var unreadCount: Int
    
}
