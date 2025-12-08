//
//  ChatView.swift
//  TURideApp
//
//  Created by Moriah Bender on 11/20/25.
//

import SwiftUI

struct LegacyChatView: View {
    
    var body: some View {
        NavigationStack {
            ChatListView()
                .navigationTitle("Messages")
        }
    }
}

#Preview {
    LegacyChatView()
        .environmentObject(UserManager())
        .environmentObject(ChatManager())
}
