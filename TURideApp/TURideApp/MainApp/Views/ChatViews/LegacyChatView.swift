//
//  ChatView.swift
//  TURideApp
//
//  Created by Moriah Bender on 11/20/25.
//

import SwiftUI

struct LegactChatView: View {
    
    var body: some View {
        NavigationStack {
            ChatListView()
                .navigationTitle("Messages")
        }
    }
}

#Preview {
    LegactChatView()
        .environmentObject(UserManager())
        .environmentObject(ChatManager())
}
