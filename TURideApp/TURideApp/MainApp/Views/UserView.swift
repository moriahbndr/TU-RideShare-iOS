//
//  ProfileView.swift
//  
//
//  Created by Anatole Dupuis on 11/9/25.
//

import SwiftUI

struct ProfileView : View {
    
    @StateObject var userManager = UserManager()
    
    var body: some View {
        if let user = userManager.currentUser.user {
            Text("\(user.fName) \(user.lName)").font(.largeTitle)
            
        }
    }
}
