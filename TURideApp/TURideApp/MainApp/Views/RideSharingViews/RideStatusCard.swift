import SwiftUI
import CoreLocation

struct RideStatusCard: View {
    let ride: RideSummary
    let driver: User?
    let locationManager: LocationManager
    var onCancel: (() -> Void)?
    var onMessage: (() -> Void)?
    
    @State private var confirmCancel = false
    @State private var showCancelDropdown = false
    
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
            VStack(spacing: 10) {
                Button {
                    onMessage?()
                } label: {
                    Image(systemName: "bubble.left.and.bubble.right.fill")
                        .padding(6)
                        .background(Circle().fill(Color.blue.opacity(0.15)))
                }
                Button {
                    // placeholder for possible other actions
                } label: {
                    Image(systemName: "car.fill")
                        .foregroundColor(.blue)
                }
                .buttonStyle(.plain)
            }
        }
        .padding()
        .background(.thinMaterial, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
        .swipeActions(edge: .trailing, allowsFullSwipe: false) {
            if onCancel != nil {
                Button(role: .destructive) {
                    confirmCancel = true
                } label: {
                    Label("Cancel ride", systemImage: "xmark.circle")
                }
            }
        }
        .simultaneousGesture(
            LongPressGesture(minimumDuration: 0.35).onEnded { _ in
                withAnimation(.spring(response: 0.3, dampingFraction: 0.7)) {
                    showCancelDropdown.toggle()
                }
            }
        )
        .overlay(alignment: .bottomTrailing) {
            if showCancelDropdown, onCancel != nil {
                Button(role: .destructive) {
                    confirmCancel = true
                } label: {
                    Label("Cancel ride", systemImage: "xmark.circle")
                        .font(.footnote)
                        .padding(.vertical, 6)
                        .padding(.horizontal, 10)
                        .background(.ultraThinMaterial, in: Capsule())
                }
                .padding(.trailing, 8)
                .padding(.bottom, 6)
                .transition(.move(edge: .bottom).combined(with: .opacity))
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
