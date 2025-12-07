//
//  MainView.swift
//  TURideApp
//
//  Created by Moriah Bender on 11/20/25.
//

import SwiftUI
import Combine
import CoreLocation

struct MainView : View{
    
    @EnvironmentObject var userManager: UserManager
    @EnvironmentObject var rideManager: RideManager
    @EnvironmentObject var locationManager: LocationManager
    @EnvironmentObject var chatManager: ChatManager
    @EnvironmentObject var appState: AppState
    @EnvironmentObject var eventManager: OfficialEventManager

    private var shareModeBinding: Binding<Bool> {
        Binding(
            get: { appState.shareMode },
            set: { appState.shareMode = $0 }
        )
    }
    
    var body: some View{
        
        TabView(selection: $appState.selectedTab){
            // first tab - Map and Home View
            VStack(spacing: 12){
                HeaderContainer(shareMode: shareModeBinding)
                    .environmentObject(userManager)
                    .environmentObject(rideManager)
                    .environmentObject(locationManager)
                    .environmentObject(chatManager)
                    .environmentObject(appState)
                
                MapRoot(shareMode: shareModeBinding)
                    .onAppear(){
                        userManager.pullUsers()
                    }
            }
            .tag(0)
            .tabItem{
                Image(systemName: "map.fill")
                Text("Home")
            }
            
            // 2nd tab - Events page
            EventsView()
                .tag(1)
                .tabItem {
                    Image(systemName: "calendar")
                    Text("Events")
                }
            
            // 3rd tab - Chat
            ChatView()
                .environmentObject(chatManager)
                .environmentObject(userManager)
                .tag(2)
                .tabItem{
                    Image(systemName: "bubble.left.and.bubble.right")
                    Text("Chat")
                }
            
            // 4th tab - User account
            AccountView()
                .tag(3)
                .tabItem{
                    Image(systemName: "person.circle")
                    Text("Account")
                }
        }
        .tint(.tuGold)
        .onAppear {
            Task { await eventManager.fetchTodayEvents() }
        }
    }
}

#Preview {
    MainView()
        .environmentObject(UserManager())
        .environmentObject(RideManager())
        .environmentObject(LocationManager())
        .environmentObject(ChatManager())
        .environmentObject(AppState())
}
