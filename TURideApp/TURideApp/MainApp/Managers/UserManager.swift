//
//  UserManager.swift
//  TURideApp
//
//  Created by Anatole Dupuis on 11/9/25.
//
import SwiftUI
import Combine

class UserManager : ObservableObject {
    
    
    @Published var user: User?
    @Published var users: [User] = []
    @Published var isSharing: Bool = false
    @Published var isLookingForRides: Bool = false
    @Published var isLoading:Bool = false
    @Published var error: String?
    let savedUserKey = "savedUser"
    
    func pullUsers(){
        
        var components = URLComponents(string: "http://localhost:3000/users")!
        components.queryItems = [
            URLQueryItem(name: "verified", value: "true"),
        ]
        
        guard let url = components.url else{
            error = "Invalid URL"
            return
        }
        isLoading = true
        URLSession.shared.dataTask(with: url) { (data, response, error) in
            if let data = data {
                do {
                    let decodedData = try JSONDecoder().decode([User].self, from: data)
                    DispatchQueue.main.async{
                        self.users = decodedData
                    }
                    self.isLoading = false
                } catch {
                    self.error = ("Error decoding JSON: \(error.localizedDescription) response: \(response?.description ?? "none")")
                }
            }
        }.resume()
        
    }
    
    
    
    //persistance for storing user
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
        do {
            return try JSONDecoder().decode(User.self, from: data)
        } catch {
            print("Failed to decode user: \(error)")
            return nil
        }
    }
    func clearSavedUser() {
        UserDefaults.standard.removeObject(forKey: savedUserKey)
    }
    
    func fetchNextUserId() async throws -> Int {
          let url = URL(string: "http://localhost:3000/users/next-id")!
          let (data, _) = try await URLSession.shared.data(from: url)
          return try JSONDecoder().decode([String:Int].self, from: data)["nextId"]!
      }
    
    
}
