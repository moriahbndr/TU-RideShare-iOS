//
//  RideRequest.swift
//  
//
//  Created by Jumoke Omoshebi on 11/5/25.
//

struct RideRequest: Identifiable, Codable {
    var from: String
    var to: String
    var status: String // "checking for rider", "accepted", "completed"
}
