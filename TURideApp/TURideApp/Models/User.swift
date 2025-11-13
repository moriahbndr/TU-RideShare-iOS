//
//  User.swift
//  
//
//  Created by Jumoke Omoshebi on 11/5/25.
//


import SwiftUI

import Foundation
enum AccountType: String, Codable, CaseIterable { case rider, driver, business }

struct UserProfile: Identifiable, Codable {
    
    var id: String
    var email: String
    var displayName: String
    var accountType: AccountType
    var createdAt: Date 
    var verifyemail: Bool

}




