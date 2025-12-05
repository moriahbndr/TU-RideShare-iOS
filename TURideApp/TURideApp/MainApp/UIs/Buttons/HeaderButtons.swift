//
//  Buttons.swift
//  TURideApp
//
//  Created by Anatole Dupuis on 11/9/25.
//

import SwiftUI



struct HeaderButtons : View {
    
    
    var body : some View {
        
        HStack{
            Button{
                
            } label : {
                
                Image(systemName: "user.circle").font(.title2).padding(10)
            }
           
            Button{
                
            } label : {
                
                Image(systemName: "info.circle").font(.title2).padding(10)
            }
        }
    }
    
}
