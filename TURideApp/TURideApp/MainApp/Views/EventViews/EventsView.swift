//
//  EventsView.swift
//  TURideApp
//
//  Created by Moriah Bender on 11/20/25.
//  Modified by Jumi

import SwiftUI
import CoreLocation


struct EventsView: View {
    private let featuredEvents: [TUEvent] = SampleEvents.data // preloaded
    @State private var userEvents: [TUEvent] = [] // user created
    @State private var launchingEventId: Int?
    @State private var selectedOfficialEvent: OfficialEvent?
    @State private var selectedEventId: Int?
    @State private var mainFilter: EventListFilter = .all

    @EnvironmentObject var eventManager: OfficialEventManager
    @EnvironmentObject var userManager: UserManager
    @EnvironmentObject var rideManager: RideManager
    @EnvironmentObject var locationManager: LocationManager
    @EnvironmentObject var chatManager: ChatManager
    @EnvironmentObject var appState: AppState

    @State private var activeSheet: ActiveSheet?
    
    enum ActiveSheet: Identifiable{
        case request(event: TUEvent, request: RideRequest)
        case addEvent
        
        var id: String {
            switch self {
            case .request(let event, _):
                return "request-\(event.id)"
            case .addEvent:
                return "add-event"
            }
        }
    }
    
    var body: some View {
        NavigationStack {
            List {
                EventListSection(
                    featuredEvents: featuredEvents,
                    officialEvents: mainOfficialEvents,
                    filter: $mainFilter,
                    selectedEventId: selectedEventId,
                    launchingEventId: launchingEventId,
                    isRideActive: isRideActive,
                    isLoading: eventManager.isLoading,
                    error: eventManager.error,
                    onFeaturedRequest: presentRideRequest,
                    onOfficialRequest: { event in
                        withAnimation {
                            selectedEventId = event.id
                        }
                        selectedOfficialEvent = event
                    }
                )
                Section("Your Events") {
                    if userEvents.isEmpty {
                        Text("No custom events yet. \nTap + to add one!")
                            .font(.footnote)
                            .foregroundColor(.secondary)
                            .multilineTextAlignment(.center)
                            .frame(maxWidth: .infinity)
                    } else {
                        ForEach(userEvents){ event in
                            eventButton(event: event)
                        }
                        .onDelete { indexSet in
                            userEvents.remove(atOffsets: indexSet)
                        }
                    }
                }
            }
            .refreshable {
                await refreshEventsAndRideState()
            }
            .navigationTitle("TU Events")
            .toolbar {
                ToolbarItem(placement: .navigationBarTrailing) {
                    Button {
                        activeSheet = .addEvent
                    } label: {
                        Image(systemName: "plus")
                    }
                    .accessibilityLabel("Add event")
                    .tint(.tuGold)
                }
            }
            .sheet(item: $activeSheet) { sheet in
                switch sheet {
                case .request(let event, let request):
                    RideRequestSheet(event: event, request: request)
                case .addEvent:
                    AddEventSheet{ newEvent in
                        userEvents.append(newEvent)
                    }
                }
            }
            .task { await refreshEventsAndRideState() }
            .onAppear { Task { await refreshEventsAndRideState() } }
            .onChange(of: rideManager.currentRide?.id) { _, newValue in
                if newValue == nil {
                    selectedEventId = nil
                }
            }
            .onChange(of: userManager.isLookingForRides) { _, newValue in
                if !newValue {
                    selectedEventId = nil
                }
            }
            .onChange(of: mainFilter) { _, _ in
                selectedEventId = nil
            }
            .sheet(item: $selectedOfficialEvent) { event in
                EventRideRequestSheet(
                    title: event.name,
                    location: event.location,
                    dateText: event.formattedRange,
                    destination: event.coordinate,
                    onSubmit: { isDriver, notes, _ in
                        Task {
                            await handleOfficialEventSubmission(
                                event: event,
                                isDriver: isDriver,
                                notes: notes,
                            )
                        }
                    }
                )
            }
        }
    }
    
    private var isRideActive: Bool {
        userManager.isLookingForRides || rideManager.currentRide != nil
    }

    private var mainOfficialEvents: [OfficialEvent] {
        switch mainFilter {
        case .all:
            return eventManager.todayEvents.filter { !$0.hasFinished }
        case .past:
            return eventManager.todayEvents.filter { $0.hasFinished }
        case .featured:
            return []
        }
    }

    private func eventButton( event: TUEvent)-> some View {
        Button {
            let request = RideRequest(
                id: Int.random(in: 1...9999), // added the missing argument here, also not sure how you wanted to assign this so please modify to how you see fit
                from: "Off-campus",
                to: event.location,
                when: event.date,
                requestId: UUID().uuidString, // added the missing argument here, not sure how you wanted to implement the requestId - modify if this doesn't align with that you were trying to do
                notes: "Ride for \(event.title)"
            )
            activeSheet = .request(event: event, request: request)
        } label: {
            EventRow(event: event)
        }
        .buttonStyle(.plain)
    }

    private func presentRideRequest(for event: TUEvent) {
        let request = RideRequest(
            id: Int.random(in: 1...9999),
            from: "Off-campus",
            to: event.location,
            when: event.date,
            requestId: UUID().uuidString,
            notes: "Ride for \(event.title)"
        )
        activeSheet = .request(event: event, request: request)
    }

    private func requestRide(for event: OfficialEvent, notes: String?) async {
        guard let rider = userManager.currentUser.user else {
            await MainActor.run {
                userManager.error = "Log in to request an event ride."
            }
            return
        }
        guard let pickupCoord = locationManager.location else {
            await MainActor.run {
                userManager.error = "Current location unavailable."
            }
            return
        }
        guard !isRideActive else {
            await MainActor.run {
                userManager.error = "Already in a ride."
            }
            return
        }
        await MainActor.run {
            launchingEventId = event.id
            selectedEventId = event.id
        }
        defer {
            Task {
                await MainActor.run {
                    if launchingEventId == event.id {
                        launchingEventId = nil
                        if !isRideActive {
                            selectedEventId = nil
                        }
                    }
                }
            }
        }
        let noteText = notes?.trimmingCharacters(in: .whitespacesAndNewlines)
        do {
            let pickup = Coordinate(longitude: pickupCoord.longitude, latitude: pickupCoord.latitude)
            let destination = Coordinate(longitude: event.longitude, latitude: event.latitude)
            let ride = try await rideManager.searchRide(
                riderId: rider.id,
                pickup: pickup,
                destination: destination,
                price: 0
            )
            await MainActor.run {
                userManager.isLookingForRides = true
                userManager.error = nil
                rideManager.currentRide = ride
            }
            if let body = noteText, let sharerId = ride.sharerId {
                Task {
                    await chatManager.sendMessage(from: rider.id, to: sharerId, body: body)
                }
            } else if let body = noteText {
                Task {
                    await deliverNotesWhenSharerAssigned(rideId: ride.id, riderId: rider.id, notes: body)
                }
            }
        } catch {
            await MainActor.run {
                userManager.error = error.localizedDescription
            }
        }
    }

    private func handleOfficialEventSubmission(
        event: OfficialEvent,
        isDriver: Bool,
        notes: String
    ) async {
        await MainActor.run {
            selectedOfficialEvent = nil
        }
        guard let rider = userManager.currentUser.user else {
            await MainActor.run {
                userManager.error = "Log in to request an event ride."
            }
            return
        }
        guard locationManager.location != nil else {
            await MainActor.run {
                userManager.error = "Current location unavailable."
            }
            return
        }

        if isDriver {
            await MainActor.run {
                selectedEventId = event.id
                appState.shareMode = true
                userManager.isLookingForRiders = true
                appState.requestDriverSearch()
            }
            return
        }

        await requestRide(for: event, notes: notes)
    }
    
    private func refreshEventsAndRideState() async {
        await eventManager.fetchTodayEvents()
        await rideManager.refreshRides()
        if !isRideActive {
            selectedEventId = nil
        }
    }

    private func deliverNotesWhenSharerAssigned(rideId: Int, riderId: Int, notes: String) async {
        let trimmed = notes.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }

        for _ in 0..<12 {
            if Task.isCancelled { return }
            if let ride = rideManager.rides.first(where: { $0.id == rideId }),
               let sharerId = ride.sharerId {
                _ = await chatManager.sendMessage(from: riderId, to: sharerId, body: trimmed)
                return
            }
            try? await Task.sleep(nanoseconds: 1_000_000_000)
            await rideManager.refreshRides()
        }
    }

    struct EventRow: View {
        let event: TUEvent
        
        var body: some View {
            HStack {
                VStack {
                    Text(event.title)
                        .font(.headline)
                    Text(event.location)
                        .font(.subheadline)
                        .foregroundColor(.secondary)
                    Text(event.dateString)
                        .font(.footnote)
                        .foregroundColor(.secondary)
                }
                Spacer()
                Image(systemName: "car.fill")
                    .foregroundColor(.tuGold)
            }
            .padding()
        }
    }
    
    struct RideRequestSheet: View {
        let event: TUEvent
        @State var request: RideRequest
        
        @State private var isDriver: Bool = false
        @State private var additionalNotes: String = ""
        @Environment(\.dismiss) private var dismiss
        
        var body: some View {
            NavigationStack{
                Form {
                    Section("Event") {
                        Text(event.title)
                        Text(event.location)
                        Text(event.dateString)
                    }
                    
                    Section("Ride details") {
                        Toggle ("I can drive", isOn: $isDriver)
                        DatePicker("When", selection: $request.when)
                        TextField("Notes for driver/rider", text: $additionalNotes,axis: .vertical)
                            .lineLimit(3, reservesSpace: true)
                    }
                }
                .navigationTitle("Ride for \(event.title)")
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) {
                        Button("Cancel") { dismiss() }
                    }
                    ToolbarItem(placement: .confirmationAction) {
                        Button("Submit") {
                            dismiss() //will be posted to the server...
                        }
                    }
                }
            }
        }
    }

    enum SampleEvents {
        static let data: [TUEvent] = [
            TUEvent(
                title: "NSBE Study Jam – Finals Prep",
                location: "Cook Library, Room 404",
                date: Calendar.current.date(byAdding: .day, value: 2, to: Date()) ?? Date(),
                description: "Group study session for finals."
            ),
            TUEvent(
                title: "Towson Basketball Game",
                location: "SECU Arena",
                date: Calendar.current.date(byAdding: .day, value: 5, to: Date()) ?? Date(),
                description: "Home game – grab a ride with classmates."
            ),
            TUEvent(
                title: "Career Center Resume Workshop",
                location: "Career Center",
                date: Calendar.current.date(byAdding: .day, value: 7, to: Date()) ?? Date(),
                description: "Polish your resume before applications."
            )
        ]
    }
}
