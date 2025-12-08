//
//  MapView.swift
//  TURideApp
//
//  Created by Anatole Dupuis on 11/9/25.
//

import SwiftUI
import CoreLocation
import MapKit
import Combine

struct MapView : View {
    
    @EnvironmentObject var locationManager: LocationManager
    @EnvironmentObject var userManager: UserManager
    @EnvironmentObject var rideManager: RideManager
    
    @Binding var position: MapCameraPosition
    @Binding var destination: CLLocationCoordinate2D?
    var isRiderMode: Bool
    
    private let annotationRadius: CLLocationDistance = 5_000
    private var isFar: Bool {
        locationManager.cameraDistance > 250
    }
    private var userLocation: CLLocation? {
        guard let coord = locationManager.location else { return nil }
        return CLLocation(latitude: coord.latitude, longitude: coord.longitude)
    }
    private var busySharers: Set<Int> {
        rideManager.metrics(near: locationManager.location).busySharers
    }
    
    private var activeDriver: User? {
        guard let currentRide = rideManager.currentRide else { return nil }
        return userManager.users.first(where: { $0.id == currentRide.sharerId })
    }
    
    private var nearbySharers: [User] {
        // Rider mode: show assigned driver or nearby sharers.
        if let driver = activeDriver, isRiderMode {
            return [driver]
        }
        if !isRiderMode {
            // Driver mode: show riders awaiting pickup if assigned
            if let currentRide = rideManager.currentRide,
               currentRide.status == .accepted || currentRide.status == .searching || currentRide.status == .offered {
                if let rider = userManager.users.first(where: { $0.id == currentRide.riderId }) {
                    return [rider]
                }
            }
            return []
        }
        let availableSharers: [User] = userManager.users.filter { user in
            let isNotMe = user.id != userManager.currentUser.user?.id
            let notBusy = !busySharers.contains(user.id)
            return user.isSharing && isNotMe && notBusy
        }
        guard let origin = userLocation else { return availableSharers }
        return availableSharers.filter { sharer in
            let point = CLLocation(latitude: sharer.location.latitude, longitude: sharer.location.longitude)
            let distance = point.distance(from: origin)
            return distance <= annotationRadius
        }
    }

    private func distanceText(for user: User) -> String? {
        guard let current = locationManager.location else { return nil }
        let currentLocation = CLLocation(latitude: current.latitude, longitude: current.longitude)
        let targetLocation = CLLocation(latitude: user.location.latitude, longitude: user.location.longitude)
        let meters = currentLocation.distance(from: targetLocation)
        if meters >= 1_000 {
            return String(format: "%.1f km", meters / 1_000)
        } else {
            return "\(Int(round(meters))) m"
        }
    }

    private var destinationLabel: String {
        guard let ride = rideManager.currentRide else { return "Destination" }
        if !isRiderMode {
            let pickupStatuses: Set<RideStatus> = [.searching, .offered, .accepted]
            if pickupStatuses.contains(ride.status) {
                return "Pickup spot"
            }
            return "Drop-off"
        }
        return "Destination"
    }

    var body: some View{
        
        Map(position: $position){
            Annotation("you", coordinate: CLLocationCoordinate2D(
                latitude: locationManager.location?.latitude ?? 0,
                longitude: locationManager.location?.longitude ?? 0
            )) {
                Image(systemName: isFar ? "person.circle.fill" : "person.fill")
                    .resizable()
                    .scaleEffect(isFar ? 1.0 : 1.5)
                    .foregroundColor(Color.blue)
                    .padding()
                    .foregroundStyle(.white)
            }

        ForEach(nearbySharers) { user in
            Annotation("", coordinate: user.coordinate) {
                if isRiderMode {
                    Image(systemName: "car.circle.fill")
                        .foregroundColor(.yellow)
                        .padding(4)
                        .background(.thinMaterial, in: Circle())
                } else {
                    DriverTargetAnnotation(
                        user: user,
                        distanceText: distanceText(for: user)
                    )
                }
            }
        }
            
            if let destination {
                let label = destinationLabel
                Annotation(label, coordinate: destination) {
                    VStack(spacing: 4) {
                        Image(systemName: "mappin.and.ellipse")
                            .foregroundColor(.red)
                            .padding(4)
                            .background(.thinMaterial, in: Circle())
                        Text(label)
                            .font(.caption2)
                            .foregroundColor(.secondary)
                    }
                }
            }
            
        }
    }
}

private struct DriverTargetAnnotation: View {
    let user: User
    let distanceText: String?
    @State private var pulse = false

    var body: some View {
        VStack(spacing: 4) {
            ZStack {
                Circle()
                    .fill(Color.yellow.opacity(0.25))
                    .scaleEffect(pulse ? 1.4 : 0.8)
                    .opacity(pulse ? 0 : 1)
                    .animation(.easeOut(duration: 1.2).repeatForever(autoreverses: false), value: pulse)

                Circle()
                    .stroke(Color.yellow.opacity(0.9), lineWidth: 2)
                    .frame(width: 42, height: 42)

                Image(systemName: "person.circle.fill")
                    .resizable()
                    .frame(width: 34, height: 34)
                    .foregroundColor(.yellow)
                    .padding(4)
                    .background(.thinMaterial, in: Circle())
            }
            .frame(width: 58, height: 58)
            .contentShape(Rectangle())

            if let distanceText {
                Text(distanceText)
                    .font(.caption2)
                    .foregroundColor(.secondary)
            }
        }
        .onAppear {
            pulse = true
        }
    }
}

    
    


struct MapRoot: View{
    
    @EnvironmentObject var userManager: UserManager
    @EnvironmentObject var rideManager: RideManager
    @EnvironmentObject var locationManager: LocationManager
    @Binding var shareMode: Bool
    @State var position: MapCameraPosition = .automatic
    @State private var destination: CLLocationCoordinate2D?
    @State private var timer = Timer.publish(every: 1, on: .main, in: .common).autoconnect()
    @State private var isPolling = false
    
    private var isRiderMode: Bool { !shareMode }
    
    var body: some View{
        ZStack{
            if locationManager.location != nil {
                
                ZStack{
                    MapView(position: $position, destination: $destination, isRiderMode: isRiderMode)
                        .environmentObject(locationManager)
                        .environmentObject(userManager)
                        .environmentObject(rideManager)
                    let fitAction: (() -> Void)? = rideManager.currentRide != nil ? { fitRide() } : nil
                    ZoomButtons(position: $position, onFitRide: fitAction)
                        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topTrailing).padding()
                }.environmentObject(locationManager).cornerRadius(15)
                
            }else {
                Text("please enable location services")
            }
        }.padding()
       
        .onAppear {
            locationManager.requestLocation()
            userManager.pullUsers()
        }
        .onReceive(timer) { _ in
            guard isRiderMode else { return }
            Task { await refreshSharers() }
        }
        .onChange(of: shareMode) { _, _ in
            // Refresh once when switching into rider mode
            if isRiderMode {
                Task { await refreshSharers(force: true) }
            }
        }
        .onReceive(locationManager.$location.compactMap { $0 }) { coord in
            guard let current = userManager.currentUser.user else { return }
            Task {
                try? await userManager.updateLocation(
                    id: current.id,
                    coordinate: Coordinate(longitude: coord.longitude, latitude: coord.latitude)
                )
            }
        }
        .onChange(of: rideManager.currentRide?.destination.latitude) { _, _ in
            updateDestinationBinding()
            fitRide()
        }
        .onChange(of: rideManager.currentRide?.id) { _, _ in
            updateDestinationBinding()
            fitRide()
        }
        .onChange(of: rideManager.currentRide?.status) { _, _ in
            fitRide()
        }
    }
    
    @Sendable
    private func refreshSharers(force: Bool = false) async {
        if isPolling && !force { return }
        isPolling = true
        defer { isPolling = false }
        do {
            let fetched = try await userManager.fetchUsers(verified: true, sharing: true)
            await MainActor.run {
                userManager.users = fetched
            }
        } catch {
            await MainActor.run {
                userManager.error = error.localizedDescription
            }
        }
    }
    
    private func updateDestinationBinding() {
        if let dest = rideManager.currentRide?.destination {
            destination = CLLocationCoordinate2D(latitude: dest.latitude, longitude: dest.longitude)
        } else {
            destination = nil
        }
    }
    
    private func fitRide() {
        guard let ride = rideManager.currentRide else { return }
        var minLat: Double?
        var maxLat: Double?
        var minLon: Double?
        var maxLon: Double?
        
        func add(_ coord: CLLocationCoordinate2D) {
            minLat = minLat.map { min($0, coord.latitude) } ?? coord.latitude
            maxLat = maxLat.map { max($0, coord.latitude) } ?? coord.latitude
            minLon = minLon.map { min($0, coord.longitude) } ?? coord.longitude
            maxLon = maxLon.map { max($0, coord.longitude) } ?? coord.longitude
        }
        
        if let userLoc = locationManager.location {
            add(userLoc)
        }
        if isRiderMode, let driver = userManager.users.first(where: { $0.id == ride.sharerId }) {
            add(driver.coordinate)
        }
        if !isRiderMode, let rider = userManager.users.first(where: { $0.id == ride.riderId }) {
            add(rider.coordinate)
        }
        add(CLLocationCoordinate2D(latitude: ride.destination.latitude, longitude: ride.destination.longitude))
        
        guard let minLat, let maxLat, let minLon, let maxLon else { return }
        let latDelta = max((maxLat - minLat) * 1.8, 0.01)
        let lonDelta = max((maxLon - minLon) * 1.8, 0.01)
        let span = MKCoordinateSpan(latitudeDelta: latDelta, longitudeDelta: lonDelta)
        let center = CLLocationCoordinate2D(latitude: (minLat + maxLat) / 2,
                                            longitude: (minLon + maxLon) / 2)
        position = .region(.init(center: center, span: span))
    }
}

#Preview {
    MapRoot(shareMode: .constant(false))
        .environmentObject(UserManager())
        .environmentObject(LocationManager())
        .environmentObject(RideManager())
    
}
