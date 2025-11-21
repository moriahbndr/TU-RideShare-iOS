//
//  LoginView.swift
//  TURideApp
//
//  Created by Anatole Dupuis on 11/10/25.
//

import SwiftUI

struct LoginView: View {
    
    @Environment(\.dismiss) private var dismiss
    @EnvironmentObject var userManager: UserManager
    @Binding var isLoggedIn: Bool
    
    
    
    @State private var isLoggingIn: Bool = false
    @State private var TUid: String = ""
    @State private var password: String = ""
    @State private var attemptingLogin: Bool = false
    @State private var errorMessage: String = ""
    @State private var showErrorBanner: Bool = false
    @State private var loginPrompt: Bool = false
    
    var body: some View{
        
        NavigationStack{
            if !userManager.isLoading{
                VStack{
                    
                    HStack{
                        Image("TowsonLogo").resizable().scaledToFit()
                            .frame(width: 120, height: 120)
                        Text("Ride")
                            .font(.largeTitle)
                            .bold()
                            .foregroundColor(.yellow)
                        
                        Text("Share")
                            .font(.largeTitle)
                            .bold()
                            
                        
                    }
                    if isLoggingIn{
                        /*VStack{
                            if userManager.currentUser.success {
                                Text("success")
                            }
                            TextField("TU ID: ", text: $TUid)
                                .padding()

                            SecureField("Password: ", text: $password)
                                .padding()

                            HStack{
                                if !TUid.isEmpty && !password.isEmpty{
                                    Button{
                                        attemptingLogin.toggle()
                                    } label: {
                                        Text("login")
                                    }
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
                        }*/
                    }
                }
                
                VStack{
                    Button {
                        isLoggingIn.toggle()
                        loginPrompt = true
                    } label: {
                        Text("Login")
                    }
                    .padding()
                    NavigationLink("Create Account") {
                        CreateAccount()
                    }
                    
                }.animation(.bouncy, value: isLoggingIn)
                    .sheet(isPresented: $loginPrompt){
                        UserLoginSheet(isLoggedIn: $loginPrompt)
                            .environmentObject(userManager)
                    }
            }else{
                ProgressView()
            }
        }
        
    }
}

struct CreateAccount: View {
    
    @State private var fName: String = ""
    @State private var lName: String = ""
    @State private var TUid: String = ""
    @State private var password: String = ""
    @State private var confirmedPassword: String = ""
    @State private var image: Image? = nil
    
    private func clearAll(){
        fName =  ""
        lName =  ""
        TUid =  ""
        password =  ""
    }
    
    private func passwordConfirmed()->Bool{
        if password == confirmedPassword {
            return true
        }
        return false
    }
    
    var body: some View{
        NavigationStack{
            
            VStack{
                Spacer()
                Text("create user").font(.largeTitle.bold())
                VStack{
                    TextField("first name: ", text: $fName)
                    TextField("last name: ", text: $lName)
                    TextField("TU ID: ", text: $TUid)
                    SecureField("Password: ", text: $password)
                    SecureField("Confirm Password", text: $confirmedPassword)
                }.padding()
                if !fName.isEmpty || !lName.isEmpty || !TUid.isEmpty || !password.isEmpty {
                    HStack{
                        Button("clear all"){
                            clearAll()
                        }.foregroundStyle(Color.red)
                        
                        if !fName.isEmpty && !lName.isEmpty && !TUid.isEmpty && !password.isEmpty && passwordConfirmed() {
                            Spacer()
                            NavigationLink("create"){
                                SelectPhotoSourceView()
                            }
                        }
                    }.padding()
                }
                else{
                    Text("please ensure to fill in all fields. Upon account creation, please wait for our team to validate your account before gaining access to the TU Ride App's full capabilities").font(.footnote)
                }
                
                Spacer()
                Text("You must be a valid TU student to use this app.").font(.caption.bold()).foregroundStyle(Color.red)
            }
            
        }
        
    }
}

struct confirmCamera: View {
    @Binding var selectedImage: UIImage?
    @State private var isPresentingCamera = false
    @State private var capturedImage: UIImage? = nil

    var body: some View {
        NavigationStack {
            ZStack {
                if let image = capturedImage {
                    // Preview captured image
                    Image(uiImage: image)
                        .resizable()
                        .scaledToFit()
                        .ignoresSafeArea()

                    VStack {
                        Spacer()
                        HStack(spacing: 16) {
                            Button(role: .destructive) {
                                // Retake
                                capturedImage = nil
                                isPresentingCamera = true
                            } label: {
                                Text("Retake")
                                    .frame(maxWidth: .infinity)
                                    .padding()
                                    .background(.ultraThinMaterial)
                                    .clipShape(RoundedRectangle(cornerRadius: 12))
                            }

                            Button {
                                if let img = capturedImage {
                                    selectedImage = img
                                }
                                // Dismiss this view
                                if let scene = UIApplication.shared.connectedScenes.first as? UIWindowScene,
                                   let window = scene.windows.first,
                                   let root = window.rootViewController {
                                    root.dismiss(animated: true)
                                }
                            } label: {
                                Text("Use Photo")
                                    .frame(maxWidth: .infinity)
                                    .padding()
                                    .background(.ultraThinMaterial)
                                    .clipShape(RoundedRectangle(cornerRadius: 12))
                            }
                        }
                        .padding()
                    }
                } else {
                    // Live camera placeholder background
                    Color.black.ignoresSafeArea()

                    VStack {
                        Spacer()
                        Button {
                            isPresentingCamera = true
                        } label: {
                            ZStack {
                                Circle()
                                    .fill(Color.white.opacity(0.15))
                                    .frame(width: 88, height: 88)
                                Circle()
                                    .fill(Color.white)
                                    .frame(width: 68, height: 68)
                            }
                        }
                        .padding(.bottom, 32)
                    }
                }
            }
            .navigationTitle("Camera")
            .navigationBarTitleDisplayMode(.inline)
            .fullScreenCover(isPresented: $isPresentingCamera) {
                CameraPicker(image: $capturedImage)
            }
        }
    }
}

// MARK: - UIKit Camera Wrapper
struct CameraPicker: UIViewControllerRepresentable {
    @Binding var image: UIImage?

    func makeCoordinator() -> Coordinator {
        Coordinator(self)
    }

    func makeUIViewController(context: Context) -> UIImagePickerController {
        let picker = UIImagePickerController()
        picker.sourceType = .camera
        picker.allowsEditing = false
        picker.delegate = context.coordinator
        return picker
    }

    func updateUIViewController(_ uiViewController: UIImagePickerController, context: Context) {}

    final class Coordinator: NSObject, UINavigationControllerDelegate, UIImagePickerControllerDelegate {
        let parent: CameraPicker
        init(_ parent: CameraPicker) { self.parent = parent }

        func imagePickerController(_ picker: UIImagePickerController, didFinishPickingMediaWithInfo info: [UIImagePickerController.InfoKey : Any]) {
            if let uiImage = info[.originalImage] as? UIImage {
                parent.image = uiImage
            }
            picker.dismiss(animated: true)
        }

        func imagePickerControllerDidCancel(_ picker: UIImagePickerController) {
            picker.dismiss(animated: true)
        }
    }
}

// MARK: - Select Photo Source
struct SelectPhotoSourceView: View {
    @State private var showLibrary = false
    @State private var pickedImage: UIImage? = nil
    @State private var showCamera = false

    var body: some View {
        VStack(spacing: 24) {
            Spacer()
            Text("Profile Photo")
                .font(.largeTitle.bold())

            if let ui = pickedImage {
                Image(uiImage: ui)
                    .resizable()
                    .scaledToFit()
                    .frame(maxHeight: 240)
                    .clipShape(RoundedRectangle(cornerRadius: 16))
                    .padding(.horizontal)
            } else {
                Image(systemName: "person.crop.circle")
                    .resizable()
                    .scaledToFit()
                    .frame(width: 120, height: 120)
                    .foregroundStyle(.secondary)
            }

            VStack(spacing: 12) {
                Button {
                    showCamera = true
                } label: {
                    Text("Take Photo")
                        .frame(maxWidth: .infinity)
                        .padding()
                        .background(.blue.opacity(0.15))
                        .clipShape(RoundedRectangle(cornerRadius: 12))
                }

                Button {
                    showLibrary = true
                } label: {
                    Text("Choose from Library")
                        .frame(maxWidth: .infinity)
                        .padding()
                        .background(.ultraThinMaterial)
                        .clipShape(RoundedRectangle(cornerRadius: 12))
                }
            }
            .padding(.horizontal)

            Spacer()
        }
        .navigationTitle("Select Photo")
        .sheet(isPresented: $showLibrary) {
            PhotoLibraryPicker(image: $pickedImage)
        }
        .fullScreenCover(isPresented: $showCamera) {
            NavigationStack {
                confirmCamera(selectedImage: $pickedImage)
            }
        }
    }
}

// MARK: - UIKit Photo Library Wrapper
struct PhotoLibraryPicker: UIViewControllerRepresentable {
    @Binding var image: UIImage?

    func makeCoordinator() -> Coordinator { Coordinator(self) }

    func makeUIViewController(context: Context) -> UIImagePickerController {
        let picker = UIImagePickerController()
        picker.sourceType = .photoLibrary
        picker.allowsEditing = false
        picker.delegate = context.coordinator
        return picker
    }

    func updateUIViewController(_ uiViewController: UIImagePickerController, context: Context) {}

    final class Coordinator: NSObject, UINavigationControllerDelegate, UIImagePickerControllerDelegate {
        let parent: PhotoLibraryPicker
        init(_ parent: PhotoLibraryPicker) { self.parent = parent }

        func imagePickerController(_ picker: UIImagePickerController, didFinishPickingMediaWithInfo info: [UIImagePickerController.InfoKey : Any]) {
            if let uiImage = info[.originalImage] as? UIImage {
                parent.image = uiImage
            }
            picker.dismiss(animated: true)
        }

        func imagePickerControllerDidCancel(_ picker: UIImagePickerController) {
            picker.dismiss(animated: true)
        }
    }
}

#Preview{
    LoginView(isLoggedIn: .constant(false))
        .environmentObject(UserManager())
}
