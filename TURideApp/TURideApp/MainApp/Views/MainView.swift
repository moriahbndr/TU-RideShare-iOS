//
//  MainView.swift
//  TURideApp
//
//  Created by Moriah Bender on 11/20/25.
//

import SwiftUI

struct MainView : View{
    
    @EnvironmentObject var userManager: UserManager
    @State var shareMode: Bool = false
    
    var body: some View{
        
        TabView{
            // first tab - Map and Home View
            VStack(spacing: 25){
                HeaderContainer(shareMode: $shareMode).environmentObject(userManager)
                
                //ScrollView{
                   
                    MapRoot().onAppear(){
                        userManager.pullUsers()
                    }
                //}
               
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
            ChatView()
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
