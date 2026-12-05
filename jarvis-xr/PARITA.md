# Jarvis XR nativo: elenco di controllo "zero regressioni"

Richiesta dell'utente (2026-11-25): l'app nativa deve fare **tutto** quello che fa oggi Jarvis XR nel browser
(`pc-panel/web/xr.js`), senza regressioni, e in più lo streaming del PC alla qualità di Moonlight XR **dentro**
l'ambiente. Ogni voce si spunta solo dopo la prova sul Quest 3 vero (non basta che compili).

Legenda: `[ ]` da fare · `[~]` fatto, da provare sul Quest · `[x]` provato sul Quest

## Come si prova senza nessuno col visore (dal 2026-11-25 pomeriggio)
- **Vetrina** (`strumenti/vetrina.sh <pagina> <foto.png>`): l'app di debug ha `VetrinaActivity`, che disegna i pannelli
  alla misura vera (metri × `Misure.DP_PER_METRO`) collegati a Jarvis vero, in un emulatore Android sul PC
  (`banco`, 2560×1600). Pagine: fissi, esplora, finestre, finestra, schermo, foto, conferma, cinema. La prima volta
  la vetrina chiede di collegarsi a Jarvis: si consente con `python strumenti/consenti_vetrina.py 192.168.1.50`.
- **Gesti con mani finte sul Quest** (`strumenti/visore.sh foto.jpg --ez prova_gesti true`): un copione di 18 s muove
  due scheletri di mano; il registro (`adb logcat -s JarvisXR`) deve dire `gesto: ...` per ognuno dei 7 passi.
- **Registro delle sessioni vere**: ogni 10 s `mani: sinistra n/m, destra n/m fotogrammi`, ogni gesto `gesto: ...`,
  la disposizione `disposti ...`, le pause `in pausa`.
- Limite: col visore appoggiato sul tavolo il tracciamento si perde e il Quest mette l'app in pausa dopo ~3 s; le foto
  dal visore (`TAKE_SCREENSHOT`) mostrano solo la stanza.

## Cosa è cambiato il 2026-11-25 pomeriggio (dopo la prima prova dell'utente: "è uno schifo")
- Schermo nero: rotazioni salvate non unitarie (XR_ERROR_POSE_INVALID) → ogni posa passa da `Disposizione.sana`.
- Crash a visore tolto (sorvegliante che chiedeva la testa a scena chiusa) → si ferma con la scena.
- Pannelli che non si prendevano: usavano `Grabbable` del toolkit, che con le mani non va → `IsdkGrabbable` +
  `IsdkPanelGrabHandle` (maniglia sotto come le finestre del Quest) + `IsdkPanelResize`.
- Gesti mai attivi: `getComponent<Visible>()` lanciava sui pannelli senza `Visible` e i gesti si spegnevano al primo
  fotogramma → letture sicure (`visibile()`, `scala()`, `posa()`). Con le mani finte: 7 gesti su 7 riconosciuti.
- Icone e testi schiacciati: l'SDK mette 500 dp per metro, i pannelli erano disegnati per ~1000 → `Misure.DP_PER_METRO`.
  Pulsanti su una riga che si rimpicciolisce, scorciatoie a tessere.
- Desktop che mancava: SCHERMO apre subito la diretta come in Jarvis XR; Moonlight prende il suo posto quando parte.
  Sul PC Jarvis chiude il salvaschermo senza password mentre lo guardi (pc-panel `8b1b10b`); con la TV spenta lo
  schermo è nero e il pannello lo dice.
- Aspetto: vetro olografico (sfumatura traslucida, angoli luminosi, righe, riflesso), alone sui pulsanti, nucleo 3D
  (icosaedro) nella sfera. Niente animazioni continue nei pannelli (ridisegnarli tutti a ogni fotogramma fa scattare).

Stato al 2026-11-25: tappe 0-11 (scheletro, motore Moonlight, Jarvis, pannelli fissi, sfera, pannelli dinamici, cinema e mouse del PC, telecamera, gesti, disposizione salvata e ricentra, cinema per video e finestre, gesti alla Iron Man e canestro). Provato dal vero: eventi del visore (cartella aperta a voce); telecamera: permesso e scelta della passthrough ok, scatto rifiutato a visore non indossato (da provare indossandolo).

## Bacchetta magica, mouse virtuale, finestre ancorate (2026-11-27, ramo `bacchetta-mouse`)
- [~] **Fondina sul polso** (`magia/Pesca.kt`, classe `Fondina`), come in Half-Life: Alyx: la destra va al polso (o al
      palmo) sinistro, girato come vuoi → bacchetta e mouse compaiono 9 cm sopra il polso e crescono man mano che arrivi;
      chiudi la mano (pizzico o pugno) su uno dei due. Riporta la mano al polso = rimesso via. Mentre la destra arriva
      Jarvis (palmo in su) non parte. La prima versione ("destra sul palmo sinistro in su e tira su") con le mani vere
      non scattava mai: mani sovrapposte tracciate male, e il palmo in su faceva partire Jarvis (registro del 27/11).
- [~] **Bacchetta** (`magia/Strumenti.kt`): modello 3D di legno (`strumenti/modelli.py` → `assets/modelli/`). Pollice e
      indice uniti = scrive con la luce. Il disegno vale come visto dal tuo occhio attraverso la punta: schermo del PC in
      Moonlight, finestre, foto, o la stanza (foto della passthrough, `magia/Mira.kt`). Scheda con CERCA, GUARDA,
      TRADUCI; oppure "Hey Jarvis" e chiedi. Serve il Jarvis del PC con `server/jarvis/bacchetta.py` (pc-panel).
      Più piccola del modello (`SCALA_BACCHETTA` 0,82). Il tratto ha i colori di Apple Intelligence (`magia/Arcobaleno.kt`:
      azzurro, blu, viola, rosa, arancio) con un'onda di luce che corre; a disegno preso si gonfia e si chiude, e la
      scheda ha il bordo arcobaleno che gira per 3 s.
- [~] **Mouse virtuale** (`magia/MouseIndice.kt` + `magia/Puntatore.kt`): la freccia segue la punta dell'indice (filtro
      One Euro, accelerazione: girando il polso si arriva dappertutto) ed è **libera nello spazio**: passa da una finestra
      all'altra, resta sospesa nel vuoto, sullo schermo in Moonlight porta il cursore del PC lì (`sendMousePosition`).
      Clic = indice sul pollice o piegato sul mouse nel palmo (la freccia torna dov'era 150 ms prima); due volte = destro;
      tenuto = trascini. Niente rotella. Le versioni "sul tavolo" (movimento orizzontale, tocchi delle dita) non cliccavano.
      Il mouse e la tastiera sul tavolo di Meta (Surface Inputs) **non arrivano** alle app immersive: provato il 27/11,
      zero eventi (il codice per riceverli resta, se Meta li aprirà).
- [~] **‒ ☐ ✕ sulle finestre** (`Testata` in `pannelli/Dinamici.kt`): riduci a icona (va nel dock come ▣ col nome, un
      tocco la riporta), ingrandisci (grande davanti a te, di nuovo = torna com'era), chiudi.
- [~] **Finestre ancorate** (`Ancore.kt`): 📌 nel dock; posti in coordinate STAGE, ripristinati a ogni avvio. Anche le
      finestre aperte si riaprono da sole all'avvio (cartelle, foto, finestre del PC cercate per titolo, schermi, lo
      schermo in Moonlight): quelle spostate da te al loro posto, le altre a ventaglio.

- [~] Migliorie: **mirino** della bacchetta (punto oro dove cade il cerchio, grigio su un pannello che non si ritaglia,
      niente = la stanza); col mouse i pulsanti sotto la freccia si accendono; Jarvis non parte già mentre la destra
      va verso il palmo; la presa da lontano parte dalla spalla giusta (era quella opposta).

**Provato** (2026-11-27): 17 prove sul PC della logica (`MagiaTest`); sul Quest con mani finte (`--ez prova_magia
true`): pesca, Jarvis annullato, scelta, bacchetta, disegno di 56 punti, rimessa via, mouse. **Non provato**: tutto con
le mani vere, aspetto e verso dei modelli nel visore, ritaglio dalla telecamera (precisione), mouse su Moonlight, clic
sui pannelli col mouse, finestre ancorate fra due avvii, schermo curvo.

## 1. Collegamento e avvio
- [x] Trova il PC: indirizzo salvato; se non risponde, broadcast `PANNELLO-PC?` (UDP 47801) come il tablet. Provato sul
      Quest con un indirizzo sbagliato salvato: ritrovato 192.168.1.50, stessa chiave (niente nuovo abbinamento)
- [~] Abbinamento col codice di 4 cifre (`POST /api/xr/abbina`, attesa del sì sul tablet o dalle impostazioni del PC)
- [~] Chiave salvata nell'app; chiave non più valida (401) → si riabbina
- [x] Icona nella Libreria del Quest: **Jarvis XR nativa** (quella del browser resta "Jarvis XR")
- [~] Realtà mista (passthrough) all'avvio, senza pulsante "Entra"
- [~] Disposizione attorno alla testa solo con il tracciamento vero; ricentra del Quest (la testa salta di colpo); scena che ti raggiunge oltre
      2,5 m per 2 s
- [~] Visore messo/tolto: `POST /jarvis/visore/sessione` (subito e battito ogni 4 s): microfono e voce passano dal
      tablet al Quest e ritorno

## 2. La sfera di Jarvis
- [~] Sfera animata: colore per stato (riposo, ascolto, penso, lavoro, parlo, conferma, emergenza), anelli, barre
      del livello della voce, onda a ogni cambio di stato
- [~] Pizzica e tieni la sfera = parla (microfono del Quest, `POST /jarvis/voce` PCM 16 kHz); suoni di inizio/fine
- [~] Con un controller: grilletto tenuto sulla sfera = parla (la pressione arriva al pannello Compose come il pizzico)
- [~] Nel cinema la sfera va accanto alla barra

## 3. Pannelli fissi (stessi contenuti e pulsanti)
- [~] Conversazione: messaggi (utente, Jarvis in arrivo a pezzi, azioni, errori), Stop, Nuova, 🔓 Privata, ⟲ Riordina,
      stato emergenza
- [~] Telemetria: CPU e GPU (carico e temperatura), FPS con storia di 90 s, RAM, VRAM, programma in primo piano
- [~] App e scorciatoie: le stesse del tablet, con le icone; tocco = avvio sul PC
- [~] Media: ⏮ ▶/❚❚ ⏭, volume
- [~] Promemoria: elenco di oggi con l'ora, Briefing (buongiorno), ✎ Dettatura
- [~] Dock "PC": Schermo 1, finestre, file
- [~] Conferma a tutto schermo (davanti, opaca, il resto attenuato): Sì, No, Sì sempre, No mai, domande con opzioni;
      le conferme "alte" solo col tocco
- [~] Avvisi in alto che spariscono da soli
- [~] Posizioni, rotazioni e grandezze salvate (rispetto all'ancora, nel visore); ⟲ Riordina le rimette attorno a te

## 4. Il PC dentro il visore (pannelli dinamici, al massimo 5, a ventaglio)
- [~] Esplora: cartelle del PC con anteprime, su/giù, pagine col gesto, ⌂ Questo PC
- [~] Visualizzatore: foto (sfoglia ‹ ›), testi (▲ ▼), video (▶ −10 +10, barra), ⧉ Apri sul PC
- [~] Finestra del PC / Schermo: **streaming Moonlight** (2026-11-25 sera: abbinato ad Apollo, sessione avviata, HEVC
      2560×1440 a 90 fps decodificato da c2.qti.hevc.decoder.low_latency; da vedere col visore in testa) (Apollo, schermo virtuale, NVENC, refresh pieno, audio,
      input); tocco/raggio = clic, doppio, destro, rotella, Invio, ⟳ Davanti
- [~] Elenco delle finestre aperte, tocco = la apre
- [~] Eventi di Jarvis (`visore`): cartella, file, finestra, schermo, finestre, file_radici, chiudi

## 5. Cinema e giochi
- [~] Cinema per video e finestre del PC: schermo grande davanti, stanza oscurata (buio 94 %, penombra 70 %, stanza),
      gli altri pannelli spariscono (conferme e avvisi no), barra con Esci/luce/Davanti/fps
- [~] Un video che parte va nel cinema da solo
- [ ] **Desktop e giochi con Moonlight dentro l'ambiente**: pieno refresh, qualità piena, gamepad/controller,
      audio del gioco, uscita dal cinema senza uscire dall'app

## 6. Mani e controller
- [~] Tocco con la punta dell'indice (ISDK, pressione sui pannelli Compose)
- [~] Gesto di scorrimento davanti ai pannelli: foto dopo/prima, altrimenti il pannello dopo viene davanti (pagine e rotella: da fare)
- [~] Pizzico per spostare un pannello; angoli per ridimensionare (ISDK: Grabbable + IsdkPanelResize)
- [~] Raggio delle mani da lontano: pizzico breve = tocco, tenuto = trascina (ISDK)
- [~] Scaccia via (mano aperta, veloce, di lato) = Riordina; nel cinema = esci (scheletro delle mani, `Gesti.kt`)
- [~] Lancio: pannello lasciato con la mano in corsa vola più in là
- [~] Palla di carta (rifatta il 2026-11-26: "la palla non funziona"): pannello schiacciato tra le due mani chiuse (o pugno
      dell'altra mano mentre lo tieni per la maniglia) → pallina di carta vera in mano, il pannello sparisce; tiro aprendo
      la mano (anche se la mano esce dalla vista durante il tiro), gravità, rimbalzo sul tabellone, **aiuto di mira** se
      il tiro va verso il canestro (entro 45°). Canestro a 1,3 m, 30° a destra, ferro sopra la fila dei pannelli.
      Canestro = pannello chiuso; fuori = torna dov'era
- [~] Controller: raggio e grilletto dell'ISDK sui pannelli, maniglia per spostare; vibrazione dell'ISDK
- [~] Suoni brevi a ogni tocco, all'inizio e alla fine del parlato e ai gesti (`Suoni.kt`); vibrazione: quella dell'ISDK sui pannelli

## 7. Voce, telecamera, Jarvis
- [~] Voce di Jarvis dallo speaker del Quest (`GET /jarvis/altoparlante-visore`, trame PCM 24 kHz, taci)
- [~] Telecamera del visore per Jarvis (evento `telecamera` → foto dalla passthrough → `POST /jarvis/telecamera`),
      sempre dopo il sì
- [~] Flusso eventi di Jarvis (`/jarvis/flusso?xr=1`) e del pannello (`/api/flusso`), riconnessione automatica
- [~] Dettatura, promemoria, briefing, privata, emergenza: come oggi (con la riga del cervello in uso: CLAUDE, EMERGENZA · LOCALE, PRIVATA)

## 8. In più rispetto al browser (dopo la parità)
- [~] Schermo del PC come le finestre di Meta (2026-11-25 sera, dopo la seconda prova dell'utente): in primo piano a
      1,6 m con gli altri pannelli spostati di lato (tornano alla chiusura), piatto o curvo, ridimensionabile; ⚙ con le
      impostazioni di Moonlight XR (risoluzione, fps, bitrate, codec, HDR, audio, grandezza, distanza, 3D), salvate
- [~] Cinema vero: schermo a 3 m, 1,9 volte più grande, stanza scura con la cupola (oltre alla tabella colori). Non
      verificato a occhio: la sera la stanza è buia e la foto dal visore è nera comunque
- [~] Presa a mano piena da qualsiasi punto del pannello (non solo la maniglia); due mani = grandezza. Dal 2026-11-26
      anche **da lontano**: pugno chiuso puntando il pannello col braccio alzato (raggio spalla → mano), avvicina o
      allontana la mano per tirarlo o spingerlo (×4); mano che resta "presa" anche se il tracciamento perde 200 ms;
      pugno con isteresi (e indice piegato, così il pizzico non prende pannelli); pannello che segue la mano senza
      tremolio. Nel registro ogni 10 s: mani viste e chiuse
- [~] Presa col pizzico da qualsiasi punto di ogni finestra (2026-11-26 sera): pizzica (vicino o col raggio) e tieni
      fermo 0,4 s → bip, la finestra segue la mano; pizzico breve = tocco, pizzico che si muove subito = scorrimento;
      due mani = grandezza; mentre la sposti i pulsanti sotto le dita non scattano (`Tocchi`). Non sulla sfera (tieni e
      parla) né sullo schermo del PC (clic destro). Provata con le mani finte sul Quest
- [~] **Jarvis in 3D** (2026-11-26 notte, `Jarvis3D.kt`): nucleo che respira e cresce con la voce, alone, icosaedro su
      due assi, due anelli, orbita inclinata, barre della voce, colori degli stati, rosso a sirena con la sentinella;
      segue il pannello della sfera (che resta per la scritta e "tieni e parla"). Non ancora visto dal visore
- [~] Palmo vero: il verso del palmo era quello del dorso sulle mani vere (Jarvis si attivava col dorso); corretto, e il
      copione di prova usa lo stesso verso. Pugno riconosciuto anche in proporzione alla mano (la destra vera non
      risultava mai chiusa); nel registro ogni 10 s il rapporto più basso per tarare
- [~] Palla di carta con una mano: prendi la finestra col pizzico (o la maniglia), chiudi la mano a pugno → palla in mano,
      lancia e canestro (anche se il pizzico si apre un attimo prima del pugno). Provato con le mani finte
- [~] Visore tolto: la sessione di Apollo si chiude subito, appena l'app va in pausa (wakelock finché Apollo risponde;
      con 4 s di attesa il Quest era già in standby e la chiusura arrivava solo rimettendo il visore, 2 min 19 s dopo);
      visore rimesso: lo schermo del PC riparte da solo. Da provare togliendo davvero il visore con lo schermo aperto
- [~] Segnalazioni dal visore (2026-11-26 notte, dettate a Jarvis): **Jarvis in pugno** (chiudi la mano col Jarvis sul
      palmo: mandi e lo tieni; portalo e apri la mano: resta lì, salvato), **resta dove lo lasci** (cinema, schermo del
      PC e uscita dal cinema non lo spostano più), **palmo stabile** (palmo giù per 350 ms prima di smettere, carica
      che resta 350 ms e cala piano, soglia più bassa mentre si carica), **mano chiusa in proporzione** a com'era aperta
      all'inizio (col palmo in su le dita coperte arrivavano a 1,1 e non alla soglia: ascolti finiti dopo 30 s),
      pugno anche in proporzione alla mano aperta, **zoom/presa dello schermo del cinema** anche senza colpirlo col
      raggio (curvo) e col mouse del PC, **finestra senza immagini**: dopo 6 s il pannello dice perché. Provato con le
      mani finte (presa, porta 30 cm, lascia); non con le mani vere. HDR: vedi LEGGIMI del pannello
- [~] Jarvis sul palmo (2026-11-26 sera): palmo in su → la sfera vola sopra la mano mentre il gesto si carica (0,6 s),
      resta sopra il palmo mentre ascolta, torna al suo posto quando chiudi la mano. La sfera si sposta come le altre
      finestre (mano piena, maniglia) e il suo posto si salva. Provata con le mani finte sul Quest
- [~] Prove sul PC della logica pura (`app/src/test`, `./gradlew :app:testDebugUnitTest`): `PuntatoreMano` (clic con le
      mani), 11 prove, 10 scritte dal worker locale (Qwen) su un brief stretto e riviste
- [~] Schermo del PC con le mani (2026-11-26): cursore filtrato, clic dove puntavi prima di pizzicare (niente salto),
      trascinamento solo se sposti la mano, pizzico lungo e fermo = clic destro, nessun altro "pulsante" delle mani
      (davano il clic destro), una mano sola alla volta. **Mouse vero del PC** (pannello, `mouse_vero.py`) → le mani
      smettono di muovere il cursore; **mani giunte** (o grilletto, o ✋/🖱 sulla barra) → tornano le mani
- [~] Disposizione nuova (2026-11-26, "troppo disordinate"): fila ad arco a 1,1 m con spazio tra i pannelli, fila bassa
      con dock (più largo, icona + nome) e media, sfera in basso a sinistra; dinamico più recente davanti, gli altri su
      una mensola in alto; per lo schermo del PC i pannelli si spostano di lato senza sovrapporsi. Disposizione salvata
      ripartita da zero (`disposizione3`). Pulsanti della conversazione e del dock con icona e nome tutti uguali
- [~] **2D → 3D come Moonlight XR** (`Stereo3D.kt`, porting del suo gather warp, GPL-3): ZipDepth 256 int8 su CPU
      (LiteRT/XNNPACK, ~40 ms a mappa, ~15 mappe/s), profondità mediata nel tempo, due occhi fianco a fianco sul
      pannello (StereoMode.LeftRight), profondità e convergenza regolabili. Provato sul Quest con immagini di prova
      (240/240 fotogrammi, occhi diversi); da vedere col desktop vero e col visore in testa.
- [~] 3D al livello di Moonlight XR (2026-11-25 sera): ZipDepth 512×288 fp16 sulla GPU (OpenCL, ~24 ms a mappa,
      kernel in cache: la seconda volta parte subito), 256 int8 sulla CPU se la GPU non va; copia ridotta 4×4 come
      loro; mappa mediata 30 ms per texel e 150 ms l'intervallo, da capo ai cambi di scena; ricampionamento bilaterale
      guidato dal colore a un quarto della risoluzione (σ 0,25); ricerca degli spostamenti con le occlusioni e due passi
      di Newton nel warp; comandi immagine (luminosità, contrasto, gamma, saturazione) anche in 2D e sui contenuti già
      3D (renderer a un solo occhio). Provato sul Quest con immagini di prova (GPU, bordi dritti, bianco e nero ok).
      Non portati: l'ambilight, le stanze 3D intorno allo schermo, il governatore che abbassa le mappe se il visore
      non ce la fa
- [~] Scrivere con la tastiera del Quest: a Jarvis (✎ SCRIVI) e dentro una finestra del PC (⌨)
- [~] Sentinella del tablet nel visore: sfera d'allarme rossa a sirena quando è attiva (evento `allarme` di Jarvis,
      come in Jarvis XR nel browser), pulsante 🛡 nel dock per accenderla/spegnerla (`/api/sentinella/comando`, da
      "visore"); gli eventi arrivano come avviso e, col visore addosso, si apre la foto. Non provato il 🛡 dal vero
      (non si accende la sorveglianza di casa per prova)
- [~] Guida dei gesti e dei comandi (? nel dock; la prima volta si apre da sola)
- [~] Pannelli che compaiono crescendo, uno dopo l'altro all'avvio; bip all'apertura
- [x] Il PC si ritrova da solo se cambia indirizzo (broadcast come il tablet)
- [~] Conferme con SÌ / NO grandi (come nel browser), aspetto olografico, nucleo 3D nella sfera
- [~] Gesti alla Iron Man / Minority Report (richiesta dell'utente, 2026-11-25), in `Gesti.kt`:
      palmo in su fermo davanti a te = Jarvis ascolta (nucleo arancione nel palmo; pugno o palmo girato = manda);
      due mani che si chiudono = raccogli tutti i pannelli, che si aprono = riaprili; palmo spinto verso il pannello
      davanti = video o finestra nel cinema; zoom a due mani (pizzicando tutte e due); punte delle dita luminose
- [~] Nitidezza dei pannelli: 1000 dp/m × 1,25 (`Misure`), pannelli che non si ridisegnano se niente cambia
- [~] Parola chiave "Hey Jarvis" direttamente sul Quest: microfono del Quest al PC (`/jarvis/microfono?da=visore`),
      pulsante 🎙 HEY JARVIS. Provato: il PC lo riceve e lo usa col visore addosso. Da provare: la parola detta davvero
