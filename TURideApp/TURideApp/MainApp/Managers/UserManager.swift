//
//  UserManager.swift
//  TURideApp
//
//  Created by Anatole Dupuis on 11/9/25.
//

import SwiftUI
import Combine
import CoreLocation

class UserManager: ObservableObject {

    @Published var user: User?
    @Published var users: [User] = []
    @Published var isSharing = false
    @Published var isLookingForRides = false
    @Published var isLoading = false
    @Published var error: String?
    @Published var currentUser: LoginResponse = .init(success: false, user: nil)

    private let address = "http://localhost:3000"
    //turideserver.duckdns.org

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
    
    func toggleIsSharing(_id : Int){
        
    }

    @MainActor
    func attemptLogin(tuId: String, password: String) async -> Bool {
        error = nil
        isLoading = true
        defer { isLoading = false }

        var components = URLComponents(string: "\(address)/users")
        components?.queryItems = [URLQueryItem(name: "verified", value: "true")]

        guard let url = components?.url else {
            error = "Invalid users URL"
            currentUser = LoginResponse(success: false, user: nil)
            return false
        }

        var request = URLRequest(url: url)
        headers.forEach { request.setValue($1, forHTTPHeaderField: $0) }

        do {
            let (data, response) = try await URLSession.shared.data(for: request)
            guard let http = response as? HTTPURLResponse, 200..<300 ~= http.statusCode else {
                let code = (response as? HTTPURLResponse)?.statusCode ?? -1
                error = "Server returned \(code)"
                currentUser = LoginResponse(success: false, user: nil)
                return false
            }

            let users = try JSONDecoder().decode([User].self, from: data)
            if let matched = users.first(where: { $0.tuId == tuId && ($0.password ?? "") == password }) {
                currentUser = LoginResponse(success: true, user: matched)
                error = nil
                return true
            } else {
                currentUser = LoginResponse(success: false, user: nil)
                error = "Invalid credentials"
                return false
            }
        } catch {
            self.error = "Network/decoding error: \(error.localizedDescription)"
            currentUser = LoginResponse(success: false, user: nil)
            return false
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
    @MainActor
      func createUser(
          tuId: String,
          firstName: String,
          lastName: String,
          password: String,
          isSharing: Bool = false,
          verified: Bool = false,
          location: Coordinate,
          userType: AccountType = .RIDER // all accounts start off as a rider
      ) async {
          error = nil
          isLoading = true
          defer { isLoading = false }

          do {
              let nextId = try await fetchNextUserId()
              let payload = User(
                  id: nextId,
                  fName: tuId,
                  lName: firstName,
                  tuId: lastName,
                  password: password,
                  isSharing: isSharing,
                  verified: verified,
                  location: location,
                  userType: userType
              )

              guard let url = URL(string: "\(address)/users") else {
                  error = "Invalid create URL"
                  return
              }
              var request = URLRequest(url: url)
              request.httpMethod = "POST"
              request.setValue("application/json", forHTTPHeaderField: "Content-Type")
              headers.forEach { request.setValue($1, forHTTPHeaderField: $0) }
              request.httpBody = try JSONEncoder().encode(payload)

              let (data, response) = try await URLSession.shared.data(for: request)
              guard let http = response as? HTTPURLResponse, 200..<300 ~= http.statusCode else {
                  let message = String(data: data, encoding: .utf8) ?? "Unknown error"
                  error = "Create user failed: \(message)"
                  return
              }

              let created = try JSONDecoder().decode(User.self, from: data)
              users.append(created)
          } catch {
              self.error = "Create user error: \(error.localizedDescription)"
          }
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
                        Text("account Type: \(user.userType)")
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

#Preview {
    userTest(userManager: UserManager())
}

