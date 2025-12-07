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
    @State var shareMode: Bool = false
    
    var body: some View{
        
        TabView{
            // first tab - Map and Home View
            VStack(spacing: 12){
                HeaderContainer(shareMode: $shareMode)
                    .environmentObject(userManager)
                    .environmentObject(rideManager)
                    .environmentObject(locationManager)
                
                MapRoot(shareMode: $shareMode)
                    .onAppear(){
                        userManager.pullUsers()
                    }
            }
            .tabItem{
                Image(systemName: "map.fill")
                Text("Home")
            }
            
            // 2nd tab - Events page
            EventsView()
                .tabItem {
                    Image(systemName: "calendar")
                    Text("Events")
                }
            
            // 3rd tab - Chat
            MessagesView()
                .tabItem{
                    Image(systemName: "bubble.left.and.bubble.right")
                    Text("Chat")
                }
            
            // 4th tab - User account
            AccountView()
                .tabItem{
                    Image(systemName: "person.circle")
                    Text("Account")
                }
        }
        .tint(.tuGold)
    }
}

#Preview {
    MainView()
        .environmentObject(UserManager())
}
