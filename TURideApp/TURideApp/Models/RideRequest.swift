//
//  RideRequest.swift
//  
//
//  Created by Jumoke Omoshebi on 11/5/25.
//

import Combine
import Foundation

struct RideRequest: Identifiable, Codable {
    
    var id: Int
    var from: String
    var to: String
    var when: Date
    var requestId: String
    var notes: String // "checking for rider", "accepted", "completed"
}
