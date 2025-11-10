//
//  MapView.swift
//  TURideApp
//
//  Created by Anatole Dupuis on 11/9/25.
//

import SwiftUI
import CoreLocation
import MapKit

struct Map : View {
    
    @ObservedObject var locationManager: LocationManager
    @State private var position: MapCameraPosition = .automatic
    
    
    var body: some View{
        
        
        
        
        
        Map(position: $position){
            
        }
    }
    
    
    
}

#Preview {
    Map(locationManager: LocationManager())
    
}
