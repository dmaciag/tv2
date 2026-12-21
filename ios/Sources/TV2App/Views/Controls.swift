import SwiftUI
import TV2Core

/// A small bordered button like the web toolbar's.
struct ToolButtonStyle: ButtonStyle {
    let theme: ChartTheme
    var active = false

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.system(size: 13))
            .lineLimit(1)
            .padding(.horizontal, 10)
            .frame(height: 32)
            .foregroundStyle(active ? theme.accent : theme.text)
            .background(configuration.isPressed ? theme.grid : .clear, in: RoundedRectangle(cornerRadius: 4))
            .overlay(RoundedRectangle(cornerRadius: 4).stroke(active ? theme.accent : theme.border))
            .opacity(configuration.isPressed ? 0.8 : 1)
    }
}

/// A menu that looks like a `ToolButtonStyle` button.
struct ToolMenuLabel: View {
    let title: String
    let theme: ChartTheme
    var active = false

    var body: some View {
        HStack(spacing: 4) {
            Text(title)
            Image(systemName: "chevron.down").font(.system(size: 9))
        }
        .font(.system(size: 13))
        .padding(.horizontal, 10)
        .frame(height: 32)
        .foregroundStyle(active ? theme.accent : theme.text)
        .overlay(RoundedRectangle(cornerRadius: 4).stroke(active ? theme.accent : theme.border))
    }
}
