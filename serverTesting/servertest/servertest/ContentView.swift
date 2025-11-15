//
//  ContentView.swift
//  servertest
//
//  Created by Anatole Dupuis on 11/11/25.
//

import SwiftUI

//
//  UserManager.swift
//  TURideApp
//
//  Created by Anatole Dupuis on 11/9/25.
//

import SwiftUI
import Combine
import CoreLocation

struct User: Identifiable, Codable {
     let id: Int                // server sends numbers
     let fName: String
     let lName: String
     let tuId: String
     let password: String?      // optional because some responses omit it
     var isSharing: Bool
     var verified: Bool
     var location: Coordinate
 }

 struct Coordinate: Codable {
     var longitude: Double
     var latitude: Double
 }

extension User {
    
    var fullname: String {"\(fName) \(lName)"}
    var coordinate: CLLocationCoordinate2D {
        .init(latitude: location.latitude, longitude: location.longitude)
    }
}

struct LoginResponse: Decodable {
      let success: Bool
      var user: User?
  }

class UserManager: ObservableObject {

    @Published var user: User?
    @Published var users: [User] = []
    @Published var isSharing = false
    @Published var isLookingForRides = false
    @Published var isLoading = false
    @Published var error: String?
    @Published var currentUser: LoginResponse = .init(success: false, user: nil)

    private let address = "https://turideserver.duckdns.org"

    private var authHeaderValue: String {
     let creds = "admin:irani435"
     return "Basic " + Data(creds.utf8).base64EncodedString()
    }

    private var headers: [String: String] {
     ["Authorization": authHeaderValue]
    }

    let savedUserKey = "savedUser"

   

    func pullUsers() {
     guard var components = URLComponents(string: "\(address)/users") else {
         error = "Invalid base address"
         return
     }
     components.queryItems = [URLQueryItem(name: "verified", value: "true")]
     guard let url = components.url else {
         error = "Invalid URL"
         return
     }

     isLoading = true
     var request = URLRequest(url: url)
     headers.forEach { request.setValue($1, forHTTPHeaderField: $0) }

     URLSession.shared.dataTask(with: request) { data, response, sessionError in
         func finish(_ message: String?) {
             DispatchQueue.main.async {
                 self.error = message
                 self.isLoading = false
             }
         }

         if let sessionError = sessionError {
             finish(sessionError.localizedDescription)
             return
         }

         guard
             let http = response as? HTTPURLResponse,
             200..<300 ~= http.statusCode,
             let data = data
         else {
             let code = (response as? HTTPURLResponse)?.statusCode ?? -1
             finish("Server returned \(code)")
             return
         }

         do {
             let decoded = try JSONDecoder().decode([User].self, from: data)
             DispatchQueue.main.async {
                 self.users = decoded
                 self.isLoading = false
             }
         } catch {
             finish("Decoding error: \(error.localizedDescription)")
         }
     }.resume()
    }

    func fetchNextUserId() async throws -> Int {
     guard let url = URL(string: "\(address)/users/next-id") else {
         throw URLError(.badURL)
     }
     var request = URLRequest(url: url)
     headers.forEach { request.setValue($1, forHTTPHeaderField: $0) }
     let (data, _) = try await URLSession.shared.data(for: request)
     let payload = try JSONDecoder().decode([String: Int].self, from: data)
     guard let nextId = payload["nextId"] else {
         throw URLError(.cannotParseResponse)
     }
     return nextId
    }

    @MainActor
    func attemptLogin(tuId: String, password: String) async {
     error = nil
     isLoading = true
     defer { isLoading = false }

     guard let url = URL(string: "\(address)/login") else {
         error = "Invalid login URL"
         return
     }

     var request = URLRequest(url: url)
     request.httpMethod = "POST"
     request.setValue("application/json", forHTTPHeaderField: "Content-Type")
     headers.forEach { request.setValue($1, forHTTPHeaderField: $0) }
     request.httpBody = try? JSONEncoder().encode(["tuId": tuId, "password": password])

     do {
         let (data, response) = try await URLSession.shared.data(for: request)
         guard let httpResponse = response as? HTTPURLResponse else {
             error = "Unexpected response"
             return
         }
         guard httpResponse.statusCode == 200 else {
             let message = String(data: data, encoding: .utf8) ?? "Unknown error"
             error = "Login failed (\(httpResponse.statusCode)): \(message)"
             return
         }

         let decoded = try JSONDecoder().decode(LoginResponse.self, from: data)
         guard decoded.success else {
             error = "Invalid credentials"
             return
         }

         currentUser = decoded
     } catch {
         self.error = "Network error: \(error.localizedDescription)"
     }
    }

    // MARK: - Persistence helpers (unchanged)

    func saveUser(_ user: User) {
     do {
         let data = try JSONEncoder().encode(user)
         UserDefaults.standard.set(data, forKey: savedUserKey)
     } catch {
         print("Failed to encode user: \(error)")
     }
    }

    func loadUser() -> User? {
     guard let data = UserDefaults.standard.data(forKey: savedUserKey) else {
         return nil
     }
     return try? JSONDecoder().decode(User.self, from: data)
    }

    func clearSavedUser() {
     UserDefaults.standard.removeObject(forKey: savedUserKey)
    }
    }



    struct userTest : View {

    @StateObject var userManager =  UserManager()

    var body: some View{
        
        VStack{
            if let error = userManager.error{
                Text("\(error)")
                
            }else{
                
                if userManager.isLoading{
                    ProgressView()
                }else{
                    List(userManager.users){ user in
                        
                        Text("\(user.fullname) tuId: \(user.tuId)")
                        Text("password: \(user.password!)")
                        Button{
                            Task {
                                await userManager.attemptLogin(tuId: user.tuId, password: user.password!)
                            }
                        } label: {
                            Text("login")
                        }
                        if let currentUser = userManager.currentUser.user {
                            if currentUser.tuId == user.tuId{
                                if userManager.currentUser.success{
                                    Text("success")
                                }
                                else{
                                    Text("failed to login")
                                }
                            }
                        }
                    }
                    
                    
                }
            }
            }.onAppear(){
                userManager.pullUsers()
        }
    }
}



struct ContentView: View {
    var body: some View {
        VStack {
            userTest(userManager: UserManager())
        }
        .padding()
    }
}

#Preview {
    ContentView()
}
