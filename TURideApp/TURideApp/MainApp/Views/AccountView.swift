//
//  AccountView.swift
//  TURideApp
//
//  Created by Moriah Bender on 11/20/25.
//
// userManager.currentUser.user -> the logged in user's Object

import SwiftUI

struct AccountView: View {
    
    @EnvironmentObject var userManager: UserManager
    @State private var showSignOutConfirmation = false
    var body: some View {
        
        NavigationStack {
            ScrollView {
                VStack{
                    
                    if let user = userManager.currentUser.user {
                        
                        // the main user image/logo.
                        // Currently only 1 user object has an image so not utilizing Async image. Just name
                        ZStack {
                            Circle()
                                .fill(Color.tuGold)
                                .frame(width: 190, height: 190)
                            
                            Text(user.fName)
                                .font(.system(size: 46, weight: .bold))
                                .foregroundStyle(.white)
                        }
                        .shadow(radius: 8)
                        
                        // User's full name
                        Text(user.fullname)
                            .font(.title)
                            .fontWeight(.semibold)
                      
                        
                        // below the circle - TU ID and their User #
                        HStack(spacing: 12){
                            Text("TU ID: \(user.tuId)")
                                .foregroundColor(.secondary)
                            
                            Divider()
                                .frame(height: 20)
                            
                            Text("User #: \(user.id)")
                                .foregroundColor(.secondary)
                        }
                        
                        
                        // User's accountType (rider or driver)
                        if let accountType = user.userType{
                            Text(accountType.rawValue)
                                .font(.caption)
                                .fontWeight(.semibold)
                                .padding(.vertical, 8)
                                .padding(.horizontal, 8)
                                .background(accountType == .DRIVER ? Color.teal : Color.green)
                                .cornerRadius(9)
                        }
                        // Account Settings and other resources list
                        VStack{
                            
                            NavigationLink{
                                ViewPasswordScreen()
                            } label: {
                                rowConfig(title: "View Account Details", icon: "key.fill")
                            }
                            
                            if(user.userType == .RIDER){
                                NavigationLink{
                                    DriverApplicationScreen()
                                } label: {
                                    rowConfig(title: "Apply to Become a Driver", icon: "car.fill")
                                }
                            } else if(user.userType == .DRIVER){
                                NavigationLink{
                                    ViewEarningsScreen()
                                } label: {
                                    rowConfig(title: "View All Earnings", icon: "dollarsign.circle")
                                }
                            }
                            
                            
                            NavigationLink{
                                PrivacyPolicy()
                            } label: {
                                rowConfig(title: "Privacy Policy", icon: "lock.shield")
                            }
                            
                            NavigationLink{
                                CloseAccountScreen()
                            } label: {
                                rowConfig(title: "Request Account Closure", icon: "xmark.circle.fill")
                            }
                            
                            NavigationLink{
                                SignOutScreen {
                                    userManager.logout()
                                }
                            } label: {
                                rowConfig(title: "Sign Out", icon: "arrowshape.turn.up.right.fill")
                            }
                            
                            
                           
                        }
                        .background(.ultraThinMaterial)
                        .cornerRadius(16)
                        .padding(.horizontal)
                        .padding(.top, 20)

                    } else {
                        VStack {
                            ZStack{
                                
                                Circle()
                                    
                                    .fill(Color.gray)
                                    .frame(width: 190, height: 190)
                                Text("~")
                                    .font(.system(size: 46, weight: .bold))
                                    .foregroundStyle(.white)
                                
                            }
                        }
                       
                        Text("user not logged in")
                            .padding()
                        Spacer()
                    }
                }
            }
        }
    }
}

// The configuaration for each navigation - a View ONLY
@ViewBuilder
func rowConfig(title: String, icon: String) -> some View {
    HStack {
        Image(systemName: icon)
            .foregroundColor(.accentColor)
            .frame(width:30)
        
        Text(title)
            .font(.body)
        
        Spacer()
        
        Image(systemName: "chevron.right")
            
    }
    .padding()
    .background(Color(.systemGray6))
    .cornerRadius(15)
}

// For the navigation list
struct DriverApplicationScreen: View {
    var body: some View {
        
    }
}

struct ViewEarningsScreen: View {
    var body: some View {
        
    }
}

struct ViewPasswordScreen: View {
    var body: some View {
        
    }
}

struct CloseAccountScreen: View {
    var body: some View {
        
    }
}

struct CloseDriverAccount: View {
    var body: some View {
        
    }
}
struct PrivacyPolicy: View {
    var body: some View {
        
    }
}

struct SignOutScreen: View {
    @Environment(\.dismiss) private var dismiss
    let onLogout: () -> Void
    @State private var isSigningOut = false
    
    var body: some View {
        VStack(spacing: 16) {
            Text("Are you sure you want to sign out?")
                .font(.headline)
                .multilineTextAlignment(.center)
                .padding(.top, 20)
            
            if isSigningOut {
                ProgressView("Signing out…")
            }
            
            Button(role: .destructive) {
                performLogout()
            } label: {
                Text("Sign Out")
                    .frame(maxWidth: .infinity)
            }
            .buttonStyle(.borderedProminent)
            .disabled(isSigningOut)
            
            Button("Cancel") {
                dismiss()
            }
            .padding(.top, 4)
            
            Spacer()
        }
        .padding()
        .navigationTitle("Sign Out")
    }
    
    private func performLogout() {
        isSigningOut = true
        onLogout()
        isSigningOut = false
        dismiss()
    }
}

struct SignOutPopUp: View {
    var body: some View {
        
    }
}

/*
#Preview(){
    AccountView()
        .environmentObject(UserManager())
}
*/

#Preview {
    
    let manager: UserManager = {
            let m = UserManager()
            m.currentUser = LoginResponse(
                success: true,
                user: User(
                    id: 123,
                    fName: "Jane",
                    lName: "Doe",
                    tuId: "TU00123",
                    password: "password",
                    isSharing: true,
                    verified: true,
                    location: Coordinate(longitude: 0, latitude: 0),
                    userType: .RIDER,
                    profileImage: nil
                )
            )
            return m
        }()

        AccountView()
            .environmentObject(manager)
}
