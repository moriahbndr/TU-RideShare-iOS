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
    @StateObject private var rideManager = RideManager()
    @StateObject private var locationManager = LocationManager()
    @StateObject private var chatManager = ChatManager()
    @StateObject private var appState = AppState()
    @StateObject private var eventManager = OfficialEventManager()
    
    var body: some Scene {
        WindowGroup {
            ContentView()
                .environmentObject(userManager)
                .environmentObject(rideManager)
                .environmentObject(locationManager)
                .environmentObject(chatManager)
                .environmentObject(appState)
                .environmentObject(eventManager)
                .preferredColorScheme(.dark)
        }
    }
}
