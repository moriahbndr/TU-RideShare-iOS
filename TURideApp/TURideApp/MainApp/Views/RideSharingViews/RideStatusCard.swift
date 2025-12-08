import SwiftUI
import CoreLocation

struct RideStatusCard: View {
    let ride: RideSummary
    let peer: User?
    let locationManager: LocationManager
    let fallbackName: String
    var onCancel: (() -> Void)?
    var onMessage: (() -> Void)?
    var overrideCancelVisibility: Binding<Bool>?
    
    @State private var confirmCancel = false
    @State private var showCancelDropdown = false
    
    private var etaText: String {
        guard let riderCoord = locationManager.location else { return "--" }
        let origin = CLLocationCoordinate2D(latitude: riderCoord.latitude, longitude: riderCoord.longitude)
        let destination = peer?.coordinate ?? CLLocationCoordinate2D(latitude: ride.pickup.latitude, longitude: ride.pickup.longitude)
        let eta = Self.etaMinutes(from: origin, to: destination)
        return "\(eta) min"
    }
    
    private var peerName: String {
        peer?.fullname ?? fallbackName
    }
    
    var body: some View {
        HStack {
            VStack(alignment: .leading, spacing: 4) {
                Text(peerName)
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
        .overlay(alignment: .bottom) {
            let cancelVisible = overrideCancelVisibility?.wrappedValue ?? showCancelDropdown
            if cancelVisible, onCancel != nil {
                Button(role: .destructive) {
                    confirmCancel = true
                } label: {
                    Label("Cancel ride", systemImage: "xmark.circle")
                        .font(.footnote)
                        .padding(.vertical, 6)
                        .padding(.horizontal, 10)
                        .background(.ultraThinMaterial, in: Capsule())
                }
                .padding(.bottom, -10)
                .padding(.leading, 0)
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

struct RideStatusCard_Previews: PreviewProvider {
    struct PreviewContainer: View {
        @State private var showCancelOverlay = true
        var body: some View {
            let manager: LocationManager = {
                let m = LocationManager()
                m.location = CLLocationCoordinate2D(latitude: 39.0, longitude: -76.6)
                return m
            }()
            let ride = RideSummary(
                id: 1,
                riderId: 1,
                sharerId: 2,
                pickup: .init(longitude: -76.6, latitude: 39.3),
                destination: .init(longitude: -76.55, latitude: 39.28),
                price: 0,
                status: .offered,
                createdAt: Date(),
                updatedAt: Date()
            )
            let peer = User(
                id: 1,
                fName: "Preview",
                lName: "Rider",
                tuId: "0000000",
                password: nil,
                isSharing: false,
                verified: true,
                location: .init(longitude: -76.6, latitude: 39.3),
                userType: .RIDER,
                profileImage: nil,
                persistedPassword: nil
            )
            VStack(alignment: .leading, spacing: 8) {
                RideStatusCard(
                    ride: ride,
                    peer: peer,
                    locationManager: manager,
                    fallbackName: "No peer",
                    onCancel: {},
                    overrideCancelVisibility: $showCancelOverlay
                )
                Toggle("Show cancel action", isOn: $showCancelOverlay)
                    .toggleStyle(.button)
            }
            .padding()
        }
    }

    static var previews: some View {
        PreviewContainer()
            .previewLayout(.sizeThatFits)
    }
}
