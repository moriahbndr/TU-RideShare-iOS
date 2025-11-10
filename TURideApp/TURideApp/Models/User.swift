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

struct User: Identifiable, Codable {
    
    let id: String
    let fName: String
    let lName: String
    let tuId: String
    var isSharing: Bool
    var location: Location

}

struct Location: Codable {
    
    var longitude: Double
    var latitude: Double
    
}

extension User {
    
    var fullname: String {"\(fName) \(lName)"}
    var coordinate: CLLocationCoordinate2D {
        .init(latitude: location.latitude, longitude: location.longitude)
    }
}



