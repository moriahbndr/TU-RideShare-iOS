//
//  ChatView.swift
//  TURideApp
//
//  Created by Moriah Bender on 11/20/25.
//

import SwiftUI

struct ChatView: View {
    
    var body: some View {
        NavigationStack {
            ChatListView()
                .navigationTitle("Messages")
        }
    }
}

#Preview {
    ChatView()
        .environmentObject(UserManager())
        .environmentObject(ChatManager())
}
