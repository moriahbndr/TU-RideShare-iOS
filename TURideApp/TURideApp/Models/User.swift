//
//  User.swift
//  
//
//  Created by Jumoke Omoshebi on 11/5/25.
//


//[{"id":1,"fName":"Ada","lName":"Lovelace","tuId":"0766253","isSharing":true,"location":{"latitude":51.5007,"longitude":-0.1246},"verified":true},

import SwiftUI
import CoreLocation
import Combine
 
enum AccountType: String, Codable {
    case DRIVER
    case RIDER
    case BOTH
}

struct User: Identifiable, Codable {
    let id: Int                // server sends numbers
    let fName: String
    let lName: String
    let tuId: String
    let password: String?      // optional because some responses omit it
    var isSharing: Bool
    var verified: Bool
    var location: Coordinate
    var userType: AccountType? // optional because server may omit or vary this field
    var profileImage: String?
    var fullName: String { "\(fName) \(lName)" }
    var persistedPassword: String? // stored locally for relogin attempts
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

struct Validation: Codable {
      let tuId: String
      let status: String
      let imageUrl: String?
      let submittedAt: String
      let completedAt: String?
  }

 struct Coordinate: Codable {
     var longitude: Double
     var latitude: Double
 }

extension User {
    
    var fullname: String {"\(fName) \(lName)"}
    var coordinate: CLLocationCoordinate2D {
        .init(latitude: location.latitude, longitude: location.longitude)
    }
}


// Flexible ride shape to allow decoding both client- and server-generated fields
struct Ride: Decodable {
    let id: Int
    let riderId: Int
    let sharerId: Int?
    let status: String
    let driver: String?
    let date: String?
    let description: String?
    let pickup: Coordinate?
    let destination: Coordinate?
    let price: Double?
    let createdAt: String?
    let updatedAt: String?
}

struct LoginResponse: Decodable {
      let success: Bool
      var user: User?
  }


