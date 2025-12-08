//
//  EventRideRequestSheet.swift
//  TURideApp
//
//  Created by Anatole Dupuis on 12/07/25.
//

import SwiftUI
import UIKit

struct EventRideRequestSheet: View {
    let title: String
    let location: String
    let dateText: String
    let destination: Coordinate
    let onSubmit: (_ isDriver: Bool, _ notes: String, _ destination: Coordinate) async -> Void

    @State private var isDriver: Bool = false
    @State private var notes: String = ""
    @State private var isSubmitting: Bool = false
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(spacing: 24) {
            Capsule()
                .fill(Color.secondary.opacity(0.5))
                .frame(width: 60, height: 6)

            VStack(spacing: 8) {
                Text(title)
                    .font(.title3)
                    .fontWeight(.semibold)
                Text(location)
                    .font(.subheadline)
                    .foregroundColor(.secondary)
                Text(dateText)
                    .font(.caption)
                    .foregroundColor(.secondary)
            }

            Toggle("I can drive", isOn: $isDriver)
                .toggleStyle(.switch)

            TextEditor(text: $notes)
                .frame(minHeight: 120)
                .overlay(
                    RoundedRectangle(cornerRadius: 12)
                        .strokeBorder(Color.secondary.opacity(0.3))
                )
                .padding(.horizontal, -4)
                .padding(.vertical, 4)
                .background(Color.clear)
                .overlay(alignment: .topLeading) {
                    if notes.isEmpty {
                        Text("Notes for your driver/rider")
                            .foregroundColor(.secondary)
                            .padding(8)
                    }
                }

            HStack(spacing: 12) {
                Button("Cancel") {
                    dismiss()
                }
                .buttonStyle(.bordered)

                Button {
                    Task {
                        await submit()
                    }
                } label: {
                    if isSubmitting {
                        ProgressView()
                            .progressViewStyle(.circular)
                    } else {
                        Text(isDriver ? "Start offering" : "Confirm ride")
                    }
                }
                .buttonStyle(.borderedProminent)
                .disabled(isSubmitting)
            }
        }
        .padding()
        .background(
            RoundedRectangle(cornerRadius: 20, style: .continuous)
                .fill(Color(UIColor.systemBackground).opacity(0.92))
                .shadow(radius: 10, x: 0, y: 5)
        )
        .padding()
        .presentationDetents([.fraction(0.55)])
        .presentationBackground(.ultraThinMaterial)
    }

    private func submit() async {
        guard !isSubmitting else { return }
        isSubmitting = true
        await onSubmit(isDriver, notes, destination)
        isSubmitting = false
        dismiss()
    }
}

struct EventRideRequestSheet_Previews: PreviewProvider {
    static var previews: some View {
        EventRideRequestSheet(
            title: "Freshman Welcome",
            location: "Towson University",
            dateText: "Dec 8 • 5:00 PM",
            destination: .init(longitude: -76.6205, latitude: 39.3471),
            onSubmit: { _, _, _ in }
        )
        .previewLayout(.sizeThatFits)
    }
}
