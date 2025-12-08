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
                                AccountDetailsScreen()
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

struct AccountDetailsScreen: View {
    @EnvironmentObject var userManager: UserManager
    @EnvironmentObject var rideManager: RideManager
    
    @State private var isLoading = false
    @State private var errorMessage: String?

    private var historyForUser: [RideSummary] {
        guard let userId = userManager.currentUser.user?.id else { return [] }
        return rideManager.history.filter { $0.riderId == userId || $0.sharerId == userId }
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                if userManager.currentUser.user != nil {
                    VStack(alignment: .leading, spacing: 8) {
                        Text("Your Previous Rides")
                            .font(.title3)
                            .fontWeight(.semibold)
                    }
                    .padding(.horizontal)
                    .padding(.top)
                }

                Divider()

                if isLoading {
                    HStack {
                        Spacer()
                        ProgressView("Loading history…")
                            .padding()
                        Spacer()
                    }
                } else if let errorMessage {
                    Text(errorMessage)
                        .foregroundColor(.red)
                        .padding(.horizontal)
                } else if historyForUser.isEmpty {
                    Text("You have no completed rides yet.")
                        .foregroundColor(.secondary)
                        .padding(.horizontal)
                } else {
                    LazyVStack(spacing: 16) {
                        ForEach(historyForUser) { ride in
                            RideHistoryItem(ride: ride)
                                .padding(.horizontal)
                        }
                    }
                    .padding(.bottom)
                }
            }
        }
        .navigationTitle("Account Details")
        .task(id: userManager.currentUser.user?.id) {
            await loadHistoryIfNeeded()
        }
    }

    private func loadHistoryIfNeeded() async {
        guard userManager.currentUser.user != nil else { return }
        await MainActor.run {
            isLoading = true
            errorMessage = nil
        }
        do {
            _ = try await rideManager.refreshRideHistory()
        } catch {
            await MainActor.run {
                errorMessage = error.localizedDescription
            }
        }
        await MainActor.run {
            isLoading = false
        }
    }
}

private struct RideHistoryItem: View {
    let ride: RideSummary

    private var statusText: String {
        ride.status.rawValue.capitalized
    }

    private var createdText: String {
        let formatter = DateFormatter()
        formatter.dateStyle = .medium
        formatter.timeStyle = .short
        return formatter.string(from: ride.createdAt)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text("Ride #\(ride.id)")
                    .font(.headline)
                Spacer()
                Text(statusText)
                    .font(.subheadline)
                    .foregroundColor(.secondary)
            }
            Text("Rider ID: \(ride.riderId) • Sharer ID: \(ride.sharerId?.description ?? "—")")
                .font(.caption)
                .foregroundColor(.secondary)
            Text("Pickup: \(formattedCoordinate(ride.pickup))")
                .font(.caption2)
                .foregroundColor(.secondary)
            Text("Destination: \(formattedCoordinate(ride.destination))")
                .font(.caption2)
                .foregroundColor(.secondary)
            Text("Requested \(createdText)")
                .font(.caption2)
                .foregroundColor(.secondary)
        }
        .padding()
        .background(.ultraThinMaterial, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
    }

    private func formattedCoordinate(_ coordinate: Coordinate) -> String {
        String(format: "%.4f, %.4f", coordinate.latitude, coordinate.longitude)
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
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                Text("Privacy Policy & Terms")
                    .font(.title2)
                    .bold()

                Text("TU Ride Share is modeled after trusted mobility platforms, delivering a polished, lawful ride experience for Towson University riders and sharers. While we operate independently of Towson University, our privacy commitments match what riders expect from leading on-demand operators.")
                    .fixedSize(horizontal: false, vertical: true)

                Text("Use of Information")
                    .font(.title3)
                    .bold()

                Text("We collect the information necessary to verify your identity, match riders and sharers, and orchestrate trips. This includes identifiers such as names, TU IDs, and contact preferences, as well as destination and pickup details you provide when requesting a ride. We use this information solely to support your requested services and to keep the platform safe for everyone.")
                    .fixedSize(horizontal: false, vertical: true)

                Text("Disclosure & Consent")
                    .font(.title3)
                    .bold()

                Text("We only disclose personal information when it is required to complete a ride or when you explicitly authorize such sharing—for example, by sending notes to an assigned sharer. We do not sell or rent personal data. In rare cases we may disclose information if compelled by law or to protect the rights, safety, or property of TU Ride Share or its users.")
                    .fixedSize(horizontal: false, vertical: true)

                Text("Legal & Safety Statements")
                    .font(.title3)
                    .bold()

                Text("TU Ride Share is provided as a pilot mobility service. We cannot guarantee that every ride will be available, that external factors such as traffic or weather will resolve as hoped, or that every sharer will fulfill a request. Riders and sharers agree to behave responsibly, verify credentials, and comply with Towson’s conduct expectations. Riders must be 18 or older, and sharers must respect their personal insurance obligations.")
                    .fixedSize(horizontal: false, vertical: true)

                Text("Location Acknowledgment")
                    .font(.title3)
                    .bold()

                Text("By using this application you consent to sharing location information while actively requesting or fulfilling a ride. Location data helps us render positions on the map, suggest nearby sharers, and estimate arrival times. You may withdraw consent at any time by cancelling the ride or signing out; doing so stops the location updates.")
                    .fixedSize(horizontal: false, vertical: true)

                Text("Credentials & Access")
                    .font(.title3)
                    .bold()

                Text("Always sign out when you finish a session and do not share your password. The staging credential `TURideShare@gmail.com` is for testing only. If you need access assistance, contact the TU Ride Share development team directly for verification—there is no public control panel for students.")
                    .fixedSize(horizontal: false, vertical: true)

                Spacer()
            }
            .padding()
        }
        .navigationTitle("Privacy & Terms")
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
