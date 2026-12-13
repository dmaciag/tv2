import SwiftUI
import TV2Core

struct ChartToolbar: View {
    @Bindable var model: ChartModel
    @FocusState private var editing: Bool

    var body: some View {
        HStack(spacing: 8) {
            TextField("Ticker or formula", text: $model.tickerInput)
                .textFieldStyle(.roundedBorder)
                .textInputAutocapitalization(.characters)
                .autocorrectionDisabled()
                .keyboardType(.asciiCapable)
                .submitLabel(.search)
                .focused($editing)
                .onSubmit { model.submit() }
            if editing {
                Button("Load") {
                    editing = false
                    model.submit()
                }
            } else {
                timeframeMenu
                toolsMenu
            }
        }
        .padding(.horizontal, 8)
        .padding(.top, 4)
    }

    private var timeframeMenu: some View {
        Menu {
            ForEach(Timeframe.allCases) { real in
                let synthetic = ChartTimeframe.synthetic.filter { $0.base == real }
                Menu(real.label) {
                    ForEach([ChartTimeframe(real)] + synthetic) { timeframe in
                        Button {
                            model.select(timeframe)
                        } label: {
                            let name = timeframe.isSynthetic ? "\(timeframe.label) (synthetic)" : timeframe.label
                            if timeframe == model.timeframe {
                                Label(name, systemImage: "checkmark")
                            } else {
                                Text(name)
                            }
                        }
                    }
                }
            }
        } label: {
            Text(model.timeframe.label).bold().frame(minWidth: 34)
        }
        .buttonStyle(.bordered)
    }

    private var toolsMenu: some View {
        Menu {
            Button("Add to Saved views", systemImage: "star") { model.saveView() }
                .disabled(model.data == nil || model.alreadySaved)
            Button("Reload", systemImage: "arrow.clockwise") { model.load() }
            Toggle("Force download", isOn: $model.force)
            Toggle("Log scale", isOn: $model.logScale)
            Button("Fit all", systemImage: "arrow.left.and.right") { model.fitAll() }
            Divider()
            Button("Change", systemImage: "arrow.up.and.down") { model.startChange() }
            Button(model.zeroFactor == nil ? "Zero base" : "Zero base off", systemImage: "1.circle") {
                model.toggleZeroBase()
            }
            Button(model.fractalHint == nil ? "Fractal" : "Clear fractal", systemImage: "square.on.square") {
                model.toggleFractal()
            }
            explodeMenu
        } label: {
            Image(systemName: "ellipsis.circle").font(.title2)
        }
        .disabled(model.candles.isEmpty && model.error == nil)
    }

    @ViewBuilder
    private var explodeMenu: some View {
        if model.explodeTargets.isEmpty {
            Section(model.data?.timeframe.base.explodeUnavailableReason ?? "Explode is not available") {
                Button("Explode", systemImage: "burst") {}.disabled(true)
            }
        } else {
            Menu("Explode", systemImage: "burst") {
                ForEach(Scenario.allCases) { scenario in
                    Button(scenario.name) { model.explode(scenario) }
                }
                Divider()
                Picker("Into", selection: Binding(
                    get: { model.chosenExplodeTarget ?? .hour1 },
                    set: { model.explodeInto = $0 }
                )) {
                    ForEach(model.explodeTargets) { Text($0.label).tag($0) }
                }
                .pickerStyle(.menu)
                Picker("Variation", selection: $model.variation) {
                    ForEach(Variation.allCases) { Text($0.label).tag($0) }
                }
                .pickerStyle(.menu)
                if model.explosion != nil {
                    Button("Back to real bars") { model.backToRealBars() }
                }
            }
        }
    }
}
