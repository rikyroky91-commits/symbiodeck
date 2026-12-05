// App per iPhone: HUD di Jarvis (reattore, dialogo, sistemi del PC), pulsante per parlare, impostazioni (che passano
// anche all'orologio). Grafica in apple/Shared/HUD.swift.
import Speech
import SwiftUI

@main
struct JarvisApp: App {
    init() { Collegamento.condiviso.avvia() }

    var body: some Scene {
        WindowGroup {
            SchermataPrincipale()
                .preferredColorScheme(.dark)
                .tint(HUD.ciano)
        }
    }
}

// MARK: - Dettatura (riconoscimento vocale italiano di iOS)

@MainActor
final class Dettatura: ObservableObject {
    @Published var testo = ""
    @Published var attiva = false
    @Published var livello: Double = 0
    @Published var errore: String?

    /// Chiamata quando smetti di parlare per un attimo: il testo capito parte da solo.
    var finito: (String) -> Void = { _ in }

    private let riconoscitore = SFSpeechRecognizer(locale: Locale(identifier: "it-IT"))
    private let motore = AVAudioEngine()
    private var richiesta: SFSpeechAudioBufferRecognitionRequest?
    private var compito: SFSpeechRecognitionTask?
    private var guardia: Task<Void, Never>?
    private var ultimoCambio = Date()
    private var partenza = Date()

    func avvia() {
        errore = nil
        Task {
            guard await Dettatura.permessoDettatura() == .authorized else {
                errore = "Permesso di riconoscimento vocale negato: attivalo in Impostazioni > Jarvis."
                return
            }
            guard await AVAudioApplication.requestRecordPermission() else {
                errore = "Permesso del microfono negato: attivalo in Impostazioni > Jarvis."
                return
            }
            inizia()
        }
    }

    nonisolated private static func permessoDettatura() async -> SFSpeechRecognizerAuthorizationStatus {
        await withCheckedContinuation { c in
            SFSpeechRecognizer.requestAuthorization { stato in c.resume(returning: stato) }
        }
    }

    /// Il blocco che riceve l'audio gira su un thread dell'audio: si crea fuori dal MainActor.
    nonisolated private static func ascoltatore(_ r: SFSpeechAudioBufferRecognitionRequest,
                                                livello: @escaping @Sendable (Double) -> Void) -> AVAudioNodeTapBlock {
        return { buffer, _ in
            r.append(buffer)
            guard let canale = buffer.floatChannelData?[0], buffer.frameLength > 0 else { return }
            let n = Int(buffer.frameLength)
            var somma: Float = 0
            for i in 0..<n { somma += canale[i] * canale[i] }
            let rms = sqrt(somma / Float(n))
            livello(min(1, Double(rms) * 9))
        }
    }

    nonisolated private static func trascrittore(_ testo: @escaping @Sendable (String) -> Void)
        -> @Sendable (SFSpeechRecognitionResult?, Error?) -> Void {
        return { risultato, _ in
            guard let risultato else { return }
            testo(risultato.bestTranscription.formattedString)
        }
    }

    private func inizia() {
        guard let riconoscitore, riconoscitore.isAvailable else { errore = "Riconoscimento vocale non disponibile."; return }
        testo = ""
        livello = 0
        do {
            let sessione = AVAudioSession.sharedInstance()
            try sessione.setCategory(.record, mode: .measurement, options: .duckOthers)
            try sessione.setActive(true, options: .notifyOthersOnDeactivation)
            let r = SFSpeechAudioBufferRecognitionRequest()
            r.shouldReportPartialResults = true
            richiesta = r
            let ingresso = motore.inputNode
            let formato = ingresso.outputFormat(forBus: 0)
            let tap = Dettatura.ascoltatore(r) { [weak self] l in
                Task { @MainActor in self?.nuovoLivello(l) }
            }
            ingresso.installTap(onBus: 0, bufferSize: 1024, format: formato, block: tap)
            motore.prepare()
            try motore.start()
            attiva = true
            partenza = Date()
            ultimoCambio = Date()
            compito = riconoscitore.recognitionTask(with: r, resultHandler: Dettatura.trascrittore { [weak self] t in
                Task { @MainActor in self?.nuovoTesto(t) }
            })
            sorveglia()
        } catch {
            errore = error.localizedDescription
            ferma()
        }
    }

    private func nuovoLivello(_ l: Double) {
        guard attiva else { return }
        livello = livello * 0.55 + l * 0.45
    }

    private func nuovoTesto(_ t: String) {
        guard attiva, t != testo else { return }
        testo = t
        ultimoCambio = Date()
    }

    /// Dopo 1,6 s di silenzio con del testo capito (o dopo 40 s in tutto) la frase parte da sola.
    private func sorveglia() {
        guardia?.cancel()
        guardia = Task {
            while !Task.isCancelled && attiva {
                try? await Task.sleep(nanoseconds: 250_000_000)
                let silenzio = Date().timeIntervalSince(ultimoCambio)
                let tanto = Date().timeIntervalSince(partenza)
                if (!testo.isEmpty && silenzio > 1.6) || tanto > 40 {
                    finito(ferma())
                    return
                }
                if testo.isEmpty && tanto > 8 {   // nessuna parola: si chiude senza mandare niente
                    ferma()
                    return
                }
            }
        }
    }

    /// Ferma l'ascolto e restituisce il testo capito.
    @discardableResult
    func ferma() -> String {
        guardia?.cancel()
        guardia = nil
        if motore.isRunning {
            motore.stop()
            motore.inputNode.removeTap(onBus: 0)
        }
        richiesta?.endAudio()
        compito?.cancel()
        richiesta = nil
        compito = nil
        attiva = false
        livello = 0
        try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
        return testo
    }
}

// MARK: - Schermata principale

enum Pagina: Hashable {
    case dialogo, sistemi
}

struct SchermataPrincipale: View {
    @StateObject private var conversazione = Conversazione()
    @StateObject private var dettatura = Dettatura()
    @Environment(\.scenePhase) private var fase
    @State private var scritto = ""
    @State private var impostazioni = false
    @State private var pagina: Pagina? = .dialogo
    @State private var avviato = false
    @FocusState private var tastiera: Bool

    private var modo: Modo { dettatura.attiva ? .ascolto : conversazione.modo }

    var body: some View {
        ZStack {
            SfondoHUD(tinta: HUD.tinta(modo))
            VStack(spacing: 0) {
                Intestazione(conversazione: conversazione, impostazioni: $impostazioni)
                Selettore(pagina: $pagina)
                pagine
                barra
            }
            if let c = conversazione.conferma {
                PannelloConferma(conferma: c, scadenza: conversazione.scadenza,
                                 rispondi: { ok, sempre in conversazione.rispondi(ok, sempre: sempre) },
                                 scegli: { conversazione.scegli($0) })
                    .transition(.asymmetric(insertion: .move(edge: .bottom).combined(with: .opacity),
                                            removal: .opacity.combined(with: .scale(scale: 0.9))))
                    .zIndex(2)
            }
            if !avviato {
                Avvio { withAnimation(.easeOut(duration: 0.5)) { avviato = true } }
                    .transition(.opacity.combined(with: .scale(scale: 1.12)))
                    .zIndex(3)
            }
        }
        .animation(.spring(response: 0.5, dampingFraction: 0.85), value: conversazione.conferma?.id)
        .sheet(isPresented: $impostazioni) { SchermataImpostazioni() }
        .onChange(of: fase, initial: true) { _, nuova in
            if nuova == .active { conversazione.avviaMonitor() } else { conversazione.fermaMonitor() }
        }
        .onChange(of: dettatura.attiva) { _, attiva in conversazione.ascolta = attiva }
        .onChange(of: avviato) { _, pronto in
            if pronto && !Impostazioni.completa { impostazioni = true }
        }
        .onAppear {
            dettatura.finito = { testo in conversazione.invia(testo) }
            // solo per gli screenshot (workflow jarvis-screenshot.yml): -demoDomanda "…" -demoPagina sistemi
            let demo = UserDefaults.standard
            if let domanda = demo.string(forKey: "demoDomanda") {
                DispatchQueue.main.asyncAfter(deadline: .now() + 4) { conversazione.invia(domanda) }
            }
            if demo.string(forKey: "demoPagina") == "sistemi" {
                DispatchQueue.main.asyncAfter(deadline: .now() + 6) { withAnimation { pagina = .sistemi } }
            }
        }
        .sensoryFeedback(.impact(weight: .light), trigger: conversazione.messaggi.count)
        .sensoryFeedback(.warning, trigger: conversazione.conferma?.id)
        .sensoryFeedback(.start, trigger: dettatura.attiva)
    }

    private var pagine: some View {
        ScrollView(.horizontal) {
            HStack(spacing: 0) {
                PaginaDialogo(conversazione: conversazione, dettatura: dettatura, modo: modo, parla: parla)
                    .containerRelativeFrame(.horizontal)
                    .id(Pagina.dialogo)
                    .scrollTransition(axis: .horizontal) { c, fase in
                        c.rotation3DEffect(.degrees(fase.value * -28), axis: (x: 0, y: 1, z: 0))
                            .scaleEffect(1 - abs(fase.value) * 0.12)
                            .opacity(1 - abs(fase.value) * 0.6)
                    }
                PaginaSistemi(conversazione: conversazione)
                    .containerRelativeFrame(.horizontal)
                    .id(Pagina.sistemi)
                    .scrollTransition(axis: .horizontal) { c, fase in
                        c.rotation3DEffect(.degrees(fase.value * -28), axis: (x: 0, y: 1, z: 0))
                            .scaleEffect(1 - abs(fase.value) * 0.12)
                            .opacity(1 - abs(fase.value) * 0.6)
                    }
            }
            .scrollTargetLayout()
        }
        .scrollTargetBehavior(.paging)
        .scrollPosition(id: $pagina)
        .scrollIndicators(.hidden)
    }

    private var barra: some View {
        HStack(spacing: 10) {
            TextField("", text: $scritto, prompt: Text("Scrivi a Jarvis…").foregroundStyle(HUD.ciano.opacity(0.45)))
                .font(.callout)
                .foregroundStyle(HUD.testo)
                .padding(.horizontal, 12)
                .padding(.vertical, 11)
                .background {
                    ZStack {
                        Smussato(taglio: 8).fill(Color.black.opacity(0.55))
                        Smussato(taglio: 8).stroke(HUD.ciano.opacity(tastiera ? 0.85 : 0.3), lineWidth: 1)
                    }
                }
                .focused($tastiera)
                .submitLabel(.send)
                .onSubmit(mandaScritto)
            if scritto.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                PulsanteMicrofono(attivo: dettatura.attiva, livello: dettatura.livello, azione: parla)
                    .transition(.scale.combined(with: .opacity))
            } else {
                Button(action: mandaScritto) {
                    Image(systemName: "arrow.up")
                        .font(.system(size: 20, weight: .bold))
                        .foregroundStyle(.black)
                        .frame(width: 54, height: 54)
                        .background(Circle().fill(HUD.ciano))
                        .shadow(color: HUD.ciano.opacity(0.7), radius: 10)
                }
                .transition(.scale.combined(with: .opacity))
            }
        }
        .animation(.spring(response: 0.35, dampingFraction: 0.8), value: scritto.isEmpty)
        .padding(.horizontal, 14)
        .padding(.top, 10)
        .padding(.bottom, 8)
        .background {
            ZStack(alignment: .top) {
                Color.black.opacity(0.45)
                LinearGradient(colors: [.clear, HUD.tinta(modo).opacity(0.7), .clear], startPoint: .leading,
                               endPoint: .trailing)
                    .frame(height: 1)
            }
            .ignoresSafeArea(edges: .bottom)
        }
    }

    private func mandaScritto() {
        conversazione.zitto()
        conversazione.invia(scritto)
        scritto = ""
        withAnimation { pagina = .dialogo }
    }

    private func parla() {
        if dettatura.attiva {
            conversazione.invia(dettatura.ferma())
        } else {
            conversazione.zitto()
            tastiera = false
            withAnimation { pagina = .dialogo }
            dettatura.avvia()
        }
    }
}

// MARK: - Intestazione e selettore

struct Intestazione: View {
    @ObservedObject var conversazione: Conversazione
    @Binding var impostazioni: Bool

    var body: some View {
        HStack(alignment: .center) {
            Button {
                conversazione.leggiAdAltaVoce.toggle()
                if !conversazione.leggiAdAltaVoce { conversazione.zitto() }
            } label: {
                Image(systemName: conversazione.leggiAdAltaVoce ? "speaker.wave.2.fill" : "speaker.slash.fill")
                    .contentTransition(.symbolEffect(.replace))
                    .frame(width: 40, height: 40)
                    .background(Smussato(taglio: 6).stroke(HUD.ciano.opacity(0.4), lineWidth: 1))
            }
            Spacer()
            VStack(spacing: 3) {
                Text("J.A.R.V.I.S.")
                    .font(HUD.mono(17, .bold))
                    .tracking(5)
                    .foregroundStyle(HUD.testo)
                    .shadow(color: HUD.ciano.opacity(0.8), radius: 6)
                StatoCollegamento(collegato: conversazione.collegato)
            }
            Spacer()
            Menu {
                Button(role: .destructive) { conversazione.interrompi() } label: {
                    Label("Ferma Jarvis sul PC", systemImage: "stop.circle")
                }
                Button { conversazione.nuovaConversazione() } label: {
                    Label("Nuova conversazione", systemImage: "arrow.counterclockwise")
                }
                Divider()
                Button { impostazioni = true } label: {
                    Label("Impostazioni", systemImage: "gearshape")
                }
            } label: {
                Image(systemName: "slider.horizontal.3")
                    .frame(width: 40, height: 40)
                    .background(Smussato(taglio: 6).stroke(HUD.ciano.opacity(0.4), lineWidth: 1))
            }
        }
        .font(.system(size: 16, weight: .semibold))
        .foregroundStyle(HUD.ciano)
        .padding(.horizontal, 16)
        .padding(.top, 6)
    }
}

struct StatoCollegamento: View {
    let collegato: Bool?
    @State private var lampeggia = false

    private var colore: Color {
        switch collegato {
        case .some(true): return HUD.verde
        case .some(false): return HUD.rosso
        case .none: return HUD.spento
        }
    }

    private var testo: String {
        switch collegato {
        case .some(true): return "ONLINE · " + Impostazioni.indirizzo
        case .some(false): return "PC NON RAGGIUNGIBILE"
        case .none: return Impostazioni.completa ? "COLLEGAMENTO…" : "DA CONFIGURARE"
        }
    }

    var body: some View {
        HStack(spacing: 5) {
            Circle()
                .fill(colore)
                .frame(width: 6, height: 6)
                .shadow(color: colore, radius: lampeggia ? 5 : 1)
                .opacity(lampeggia ? 1 : 0.5)
            Text(testo)
                .font(HUD.mono(9, .medium))
                .tracking(1.5)
                .foregroundStyle(colore.opacity(0.9))
                .lineLimit(1)
        }
        .animation(.easeInOut(duration: 0.3), value: collegato)
        .onAppear {
            withAnimation(.easeInOut(duration: 0.9).repeatForever(autoreverses: true)) { lampeggia = true }
        }
    }
}

struct Selettore: View {
    @Binding var pagina: Pagina?
    @Namespace private var spazio

    var body: some View {
        HStack(spacing: 0) {
            voce("DIALOGO", .dialogo)
            voce("SISTEMI", .sistemi)
        }
        .padding(.horizontal, 60)
        .padding(.top, 10)
    }

    private func voce(_ titolo: String, _ p: Pagina) -> some View {
        let scelta = (pagina ?? .dialogo) == p
        return Button {
            withAnimation(.spring(response: 0.45, dampingFraction: 0.85)) { pagina = p }
        } label: {
            VStack(spacing: 6) {
                Text(titolo)
                    .font(HUD.mono(11, .bold))
                    .tracking(3)
                    .foregroundStyle(scelta ? HUD.ciano : HUD.ciano.opacity(0.35))
                ZStack {
                    Rectangle().fill(HUD.ciano.opacity(0.12)).frame(height: 1)
                    if scelta {
                        Rectangle()
                            .fill(HUD.ciano)
                            .frame(height: 2)
                            .shadow(color: HUD.ciano, radius: 4)
                            .matchedGeometryEffect(id: "linea", in: spazio)
                    }
                }
            }
            .frame(maxWidth: .infinity)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }
}

// MARK: - Pagina del dialogo

struct PaginaDialogo: View {
    @ObservedObject var conversazione: Conversazione
    @ObservedObject var dettatura: Dettatura
    let modo: Modo
    let parla: () -> Void

    private var compatto: Bool { !conversazione.messaggi.isEmpty }

    var body: some View {
        VStack(spacing: 0) {
            VStack(spacing: 8) {
                Reattore(modo: modo, livello: dettatura.livello)
                    .frame(width: compatto ? 120 : 230, height: compatto ? 120 : 230)
                    .contentShape(Circle())
                    .onTapGesture(perform: parla)
                    .accessibilityLabel("Parla a Jarvis")
                    .accessibilityAddTraits(.isButton)
                HStack(spacing: 6) {
                    Rectangle().fill(HUD.tinta(modo)).frame(width: 14, height: 1)
                    Text(modo.etichetta)
                        .font(HUD.mono(11, .semibold))
                        .tracking(3)
                        .foregroundStyle(HUD.tinta(modo))
                        .contentTransition(.opacity)
                    Rectangle().fill(HUD.tinta(modo)).frame(width: 14, height: 1)
                }
                .animation(.easeInOut(duration: 0.3), value: modo)
                if let azione = conversazione.sistemi?.azione, !azione.isEmpty, modo == .lavoro {
                    Text(azione)
                        .font(HUD.mono(10))
                        .foregroundStyle(HUD.ambra.opacity(0.8))
                        .lineLimit(1)
                        .padding(.horizontal, 30)
                        .transition(.opacity)
                }
            }
            .padding(.top, compatto ? 8 : 40)
            .padding(.bottom, 6)
            .animation(.spring(response: 0.6, dampingFraction: 0.8), value: compatto)

            if compatto {
                messaggi
            } else {
                Spacer()
                Benvenuto(configurato: Impostazioni.completa)
                    .padding(.horizontal, 24)
                Spacer()
            }
            if dettatura.attiva || dettatura.errore != nil {
                Trascrizione(testo: dettatura.testo, errore: dettatura.errore, attiva: dettatura.attiva)
                    .padding(.horizontal, 16)
                    .padding(.bottom, 6)
                    .transition(.move(edge: .bottom).combined(with: .opacity))
            }
        }
        .animation(.spring(response: 0.4, dampingFraction: 0.85), value: dettatura.attiva)
    }

    private var messaggi: some View {
        ScrollViewReader { scorrimento in
            ScrollView {
                LazyVStack(spacing: 12) {
                    ForEach(conversazione.messaggi) { m in
                        PannelloMessaggio(messaggio: m)
                            .id(m.id)
                            .transition(.ologramma)
                    }
                    if conversazione.inAttesa {
                        FlussoDati()
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .transition(.opacity)
                            .id("attesa")
                    }
                }
                .padding(.horizontal, 16)
                .padding(.vertical, 10)
                .animation(.spring(response: 0.55, dampingFraction: 0.82), value: conversazione.messaggi.count)
                .animation(.easeInOut(duration: 0.25), value: conversazione.inAttesa)
            }
            .defaultScrollAnchor(.bottom)
            .scrollDismissesKeyboard(.interactively)
            .scrollIndicators(.hidden)
            .mask(LinearGradient(stops: [.init(color: .clear, location: 0), .init(color: .black, location: 0.05),
                                         .init(color: .black, location: 1)],
                                 startPoint: .top, endPoint: .bottom))
            .onChange(of: conversazione.messaggi.count) {
                guard let ultimo = conversazione.messaggi.last else { return }
                withAnimation(.easeOut(duration: 0.35)) { scorrimento.scrollTo(ultimo.id, anchor: .bottom) }
            }
        }
    }
}

struct Benvenuto: View {
    let configurato: Bool

    static let pronto = "Tocca il reattore o il microfono e parla: la frase parte da sola quando ti fermi. "
        + "Scorri a sinistra per i sistemi del PC."
    static let primo = "Collega il PC: apri le impostazioni (in alto a destra) e inserisci l'indirizzo e la chiave "
        + "del pannello. L'Apple Watch le riceve da qui."

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Etichetta(configurato ? "Pronto" : "Primo avvio", colore: HUD.ciano.opacity(0.8))
            Text(configurato ? Benvenuto.pronto : Benvenuto.primo)
                .font(.callout)
                .foregroundStyle(HUD.testo.opacity(0.85))
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .olografico(intensita: 0.7)
    }
}

struct PannelloMessaggio: View {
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

    private var nome: String {
        switch messaggio.chi {
        case "utente": return "TU"
        case "errore": return "ERRORE"
        case "azione": return "AZIONE"
        default: return "JARVIS"
        }
    }

    var body: some View {
        if messaggio.chi == "azione" {
            HStack(alignment: .firstTextBaseline, spacing: 6) {
                Image(systemName: "chevron.right.2")
                    .font(.system(size: 9, weight: .bold))
                Text(messaggio.testo)
                    .font(HUD.mono(11))
                    .lineLimit(2)
                Spacer(minLength: 0)
            }
            .foregroundStyle(HUD.ambra.opacity(0.85))
            .padding(.horizontal, 6)
        } else {
            HStack {
                if daUtente { Spacer(minLength: 50) }
                VStack(alignment: .leading, spacing: 6) {
                    HStack(spacing: 6) {
                        Circle().fill(colore == HUD.testo ? HUD.ciano : colore).frame(width: 5, height: 5)
                        Etichetta(nome, colore: (colore == HUD.testo ? HUD.ciano : colore).opacity(0.9), dimensione: 9)
                        Spacer(minLength: 8)
                        Text(messaggio.creato, format: .dateTime.hour().minute())
                            .font(HUD.mono(9))
                            .foregroundStyle(HUD.ciano.opacity(0.45))
                    }
                    if messaggio.chi == "jarvis" {
                        TestoScritto(testo: messaggio.testo, inizio: messaggio.creato)
                            .font(.body)
                            .foregroundStyle(HUD.testo)
                            .textSelection(.enabled)
                    } else {
                        Text(messaggio.testo)
                            .font(.body)
                            .foregroundStyle(messaggio.chi == "errore" ? HUD.rosso : HUD.testo.opacity(0.92))
                            .textSelection(.enabled)
                    }
                }
                .olografico(daUtente ? HUD.ciano : (messaggio.chi == "errore" ? HUD.rosso : HUD.ciano),
                            intensita: daUtente ? 0.55 : 1)
                if !daUtente { Spacer(minLength: 30) }
            }
        }
    }
}

/// "Jarvis sta pensando": un flusso di barre che si accendono in sequenza.
struct FlussoDati: View {
    var body: some View {
        HStack(spacing: 10) {
            TimelineView(.animation(minimumInterval: 1.0 / 30)) { tl in
                let t = HUD.tempo(tl.date)
                HStack(spacing: 3) {
                    ForEach(0..<14, id: \.self) { i in
                        let v = 0.5 + 0.5 * sin(t * 8 - Double(i) * 0.55)
                        Rectangle()
                            .fill(HUD.ciano.opacity(0.2 + 0.8 * v))
                            .frame(width: 3, height: 6 + 12 * v)
                    }
                }
                .frame(height: 18)
            }
            Etichetta("Elaborazione", colore: HUD.ciano.opacity(0.7), dimensione: 9)
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 6)
    }
}

struct Trascrizione: View {
    let testo: String
    let errore: String?
    let attiva: Bool

    var body: some View {
        HStack(alignment: .top, spacing: 8) {
            Image(systemName: errore != nil ? "exclamationmark.triangle.fill" : "waveform")
                .symbolEffect(.variableColor.iterative, isActive: attiva)
                .foregroundStyle(errore != nil ? HUD.rosso : HUD.ciano)
            Text(errore ?? (testo.isEmpty ? "Ti ascolto…" : testo))
                .font(.callout)
                .foregroundStyle(errore != nil ? HUD.rosso : HUD.testo)
                .frame(maxWidth: .infinity, alignment: .leading)
                .animation(.easeOut(duration: 0.15), value: testo)
        }
        .olografico(errore != nil ? HUD.rosso : HUD.ciano, intensita: 0.8, margine: 10)
    }
}

struct PulsanteMicrofono: View {
    let attivo: Bool
    let livello: Double
    let azione: () -> Void

    var body: some View {
        Button(action: azione) {
            ZStack {
                Circle()
                    .fill((attivo ? HUD.rosso : HUD.ciano).opacity(0.15))
                    .scaleEffect(attivo ? 1 + livello * 0.45 : 1)
                    .animation(.easeOut(duration: 0.08), value: livello)
                Rotazione(attivo ? 90 : 25) {
                    Circle()
                        .stroke(attivo ? HUD.rosso : HUD.ciano,
                                style: StrokeStyle(lineWidth: 1.5, dash: [6, 4]))
                }
                Circle()
                    .stroke((attivo ? HUD.rosso : HUD.ciano).opacity(0.6), lineWidth: 1)
                    .padding(5)
                Image(systemName: attivo ? "stop.fill" : "mic.fill")
                    .font(.system(size: 20, weight: .semibold))
                    .foregroundStyle(attivo ? HUD.rosso : HUD.ciano)
                    .contentTransition(.symbolEffect(.replace))
            }
            .frame(width: 54, height: 54)
            .shadow(color: (attivo ? HUD.rosso : HUD.ciano).opacity(0.6), radius: 8)
        }
        .buttonStyle(.plain)
        .accessibilityLabel(attivo ? "Smetti di ascoltare" : "Parla a Jarvis")
    }
}

// MARK: - Conferma / domanda di Jarvis

struct StileHUD: ButtonStyle {
    var tinta: Color = HUD.ciano
    var pieno = false

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(HUD.mono(13, .bold))
            .tracking(2)
            .foregroundStyle(pieno ? Color.black : tinta)
            .padding(.vertical, 13)
            .padding(.horizontal, 12)
            .frame(maxWidth: .infinity)
            .background {
                ZStack {
                    Smussato(taglio: 8).fill(pieno ? tinta : tinta.opacity(0.08))
                    Smussato(taglio: 8).stroke(tinta.opacity(0.85), lineWidth: 1)
                }
            }
            .shadow(color: pieno ? tinta.opacity(0.6) : .clear, radius: 10)
            .scaleEffect(configuration.isPressed ? 0.95 : 1)
            .brightness(configuration.isPressed ? 0.15 : 0)
            .animation(.easeOut(duration: 0.12), value: configuration.isPressed)
    }
}

struct PannelloConferma: View {
    let conferma: Conferma
    let scadenza: Date?
    let rispondi: (Bool, Bool) -> Void
    let scegli: (String) -> Void
    @State private var totale: Double = 1
    @State private var pulsa = false

    private var tinta: Color { conferma.eDomanda ? HUD.ciano : (conferma.delicata ? HUD.rosso : HUD.ambra) }

    private var titolo: String {
        if conferma.eDomanda { return "Domanda di Jarvis" }
        return conferma.delicata ? "Azione delicata" : "Autorizzazione richiesta"
    }

    var body: some View {
        ZStack(alignment: .bottom) {
            Color.black.opacity(0.55).ignoresSafeArea()
            VStack(alignment: .leading, spacing: 14) {
                HStack(spacing: 10) {
                    Image(systemName: conferma.eDomanda ? "questionmark.diamond.fill" : "exclamationmark.triangle.fill")
                        .font(.system(size: 22))
                        .foregroundStyle(tinta)
                        .scaleEffect(pulsa ? 1.12 : 0.95)
                        .shadow(color: tinta, radius: pulsa ? 10 : 2)
                    Etichetta(titolo, colore: tinta, dimensione: 11)
                    Spacer()
                    if let scadenza { ContoAllaRovescia(scadenza: scadenza, totale: totale, tinta: tinta) }
                }
                Text(conferma.eDomanda ? conferma.descrizione : "Devo " + conferma.cosa + ".")
                    .font(.title3.weight(.semibold))
                    .foregroundStyle(HUD.testo)
                    .fixedSize(horizontal: false, vertical: true)
                if !conferma.eDomanda && !conferma.dettaglio.isEmpty {
                    Text(conferma.dettaglio)
                        .font(HUD.mono(11))
                        .foregroundStyle(HUD.testo.opacity(0.75))
                        .lineLimit(5)
                        .padding(10)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(Smussato(taglio: 6).fill(Color.black.opacity(0.5)))
                }
                pulsanti
                if conferma.delicata {
                    Text("Per sicurezza a voce si può solo annullare: per farla serve il tocco su Sì.")
                        .font(.caption)
                        .foregroundStyle(HUD.testo.opacity(0.6))
                }
            }
            .olografico(tinta, margine: 18)
            .padding(.horizontal, 14)
            .padding(.bottom, 24)
        }
        .onAppear {
            totale = max(1, scadenza?.timeIntervalSinceNow ?? 1)
            withAnimation(.easeInOut(duration: 0.7).repeatForever(autoreverses: true)) { pulsa = true }
        }
    }

    @ViewBuilder
    private var pulsanti: some View {
        if conferma.eDomanda && !conferma.scelte.isEmpty {
            VStack(spacing: 8) {
                ForEach(conferma.scelte, id: \.self) { opzione in
                    Button(opzione) { scegli(opzione) }
                        .buttonStyle(StileHUD(tinta: HUD.ciano))
                }
            }
        } else {
            HStack(spacing: 10) {
                Button(conferma.eDomanda ? "NO" : "ANNULLA") { rispondi(false, false) }
                    .buttonStyle(StileHUD(tinta: HUD.rosso))
                Button(conferma.eDomanda ? "SÌ" : "PROCEDI") { rispondi(true, false) }
                    .buttonStyle(StileHUD(tinta: conferma.eDomanda ? HUD.ciano : tinta, pieno: true))
            }
            if conferma.puoiSempre {
                Button("SÌ, SEMPRE (NON CHIEDERE PIÙ)") { rispondi(true, true) }
                    .buttonStyle(StileHUD(tinta: HUD.ciano))
            }
        }
    }
}

struct ContoAllaRovescia: View {
    let scadenza: Date
    let totale: Double
    let tinta: Color

    var body: some View {
        TimelineView(.periodic(from: .now, by: 1)) { tl in
            let resto = max(0, scadenza.timeIntervalSince(tl.date))
            ZStack {
                Circle().stroke(tinta.opacity(0.2), lineWidth: 3)
                Circle()
                    .trim(from: 0, to: min(1, resto / totale))
                    .stroke(tinta, style: StrokeStyle(lineWidth: 3, lineCap: .round))
                    .rotationEffect(.degrees(-90))
                    .animation(.linear(duration: 1), value: resto)
                Text("\(Int(resto))")
                    .font(HUD.mono(11, .bold))
                    .foregroundStyle(tinta)
                    .contentTransition(.numericText(countsDown: true))
                    .animation(.default, value: Int(resto))
            }
            .frame(width: 34, height: 34)
        }
    }
}

// MARK: - Pagina dei sistemi del PC

struct PaginaSistemi: View {
    @ObservedObject var conversazione: Conversazione

    var body: some View {
        ScrollView {
            VStack(spacing: 16) {
                if let s = conversazione.sistemi {
                    if let pc = s.pc {
                        SchedaProcessori(pc: pc).fluttua()
                        SchedaMemoria(pc: pc).fluttua()
                    } else {
                        SchedaVuota(testo: "Il pannello sul PC non risponde: niente dati di CPU, GPU e memoria.")
                            .fluttua()
                    }
                    SchedaStati(sistemi: s).fluttua()
                    if let lista = s.promemoria, !lista.isEmpty {
                        SchedaPromemoria(lista: lista).fluttua()
                    }
                    if let r = s.rapporto, !r.isEmpty {
                        SchedaRapporto(testo: r) { conversazione.leggiRapporto() }.fluttua()
                    }
                } else {
                    SchedaVuota(testo: conversazione.collegato == false
                                ? "PC non raggiungibile. In casa usa lo stesso Wi-Fi; fuori casa accendi Tailscale."
                                : "In attesa dei dati dal PC…")
                }
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 14)
            .animation(.spring(response: 0.5, dampingFraction: 0.85), value: conversazione.sistemi)
        }
        .scrollIndicators(.hidden)
        .refreshable { await conversazione.aggiornaSistemi() }
    }
}

struct SchedaVuota: View {
    let testo: String

    var body: some View {
        VStack(spacing: 14) {
            Rotazione(40) {
                Circle()
                    .trim(from: 0, to: 0.7)
                    .stroke(HUD.ciano.opacity(0.7), style: StrokeStyle(lineWidth: 2, dash: [8, 5]))
            }
            .frame(width: 60, height: 60)
            Text(testo)
                .font(.callout)
                .foregroundStyle(HUD.testo.opacity(0.8))
                .multilineTextAlignment(.center)
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 20)
        .olografico(intensita: 0.6)
    }
}

struct SchedaProcessori: View {
    let pc: DatiPC

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Etichetta("Processori", colore: HUD.ciano.opacity(0.8))
            HStack {
                Spacer()
                Indicatore(titolo: "CPU", valore: pc.cpu?.carico.map { $0 / 100 }, testo: percento(pc.cpu?.carico),
                           sotto: gradi(pc.cpu?.temp), tinta: coloreTemperatura(pc.cpu?.temp, soglia: 85), lato: 125)
                Spacer()
                Indicatore(titolo: "GPU", valore: pc.gpu?.carico.map { $0 / 100 }, testo: percento(pc.gpu?.carico),
                           sotto: gradi(pc.gpu?.temp), tinta: coloreTemperatura(pc.gpu?.temp, soglia: 83), lato: 125)
                Spacer()
            }
            HStack {
                Dato(nome: "CPU MHz", valore: pc.cpu?.clock.map { String(Int($0)) } ?? "--")
                Dato(nome: "GPU MHz", valore: pc.gpu?.clock.map { String(Int($0)) } ?? "--")
                Dato(nome: "GPU W", valore: pc.gpu?.watt.map { String(Int($0)) } ?? "--")
            }
        }
        .olografico()
    }
}

struct Dato: View {
    let nome: String
    let valore: String

    var body: some View {
        VStack(spacing: 2) {
            Text(valore)
                .font(HUD.mono(15, .bold))
                .foregroundStyle(HUD.testo)
                .contentTransition(.numericText())
                .animation(.default, value: valore)
            Etichetta(nome, colore: HUD.ciano.opacity(0.6), dimensione: 8)
        }
        .frame(maxWidth: .infinity)
    }
}

struct SchedaMemoria: View {
    let pc: DatiPC

    private var memoria: String {
        guard let u = pc.ram?.usata, let t = pc.ram?.totale else { return "--" }
        return String(format: "%.1f / %.0f GB", u / 1024, t / 1024)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Etichetta("Memoria", colore: HUD.ciano.opacity(0.8))
                Spacer()
                Text(memoria)
                    .font(HUD.mono(12, .semibold))
                    .foregroundStyle(HUD.testo)
                    .contentTransition(.numericText())
            }
            BarraSegmenti(frazione: pc.ram?.frazione,
                          tinta: (pc.ram?.frazione ?? 0) > 0.9 ? HUD.rosso : HUD.ciano)
            Divider().overlay(HUD.ciano.opacity(0.2))
            HStack(alignment: .lastTextBaseline) {
                VStack(alignment: .leading, spacing: 2) {
                    Etichetta("Fotogrammi", colore: HUD.ciano.opacity(0.8))
                    if let p = pc.primoPiano?.processo, !p.isEmpty {
                        Text(p)
                            .font(HUD.mono(10))
                            .foregroundStyle(HUD.testo.opacity(0.6))
                            .lineLimit(1)
                    }
                }
                Spacer()
                if let fps = pc.fps?.ora {
                    Text("\(Int(fps.rounded()))")
                        .font(HUD.mono(34, .bold))
                        .foregroundStyle(HUD.testo)
                        .shadow(color: HUD.ciano.opacity(0.7), radius: 6)
                        .contentTransition(.numericText())
                        .animation(.default, value: Int(fps.rounded()))
                    Etichetta("FPS", dimensione: 10)
                } else {
                    Etichetta("Nessun gioco", colore: HUD.ciano.opacity(0.45))
                }
            }
            if let media = pc.fps?.media, let basso = pc.fps?.low1 {
                HStack {
                    Dato(nome: "Media", valore: String(Int(media.rounded())))
                    Dato(nome: "1% low", valore: String(Int(basso.rounded())))
                }
            }
        }
        .olografico()
    }
}

struct SchedaStati: View {
    let sistemi: Sistemi

    private var sentinella: (String, Color) {
        if sistemi.allarme?.armata == true { return ("ARMATA", HUD.rosso) }
        if sistemi.allarme?.attiva == true { return ("ATTIVA", HUD.ambra) }
        return ("SPENTA", HUD.spento)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Etichetta("Stato di Jarvis", colore: HUD.ciano.opacity(0.8))
            LazyVGrid(columns: [GridItem(.flexible(), spacing: 10), GridItem(.flexible(), spacing: 10)], spacing: 10) {
                Spia(nome: "Jarvis", valore: sistemi.stato.uppercased(), colore: HUD.ciano)
                Spia(nome: "Cervello", valore: sistemi.emergenza ? "LOCALE" : "CLAUDE",
                     colore: sistemi.emergenza ? HUD.rosso : HUD.verde)
                Spia(nome: "Lavoro", valore: sistemi.lavoro ? "IN CORSO" : "LIBERO",
                     colore: sistemi.lavoro ? HUD.ambra : HUD.spento)
                Spia(nome: "Privata", valore: sistemi.privata ? "ATTIVA" : "NO",
                     colore: sistemi.privata ? HUD.ambra : HUD.spento)
                Spia(nome: "Gioco", valore: sistemi.gioco ? "IN GIOCO" : "NO",
                     colore: sistemi.gioco ? HUD.verde : HUD.spento)
                Spia(nome: "Sentinella", valore: sentinella.0, colore: sentinella.1)
            }
        }
        .olografico()
    }
}

struct Spia: View {
    let nome: String
    let valore: String
    let colore: Color

    var body: some View {
        HStack(spacing: 8) {
            Circle()
                .fill(colore)
                .frame(width: 7, height: 7)
                .shadow(color: colore, radius: 3)
            VStack(alignment: .leading, spacing: 1) {
                Etichetta(nome, colore: HUD.ciano.opacity(0.55), dimensione: 8)
                Text(valore)
                    .font(HUD.mono(12, .bold))
                    .foregroundStyle(colore == HUD.spento ? HUD.testo.opacity(0.6) : colore)
                    .lineLimit(1)
                    .minimumScaleFactor(0.7)
            }
            Spacer(minLength: 0)
        }
        .padding(8)
        .background(Smussato(taglio: 5).stroke(colore.opacity(0.35), lineWidth: 0.8))
        .animation(.easeInOut(duration: 0.3), value: valore)
    }
}

struct SchedaPromemoria: View {
    let lista: [Promemoria]

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Etichetta("Promemoria", colore: HUD.ciano.opacity(0.8))
            ForEach(lista) { p in
                HStack(alignment: .firstTextBaseline, spacing: 10) {
                    Text(p.ora ?? "")
                        .font(HUD.mono(11, .semibold))
                        .foregroundStyle(HUD.ambra)
                    Text(p.testo ?? "")
                        .font(.callout)
                        .foregroundStyle(HUD.testo)
                    Spacer(minLength: 0)
                }
            }
        }
        .olografico()
    }
}

struct SchedaRapporto: View {
    let testo: String
    let leggi: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Etichetta("Rapporto", colore: HUD.ciano.opacity(0.8))
            Text(testo)
                .font(.callout)
                .foregroundStyle(HUD.testo.opacity(0.9))
                .fixedSize(horizontal: false, vertical: true)
            Button(action: leggi) {
                Label("LEGGI IL RAPPORTO", systemImage: "waveform")
            }
            .buttonStyle(StileHUD())
        }
        .olografico()
    }
}

// MARK: - Avvio

/// Sequenza d'avvio: il reattore si accende, compare il nome, i sistemi rispondono uno alla volta.
struct Avvio: View {
    let fine: () -> Void
    @State private var passo = 0
    private let righe = ["Avvio protocolli", "Collegamento al PC", "Calibrazione ologrammi", "Sistemi pronti"]

    var body: some View {
        ZStack {
            HUD.fondo.ignoresSafeArea()
            VStack(spacing: 30) {
                Reattore(modo: passo < 5 ? .penso : .riposo)
                    .frame(width: 200, height: 200)
                    .scaleEffect(passo == 0 ? 0.25 : 1)
                    .rotationEffect(.degrees(passo == 0 ? -120 : 0))
                    .opacity(passo == 0 ? 0 : 1)
                Text("J.A.R.V.I.S.")
                    .font(HUD.mono(26, .bold))
                    .tracking(passo >= 2 ? 10 : 1)
                    .foregroundStyle(HUD.testo)
                    .shadow(color: HUD.ciano, radius: 10)
                    .opacity(passo >= 1 ? 1 : 0)
                VStack(alignment: .leading, spacing: 7) {
                    ForEach(righe.indices, id: \.self) { i in
                        HStack {
                            Text(righe[i].uppercased())
                            Spacer()
                            Text(passo > i + 1 ? "OK" : "··")
                                .foregroundStyle(passo > i + 1 ? HUD.verde : HUD.ciano.opacity(0.5))
                        }
                        .font(HUD.mono(11, .medium))
                        .tracking(1.5)
                        .foregroundStyle(HUD.ciano.opacity(0.85))
                        .opacity(passo > i ? 1 : 0)
                        .offset(x: passo > i ? 0 : -14)
                    }
                }
                .frame(width: 260)
            }
        }
        .task {
            for i in 1...6 {
                try? await Task.sleep(nanoseconds: 240_000_000)
                withAnimation(.spring(response: 0.55, dampingFraction: 0.78)) { passo = i }
            }
            try? await Task.sleep(nanoseconds: 300_000_000)
            fine()
        }
    }
}

// MARK: - Impostazioni

struct SchermataImpostazioni: View {
    @Environment(\.dismiss) private var chiudi
    @State private var indirizzo = Impostazioni.indirizzo
    @State private var chiave = Impostazioni.chiave
    @State private var parlaACasa = Impostazioni.parlaACasa
    @State private var mostraChiave = false
    @State private var prova: String?
    @State private var provaOk = false
    @State private var provando = false

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField("192.168.1.50 oppure 100.x.y.z", text: $indirizzo)
                        .keyboardType(.URL)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .font(HUD.mono(15))
                    if let sbagliato = ServerJarvis.controlla(indirizzo) {
                        Label("\"\(sbagliato)\" non è un indirizzo valido: deve essere come 192.168.1.50",
                              systemImage: "exclamationmark.triangle.fill")
                            .font(.footnote)
                            .foregroundStyle(HUD.ambra)
                    }
                    HStack {
                        Group {
                            if mostraChiave {
                                TextField("Chiave del pannello", text: $chiave)
                            } else {
                                SecureField("Chiave del pannello", text: $chiave)
                            }
                        }
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .font(HUD.mono(15))
                        Button {
                            mostraChiave.toggle()
                        } label: {
                            Image(systemName: mostraChiave ? "eye.slash" : "eye")
                                .foregroundStyle(HUD.ciano)
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel(mostraChiave ? "Nascondi la chiave" : "Mostra la chiave")
                    }
                    Toggle("Parla anche dal tablet a casa", isOn: $parlaACasa)
                } header: {
                    Etichetta("PC con Jarvis")
                } footer: {
                    Text("In casa: l'indirizzo del PC in rete locale. Fuori casa: installa Tailscale sul PC e sull'iPhone "
                         + "e usa l'indirizzo Tailscale del PC. La chiave è quella del pannello del tablet "
                         + "(pagina delle impostazioni sul PC, sezione Jarvis). L'Apple Watch riceve tutto da qui.")
                }
                .listRowBackground(Color.black.opacity(0.45))

                Section {
                    Button {
                        Task { await provaCollegamento() }
                    } label: {
                        HStack {
                            Label("Prova il collegamento", systemImage: "antenna.radiowaves.left.and.right")
                            Spacer()
                            if provando { ProgressView() }
                        }
                    }
                    .disabled(provando)
                    if let prova {
                        Label(prova, systemImage: provaOk ? "checkmark.seal.fill" : "xmark.octagon.fill")
                            .foregroundStyle(provaOk ? HUD.verde : HUD.rosso)
                            .font(.callout)
                            .transition(.opacity)
                    }
                } header: {
                    Etichetta("Diagnostica")
                }
                .listRowBackground(Color.black.opacity(0.45))
            }
            .scrollContentBackground(.hidden)
            .background(SfondoHUD())
            .navigationTitle("Impostazioni")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Chiudi") { chiudi() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Salva") {
                        salva()
                        chiudi()
                    }
                    .fontWeight(.bold)
                }
            }
            .animation(.easeInOut, value: prova)
        }
        .preferredColorScheme(.dark)
    }

    private func salva() {
        Impostazioni.indirizzo = indirizzo.trimmingCharacters(in: .whitespacesAndNewlines)
        Impostazioni.chiave = chiave.trimmingCharacters(in: .whitespacesAndNewlines)
        Impostazioni.parlaACasa = parlaACasa
        Collegamento.condiviso.mandaImpostazioni()
    }

    private func provaCollegamento() async {
        provando = true
        defer { provando = false }
        let server = ServerJarvis(indirizzo: indirizzo.trimmingCharacters(in: .whitespacesAndNewlines),
                                  chiave: chiave.trimmingCharacters(in: .whitespacesAndNewlines))
        do {
            let s = try await server.sistemi()
            provaOk = true
            prova = "Jarvis risponde (stato: \(s.stato)). Ricorda di salvare."
        } catch {
            provaOk = false
            if let e = error as? URLError, e.code == .timedOut || e.code == .cannotConnectToHost
                || e.code == .cannotFindHost || e.code == .networkConnectionLost {
                prova = "Il PC non risponde: controlla indirizzo, Wi-Fi o Tailscale e che Jarvis sia acceso."
            } else if let e = error as? URLError, e.code == .appTransportSecurityRequiresSecureConnection {
                prova = "iOS ha bloccato il collegamento: controlla che l'indirizzo sia scritto giusto (es. 192.168.1.50)."
            } else {
                prova = error.localizedDescription
            }
        }
    }
}
