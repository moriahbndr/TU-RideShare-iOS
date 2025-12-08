//
//  RideAccepted.swift
//  TURideApp
//
//  Popup shown when a sharer accepts a ride and is en route to the rider.
//

import SwiftUI

struct RideAcceptedPopup: View {
    @Binding var isPresented: Bool
    let ride: RideSummary
    let sharer: User?
    var onCancel: (() -> Void)?
    var onAcknowledged: (() -> Void)?
    
    @State private var showCancelConfirm = false
    
    private var sharerName: String {
        sharer?.fullname ?? "Your driver"
    }
    
    private var statusText: String {
        ride.status.rawValue.capitalized
    }
    
    var body: some View {
        if isPresented {
            ZStack {
                Color.black.opacity(0.35)
                    .ignoresSafeArea()
                    .transition(.opacity)
                
                VStack(spacing: 16) {
                    HStack {
                        Text("Ride Accepted")
                            .font(.title3).bold()
                        Spacer()
                        Text(statusText)
                            .font(.caption)
                            .padding(.horizontal, 10)
                            .padding(.vertical, 6)
                            .background(Color.blue.opacity(0.15), in: Capsule())
                    }
                    
                    VStack(alignment: .leading, spacing: 8) {
                        Text("Driver")
                            .font(.caption)
                            .foregroundColor(.secondary)
                        Text(sharerName)
                            .font(.headline)
                        if let price = formattedPrice {
                            Text("Price: \(price)")
                                .font(.subheadline)
                                .foregroundColor(.secondary)
                        }
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    
                    if onCancel != nil {
                        HStack {
                            Spacer()
                            Button("Cancel ride") {
                                showCancelConfirm = true
                            }
                            .buttonStyle(.borderless)
                            .tint(.red)
                        }
                    }
                    
                    Button {
                        isPresented = false
                        onAcknowledged?()
                    } label: {
                        Text("Got it")
                            .frame(maxWidth: .infinity)
                    }
                    .buttonStyle(.borderedProminent)
                }
                .padding()
                .background(.ultraThinMaterial, in: RoundedRectangle(cornerRadius: 18, style: .continuous))
                .padding()
                .shadow(radius: 10)
            }
            .animation(.easeInOut, value: isPresented)
            .alert("You may not get refunded for cancellation! Continue?", isPresented: $showCancelConfirm) {
                Button("No", role: .cancel) {}
                Button("Yes", role: .destructive) {
                    onCancel?()
                    isPresented = false
                }
            }
        }
    }
    
    private var formattedPrice: String? {
        ride.price == 0 ? "Free" : String(format: "$%.2f", ride.price)
    }
}

#Preview {
    RideAcceptedPopup(
        isPresented: .constant(true),
        ride: RideSummary(
            id: 1,
            riderId: 10,
            sharerId: 20,
            pickup: .init(longitude: -76.6, latitude: 39.3),
            destination: .init(longitude: -76.62, latitude: 39.31),
            price: 0,
            status: .accepted,
            createdAt: Date(),
            updatedAt: Date()
        ),
        sharer: User(
            id: 20,
            fName: "Ada",
            lName: "Lovelace",
            tuId: "0766253",
            password: nil,
            isSharing: true,
            verified: true,
            location: .init(longitude: -76.6, latitude: 39.3),
            userType: .DRIVER
        )
    )
}
