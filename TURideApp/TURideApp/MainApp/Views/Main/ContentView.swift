//
//  ContentView.swift
//  TURideApp
//
//  Created by Anatole Dupuis on 11/9/25.
//

import SwiftUI
import Combine
import CoreLocation


struct ContentView: View {
    
    @State var devMode: Bool = false
    @EnvironmentObject var userManager: UserManager
    @EnvironmentObject var rideManager: RideManager
    @EnvironmentObject var locationManager: LocationManager
    @EnvironmentObject var chatManager: ChatManager
    @EnvironmentObject var appState: AppState
    @State private var isLoggedIn = false
    @State private var isRestoringRide = false
    @State private var reloginFailed = false
    @State private var reloginError: String?
    @State private var healthTimer = Timer.publish(every: 5, on: .main, in: .common).autoconnect()
    
    
    var body: some View {
        NavigationStack{
            
            if devMode {
                MainView()
                    .environmentObject(userManager)
                    .environmentObject(rideManager)
                    .environmentObject(locationManager)
                    .environmentObject(chatManager)
                    .environmentObject(appState)
            } else {
                if isLoggedIn {
                    MainView()
                        .environmentObject(userManager)
                        .environmentObject(rideManager)
                        .environmentObject(locationManager)
                        .environmentObject(chatManager)
                        .environmentObject(appState)
                } else if reloginFailed, let saved = userManager.loadUser() {
                    ReloginFailureView(
                        savedUser: saved,
                        errorMessage: reloginError,
                        onRetry: {
                            await retrySavedLogin()
                        },
                        onLogout: {
                            userManager.logout()
                            reloginFailed = false
                            reloginError = nil
                        }
                    )
                    .environmentObject(userManager)
                    .environmentObject(rideManager)
                    .environmentObject(locationManager)
                    .environmentObject(chatManager)
                    .environmentObject(appState)
                } else {
                    LoginView(isLoggedIn: $isLoggedIn)
                        .environmentObject(userManager)
                        .environmentObject(rideManager)
                        .environmentObject(locationManager)
                        .environmentObject(chatManager)
                        .environmentObject(appState)
                }
            }
        }
        .overlay(alignment: .top) {
            if !userManager.serverOnline {
                ConnectivityBanner()
                    .transition(.move(edge: .top).combined(with: .opacity))
            }
        }
        .onAppear {
            Task { await retrySavedLogin() }
        }
        .onReceive(healthTimer) { _ in
            Task {
                let ok = await userManager.checkServerHealth()
                await MainActor.run { userManager.serverOnline = ok }
            }
        }
        .onChange(of: userManager.currentUser.success) { _, newValue in
            isLoggedIn = newValue
            if newValue {
                Task { await restoreActiveRideIfAny() }
            } else {
                rideManager.currentRide = nil
                userManager.isLookingForRides = false
            }
        }
    }
    
    private func restoreActiveRideIfAny() async {
        guard let riderId = userManager.currentUser.user?.id else { return }
        await rideManager.refreshRides()
        await MainActor.run {
            if let active = rideManager.acceptedRide(for: riderId) {
                rideManager.currentRide = active
                userManager.isLookingForRides = false
            } else if let searching = rideManager.rides.first(where: { $0.riderId == riderId && $0.status == .searching }) {
                rideManager.currentRide = searching
                userManager.isLookingForRides = true
            } else {
                rideManager.currentRide = nil
                userManager.isLookingForRides = false
            }
        }
    }
    
    private func retrySavedLogin() async {
        let ok = await userManager.reloginWithSavedUser()
        await MainActor.run {
            if ok {
                isLoggedIn = true
                reloginFailed = false
                reloginError = nil
                // trigger ride restore when login succeeds
                Task { await restoreActiveRideIfAny() }
            } else if let saved = userManager.loadUser() {
                reloginFailed = true
                reloginError = userManager.error
                isLoggedIn = false
                userManager.currentUser = .init(success: false, user: saved)
            } else {
                reloginFailed = false
                reloginError = nil
                isLoggedIn = false
            }
        }
    }
}

import MapKit

struct RideSearchSheet: View {
    @Environment(\.dismiss) private var dismiss
    @State private var isGeocoding = false
    @State private var errorMessage: String?
    @Binding var query: String
    @Binding var passengers: Int
    var onConfirm: (CLLocationCoordinate2D) -> Void
    var currentLocation: CLLocationCoordinate2D?
    
    @State private var completer = MKLocalSearchCompleter()
    @State private var completerDelegate = SearchCompleterDelegate()
    @State private var suggestions: [MKLocalSearchCompletion] = []
    
    var body: some View {
        NavigationStack {
            VStack(spacing: 10) {
                TextField("Enter destination", text: $query, prompt: Text("Search"))
                    .textFieldStyle(.roundedBorder)
                    .disableAutocorrection(true)
                    .textInputAutocapitalization(.never)
                    .onChange(of: query) { _, newValue in
                        completer.queryFragment = newValue
                    }
                    .overlay(alignment: .trailing) {
                        if isGeocoding {
                            ProgressView()
                                .scaleEffect(0.6)
                                .padding(.trailing, 8)
                        }
                    }
                
                Stepper("Passengers: \(passengers)", value: $passengers, in: 1...6)
                
                if !suggestions.isEmpty {
                    List(suggestions, id: \.self) { item in
                        Button {
                            query = item.title
                            Task { await geocodeAndConfirm(item: item) }
                        } label: {
                            VStack(alignment: .leading) {
                                Text(item.title)
                                if !item.subtitle.isEmpty {
                                    Text(item.subtitle).font(.caption).foregroundColor(.secondary)
                                }
                            }
                        }
                    }
                    .listStyle(.plain)
                    .frame(maxHeight: 180)
                }
                
                if let errorMessage {
                    Text(errorMessage)
                        .font(.caption)
                        .foregroundColor(.red)
                }
                
                Button {
                    Task { await geocodeAndConfirm() }
                } label: {
                    if isGeocoding {
                        ProgressView()
                    } else {
                        Text("Confirm destination")
                            .frame(maxWidth: .infinity)
                    }
                }
                .buttonStyle(.borderedProminent)
                .disabled(query.isEmpty || isGeocoding)
                
                Spacer()
            }
            .padding()
            .navigationTitle("Ride search")
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Close") { dismiss() }
                }
            }
            .onAppear {
                completer.resultTypes = [.address, .pointOfInterest]
                updateCompleterRegion()
                completerDelegate.onUpdate = { completions in
                    suggestions = completions
                }
                completer.delegate = completerDelegate
            }
        }
        .presentationDetents(suggestions.isEmpty ? [.fraction(0.45)] : [.fraction(0.7)])
        .presentationBackground(.ultraThinMaterial)
    }
    
    private func geocodeAndConfirm(item: MKLocalSearchCompletion? = nil) async {
        let searchRequest: MKLocalSearch.Request
        if let item = item {
            searchRequest = MKLocalSearch.Request(completion: item)
        } else {
            searchRequest = MKLocalSearch.Request()
            searchRequest.naturalLanguageQuery = query
            if let loc = currentLocation {
                searchRequest.region = MKCoordinateRegion(center: loc, span: MKCoordinateSpan(latitudeDelta: 0.08, longitudeDelta: 0.08))
            }
        }
        isGeocoding = true
        defer { isGeocoding = false }
        do {
            let results = try await MKLocalSearch(request: searchRequest).start()
            if let coord = results.mapItems.first?.placemark.coordinate {
                await MainActor.run {
                    onConfirm(coord)
                }
            } else {
                await MainActor.run {
                    errorMessage = "No results found"
                }
            }
        } catch {
            await MainActor.run {
                errorMessage = error.localizedDescription
            }
        }
    }

    private func updateCompleterRegion() {
        if let loc = currentLocation {
            completer.region = MKCoordinateRegion(center: loc, span: MKCoordinateSpan(latitudeDelta: 0.08, longitudeDelta: 0.08))
        } else {
            completer.region = MKCoordinateRegion(.world)
        }
    }
}

private final class SearchCompleterDelegate: NSObject, MKLocalSearchCompleterDelegate {
    var onUpdate: (([MKLocalSearchCompletion]) -> Void)?
    func completerDidUpdateResults(_ completer: MKLocalSearchCompleter) {
        onUpdate?(completer.results)
    }
}

// TODO: headerContainer should change depending on if the user is a driver OR rider
struct HeaderContainer: View {
    
    @Binding var shareMode: Bool
    @EnvironmentObject var userManager: UserManager
    
    var body: some View {
        VStack(alignment: .leading, spacing: 8){
            HStack{
                TitleAndModeSelector(shareMode: $shareMode).padding()
                Spacer()
            }.frame(height: 50)
            if shareMode {
                DriverInfo()
                    .padding(.horizontal)
                    .padding(.bottom, 4)
            } else {
                RegionInfo()
                    .padding(.horizontal)
                RiderInfo(isRiderMode: true)
                    .padding(.horizontal)
                    .padding(.bottom, 4)
            }
        }
        .animation(.bouncy, value: shareMode)
    }
}

struct TitleAndModeSelector: View {
    
    @Binding var shareMode: Bool
    @EnvironmentObject var userManager: UserManager
    @EnvironmentObject var rideManager: RideManager
    
    var body: some View{
        HStack{
            HStack{
                Text("TU").font(.largeTitle).bold()
                Text("Ride").font(shareMode ? .title : .largeTitle).bold().opacity(shareMode ? 0.7 : 1.0).foregroundColor(shareMode ? .primary : .yellow)
                Text("Share").font(shareMode ? .largeTitle : .title).bold().opacity(shareMode ? 1.0 : 0.7).foregroundColor(shareMode ? .blue : .primary)
                Spacer()
                Button{
                    shareMode.toggle()
                } label: {
                    Image(systemName: !shareMode ? "figure.seated.seatbelt" :  "steeringwheel")
                        .font(.title2)
                        .padding(10)
                        .foregroundColor(canToggle ? (shareMode ? .blue : .yellow) : .gray.opacity(0.6))
                        .opacity(canToggle ? 1.0 : 0.5)
                }
                .disabled(!canToggle)
                
            }
        }
    }
    
    private var canToggle: Bool {
        let riderId = userManager.currentUser.user?.id
        let hasActiveRide = rideManager.currentRide != nil || (riderId.flatMap { rideManager.acceptedRide(for: $0) } != nil)
        return !userManager.isLookingForRides && !userManager.isLookingForRiders && !hasActiveRide
    }
}

struct RiderInfo: View {
    @EnvironmentObject var userManager: UserManager
    @EnvironmentObject var rideManager: RideManager
    @EnvironmentObject var locationManager: LocationManager
    @EnvironmentObject var chatManager: ChatManager
    @EnvironmentObject var appState: AppState
    var isRiderMode: Bool
    
    @State private var isSubmitting = false
    @State private var showAcceptedPopup = false
    @State private var acknowledgedRideId: Int?
    @State private var rideTimer = Timer.publish(every: 1, on: .main, in: .common).autoconnect()
    @State private var showSearchSheet = false
    @State private var destinationQuery: String = ""
    @State private var passengers: Int = 1
    @State private var conversationPeer: User?
    @State private var showConversation = false
    
    var body: some View{
        VStack {
            if let ride = acceptedRide, !showAcceptedPopup {
                RideStatusCard(
                    ride: ride,
                    peer: userManager.users.first(where: { $0.id == ride.sharerId }),
                    locationManager: locationManager,
                    fallbackName: "Driver",
                    onCancel: {
                        Task { await cancelSearch(forceCancelRide: true) }
                    },
                    onMessage: {
                        if let driver = userManager.users.first(where: { $0.id == ride.sharerId }) {
                            chatManager.activePeer = driver
                            conversationPeer = driver
                            showConversation = true
                        }
                    }
                )
            }
            
            if userManager.isLookingForRides {
                AnimatedSearchBar(cancelAction: { Task { await cancelSearch() } })
            } else if acceptedRide == nil {
                Button{
                    showSearchSheet = true
                } label: {
                    if isSubmitting {
                        ProgressView()
                    } else {
                        Text("Start Ride Search")
                    }
                }
                .buttonStyle(.borderedProminent)
                .disabled(isSubmitting)
            }
            
            if let ride = acceptedRide, showAcceptedPopup {
                RideAcceptedPopup(
                    isPresented: $showAcceptedPopup,
                    ride: ride,
                    sharer: userManager.users.first(where: { $0.id == ride.sharerId }),
                    onCancel: {
                        Task { await cancelSearch(forceCancelRide: true) }
                    },
                    onAcknowledged: {
                        if let id = acceptedRide?.id {
                            rideManager.markRideAcknowledged(id)
                        }
                    }
                )
            }
        }
        .onChange(of: acceptedRide?.id) { oldValue, newValue in
            guard let newValue, newValue != acknowledgedRideId else { return }
            acknowledgedRideId = newValue
            if isRiderMode {
                showAcceptedPopup = !rideManager.isRideAcknowledged(newValue)
                userManager.isLookingForRides = false
                if let ride = acceptedRide {
                    rideManager.currentRide = ride
                }
            }
        }
        .onReceive(rideTimer) { _ in
            Task {
                await rideManager.refreshRides()
                await MainActor.run {
                    reconcileRideState()
                }
            }
        }
        .sheet(isPresented: $showSearchSheet) {
            RideSearchSheet(
                query: $destinationQuery,
                passengers: $passengers,
                onConfirm: { destination in
                    Task { await startRideSearch(destination: destination) }
                },
                currentLocation: locationManager.location
            )
        }
        .sheet(isPresented: $showConversation) {
            if let peer = conversationPeer {
                NavigationStack {
                    LegacyConversationView(peer: peer)
                }
            }
        }
    }
    
    private func reconcileRideState() {
        if rideManager.currentRide == nil {
            userManager.isLookingForRides = false
            showAcceptedPopup = false
            return
        }
        guard let riderId = userManager.currentUser.user?.id else { return }
        if let accepted = rideManager.acceptedRide(for: riderId) {
            rideManager.currentRide = accepted
            userManager.isLookingForRides = false
        } else {
            rideManager.currentRide = nil
            userManager.isLookingForRides = false
            showAcceptedPopup = false
        }
    }
    
    private var acceptedRide: RideSummary? {
        guard let riderId = userManager.currentUser.user?.id else { return nil }
        return rideManager.acceptedRide(for: riderId)
    }
    
    private func startRideSearch(destination: CLLocationCoordinate2D) async {
        guard let rider = userManager.currentUser.user else {
            await MainActor.run { userManager.error = "Please log in to request a ride." }
            return
        }
        guard let coord = locationManager.location else {
            await MainActor.run { userManager.error = "Location unavailable." }
            return
        }
        await MainActor.run {
            isSubmitting = true
        }
        do {
            let pickup = Coordinate(longitude: coord.longitude, latitude: coord.latitude)
            let ride = try await rideManager.searchRide(
                riderId: rider.id,
                pickup: pickup,
                destination: Coordinate(longitude: destination.longitude, latitude: destination.latitude),
                price: 0
            )
            await MainActor.run {
                rideManager.currentRide = ride
                userManager.isLookingForRides = true
                userManager.error = nil
                showSearchSheet = false
            }
        } catch {
            await MainActor.run {
                userManager.error = error.localizedDescription
                userManager.isLookingForRides = false
            }
        }
        await MainActor.run {
            isSubmitting = false
        }
    }
    
    private func cancelSearch(forceCancelRide: Bool = false) async {
        if let ride = rideManager.currentRide {
            try? await rideManager.cancelRide(ride.id)
        }
        await MainActor.run {
            userManager.isLookingForRides = false
            rideManager.currentRide = nil
            showAcceptedPopup = false
            showConversation = false
            conversationPeer = nil
            destinationQuery = ""
            passengers = 1
        }
    }
}

// Moriah Bender added struct
struct DriverInfo: View {
    @EnvironmentObject var userManager: UserManager
    @EnvironmentObject var rideManager: RideManager
    @EnvironmentObject var locationManager: LocationManager
    @EnvironmentObject var appState: AppState

    @State private var isSearching = false
    @State private var activeRide: RideSummary?
    @State private var riderPeer: User?
    @State private var pollTimer = Timer.publish(every: 1, on: .main, in: .common).autoconnect()
    @State private var driverError: String?
    
    var body : some View {
        VStack(spacing: 12) {
            if isSearching {
                AnimatedSearchBar(cancelAction: { stopSearching() })
            } else if activeRide == nil {
                Button("Offer rides") {
                    Task { await startSearching() }
                }
                .buttonStyle(.borderedProminent)
                .tint(.blue)
            }
            
            if let ride = activeRide {
                let ridePeer = riderPeer ?? userManager.user(withId: ride.riderId)
                RideStatusCard(
                    ride: ride,
                    peer: ridePeer,
                    locationManager: locationManager,
                    fallbackName: "Rider",
                    onCancel: {
                        Task { await cancelActiveRide() }
                    }
                )
                actionButtons(for: ride)
            }
            
            if let err = driverError {
                Text(err).font(.caption).foregroundColor(.red)
            }
        }
        .onReceive(pollTimer) { _ in
            guard isSearching else { return }
            Task { await pollForRidersAndAccept() }
        }
        .onChange(of: appState.driverSearchTrigger) { _, trigger in
            guard trigger != nil else { return }
            guard !isSearching else { return }
            Task {
                await startSearching()
                await MainActor.run { appState.driverSearchTrigger = nil }
            }
        }
    }
    
    private func startSearching() async {
        guard userManager.currentUser.user != nil else { return }
        await MainActor.run {
            isSearching = true
            userManager.isLookingForRiders = true
        }
        await rideManager.refreshRides()
        await pollForRidersAndAccept()
    }
    
    private func stopSearching() {
        isSearching = false
        userManager.isLookingForRiders = false
        activeRide = nil
        riderPeer = nil
    }
    
    private func cancelActiveRide() async {
        guard let ride = activeRide else { return }
        try? await rideManager.cancelRide(ride.id)
        await MainActor.run {
            activeRide = nil
            rideManager.currentRide = nil
            driverError = nil
            isSearching = false
            userManager.isLookingForRiders = false
            riderPeer = nil
        }
    }
    
    private func pollForRidersAndAccept() async {
        guard let sharer = userManager.currentUser.user else { return }
        guard activeRide == nil else { return }
        do {
            let rides = try await rideManager.fetchRides(activeOnly: true)
            await MainActor.run {
                rideManager.rides = rides
            }
            if let candidate = rideManager.pendingRidesForSharer(sharerId: sharer.id).first {
                await MainActor.run {
                    storeActiveRide(candidate)
                }
                await loadRiderPeerIfNeeded(for: candidate.riderId)
            }
        } catch {
            await MainActor.run {
                userManager.error = error.localizedDescription
            }
        }
    }

    @MainActor
    private func storeActiveRide(_ ride: RideSummary) {
        activeRide = ride
        riderPeer = userManager.user(withId: ride.riderId)
    }

    private func loadRiderPeerIfNeeded(for riderId: Int) async {
        if riderPeer?.id == riderId {
            return
        }
        if let cached = userManager.user(withId: riderId) {
            await MainActor.run {
                riderPeer = cached
            }
            return
        }
        do {
            let fetched = try await userManager.fetchUser(id: riderId)
            await MainActor.run {
                riderPeer = fetched
                userManager.upsertUser(fetched)
            }
        } catch {
            await MainActor.run {
                driverError = error.localizedDescription
            }
        }
    }
    
    @ViewBuilder
    private func actionButtons(for ride: RideSummary) -> some View {
        HStack(spacing: 12) {
            if ride.status == .searching || ride.status == .offered {
                Button("Accept") {
                    Task { await acceptRide(ride) }
                }
                .buttonStyle(.borderedProminent)
                
                Button("Decline") {
                    Task { await cancelActiveRide() }
                }
                .buttonStyle(.bordered)
            } else {
                Button("Arrived") {
                    Task { await markArrived(ride) }
                }
                .buttonStyle(.borderedProminent)
                .disabled(ride.status == .arrived)
                
                Button("Finish ride") {
                    Task { await finishRide(ride) }
                }
                .buttonStyle(.bordered)
            }
        }
    }
    
    private func acceptRide(_ ride: RideSummary) async {
        guard let sharer = userManager.currentUser.user else { return }
        do {
            let accepted = try await rideManager.acceptRide(rideId: ride.id, sharerId: sharer.id)
            await MainActor.run {
                activeRide = accepted
                rideManager.currentRide = accepted
                driverError = nil
                isSearching = false
                userManager.isLookingForRiders = false
            }
        } catch {
            await MainActor.run { driverError = error.localizedDescription }
        }
    }
    
    private func markArrived(_ ride: RideSummary) async {
        guard let sharer = userManager.currentUser.user else { return }
        do {
            let updated = try await rideManager.markArrived(rideId: ride.id, sharerId: sharer.id)
            await MainActor.run {
                activeRide = updated
                rideManager.currentRide = updated
                driverError = nil
            }
        } catch {
            await MainActor.run { driverError = error.localizedDescription }
        }
    }
    
    private func finishRide(_ ride: RideSummary) async {
        guard let sharer = userManager.currentUser.user else { return }
        do {
            let updated = try await rideManager.finishRide(rideId: ride.id, sharerId: sharer.id)
            await MainActor.run {
                if updated.status == .complete {
                    activeRide = nil
                    rideManager.currentRide = nil
                    isSearching = false
                    userManager.isLookingForRiders = false
                } else {
                    activeRide = updated
                    rideManager.currentRide = updated
                }
                driverError = nil
            }
        } catch {
            await MainActor.run { driverError = error.localizedDescription }
        }
    }
}

private func pickupDistance(for ride: RideSummary, locationManager: LocationManager) -> CLLocationDistance {
    guard let coord = locationManager.location else { return 0 }
    let sharer = CLLocation(latitude: coord.latitude, longitude: coord.longitude)
    let pickup = CLLocation(latitude: ride.pickup.latitude, longitude: ride.pickup.longitude)
    return sharer.distance(from: pickup)
}

private func totalDistance(for ride: RideSummary, locationManager: LocationManager) -> CLLocationDistance {
    let pickup = CLLocation(latitude: ride.pickup.latitude, longitude: ride.pickup.longitude)
    let destination = CLLocation(latitude: ride.destination.latitude, longitude: ride.destination.longitude)
    return pickup.distance(from: destination) + pickupDistance(for: ride, locationManager: locationManager)
}


// TODO: for drivers only
struct RegionInfo: View {
    @EnvironmentObject var rideManager: RideManager
    @EnvironmentObject var locationManager: LocationManager
    @EnvironmentObject var userManager: UserManager
    
    @State private var timer = Timer.publish(every: 1, on: .main, in: .common).autoconnect()
    
    private let radius: CLLocationDistance = 5_000
    
    var body: some View{
        VStack(spacing: 12) {
            HStack(spacing: 25){
                VStack(alignment: .center) {
                    Image(systemName: "person.3.fill")
                        .imageScale(.large)
                    Text("\(nearbyUsers)").font(.title).bold()
                    
                    // TODO: if(user == driver)
                    Text("riders near you").font(.caption)
                    // TODO: if(user == rider){ "drivers near you"}
                }
                
                
                // TODO: show for riders only
                VStack(alignment: .center) {
                    Image(systemName: "clock.fill")
                        .imageScale(.large)
                    Text(waitText)
                        .font(.title).bold()
                    Text("average wait time (active requests)").font(.caption)
                }
                
                
                // TODO: show for Riders only
                VStack(alignment: .center) {
                    Image(systemName: "dollarsign.circle.fill")
                        .imageScale(.large)
                    if let avg = averagePrice {
                        if avg == 0 {
                            Text("free")
                                .font(.title).bold()
                        } else {
                            Text(String(format: "$%.2f", avg))
                                .font(.title).bold()
                        }
                    } else {
                        Text("--")
                            .font(.title).bold()
                    }
                    Text("average price").font(.caption)
                }
            }
            .padding(.horizontal)
        }
        .onAppear {
            Task { await rideManager.refreshRides() }
        }
        .onReceive(timer) { _ in
            Task { await rideManager.refreshRides() }
        }
    }
    
    private var nearbyUsers: Int {
        guard let coord = locationManager.location else { return userManager.users.count }
        let origin = CLLocation(latitude: coord.latitude, longitude: coord.longitude)
        return userManager.users.filter { user in
            let loc = CLLocation(latitude: user.location.latitude, longitude: user.location.longitude)
            return loc.distance(from: origin) <= radius
        }.count
    }
    
    private var nearbyRides: [RideSummary] {
        guard let coord = locationManager.location else { return rideManager.rides }
        let origin = CLLocation(latitude: coord.latitude, longitude: coord.longitude)
        return rideManager.rides.filter { ride in
            let pickup = CLLocation(latitude: ride.pickup.latitude, longitude: ride.pickup.longitude)
            return pickup.distance(from: origin) <= radius
        }
    }
    
    private var waitMinutes: Int? {
        let usersCount = max(1, nearbyUsers)
        let ridesCount = nearbyRides.count
        let estimate = Double(ridesCount) / Double(usersCount) * 3.0
        if estimate.isNaN || estimate.isInfinite { return nil }
        return Int(round(estimate))
    }
    
    private var waitText: String {
        guard let minutes = waitMinutes else { return "--" }
        return "\(minutes) min"
    }
    
    private var averagePrice: Double? {
        let rides = nearbyRides
        guard !rides.isEmpty else { return nil }
        let total = rides.reduce(0.0) { $0 + $1.price }
        return total / Double(rides.count)
    }
}

#Preview {
    ContentView()
        .environmentObject(UserManager())
        .environmentObject(RideManager())
        .environmentObject(LocationManager())
        .environmentObject(ChatManager())
        .environmentObject(AppState())
}
