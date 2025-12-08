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

struct RegistrationPayload: Codable {
    let tuId: String
    let fName: String
    let lName: String
    let password: String
    let imageBase64: String
}

struct PendingRegistration: Codable {
    let tuId: String
    let fName: String
    let lName: String
    let imageBase64: String?
    let status: String
    let submittedAt: String
    let decidedAt: String?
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


struct Ride: Decodable {
    
    let driver: String
    let date : Date
    let description : String
}

struct LoginResponse: Decodable {
      let success: Bool
      var user: User?
  }
