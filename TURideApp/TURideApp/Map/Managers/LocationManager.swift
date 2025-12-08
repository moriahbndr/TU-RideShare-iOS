
//
//  LocationManager.swift
//  LocationTasks
//
//  Created by Anatole Dupuis on 11/9/25.
//

import SwiftUI
import MapKit
import CoreLocation
import CoreLocationUI
import Combine

class LocationManager: NSObject, ObservableObject, CLLocationManagerDelegate {
    
    let manager = CLLocationManager()
    private let geocoder = CLGeocoder()
    
    @Published var location: CLLocationCoordinate2D?
    @Published var cameraDistance: CLLocationDistance = 5_000 // 5 km
    
    
    override init() {
        super.init()
        manager.delegate = self
        manager.desiredAccuracy = kCLLocationAccuracyBest
        manager.requestWhenInUseAuthorization()
    }
    
    func requestLocation() {
        manager.requestLocation()
        startContinuousUpdatesIfAuthorized()
    }
    
    func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) {
        switch manager.authorizationStatus {
        case .authorizedWhenInUse:
            // Upgrade to Always if needed
            manager.requestAlwaysAuthorization()
            manager.requestLocation()
            startContinuousUpdatesIfAuthorized()
        case .authorizedAlways:
            manager.requestLocation()
            startContinuousUpdatesIfAuthorized()
        case .denied, .restricted, .notDetermined:
            break
        @unknown default:
            break
        }
    }

    
    func startBackgroundLocationUpdatesIfAllowed() {
        guard manager.authorizationStatus == .authorizedAlways else { return }
        manager.allowsBackgroundLocationUpdates = true
        manager.pausesLocationUpdatesAutomatically = false
        manager.startUpdatingLocation()
    }
    
    private func startContinuousUpdatesIfAuthorized() {
        let status = manager.authorizationStatus
        guard status == .authorizedAlways || status == .authorizedWhenInUse else { return }
        manager.startUpdatingLocation()
    }
    
    func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        guard let location = locations.first else { return }
        self.location = location.coordinate
        print(location.coordinate.latitude)
        print(location.coordinate.longitude)
    }
    
    func locationManager(_ manager: CLLocationManager, didFailWithError error: Error) {
        print(error)
    }
    
   
    
    func zoomFar(_in: Bool){
        let farOut: CLLocationDistance = 50_000
        let focused: CLLocationDistance = 200
        let amountGrown : CLLocationDistance =  cameraDistance/(farOut*1.5)
       
        if _in {
            cameraDistance = focused
        } else {
            cameraDistance = farOut*amountGrown + cameraDistance
        }
    }
    
}
