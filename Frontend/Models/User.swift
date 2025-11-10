//
//  User.swift
//  
//
//  Created by Jumoke Omoshebi on 11/5/25.
//

import foundation
import SwiftUI
import Combine

struct UserProfile: Identifiable, Codable {
    var id: String
    var email: String
    var verifyemail: Bool

}

class UserModel : ObservableObject {
    
    
    @Published var user: UserProfile?
    
    
}


