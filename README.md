# TU-Ride-sharing-App
Our goal is to develop a Towson University Ride-sharing app that allows students to safely share rides with other students within the university. This will help reduce transportation costs, promote community engagement, and increase accessibility to both on-campus and off-campus events.  Students will be able to register with their Towson credentials, have the option of being a driver or a rider, and coordinate carpools to local destinations or university-sponsored events. We hope to enhance sustainability, reduce parking congestion and foster a sense of connected campus community.  

## Authenticating API Requests

All endpoints exposed through `https://turideserver.duckdns.org` are protected with HTTP Basic Authentication. The default operator credentials are:

- Username: `admin`
- Password: `irani435`

### Curl example

```bash
curl -u admin:irani435 https://turideserver.duckdns.org/health
```

### Swift example

```swift
let credentials = "admin:irani435"
let token = Data(credentials.utf8).base64EncodedString()
var request = URLRequest(url: URL(string: "https://turideserver.duckdns.org/login")!)
request.httpMethod = "POST"
request.setValue("application/json", forHTTPHeaderField: "Content-Type")
request.setValue("Basic \(token)", forHTTPHeaderField: "Authorization")
request.httpBody = try JSONEncoder().encode([
    "tuId": tuId,
    "password": password
])

let (data, response) = try await URLSession.shared.data(for: request)
```

Store the `Authorization` token (or the username/password pair) securely using the iOS Keychain so the app can restore the login state automatically when it reopens.
