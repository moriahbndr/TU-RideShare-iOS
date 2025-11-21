//
//  LoginSheet.swift
//  TURideApp
//
//  Created by Moriah Bender on 11/20/25.
//

// handling the log in for user // 

import SwiftUI

struct UserLoginSheet : View {
    
    @EnvironmentObject var userManager: UserManager
    @State private var TUid: String = ""
    @State private var password: String = ""
    @State private var attemptingLogin: Bool = false
    @Binding var isLoggedIn: Bool

    var body : some View {
        
        Spacer()

        HStack{
            Text("Welcome Back!")
                .padding()
        }

        VStack{
            if userManager.currentUser.success {
                Text("success")
            }
            TextField("TU ID: ", text: $TUid)
                .padding()

            SecureField("Password: ", text: $password)
                .padding()

            HStack{
                Button{
                    attemptingLogin.toggle()
                } label: {
                    Text("Login")
                }
                
            }

            .onChange(of: attemptingLogin) { _, newValue in
                guard newValue == true else { return }
                Task {
                    let success = await userManager.attemptLogin(tuId: TUid, password: password)
                    if success {
                        isLoggedIn = true
                    }
                }
            }
        }
        Spacer()

    }
}

#Preview {
    UserLoginSheet(isLoggedIn: .constant(false))
        .environmentObject(UserManager())
}
