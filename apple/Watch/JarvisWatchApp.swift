// App per Apple Watch: tocca il reattore, detti la richiesta, l'orologio ti legge la risposta di Jarvis.
// Tre pagine verticali (Digital Crown): reattore, dialogo, sistemi del PC. Grafica in apple/Shared/HUD.swift.
import SwiftUI

@main
struct JarvisWatchApp: App {
    init() { Collegamento.condiviso.avvia() }

    var body: some Scene {
        WindowGroup { SchermataOrologio() }
    }
}

enum PaginaOrologio: Hashable {
    case reattore, dialogo, sistemi
}

struct SchermataOrologio: View {
    @StateObject private var conversazione = Conversazione()
    @Environment(\.scenePhase) private var fase
    @State private var pagina = PaginaOrologio.reattore

    var body: some View {
        TabView(selection: $pagina) {
            PaginaReattoreOrologio(conversazione: conversazione)
                .tag(PaginaOrologio.reattore)
            PaginaDialogoOrologio(conversazione: conversazione)
                .tag(PaginaOrologio.dialogo)
            PaginaSistemiOrologio(conversazione: conversazione)
                .tag(PaginaOrologio.sistemi)
        }
        .tabViewStyle(.verticalPage)
        .onAppear {
            // solo per gli screenshot (workflow jarvis-screenshot.yml): -demoDomanda "…" -demoPagina dialogo|sistemi
            let demo = UserDefaults.standard
            if let domanda = demo.string(forKey: "demoDomanda") {
                DispatchQueue.main.asyncAfter(deadline: .now() + 2) { conversazione.invia(domanda) }
            }
            switch demo.string(forKey: "demoPagina") {
            case "dialogo": pagina = .dialogo
            case "sistemi": pagina = .sistemi
            default: break
            }
        }
        .onChange(of: fase, initial: true) { _, nuova in
            if nuova == .active { conversazione.avviaMonitor(ogni: 5) } else { conversazione.fermaMonitor() }
        }
        .onChange(of: conversazione.conferma?.id) { _, id in
            if id != nil { withAnimation { pagina = .reattore } }
        }
        .sensoryFeedback(.warning, trigger: conversazione.conferma?.id)
        .sensoryFeedback(.success, trigger: conversazione.messaggi.last(where: { $0.chi == "jarvis" })?.id)
    }
}

/// Sfondo delle pagine: nero (schermo OLED) con un alone del colore dello stato.
struct SfondoOrologio: View {
    let tinta: Color

    var body: some View {
        RadialGradient(colors: [tinta.opacity(0.28), .black], center: UnitPoint(x: 0.5, y: 0.35),
                       startRadius: 0, endRadius: 140)
            .animation(.easeInOut(duration: 0.8), value: tinta)
    }
}

// MARK: - Reattore

struct PaginaReattoreOrologio: View {
    @ObservedObject var conversazione: Conversazione

    var body: some View {
        Group {
            if let c = conversazione.conferma {
                ConfermaOrologio(conferma: c, conversazione: conversazione)
                    .transition(.scale(scale: 0.85).combined(with: .opacity))
            } else {
                principale
                    .transition(.opacity)
            }
        }
        .animation(.spring(response: 0.45, dampingFraction: 0.82), value: conversazione.conferma?.id)
        .containerBackground(for: .tabView) { SfondoOrologio(tinta: HUD.tinta(conversazione.modo)) }
    }

    private var principale: some View {
        VStack(spacing: 4) {
            TextFieldLink(prompt: Text("Dimmi pure")) {
                Reattore(modo: conversazione.modo, fotogrammi: 30)
                    .frame(width: 108, height: 108)
            } onSubmit: { testo in
                conversazione.zitto()
                conversazione.invia(testo)
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Parla a Jarvis")
            Text(conversazione.modo.etichetta)
                .font(HUD.mono(9, .semibold))
                .tracking(1.5)
                .foregroundStyle(HUD.tinta(conversazione.modo))
                .lineLimit(1)
                .minimumScaleFactor(0.7)
                .contentTransition(.opacity)
                .animation(.easeInOut(duration: 0.3), value: conversazione.modo)
            UltimaRisposta(conversazione: conversazione)
        }
    }
}

struct UltimaRisposta: View {
    @ObservedObject var conversazione: Conversazione

    var body: some View {
        if !Impostazioni.completa {
            Text("Apri Jarvis sull'iPhone e salva indirizzo e chiave.")
                .font(.footnote)
                .foregroundStyle(HUD.ambra)
                .multilineTextAlignment(.center)
        } else if let m = conversazione.messaggi.last(where: { $0.chi == "jarvis" || $0.chi == "errore" }) {
            TestoScritto(testo: m.testo, inizio: m.creato)
                .font(.footnote)
                .foregroundStyle(m.chi == "errore" ? HUD.rosso : HUD.testo)
                .lineLimit(3)
                .multilineTextAlignment(.center)
                .id(m.id)
                .transition(.ologramma)
        } else {
            Text("Tocca il reattore")
                .font(.footnote)
                .foregroundStyle(HUD.ciano.opacity(0.6))
        }
    }
}

// MARK: - Conferma

struct ConfermaOrologio: View {
    let conferma: Conferma
    @ObservedObject var conversazione: Conversazione
    @State private var pulsa = false

    private var tinta: Color { conferma.eDomanda ? HUD.ciano : (conferma.delicata ? HUD.rosso : HUD.ambra) }

    var body: some View {
        ScrollView {
            VStack(spacing: 8) {
                Image(systemName: conferma.eDomanda ? "questionmark.diamond.fill" : "exclamationmark.triangle.fill")
                    .font(.system(size: 26))
                    .foregroundStyle(tinta)
                    .scaleEffect(pulsa ? 1.12 : 0.92)
                    .shadow(color: tinta, radius: pulsa ? 8 : 2)
                Etichetta(conferma.eDomanda ? "Domanda" : "Conferma", colore: tinta, dimensione: 9)
                Text(conferma.eDomanda ? conferma.descrizione : "Devo " + conferma.cosa + ".")
                    .font(.footnote.weight(.semibold))
                    .multilineTextAlignment(.center)
                    .foregroundStyle(HUD.testo)
                pulsanti
            }
        }
        .onAppear {
            withAnimation(.easeInOut(duration: 0.7).repeatForever(autoreverses: true)) { pulsa = true }
        }
    }

    @ViewBuilder
    private var pulsanti: some View {
        if conferma.eDomanda && !conferma.scelte.isEmpty {
            ForEach(conferma.scelte, id: \.self) { opzione in
                Button(opzione) { conversazione.scegli(opzione) }
                    .tint(HUD.ciano)
            }
        } else {
            HStack(spacing: 6) {
                Button("No") { conversazione.rispondi(false) }
                    .tint(HUD.rosso)
                Button("Sì") { conversazione.rispondi(true) }
                    .tint(conferma.eDomanda ? HUD.ciano : tinta)
                    .buttonStyle(.borderedProminent)
            }
            if conferma.puoiSempre {
                Button("Sì, sempre") { conversazione.rispondi(true, sempre: true) }
                    .tint(HUD.ciano)
                    .font(.footnote)
            }
        }
    }
}

// MARK: - Dialogo

struct PaginaDialogoOrologio: View {
    @ObservedObject var conversazione: Conversazione

    private var ultimi: [Messaggio] {
        Array(conversazione.messaggi.suffix(10))
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 8) {
                Etichetta("Dialogo", dimensione: 9)
                if ultimi.isEmpty {
                    Text("Ancora niente: tocca il reattore e parla.")
                        .font(.footnote)
                        .foregroundStyle(HUD.testo.opacity(0.6))
                }
                ForEach(ultimi) { m in
                    RigaOrologio(messaggio: m)
                        .transition(.ologramma)
                }
                if conversazione.lavoro {
                    Button {
                        conversazione.interrompi()
                    } label: {
                        Label("Ferma Jarvis", systemImage: "stop.circle")
                    }
                    .tint(HUD.rosso)
                    .padding(.top, 4)
                }
            }
            .animation(.spring(response: 0.5, dampingFraction: 0.85), value: conversazione.messaggi.count)
        }
        .defaultScrollAnchor(.bottom)
        .containerBackground(for: .tabView) { SfondoOrologio(tinta: HUD.ciano) }
    }
}

struct RigaOrologio: View {
    let messaggio: Messaggio

    private var daUtente: Bool { messaggio.chi == "utente" }

    private var colore: Color {
        switch messaggio.chi {
        case "utente": return HUD.ciano
        case "errore": return HUD.rosso
        case "azione": return HUD.ambra
        default: return HUD.testo
        }
    }

    var body: some View {
        HStack(alignment: .top, spacing: 6) {
            Rectangle()
                .fill(messaggio.chi == "jarvis" ? HUD.ciano : colore)
                .frame(width: 2)
                .shadow(color: HUD.ciano, radius: 2)
            Text(messaggio.testo)
                .font(messaggio.chi == "azione" ? HUD.mono(10) : (daUtente ? .footnote : .body))
                .foregroundStyle(colore)
        }
        .fixedSize(horizontal: false, vertical: true)
        .frame(maxWidth: .infinity, alignment: .leading)
        .opacity(daUtente ? 0.85 : 1)
    }
}

// MARK: - Sistemi

struct PaginaSistemiOrologio: View {
    @ObservedObject var conversazione: Conversazione

    var body: some View {
        ScrollView {
            VStack(spacing: 10) {
                Etichetta("Sistemi", dimensione: 9)
                if let pc = conversazione.sistemi?.pc {
                    HStack(spacing: 4) {
                        Indicatore(titolo: "CPU", valore: pc.cpu?.carico.map { $0 / 100 },
                                   testo: percento(pc.cpu?.carico), sotto: gradi(pc.cpu?.temp),
                                   tinta: coloreTemperatura(pc.cpu?.temp, soglia: 85), lato: 72)
                        Indicatore(titolo: "GPU", valore: pc.gpu?.carico.map { $0 / 100 },
                                   testo: percento(pc.gpu?.carico), sotto: gradi(pc.gpu?.temp),
                                   tinta: coloreTemperatura(pc.gpu?.temp, soglia: 83), lato: 72)
                    }
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Etichetta("RAM", dimensione: 8)
                            Spacer()
                            if let f = pc.ram?.frazione { Text(percento(f * 100)).font(HUD.mono(10, .bold)) }
                        }
                        BarraSegmenti(frazione: pc.ram?.frazione, segmenti: 16)
                    }
                    if let fps = pc.fps?.ora {
                        HStack(alignment: .lastTextBaseline) {
                            Text("\(Int(fps.rounded()))")
                                .font(HUD.mono(26, .bold))
                                .contentTransition(.numericText())
                            Etichetta("FPS", dimensione: 9)
                        }
                    }
                } else {
                    Text(conversazione.collegato == false ? "PC non raggiungibile." : "In attesa dei dati…")
                        .font(.footnote)
                        .foregroundStyle(HUD.testo.opacity(0.7))
                }
                if conversazione.sistemi?.rapporto != nil {
                    Button {
                        conversazione.leggiRapporto()
                    } label: {
                        Label("Rapporto", systemImage: "waveform")
                    }
                    .tint(HUD.ciano)
                }
            }
            .foregroundStyle(HUD.testo)
            .animation(.spring(response: 0.6, dampingFraction: 0.85), value: conversazione.sistemi)
        }
        .containerBackground(for: .tabView) { SfondoOrologio(tinta: HUD.ciano) }
    }
}
