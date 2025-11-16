//
//  AppViewModel.swift
//  TURideApp
//
//  Created by Jumoke Omoshebi on 11/12/25.
//

import Foundation

@MainActor
final class AppViewModel: ObservableObject {
    @Published var currentUser: UserProfile?
    
    var isAuthenticated: Bool {
        currentUser != nil
    }
    
    var isVerified: Bool {
        currentUser?.verified ?? false
    }
    
    func logOut() {
        currentUser = nil
    }
}
