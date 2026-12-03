// Grafica comune a iPhone e Apple Watch, stile HUD di Iron Man / ologrammi di Minority Report: colori, reattore
// animato, sfondo a griglia olografica, pannelli con angoli tagliati, indicatori, testo che si scrive da solo.
import SwiftUI

// MARK: - Tema

enum HUD {
    static let ciano = Color(red: 0.31, green: 0.89, blue: 1.0)
    static let ambra = Color(red: 1.0, green: 0.72, blue: 0.22)
    static let rosso = Color(red: 1.0, green: 0.28, blue: 0.26)
    static let verde = Color(red: 0.35, green: 1.0, blue: 0.68)
    static let fondo = Color(red: 0.01, green: 0.03, blue: 0.06)
    static let testo = Color(red: 0.87, green: 0.96, blue: 1.0)
    static let spento = Color(white: 0.5)
    /// Origine dei tempi delle animazioni (numeri piccoli = calcoli precisi).
    static let avvio = Date()

    static func tinta(_ m: Modo) -> Color {
        switch m {
        case .scollegato: return spento
        case .lavoro: return ambra
        case .conferma, .emergenza: return rosso
        default: return ciano
        }
    }

    static func mono(_ dimensione: CGFloat, _ peso: Font.Weight = .medium) -> Font {
        .system(size: dimensione, weight: peso, design: .monospaced)
    }

    static func tempo(_ data: Date) -> Double { data.timeIntervalSince(avvio) }
}

func percento(_ v: Double?) -> String {
    guard let v else { return "--" }
    return "\(Int(v.rounded()))%"
}

func gradi(_ v: Double?) -> String {
    guard let v else { return "--°" }
    return "\(Int(v.rounded()))°C"
}

/// Ciano, ambra sopra la soglia meno 10, rosso sopra la soglia.
func coloreTemperatura(_ v: Double?, soglia: Double) -> Color {
    guard let v else { return HUD.ciano }
    if v >= soglia { return HUD.rosso }
    if v >= soglia - 10 { return HUD.ambra }
    return HUD.ciano
}

// MARK: - Forme

/// Rettangolo con due angoli tagliati (in alto a sinistra e in basso a destra), come i pannelli dell'HUD.
struct Smussato: Shape {
    var taglio: CGFloat = 10

    func path(in r: CGRect) -> Path {
        let t = min(taglio, r.width / 4, r.height / 4)
        var p = Path()
        p.move(to: CGPoint(x: r.minX + t, y: r.minY))
        p.addLine(to: CGPoint(x: r.maxX, y: r.minY))
        p.addLine(to: CGPoint(x: r.maxX, y: r.maxY - t))
        p.addLine(to: CGPoint(x: r.maxX - t, y: r.maxY))
        p.addLine(to: CGPoint(x: r.minX, y: r.maxY))
        p.addLine(to: CGPoint(x: r.minX, y: r.minY + t))
        p.closeSubpath()
        return p
    }
}

/// Le quattro staffe agli angoli di un pannello olografico.
struct Angoli: Shape {
    var lato: CGFloat = 10

    func path(in r: CGRect) -> Path {
        let l = min(lato, r.width / 3, r.height / 3)
        var p = Path()
        p.move(to: CGPoint(x: r.minX, y: r.minY + l))
        p.addLine(to: CGPoint(x: r.minX, y: r.minY))
        p.addLine(to: CGPoint(x: r.minX + l, y: r.minY))
        p.move(to: CGPoint(x: r.maxX - l, y: r.minY))
        p.addLine(to: CGPoint(x: r.maxX, y: r.minY))
        p.addLine(to: CGPoint(x: r.maxX, y: r.minY + l))
        p.move(to: CGPoint(x: r.maxX, y: r.maxY - l))
        p.addLine(to: CGPoint(x: r.maxX, y: r.maxY))
        p.addLine(to: CGPoint(x: r.maxX - l, y: r.maxY))
        p.move(to: CGPoint(x: r.minX + l, y: r.maxY))
        p.addLine(to: CGPoint(x: r.minX, y: r.maxY))
        p.addLine(to: CGPoint(x: r.minX, y: r.maxY - l))
        return p
    }
}

// MARK: - Pannelli e testi

struct PannelloOlografico: ViewModifier {
    var tinta: Color
    var intensita: Double
    var margine: CGFloat

    func body(content: Content) -> some View {
        content
            .padding(margine)
            .background {
                ZStack {
                    Smussato().fill(Color.black.opacity(0.5))
                    Smussato().fill(LinearGradient(colors: [tinta.opacity(0.17 * intensita), tinta.opacity(0.03)],
                                                   startPoint: .topLeading, endPoint: .bottomTrailing))
                    Smussato().stroke(tinta.opacity(0.35 * intensita), lineWidth: 0.8)
                    Angoli(lato: 9).stroke(tinta.opacity(0.9 * intensita), lineWidth: 1.4).padding(-3)
                }
            }
    }
}

extension View {
    func olografico(_ tinta: Color = HUD.ciano, intensita: Double = 1, margine: CGFloat = 12) -> some View {
        modifier(PannelloOlografico(tinta: tinta, intensita: intensita, margine: margine))
    }

    /// Le schede che entrano ed escono dallo scorrimento si accendono e si spengono come ologrammi.
    func fluttua() -> some View {
        scrollTransition(.animated(.spring(response: 0.5, dampingFraction: 0.85))) { c, fase in
            c.opacity(fase.isIdentity ? 1 : 0.35)
                .scaleEffect(fase.isIdentity ? 1 : 0.92)
                .blur(radius: fase.isIdentity ? 0 : 3)
        }
    }
}

/// Etichetta in maiuscolo, monospaziata e spaziata, come le scritte dell'HUD.
struct Etichetta: View {
    let testo: String
    var colore: Color = HUD.ciano
    var dimensione: CGFloat = 10

    init(_ testo: String, colore: Color = HUD.ciano, dimensione: CGFloat = 10) {
        self.testo = testo
        self.colore = colore
        self.dimensione = dimensione
    }

    var body: some View {
        Text(testo.uppercased())
            .font(HUD.mono(dimensione, .semibold))
            .tracking(dimensione * 0.22)
            .foregroundStyle(colore)
    }
}

/// Un ologramma che si materializza: da sfocato, schiacciato e trasparente a nitido.
struct Materializza: ViewModifier {
    let p: Double

    func body(content: Content) -> some View {
        content
            .opacity(p)
            .blur(radius: (1 - p) * 8)
            .scaleEffect(x: 1, y: 0.55 + 0.45 * p, anchor: .center)
            .offset(x: (1 - p) * -16)
    }
}

extension AnyTransition {
    static var ologramma: AnyTransition {
        .asymmetric(insertion: .modifier(active: Materializza(p: 0), identity: Materializza(p: 1)),
                    removal: .opacity)
    }
}

/// Il testo di Jarvis compare lettera per lettera (al massimo un paio di secondi), senza spostare il resto.
struct TestoScritto: View {
    let testo: String
    let inizio: Date
    @State private var finito = false

    private var durata: Double { min(2.2, max(0.35, Double(testo.count) / 60)) }

    var body: some View {
        Group {
            if finito || Date().timeIntervalSince(inizio) >= durata {
                Text(testo)
            } else {
                TimelineView(.animation(minimumInterval: 1.0 / 30)) { tl in
                    scritto(al: tl.date)
                }
            }
        }
        .task {
            let resto = durata - Date().timeIntervalSince(inizio)
            if resto > 0 { try? await Task.sleep(nanoseconds: UInt64(resto * 1_000_000_000)) }
            finito = true
        }
    }

    private func scritto(al data: Date) -> Text {
        let p = min(1, max(0, data.timeIntervalSince(inizio) / durata))
        let n = Int(Double(testo.count) * p)
        let visibile = Text(String(testo.prefix(n)))
        let nascosto = Text(String(testo.dropFirst(n))).foregroundStyle(Color.clear)
        return visibile + nascosto
    }
}

/// Fa girare il contenuto a velocità costante (si ferma con "Riduci movimento").
struct Rotazione<Contenuto: View>: View {
    let gradiAlSecondo: Double
    let contenuto: Contenuto
    @Environment(\.accessibilityReduceMotion) private var calma

    init(_ gradiAlSecondo: Double, @ViewBuilder contenuto: () -> Contenuto) {
        self.gradiAlSecondo = gradiAlSecondo
        self.contenuto = contenuto()
    }

    var body: some View {
        TimelineView(.animation(minimumInterval: 1.0 / 30, paused: calma)) { tl in
            contenuto.rotationEffect(.degrees(HUD.tempo(tl.date) * gradiAlSecondo))
        }
    }
}

// MARK: - Indicatori

/// Indicatore circolare a 3/4 di giro (carico) con il valore al centro, come i quadranti dell'armatura.
struct Indicatore: View {
    let titolo: String
    let valore: Double?      // 0...1
    let testo: String
    let sotto: String
    var tinta: Color = HUD.ciano
    var lato: CGFloat = 120

    private var spessore: CGFloat { max(4, lato * 0.055) }

    var body: some View {
        VStack(spacing: 4) {
            Etichetta(titolo, colore: tinta.opacity(0.85), dimensione: max(8, lato * 0.08))
            ZStack {
                Circle()
                    .trim(from: 0, to: 0.75)
                    .stroke(tinta.opacity(0.14), style: StrokeStyle(lineWidth: spessore, lineCap: .butt))
                    .rotationEffect(.degrees(135))
                Circle()
                    .trim(from: 0, to: 0.75 * min(1, max(0, valore ?? 0)))
                    .stroke(AngularGradient(colors: [tinta.opacity(0.35), tinta], center: .center,
                                            startAngle: .degrees(0), endAngle: .degrees(270)),
                            style: StrokeStyle(lineWidth: spessore, lineCap: .butt))
                    .rotationEffect(.degrees(135))
                    .shadow(color: tinta.opacity(0.6), radius: 4)
                Circle()
                    .stroke(tinta.opacity(0.35), style: StrokeStyle(lineWidth: spessore * 0.5, dash: [1, 4]))
                    .padding(spessore * 2.2)
                Rotazione(-12) {
                    Circle()
                        .trim(from: 0, to: 0.18)
                        .stroke(tinta.opacity(0.7), lineWidth: 1)
                        .padding(spessore * 3.6)
                }
                VStack(spacing: 0) {
                    Text(testo)
                        .font(HUD.mono(lato * 0.17, .bold))
                        .foregroundStyle(HUD.testo)
                        .contentTransition(.numericText())
                    Text(sotto)
                        .font(HUD.mono(lato * 0.09, .medium))
                        .foregroundStyle(tinta)
                        .contentTransition(.numericText())
                }
            }
            .frame(width: lato, height: lato)
        }
        .animation(.spring(response: 0.9, dampingFraction: 0.8), value: valore)
        .animation(.easeInOut(duration: 0.4), value: testo)
    }
}

/// Barra a segmenti che si accendono (memoria, carico).
struct BarraSegmenti: View {
    let frazione: Double?
    var tinta: Color = HUD.ciano
    var segmenti = 24

    var body: some View {
        HStack(spacing: 2) {
            ForEach(0..<segmenti, id: \.self) { i in
                Rectangle()
                    .fill(acceso(i) ? tinta : tinta.opacity(0.12))
                    .shadow(color: acceso(i) ? tinta.opacity(0.7) : .clear, radius: 2)
            }
        }
        .frame(height: 10)
        .animation(.spring(response: 0.7, dampingFraction: 0.8), value: frazione)
    }

    private func acceso(_ i: Int) -> Bool {
        guard let frazione else { return false }
        return Double(i) < frazione * Double(segmenti)
    }
}

// MARK: - Reattore

/// Il "reattore" di Jarvis: anelli, tacche e bobine che girano; cambia con lo stato (ascolto, elaborazione,
/// lavoro, allarme). Disegnato in bianco e colorato con colorMultiply, così il cambio di colore è animato.
struct Reattore: View {
    var modo: Modo
    var livello: Double = 0          // 0...1: la tua voce mentre parli
    var fotogrammi: Double = 60
    @Environment(\.accessibilityReduceMotion) private var calma

    var body: some View {
        TimelineView(.animation(minimumInterval: 1.0 / fotogrammi, paused: calma)) { tl in
            let t = HUD.tempo(tl.date)
            ZStack {
                ZStack {
                    Canvas { ctx, size in DisegnoReattore.base(ctx, size, t) }
                    if modo == .penso {
                        Canvas { ctx, size in DisegnoReattore.scansione(ctx, size, t) }
                            .transition(.opacity)
                    }
                    if modo == .ascolto || modo == .parlo {
                        Canvas { ctx, size in DisegnoReattore.onda(ctx, size, t, livello) }
                            .transition(.opacity)
                    }
                    if modo == .lavoro {
                        Canvas { ctx, size in DisegnoReattore.orbita(ctx, size, t) }
                            .transition(.opacity)
                    }
                    if modo == .conferma || modo == .emergenza {
                        Canvas { ctx, size in DisegnoReattore.allarme(ctx, size, t) }
                            .transition(.opacity)
                    }
                }
                .colorMultiply(HUD.tinta(modo))
                Canvas { ctx, size in DisegnoReattore.cuore(ctx, size, t, livello, acceso: modo != .scollegato) }
            }
        }
        .aspectRatio(1, contentMode: .fit)
        .animation(.easeInOut(duration: 0.6), value: modo)
    }
}

enum DisegnoReattore {
    private static func centro(_ s: CGSize) -> (CGPoint, CGFloat) {
        (CGPoint(x: s.width / 2, y: s.height / 2), min(s.width, s.height) / 2)
    }

    private static func cerchio(_ c: CGPoint, _ r: CGFloat) -> Path {
        Path(ellipseIn: CGRect(x: c.x - r, y: c.y - r, width: 2 * r, height: 2 * r))
    }

    private static func arco(_ c: CGPoint, _ r: CGFloat, _ a0: Double, _ a1: Double) -> Path {
        var p = Path()
        p.addArc(center: c, radius: r, startAngle: .radians(a0), endAngle: .radians(a1), clockwise: false)
        return p
    }

    private static func anello(_ ctx: GraphicsContext, _ c: CGPoint, _ r: CGFloat, _ spessore: CGFloat, _ alfa: Double) {
        ctx.stroke(cerchio(c, r), with: .color(.white.opacity(alfa)), lineWidth: spessore)
    }

    private static func archi(_ ctx: GraphicsContext, _ c: CGPoint, _ r: CGFloat, spessore: CGFloat, pezzi: Int,
                              ampiezza: Double, angolo: Double, alfa: Double) {
        let passo = 2 * Double.pi / Double(pezzi)
        for i in 0..<pezzi {
            let a0 = angolo + Double(i) * passo
            ctx.stroke(arco(c, r, a0, a0 + passo * ampiezza), with: .color(.white.opacity(alfa)),
                       style: StrokeStyle(lineWidth: spessore, lineCap: .butt))
        }
    }

    private static func tacche(_ ctx: GraphicsContext, _ c: CGPoint, _ r: CGFloat, quante: Int, angolo: Double) {
        var corte = Path()
        var lunghe = Path()
        for i in 0..<quante {
            let a = angolo + Double(i) / Double(quante) * 2 * Double.pi
            let lunga = i % 6 == 0
            let l = r * (lunga ? 0.09 : 0.045)
            let dx = CGFloat(cos(a))
            let dy = CGFloat(sin(a))
            let p0 = CGPoint(x: c.x + dx * (r - l), y: c.y + dy * (r - l))
            let p1 = CGPoint(x: c.x + dx * r, y: c.y + dy * r)
            if lunga {
                lunghe.move(to: p0)
                lunghe.addLine(to: p1)
            } else {
                corte.move(to: p0)
                corte.addLine(to: p1)
            }
        }
        ctx.stroke(corte, with: .color(.white.opacity(0.35)), lineWidth: 1)
        ctx.stroke(lunghe, with: .color(.white.opacity(0.7)), lineWidth: 2)
    }

    private static func bobine(_ ctx: GraphicsContext, _ c: CGPoint, _ r: CGFloat, _ spessore: CGFloat, _ t: Double) {
        let quante = 10
        let passo = 2 * Double.pi / Double(quante)
        for i in 0..<quante {
            let a0 = Double(i) * passo + passo * 0.12 - Double.pi / 2
            let a1 = a0 + passo * 0.76
            let fase = Double(i) / Double(quante) * 2 * Double.pi
            let luce = 0.3 + 0.55 * (0.5 + 0.5 * cos(fase - t * 1.3))
            var p = Path()
            p.addArc(center: c, radius: r + spessore / 2, startAngle: .radians(a0), endAngle: .radians(a1), clockwise: false)
            p.addArc(center: c, radius: r - spessore / 2, startAngle: .radians(a1), endAngle: .radians(a0), clockwise: true)
            p.closeSubpath()
            ctx.fill(p, with: .color(.white.opacity(luce * 0.5)))
            ctx.stroke(p, with: .color(.white.opacity(luce)), lineWidth: 1)
        }
    }

    /// Sempre visibili: alone, tacche, anelli, archi che girano, bobine con la luce che corre.
    static func base(_ ctx: GraphicsContext, _ size: CGSize, _ t: Double) {
        let (c, r) = centro(size)
        let respiro = 0.5 + 0.5 * sin(t * 1.6)
        let alone = Gradient(colors: [.white.opacity(0.32 + 0.14 * respiro), .white.opacity(0.07), .clear])
        ctx.fill(cerchio(c, r), with: .radialGradient(alone, center: c, startRadius: 0, endRadius: r))
        tacche(ctx, c, r * 0.98, quante: 72, angolo: t * 0.08)
        anello(ctx, c, r * 0.86, max(1.5, r * 0.025), 0.9)
        archi(ctx, c, r * 0.79, spessore: r * 0.045, pezzi: 3, ampiezza: 0.55, angolo: -t * 0.35, alfa: 0.75)
        anello(ctx, c, r * 0.72, 1, 0.45)
        bobine(ctx, c, r * 0.56, r * 0.13, t)
        anello(ctx, c, r * 0.37, max(1.5, r * 0.02), 0.95)
        archi(ctx, c, r * 0.31, spessore: r * 0.025, pezzi: 2, ampiezza: 0.8, angolo: t * 0.9, alfa: 0.8)
    }

    /// Elaborazione: fascio radar che gira veloce e anello tratteggiato rapido.
    static func scansione(_ ctx: GraphicsContext, _ size: CGSize, _ t: Double) {
        let (c, r) = centro(size)
        let a = t * 3.2
        let ampiezza = 1.1
        var p = Path()
        p.move(to: c)
        p.addArc(center: c, radius: r * 0.85, startAngle: .radians(a - ampiezza), endAngle: .radians(a), clockwise: false)
        p.closeSubpath()
        let g = Gradient(stops: [.init(color: .clear, location: 0),
                                 .init(color: .white.opacity(0.5), location: ampiezza / (2 * Double.pi))])
        ctx.fill(p, with: .conicGradient(g, center: c, angle: .radians(a - ampiezza)))
        archi(ctx, c, r * 0.665, spessore: 2, pezzi: 8, ampiezza: 0.5, angolo: t * 2.4, alfa: 0.9)
    }

    /// Ascolto e voce: barre a raggiera che seguono il volume (o un'onda finta mentre parla il telefono).
    static func onda(_ ctx: GraphicsContext, _ size: CGSize, _ t: Double, _ livello: Double) {
        let (c, r) = centro(size)
        let forza = livello > 0.02 ? min(1, livello) : 0.35 + 0.25 * sin(t * 6)
        let quante = 72
        var p = Path()
        for i in 0..<quante {
            let a = Double(i) / Double(quante) * 2 * Double.pi
            let v = 0.5 + 0.5 * sin(a * 5 + t * 7) * sin(a * 3 - t * 4.3)
            let l = r * CGFloat(0.02 + 0.09 * forza * v)
            let dx = CGFloat(cos(a))
            let dy = CGFloat(sin(a))
            let r0 = r * 0.385
            p.move(to: CGPoint(x: c.x + dx * r0, y: c.y + dy * r0))
            p.addLine(to: CGPoint(x: c.x + dx * (r0 + l), y: c.y + dy * (r0 + l)))
        }
        ctx.stroke(p, with: .color(.white.opacity(0.9)), style: StrokeStyle(lineWidth: max(1.2, r * 0.017), lineCap: .round))
        anello(ctx, c, r * (0.93 + 0.03 * CGFloat(forza)), 1, 0.25 + 0.4 * forza)
    }

    /// Lavoro in corso: tre satelliti in orbita con la scia.
    static func orbita(_ ctx: GraphicsContext, _ size: CGSize, _ t: Double) {
        let (c, r) = centro(size)
        for k in 0..<3 {
            let raggio = r * [0.79, 0.665, 0.93][k]
            let base = t * (0.9 + 0.45 * Double(k)) * (k == 1 ? -1 : 1) + Double(k) * 2.1
            for s in 0..<10 {
                let a = base - Double(s) * 0.07 * (k == 1 ? -1 : 1)
                let punto = CGPoint(x: c.x + CGFloat(cos(a)) * raggio, y: c.y + CGFloat(sin(a)) * raggio)
                let d = max(1, r * 0.04 * (1 - CGFloat(s) / 10))
                ctx.fill(cerchio(punto, d), with: .color(.white.opacity(0.95 - Double(s) * 0.09)))
            }
        }
    }

    /// Conferma o emergenza: anello esterno che pulsa e frecce che stringono verso il centro.
    static func allarme(_ ctx: GraphicsContext, _ size: CGSize, _ t: Double) {
        let (c, r) = centro(size)
        let pulsa = 0.5 + 0.5 * sin(t * 6)
        anello(ctx, c, r * 0.93, max(2, r * 0.035), 0.3 + 0.6 * pulsa)
        archi(ctx, c, r * 0.665, spessore: r * 0.03, pezzi: 6, ampiezza: 0.35, angolo: -t * 1.5, alfa: 0.9)
        let stringi = r * CGFloat(0.06 * pulsa)
        for i in 0..<4 {
            let a = Double(i) * Double.pi / 2 + Double.pi / 4
            let dx = CGFloat(cos(a))
            let dy = CGFloat(sin(a))
            let punta = r * 0.99 - stringi
            let lato = r * 0.07
            var p = Path()
            p.move(to: CGPoint(x: c.x + dx * punta, y: c.y + dy * punta))
            p.addLine(to: CGPoint(x: c.x + dx * (punta + lato) - dy * lato, y: c.y + dy * (punta + lato) + dx * lato))
            p.move(to: CGPoint(x: c.x + dx * punta, y: c.y + dy * punta))
            p.addLine(to: CGPoint(x: c.x + dx * (punta + lato) + dy * lato, y: c.y + dy * (punta + lato) - dx * lato))
            ctx.stroke(p, with: .color(.white.opacity(0.9)), style: StrokeStyle(lineWidth: 2, lineCap: .round))
        }
    }

    /// Il nucleo bianco incandescente (non colorato): pulsa piano, si gonfia con la voce.
    static func cuore(_ ctx: GraphicsContext, _ size: CGSize, _ t: Double, _ livello: Double, acceso: Bool) {
        let (c, r) = centro(size)
        let pulsa = 0.5 + 0.5 * sin(t * 2.2)
        let nucleo = r * CGFloat(0.16 + 0.02 * pulsa + 0.06 * min(1, livello))
        let forza = acceso ? 1.0 : 0.35
        let alone = Gradient(colors: [.white.opacity(0.85 * forza), .white.opacity(0.22 * forza), .clear])
        ctx.fill(cerchio(c, nucleo * 1.9), with: .radialGradient(alone, center: c, startRadius: 0, endRadius: nucleo * 1.9))
        ctx.fill(cerchio(c, nucleo * 0.72), with: .color(.white.opacity(0.95 * forza)))
    }
}

// MARK: - Sfondo olografico (Minority Report)

/// Griglia di punti, pavimento in prospettiva che scorre, linea di scansione e lastre di vetro che fluttuano.
struct SfondoHUD: View {
    var tinta: Color = HUD.ciano
    @Environment(\.accessibilityReduceMotion) private var calma

    var body: some View {
        ZStack {
            LinearGradient(colors: [Color(red: 0.0, green: 0.07, blue: 0.12), HUD.fondo, .black],
                           startPoint: .top, endPoint: .bottom)
            RadialGradient(colors: [tinta.opacity(0.2), .clear], center: UnitPoint(x: 0.5, y: 0.25),
                           startRadius: 0, endRadius: 420)
            TimelineView(.animation(minimumInterval: 1.0 / 30, paused: calma)) { tl in
                Canvas { ctx, size in DisegnoSfondo.tutto(ctx, size, HUD.tempo(tl.date)) }
            }
            .colorMultiply(tinta)
        }
        .ignoresSafeArea()
        .animation(.easeInOut(duration: 0.8), value: tinta)
    }
}

enum DisegnoSfondo {
    static func tutto(_ ctx: GraphicsContext, _ size: CGSize, _ t: Double) {
        punti(ctx, size)
        lastre(ctx, size, t)
        pavimento(ctx, size, t)
        scansione(ctx, size, t)
    }

    private static func punti(_ ctx: GraphicsContext, _ size: CGSize) {
        let passo: CGFloat = 26
        var p = Path()
        var y: CGFloat = passo / 2
        while y < size.height * 0.66 {
            var x: CGFloat = passo / 2
            while x < size.width {
                p.addRect(CGRect(x: x, y: y, width: 1.2, height: 1.2))
                x += passo
            }
            y += passo
        }
        ctx.fill(p, with: .color(.white.opacity(0.13)))
    }

    /// Lastre di vetro (come gli schermi di Minority Report) che scivolano piano da una parte all'altra.
    private static func lastre(_ ctx: GraphicsContext, _ size: CGSize, _ t: Double) {
        let semi: [(Double, Double, Double, Double, Double)] = [
            (0.10, 0.12, 0.42, 0.16, 7), (0.55, 0.30, 0.38, 0.12, 11), (0.20, 0.48, 0.30, 0.10, 9),
            (0.70, 0.06, 0.26, 0.09, 13), (0.40, 0.58, 0.46, 0.07, 8),
        ]
        for (i, s) in semi.enumerated() {
            let deriva = sin(t / s.4 + Double(i)) * 0.06
            let r = CGRect(x: size.width * CGFloat(s.0 + deriva), y: size.height * CGFloat(s.1),
                           width: size.width * CGFloat(s.2), height: size.height * CGFloat(s.3))
            let alfa = 0.05 + 0.03 * sin(t * 0.7 + Double(i) * 1.7)
            ctx.fill(Path(r), with: .color(.white.opacity(alfa * 0.5)))
            ctx.stroke(Path(r), with: .color(.white.opacity(alfa * 1.6)), lineWidth: 0.6)
            var riga = Path()
            riga.move(to: CGPoint(x: r.minX + 6, y: r.minY + 6))
            riga.addLine(to: CGPoint(x: r.minX + r.width * 0.4, y: r.minY + 6))
            ctx.stroke(riga, with: .color(.white.opacity(alfa * 2.5)), lineWidth: 1)
        }
    }

    /// Pavimento in prospettiva: le righe vengono verso di te.
    private static func pavimento(_ ctx: GraphicsContext, _ size: CGSize, _ t: Double) {
        let orizzonte = size.height * 0.66
        let fuga = CGPoint(x: size.width / 2, y: orizzonte - size.height * 0.08)
        var raggi = Path()
        for i in -10...10 {
            let x = size.width / 2 + CGFloat(i) * size.width * 0.16
            raggi.move(to: CGPoint(x: fuga.x + (x - fuga.x) * 0.08, y: orizzonte))
            raggi.addLine(to: CGPoint(x: x, y: size.height))
        }
        ctx.stroke(raggi, with: .color(.white.opacity(0.09)), lineWidth: 0.7)
        let avanza = (t * 0.22).truncatingRemainder(dividingBy: 1)
        for k in 0..<12 {
            let z = (Double(k) + avanza) / 12
            let y = orizzonte + (size.height - orizzonte) * CGFloat(z * z)
            var riga = Path()
            riga.move(to: CGPoint(x: 0, y: y))
            riga.addLine(to: CGPoint(x: size.width, y: y))
            ctx.stroke(riga, with: .color(.white.opacity(0.18 * z)), lineWidth: 0.7)
        }
    }

    private static func scansione(_ ctx: GraphicsContext, _ size: CGSize, _ t: Double) {
        let ciclo = (t / 7).truncatingRemainder(dividingBy: 1)
        let y = size.height * CGFloat(ciclo * 1.2 - 0.1)
        let fascia = CGRect(x: 0, y: y - 50, width: size.width, height: 50)
        let g = Gradient(colors: [.clear, .white.opacity(0.06)])
        ctx.fill(Path(fascia), with: .linearGradient(g, startPoint: CGPoint(x: 0, y: fascia.minY),
                                                      endPoint: CGPoint(x: 0, y: fascia.maxY)))
        var linea = Path()
        linea.move(to: CGPoint(x: 0, y: y))
        linea.addLine(to: CGPoint(x: size.width, y: y))
        ctx.stroke(linea, with: .color(.white.opacity(0.22)), lineWidth: 1)
    }
}
