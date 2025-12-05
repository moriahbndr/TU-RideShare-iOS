//
//  ServerHealthIndicator.swift
//  TURideApp
//
//  Created by Anatole Dupuis on 12/5/25.
//

import SwiftUI
import Combine

struct ServerHealthIndicator: View {
    @EnvironmentObject var userManager: UserManager
    @State private var isHealthy: Bool = false
    @State private var cancellable: AnyCancellable?

    var body: some View {
        Circle()
            .fill(isHealthy ? Color.green : Color.red)
            .frame(width: 12, height: 12)
            .overlay(
                Circle().stroke(Color.primary.opacity(0.2), lineWidth: 1)
            )
            .accessibilityLabel(isHealthy ? "Server healthy" : "Server unavailable")
            .onAppear {
                // Immediate check on appear
                Task { @MainActor in
                    isHealthy = await userManager.checkServerHealth()
                }
                // Set up a timer to check every 3 seconds
                let timer = Timer.publish(every: 3.0, on: .main, in: .common).autoconnect()
                cancellable = timer.sink { _ in
                    Task { @MainActor in
                        isHealthy = await userManager.checkServerHealth()
                    }
                }
            }
            .onDisappear {
                cancellable?.cancel()
                cancellable = nil
            }
    }
}

#Preview {
    ServerHealthIndicator()
        .environmentObject(UserManager())
        .padding()
}
