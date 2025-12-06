//
//  EventsView.swift
//  TURideApp
//
//  Created by Moriah Bender on 11/20/25.
//  Modified by Jumi

import SwiftUI


struct EventsView: View {
    private let featuredEvents: [TUEvent] = SampleEvents.data // preloaded
    @State private var userEvents: [TUEvent] = [] // user created
    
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
                if !featuredEvents.isEmpty {
                    Section("Featured Events"){
                        ForEach(featuredEvents) { event in
                            eventButton(event: event)
                        }
                    }
                }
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
            .navigationTitle("TU Events")
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button {
                        activeSheet = .addEvent
                    } label: {
                        Image(systemName: "plus")
                    }
                    .accessibilityLabel("Add event")
                }
            }
            .sheet(item: $activeSheet) { sheet in
                switch sheet { case .request(let event, let request):
                    RideRequestSheet(event: event, request: request)
                case .addEvent:
                    AddEventSheet{ newEvent in
                        userEvents.append(newEvent)
                    }
                }
            }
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
