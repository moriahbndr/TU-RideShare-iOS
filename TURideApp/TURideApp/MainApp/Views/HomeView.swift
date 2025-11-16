//
//  HomeView.swift
//  TURideApp
//
//  Created by Jumoke Omoshebi on 11/12/25.
//
import SwiftUI
import Combine

struct HomeView: View {
    @EnvironmentObject var session: AppViewModel
    @StateObject private var viewModel: HomeViewModel
    
    var body: some View {
        NavigationStack {
            List{
                Section ("Requests"){
                    if viewModel.rideRequests.isEmpty {
                        Text("No ride requests yet.")
                            .foregroundStyle(.secondary)
                    } else {
                        ForEach(viewModel.rideRequests){ request in
                            RideRequestRow(request: request)
                        }
                    }
                }
                Section("Chats"){
                    if viewModel.chatThreads.isEmpty{
                        Text ("No chats yet.")
                            .foregroundStyle(.secondary)
                    } else {
                        ForEach(viewModel.chatThreads){ chat in
                            ChatThreadRow(thread: chat)
                        }
                    }
                }
            }
            .listStyle(.insetGrouped)
            .navigationTitle("Home")
            .toolbar {
                ToolbarItem{
                    Button{
                        
                    } label: {
                        Image(systemName: "plus.circle.fill")
                    }
                }
            }
        }
    }
}
struct RideRequestRow: View {
    let request: RideRequest
    var body: some View {
        VStack{
            Text("\(request.from) -> \(request.to)")
                .font(.headline)
            Text(request.when, style: .time)
                .font(.subheadline)
                .foregroundStyle(.secondary)
            Text(request.status.capitalized)
                .font(.caption)
                .padding()
                .background(
                    Capsule()
                        .fill(colorForStatus().opacity(0.5))
                )
        }
    }
    
    
    private func colorForStatus() -> Color {
        switch request.status.lowercased(){
        case "accepted":
            return .green
        case "completed":
            return .blue
        default:
            return .orange
        }
    }
}
        
struct ChatThreadRow: View {
    let thread:ChatThread
    
    var body: some View {
        HStack {
            VStack{
                Text(thread.participants.joined(separator: ", "))
                    .font(.headline)
                Text(thread.lastMsg)
                    .lineLimit(1)
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
            }
            Spacer()
            if thread.unreadCount > 0 {
                Text("\(thread.unreadCount)")
                    .font(.caption2).bold()
                    .padding(6)
                    .background(Circle().fill(Color.red))
                    .foregroundStyle(.white)
            }
        }
    }
}

