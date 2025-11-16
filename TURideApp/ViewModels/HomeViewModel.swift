////
////  HomeViewModel.swift
////  TURideApp
////
////  Created by Jumoke Omoshebi on 11/12/25.
////
//
//import Foundation
//import Combine
//
//final class HomeViewModel: ObservableObject {
//    @Published var rideRequests: [RideRequest] = []
//    @Published var chatThreads: [ChatThread]=[]
//    
//    private var cancellables = Set<AnyCancellable>()
//    
//    init (){
//        loadMockData()
//    }
//    
//    func loadMockData(){
//        rideRequests = [
//            RideRequest(
//            id: 1001,
//            from: "West Village Garage",
//            to: "Towson Mall",
//            when: Date().addingTimeInterval(60*60),
//            requestId: "REQ-1001",
//            status: "checking for rider"
//            ),
//            RideRequest(
//                id: 1002,
//                from:  "Union",
//                to: "Target Joppa Road",
//                when: Date().addingTimeInterval(2*60 * 60),
//                requestId: "REQ-1002",
//                status: "accepted"
//            )
//        ]
//         
//        chatThreads = [
//            ChatThread(id: 1, participants: ["You","Alexis"], lastMsg: "See you at 4!", unreadCount: 2),
//            ChatThread (id: 2, participants: ["You", "CS Study Group"], lastMsg:"We're in Cook 404", unreadCount: 0 )
//        ]
//    }
//    func unreadTotal() -> Int {
//        chatThreads.reduce(0) { $0 + $1.unreadCount }
//    }
//}
//
