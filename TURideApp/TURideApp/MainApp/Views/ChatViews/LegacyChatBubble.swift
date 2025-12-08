//
//  ChatBubble.swift
//  TURideApp
//
//  Created by Anatole Dupuis on 11/9/25.
//

import SwiftUI

enum ChatStatus {
    case none
    case sending
    case sent
    case failed
}

struct LegactChatBubble: View {
    let text: String
    let isMe: Bool
    let status: ChatStatus
    let showStatus: Bool
    var onRetry: (() -> Void)?
    var onDelete: (() -> Void)?
    
    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            if showStatus {
                Text(statusLabel)
                    .font(.caption2)
                    .foregroundColor(status == .failed ? .red : .secondary)
                    .frame(maxWidth: .infinity, alignment: isMe ? .trailing : .leading)
            }
            HStack(alignment: .center, spacing: 6) {
                if isMe { Spacer(minLength: 8) }
                
                if status == .failed {
                    Menu {
                        Button("Resend", action: { onRetry?() })
                        Button("Delete", role: .destructive, action: { onDelete?() })
                    } label: {
                        Image(systemName: "exclamationmark.triangle.fill")
                            .foregroundColor(.red)
                            .padding(6)
                    }
                }
                
                Text(text)
                    .padding(10)
                    .background(bubbleColor)
                    .foregroundColor(textColor)
                    .cornerRadius(12)

                if !isMe { Spacer(minLength: 8) }
            }
            .frame(maxWidth: .infinity, alignment: isMe ? .trailing : .leading)
        }
        .padding(.vertical, 4)
    }
    
    private var bubbleColor: Color {
        if status == .failed { return Color.red.opacity(0.9) }
        return isMe ? Color.yellow : Color.gray.opacity(0.2)
    }
    
    private var textColor: Color {
        if status == .failed { return .white }
        return isMe ? .black : .primary
    }
    
    private var statusLabel: String {
        switch status {
        case .none: return ""
        case .sending: return "sending"
        case .sent: return "sent"
        case .failed: return "failed to send"
        }
    }
}

#Preview {
    VStack {
        LegactChatBubble(text: "Sample outgoing", isMe: true, status: .sent, showStatus: true)
        LegactChatBubble(text: "Sample incoming", isMe: false, status: .none, showStatus: false)
        LegactChatBubble(text: "Failed message", isMe: true, status: .failed, showStatus: true)
    }
    .padding()
}
