//
//  Events.swift
//  TURideApp
//
//  Created by Jumoke Omoshebi on 11/30/25.
//

import Foundation

struct TUEvent: Identifiable, Hashable {
    let id = UUID()
    let title: String
    let location: String
    let date: Date
    let description: String
    
    var dateString: String {
        let df = DateFormatter()
        df.dateStyle = .medium
        df.timeStyle = .short
        return df.string(from: date)
    }
}
