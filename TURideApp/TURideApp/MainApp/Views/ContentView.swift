//
//  ContentView.swift
//  TURideApp
//
//  Created by Anatole Dupuis on 11/9/25.
//

import SwiftUI


struct ContentView: View {
    
    @State var devMode: Bool = false
    @StateObject var userManager = UserManager()
    @State private var isLoggedIn = false
    
    
    var body: some View {
        
        /*NavigationStack{
            if !devMode {
                if userManager.currentUser.success && userManager.currentUser.user != nil {
                    mainView().environmentObject(userManager)
                }else{
                    LoginView(isLoggedIn: $isLoggedIn).environmentObject(userManager)
                    
                }
            }else{
                mainView().environmentObject(userManager)
            }
                
        }*/
        
        NavigationStack{
            if devMode {
                MainView().environmentObject(userManager)
            } else {
                if isLoggedIn{
                    MainView()
                        .environmentObject(userManager)
                } else {
                    LoginView(isLoggedIn: $isLoggedIn)
                        .environmentObject(userManager)
                }
            }
        }
    }
}
/* moved to its own file
struct mainView : View{
    
    @EnvironmentObject var userManager: UserManager
    @State var shareMode: Bool = false
    
    var body: some View{
        
        TabView{
            
            // first tab - Map and Home View
            VStack(spacing: 25){
                HeaderContainer(shareMode: $shareMode).environmentObject(userManager)
                MapRoot().onAppear(){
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
    }
}*/

struct HeaderContainer: View {
    
    @Binding var shareMode: Bool
    @EnvironmentObject var userManager: UserManager
    
    var body: some View {
        VStack{
            HStack{
                TitleAndModeSelector(shareMode: $shareMode).padding()
                Spacer()
            }.frame(height: 50)
            VStack {
                if shareMode {
                    RiderInfo()
                        .padding(.vertical, 10)
                } else {
                    RegionInfo()
                        .padding(.vertical)
                }
            }
            .frame(height: 140)
            .animation(.bouncy, value: shareMode)
        }
    }
}

struct TitleAndModeSelector: View {
    
    @Binding var shareMode: Bool
    @EnvironmentObject var userManager: UserManager
    
    var body: some View{
        HStack{
            HStack{
                Text("TU").font(.largeTitle).bold()
                Text("Ride").font(shareMode ? .title : .largeTitle).bold().opacity(shareMode ? 0.7 : 1.0).foregroundColor(shareMode ? .primary : .yellow)
                Text("Share").font(shareMode ? .largeTitle : .title).bold().opacity(shareMode ? 1.0 : 0.7).foregroundColor(shareMode ? .blue : .primary)
                Spacer()
                Button{ shareMode.toggle() } label: {
                    Image(systemName: !shareMode ? "figure.seated.seatbelt" :  "steeringwheel").font(.title2).padding(10).foregroundColor(shareMode ? .blue : .yellow)
                    
                }
                
            }
        }
    }
}

struct RiderInfo: View {
    
   
    @EnvironmentObject var userManager: UserManager
    
    var body: some View{
        HStack{
            if userManager.isLookingForRides{
                VStack{
                    ProgressView("finding Towson students")
                    Button{
                        userManager.isLookingForRides.toggle()
                    } label: {
                        Text("cancel")
                    }.buttonStyle(.borderedProminent)
                }
            }else{
                Button{
                    userManager.isLookingForRides.toggle()
                } label: {
                    Text("Start Ride Sharing")
                }.buttonStyle(.borderedProminent)
            }
        }
    }
}
struct RegionInfo: View {
    // Number of riders in region (demo value)
    var numOfRider: Int = 12
    
    // Time of next ride (demo: one hour from now)
    var timeOfNextRide: Date = Date().addingTimeInterval(3200)
    
    
    var averageWaitTime: TimeInterval {
        max(0, timeOfNextRide.timeIntervalSinceNow)
    }
    
    
    var averageWaitMinutes: Int {
        Int(averageWaitTime / 60)
    }
    
    var body: some View{
        HStack(spacing: 25){
            VStack(alignment: .center) {
                Image(systemName: "person.3.fill")
                    .imageScale(.large)
                Text("\(numOfRider)").font(.title).bold()
                Text("riders near you").font(.caption)
            }
            
            
            
            VStack(alignment: .center) {
                Image(systemName: "clock.fill")
                    .imageScale(.large)
                Text("\(averageWaitMinutes) min")
                    .font(.title).bold()
                Text("average wait time").font(.caption)
            }
            
            
            
            VStack(alignment: .center) {
                Image(systemName: "dollarsign.circle.fill")
                    .imageScale(.large)
                Text("--")
                    .font(.title).bold()
                Text("average price").font(.caption)
            }
        }
        .padding(.horizontal)
    }
}

#Preview {
    ContentView()
}
