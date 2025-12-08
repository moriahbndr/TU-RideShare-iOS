import SwiftUI
import Combine

struct AnimatedSearchBar: View {
    let cancelAction: () -> Void
    
    @State private var progress: Double = 0.0
    @State private var direction: Double = 1.0
    private let timer = Timer.publish(every: 0.02, on: .main, in: .common).autoconnect()
    
    var body: some View {
        VStack(spacing: 12) {
            Text("Looking for a ride...")
                .font(.headline)
            ProgressView(value: progress, total: 1.0)
                .progressViewStyle(.linear)
                .tint(.yellow)
                .frame(height: 8)
            .onReceive(timer) { _ in
                let step = 0.01 * direction
                progress = max(0.0, min(1.0, progress + step))
                if progress >= 1.0 || progress <= 0.0 {
                    direction *= -1.0
                }
            }
            
            Button("Cancel search") {
                cancelAction()
            }
            .buttonStyle(.borderedProminent)
        }
        .padding()
        .background(.thinMaterial, in: RoundedRectangle(cornerRadius: 16, style: .continuous))
    }
}

#Preview {
    AnimatedSearchBar(cancelAction: {})
        .padding()
}
