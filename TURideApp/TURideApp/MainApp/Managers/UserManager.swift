//
//  UserManager.swift
//  TURideApp
//
//  Created by Anatole Dupuis on 11/9/25.
//
import SwiftUI
import Combine

class UserManager : ObservableObject {
    
    
    @Published var user: User?
    @Published var isSharing: Bool = false
    @Published var isLookingForRides: Bool = false
    
    
}
