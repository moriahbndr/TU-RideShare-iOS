//
//  EventCardView.swift
//  TURideApp
//
//  Created by Anatole Dupuis on 2025-12-07.
//

import SwiftUI
import UIKit

struct EventCardView: View {
    let title: String
    let dateText: String
    let locationText: String
    let coordinateText: String?
    let isPast: Bool
    let isDimmed: Bool
    let isLoading: Bool
    let actionTitle: String?
    let actionDisabled: Bool
    let action: (() -> Void)?

    var body: some View {
        VStack(spacing: 10) {
            HStack(alignment: .top) {
                VStack(alignment: .leading, spacing: 6) {
                    Text(title)
                        .font(.headline)
                        .foregroundColor(isPast ? .secondary : .primary)
                    Text(dateText)
                        .font(.footnote)
                        .foregroundColor(.secondary)
                }
                Spacer()
                if isPast {
                    Text("Ended")
                        .font(.caption)
                        .foregroundColor(.secondary)
                        .padding(6)
                        .background(.ultraThinMaterial, in: RoundedRectangle(cornerRadius: 8))
                } else if isLoading {
                    ProgressView()
                        .controlSize(.small)
                } else if let actionTitle, let action {
                    Button(actionTitle, action: action)
                        .buttonStyle(.borderedProminent)
                        .disabled(actionDisabled)
                }
            }

            VStack(alignment: .leading, spacing: 4) {
                HStack(spacing: 4) {
                    Image(systemName: "mappin.and.ellipse")
                    Text(locationText)
                        .font(.subheadline)
                        .foregroundColor(.secondary)
                }
                if let coordinateText {
                    HStack(spacing: 4) {
                        Image(systemName: "location.fill")
                            .foregroundColor(.secondary)
                            .font(.system(size: 10))
                        Text(coordinateText)
                            .font(.caption2)
                            .foregroundColor(.secondary)
                    }
                }
            }
        }
        .padding(14)
        .background(
            RoundedRectangle(cornerRadius: 14, style: .continuous)
                .fill(Color(uiColor: .secondarySystemBackground))
                .shadow(color: Color.black.opacity(0.05), radius: 4, x: 0, y: 2)
        )
        .padding(.horizontal, 12)
        .padding(.vertical, 6)
        .opacity(isDimmed ? 0.8 : 1.0)
        .scaleEffect(isDimmed ? 0.97 : 1.0)
        .animation(.spring(response: 0.4, dampingFraction: 0.75), value: isDimmed)
    }
}

struct EventCardView_Previews: PreviewProvider {
    static var previews: some View {
        VStack {
            EventCardView(
                title: "Sample Event",
                dateText: "Dec 7 • 5:30 PM",
                locationText: "SECU Arena",
                coordinateText: "39.3471, -76.6205",
                isPast: false,
                isDimmed: false,
                isLoading: false,
                actionTitle: "Get a ride",
                actionDisabled: false,
                action: { }
            )
            EventCardView(
                title: "Finished Event",
                dateText: "Dec 6 • 3:00 PM",
                locationText: "Towson University",
                coordinateText: nil,
                isPast: true,
                isDimmed: true,
                isLoading: false,
                actionTitle: nil,
                actionDisabled: true,
                action: nil
            )
        }
        .padding()
        .background(Color(.systemBackground))
        .previewLayout(.sizeThatFits)
    }
}
