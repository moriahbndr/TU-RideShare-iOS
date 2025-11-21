//
//  TURideAppApp.swift
//  TURideApp
//
//  Created by Anatole Dupuis on 11/9/25.
//

import SwiftUI

@main
struct TURideAppApp: App {
    @StateObject private var userManager = UserManager()
    var body: some Scene {
        WindowGroup {
            //ContentView().preferredColorScheme(.dark)
            LoginView(isLoggedIn: .constant(false)).preferredColorScheme(.dark)
                .environmentObject(userManager)
        }
    }
}
