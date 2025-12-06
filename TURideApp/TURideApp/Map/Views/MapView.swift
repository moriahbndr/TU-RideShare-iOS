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
        let availableSharers = userManager.users.filter { user in
            user.isSharing &&
            user.id != userManager.currentUser.user?.id &&
            !busySharers.contains(user.id)
        }
        guard let origin = userLocation else { return availableSharers }
        return availableSharers.filter { sharer in
            let point = CLLocation(latitude: sharer.location.latitude, longitude: sharer.location.longitude)
            return point.distance(from: origin) <= annotationRadius
        }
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
                    Image(systemName: isRiderMode ? "car.circle.fill" : "person.circle.fill")
                        .foregroundColor(.yellow)
                        .padding(4)
                        .background(.thinMaterial, in: Circle())
                }
            }
            
            if let destination {
                Annotation("destination", coordinate: destination) {
                    Image(systemName: "mappin.and.ellipse")
                        .foregroundColor(.red)
                        .padding(4)
                        .background(.thinMaterial, in: Circle())
                }
            }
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
    
    private func updateCameraToFitUserAndDestination() {
        guard let userCoord = locationManager.location, let dest = destination else { return }
        let minLat = min(userCoord.latitude, dest.latitude)
        let maxLat = max(userCoord.latitude, dest.latitude)
        let minLon = min(userCoord.longitude, dest.longitude)
        let maxLon = max(userCoord.longitude, dest.longitude)
        let span = MKCoordinateSpan(latitudeDelta: max((maxLat - minLat) * 1.8, 0.01),
                                    longitudeDelta: max((maxLon - minLon) * 1.8, 0.01))
        let center = CLLocationCoordinate2D(latitude: (minLat + maxLat) / 2,
                                            longitude: (minLon + maxLon) / 2)
        position = .region(.init(center: center, span: span))
    }
    
    private var isRiderMode: Bool { !shareMode }
    
    var body: some View{
        ZStack{
            if locationManager.location != nil {
                
                ZStack{
                    MapView(position: $position, destination: $destination, isRiderMode: isRiderMode)
                        .environmentObject(locationManager)
                        .environmentObject(userManager)
                        .environmentObject(rideManager)
                    ZoomButtons(position: $position).frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topTrailing).padding()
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
        .onReceive(Just(destination)) { _ in
            updateCameraToFitUserAndDestination()
        }
        .onChange(of: rideManager.currentRide?.destination.latitude) { _, _ in
            if let dest = rideManager.currentRide?.destination {
                destination = CLLocationCoordinate2D(latitude: dest.latitude, longitude: dest.longitude)
                updateCameraToFitUserAndDestination()
            } else {
                destination = nil
            }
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
}

#Preview {
    MapRoot(shareMode: .constant(false))
        .environmentObject(UserManager())
        .environmentObject(LocationManager())
        .environmentObject(RideManager())
    
}
