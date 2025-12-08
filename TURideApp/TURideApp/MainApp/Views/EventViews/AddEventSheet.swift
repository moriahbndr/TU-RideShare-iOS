//
//  AddEventSheet.swift
//  TURideApp
//
//  Created by Jumoke Omoshebi on 11/30/25.
//

import SwiftUI

struct AddEventSheet: View{
    @Environment(\.dismiss) private var dismiss
    
    @State private var title: String = ""
    @State private var location: String = ""
    @State private var date: Date = Date()
    @State private var description: String = ""
    
    let onSave: (TUEvent) -> Void
    
    var body: some View {
        NavigationStack{
            Form {
                Section ("Event Info") {
                    TextField("Title", text: $title)
                    TextField("Location", text: $location)
                    DatePicker("Date & Time", selection: $date)
                }
                
                Section("Description"){
                    TextField("Short description", text: $description, axis: .vertical)
                        .lineLimit(3, reservesSpace: true)
                }
            }
            .navigationTitle("Add Event")
            .toolbar {
                ToolbarItem(placement: .cancellationAction){
                    Button("Cancel") { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction){
                    Button("Save"){
                        let newEvent = TUEvent(
                            title: title.trimmingCharacters(in: .whitespacesAndNewlines),
                            location: location.trimmingCharacters(in: .whitespacesAndNewlines),
                            date: date,
                            description: description.trimmingCharacters(in: .whitespacesAndNewlines)
                        )
                        onSave(newEvent)
                        dismiss()
                    }
                    .disabled(title.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ||
                              location.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                }
            }
        }
    }
}
