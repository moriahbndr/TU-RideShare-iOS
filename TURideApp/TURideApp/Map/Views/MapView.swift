//
//  MapView.swift
//  TURideApp
//
//  Created by Anatole Dupuis on 11/9/25.
//

import SwiftUI
import CoreLocation
import MapKit

struct MapView : View {
    
    @EnvironmentObject var locationManager: LocationManager
    @EnvironmentObject var userManager: UserManager
    
    @Binding var position: MapCameraPosition
    private var isFar: Bool {
        locationManager.cameraDistance > 250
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

            ForEach(userManager.users) { user in
                Annotation("driver", coordinate: user.coordinate) {
                    Image(systemName: "car.fill")
                        .foregroundColor(.green)
                        .padding(4)
                        .background(.thinMaterial, in: Circle())
                }
            }
        }
    }
}

    
    


struct MapRoot: View{
    
    @StateObject var locationManager = LocationManager()
    @State var position: MapCameraPosition = .automatic
    @StateObject var userManger = UserManager()
    
    var body: some View{
        ZStack{
            if locationManager.location != nil {
                
                ZStack{
                    MapView(position: $position).environmentObject(locationManager).environmentObject(userManger)
                    ZoomButtons(position: $position).frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topTrailing).padding()
                }.environmentObject(locationManager).cornerRadius(15)
                
            }else {
                Text("please enable location services")
            }
        }.padding()
       
        .onAppear {
            locationManager.requestLocation()
        }
    }
}

#Preview {
    MapRoot()
    
}
