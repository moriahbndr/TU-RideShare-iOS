import SwiftUI
import CoreLocation

struct RiderFoundPopup: View {
    @Binding var isPresented: Bool
    let ride: RideSummary
    let rider: User?
    let pickupDistance: CLLocationDistance
    let totalDistance: CLLocationDistance
    
    private var etaToPickupMinutes: Int {
        Self.minutes(for: pickupDistance)
    }
    
    private var etaTotalMinutes: Int {
        Self.minutes(for: totalDistance)
    }
    
    var body: some View {
        if isPresented {
            ZStack {
                Color.black.opacity(0.35)
                    .ignoresSafeArea()
                    .transition(.opacity)
                
                VStack(spacing: 12) {
                    HStack {
                        VStack(alignment: .leading, spacing: 4) {
                            Text("Rider matched")
                                .font(.headline)
                            Text(riderName)
                                .font(.title3).bold()
                        }
                        Spacer()
                        Button {
                            isPresented = false
                        } label: {
                            Image(systemName: "xmark.circle.fill")
                                .font(.title2)
                                .foregroundColor(.secondary)
                        }
                    }
                    
                    VStack(alignment: .leading, spacing: 6) {
                        if let priceText = priceText {
                            Text("Price: \(priceText)")
                        }
                        Text("Pickup ETA: ~\(etaToPickupMinutes) min")
                        Text("Full trip ETA: ~\(etaTotalMinutes) min")
                        Text("Pickup: \(pickupLabel)")
                            .lineLimit(1)
                            .truncationMode(.tail)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .font(.subheadline)
                    .foregroundColor(.secondary)
                    
                    Button("OK") {
                        isPresented = false
                    }
                    .buttonStyle(.borderedProminent)
                    .frame(maxWidth: .infinity)
                }
                .padding()
                .background(.ultraThinMaterial, in: RoundedRectangle(cornerRadius: 18, style: .continuous))
                .padding()
                .shadow(radius: 8)
            }
            .animation(.easeInOut, value: isPresented)
        }
    }
    
    private var riderName: String {
        rider?.fullname ?? "Rider \(ride.riderId)"
    }
    
    private var priceText: String? {
        ride.price == 0 ? "Free" : String(format: "$%.2f", ride.price)
    }
    
    private var pickupLabel: String {
        String(format: "lat %.4f, lon %.4f", ride.pickup.latitude, ride.pickup.longitude)
    }
    
    private static func minutes(for distance: CLLocationDistance) -> Int {
        // Assuming ~35 mph (15.6 m/s)
        let seconds = distance / 15.6
        return max(1, Int(round(seconds / 60)))
    }
}

#Preview {
    RiderFoundPopup(
        isPresented: .constant(true),
        ride: RideSummary(
            id: 1,
            riderId: 10,
            sharerId: nil,
            pickup: .init(longitude: -76.6, latitude: 39.3),
            destination: .init(longitude: -76.62, latitude: 39.31),
            price: 5.0,
            status: .searching,
            createdAt: Date(),
            updatedAt: Date()
        ),
        rider: User(
            id: 10,
            fName: "Ada",
            lName: "Lovelace",
            tuId: "0766253",
            password: nil,
            isSharing: false,
            verified: true,
            location: .init(longitude: -76.6, latitude: 39.3),
            userType: .RIDER
        ),
        pickupDistance: 1200,
        totalDistance: 5200
    )
}
