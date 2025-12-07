import SwiftUI

struct ChatBubble: View {
    let message: Message
    let currentUserId: Int
    
    private var isMine: Bool { message.senderId == currentUserId }
    
    var body: some View {
        HStack {
            if isMine { Spacer() }
            
            Text(message.message)
                .padding(10)
                .background(isMine ? Color.blue : Color.gray.opacity(0.2))
                .foregroundColor(isMine ? .white : .black)
                .cornerRadius(12)
                .frame(maxWidth: .infinity, alignment: isMine ? .trailing : .leading)
            
            if !isMine { Spacer() }
        }
        .padding(.vertical, 2)
    }
}
