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
        NavigationStack{
            
            if devMode {
                MainView().environmentObject(userManager)
            } else {
                if isLoggedIn {
                    MainView()
                        .environmentObject(userManager)
                } else {
                    LoginView(isLoggedIn: $isLoggedIn)
                        .environmentObject(userManager)
                }
            }
        }.onAppear {
            userManager.restoreSessionIfAvailable()
            if userManager.currentUser.success{
                isLoggedIn = true
            }
        }
    }
}

// TODO: headerContainer should change depending on if the user is a driver OR rider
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
                Text("Share").font(shareMode ? .largeTitle : .title).bold().opacity(shareMode ? 1.0 : 0.7).foregroundColor(shareMode ? .tuGold : .primary)
                Spacer()
                Button{ shareMode.toggle() } label: {
                    Image(systemName: !shareMode ? "figure.seated.seatbelt" :  "steeringwheel").font(.title2).padding(10).foregroundColor(shareMode ? .tuGold : .yellow)
                    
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
                    ProgressView("searching for current ride requests")
                    Button{
                        userManager.isLookingForRides.toggle()
                    } label: {
                        Text("cancel")
                    }.buttonStyle(.borderedProminent)
                        .tint(.black)
                }
            }else{
                Button{ // TODO: make this button appear only if user has a driver account / driver mode on
                    userManager.isLookingForRides.toggle()
                } label: {
                    Text("Start Ride Sharing")
                }.buttonStyle(.borderedProminent)
                    .tint(.tuGold)
                    
            }
        }
    }
}

// Moriah Bender added struct
struct DriverInfo: View {
    var body : some View {
        
    }
}

// TODO: for drivers only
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
                
                // TODO: if(user == driver)
                Text("riders near you").font(.caption)
                // TODO: if(user == rider){ "drivers near you"}
            }
            
            
            // TODO: show for riders only
            VStack(alignment: .center) {
                Image(systemName: "clock.fill")
                    .imageScale(.large)
                Text("\(averageWaitMinutes) min")
                    .font(.title).bold()
                Text("average wait time").font(.caption)
            }
            
            
            // TODO: show for Riders only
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
