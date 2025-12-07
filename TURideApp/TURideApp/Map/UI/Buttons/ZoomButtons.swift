//
//  ZoomButtons.swift
//  TURideApp
//
//  Created by Anatole Dupuis on 11/9/25.
//

//
//  Buttons.swift
//  LocationTasks
//
//  Created by Anatole Dupuis on 11/9/25.
//

import SwiftUI
import MapKit

//------------------------------------------------------------------------------------------------------------
//-----------ZoomButtons--------------------------------------------------------------------------------------
//------------------------------------------------------------------------------------------------------------

struct ZoomButtons: View {
    @EnvironmentObject var locationManager: LocationManager
    @Binding var position: MapCameraPosition
    var onFitRide: (() -> Void)? = nil
   

    var body: some View {
        VStack(spacing: 8) {
           
           
            Button {
                if let onFitRide {
                    onFitRide()
                } else {
                    locationManager.zoomFar(_in: false)
                    if let loc = locationManager.location {
                        position = .camera(.init(centerCoordinate: loc, distance: locationManager.cameraDistance))
                    }
                }
            } label: {
                Image(systemName: "arrow.up.left.and.arrow.down.right").font(.title2).padding(10)
            }
            
            Button {
                locationManager.zoomFar(_in: true)
                if let loc = locationManager.location {
                    position = .camera(.init(centerCoordinate: loc, distance: locationManager.cameraDistance))
                    
                }
            } label: {
                if locationManager.cameraDistance >= 350 {
                    Image(systemName: "location").font(.title2).padding(10)
                }else {
                    Image(systemName: "location.fill").font(.title2).padding(10)
                }
            }
            
        }
        .padding(6)
        .background(.ultraThinMaterial, in: RoundedRectangle(cornerRadius: 12))
    }
    
}


