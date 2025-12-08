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
                    ServerHealthIndicator().environmentObject(userManager)
                    HStack{
                        Image("TowsonLogo").resizable().scaledToFit()
                            .frame(width: 120, height: 120)
                        Text("Ride")
                            .font(.largeTitle)
                            .bold()
                            .foregroundColor(.tuGold)
                        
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
                        UserLoginSheet(isLoggedIn: $isLoggedIn)
                            .environmentObject(userManager)
                    }
            }else{
                ProgressView()
            }
        }
        
    }
}

struct CreateAccount: View {
    
    @EnvironmentObject var userManager: UserManager
    @State private var fName: String = ""
    @State private var lName: String = ""
    @State private var TUid: String = ""
    @State private var password: String = ""
    @State private var confirmedPassword: String = ""
    @State private var pickedImage: UIImage? = nil
    @State private var showPhotoFlow: Bool = false
    @State private var isSubmitting: Bool = false
    @State private var statusMessage: String = ""
    @State private var errorMessage: String = ""
    @State private var showAlert: Bool = false
    
    private func clearAll(){
        fName =  ""
        lName =  ""
        TUid =  ""
        password =  ""
        confirmedPassword = ""
        pickedImage = nil
    }
    
    private var formIsValid: Bool {
        !fName.isEmpty && !lName.isEmpty && !TUid.isEmpty && !password.isEmpty && passwordConfirmed() && pickedImage != nil
    }
    
    private func passwordConfirmed()->Bool{
        if password == confirmedPassword {
            return true
        }
        return false
    }
    
    private func imageBase64String() -> String? {
        guard
            let source = pickedImage,
            let resized = source.resized(maxDimension: 640),
            let data = resized.jpegData(compressionQuality: 0.5)
        else { return nil }
        return data.base64EncodedString()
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
                VStack(spacing: 12) {
                    if let image = pickedImage {
                        Image(uiImage: image)
                            .resizable()
                            .scaledToFit()
                            .frame(maxHeight: 180)
                            .clipShape(RoundedRectangle(cornerRadius: 12))
                    }
                    
                    Button {
                        showPhotoFlow = true
                    } label: {
                        Text(pickedImage == nil ? "Add Photo (required)" : "Retake Photo")
                            .frame(maxWidth: .infinity)
                            .padding()
                            .background(.ultraThinMaterial)
                            .clipShape(RoundedRectangle(cornerRadius: 12))
                    }
                }
                .padding(.horizontal)
                
                if !statusMessage.isEmpty {
                    Text(statusMessage)
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                        .padding(.top, 4)
                }
                
                if !errorMessage.isEmpty {
                    Text(errorMessage)
                        .font(.footnote)
                        .foregroundStyle(.red)
                        .padding(.top, 4)
                }
                
                HStack{
                    Button("clear all"){
                        clearAll()
                    }.foregroundStyle(Color.red)
                    
                    Spacer()
                    
                    Button {
                        Task {
                            await submitRegistration()
                        }
                    } label: {
                        if isSubmitting {
                            ProgressView()
                        } else {
                            Text("Submit for approval")
                        }
                    }
                    .disabled(!formIsValid || isSubmitting)
                    .buttonStyle(.borderedProminent)
                }
                .padding()
                
                Spacer()
                Text("You must be a valid TU student to use this app.").font(.caption.bold()).foregroundStyle(Color.red)
            }
            .sheet(isPresented: $showPhotoFlow) {
                NavigationStack {
                    SelectPhotoSourceView(image: $pickedImage)
                }
            }
            .alert("Registration Submitted", isPresented: $showAlert) {
                Button("OK", role: .cancel) { }
            } message: {
                Text("Your account request has been sent for review. You'll be able to log in once an admin approves it.")
            }
            
        }
        
    }
    
    @MainActor
    private func submitRegistration() async {
        errorMessage = ""
        statusMessage = ""
        guard let imageString = imageBase64String() else {
            errorMessage = "Please select a photo."
            return
        }
        isSubmitting = true
        defer { isSubmitting = false }
        
        let payload = RegistrationPayload(
            tuId: TUid,
            fName: fName,
            lName: lName,
            password: password,
            imageBase64: imageString
        )
        
        do {
            _ = try await userManager.submitRegistration(payload)
            statusMessage = "Submitted for approval. We will notify you when it's approved."
            showAlert = true
            clearAll()
        } catch {
            errorMessage = error.localizedDescription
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
            .onAppear {
                // Auto-launch camera on first display for smoother flow
                if capturedImage == nil {
                    isPresentingCamera = true
                }
            }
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
        picker.sourceType = UIImagePickerController.isSourceTypeAvailable(.camera) ? .camera : .photoLibrary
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
    @Binding var image: UIImage?
    @State private var showLibrary = false
    @State private var showCamera = false
    
    private var cameraAvailable: Bool {
        UIImagePickerController.isSourceTypeAvailable(.camera)
    }

    var body: some View {
        VStack(spacing: 24) {
            Spacer()
            Text("Profile Photo")
                .font(.largeTitle.bold())

            if let ui = image {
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
                    Text(cameraAvailable ? "Take Photo" : "Camera Unavailable")
                        .frame(maxWidth: .infinity)
                        .padding()
                        .background(cameraAvailable ? .blue.opacity(0.15) : .gray.opacity(0.2))
                        .clipShape(RoundedRectangle(cornerRadius: 12))
                }
                .disabled(!cameraAvailable)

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
            
            if !cameraAvailable {
                Text("Camera not available on this device. Please choose a photo from your library.")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                    .padding(.horizontal)
            }

            Spacer()
        }
        .navigationTitle("Select Photo")
        .sheet(isPresented: $showLibrary) {
            PhotoLibraryPicker(image: $image)
        }
        .fullScreenCover(isPresented: $showCamera) {
            NavigationStack {
                confirmCamera(selectedImage: $image)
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

// MARK: - Image utilities
private extension UIImage {
    /// Resize while keeping aspect ratio, limiting the longest side to maxDimension
    func resized(maxDimension: CGFloat) -> UIImage? {
        let maxSide = max(size.width, size.height)
        guard maxSide > maxDimension else { return self }
        let scale = maxDimension / maxSide
        let newSize = CGSize(width: size.width * scale, height: size.height * scale)
        UIGraphicsBeginImageContextWithOptions(newSize, false, 1.0)
        defer { UIGraphicsEndImageContext() }
        draw(in: CGRect(origin: .zero, size: newSize))
        return UIGraphicsGetImageFromCurrentImageContext()
    }
}

#Preview{
    LoginView(isLoggedIn: .constant(false))
        .environmentObject(UserManager())
}
