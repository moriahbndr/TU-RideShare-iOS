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
    @State var loginError: String?
    @State var loginSuccess: String?
    var body : some View {
        

        HStack{
            Text("Welcome Back!")
                .padding(.top, 150)
                .font(.largeTitle)
                .bold()
                .padding(.bottom, 50)
            if let error = loginError {
                Text("\(error)").foregroundColor(.red)
                
            } else if let success = loginSuccess {
                Text("\(success)").foregroundColor(.green)
            }
        }
        
        VStack{
            if userManager.currentUser.success {
                Text("success")
            }
            HStack{
                Text("TOWSON ID: ")
                    .padding(10)
                TextField("", text: $TUid)
                    .frame(height: 5)
                    .padding()
                    .background(
                        RoundedRectangle(cornerRadius: 8)
                            .stroke(Color.gray, lineWidth: 1)
                    )
                    .padding(.trailing, 10)

            }
            .padding(.vertical, 2)
            
            HStack{
                Text("PASSWORD: ")
                    .padding(10)

                SecureField("", text: $password)
                    .frame(height: 5)
                    .padding()
                    .background(
                        RoundedRectangle(cornerRadius: 8)
                            .stroke(Color.gray, lineWidth: 1)
                    )
                    .padding(.trailing, 10)

            }


            HStack{
                
                Button{
                    Task {
                        let success = await userManager.attemptLogin(tuId: TUid, password: password)
                        if success { 
                            isLoggedIn = true
                            loginSuccess = "Success"
                            
                        } else {
                            print("Invalid credentials")
                            // will put an error message here
                            loginError = "ERROR" + "TUID: \(TUid)" + "Pasword: \(password)"
                            print(loginError ?? "")
                            
                        }
                    }
                } label: {
                    Text("Login")
                        .bold()
                        .font(.headline)
                        .foregroundColor(.black)
                        .padding(15)
                        .frame(maxWidth: .infinity)
                        .background(Color.tuGold)
                        .cornerRadius(9)
                        
                }
                .padding(20)
                .buttonStyle(.plain)
                
            }

            //.onChange(of: attemptingLogin) { _, newValue in
             //   guard newValue == true else { return }
                
            //}
        }
        
        Spacer()

    }
}

#Preview {
    UserLoginSheet(isLoggedIn: .constant(false))
        .environmentObject(UserManager())
}
