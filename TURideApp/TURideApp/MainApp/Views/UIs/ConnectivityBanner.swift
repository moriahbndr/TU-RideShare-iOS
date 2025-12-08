//
//  ConnectivityBanner.swift
//  TURideApp
//
//  Created by Anatole Dupuis on 2/11/25.
//

import SwiftUI

struct ConnectivityBanner: View {
    var body: some View {
        HStack(spacing: 10) {
            Image(systemName: "wifi.exclamationmark")
                .foregroundColor(.white)
            VStack(alignment: .leading, spacing: 2) {
                Text("No connection to server")
                    .font(.subheadline).bold()
                    .foregroundColor(.white)
                Text("Some features may be unavailable.")
                    .font(.caption)
                    .foregroundColor(.white.opacity(0.9))
            }
            Spacer()
        }
        .padding()
        .background(Color.red.opacity(0.9))
    }
}

#Preview {
    ConnectivityBanner()
}
