import SwiftUI
import CoreLocation

struct RideStatusCard: View {
    let ride: RideSummary
    let driver: User?
    let locationManager: LocationManager
    var onCancel: (() -> Void)?
    
    @State private var confirmCancel = false
    
    private var etaText: String {
        guard
            let driver,
            let riderCoord = locationManager.location
        else { return "--" }
        let driverCoord = CLLocationCoordinate2D(latitude: driver.location.latitude, longitude: driver.location.longitude)
        let eta = Self.etaMinutes(from: driverCoord, to: riderCoord)
        return "\(eta) min"
    }
    
    private var driverName: String {
        driver?.fullname ?? "Driver"
    }
    
    var body: some View {
        HStack {
            VStack(alignment: .leading, spacing: 4) {
                Text(driverName)
                    .font(.headline)
                Text("ETA: \(etaText)")
                    .font(.subheadline)
                    .foregroundColor(.secondary)
                Text(statusText)
                    .font(.caption)
                    .foregroundColor(.secondary)
                Text("Ride ID: \(ride.id)")
                    .font(.caption)
                    .foregroundColor(.secondary)
            }
            Spacer()
            Image(systemName: "car.fill")
                .foregroundColor(.blue)
        }
        .padding()
        .background(.thinMaterial, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
        .swipeActions(edge: .trailing, allowsFullSwipe: true) {
            if onCancel != nil {
                Button(role: .destructive) {
                    confirmCancel = true
                } label: {
                    Label("Cancel ride", systemImage: "xmark.circle")
                }
            }
        }
        .alert("You may not get refunded for cancellation! Continue?", isPresented: $confirmCancel) {
            Button("No", role: .cancel) {}
            Button("Yes", role: .destructive) { onCancel?() }
        }
    }
    
    private var statusText: String {
        ride.status.rawValue.capitalized
    }
    
    private static func etaMinutes(from a: CLLocationCoordinate2D, to b: CLLocationCoordinate2D) -> Int {
        let origin = CLLocation(latitude: a.latitude, longitude: a.longitude)
        let dest = CLLocation(latitude: b.latitude, longitude: b.longitude)
        let distance = origin.distance(from: dest)
        let seconds = distance / 15.6 // ~35 mph
        return max(1, Int(round(seconds / 60)))
    }
}
