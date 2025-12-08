//
//  EventListSection.swift
//  TURideApp
//
//  Created by Anatole Dupuis on 2025-12-07.
//

import SwiftUI

enum EventListFilter: String, CaseIterable, Identifiable {
    case all = "All"
    case featured = "Featured"
    case past = "Past"

    var id: String { rawValue }
    var label: String { rawValue }
}

struct EventListSection: View {
    let featuredEvents: [TUEvent]
    let officialEvents: [OfficialEvent]
    @Binding var filter: EventListFilter
    let selectedEventId: Int?
    let launchingEventId: Int?
    let isRideActive: Bool
    let isLoading: Bool
    let error: String?
    let onFeaturedRequest: (TUEvent) -> Void
    let onOfficialRequest: (OfficialEvent) -> Void

    var body: some View {
        Section(header: header) {
            switch filter {
            case .featured:
                ForEach(featuredEvents) { event in
                    EventCardView(
                        title: event.title,
                        dateText: event.dateString,
                        locationText: event.location,
                        coordinateText: nil,
                        isPast: false,
                        isDimmed: false,
                        isLoading: false,
                        actionTitle: "Request ride",
                        actionDisabled: false,
                        action: { onFeaturedRequest(event) }
                    )
                    .listRowInsets(.init())
                    .listRowSeparator(.hidden)
                    .listRowBackground(Color.clear)
                }
            case .all, .past:
                if isLoading {
                    HStack {
                        Spacer()
                        ProgressView("Loading official events…")
                        Spacer()
                    }
                    .padding(.vertical, 12)
                } else if let error {
                    Text(error)
                        .font(.footnote)
                        .foregroundColor(.red)
                        .padding(.vertical, 12)
                        .frame(maxWidth: .infinity)
                } else if officialEvents.isEmpty {
                    Text("No events matching the filter.")
                        .font(.footnote)
                        .foregroundColor(.secondary)
                        .padding(.vertical, 12)
                        .frame(maxWidth: .infinity)
                } else {
                    ForEach(officialEvents) { event in
                        EventCardView(
                            title: event.name,
                            dateText: event.formattedRange,
                            locationText: event.location,
                            coordinateText: String(format: "%.4f, %.4f", event.latitude, event.longitude),
                            isPast: event.hasFinished,
                            isDimmed: selectedEventId != nil && selectedEventId != event.id,
                            isLoading: launchingEventId == event.id,
                            actionTitle: event.hasFinished ? nil : "Get a ride",
                            actionDisabled: event.hasFinished || isRideActive || launchingEventId != nil,
                            action: event.hasFinished ? nil : { onOfficialRequest(event) }
                        )
                        .listRowInsets(.init())
                        .listRowSeparator(.hidden)
                        .listRowBackground(Color.clear)
                    }
                }
            }
        }
    }

    private var header: some View {
        HStack {
            Text("Events")
                .font(.headline)
            Spacer()
            Picker("Filter", selection: $filter) {
                ForEach(EventListFilter.allCases) { option in
                    Text(option.label).tag(option)
                }
            }
            .pickerStyle(.segmented)
            .frame(maxWidth: 260)
        }
        .padding(.leading, 8)
    }
}

struct EventListSection_Previews: PreviewProvider {
    static var previews: some View {
        List {
            EventListSection(
                featuredEvents: [
                    TUEvent(title: "Mock Study Jam", location: "Cook Library", date: Date(), description: "Sample")
                ],
                officialEvents: [
                    OfficialEvent(
                        id: 1,
                        name: "Towson Game",
                        description: "Test",
                        host: "TU",
                        location: "SECU Arena",
                        latitude: 39.347,
                        longitude: -76.620,
                        start: Date(),
                        end: Date().addingTimeInterval(3600),
                        source: "mock"
                    )
                ],
                filter: .constant(.all),
                selectedEventId: nil,
                launchingEventId: nil,
                isRideActive: false,
                isLoading: false,
                error: nil,
                onFeaturedRequest: { _ in },
                onOfficialRequest: { _ in }
            )
        }
        .previewLayout(.sizeThatFits)
    }
}
