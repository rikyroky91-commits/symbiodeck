// Parte comune a iPhone e Apple Watch: impostazioni, chiamate al server di Jarvis sul PC, conversazione e voce.
import AVFoundation
import CryptoKit
import Foundation
import Security
import WatchConnectivity

// MARK: - Impostazioni (indirizzo del PC e chiave del pannello)

private enum Portachiavi {
    private static let servizio = "it.rikyr.jarvis"
    private static let conto = "chiave"

    static func leggi() -> String? {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: servizio,
            kSecAttrAccount as String: conto,
            kSecReturnData as String: true,
            kSecMatchLimit as String: kSecMatchLimitOne
        ]
        var esito: AnyObject?
        guard SecItemCopyMatching(query as CFDictionary, &esito) == errSecSuccess,
              let dati = esito as? Data else { return nil }
        return String(data: dati, encoding: .utf8)
    }

    static func salva(_ valore: String) {
        let dati = Data(valore.utf8)
        let base: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: servizio,
            kSecAttrAccount as String: conto
        ]
        SecItemDelete(base as CFDictionary)
        guard !valore.isEmpty else { return }
        var nuovo = base
        nuovo[kSecValueData as String] = dati
        nuovo[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlock
        SecItemAdd(nuovo as CFDictionary, nil)
    }
}

enum Impostazioni {
    private static let archivio = UserDefaults.standard

    /// Es. "192.168.1.50" in casa, oppure l'indirizzo Tailscale del PC (100.x.y.z) da fuori.
    static var indirizzo: String {
        get { archivio.string(forKey: "indirizzo") ?? "" }
        set { archivio.set(newValue, forKey: "indirizzo") }
    }

    /// La chiave del pannello del tablet, salvata nel Keychain (migra in automatico da UserDefaults).
    static var chiave: String {
        get {
            // Priorità all'argomento CLI (-chiave <val>, es. workflow screenshot)
            let args = ProcessInfo.processInfo.arguments
            if let i = args.firstIndex(of: "-chiave"), i + 1 < args.count {
                return args[i + 1]
            }
            if let k = Portachiavi.leggi(), !k.isEmpty { return k }
            if let vecchia = archivio.string(forKey: "chiave"), !vecchia.isEmpty {
                Portachiavi.salva(vecchia)
                archivio.removeObject(forKey: "chiave")
                return vecchia
            }
            return ""
        }
        set {
            Portachiavi.salva(newValue)
            archivio.removeObject(forKey: "chiave")
        }
    }

    /// Impronta SHA-256 (esadecimale) della chiave pubblica del PC per connessioni HTTPS locali (facoltativa).
    static var impronta: String {
        get { archivio.string(forKey: "impronta") ?? "" }
        set { archivio.set(newValue.trimmingCharacters(in: .whitespacesAndNewlines).lowercased(), forKey: "impronta") }
    }

    /// Se le risposte si leggono anche dal tablet a casa (di solito no: sei fuori e ti risponde il telefono).
    static var parlaACasa: Bool {
        get { archivio.bool(forKey: "parlaACasa") }
        set { archivio.set(newValue, forKey: "parlaACasa") }
    }

    /// Se il telefono (o l'orologio) legge ad alta voce le risposte di Jarvis.
    static var leggiAdAltaVoce: Bool {
        get { archivio.object(forKey: "leggiAdAltaVoce") as? Bool ?? true }
        set { archivio.set(newValue, forKey: "leggiAdAltaVoce") }
    }

    static var completa: Bool { !indirizzo.isEmpty && !chiave.isEmpty }
}

// MARK: - Server di Jarvis

/// Conferma ("Devo cancellare dei file. Confermi?") o domanda con opzioni in attesa sul PC.
struct Conferma: Decodable, Equatable {
    let id: String
    let descrizione: String
    var domanda: Bool?
    var opzioni: [String]?
    var sempreOk: Bool?
    var alto: Bool?
    var restano: Double?

    enum CodingKeys: String, CodingKey {
        case id, descrizione, domanda, opzioni, alto, restano
        case sempreOk = "sempre_ok"
    }

    var eDomanda: Bool { domanda ?? false }
    var delicata: Bool { alto ?? false }
    var puoiSempre: Bool { sempreOk ?? false }
    var scelte: [String] { opzioni ?? [] }

    /// "cancellare dei file: Remove-Item x" -> "cancellare dei file"
    var cosa: String { descrizione.components(separatedBy: ":").first ?? descrizione }

    /// "cancellare dei file: Remove-Item x" -> "Remove-Item x" (vuoto se non c'è dettaglio)
    var dettaglio: String {
        guard let i = descrizione.firstIndex(of: ":") else { return "" }
        return descrizione[descrizione.index(after: i)...].trimmingCharacters(in: .whitespaces)
    }

    var frase: String {
        if eDomanda {
            return scelte.isEmpty ? descrizione : descrizione + " Puoi dire: " + scelte.joined(separator: ", ") + "."
        }
        if delicata { return "Devo \(cosa). È un'azione delicata: tocca Sì per farla." }
        return "Devo \(cosa). Confermi?"
    }
}

struct RispostaChiedi: Decodable {
    let risposta: String
    let ultimo: Int
    let lavoro: Bool
    let conferma: Conferma?
}

struct MessaggioServer: Decodable {
    let chi: String
    let testo: String
}

struct Novita: Decodable {
    let ultimo: Int
    let messaggi: [MessaggioServer]
    let stato: String
    let lavoro: Bool
    let emergenza: Bool
    let conferma: Conferma?
}

/// I dati che il pannello legge ogni secondo sul PC (gli stessi del rapporto alla Iron Man).
struct Sensore: Decodable, Equatable {
    let carico: Double?
    let temp: Double?
    let clock: Double?
    let watt: Double?
}

struct MemoriaPC: Decodable, Equatable {
    let usata: Double?
    let totale: Double?

    var frazione: Double? {
        guard let usata, let totale, totale > 0 else { return nil }
        return usata / totale
    }
}

struct Fotogrammi: Decodable, Equatable {
    let ora: Double?
    let media: Double?
    let low1: Double?
}

struct PrimoPiano: Decodable, Equatable {
    let titolo: String?
    let processo: String?
}

struct DatiPC: Decodable, Equatable {
    let cpu: Sensore?
    let gpu: Sensore?
    let ram: MemoriaPC?
    let fps: Fotogrammi?
    let primoPiano: PrimoPiano?

    enum CodingKeys: String, CodingKey {
        case cpu, gpu, ram, fps
        case primoPiano = "primo_piano"
    }
}

struct Allarme: Decodable, Equatable {
    let attiva: Bool?
    let armata: Bool?
}

struct Promemoria: Decodable, Equatable, Identifiable {
    let testo: String?
    let ora: String?
    var id: String { (ora ?? "") + (testo ?? "") }
}

/// /jarvis/sistemi: stato di Jarvis e del PC in una chiamata sola.
struct Sistemi: Decodable, Equatable {
    let stato: String
    let lavoro: Bool
    let emergenza: Bool
    let privata: Bool
    let gioco: Bool
    let azione: String?
    let allarme: Allarme?
    let promemoria: [Promemoria]?
    let pc: DatiPC?
    let rapporto: String?
    let conferma: Conferma?
}

enum ErroreJarvis: LocalizedError {
    case daConfigurare
    case indirizzoNonValido(String)
    case risposta(Int, String)

    var errorDescription: String? {
        switch self {
        case .daConfigurare: return "Imposta indirizzo del PC e chiave nell'app sull'iPhone."
        case .indirizzoNonValido(let a):
            return "L'indirizzo \"\(a)\" non è valido: deve essere come 192.168.1.50 (quattro numeri separati da punti)."
        case .risposta(let codice, let testo):
            if codice == 401 { return "Chiave sbagliata: copiala di nuovo dalle impostazioni sul PC." }
            return "Jarvis ha risposto \(codice): \(testo)"
        }
    }
}

private final class DelegatoPinning: NSObject, URLSessionDelegate {
    private let improntaAttesa: String

    init(impronta: String) {
        self.improntaAttesa = impronta.lowercased()
    }

    func urlSession(_ session: URLSession, didReceive challenge: URLAuthenticationChallenge,
                    completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        guard challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust,
              let trust = challenge.protectionSpace.serverTrust else {
            completionHandler(.performDefaultHandling, nil)
            return
        }
        if !improntaAttesa.isEmpty,
           let catena = SecTrustCopyCertificateChain(trust) as? [SecCertificate],
           let foglia = catena.first,
           let chiave = SecCertificateCopyKey(foglia),
           let raw = SecKeyCopyExternalRepresentation(chiave, nil) as Data? {
            // Confronto SHA-256 sulla rappresentazione della chiave pubblica (SubjectPublicKeyInfo / raw key)
            let spkiHeaderRSA2048 = Data([
                0x30, 0x82, 0x01, 0x22, 0x30, 0x0D, 0x06, 0x09, 0x2A, 0x86, 0x48, 0x86,
                0xF7, 0x0D, 0x01, 0x01, 0x01, 0x05, 0x00, 0x03, 0x82, 0x01, 0x0F, 0x00
            ])
            let spki = raw.count == 270 ? (spkiHeaderRSA2048 + raw) : raw
            let hash = SHA256.hash(data: spki).map { String(format: "%02x", $0) }.joined()
            if hash == improntaAttesa {
                completionHandler(.useCredential, URLCredential(trust: trust))
                return
            }
        }
        completionHandler(.performDefaultHandling, nil)
    }
}

struct ServerJarvis {
    let indirizzo: String
    let chiave: String
    let impronta: String

    init(indirizzo: String, chiave: String, impronta: String = Impostazioni.impronta) {
        self.indirizzo = indirizzo
        self.chiave = chiave
        self.impronta = impronta
    }

    static var configurato: ServerJarvis {
        ServerJarvis(indirizzo: Impostazioni.indirizzo, chiave: Impostazioni.chiave, impronta: Impostazioni.impronta)
    }

    /// "192.168.1.50" -> "http://192.168.1.50:47802" (oppure "https://192.168.1.50:47443" se c'è l'impronta).
    func url(_ percorso: String) throws -> URL {
        var base = indirizzo.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !base.isEmpty, !chiave.isEmpty else { throw ErroreJarvis.daConfigurare }
        if let sbagliato = ServerJarvis.controlla(base) { throw ErroreJarvis.indirizzoNonValido(sbagliato) }
        let usaHttps = !impronta.isEmpty && !base.contains("://")
        if !base.contains("://") { base = (usaHttps ? "https://" : "http://") + base }
        if var componenti = URLComponents(string: base) {
            if componenti.port == nil { componenti.port = (componenti.scheme == "https") ? 47443 : 47802 }
            componenti.path = percorso
            if let url = componenti.url { return url }
        }
        throw ErroreJarvis.daConfigurare
    }

    /// "192.168.1.168.1.50" (indirizzo incollato due volte) non è un IP: meglio dirlo subito che lasciarlo a iOS.
    static func controlla(_ indirizzo: String) -> String? {
        var host = indirizzo.trimmingCharacters(in: .whitespacesAndNewlines)
        if let fine = host.range(of: "://") { host = String(host[fine.upperBound...]) }
        host = String(host.split(separator: "/").first ?? "")
        host = String(host.split(separator: ":").first ?? "")
        guard !host.isEmpty else { return nil }
        let soloNumeri = host.allSatisfy { $0.isNumber || $0 == "." }
        guard soloNumeri else { return nil }     // un nome (es. MagicDNS di Tailscale): va bene
        let parti = host.split(separator: ".", omittingEmptySubsequences: false)
        let valido = parti.count == 4 && parti.allSatisfy { Int($0).map { (0...255).contains($0) } ?? false }
        return valido ? nil : host
    }

    private func esegui(_ richiesta: URLRequest) async throws -> Data {
        var r = richiesta
        r.setValue(chiave, forHTTPHeaderField: "X-Token")
        let sessione: URLSession
        if r.url?.scheme == "https", !impronta.isEmpty {
            sessione = URLSession(configuration: .ephemeral, delegate: DelegatoPinning(impronta: impronta), delegateQueue: nil)
        } else {
            sessione = .shared
        }
        defer { if sessione !== URLSession.shared { sessione.finishTasksAndInvalidate() } }
        let (dati, risposta) = try await sessione.data(for: r)
        let codice = (risposta as? HTTPURLResponse)?.statusCode ?? 0
        guard codice == 200 else {
            throw ErroreJarvis.risposta(codice, String(data: dati, encoding: .utf8) ?? "")
        }
        return dati
    }

    private func posta(_ percorso: String, _ corpo: [String: Any], attesa: TimeInterval = 15) async throws -> Data {
        var r = URLRequest(url: try url(percorso))
        r.httpMethod = "POST"
        r.timeoutInterval = attesa
        r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        r.httpBody = try JSONSerialization.data(withJSONObject: corpo)
        return try await esegui(r)
    }

    func chiedi(_ testo: String) async throws -> RispostaChiedi {
        let dati = try await posta("/jarvis/chiedi", ["testo": testo, "attesa": 40,
                                                      "parla_a_casa": Impostazioni.parlaACasa], attesa: 70)
        return try JSONDecoder().decode(RispostaChiedi.self, from: dati)
    }

    /// Risposta a una conferma (sì / no / sì, sempre) o a una domanda (testo dell'opzione scelta).
    func conferma(id: String, ok: Bool, sempre: Bool = false, testo: String? = nil) async throws {
        var corpo: [String: Any] = ["id": id, "ok": ok, "sempre": sempre]
        if let testo { corpo["testo"] = testo }
        _ = try await posta("/jarvis/conferma", corpo)
    }

    func novita(dopo: Int) async throws -> Novita {
        var componenti = URLComponents(url: try url("/jarvis/eventi"), resolvingAgainstBaseURL: false)!
        componenti.queryItems = [URLQueryItem(name: "dopo", value: String(dopo))]
        var r = URLRequest(url: componenti.url!)
        r.timeoutInterval = 15
        return try JSONDecoder().decode(Novita.self, from: try await esegui(r))
    }

    func sistemi() async throws -> Sistemi {
        var r = URLRequest(url: try url("/jarvis/sistemi"))
        r.timeoutInterval = 8
        return try JSONDecoder().decode(Sistemi.self, from: try await esegui(r))
    }

    /// Ferma Jarvis sul PC: smette di parlare e interrompe il lavoro in corso.
    func taci() async throws { _ = try await posta("/jarvis/taci", [:]) }

    /// Ricomincia da capo la conversazione con Claude sul PC.
    func nuova() async throws { _ = try await posta("/jarvis/nuova", [:]) }
}

// MARK: - Conversazione

struct Messaggio: Identifiable, Hashable {
    let id = UUID()
    let chi: String      // "utente", "jarvis", "azione", "errore"
    let testo: String
    let creato = Date()
}

/// Lo stato da mostrare nel reattore: quello di Jarvis sul PC, corretto da quello che succede sul telefono.
enum Modo: Equatable {
    case scollegato, riposo, ascolto, penso, parlo, lavoro, conferma, emergenza

    var etichetta: String {
        switch self {
        case .scollegato: return "SEGNALE ASSENTE"
        case .riposo: return "IN ATTESA"
        case .ascolto: return "IN ASCOLTO"
        case .penso: return "ELABORAZIONE"
        case .parlo: return "TRASMISSIONE"
        case .lavoro: return "OPERAZIONE IN CORSO"
        case .conferma: return "AUTORIZZAZIONE RICHIESTA"
        case .emergenza: return "CERVELLO LOCALE"
        }
    }
}

/// La voce del telefono, con l'avviso di quando parla (per animare il reattore).
final class Voce: NSObject, AVSpeechSynthesizerDelegate {
    private let sintesi = AVSpeechSynthesizer()
    var cambiato: (Bool) -> Void = { _ in }

    override init() {
        super.init()
        sintesi.delegate = self
    }

    func di(_ testo: String) {
        #if os(iOS)
        try? AVAudioSession.sharedInstance().setCategory(.playback, mode: .spokenAudio, options: [.duckOthers])
        try? AVAudioSession.sharedInstance().setActive(true)
        #endif
        let frase = AVSpeechUtterance(string: testo)
        frase.voice = AVSpeechSynthesisVoice(language: "it-IT")
        frase.rate = AVSpeechUtteranceDefaultSpeechRate * 1.05
        sintesi.speak(frase)
    }

    func zitto() { sintesi.stopSpeaking(at: .immediate) }

    private func avvisa() {
        let parla = sintesi.isSpeaking
        DispatchQueue.main.async { self.cambiato(parla) }
    }

    func speechSynthesizer(_ s: AVSpeechSynthesizer, didStart u: AVSpeechUtterance) { avvisa() }
    func speechSynthesizer(_ s: AVSpeechSynthesizer, didFinish u: AVSpeechUtterance) { avvisa() }
    func speechSynthesizer(_ s: AVSpeechSynthesizer, didCancel u: AVSpeechUtterance) { avvisa() }
}

@MainActor
final class Conversazione: ObservableObject {
    @Published var messaggi: [Messaggio] = []
    @Published var inAttesa = false
    @Published var lavoro = false
    @Published var emergenza = false
    @Published var conferma: Conferma?
    @Published var scadenza: Date?
    @Published var statoPC = "riposo"
    @Published var collegato: Bool?          // nil = non ancora provato
    @Published var sistemi: Sistemi?
    @Published var parlaOra = false          // il telefono sta leggendo una risposta
    @Published var ascolta = false           // il telefono sta raccogliendo la tua voce
    @Published var leggiAdAltaVoce = Impostazioni.leggiAdAltaVoce {
        didSet { Impostazioni.leggiAdAltaVoce = leggiAdAltaVoce }
    }

    private let voce = Voce()
    private var ascolto: Task<Void, Never>?
    private var monitor: Task<Void, Never>?
    private var ultimoEvento = 0             // ultimo evento di Jarvis già letto (per seguire il lavoro)
    private var risposte = Set<String>()     // conferme a cui hai già risposto (una lettura vecchia non le riapre)

    init() {
        voce.cambiato = { [weak self] parla in self?.parlaOra = parla }
    }

    var modo: Modo {
        if conferma != nil { return .conferma }
        if collegato == false { return .scollegato }
        if ascolta { return .ascolto }
        if inAttesa { return .penso }
        if parlaOra { return .parlo }
        if emergenza { return .emergenza }
        switch statoPC {
        case "penso": return .penso
        case "parlo": return .parlo
        case "ascolto": return .ascolto
        case "lavoro": return .lavoro
        case "spento": return .scollegato
        default: return lavoro ? .lavoro : .riposo
        }
    }

    func invia(_ testo: String) {
        let pulito = testo.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !pulito.isEmpty else { return }
        messaggi.append(Messaggio(chi: "utente", testo: pulito))
        inAttesa = true
        Task {
            do {
                let r = try await ServerJarvis.configurato.chiedi(pulito)
                inAttesa = false
                collegato = true
                lavoro = r.lavoro
                aggiornaConferma(r.conferma, annuncia: false)
                if !r.risposta.isEmpty {
                    messaggi.append(Messaggio(chi: "jarvis", testo: r.risposta))
                    parla(r.risposta)
                }
                segui(dopo: r.ultimo)
            } catch {
                inAttesa = false
                segnalaErrore(error)
            }
        }
    }

    /// Dopo la risposta veloce, l'esecutore può ancora lavorare: si controllano le novità per 10 minuti.
    private func segui(dopo inizio: Int) {
        ascolto?.cancel()
        ultimoEvento = inizio
        ascolto = Task {
            var ultimo = inizio
            let partenza = Date()
            let fine = partenza.addingTimeInterval(600)
            while !Task.isCancelled && Date() < fine {
                try? await Task.sleep(nanoseconds: 2_500_000_000)
                guard let n = try? await ServerJarvis.configurato.novita(dopo: ultimo) else { continue }
                ultimo = n.ultimo
                ultimoEvento = n.ultimo
                collegato = true
                lavoro = n.lavoro
                emergenza = n.emergenza
                statoPC = n.stato
                aggiornaConferma(n.conferma, annuncia: true)
                for m in n.messaggi where m.chi == "jarvis" || m.chi == "azione" {
                    messaggi.append(Messaggio(chi: m.chi, testo: m.testo))
                    if m.chi == "jarvis" { parla(m.testo) }
                }
                // niente più lavoro in corso e Jarvis a riposo: non arriverà altro
                if !n.lavoro && n.stato == "riposo" && conferma == nil && Date().timeIntervalSince(partenza) > 20 { break }
            }
        }
    }

    /// Una conferma nuova (id diverso) si annuncia; quella già vista aggiorna solo il tempo rimasto.
    private func aggiornaConferma(_ arrivata: Conferma?, annuncia: Bool) {
        let nuova = arrivata.flatMap { risposte.contains($0.id) ? nil : $0 }
        let cambiata = nuova?.id != conferma?.id
        conferma = nuova
        guard cambiata else { return }
        if let c = nuova {
            scadenza = c.restano.map { Date().addingTimeInterval($0) }
            if annuncia {
                messaggi.append(Messaggio(chi: "jarvis", testo: c.frase))
                parla(c.frase)
            }
        } else {
            scadenza = nil
        }
    }

    func rispondi(_ ok: Bool, sempre: Bool = false) {
        guard let c = conferma else { return }
        let testo = ok ? (sempre ? "Sì, sempre" : (c.eDomanda ? "Sì" : "Sì, procedi")) : "No"
        manda(c, ok: ok, sempre: sempre, testo: c.eDomanda ? (ok ? "sì" : "no") : nil, eco: testo)
    }

    /// Una delle opzioni di una domanda.
    func scegli(_ opzione: String) {
        guard let c = conferma else { return }
        manda(c, ok: true, sempre: false, testo: opzione, eco: opzione)
    }

    private func manda(_ c: Conferma, ok: Bool, sempre: Bool, testo: String?, eco: String) {
        risposte.insert(c.id)
        conferma = nil
        scadenza = nil
        messaggi.append(Messaggio(chi: "utente", testo: eco))
        Task {
            do {
                try await ServerJarvis.configurato.conferma(id: c.id, ok: ok, sempre: sempre, testo: testo)
                // dopo la risposta Jarvis riprende a lavorare: se ne seguono di nuovo le novità
                if ultimoEvento > 0 { segui(dopo: ultimoEvento) }
            } catch {
                segnalaErrore(error)
            }
        }
    }

    /// Ferma Jarvis sul PC (voce e lavoro in corso) e la voce del telefono.
    func interrompi() {
        zitto()
        Task {
            do {
                try await ServerJarvis.configurato.taci()
                messaggi.append(Messaggio(chi: "azione", testo: "Jarvis interrotto"))
                lavoro = false
            } catch { segnalaErrore(error) }
        }
    }

    func nuovaConversazione() {
        zitto()
        ascolto?.cancel()
        Task {
            do {
                try await ServerJarvis.configurato.nuova()
                messaggi.removeAll()
                conferma = nil
                lavoro = false
            } catch { segnalaErrore(error) }
        }
    }

    // MARK: sistemi (pannello SISTEMI e collegamento)

    /// Interroga /jarvis/sistemi finché l'app è in primo piano.
    func avviaMonitor(ogni secondi: Double = 4) {
        monitor?.cancel()
        monitor = Task {
            while !Task.isCancelled {
                await aggiornaSistemi()
                try? await Task.sleep(nanoseconds: UInt64(secondi * 1_000_000_000))
            }
        }
    }

    func fermaMonitor() {
        monitor?.cancel()
        monitor = nil
    }

    func aggiornaSistemi() async {
        guard Impostazioni.completa else { collegato = nil; return }
        do {
            let s = try await ServerJarvis.configurato.sistemi()
            sistemi = s
            collegato = true
            statoPC = s.stato
            emergenza = s.emergenza
            if !inAttesa { lavoro = s.lavoro }
            aggiornaConferma(s.conferma, annuncia: true)
        } catch ErroreJarvis.risposta(404, _) {
            collegato = true     // Jarvis risponde ma è una versione senza /jarvis/sistemi: va riavviato sul PC
            sistemi = nil
        } catch {
            collegato = false
        }
    }

    func leggiRapporto() {
        guard let r = sistemi?.rapporto, !r.isEmpty else { return }
        zitto()
        voce.di(r)
    }

    // MARK: voce

    func parla(_ testo: String) {
        guard leggiAdAltaVoce, !ascolta else { return }
        voce.di(testo)
    }

    func zitto() {
        voce.zitto()
    }

    private func segnalaErrore(_ error: Error) {
        if (error as? URLError) != nil { collegato = false }
        messaggi.append(Messaggio(chi: "errore", testo: error.localizedDescription))
    }
}

// MARK: - iPhone <-> Watch: l'orologio riceve indirizzo e chiave dall'iPhone

final class Collegamento: NSObject, WCSessionDelegate {
    static let condiviso = Collegamento()

    func avvia() {
        guard WCSession.isSupported() else { return }
        WCSession.default.delegate = self
        WCSession.default.activate()
    }

    /// Sull'iPhone: manda all'orologio le impostazioni correnti.
    func mandaImpostazioni() {
        guard WCSession.isSupported(), WCSession.default.activationState == .activated else { return }
        try? WCSession.default.updateApplicationContext(["indirizzo": Impostazioni.indirizzo,
                                                         "chiave": Impostazioni.chiave,
                                                         "parlaACasa": Impostazioni.parlaACasa])
    }

    func session(_ session: WCSession, activationDidCompleteWith activationState: WCSessionActivationState,
                 error: Error?) {
        #if os(iOS)
        mandaImpostazioni()
        #else
        ricevi(session.receivedApplicationContext)
        #endif
    }

    func session(_ session: WCSession, didReceiveApplicationContext applicationContext: [String: Any]) {
        ricevi(applicationContext)
    }

    private func ricevi(_ contesto: [String: Any]) {
        if let indirizzo = contesto["indirizzo"] as? String, !indirizzo.isEmpty { Impostazioni.indirizzo = indirizzo }
        if let chiave = contesto["chiave"] as? String, !chiave.isEmpty { Impostazioni.chiave = chiave }
        if let casa = contesto["parlaACasa"] as? Bool { Impostazioni.parlaACasa = casa }
    }

    #if os(iOS)
    func sessionDidBecomeInactive(_ session: WCSession) {}
    func sessionDidDeactivate(_ session: WCSession) { WCSession.default.activate() }
    #endif
}
