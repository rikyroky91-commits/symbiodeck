# Pannello PC per lo SHIELD Tablet

Pannello sempre acceso con temperature, carichi, FPS, app e scorciatoie del PC.

## Come è fatto
- `server/pannello.py`: gira sul PC (porta 47800). Legge i sensori da MSI Afterburner
  (memoria condivisa `MAHMSharedMemory`; se Afterburner è chiuso usa psutil e nvidia-smi, senza FPS
  né temperatura CPU), serve la pagina e riceve i comandi. Parte all'accesso a Windows con l'attività
  pianificata `Pannello PC` (Utilità di pianificazione, utente corrente, senza admin) che lancia
  `server/avvia-pannello.vbs` (python.exe nascosto). Dal 2026-11-14 non più dalla cartella Esecuzione
  automatica: Windows la eseguiva ~2 minuti dopo l'accesso. Una sola copia alla volta (mutex
  `Local\PannelloPCServer`; una seconda si chiude e scrive "server già in esecuzione" nel log).
  Dal 2026-12-09 `avvia-pannello.vbs` resta acceso e fa da guardiano: se il server cade (l'8/12 si è chiuso 8 minuti
  dopo l'accesso, probabilmente per un heap corrotto, e il tablet è rimasto senza PC fino al giorno dopo) lo
  riavvia dopo 5 s (60 s se è caduto entro il primo minuto) e lo scrive nel log ("server caduto…"). Con codice
  d'uscita 0 (l'altra copia già accesa) si ferma. Per spegnerlo davvero: prima si termina l'attività, poi python.
  Provato con un finto server; **non provato** con un crash vero di `pannello.py`.
- FPS: li misura RivaTuner (RTSS) agganciandosi al gioco quando parte. Dal 2026-11-28 il pannello li legge
  direttamente dalla memoria di RivaTuner (`RTSSSharedMemoryV2`, `server/rivatuner.py`), non più da Afterburner:
  con Afterburner chiuso (aveva perso l'avvio con Windows) il tablet restava senza FPS. Gioco = programma in primo
  piano che RivaTuner vede disegnare (2 s di tolleranza dopo un tocco sul tablet); media dall'avvio del gioco,
  1% low sugli ultimi 5 minuti. Se RTSS è chiuso da 15 s il pannello rilancia l'attività pianificata `RTSS`; se il
  rilevamento è spento lo scrive nel log e sul tablet. Afterburner serve ancora per la temperatura della CPU.
  RTSS aveva "Livello di rilevamento" = Nessuno (`EnableHooking=0` in
  `Profiles\Global`): il 2026-11-14 riattivato con `server/rtss-rilevamento.ps1` (da amministratore, RTSS gira
  elevato; OSD lasciato spento). Copia di prima: `RTSS-Global.prima-del-pannello`. Un gioco già aperto non
  viene agganciato: va riavviato. Da verificare con FC 27 (anti-cheat EA).
- Se il pannello non riceve dati da 8 s attenua i valori e mostra "In attesa del PC…" (PC in avvio o spento).
- `web/`: la pagina del pannello (960x600, niente librerie esterne).
- `android/`: l'app del tablet. È la schermata Home: parte da sola, resta a tutto schermo e con il
  tablet in carica lo schermo non si spegne. Prova prima `127.0.0.1` (il server lo inoltra via USB con
  `adb reverse`), poi l'IP del PC in Wi-Fi.

## Cambiare app e scorciatoie
- Dal PC (più comodo): collegamento **Pannello PC - Impostazioni** sul Desktop e nel menu Start. Trascina per
  riordinare, aggiungi dal menu Start, dai giochi Steam installati o con "Sfoglia…" (qualsiasi file o link),
  registra le scorciatoie premendo i tasti. Si salva da solo e il tablet si aggiorna subito.
- Dal tablet: ✎ in alto a destra, poi tocca un riquadro (o + e ✕).

## Spegnere il PC dal pannello
Tasto rosso ⏻ in alto a sinistra (dal 2026-11-15): chiede **Sospendi**, **Iberna**, **Riavvia** o **Spegni**
(spegnimento completo, `shutdown /s` senza avvio rapido). Il server aspetta 1,5 s, così la risposta arriva al
tablet, poi esegue (`COMANDI_ENERGIA` in `server/pannello.py`; sospensione e ibernazione con `SetSuspendState`
di .NET, che abilita da sé il privilegio di spegnimento). La pagina è servita dal PC, quindi l'app del tablet
non cambia. Provato: aspetto del menu (anteprima 960x600), rifiuto di un comando sconosciuto, comandi generati;
**non provato** eseguendo davvero sospensione, ibernazione, riavvio o spegnimento.

## Portal Boost dal pannello (2026-11-28)
In alto, al posto di ⏮ ⏯ ⏭ (restano i tre tasti del volume), c'è una **P** piena: verde = il PlayStation Portal
è collegato e la sessione è potenziata, gialla = acceso e in attesa che il Portal avvii Remote Play (gialla
lampeggiante = si sta avviando), rossa = spento o chiuso, rossa con **!** = c'è un problema, grigia = Portal
Boost non trovato. Rossa: un tocco lo avvia. Accesa: un tocco apre la finestra con lo stato, Attiva/Disattiva,
profilo 65/100 Mbps e "Ripara rete".
- Portal Boost sta fuori dal repo, in `%USERPROFILE%\Downloads\ps5-portal-relay` (altra cartella:
  `"portal_boost"` in `config.json`). La sua icona nella barra di sistema (`portal_boost_tray.py`) ora scrive
  ogni secondo `portal-boost-stato.json` e legge i comandi da `portal-boost-comando.json`; il server
  (`PortalBoost` in `server/pannello.py`) mette lo stato nel flusso (`"portal"`) e scrive i comandi. Icona che
  non scrive da 6 s = chiusa. Se è chiusa, "attiva" lancia l'attività pianificata `PortalBoost` (privilegi
  elevati, nessun UAC: il pannello non è amministratore).
- Corretta anche una criticità di Portal Boost: il relay si fermava ogni pochi minuti con "Accesso negato" su
  `status.json` (Windows non sostituisce un file che un altro processo sta leggendo). `portal_boost_run.py` ora
  riprova la sostituzione invece di cadere. I file originali di Portal Boost sono salvati accanto come
  `*.prima-del-pannello`.
- **P rossa con "!" dopo la sospensione del PC** (corretto il 2026-12-01): se il PC andava in sospensione
  con il relay acceso, la scheda di rete si spegneva sotto il relay ("Npcap packet injection failed"), la
  rete di Portal e PS5 restava da ripristinare (`recovery-required`) e da lì ogni avvio veniva rifiutato
  ("Previous relay recovery is unconfirmed") fino a "Ripara rete" a mano. Ora il tray: prima della
  sospensione ferma il relay (`PowerRegisterSuspendResumeNotification`); al risveglio aspetta 10 s; se la rete
  è da ripristinare fa da solo la riparazione, ma solo se relay e guardian sono fermi (il loro mutex
  `Global\PS5PortalBitrateLabPreview` non c'è più); un errore dei riavvii si riprova da solo ogni minuto e il
  "!" sparisce quando il relay tiene. Provato: riparazione automatica e ripartenza sul PC vero (P da rossa a
  gialla), logica in isolamento, registrazione per la sospensione. **Non provato** con una sospensione vera.
- **Tablet che resta "in attesa del PC" con Portal Boost acceso** (2026-12-11): il relay tiene l'indirizzo della
  PS5 scritto nella sua configurazione. Se il router dà quell'indirizzo al tablet (era successo: tablet e PS5
  scambiati), il relay avvelena la tabella ARP del PC e il tablet non risponde più. Rimedio: IP fissi nel router per
  PC, tablet, PS5 e Portal. Se capita di nuovo: spegnere Portal Boost e controllare che quegli IP siano i loro.
  Provato: con Portal Boost spento il tablet si è ricollegato ed è rimasto stabile.
- Provato: prove in `tests/test_portal_boost.py` (stati, avvio dell'attività, comandi); il tray in isolamento
  (stato su file e comandi, senza relay); aspetto della P nei cinque stati e della finestra (anteprima 960x600).
  **Non provato** sul tablet vero con il Portal collegato.

## Accendere il PC dal tablet (2026-11-29, app 1.13.0)
Il tablet resta acceso quando il PC dorme, quindi è lui a svegliarlo (Wake-on-LAN). PC in sospensione o spento:
tasto di accensione del tablet, poi **⏻ Accendi il PC** sotto "In attesa del PC…" (anche nella pagina d'attesa
dell'app, quella che compare quando il pannello non si carica). Idea dal Wake on LAN di Homedroid, riscritta da zero
(Homedroid è GPL-3.0: niente codice copiato).
- `server/risveglio.py`: le schede di rete vere del PC (niente virtuali, WSL, Tailscale, schede spente), quelle
  sulla stessa rete del tablet per prime, il cavo prima del Wi-Fi. Arrivano al tablet nella risposta
  dell'abbinamento (UDP e USB, campo `"wol"`: MAC, broadcast, wifi) e in `/api/config`; la pagina le passa all'app
  (`Pannello.salvaWol`), che le tiene in `pannello` -> `wol`. Il tablet le impara la prima volta che vede il PC
  acceso con l'app 1.13.0.
- `Risveglio.java`: pacchetto magico (6 x 0xFF + 16 x MAC) via UDP alle porte 9 e 7, al broadcast di ogni scheda e a
  255.255.255.255, tre volte.
- Impostazioni del PC, sezione **⏻ Accensione dal tablet**: schede usate e cosa manca (`/api/pc/risveglio`, con
  PowerShell: `Get-NetAdapterPowerManagement`, `powercfg /devicequery wake_armed`, avvio rapido). Da sospensione
  basta che Windows lasci la scheda "riattivare il computer"; da spento serve anche il Wake on LAN nel BIOS (e
  ErP spento). Dal Wi-Fi quasi nessuna scheda sveglia il PC.
- Provato: pacchetto identico in Python e Java (stesso esito byte per byte), invio e ricezione UDP, scelta delle
  schede, diagnosi su letture finte (`tests/test_risveglio.py`, `tests/test_pannello_casa.py`), aspetto del
  pulsante (anteprima 960x600). **Non provato** sul tablet vero né con un PC che si sveglia davvero.

## Casa: luci e TV con Alexa (2026-11-29)
Pulsante **🏠** in alto sul pannello: pulsanti configurabili e un campo "Di' ad Alexa…". Le luci di casa sono già
su Alexa, quindi il pannello manda ad Alexa un comando scritto, come se glielo dicessi all'Echo ("spegni le luci del
soggiorno", "accendi la tv"): funziona con tutto quello che Alexa sa comandare e risponde dall'Echo scelto.
- `server/casa.py` con la libreria `aioamazondevices` (quella dell'integrazione ufficiale "Alexa Devices" di Home
  Assistant), facoltativa (anche da `installa.ps1`). Non è un'API pubblica di Amazon: se smette di andare,
  aggiornare la libreria (stesso comando qui sotto, ha già `--upgrade`).
- La libreria vuole **Python 3.12** o più nuovo, il pannello gira sul Python 3.11 dello Store (dove stanno le
  librerie di Jarvis). Allora Alexa va in un processo a parte con il 3.12 (`server/casa_processo.py`, una riga JSON
  per richiesta; `casa.py` lo trova con `py -3.1x` e lo riavvia se cade), con la libreria in una cartella del
  progetto fuori da git: `py -3.12 -m pip install --upgrade --target server\casa-librerie -r requirements-casa.txt`.
  Non con `--user`: il Python dello Store virtualizza `AppData\Roaming` per i processi che avvia e il 3.12 non
  vedrebbe le sue librerie (provato il 2026-11-29; prima l'installazione falliva del tutto). Errori del processo in
  `server/casa-processo.log`. Provato con la libreria vera fino all'accesso; l'accesso ad Amazon e i comandi veri no.
- Accesso dalle impostazioni del PC, sezione **🏠 Casa**: email, password e codice della verifica in due passaggi
  di Amazon (serve attiva). La password non si salva: in `server/casa-login.json` (fuori da git) resta la chiave
  d'accesso; "Scollega" la cancella. Lì si sceglie l'Echo che esegue, si provano i comandi e si cambiano i pulsanti
  del tablet (`"casa"` in `config.json`, fino a 12; senza la chiave: accendi/spegni tutte le luci, spegni la TV).
- Non passano mai, né dal tablet né da Jarvis né dalle scorciatoie: acquisti, ordini, chiamate, messaggi,
  serrature, porte, cancelli e garage (`VIETATI` in `casa.py`).
- Indirizzi: `GET /api/casa` (stato e pulsanti), `POST /api/casa` `{"id": "c2"}` o `{"comando": "..."}` (tablet,
  Jarvis, impostazioni), `POST /api/pc/casa/accedi|esci|dispositivo` (solo dal PC).
- **Jarvis**: "spegni le luci del soggiorno", "accendi la tv", "luci della camera al 30 per cento", "di' ad Alexa
  di chiudere le tapparelle" li riconosce da solo (`jarvis/casa_voce.py`, in `_comando_locale`) e li passa ad Alexa
  senza nessun modello, anche in modalità privata (la frase arriva solo ad Amazon, come detta all'Echo). Le frasi
  più giri le traduce la voce con lo strumento `casa(comando)` di `voce_mcp.py` (persona.md, "Casa"). Frasi con
  PC, monitor, tablet, tastiera, RGB, Steam e simili restano a Jarvis.
- Con il PC spento la casa dal tablet non va (il collegamento ad Alexa vive nel server del PC).
- Provato: accesso, comandi, ripristino dopo un riavvio e un secondo tentativo con la chiave scaduta, divieti,
  pulsanti e indirizzi HTTP con un Alexa finto (`tests/test_casa.py`, `tests/test_pannello_casa.py`); le frasi di
  Jarvis; aspetto della finestra (anteprima 960x600) e della sezione delle impostazioni. **Non provato** con un
  account Amazon vero: le chiamate alla libreria (`_Alexa` in `casa.py`) seguono la sua versione 13.x e sono da
  verificare al primo accesso.

### Accesso con il codice per SMS (2026-11-30)
L'utente non ha la verifica in due passaggi e non aveva come avere il codice: la libreria (`login_mode_interactive`)
vuole il codice insieme alla password, quindi va solo con un'app di autenticazione. Ora l'accesso è in due passi
(`_Alexa.accedi_inizia` / `accedi_codice`, `Casa.accedi` senza codice e `Casa.accedi_codice`,
`POST /api/pc/casa/codice`): email e password, poi se Amazon chiede una verifica (pagina "come vuoi ricevere il
codice": si sceglie l'SMS; pagina del codice CVF; o la verifica in due passaggi via SMS) la pagina delle impostazioni
mostra il messaggio di Amazon ("inviato al ***-***-123") e il campo per il codice, valido 10 minuti. Codice sbagliato:
si riprova sulla stessa pagina. Se Amazon non chiede niente si entra subito. Captcha: errore, riprovare più tardi. Il
codice dell'app di autenticazione si può ancora scrivere prima (un passo solo, come prima). Usa funzioni interne di
`AmazonLogin` (`_oauth_login`, `_register_device`...: quello che fa `login_mode_interactive` dopo il codice).
Provato con pagine di Amazon finte (`tests/test_casa_accesso.py`, gira con il Python 3.12 di `casa-librerie`) e con
un Alexa finto; **non** con Amazon vero: le pagine vere possono avere nomi diversi (allora l'errore dice il titolo
della pagina inattesa).

### Primo uso vero (2026-11-30): "collegato ma non funziona"
- Accesso riuscito (Echo letti), ma ogni comando tornava `CannotAuthenticate: Unauthorized` da
  `alexa.amazon.it/api/behaviors/preview`, e il pannello diceva "fatto": la libreria manda testo, annunci, routine
  e stop in sottofondo e l'errore finisce solo nel registro (`casa-processo.log`). Con l'accesso ripreso dai dati
  salvati lo stesso comando passa (provato: l'Echo ha detto l'ora). Ora dopo il login la sessione si chiude e si
  riparte dai dati salvati (come Home Assistant), e `_Alexa._invia` aspetta l'invio e alza l'errore di Amazon.
- Poi Amazon ha risposto "Too Many Requests": ogni tentativo fallito rifaceva accesso e lettura degli Echo (una
  decina di richieste). Ora con un 429 per 2 minuti non si chiede niente ad Amazon (`Casa.CALMA`) e il messaggio lo dice.

### Il resto di Alexa per Jarvis (2026-11-29, "aggiungi tutto")
L'utente ha Alexa+. Il suo modello non è raggiungibile (nessuna API: i comandi scritti arrivano ad Alexa, ma la
risposta la dice l'Echo e non torna come testo), quindi Alexa+ si usa come **aiutante gratis** e il resto come dati.
- `casa.py`: `Casa.azione` / `POST /api/casa/azione {"azione": ...}` (tablet, Jarvis, impostazioni) con `lista`,
  `aggiungi`, `spunta`, `liste` (liste della spesa, cose da fare e quelle create nell'app), `sveglie` (sveglie,
  timer e promemoria accesi degli Echo), `sensori` (temperatura e luce degli Echo che li hanno), `storico`
  (l'ultima richiesta a ogni Echo, con il nome se c'è un profilo vocale: dov'è l'utente), `annuncio` (testo detto
  dagli Echo, uno o `"tutti"`), `routine` / `routine_elenco`, `musica` (pausa, riprendi, avanti, indietro, stop),
  `pausa_musica` / `riprendi_musica`. Le funzioni della libreria sono `_Alexa.m_*` (elenco in `METODI`): girano
  uguali nel processo a parte (`casa_processo.py`, operazione `chiama`). Routine con nomi da serrature o acquisti
  (`VIETATI`) non partono; un pulsante del tablet o un passo può avviare una routine: `routine:Buonanotte`.
- **Jarvis senza modelli** (`casa_voce.capisci_altro`, in `_comando_locale` solo se Alexa è collegata): "aggiungi il
  latte alla lista della spesa", "togli il pane dalla lista della spesa", "cosa c'è nella lista della spesa", "a che
  ora suona la sveglia", "che temperatura c'è in soggiorno" (non quelle del PC), "annuncia a tutti che è pronta la
  cena", "avvia la routine buonanotte" o il nome esatto di una routine (nomi riletti ogni 10 minuti), "metti in pausa
  la musica", "prossima canzone". Jarvis dice il risultato (`casa_voce.racconta`).
- **Ad Alexa+** (`chiedi_ad_alexa` in `jarvis.json`, acceso): "che tempo fa", "le notizie", "il traffico", "che
  impegni ho", "metti musica jazz" vanno ad Alexa così come sono e risponde lei dall'Echo scelto; Jarvis tace (0
  token, prima passavano dalla voce di Claude). Se l'Echo è in un'altra stanza non si sente nulla: spegnerlo.
- **Musica in pausa mentre parli a Jarvis** (`pausa_echo`, acceso): quando Jarvis esce dal riposo il pannello mette
  in pausa gli Echo che suonano, e al ritorno in riposo riparte solo quella musica (`casa_voce.PausaMusica`, in un
  thread: Jarvis non aspetta Amazon). Costa due richieste ad Amazon per conversazione.
- **La voce di Jarvis** ha gli strumenti `chiedi_ad_alexa`, `alexa_lista`, `alexa_info` (sveglie, temperatura,
  storico, routine), `alexa_annuncio`, `alexa_routine`, `alexa_musica` (`voce_mcp.py` → `/jarvis/interno/alexa`,
  persona.md "Casa"). Gli annunci mai per la sentinella se non chiesto.
- Provato con un Alexa finto (`tests/test_casa.py`, `tests/test_pannello_casa.py`: liste, sveglie, sensori,
  annunci, routine e divieti, musica, frasi di Jarvis e quello che dice, la pausa della musica, il processo a
  parte) e i nomi della libreria vera 17.2.3 (campi e funzioni esistono). **Non provato** con l'account vero: la
  pausa usa `api._media_handler.media_states`, che non è pubblico e può cambiare.

## Scorciatoie a più passi (2026-11-29)
Nel campo tasti di una scorciatoia si possono mettere più passi separati da `;` (fino a 16, pause fino a 15 s):
`win+d; attendi 500; apri:Steam; alexa:spegni le luci; scrivi:ciao; enter`. `apri:` un'app della griglia per
nome o un indirizzo http(s), `scrivi:` testo nella finestra davanti, `alexa:` un comando della Casa. Nelle
impostazioni del PC il pulsante **Passi** passa il campo dalla registrazione dei tasti alla scrittura a mano.
`server/sequenze.py`; si ferma al primo passo che non va e il tablet dice quale. Idea dalle sequenze di MacroPads
(Homedroid), riscritta. Le combinazioni semplici funzionano come prima.
Dal 2026-11-30 (per i gesti, valgono ovunque): `davanti:Claude` porta in primo piano la finestra già aperta di quel
programma (nome dell'eseguibile, poi parte del titolo; ridotta a icona si ripristina; se non è aperta la apre dalla
griglia) e `jarvis:ascolta`, `jarvis:sì`, `jarvis:no`, `jarvis:zitto` (vedi Gesti).

## Salute del tablet (2026-11-29, app 1.13.0)
Lo SHIELD è sempre in carica: `Salute.java` legge batteria (livello, temperatura, stato) e la zona termica più calda;
la pagina la chiede ogni 15 s (`Pannello.saluteTablet`). Da 40 °C compare in alto un 🔋 giallo, da 45 °C rosso con un
avviso (al massimo ogni 30 minuti); in modalità modifica (✎) c'è il dettaglio. Non provato sul tablet vero: le
zone termiche potrebbero non essere leggibili dall'app (allora resta solo la batteria).

## Carica del tablet ferma all'87% (2026-11-29)
Sempre al 100% sul cavo, la batteria dello SHIELD si gonfia. `server/carica.py` (un filo del pannello) ogni minuto
legge con adb livello e stato del caricatore e **ferma la carica dall'87%, la fa ripartire dall'80%**; in mezzo il
tablet va con la corrente del cavo. Il caricatore (bq2419x, `/sys/devices/platform/7000c400.i2c/i2c-1/1-006b/
charging_state`, trovato con `cerca-carica.sh`) accetta `enabled`/`disabled` solo da root: l'app non lo è, quindi lo
fa il PC, con `adb root` quando serve (LineageOS userdebug, niente `su`; riavvia adbd e per qualche secondo il
`adb reverse`, che si ricollega da solo). Solo dispositivi con quel file: il Quest non si tocca. Con il PC spento
non c'è nessuno che la riaccenda, ma senza PC il cavo non dà corrente; al riavvio del tablet il caricatore riparte
acceso. In `config.json`: `"limite_carica": {"massimo": 87, "minimo": 80}`, oppure `false` (la carica si riaccende).
Provato sul tablet vero: al 96% `charging_state` passa a `disabled` e resta così. **Non verificato** che la
batteria smetta davvero di prendere corrente: vicino al pieno le letture del sensore (lc709203f) erano le stesse
con la carica accesa e ferma; si vedrà dal livello che non risale sopra l'87% e dal registro del pannello.

## Simbiosi con il PC
- La simbiosi vive nel processo dell'app (`Applicazione.java`), dichiarato `android:persistent="true"`:
  Android lo avvia all'accensione, non lo chiude per memoria e lo riavvia se muore (provato con `kill -9`).
  Prima stava nell'activity: il 2026-11-14 Android l'ha chiusa (ANR a schermo spento) e lo schermo non si
  riaccendeva più. Conseguenza: `adb install` non aggiorna più l'app, vedi "Ricostruire l'app del tablet".
- PC in sospensione o spento: il server avvisa il tablet (eventi di Windows) e il tablet spegne lo schermo.
  In sospensione l'avviso spesso **non arriva** (Windows si sospende prima): il server manda un dato al
  secondo, e se il flusso tace da 15 s il tablet spegne comunque lo schermo ("PC muto"). Se il PC non si è
  mai fatto vivo, dopo 45 s. PC di nuovo acceso: lo schermo si riaccende da solo.
  (Dopo l'avvio del tablet, o quando il PC ricompare via USB, l'attesa è di 150 s: il PC può essere in avvio.)
- Dopo la ripresa dalla sospensione adb può restare **offline** (niente `adb reverse`: pannello fermo su "In
  attesa del PC", nemmeno `adb kill-server` lo sblocca, solo staccare il cavo). Se il PC si ricollega via USB
  ma in 40 s non arrivano dati, l'app spegne e riaccende il debug USB (`Settings.Global.ADB_ENABLED`, serve
  `WRITE_SECURE_SETTINGS` in `privapp-permissions-pannello.xml` e nell'APK di `/system`), al massimo 2 volte e
  solo nei 4 minuti dopo il ricollegamento (mai a PC addormentato: ricollegare l'USB potrebbe svegliarlo).
  Provato simulando il ricollegamento: adb è caduto ed è tornato in 3 s; con un vero adb offline non provato.
- 2026-11-15, ripresa vera: il tablet ha ritrovato il PC via Wi-Fi, quindi la riparazione (che guardava solo
  "nessun dato") non è scattata, e la pagina del pannello è rimasta ferma sull'indirizzo USB. Dall'app 1.8.1:
  se i dati arrivano **solo dalla rete** con il cavo collegato a un PC acceso, dopo 20 s si riavvia il debug USB
  (al massimo 2 volte, poi di nuovo dopo 30 min; ogni 10 s si prova se l'USB risponde di nuovo). E la pagina
  (`web/pannello.js`), dopo 20 s senza dati, chiede all'app di ricaricarsi provando tutti gli indirizzi.
  Non provato con un adb offline vero (non si riesce a simularlo: il server rimette `adb reverse` ogni 15 s).
- Cosa riaccende lo schermo: il flusso del server ("acceso"), il **collegamento dati USB** (broadcast
  `android.hardware.usb.action.USB_STATE`, `configured=true`: un PC acceso ha riconosciuto il tablet) oppure
  un caricatore da muro (AC). La sola corrente USB **no**: il PC ha l'Avvio rapido (Windows va in ibernazione,
  `LastBootUpTime` non cambia) e la sua porta dà corrente anche da spento; allo spegnimento la toglie e la ridà
  per un attimo. Il collegamento USB nei 90 s dopo l'avviso di spegnimento/sospensione si ignora.
- Android accende da sé lo schermo a ogni cambio di corrente (anche a PC in sospensione la porta la toglie e
  la ridà): se il PC non manda dati, l'app lo rispegne dopo ~1 s (si vede un lampo), anche se lo schermo era
  stato spento a mano con il tasto.
- PC spento e tablet senza corrente: il tablet **non** si spegne, resta a schermo spento con la CPU libera di
  dormire (il wakelock parziale si tiene solo in carica). Si spegne del tutto solo con batteria ≤ 10 %, senza
  PC e senza corrente da 1 minuto (serve l'app in `/system/priv-app/PannelloPC` con
  `privapp-permissions-pannello.xml`, e `dpm set-active-admin`).
- Perché non si spegne: da spento del tutto lo SHIELD Tablet non riparte collegando il cavo. Con
  `fastboot oem off-mode-charge 1` (impostazione attuale) mostra la batteria disegnata dal bootloader NVIDIA
  (partizioni CHG/LBP), quindi Android non parte e una regola `on charger` non serve; con `off-mode-charge 0`
  resta proprio spento. Provato il 2026-11-14: serve il tasto di accensione.
- Provato il 2026-11-14 (app 1.4.1), con eventi di Windows simulati, server fermato e `dumpsys battery`:
  sospensione/ripresa, spegnimento/annullato, PC irraggiungibile, niente corrente → resta acceso, corrente
  tornata → schermo acceso. Non provato: lo spegnimento a batteria ≤ 10 % e uno spegnimento vero del PC.
- 2026-11-14 sera, spegnimento vero (app 1.4.1): il tablet ha spento lo schermo all'avviso, ma 50 s dopo l'ha
  riacceso il ritorno della corrente USB a PC spento. Corretto nell'app 1.5.2 e provato simulando avviso,
  corrente USB tolta/ridata e `USB_STATE` (schermo resta spento; si riaccende con USB dati dopo 90 s o con il
  server). Da verificare con il prossimo spegnimento vero che `configured` resti `false` a PC spento.

## Secondo monitor
- Pulsante **Monitor** (o scorrimento dal bordo destro verso sinistra): Artemis apre l'app Apollo
  "Secondo monitor tablet", che crea un monitor virtuale *in più* (layout `extended`): la TV resta com'è.
- Schermata di blocco: lo spegnimento dello schermo con `lockNow` (simbiosi) lascia attiva la schermata di blocco
  a scorrimento. Il pannello ci sta sopra (`FLAG_SHOW_WHEN_LOCKED`), Artemis no: Android lo metteva in pausa
  appena aperto e lui si chiudeva ("il secondo monitor non parte", 2026-11-14). Dall'app 1.7.2 il pannello la
  toglie con `requestDismissKeyguard` (senza PIN non serve toccare nulla) prima di aprire Artemis e a ogni
  ritorno in primo piano. In alternativa: Impostazioni > Sicurezza > Blocco schermo: Nessuno (non fatto).
- La dock si apre solo se il monitor virtuale è **in più** rispetto a uno schermo vero: con la TV spenta Apollo
  tiene acceso un monitor virtuale come unico schermo del PC, e il 2026-11-15 la dock ci era finita sopra.
- Per tornare al pannello: scorrimento dal bordo sinistro verso destra. La sessione si chiude
  (`terminate-on-pause`) e il monitor virtuale sparisce.
- Sul monitor del tablet compare da sola una **dock** in basso (`server/dock.py`, appbar di Windows: le finestre
  massimizzate si fermano sopra) con le app della sezione "Secondo monitor" del companion. Toccando un'icona
  l'app si apre e la sua finestra viene portata e massimizzata sul monitor del tablet. Le app del Microsoft
  Store (es. Claude) si aprono con `shell:AppsFolder\<AppID>`.
- App **già aperta** (dal 2026-11-15): prima il server aspettava che Windows portasse davanti la finestra, ma
  Windows non lo permette a un processo in secondo piano, e l'app restava dov'era (con Claude aperto sul monitor
  principale bisognava cliccarla sulla barra delle applicazioni). Ora cerca le finestre dell'app per
  AppUserModelID (`id_app`: proprietà della finestra o pacchetto del processo; Esplora file per classe
  `CabinetWClass`) e sposta direttamente quella più in alto. La finestra viene anche alzata sopra le altre
  (`metti_davanti`: sempre in cima e poi no, aggancio all'input), e la dock al tocco chiama
  `AllowSetForegroundWindow` così l'app che si apre può venire davanti. Provato: riconoscimento di Claude ed
  Esplora file aperti; **non ancora provato con un tocco vero** dalla dock. Le app della dock indicate come file
  `.lnk` usano ancora solo il vecchio modo (finestra nuova o finestra che viene davanti).
- **Posizione del monitor del tablet** (dal 2026-11-15): Windows metteva il monitor virtuale a destra dello
  schermo principale, ma il tablet sta a sinistra, quindi il mouse andava dalla parte sbagliata e non tornava su
  FIFA. Con `"lato_tablet": "sinistra"` (o `"destra"`) in `config.json` il server, a ogni comparsa del monitor,
  lo mette da quel lato allineato in basso (`sposta_tablet`, una volta sola per comparsa). Sul PC di casa è
  impostato `sinistra`; senza la chiave non si sposta niente. Provato: il monitor è passato a (-2880, 540).
- **Spazio della dock** (dal 2026-11-15): la registrazione come appbar non riduceva l'area di lavoro del tablet
  e le finestre massimizzate finivano sotto la dock. Ora la dock ogni 2 s controlla l'area di lavoro e, se
  serve, la reimposta (`riserva_spazio`, anche con `SPI_SETWORKAREA`); è anche più bassa (7,5% dello schermo,
  prima 10%). Provato: area di lavoro fino a 2039, dock da 2039 a 2160, Claude massimizzato sopra la dock.
- **Giochi a schermo intero** (dal 2026-11-15, `CustodeGioco` in `server/pannello.py`): un tocco sul tablet con
  Artemis sposta il mouse del PC sul monitor virtuale e clicca lì, e il gioco perdeva i comandi (in FC 27 serviva
  Alt+Tab). Ora, se la finestra davanti era a schermo intero su uno schermo vero e il primo piano passa altrove
  mentre il cursore è sul monitor virtuale, il server si ricorda il gioco e gli ridà il primo piano (con il
  cursore al centro del suo schermo) **appena usi il controller** (XInput: tasto, grilletto o levetta oltre la zona
  morta). Finché il controller resta fermo puoi scrivere sul tablet quanto vuoi. Prima la regola era "dito fermo
  1,2 s" e, scrivendo sul tablet con FIFA aperto, la tastiera tornava al gioco dopo pochi secondi (log del
  2026-11-15: sei ritorni in un minuto). Senza controller collegato il gioco torna quando il cursore lascia il
  monitor del tablet. Si aspetta la fine dell'apertura di un'app dalla dock; un Alt+Tab fatto apposta non viene
  toccato. Il ritorno riprova fino a 3 volte (l'ultima con `SwitchToThisWindow`, come Alt+Tab). Si spegne con
  `"torna_al_gioco": false` in `config.json`. Provato: la decisione (`python tests/test_custode.py`), la lettura
  del controller e il riconoscimento di FC 27; un tocco vero ha funzionato con la regola vecchia, **la regola del
  controller non è ancora provata dal vero**.
- **Caratteri più grandi sul tablet** (dal 2026-11-15): con `"scala_tablet": 250` in `config.json` il server, a
  ogni comparsa del monitor virtuale, imposta il ridimensionamento di Windows di quel solo display
  (`scala_display`, la stessa impostazione di Impostazioni > Schermo > Scala, via `DisplayConfigSetDeviceInfo`).
  Prima era al 175%. Sul PC di casa è impostato 250; senza la chiave non si cambia niente. Provato: la lettura
  della scala (schermo principale 200%, uguale a `GetDpiForMonitor`); l'impostazione sul tablet **non ancora
  provata** (il monitor virtuale non c'era).
- L'app si aggiunge ad Apollo con `server/apollo-secondo-monitor.ps1` (da amministratore; copia di
  sicurezza `apps.json.prima-del-pannello`). Le altre app e gli altri dispositivi non cambiano.
  Attenzione: in Vibepollo 1.18.4 il layout globale predefinito è `exclusive` (spegne gli altri schermi).

Tasti validi nelle scorciatoie: ctrl, shift, alt, win, a-z, 0-9, f1-f24, tab, esc, enter, space,
printscreen, left/up/right/down, home, end, pgup, pgdn, insert, delete, volume_up/down/mute,
media_play_pause/next/prev. Le scorciatoie non arrivano alle finestre avviate come amministratore.

## Ricostruire l'app del tablet
Serve se cambia l'IP del PC o il token in `config.json`, o se cambia il codice:

    python android/costruisci.py --installa

Alza prima `--version-code` in `costruisci.py`. L'app è persistent: lo script fa `adb root`, sostituisce
`/system/priv-app/PannelloPC/PannelloPC.apk` e riavvia il tablet (al riavvio vince la versione più alta;
`pm uninstall -k` fallisce con `DELETE_FAILED_DEVICE_POLICY_MANAGER` perché l'app è amministratore, ed è
normale). Un permesso privilegiato nuovo va prima aggiunto a `privapp-permissions-pannello.xml` in
`/system/etc/permissions/` (con il controllo "enforce" un permesso mancante può bloccare l'avvio).

## Note sul tablet (SHIELD Tablet K1, LineageOS 16, 2 GB di RAM)
- Su questo tablet YouTube, Reddit, app Google, Gemini, Foto, Stremio, Chrome e due lettori QR sono
  disattivati (Impostazioni > App per riattivarli): partivano tutte all'avvio e, con 2 GB di RAM,
  bloccavano Android con lo schermo nero (watchdog in `prepareUserStorage`).
- "Apri Android" (in modalità modifica) apre il launcher normale; il tasto Home riporta al pannello.
- Se lo schermo resta nero: Power premuto 15 secondi.

## Jarvis: comandi vocali (dal 2026-11-23, app 1.9.0)
Si dice **"Hey Jarvis"** vicino al tablet (anche a schermo spento), si sente un doppio suono, poi si parla:
"apri Spotify", "quanto spazio c'è sul disco C?", "cancella i file temporanei"… Claude Code esegue sul PC e
Jarvis risponde a voce dal tablet. Pannello di Jarvis sul tablet: **scorrimento dal bordo sinistro verso destra**
(o la linguetta luminosa a sinistra), con la sfera animata, la conversazione, un campo per scrivere e le
impostazioni. Dal PC: sezione 🎙️ Jarvis nella pagina delle impostazioni. Con "Hey Jarvis" (o **Parla**) il tablet
passa da solo al pannello di Jarvis; dopo **2 minuti senza discussioni** (nessuna frase, risposta, domanda aperta,
dettatura o tocco sul pannello) torna da solo al pannello principale.

- **Pronuncia**: il modello della parola chiave (`hey_jarvis` di openWakeWord) è inglese. Detto all'inglese
  ("Hei Giàrvis") scatta con punteggio 0,98–1,00; "Ehi Jarvis" letto all'italiana ("Iàrvis") solo 0,10 (prova con
  voci sintetiche, 2026-11-23). Se non scatta: pronuncia inglese, oppure "Sensibilità" più alta nel pannello.
- **Parola chiave verificata** (2026-11-24 sera, richiesta dell'utente: "deve attivarsi solo quando lo dico io").
  Con la sensibilità a 0,40 il registro mostrava decine di attivazioni a vuoto mentre si parlava d'altro, tutte tra
  0,40 e 0,51 (frasi qualsiasi dette in casa); quelle vere 0,93–0,97. Ora sotto `parola_sicura`
  (0,9) Jarvis non si accende subito: Whisper trascrive gli ultimi 2 s **senza suggerimento** (quello normale contiene
  "Jarvis") e si accende solo se c'è il nome (`NOME` in `voce_claude.py`: "Jarvis", "giarvis", "GARVIS", "jervis"…).
  La verifica gira in un altro thread e quello che dici intanto si tiene: "Hey Jarvis apri Spotify" detto di fila
  arriva intero (senza suono d'attivazione, che coprirebbe le parole). Whisper guasto = non si accende. Si spegne con
  `"verifica_parola": false` in `jarvis.json`. Registro: `parola chiave confermata/scartata da Whisper: '…'`.
  **Provato**: ciclo di ascolto vero con parola chiave, VAD e Whisper finti (`tests/test_jarvis_parola.py`, 6 test);
  Whisper large-v3-turbo vero sulla GPU con voce sintetica Piper: 13 frasi su 13 giuste (5 con "Jarvis", anche in
  mezzo a una frase; 8 comuni scartate, comprese quelle che lo avevano acceso), ~0,15 s. Sulla CPU (gioco) ~3,5 s.
  **Non provato**: con la voce vera dell'utente al tablet.
  **Con la voce vera** (2026-11-26 sera, "Jarvis del tablet è in attesa e quando dico hey Jarvis non mi sente"): la
  parola chiave scattava (0,54–0,83) ma la verifica la scartava. Whisper aveva scritto "Ehi Tarvis", "Ehi Cervis",
  "e carvis", "E carvissi", "E' già visto" e, a 0,83, "Grazie." (la sua invenzione sull'audio corto). Ora `NOME`
  accetta qualunque lettera prima di "-arvis"/"-ervis" (con la "r": "Travis", "Davis", "avvisi", "servizio" restano
  fuori) e da `parola_quasi_sicura` (0,75) basta un Whisper senza parole vere (`ALLUCINAZIONI`); le attivazioni a
  vuoto erano tutte tra 0,40 e 0,51. Sul registro intero, degli scarti passano ora solo i 5 tentativi veri.
  Provato: `tests/test_jarvis_parola.py` (9 test), Jarvis riavviato con `/jarvis/riavvia`, tablet ricollegato.
- **Ancora non riconosciuto** (2026-11-27, "quando dico hei jarvis non mi riconosci"): nel registro la parola chiave
  scattava (0,41-0,69) e la verifica scartava ("Grazie.", "che non"…). `dice_jarvis` ora, se senza suggerimento il
  nome non esce, riprova suggerendo solo la parola "Jarvis" (`hotwords`): con voci sintetiche 54 conferme su 54
  invece di 49 ("Ehi Yardis", "Gerdes", "Argus" ora passano), nessun nome inventato sul rumore, 14 falsi invece di
  10 su 598 spezzoni di altro parlato. **Non provato** con la voce vera. L'audio degli scarti non si salva, quindi
  non si sa quali righe del registro fossero tentativi veri.
- **Allenarlo sulla voce vera** (2026-11-27, `server/jarvis/allena_parola.py`): dalla cartella `server`,
  `python -m jarvis.allena_parola registra si 60` ("Hey Jarvis" ripetuto), `registra no 120` (altro parlato), poi
  `prova` (accensioni e conferme) e, con almeno 2 registrazioni per tipo, `allena` (modello di openWakeWord sulla
  voce, confrontato sull'ultima registrazione di ogni tipo, tenuta fuori). Registra solo quando lo chiedi e per il
  tempo chiesto; i WAV restano in `jarvis-dati/parola/`. Jarvis non usa ancora il modello allenato.
  Non provato: con la voce vera dopo la correzione.
- **Come è fatto** (`server/jarvis/`, processo a parte avviato e tenuto in vita da `pannello.py`, porta 47802,
  stesso token del pannello; `adb reverse` inoltra anche la 47802):
  - `principale.py`: stati (riposo, ascolto, penso, lavoro, parlo, conferma, seguito), parola chiave sempre
    attiva (interrompe Jarvis mentre parla), rilevamento del parlato (Silero), server HTTP per il tablet;
  - `voce_claude.py`: faster-whisper (large-v3-turbo sulla GPU con le DLL CUDA di pip, se no `small` sulla CPU:
    ~2 s per una frase) e voce edge-tts (it-IT-DiegoNeural, serve Internet);
  - `esecutore.py`: un processo `claude -p` sempre aperto (stream-json): la conversazione continua da un comando
    all'altro, la risposta si dice frase per frase mentre arriva. Personalità in `persona.md`;
  - `guardia.py`: hook PreToolUse di Claude Code. Azioni irreversibili (cancellare, spegnere, registro,
    disinstallare, `git push`, inviare messaggi…) → Jarvis chiede "Confermi?" a voce (o Sì/No sul tablet), 45 s
    senza risposta = no. Livelli: irreversibili (predefinito), sempre, mai;
- **Solo Claude** (deciso il 2026-11-23): la modalità Gemini Live è stata tolta. L'abbonamento Google AI Pro alza i
  limiti dell'app Gemini, di AI Studio sul web e di Gemini CLI, ma non dà quota API a un programma: servirebbe una
  chiave a parte, gratuita con limiti o a pagamento. Jarvis usa solo Claude Code con l'abbonamento Claude.
- **Tablet** (`JarvisServizio.java`): servizio in primo piano (notifica "Jarvis") nel processo persistente; manda il
  microfono al PC (PCM 16 kHz) e suona la voce che arriva (trame `[tipo][lunghezza][dati]`, vedi `trame.py`).
  Wakelock parziale e Wi-Fi ad alte prestazioni mentre il PC è collegato, anche a batteria; fuori da Doze
  (`allow-in-power-save` in `privapp-permissions-pannello.xml` e `dumpsys deviceidle whitelist`). Permesso del
  microfono concesso dall'installazione (`pm grant`).
- Impostazioni in `server/jarvis.json` (fuori da git), registro in `server/jarvis.log`.
  Si disattiva del tutto con `"jarvis": false` in `config.json`. Dipendenze: `requirements-jarvis.txt` (~3 GB con
  i modelli; `installa.ps1` lo chiede). Claude Code deve aver fatto l'accesso: `claude auth login`.
- **Voce e compiti separati** (2026-11-23): la sessione principale di Claude Code è la *voce* (predefinito
  Sonnet, ragionamento basso: risponde subito) e i compiti li fa il sotto-agente *esecutore* (`--agents`, prompt in
  `server/jarvis/esecutore.md`; predefinito Opus, ragionamento alto). La separazione è obbligata dalla guardia: con
  `JARVIS_DELEGA=1` ogni strumento chiamato dalla voce (hook senza `agent_type`) viene rifiutato con l'invito ad
  affidarlo all'esecutore. Modelli e ragionamento si impostano a parte nel pannello e sul PC. Provato: la voce ha
  provato Bash, è stata respinta, ha passato il compito, l'esecutore (Opus) l'ha fatto e la voce ha riassunto.
- **Lavori in sottofondo e aggiornamenti** (2026-11-23): l'esecutore parte in sottofondo, la voce resta libera
  (si può continuare a parlarle) e riporta da sola il risultato quando arriva. Jarvis segue i lavori con gli eventi
  `background_tasks_changed` / `task_progress` / `task_notification` di Claude Code (stream-json) e legge le ultime
  azioni dal registro del sotto-agente (`<sessione>/subagents/agent-*.jsonl`). Se lavora e Jarvis tace da 30 s
  (impostazione "Ogni quanto"), una frase di aggiornamento scritta al volo da Haiku (`claude -p --model haiku
  --tools ""`, ~6 s), con una frase fissa di riserva. Il pannello mostra "Lavoro in corso". Provato: servizi
  automatici fermi, ~1 minuto di lavoro, un aggiornamento e poi il risultato.
- **Testo dicibile** (2026-11-23): la sintesi vocale leggeva i simboli alla lettera ("#cosa ti propongo#" →
  "cancelletto…"). `pulisci_per_voce` (`trame.py`) ora toglie ogni simbolo di formattazione, trasforma elenchi e
  tabelle in frasi (una pausa per voce), frecce in "poi", unità in parole ("37 GB" → "37 giga", "72°C" → "72
  gradi", "3840x2160" → "3840 per 2160"), e i due punti non spezzano più la frase. In più la persona chiede alla
  voce di raccontare i risultati invece di leggerli (le due o tre cose che contano, il resto su richiesta).
  Il registro `jarvis.log` ora contiene ogni frase detta (`detto:`).
- **Riavviare Jarvis da amministratore**: un processo senza privilegi non può fermarlo. `POST /jarvis/riavvia`
  (token del pannello) lo fa chiudere da solo con codice 3; lo fa ripartire l'attività o `pannello.py` (entro un
  minuto). Prima di questa versione: rieseguire `server\jarvis-amministratore.ps1`, che lo ferma e lo riavvia.
- **Interromperlo mentre parla** (2026-11-23, app 1.9.1): mentre Jarvis parla il microfono resta in ascolto; se una
  voce supera di 1,6 volte l'eco attesa per ~400 ms, Jarvis si zittisce, butta il resto della risposta (anche le frasi
  già sintetizzate: contatore `gen_voce`) e ascolta la frase dall'inizio (800 ms tenuti da parte). L'eco attesa è
  il volume di quello che Jarvis sta facendo uscire (massimo dell'ultimo secondo) per un rapporto imparato nei primi
  480 ms di ogni frase (`Interruzione` in `trame.py`). Simulato con voci sintetiche, eco al 10-90% e ritardi di
  150-350 ms: mai scattato sulla sola eco; con eco debole (10%) si ferma 0,4-0,8 s dopo che la persona parla, con
  eco forte (35% e oltre) la persona non viene distinta. Per questo il tablet usa la modalità "chiamata"
  (`VOICE_COMMUNICATION`, `MODE_IN_COMMUNICATION`, impostazione "Cancellazione dell'eco"): lo SHIELD Tablet **non**
  ha l'effetto `AcousticEchoCanceler` ("AEC non disponibile"), da misurare se la modalità chiamata riduce comunque
  l'eco (`jarvis.log`: "eco della voce" dopo ogni frase, efficace sotto 0,15). La parola chiave resta sempre attiva
  per interromperlo.
- **Cancellazione dell'eco sul PC** (2026-11-24, `server/jarvis/eco.py`, impostazione "Cancellazione dell'eco sul
  PC", `aec_pc`, accesa di serie). Jarvis sa esattamente cosa manda alle casse, quindi lo toglie dal microfono come un
  vivavoce. Tutto quello che Jarvis ascolta (parola chiave, interruzione, trascrizione) passa dal segnale pulito.
  - **Filtro**: lineare a blocchi in frequenza (14 x 256 campioni = 224 ms), due copie: una impara sempre, l'altra
    pulisce e copia la prima solo quando cancella meglio, così chi parla sopra non lo rovina. Meno dell'1% di un core.
    Provato prima WebRTC (AEC3, pacchetto `livekit`): con l'eco forte schiaccia anche la voce di chi parla sopra
    (misurato 4117 → 91) e "Hey Jarvis" detto sopra la sua voce non veniva più riconosciuto (0 casi su 12; con il
    filtro lineare 11 su 12).
  - **Tempi**: il microfono si data contando i campioni (l'ora di arrivo dei pacchetti oscilla di decine di ms) e il
    riferimento con l'orario teorico in cui suona. `Uscita` ora ha un solo thread che manda l'audio su un orologio
    continuo e, tra una frase e l'altra e per 1,5 s dopo l'ultima, silenzio: il buffer del tablet (~0,5 s) non si
    svuota e il ritardo casse → microfono resta identico. Prima a ogni frase il tablet ripartiva da buffer vuoto con
    qualche ms o decina di ms di differenza, il filtro (allineato al campione) perdeva l'eco e scattavano falsi allarmi.
  - **Ritardo**: primo aggancio con una correlazione PHAT microfono/riferimento, precisa al ms (prima gli inviluppi
    sbagliavano di decine di ms e cambiavano idea a ogni risposta, facendo ripartire il filtro); si ricorda in
    `jarvis-dati/eco-ritardo.json`. Dopo, se l'eco si sposta (nuova risposta, rete), ogni blocco controlla se nel
    pulito resta qualcosa di simile all'eco prevista e forte (meno di 12 dB tolti): allora quel blocco non vale per le
    decisioni e, al secondo di fila, si misura la nuova posizione del percorso diretto rispetto a una "fotografia" del
    filtro di quando andava bene, la si verifica sui dati e si riallinea al campione rimettendo la fotografia
    (corretti in simulazione salti da -40 a +120 ms in ~250 ms). La stima grossolana interviene solo se la
    cancellazione fallisce per secondi.
  - **Decisioni**: interruzione a voce solo a cancellazione agganciata (10 dB o più tolti, mediana degli ultimi ~5 s,
    valida fino a 1,5 s dopo perché chi parla sopra abbassa la misura) e senza perdite in corso, con un'`Interruzione`
    che impara solo dal segnale pulito. Se le casse saturano il microfono, per quel tratto resta solo "Hey Jarvis" (il
    registro lo dice una volta: "volume troppo alto?"). Dopo ogni suono o frase, senza cancellazione agganciata, la
    coda d'eco (ritardo + 0,3 s) non si ascolta: l'eco del suono di attivazione era diventata un "Sì!". All'interruzione
    si tengono 1,6 s di audio già pulito, così la frase non perde l'inizio.
  - **Trascrizione**: il suggerimento per Whisper era "Jarvis, apri Spotify. Sì, confermo." e Whisper sul rumore lo
    ripeteva: un "Sì, confermo." inventato durante una richiesta di conferma avrebbe approvato un'azione irreversibile.
    Ora il suggerimento non è un comando né una risposta e una trascrizione che lo ripete si scarta; scartate anche le
    frasi tipiche dei sottotitoli ("Grazie per la visione", "Iscriviti al canale"...) e i segmenti che Whisper stesso
    dà per silenzio.
  - **Provato** (2026-11-24) con il Jarvis intero (Claude vero) e un tablet finto che fa eco come quello vero
    (buffer, ritardo 0,3 s, stanza, casse che distorcono, ripartenze con 0-80 ms di differenza): eco al 10% e al 30%,
    7 prove su 7 (risponde; nessun falso allarme sulla sua eco; si ferma quando gli parli sopra in ~0,5 s e trascrive
    la frase intera, "Aspetta, fermati un attimo, parlami solo dei primi computer."; "Hey Jarvis" sopra la sua voce lo
    ferma, non riprende la risposta vecchia e risponde alla richiesta nuova). Eco al 60% (satura il microfono): nessun
    falso allarme, "Hey Jarvis" funziona, l'interruzione a voce spesso no. Eco tolta 25-29 dB.
    `tests/test_jarvis_eco.py`: 12 casi (spostamenti, risposte nuove, casse che distorcono, interruzioni...).
    **Da misurare dal vivo con il tablet vero** (`jarvis.log`: "eco della voce dopo la cancellazione" dopo ogni
    risposta, con ritardo e dB tolti).
- **Modalità gioco** (2026-11-24, richiesta dell'utente: è un PC da gioco, scheda video e processore non vanno tenuti
  occupati). Misurato a riposo: Jarvis usa ~0,4% del processore e 85 MB di RAM (parola chiave e rilevamento della voce
  sulla CPU, leggerissimi); il peso è Whisper large-v3-turbo sulla scheda video (2-3 GB). Ogni 5 s `rileva_gioco()`
  guarda i dati del pannello (`/api/stato`): FPS di RivaTuner presenti = gioco; altrimenti finestra a schermo intero
  con la GPU oltre il 40%, o GPU oltre il 70% (ma non se a caricarla è llama-server). Entra dopo 2 rilevamenti di fila,
  esce dopo un minuto senza gioco. In gioco: Whisper passa alla CPU (`medium` int8, 4 thread: più preciso di `small`,
  che resta sceglibile come "veloce" in `stt_cpu`) e la scheda resta tutta al
  gioco; il modello locale dell'emergenza non si accende ("lo accendo quando finisci") e, se era acceso da Jarvis, si
  spegne. Impostazione `modalita_gioco` (pannello: "Modalità gioco"). **Non provato con un gioco vero.**
- **Modalità emergenza** (2026-11-24, `server/jarvis/emergenza.py`): senza Internet (2 controlli di fila falliti
  verso api.anthropic.com e 1.1.1.1, ogni 20 s) o quando Claude risponde con un errore di limite d'uso (per 30
  minuti, poi riprova) Jarvis passa al cervello locale e lo dice a voce; torna a Claude da solo quando è possibile.
  Impostazioni: `emergenza` auto | sempre | mai, `modello_emergenza` 27b | 27b-mtp.
  - Cervello: Qwen 3.8 27B del worker su llama-server (`C:\Users\<utente>\llm\start-server.ps1`, porta 8099). Scelto
    il profilo "27b" (32K di contesto, 40-46 token/s): è lo stesso modello del profilo MTP (~93 token/s) ma con il
    doppio di memoria, che per un agente con strumenti conta più della velocità. Lo spegne quando esce, se l'ha
    acceso lui.
  - Un solo `claude --bare -p` (`EsecutoreLocale`) fa voce ed esecutore, puntato al server locale con le stesse
    variabili del worker; strumenti essenziali, guardia, schermo; personalità in `persona_locale.md`.
  - Voce: Piper (`piper-tts`, voce `it_IT-paola-medium` in `server/jarvis-dati/piper/`, ~60 MB, fuori da git): pronta
    in 0,04-0,15 s dopo il primo caricamento. Usata anche quando edge-tts non risponde.
  - Scheda video: quando gira llama-server (worker o emergenza) Whisper passa da solo alla CPU (`small`) e torna
    sulla GPU dopo; prima il worker restava senza VRAM ed era lentissimo.
  **Provato**: voce Piper; cervello locale (con il modello MoE del worker: "quanti file ci sono in tests?" → PowerShell
  e risposta in italiano in 42 s); entrata e uscita con un Jarvis finto (`tests/test_jarvis_emergenza.py`). Non
  ancora provata la commutazione automatica dal vivo (Internet staccato o limite vero).
  - **Misure del 2026-11-24** (Claude Code 2.1.331 `--bare` con gli stessi parametri di `EsecutoreLocale`, contro un
    server finto che registra le richieste; non sul PC di Jarvis). Il prompt mandato al modello locale è piccolo:
    ~2.150 caratteri di istruzioni (persona compresa) + 12 strumenti (Bash, Edit, Read e i 9 dello schermo) per
    ~6.700 caratteri, in tutto **~2.500 token**. Quindi i 42 s della prova non venivano dal prompt di Claude Code
    e un ciclo d'agente più leggero (idea presa da OpenJarvis) non serve. Trovati due problemi veri, corretti:
    1. Claude Code manda `thinking: adaptive` anche a llama-server: Qwen ragiona prima di ogni risposta, e a 40-46
       token/s mille token di ragionamento sono ~25 s. Ora `MAX_THINKING_TOKENS=0` (provato: il campo sparisce dalla
       richiesta). Impostazione `ragionamento_locale` (falso) per riaccenderlo. Se llama-server ragiona lo stesso per
       conto suo (dipende da come lo avvia `start-server.ps1`), va spento lì: `--reasoning-budget 0`.
    2. Claude Code crede che il modello "worker" abbia **1.000.000 di token** di contesto e non riassumeva mai la
       conversazione: dopo un po' di turni (o pochi screenshot) andava oltre i 32K (16K con MTP) di llama-server.
       Ora `CLAUDE_CODE_AUTO_COMPACT_WINDOW` = 65% del contesto vero (letto da `/props` di llama-server, se no dal
       profilo). Provato col server finto: con la soglia il riassunto parte ("compact_boundary"), senza no. Il
       riassunto scatta dopo il turno che supera la soglia, per questo il margine è largo.
    In `--bare` questa versione di Claude Code non dà Write, Glob, Grep e WebFetch anche se chiesti: la persona
    locale ora dice di usare PowerShell al loro posto.
  - **Da misurare sul PC di Jarvis**: tempo di una richiesta locale prima e dopo (registro di llama-server: righe
    `prompt eval` e `eval`), se Qwen ragiona ancora, e il profilo `27b-mtp`: con il prompt a ~2.500 token e il
    riassunto automatico, i 16K bastano probabilmente per la voce e la velocità raddoppia.
- **Memoria a lungo termine** (2026-11-24, `server/jarvis/memoria.py`, idea da OpenJarvis). Dopo ogni scambio, in un
  thread a parte, Haiku (`claude -p --model haiku --tools ""`, prompt minimo) legge domanda e risposta e propone i
  fatti stabili da ricordare e quelli superati (es. "i giochi ora sono sul K" toglie "sul J"); in emergenza lo fa il
  modello locale, durante il gioco niente. Se l'esecutore sta lavorando si aspetta il turno con l'esito. Le richieste
  sotto le 4 parole non contano. I fatti (massimo 80, in `server/jarvis-dati/fatti.json`) entrano in fondo ai
  prompt di voce, esecutore e cervello locale quando il processo parte (`componi`): così anche il modello locale sa
  dove tieni le cose. La voce ha due strumenti in più: `ricorda` ("ricordati che…", fiducia "utente") e `dimentica`.
  Sul tablet: Impostazioni > Memoria (interruttore, elenco con ✕, svuota). API: `GET/POST /jarvis/memoria`.
  - **Quarantena** (`server/jarvis/sicurezza.py`): ogni fatto passa da uno scanner di istruzioni nascoste (italiano e
    inglese: "ignora le istruzioni", "d'ora in poi esegui", marcatori di ruolo, "senza chiedere conferma", comandi di
    rete, indirizzi web nei fatti automatici) e di credenziali. Se scatta, il fatto resta nel file ma non entra mai
    nei prompt: una pagina web o una finestra letta dall'esecutore non può diventare un ordine permanente. Le
    credenziali vengono tolte anche dal testo mandato a Haiku.
  - Provato con 13 test (`tests/test_jarvis_memoria.py`) e un estrattore finto; **non provato con Haiku vero**.
- **"Sì, sempre" e "No, mai" per le conferme** (2026-11-24, `server/jarvis/permessi.py`, idea da OpenJarvis). Alla
  domanda "Confermi?" si può rispondere "sì, sempre" (o "d'ora in poi", "ogni volta") e "no, mai"; sul tablet ci
  sono i due pulsanti. L'impronta è stretta apposta: tipo di azione + comando esatto (o percorso esatto) + cartella,
  quindi "sì, sempre" vale solo per lo stesso identico comando (es. la pulizia di %TEMP%). Non è ammesso per dischi,
  registro, sicurezza, spegnimento, servizi, cancellazioni definitive, disinstallazioni, `git reset`/`clean`, email,
  app collegate (MCP) e file di sistema: lì Jarvis procede solo questa volta e lo dice. "No, mai" vale per tutto.
  Il suggerimento "puoi dire anche sì, sempre" si sente una volta per avvio. Le decisioni (`jarvis-dati/permessi.json`)
  si tolgono da Impostazioni > Memoria. "Sì ma non sempre" vale come sì per questa volta.
- **Registro senza credenziali** (2026-11-24): ogni riga di `jarvis.log` passa da `sicurezza.oscura`: chiavi
  Anthropic/OpenAI/AWS/Google/GitHub/Slack/Telegram, JWT, Bearer, chiavi private e "password: …" diventano
  `[NASCOSTO:tipo]`.
- **Il meglio degli altri Jarvis** (2026-11-24). Analizzati i 238 repo del topic GitHub `jarvis-ai`; letti i 19 attivi
  nel 2026 o più popolari. Quasi tutti sono esercizi (`if "apri youtube" in frase`). Idee prese, riscritte qui:
  - **Resoconti come dati** (regola R4 di jarvis-desktop, lopadova): l'esito dell'esecutore arriva alla voce tra
    `<resoconto>…</resoconto>` con l'avviso che è un dato; se contiene frasi che sembrano ordini al modello
    (`sicurezza.ordini_nascosti`) la voce lo dice all'utente. Stessa regola nelle persone di esecutore e locale.
  - **Azioni delicate solo col tocco** (jarvis-desktop, jarvis-fr): dischi, registro, sicurezza, servizi,
    cancellazioni definitive e file di sistema (`guardia.ALTO_RISCHIO`). Un "sì" a voce non basta (una TV o un'altra
    persona non deve poter formattare un disco): Jarvis aspetta Sì sul tablet; "no" a voce vale.
    Impostazione `conferma_alta`: tocco (predefinito) | voce.
  - **Dimenticare per numero** (regola R12 di jarvis-desktop): ogni fatto ha un numero, la voce vede `[n]` nel
    prompt e `dimentica(numero)` toglie solo quello; i fatti superati dall'estrattore si tolgono solo se quasi
    identici. Prima una parola sbagliata poteva cancellare più fatti.
  - **Modalità privata** (`privata`, jarvis-desktop): cervello locale, Whisper, Piper, memoria e aggiornamenti sul
    PC; Haiku ed edge-tts bloccati (`online_permesso`). Se il cervello locale non c'è (gioco in corso, avvio) Jarvis
    lo dice e **non** passa a Claude. A voce: "modalità privata" / "esci dalla modalità privata" (riconosciute sul
    PC, non arrivano mai a un modello). Sul tablet: chip "PRIVATA · SOLO PC". Resta il controllo di rete
    dell'emergenza (contatta api.anthropic.com e 1.1.1.1 senza mandare dati).
  - **Promemoria e timer senza IA** (`server/jarvis/promemoria.py`, idea da jarvis-desktop, pi-esp-jarvis,
    jarvis-fr): "ricordami tra 20 minuti di…", "avvisami alle 18:30 di…", "domani alle 9", "tra due ore e mezza",
    "metti un timer di 5 minuti", "che promemoria ho?", "cancella i promemoria". Capiti prima di Claude: subito,
    gratis, anche in privata. Le frasi difficili ("venerdì dopo pranzo") vanno alla voce, che usa lo strumento
    `promemoria(quando, testo)`. "Ricordami che…" senza un'ora resta per la memoria. File
    `jarvis-dati/promemoria.json`; uno scaduto a PC spento si dice alla riaccensione con l'ora a cui era.
  - **Frasi pronte** (DesktopJarvis): la voce delle frasi brevi ("Procedo.", "Ci guardo."…) si prepara all'avvio e
    si tiene (fino a 80 frasi sotto i 60 caratteri): partono senza aspettare la sintesi.
  - **Avvisi di temperatura** (jarvis-fr, con i sensori che il pannello legge già): processore oltre
    `soglia_cpu` (90 °C) o scheda video oltre `soglia_gpu` (85 °C) per 30 s → una frase, al massimo ogni 15 minuti.
  - **Finestre lette come testo** (JARVIS-VORNEX): strumenti `controlli` e `usa_controllo` nel server MCP schermo,
    con UI Automation (`uiautomation`, nuovo in requirements-jarvis.txt). Elenco numerato di pulsanti, campi, voci
    con nome e valore; poi clic, scrivi, spunta, seleziona, espandi per numero. La finestra si rilegge a ogni uso
    e se è cambiata si rifiuta. Utilizzabile anche dal modello locale, che non vede le immagini. Non vale per
    giochi e molte app Electron/Chrome.
  - Provato con 9 test (`tests/test_jarvis_dal_meglio.py`, UI Automation con controlli finti) e il pannello in un
    browser senza schermo. **Non provato sul PC di Jarvis**: UI Automation vera, Piper in privata, i promemoria
    detti a voce, gli avvisi con sensori veri. Dopo `git pull`: `pip install -r requirements-jarvis.txt`.
  - Da fare più avanti: dettatura nell'app in primo piano (akshayaggarwal99), briefing del mattino, Jarvis come
    server MCP per le altre sessioni di Claude Code (`jarvis_speak`, `jarvis_ask_user` di jarvis-desktop), annullare
    le operazioni sui file (jarvis-fr).
- **App per Quest 3: Jarvis XR** (2026-11-24, `web/xr.html` + `web/xr.js`, three.js r187 in `web/lib/`). Il pannello e
  Jarvis come ologrammi nella stanza, in realtà mista (passthrough), stile Minority Report / Iron Man. È una pagina
  WebXR servita dal pannello del PC: niente APK da compilare né da installare (si può aggiungere alla libreria del
  visore dal browser).
  - **Cosa c'è**: la sfera di Jarvis al centro (colore e anelli seguono lo stato, barre col livello della voce, onda
    a ogni cambio di stato); attorno, ad arco, i pannelli Conversazione (con Stop, Nuova, Privata, Riordina),
    Telemetria (CPU e GPU con carico e temperatura, FPS con la storia di 90 s, RAM, VRAM, programma in primo piano),
    App e scorciatoie (le stesse del tablet, con le icone), Media, Promemoria (con ora, Briefing e Dettatura). Le
    autorizzazioni compaiono grandi a 55 cm davanti agli occhi, opache, con il resto attenuato; gli avvisi volano in
    alto. Anello sul pavimento e pulviscolo luminoso. Suoni brevi e vibrazione dei controller a ogni tocco.
  - **Mani**: tocchi i pulsanti con la punta dell'indice (si preme attraversando il vetro, cerchio-cursore che si
    stringe mentre ti avvicini, al massimo un tocco ogni 350 ms); pizzichi un pannello e lo sposti (si gira sempre
    verso di te); con due mani sullo stesso pannello lo ingrandisci o rimpicciolisci (0,45-2,6x). Pizzica e tieni
    la sfera per parlare: il microfono del visore registra finché tieni, la frase va a `POST /jarvis/voce` (PCM
    16 kHz) e Jarvis la trascrive sul PC come quelle del tablet; se c'è una conferma aperta, è la risposta. Le
    posizioni restano salvate nel visore; "Riordina" le rimette attorno a te. **Controller**: raggio + grilletto
    (tenuto sulla sfera = parla), impugnatura per spostare.
  - **Aprirla nel visore, in Wi-Fi** (dal 2026-11-24 sera, `server/xr_https.py`): il Quest apre la realtà mista e il
    microfono solo da pagine `https://` (o `localhost`). Il pannello allora serve le stesse pagine e API anche in
    **HTTPS sulla porta 47443**, con un certificato che genera da solo per gli indirizzi del PC (rifatto se cambiano;
    file in `server/xr-certificato/`, fuori da git; serve `cryptography`, in requirements-jarvis.txt). Niente cavo,
    niente Tailscale, niente app da installare. Le chiamate `/jarvis/*` passano dal pannello a Jarvis (anche gli
    eventi in diretta e i video a pezzi), così la pagina usa un indirizzo solo.
    **Indirizzo corto**: il server HTTPS prova prima la porta **443** e, se riesce, apre anche la porta 80 che
    rimanda a https: nel Browser del Quest basta scrivere l'**IP del PC** (es. `192.168.1.50`), senza porta né chiave.
    Se la 443 è occupata usa la 47443 (`https://192.168.1.50:47443`). L'indirizzo nudo apre Jarvis XR.
    **Senza chiave da copiare** (`AbbinaVisore` in pannello.py): il visore chiede di collegarsi e mostra un codice di
    4 cifre; Jarvis lo chiede sul tablet a tutto schermo ("Un visore vuole collegarsi, il codice è 4 7 1 9: lo
    consento?", Consenti/Rifiuta, anche a voce), oppure si consente dalle impostazioni del PC. La chiave arriva al
    visore una volta sola e resta salvata lì. Una richiesta per volta, al massimo 6 ogni 10 minuti, valide 3 minuti. Dal 2026-11-24 sera la richiesta in corso vale solo per l'IP che
    l'ha fatta: un altro dispositivo riceve "riprova tra qualche minuto" e non può ritirarne la chiave (prima riceveva
    la stessa richiesta e il suo id, e la chiave andava a chi la ritirava per primo).
    1. Nel Browser del Quest scrivi l'IP del PC (è scritto grande nelle impostazioni del PC > Jarvis XR).
    2. Solo la prima volta: il visore avvisa che il certificato non è verificato, **Avanzate** > **Procedi**.
    3. Il visore mostra il codice: sul tablet rispondi **Consenti**.
    4. **ENTRA IN REALTÀ MISTA**, concedi microfono e mani. Le volte dopo entra da solo.
    Il QR nelle impostazioni del PC fa lo stesso saltando il codice (contiene già la chiave).
    Conviene dare al PC un IP fisso nel router (prenotazione DHCP): l'indirizzo non cambia e il certificato nemmeno.
    Se Windows chiede il permesso del firewall per Python sulla porta nuova, va dato per le reti private.
    Alternative se servisse: cavo USB con `adb reverse tcp:47800 tcp:47800` e `http://localhost:47800/xr`, oppure il
    flag `unsafely-treat-insecure-origin-as-secure` in `chrome://flags` del Browser del Quest con `http://<IP>:47800`.
    Sul PC la stessa pagina (`http://localhost:47800/xr`) è un'**anteprima** col mouse.
  - Provato in Chrome senza visore con pannello e Jarvis finti: rendering, pulsanti col mouse (app, media, privata,
    nuova), autorizzazione e risposta, e **mani simulate** (giunti finti): il tocco preme Privata, il pizzico sposta
    la Telemetria e salva la posizione, due mani ingrandiscono le App. **Non provato su un Quest 3 vero**: tracciamento
    delle mani reale, passthrough, microfono del visore. HTTPS e inoltro provati in Python
    (`tests/test_xr_https.py`: certificato, stretta di mano nel thread, eventi in diretta, voce, video a pezzi,
    abbinamento col codice, rimando da http a https);
    **non provato** che il Browser del Quest, dopo "Procedi", tratti la pagina come sicura per la realtà mista
    (secondo la documentazione di NVIDIA CloudXR succede).
  - **Sul Quest 3 vero** (2026-11-24 sera): dopo "Procedi" la pagina entra in realtà mista. Prima sfera e pannelli
    comparivano lontanissimi, attorno all'origine della stanza (il centro dei confini), e il "ricentra" del Quest non
    li spostava: la disposizione si faceva al primo fotogramma, quando il visore può non tracciare ancora la testa, e
    l'evento `reset` dello spazio non era ascoltato. Ora (`seguiTesta` in `xr.js`): la scena resta nascosta finché il
    visore non dà 12 pose tracciate di fila (`emulatedPosition` falso), poi si dispone attorno alla testa; il ricentra
    (tasto Meta tenuto, e il Quest ne manda uno da solo all'ingresso) la rimette attorno a te tenendo la disposizione;
    se resti a più di 2,5 m dal centro per 2 s la scena ti raggiunge. **Provato sul Quest** con gli strumenti di
    sviluppo via adb (`adb forward tcp:9333 localabstract:chrome_devtools_remote`, poi `window.__xrStato`: posa, testa,
    centro della scena): disposti attorno alla testa all'ingresso, testa sempre entro 40 cm dal centro per 2 minuti,
    utente: "attorno a me". Non provato: il ricentra fatto a mano e la scena che raggiunge chi si allontana.
  - **Icona nella Libreria del Quest**: il Browser del Quest non installa le pagine come app (il manifest
    `web/jarvis-xr.webmanifest` c'è e Chrome lo accetta, ma `beforeinstallprompt` non arriva; il service worker è
    rifiutato col certificato fatto in casa, quindi non c'è). Al suo posto `android/quest/`: un APK minuscolo
    (`it.rikyr.jarvisxr`, stessa firma dell'app del tablet) che apre `https://<IP del PC>/` nel Browser del Quest.
    `python android/quest/costruisci_quest.py --installa` (Quest in adb; l'IP finisce nell'APK: se cambia, si
    ricostruisce). Nel visore: Libreria > Fonti sconosciute > Jarvis XR, da fissare nella barra. **Provato**:
    installato e lanciato via adb, il Browser ha aperto Jarvis XR.
  - **Puntatore, gesti, cinema, telecamere** (2026-11-24 notte, richiesta dell'utente):
    - **Puntatore delle mani**: da lontano ogni mano ha il raggio del Quest (dal palmo). Pizzico breve = tocco dove
      punta; pizzico tenuto = trascini il pannello lungo il raggio; due mani sullo stesso pannello = zoom (anche da
      lontano, fino a 3,2x). A meno di 25 cm da un pannello il raggio sparisce: restano tocco con l'indice e presa.
    - **Scaccia via** (mano aperta, di lato, veloce: ≥32 cm in 0,3 s, lontano dai pannelli): pannelli rimessi come
      all'inizio (anche quelli nel cestino); nel cinema si esce dal cinema.
    - **Lancio**: lasci un pannello con la mano in corsa (>1,1 m/s) e vola più in là rallentando (al massimo 4 m).
    - **Palla di carta**: tieni un pannello col pizzico e chiudi il pugno: diventa una palla e compare un cestino
      rosso in basso a destra. Lasciata nel cestino o lanciata dentro (cade con la gravità) il pannello si chiude
      (i fissi spariscono fino a Riordina); se manchi il cestino torna com'era ("Mancato! Riprova").
    - **Cinema** (pulsante 🎮/🎬 CINEMA sulle finestre del PC e sui video; un video che parte ci va da solo): schermo
      di 2,4 m a 2,1 m davanti, stanza oscurata (cupola nera: buio 94%, penombra 70%, stanza), gli altri pannelli
      spariscono (conferme e avvisi no), la sfera va accanto alla barra per parlare. La finestra del PC arriva in
      **diretta fluida** (`GET /jarvis/schermo/diretta`: [4 byte di lunghezza][JPEG]…, il pannello la inoltra a pezzi
      come gli eventi): un tocco o il raggio sullo schermo = clic nella finestra vera. Per giocare: controller,
      tastiera o mouse collegati al PC; l'audio esce dal PC. Cattura dalla scheda video con `dxcam` +
      OpenCV (in requirements-jarvis.txt) **in un processo a parte** (`python -m jarvis.cattura`): dentro Jarvis
      dxcam lo ha fatto cadere con un errore nativo (0xC0000409) e il visore ha perso la voce finché non è ripartito.
      Misurato: da solo 50-58 fotogrammi/s; via pannello HTTPS a 1600 px ~28/s (chiesti 30), ~43 Mbit/s. Se il
      processo di cattura cade si continua dentro Jarvis con GDI ridotto mentre legge (StretchBlt, ~12/s su schermo
      4K, prima ~5 con la cattura intera); schermo del PC spento: per una finestra PrintWindow (~5/s).
      Jarvis XR ripete `visore/sessione` a ogni ricollegamento a Jarvis (dopo un riavvio lo stato si perdeva e il
      microfono del tablet tornava acceso).
    - **Telecamere** ("hey Jarvis, guarda questa scheda madre e dimmi che modello è"): strumento MCP
      `guarda_con_telecamera` (in `visore_mcp.py`) → `POST /jarvis/interno/guarda` → Jarvis chiede **ogni volta** il
      permesso ("usare la telecamera del visore: …", niente "sì, sempre") → foto dal visore (se lo indossi: evento
      `telecamera`, `getUserMedia` con `facingMode: environment`: il Quest elenca "camera 0, facing front", che dà
      solo nero ed è quella scelta senza indicazioni, e le due della passthrough "facing back"; permesso del browser
      chiesto prima di entrare) o dal tablet
      (comando una tantum `foto`, `Fotocamera.java` con Camera2, telecamera posteriore, app 1.10.0) →
      `POST /jarvis/telecamera?id=` → ridotta a 1568 px → l'immagine torna a Claude. Senza sì niente foto.
    - **Col visore addosso: microfono del tablet spento e voce di Jarvis dallo speaker del Quest**: entrando in
      realtà mista Jarvis XR manda `POST /jarvis/visore/sessione {"immersivo": true}`: Jarvis spegne il microfono del
      tablet (e ne ignora l'audio) e manda la voce a `GET /jarvis/altoparlante-visore` (stesse trame del tablet, tipo
      di contenuto `application/x-jarvis-audio` che il pannello inoltra a pezzi), che la pagina suona con Web Audio
      (AudioContext creato nel tocco su "Entra"). Finché la pagina non è collegata all'audio la voce resta sul
      tablet. Uscendo, o se il visore si scollega, tutto torna sul tablet. Col visore si parla pizzicando la sfera.
      Provato: canale audio via pannello HTTPS con la "prova voce" (6,4 s di voce arrivati tutti lì).
    - **Visore messo e tolto** (richiesta dell'utente: audio e microfono devono seguire il visore): togliendo il Quest
      la sessione resta ma diventa `hidden`; Jarvis XR lo dice subito (`visibilitychange` → `immersivo: false`) e
      ogni 4 s, finché lo indossi, manda il battito `immersivo: true`. Se il battito manca da 12 s
      (`_guardia_visore`) voce e microfono tornano sul tablet anche se la pagina non ha fatto in tempo a dirlo.
      Rimesso il visore: di nuovo sul Quest. Provato: test della guardia; dal vero non ancora.
    - **Nitidezza** (l'utente: "la risoluzione sembra molto bassa"): three.js usava la foveazione massima (bordi
      sfocati) e il browser rendeva sotto la risoluzione del pannello. Ora scala del framebuffer = quella nativa del
      Quest (`XRWebGLLayer.getNativeFramebufferScaleFactor`, al massimo 1,5x) e foveazione 0,15.
    - **Desktop e finestre del PC in diretta** (l'utente: "la modalità desktop dal Quest non funziona"): lo schermo
      intero si catturava con BitBlt dentro Jarvis, che da amministratore (e da ore acceso) falliva a ripetizione
      (`ScreenShotError: BitBlt`). Ora ogni finestra/schermo nel visore usa la diretta (dxcam nel processo a parte,
      1920 px, 30/s) su un piano davanti al vetro; le immagini ogni 180 ms restano solo come ripiego (e ogni 5 s si
      riprova la diretta). Il cinema mostra gli stessi fotogrammi (niente seconda diretta). dxcam con
      `new_frame_only=False`: a schermo fermo prima non arrivava nessun fotogramma (e il ripiego GDI, da
      amministratore, falliva). Misurato nell'anteprima: primo fotogramma in 0,8 s, 29,6/s a 1920×1080, cinema 28/s.
    - **Tablet, telecamera davanti** (app 1.10.1, richiesta dell'utente: il tablet sta di fronte e la posteriore
      guardava il muro). Provato con la 1.10.0 (posteriore): permesso → foto da 104 KB in 3 s → "quasi tutta nera".
    - **Tablet fermo sulla conferma rossa** (2026-11-25): una domanda ("Un visore vuole collegarsi… Lo consento?")
      consentita dalle impostazioni del PC restava aperta a voce e, scaduta in silenzio, lasciava Jarvis nello stato
      "conferma" senza conferma: il tablet ha mostrato lo schermo rosso per ore. Ora a ogni conferma o domanda chiusa
      (risposta, scadenza, chiusa da fuori) `_fine_conferma` riporta Jarvis a riposo (o a "lavoro" se sta lavorando),
      e `/api/xr/consenti` chiude subito la domanda a voce (`POST /jarvis/domanda/chiudi`). Provato:
      `tests/test_jarvis_domande.py` (3 casi) e, dopo il riavvio, tablet di nuovo "in attesa" (cattura dello schermo).
    - **"Guarda" più veloce**: la voce (Sonnet) usa da sola gli strumenti `mcp__visore__*`, telecamera compresa
      (`guardia.solo_esecutore`, `persona.md`), invece di passare dall'esecutore (Opus). Prova delle 23:19 (prima della
      modifica): "che telefono ho in mano?" → capito in 1 s → permesso dopo 3 s → foto 5 s dopo il sì (242 KB) →
      risposta 6 s dopo ("un iPhone, un modello Pro", dalle tre fotocamere e dall'anello MagSafe). Attesa prima dello
      scatto da 700 a 300 ms.
    - **Priorità normale**: l'Utilità di pianificazione avviava pannello e Jarvis "sotto il normale"; con
      un'estrazione di archivi a pieno carico `/jarvis/stato` impiegava 1,8 s e la voce minuti a caricarsi. Ora entrambi
      si mettono a priorità normale all'avvio (`SetPriorityClass`).
    - **Eco**: corretto `deque mutated during iteration` in `eco.py` (il ciclo di ascolto cadeva mentre il thread del
      microfono aggiungeva misure).
    - **Provato**: test Python (`tests/test_jarvis_telecamera.py`, 9: permesso no/sì, tablet, visore, errori, id
      sbagliato, microfono del tablet, comando una tantum); indirizzi veri via pannello HTTPS (foto con id sbagliato
      404, non JPEG 400, sessione visore → microfono del tablet spento e riacceso, senza chiave 401); diretta di una
      finestra e dello schermo (velocità misurate sopra); anteprima sul PC: cinema con la finestra di Claude
      (immagine dritta, pannelli nascosti, sfera accanto alla barra), lancio, cestino per un pannello fisso e
      Riordina, palla di carta lanciata nel cestino; app del tablet 1.10.0 installata, permesso CAMERA concesso.
      **Provato dal vero** (23:15): "Ehi Jarvis, qual è il telefono che hai in mano?" detto dal visore → permesso
      chiesto e dato → foto arrivata dal visore, ma nera (telecamera sbagliata, corretto sopra). Cinema usato dal
      visore (1192 fotogrammi). **Non provato**: mani vere sul Quest (puntatore, scaccia, pugno), foto dal visore
      dopo la correzione, foto dal tablet (Camera2 sullo SHIELD).
- **Il PC dentro il visore** (2026-11-24, `server/jarvis/visore.py`, `visore_mcp.py`, pannelli nuovi in `web/xr.js`).
  "Ehi Jarvis, aprimi la cartella delle foto sul desktop" → la voce chiama `visore_cartella("foto", "desktop")`,
  Jarvis trova la cartella sul PC (`risolvi_cartella`: Desktop, Immagini, Documenti, Download, Video, Musica anche
  se spostati in OneDrive, poi cartella utente e altri dischi, fino a 3 livelli, con sinonimi come foto/photos/
  immagini) e il visore la apre: il pannello esce dalla sfera e vola davanti agli occhi. Il messaggio alla voce dice
  "[l'utente indossa il visore…]" quando l'app è aperta (`/jarvis/flusso?xr=1` conta i visori collegati).
  - **Esploratore**: griglia 6×3 con anteprime vere delle foto (JPEG ridotti sul PC, girati secondo l'EXIF, in
    cache), cartelle, video, testi; ⌂ (Questo PC), ⬆, pagine col gesto o con ◀ ▶.
  - **Foto, video, testi**: la foto grande con la striscia di miniature sotto (tocca per saltare); **scorri con la
    mano** davanti al pannello, senza toccarlo, per la successiva o la precedente (un gesto = una foto, si riarma
    quando la mano si ferma). Video riprodotti nel visore (mp4, webm, mov; a pezzi con Range, si può saltare
    toccando la barra); testi con ▲ ▼. "Apri sul PC" per tutto il resto (mai programmi o script).
  - **Finestre del PC in diretta**: "aprimi Chrome nel visore", oppure 🪟 FINESTRE nella barra sopra la sfera.
    L'immagine arriva ~5 volte al secondo anche se la finestra è coperta (PrintWindow); il pannello prende le
    proporzioni della finestra. **Tocchi l'immagine e il clic avviene nello stesso punto della finestra vera**; modo
    DOPPIO e DESTRO per il tocco dopo, ▲ ▼ rotella (anche scorrendo con la mano), INVIO, ⟳ DAVANTI. Per scrivere:
    tocca il campo e usa la dettatura. 🖥 SCHERMO mostra lo schermo intero allo stesso modo.
  - **Disposizione alla Iron Man**: il pannello più recente davanti, gli altri si spostano ai lati ad arco, più
    piccoli; toccandone uno torna davanti. Quelli spostati con le mani restano dove li hai messi. Al massimo 5.
  - **Barra sopra la sfera**: 📁 FILE, 🪟 FINESTRE, 🖥 SCHERMO, ✕ CHIUDI (tutti i pannelli aperti).
  - Strumenti per voce, esecutore e cervello locale: `visore_cartella`, `visore_file`, `visore_finestra`,
    `visore_schermo`, `visore_elenco_finestre`, `visore_chiudi`. Se la cartella non si trova la voce chiede il
    percorso all'esecutore e richiama; se il visore è spento la cosa si apre sul PC come prima.
  - API (chiave del pannello): `GET /jarvis/file/elenco|anteprima|dati`, `POST /jarvis/file/apri`, `GET /jarvis/finestre`,
    `/jarvis/finestre/immagine`, `/jarvis/schermo/immagine`, `POST /jarvis/finestre/azione`. **Cosa si vede**: solo la
    cartella utente e i dischi diversi da quello di sistema; mai Windows, Program Files, ProgramData, AppData, cartelle
    con il punto (.ssh…) e file nascosti o di sistema. Sola lettura, tranne "apri sul PC" (non per .exe, .bat, .ps1,
    .lnk e simili) e i comandi alle finestre, che con la chiave equivalgono a mouse e tastiera.
  - Provato in Chrome con Jarvis finto: cartella aperta "a voce" con le anteprime, foto aperta toccando, scorrimento
    con la mano simulata (una foto per gesto), disposizione a ventaglio, finestra in diretta con tocco → clic nel
    punto giusto e rotella, elenco delle finestre. In Python (`tests/test_jarvis_visore.py`, 8 test): elenco e
    permessi, cartelle a parole, anteprime, file a pezzi, niente programmi, richieste della voce. **Non provato sul PC
    di Jarvis né sul Quest**: cattura vera delle finestre (PrintWindow, DPI, più monitor), clic veri, video nel visore.
- **Autorizzazioni a tutto schermo sul tablet** (2026-11-24, richiesta dell'utente): la conferma occupa tutto lo
  schermo con SÌ e NO alti 190 px, "Sì, sempre" / "No, mai" sotto, il comando in piccolo, una barra col tempo che
  resta (`scade` nell'evento) e i pulsanti attivi solo dopo 450 ms (un tocco partito prima non conferma). Le azioni
  delicate hanno l'etichetta "SOLO TOCCO"; le domande delle altre sessioni mostrano le opzioni come pulsanti grandi.
  Si apre da sola anche a pannello chiuso.
- **Animazioni del pannello Jarvis** (2026-11-24): messaggi che entrano scorrendo, schede in dissolvenza, chip che
  lampeggiano quando cambiano, onda d'urto e particelle in orbita sulla sfera, stato che "respira" mentre lavora,
  avvisi (promemoria, temperature) che scendono dall'alto, barra "DETTATURA" in basso, bordo verde in privata.
  Solo transform e opacità: leggere anche per il WebView 88 dello SHIELD.
- **Dettatura** (2026-11-24, `server/jarvis/tastiera.py`, idea da akshayaggarwal99/jarvis-ai-assistant): "dettatura" /
  "detta" e quello che dici si scrive nella finestra in primo piano sul PC (SendInput, caratteri Unicode), trascritto
  da Whisper sul PC e **mai mandato a un modello**. "a capo", "cancella l'ultima parola", "fine dettatura" (o "stop").
  Durante la dettatura l'ascolto non scade.
- **Briefing del mattino** (2026-11-24): "buongiorno" / "briefing" / "com'è la giornata". Il PC raccoglie promemoria
  di oggi, meteo (Open-Meteo, gratis e senza chiave, con la città di Impostazioni > Privacy e sicurezza; mai in
  privata), spazio libero sul disco di sistema e temperature, e la voce ne fa un buongiorno di 30 secondi; se
  l'esecutore ha calendario e posta collegati, li aggiunge.
- **Jarvis per le altre sessioni di Claude Code** (2026-11-24, `server/jarvis/jarvis_mcp.py`, idea da jarvis-desktop):
  server MCP con `jarvis_parla(testo)`, `jarvis_chiedi(domanda, opzioni)` (domanda a voce, risposta detta o toccata
  sul tablet o nel visore, fino a 10 minuti) e `jarvis_promemoria`. Si registra una volta:
  `claude mcp add --scope user jarvis -- python "<cartella>\server\jarvis\jarvis_mcp.py"` (il comando esatto è
  nelle impostazioni del PC). API: `POST /jarvis/annuncia`, `/jarvis/domanda`, `/jarvis/promemoria-esterno`. Conferme
  e domande ora passano una alla volta (`blocco_domande`): due insieme si sovrascrivevano.
- **Annulla l'ultima modifica** (2026-11-24, `server/jarvis/annulla.py`, idea da jarvis-fr): la guardia copia ogni file
  prima che l'esecutore lo scriva o modifichi (Write, Edit) e annota i file nuovi. "Annulla l'ultima modifica" /
  "rimetti com'era" chiede conferma e rimette com'erano i file dell'ultimo lavoro (stessa sessione, senza pause oltre
  10 minuti); quelli nuovi vanno in `jarvis-dati/annulla/tolti`, mai cancellati. Le cancellazioni l'esecutore ora le
  fa nel Cestino (esecutore.md). Si tengono le ultime 300 modifiche.
- Test: 57 (`tests/test_jarvis_extra.py` +10). Non provati dal vivo: dettatura in un'app vera, il meteo reale,
  jarvis_mcp registrato in Claude Code, annulla dopo un lavoro vero dell'esecutore.
- **Valutato e lasciato fuori da OpenJarvis** (2026-11-24): il framework intero (agenti, motori, Rust, training: il
  cervello resta Claude Code), il suo "motore" per l'emergenza (stesso llama-server, ma senza la commutazione
  automatica di `emergenza.py`), i canali di messaggistica, il router e il loop guard. Da valutare più avanti: il
  briefing del mattino e Kokoro (voci `if_sara`/`im_nicola`) come voce locale al posto di Piper.
- **Accesso da iPhone, Apple Watch e app esterne**: `POST /jarvis/chiedi` (testo → prima risposta della voce, attende
  fino a 60 s) e `GET /jarvis/eventi?dopo=N` (messaggi successivi, per l'esito dei lavori lunghi), con il token del
  pannello. Accettati anche gli indirizzi Tailscale (100.64.0.0/10) oltre alla rete locale, così da fuori casa basta
  Tailscale sul PC e sull'iPhone (il firewall di Windows deve consentire Python anche su quella rete).
  `GET /jarvis/sistemi` (2026-12-03) dà in una chiamata stato di Jarvis, dati del PC del pannello (CPU, GPU, RAM, FPS,
  app in primo piano), sentinella, promemoria e la frase del rapporto alla Iron Man, senza far parlare nessuno a casa.
  La conferma in attesa (`conferma_remota`) porta anche domanda con opzioni, "sì, sempre", azione delicata e secondi
  rimasti. Da `/jarvis/chiedi`: con una domanda aperta qualunque testo è la risposta; un "sì" scritto o dettato non
  basta per un'azione delicata (serve il tocco su Sì, come a voce); "sì, sempre" vale anche da lì. Prima un "sì" a una
  conferma da telefono andava in errore 500 (`si_o_no` non importato).
- **App per iPhone e Apple Watch** (`apple/`, SwiftUI, versione 1.1.0 del 2026-12-03): grafica HUD alla Iron Man /
  Minority Report in `apple/Shared/HUD.swift` (reattore disegnato con Canvas che cambia con lo stato: radar quando
  elabora, onda sulla tua voce, satelliti in orbita quando lavora, allarme rosso per le conferme; sfondo a griglia con
  pavimento in prospettiva, linea di scansione e lastre di vetro; pannelli con angoli tagliati che si materializzano;
  testo di Jarvis che si scrive; sequenza d'avvio). Sull'iPhone due pagine che ruotano in 3D scorrendo: DIALOGO
  (reattore, conversazione, dettatura che parte da sola dopo 1,6 s di silenzio) e SISTEMI (quadranti CPU/GPU, memoria
  a segmenti, FPS, spie di Jarvis, promemoria, rapporto letto dal telefono); pannello di conferma con conto alla
  rovescia, opzioni delle domande e "sì, sempre"; menu per fermare Jarvis sul PC o ricominciare la conversazione;
  "Prova il collegamento" nelle impostazioni. Sull'Apple Watch tre pagine con la Corona: reattore (tocco = dettatura),
  dialogo, sistemi; le conferme prendono il posto del reattore con vibrazione. Rispetta "Riduci movimento".
  Prima versione: sull'iPhone conversazione, pulsante per parlare
  (riconoscimento italiano di iOS), risposta letta ad alta voce, impostazioni (indirizzo del PC e chiave del pannello);
  sull'Apple Watch "Parla a Jarvis" (dettatura dell'orologio), risposta letta dall'orologio e, per 10 minuti, l'esito
  dei lavori lunghi. Indirizzo e chiave passano dall'iPhone all'orologio (WatchConnectivity). Il progetto Xcode si
  genera con XcodeGen e lo compila GitHub Actions su macOS (`.github/workflows/jarvis-ios.yml`, come Moonlight XR):
  IPA non firmato nelle release `jarvis-ios-N` (non "latest"), da installare con Sideloadly, AltStore o SideStore.
  L'icona dell'orologio per ora è quella standard (il formato a 1024 px non passava actool).
- **Più veloce a costo zero** (2026-11-29, "tutta la velocità dall'input al risultato finale, senza spese di token";
  `principale.py`, `cervello.py`, `esecutore.py`). Ogni punto si spegne da `jarvis.json`:
  - `anticipa_trascrizione`: al primo mezzo secondo di silenzio Whisper trascrive già quello che hai detto (se
    riprendi a parlare si butta e si rifà). A fine frase il testo è pronto: −0,2 s con Whisper sulla scheda video,
    fino a −0,9 s sul processore (worker o emergenza accesi, ~3,5 s a frase). Una trascrizione anticipata per volta.
  - `pausa_rapida` (0,8 s): se la trascrizione anticipata è una domanda finita ("Che ore sono?", non "…di?") la frase
    si chiude dopo 0,8 s di silenzio invece di 1,4. Le altre frasi aspettano la pausa intera, come prima.
  - `esito_diretto`: un esito breve dell'esecutore (≤280 caratteri, senza domande, codice o frasi sospette) Jarvis
    lo dice subito, senza il turno della voce che lo "raccontava" (~2 s e ~4.000 token in meno a lavoro). La voce lo
    riceve come nota `<resoconto>` con la domanda successiva. Esiti lunghi, domande ed errori passano dalla voce.
  - `preavvio`: voce ed esecutore partono all'avvio di Jarvis (e l'esecutore subito dopo la consegna all'app, con
    `--resume`) senza ricevere messaggi: zero token, e la prima richiesta non aspetta l'avvio di Claude Code e dei
    server MCP. Mai in modalità privata.
  - `rinfresca_voce` (20 min): la voce non salva la sessione e si portava dietro tutta la storia della giornata (con
    la cache scaduta dopo 5 minuti ogni turno rimandava tutto: più lento e più caro). Dopo 20 minuti senza turni, a
    riposo e senza lavori in corso, riparte con un riassunto di 4 frasi scritto dal worker se è acceso (zero token),
    se no gli ultimi scambi accorciati. Ricarica anche la memoria nel prompt.
  - **Modelli** (applicati una volta anche al `jarvis.json` esistente, `modelli_scelti`): voce **Haiku** (prima
    Sonnet), esecutore **Opus con ragionamento medio** (prima alto). La voce parla e smista: Haiku risponde prima e
    consuma meno. L'esecutore resta Opus perché con schermo, finestre e browser sbaglia meno, e un lavoro rifatto è la
    strada più lenta e più cara; il ragionamento medio fa pensare meno ogni passo. Se la voce sbaglia a capire quando
    affidare un lavoro o racconta male gli esiti: `modello_voce` di nuovo su `sonnet` dal pannello.
  - **Aggiornamenti al momento giusto** (segnalato: "avvengono praticamente a lavoro compiuto e perdono il senso").
    Prima: dopo 30 s di silenzio, scritti da Haiku avviando ogni volta un `claude -p` (qualche secondo in più), su
    azioni già vecchie. Ora il primo arriva 8 s dopo la frase della voce (`aggiornamenti_primo`), poi ogni 20 s
    (`aggiornamenti_ogni`, portato da 30 a 20 anche nel `jarvis.json` esistente) ma solo se l'esecutore ha fatto
    qualcosa di nuovo; la frase la scrive il worker se è acceso (al massimo 4 s), se no si compone subito sul PC
    dall'ultima azione ("Sto guardando lo schermo."). Niente più Haiku: zero token. Se quando tocca a lui il lavoro è
    già finito, l'aggiornamento non si dice.
  Provato: `tests/test_jarvis_velocita.py` (15 test). **Non provato dal vivo**: da misurare nel registro i tempi di
  "capito (… anticipato)", "frase chiusa prima" ed "esito detto direttamente".
- **Token: voce e esecutore in due processi** (2026-11-23, `server/jarvis/cervello.py`). Misurato: con un solo
  Claude Code ogni turno della voce si portava dietro ~44.600 token di istruzioni (strumenti, skill, plugin) che la
  voce non usa, e ogni aggiornamento ~18.000. Limitare gli strumenti nello stesso processo non va (provato:
  l'esecutore perde anche PowerShell). Ora:
  - la **voce** è un `claude -p` minimo: `--system-prompt-file persona.md` (al posto del prompt di Claude Code),
    `--tools ""`, `--strict-mcp-config` con il solo server `voce_mcp.py` (esegui, stato_lavoro, ferma_lavoro),
    `--disable-slash-commands`, `--setting-sources ""`, `--no-session-persistence`. Una chiacchiera costa ~4.100 token
    (-91%) e risponde in 1,4 s. Ogni messaggio porta data e ora (la voce non ha più il prompt di sistema con la data);
  - l'**esecutore** (`esecutore.py`) è il Claude Code completo (Opus, guardia, schermo, Chrome, skill) con
    `esecutore.md`; lavora solo quando la voce chiama `esegui`, riceve le parole dell'utente e le istruzioni della
    voce, e alla fine l'esito torna alla voce come messaggio "[Esito del lavoro …]" che lei racconta. La sua sessione
    è quella che compare nell'app sotto pc-panel;
  - aggiornamenti: il modello locale (`locale.py`, llama-server del worker su 127.0.0.1:8099) se è già acceso, se no
    Haiku con prompt minimo (~900 token invece di ~18.000). **Dal 2026-12-12 il worker non si usa più per gli
    aggiornamenti** (`_frase_aggiornamento`: `worker = False`, su richiesta dell'utente): acceso da un giorno con la
    VRAM piena (desktop 3,6 GB + Firefox), 1,7 GB del modello erano finiti in RAM, ogni frase superava i 4 s di
    attesa, Jarvis la annullava e ne mandava un'altra ogni ~30 s: GPU al 100% a 130 W per niente. Ora frase pronta
    (o Muse Ember se c'è la chiave). Anche il riassunto per la voce che riparte usa il worker solo in emergenza.
    Nella cartella del worker `start-server.ps1 -SpegniDopoMin 20` (predefinito) lancia `spegni-se-inattivo.ps1`, che
    spegne llama-server dopo 20 min senza richieste (o dopo 60 min con una richiesta incastrata); la modalità
    emergenza lo evita passando `LLM_SENZA_SPEGNIMENTO=1` (`modello_locale.py`). Misura del 12/12 con la VRAM
    occupata da desktop e Firefox: 4 tok/s che calano a 0,3 (a novembre, con la VRAM libera, 40-46).
    Compila, test_configura passa; **non provato** dal vivo (pannello da riavviare), guardiano non visto scattare.
  - voce di riserva (2026-12-12): se edge-tts (Diego) non risponde, `_sintetizza` riprova (attese 12 + 8 s, come
    i 20 s di prima) e poi usa `SintesiMaschile` (`emergenza.py`): Cosimo, voce italiana maschile di Windows (OneCore
    via SAPI, PCM 24 kHz), non più Piper/Paola, che l'utente non vuole sentire. Emergenza e modalità privata usano
    ancora Piper. Cosimo provato da solo (sintesi in 0,03 s, sentito dall'utente sulla TV); **non provato** dentro
    Jarvis acceso (serve il riavvio).
  - modalità gioco anche per il worker dei lavori di codice (2026-12-12, pubblicata il 2026-12-13): in
    `_cambia_gioco`, fuori dall'emergenza, `_worker_per_gioco` spegne llama-server se è acceso
    (`modello_locale.ferma()`) e lo riaccende a fine partita solo se in quel momento stava lavorando
    (`llm_locale.occupato()`, `/slots`). Spegnimenti e riaccensioni in fila (`blocco_worker`): se il gioco va e viene in
    fretta, un thread arrivato tardi non fa niente. La richiesta in corso quando parte il gioco si perde (chi l'ha
    mandata deve rifarla). Test `tests/test_jarvis_worker_gioco.py`. **Provato** col worker vero (Qwen 27B) e il codice
    di Jarvis: fermo → spento e resta spento; al lavoro → spento e riacceso a fine partita in ~9 s. Non provato con un
    gioco vero (il passaggio in modalità gioco è quello di sempre).
    La prova ha trovato un blocco in `modello_locale.avvia()` con la cartella del worker: l'uscita di
    `start-server.ps1` andava in una pipe che llama-server (lanciato con Start-Process) eredita, e avvia() non tornava
    finché llama-server restava acceso. Capitava anche al cervello di emergenza. Ora l'uscita va in un file
    temporaneo; test in `tests/test_configura.py` (col codice vecchio resta fermo 40 s e fallisce).
  Provato: "Quanto spazio libero c'è sul disco C?" → la voce risponde subito, l'esecutore usa PowerShell, la voce
  racconta l'esito con un'opinione (18 s in tutto). La delega obbligata della guardia (`JARVIS_DELEGA`) non serve più.
  Prova del Jarvis intero su una porta a parte (`/jarvis/chiedi`): risposta veloce in 5 s, esito in 14 s.
  Errore trovato e corretto: un file `server/jarvis/locale.py` copriva il modulo `locale` di Python e i server MCP
  (avviati da quella cartella) non partivano; la voce allora scriveva la chiamata come testo e Jarvis la leggeva ad
  alta voce. Ora il file è `llm_locale.py`, i tag non vengono mai letti e una chiamata scritta come testo viene
  eseguita lo stesso.
- **Ascolto continuo** (2026-11-23): Jarvis partiva prima che l'utente finisse di parlare (frase chiusa dopo 0,8 s
  di silenzio) e poi non ascoltava più mentre lavorava. Ora: la frase si chiude dopo 1,4 s di silenzio (impostazione
  "Pausa per finire la frase", 0,6-3 s; simulato: un'esitazione di 0,7 s non spezza più la frase, una di 1 s o più
  sì); dopo "Hey Jarvis" la conversazione resta aperta e il microfono ascolta anche mentre pensa, lavora o
  l'esecutore è in sottofondo (finché c'è lavoro in corso non scade); quello che aggiungi arriva subito a Claude.
  Se aggiungi un pezzo entro 10 s dall'inizio della risposta, la risposta in corso si butta (interruzione del turno)
  e Claude riceve il pezzo nuovo con "(continuo quello che stavo dicendo)"; più tardi il pezzo si accoda e basta.
  Le frasi fisse non dicono più "signore". **Non provato dal vivo.**
- **Finestra ridotta a icona nel visore** (2026-11-26 notte, segnalata dal visore: l'app Claude per desktop ridotta
  restava ferma su "Collego la finestra…"): una finestra ridotta non dà immagini. Ora `visore.ripristina_ridotta`
  la riapre da sola senza prenderle il primo piano (`SW_SHOWNOACTIVATE`), sia per la foto sia per la diretta (che la
  riapre al massimo ogni 3 s se la riduci mentre la guardi); il pannello nel visore, dopo 6 s senza fotogrammi, dice
  cosa può essere. Provato: `tests/test_visore_ridotta.py` (user32 finto). Non provato con una finestra vera.
- **HDR e colori sfalsati nel visore** (segnalato dal visore): il registro di Apollo mostra `Client dynamicRange: 0,
  Display is HDR: true`: il visore chiede un flusso SDR, ma con l'HDR di Windows acceso Apollo cattura lo schermo HDR
  in 8 bit (`DXGI_FORMAT_B8G8R8A8_UNORM`) e i colori escono sbagliati. Convertirli nel visore vorrebbe dire passare
  ogni fotogramma da uno shader (oggi il decoder disegna direttamente sul pannello). Soluzione dal lato di Apollo:
  far seguire al suo schermo virtuale l'HDR chiesto dal visore. Verificato poi: `dd_hdr_option` è già "auto" di
  serie; la causa vera è che il client **quest** in Apollo ha **"SDR a 10 bit"** acceso (`prefer_10bit_sdr` in
  `sunshine_state.json`; registro: "10-bit SDR is enabled for this client, but Main10 is unavailable; using 8-bit SDR
  encode", cattura in `R16G16B16A16_FLOAT`). Da spegnere solo per il Quest (pagina Client di Apollo, oppure
  `sunshine_state.json` con Apollo fermo, da amministratore). **Fatto il 2026-11-27** (richiesta UAC confermata
  dall'utente): solo `quest` → `prefer_10bit_sdr: false` (copia del file prima: `sunshine_state.json.prima-sdr8`;
  "switch" e "build8" restano con il 10 bit), Apollo ripartito, 15 client tutti al loro posto. Da verificare alla
  prossima sessione: nel registro di Apollo niente più "10-bit SDR is enabled" per il Quest e colori giusti con l'HDR
  di Windows acceso.
- **Discussione continua** (2026-11-26 sera, "quando Jarvis mi fa una domanda deve rimanere in ascolto per almeno 10
  secondi, se no ogni volta devo dire Hey Jarvis"): il tempo per rispondere senza parola chiave ("seguito") si
  contava da quando Jarvis cominciava a pensare/parlare, così dopo una risposta di 7-8 s era già scaduto. Ora parte
  da quando ha **finito** di parlare: 10 s (predefinito, anche in `jarvis.json`, dove era 7), **15 s** se in
  qualunque frase della risposta c'è una domanda (prima solo se finiva con "?" l'ultima: "Come glielo mando? … dimmi
  anche quale." non contava). Provato: `test_seguito_conta_da_quando_jarvis_ha_finito_di_parlare` (fallisce sul
  codice vecchio), 171 test, Jarvis riavviato e tablet ricollegato. Non provato con la voce vera.
- **Conversazioni nell'app Claude, progetto pc-panel** (2026-11-23): Claude Code di Jarvis lavora nella cartella
  pc-panel (impostazione `cartella_lavoro`, vuota = pc-panel), quindi le sessioni stanno sotto questo progetto. Le
  sessioni di `claude -p` non compaiono da sole nell'app: appena c'è la prima risposta e Jarvis è fermo (niente
  lavori in sottofondo, niente gioco a schermo intero davanti), Jarvis chiude un attimo il suo processo (il comando
  rifiuta una sessione aperta: provato, codice 1), esegue `claude --desktop --resume <id>` e alla richiesta dopo
  riprende la stessa sessione con `--resume`. L'app legge anche quello che Jarvis aggiunge dopo (provato: secondo
  turno visibile nell'app; l'orario nell'elenco però non si aggiorna). Se l'utente scrive nella sessione dall'app,
  Jarvis se ne accorge (nel registro ci sono più domande di quelle che ha fatto lui; si contano le domande perché
  l'app riscrive le righe vecchie) e alla richiesta dopo comincia una conversazione nuova. Provato con un
  messaggio mandato alla sessione dall'app. Le sessioni restano "Untitled" nell'elenco.
- **Haiku o Sonnet per la voce**: misurato a processo già avviato, Sonnet comincia a parlare in 1,1–1,3 s e Haiku
  in 1,7–2,1 s (fine in ~5 s per entrambi). Dal 2026-11-29 il predefinito è Haiku, che consuma meno (vedi "Più
  veloce a costo zero"); Sonnet si può rimettere dal pannello.
- **Personalità** (`persona.md`): dà del tu, niente "signore", simpatica, ironica, dice la sua. Una conversazione
  vecchia ne imita lo stile: dopo il cambio si riparte con "Nuova conversazione".
- **Sostituto completo di Claude Code** (richiesta dell'utente, 2026-11-23: "non deve fare niente di meno"). Il
  Claude Code di Jarvis ha già skill, plugin, sotto-agenti, ricerca in rete e attività programmate come quello
  dell'app; mancavano gli strumenti che l'app aggiunge da sé. Ora:
  - modello **Opus** e ragionamento **alto** per i compiti (vedi sopra);
  - **schermo** (`server/jarvis/schermo_mcp.py`, server MCP passato con `--mcp-config`): screenshot (anche di una
    zona), clic, trascina, scorri, scrivi, tasti, finestre. Il computer use ufficiale di Claude Code a riga di
    comando esiste solo su macOS e non in modalità `-p`, quindi è fatto in casa (mss + SendInput). Provato:
    "che programma ho davanti?" → screenshot → risposta giusta;
  - **Claude in Chrome** con `--chrome` (impostazione "Claude in Chrome"): gli strumenti compaiono anche in `-p`
    (provato che ci sono, non ancora usati per navigare).
  Restano fuori solo gli strumenti propri dell'app (gestione delle sessioni dell'app, browser integrato dell'app).
- **Come amministratore** (dal 2026-11-23): senza privilegi Claude Code non può scrivere in Program Files (es.
  `C:\Program Files\Apollo\config`). `server/jarvis-amministratore.ps1` (tasto destro > Esegui con PowerShell,
  chiede da solo l'UAC, una volta sola) registra l'attività `Pannello PC - Jarvis` (all'accesso, privilegi più alti,
  riavvio automatico se cade) che lancia `avvia-jarvis.vbs`; da quel momento `pannello.py` non avvia più la sua copia
  senza privilegi e rilancia l'attività se Jarvis non risponde per un minuto. Si toglie con `-Togli`. La persona
  chiede di aprire i programmi con `explorer.exe` (partono come utente normale, così le scorciatoie del pannello
  arrivano ancora). Le conferme a voce restano. Provato il 2026-11-23: attività registrata dall'utente (RunLevel Highest), Jarvis ripartito da lì, il pannello non avvia più la sua copia, e Jarvis ha creato e cancellato un file di prova in `C:\Program Files\Apollo\config` (la cancellazione è passata dalla conferma). Nota: da un processo senza privilegi la riga di comando del Jarvis da amministratore non si vede (WMI la nasconde).
- **Conversazioni nell'app Claude per Windows**: le sessioni di `claude -p` non compaiono da sole nell'elenco
  dell'app. Jarvis le ricorda (`server/jarvis-dati/conversazioni.json`, quella in corso in `sessione.txt`, così
  sopravvive ai riavvii) e le apre nell'app con `claude --desktop --resume <id>` (pulsante "⧉ Sul PC" nel pannello
  di Jarvis, elenco in Impostazioni > Conversazioni e nella pagina delle impostazioni del PC). Il comando rifiuta
  l'uscita rediretta: va lanciato con una console nascosta propria. Una conversazione aperta nell'app passa
  all'app: Jarvis alla richiesta successiva ne comincia una nuova (due programmi sulla stessa conversazione
  perderebbero messaggi). Provato: due conversazioni di Jarvis comparse nell'app (cartella utente).
- Il microfono predefinito del PC di casa (Virtual Desktop) si blocca all'apertura: i dispositivi del PC si aprono
  in un thread a parte e, se non rispondono in 4 s, Jarvis lo segnala invece di bloccarsi.
- **Provato** (2026-11-23): richiesta scritta dal pannello → ricerca in rete → risposta mostrata e detta;
  conferma della guardia con un file di prova sul Desktop (no → il file resta, sì → cancellato); voce dal tablet;
  microfono del tablet collegato via USB; riconoscimento italiano su GPU e CPU; parola chiave con voci sintetiche;
  pannello Jarvis in anteprima 960x600. **Non ancora provato**: parola chiave detta da una persona vera al tablet,
  tablet a schermo spento e a batteria per ore (Doze), casse e microfono del PC. Dopo un riavvio del tablet si è
  ricollegato a Jarvis da solo in Wi-Fi (microfono compreso).
- **Unione di stamattina e del pomeriggio** (2026-11-24 sera, ramo `jarvis-unione`): il lavoro "in prova" della
  mattina (eco sul PC, conferme da lontano, Whisper medium sulla CPU, frasi spezzate unite) era solo sul ramo
  `jarvis-in-prova`; ora è unito a `main` + Jarvis XR senza cavo. Nelle conferme da lontano il conto alla rovescia
  mostrato è di 90 s come l'attesa vera (prima diceva 45), e le azioni delicate chiedono il tocco "sul telefono o
  sull'orologio" se sei fuori casa. Test: tutti passano sul PC di casa (Windows); i test della dettatura su Windows
  premevano tasti veri nella finestra davanti e ora registrano soltanto; i test non scrivono più in `jarvis.log` e
  `pannello.log` veri; quelli del visore e dell'HTTPS si lanciano con `python -m pytest`. **Provato sul PC**: pannello
  riavviato in ascolto su 47800, 443 (HTTPS, risponde 200) e 80 (rimando a https); Jarvis da amministratore
  ripartito con `/jarvis/riavvia`, eco sul PC attiva, Claude Code trovato, tablet ricollegato (altoparlante e
  microfono). **Non provato**: Quest vero, conferma da telefono/orologio dal vivo, interruzione a voce con l'eco.
- **Schermo del PC nel visore con il salvaschermo** (2026-11-25): mentre lo schermo del PC si guarda dal visore
  (diretta di Jarvis XR, anche dell'app nativa) Jarvis tiene acceso lo schermo e azzera l'attesa del salvaschermo
  (movimento nullo del mouse ogni 15 s); se il salvaschermo **senza password** è già partito lo chiude (gira su un
  desktop suo, dove l'input simulato non arriva). Con quello protetto da password o il PC bloccato non tocca niente.
  Prima la diretta diceva "lo schermo del PC non si può catturare". **Provato sul PC**: salvaschermo `scrnsave.scr`
  chiuso, cattura di nuovo possibile; test in `tests/test_jarvis_visore.py`. **Limite**: con la TV spenta Windows
  cattura solo nero (l'app nativa lo dice); per lo schermo con la TV spenta serve lo schermo virtuale di Apollo.
- **"Hey Jarvis" detto nel visore** (2026-11-25, per Jarvis XR nativo): `POST /jarvis/microfono?da=visore` riceve
  il microfono del Quest come quello del tablet (PCM 16 kHz a pezzi) e lo usa **solo** mentre il visore è addosso
  (battito di Jarvis XR); intanto tablet e microfono del PC non si mescolano. Il Quest non ha la cancellazione dell'eco
  di Android: mentre Jarvis parla dallo speaker del visore (e 0,4 s dopo) quel microfono si ignora, così Jarvis non
  sente se stesso (niente interruzione a voce dal visore). Nell'app il pulsante 🎙 HEY JARVIS lo spegne.
  **Provato**: il Quest si collega e il PC lo usa (`microfono del visore collegato`, `visore in uso`); test in
  `tests/test_jarvis_mic_visore.py`. **Non provato**: la parola chiave detta davvero col visore in testa.
- **Mouse vero del PC e mani nel visore** (2026-11-26, per Jarvis XR nativo): con lo schermo del PC aperto nel
  visore, se muovi il mouse fisico le mani smettono di muovere il cursore (prima mani e mouse se lo contendevano).
  `server/mouse_vero.py`: Raw Input su una finestra invisibile (non rallenta il mouse come un hook farebbe); conta solo
  un dispositivo vero: l'input che arriva dal visore passa da Apollo con SendInput e Windows lo consegna senza
  dispositivo, e i dispositivi virtuali con nome riconoscibile (vmulti, ViGEm, Sunshine…) si ignorano. Il pannello
  mette `mouse_vero` (ora dell'ultimo movimento) nel flusso `/api/flusso`, subito e al massimo due volte al secondo.
  Nel visore tornano le mani con le **mani giunte** (o il grilletto del controller sullo schermo, o il pulsante
  ✋/🖱 della barra). **Provato sul PC**: test in `tests/test_mouse_vero.py`, pannello riavviato ("mouse vero: in
  ascolto"). **Non provato**: che il movimento di Apollo arrivi davvero senza dispositivo (dal PC bloccato SendInput
  era rifiutato, quindi la prova va fatta a sessione aperta: il registro dice "mouse vero: conta …" o "ignorato").
- **Jarvis XR (browser), telemetria**: "In primo piano" mostrava l'oggetto grezzo (`[object Object]`); ora il titolo
  della finestra, se no il nome del programma, come sul tablet (2026-11-25).

## Bacchetta magica, mouse virtuale e finestre ancorate nel visore (2026-11-27)
Richiesta dell'utente: pescare dal palmo sinistro (come in Half-Life: Alyx) una bacchetta stile Harry Potter con cui
cerchiare qualcosa e farlo cercare a Jarvis, e un mouse virtuale che funzioni anche sullo schermo in Moonlight; poi
finestre ancorate e ricordate. Il visore è l'app nativa (cartella `jarvis-xr`, ramo `bacchetta-mouse`); qui c'è la parte
del PC:
- `server/jarvis/bacchetta.py`: `POST /jarvis/bacchetta/ritaglio?fonte=schermo|finestra|foto|stanza&punti=x,y;…` (per la
  stanza il corpo è il JPEG della telecamera del visore). Prende l'immagine, ritaglia attorno al disegno (cerchio =
  dentro, riga = quello che sta sopra, puntino = la zona attorno) e salva in **Immagini\Bacchetta**.
- `POST /jarvis/bacchetta/azione {id, azione: cerca|guarda|traduci|annulla}`. Senza pulsante, il ritaglio si attacca
  alla prossima frase detta (entro 3 minuti). **L'immagine va a Claude solo allora**: disegnare non manda niente fuori.
  In emergenza o in privata non parte (il modello locale non vede immagini): Jarvis dice dove è salvata.
- La voce riceve l'immagine insieme alle parole e, per cercare in rete, passa all'esecutore il percorso del ritaglio.
- Il **mouse virtuale** si usa appoggiato (tavolo o gamba) o in aria: conta solo il movimento orizzontale, alzare la
  mano lo solleva, clic premendo o toccando con l'indice (logica nell'app del visore, `magia/MouseVirtuale.kt`).
- **Per usarla**: unire il ramo e riavviare Jarvis (`POST /jarvis/riavvia`).
- **Provato**: `tests/test_jarvis_bacchetta.py` (7 prove) e gli altri 22 file di test; con Claude vero (Haiku) un'immagine
  allegata nel formato usato da Jarvis è stata letta; cattura vera dello schermo e i due indirizzi via HTTP. **Non
  provato**: dal visore fino alla risposta di Jarvis.

## Modalità sentinella (dal 2026-11-25, app 1.11.0; video, notte e allarme dalla 1.12.0)
Il tablet fa da telecamera di sicurezza: con la telecamera **davanti** e il microfono si accorge di un movimento o
di un rumore, registra una foto e una **clip video con audio** (da qualche secondo prima) e le manda **solo al PC**, nella
cartella **Desktop\Sentinella**; Jarvis avvisa. Richieste dell'utente del 2026-11-25 (seconda giornata): disattivabile
sia a voce sia con il pulsante, Jarvis che diventa un allarme mentre è attiva, sensibile "come una Ring", eventi in una
cartella sul Desktop, funzionante anche a PC spento, modalità notte automatica in bianco e nero.

- **Accenderla e spegnerla**: pulsante 🛡 in alto nel pannello del tablet (finestra con stato, impostazioni ed
  eventi; il numero rosso = eventi non ancora visti), oppure a voce: "Jarvis, attiva la sentinella" / "disattiva (o
  spegni) la sentinella" / "com'è la sentinella?" (comandi locali in `principale.py`, `_SENTINELLA_*`: non passano da
  Claude, funzionano anche in modalità privata; dal 2026-12-26 `comando_sentinella` ascolta solo quello che viene dopo
  l'ultimo «Jarvis» e accetta le storpiature viste dal vivo, prima finivano ad Alexa o al pilota), oppure dalle impostazioni sul PC (sezione 🛡 Sentinella). Sul tablet
  attivo si spegne **tenendo premuto 2 secondi** l'indicatore (un tocco breve mostra solo come si fa). Se il tablet si
  riavvia (anche da solo, watchdog) la sentinella riparte com'era, con le ultime impostazioni (salvate anche nel tablet).
- **Jarvis diventa un allarme** (1.12.0): finché la sentinella è attiva l'indicatore del tablet è la sfera di Jarvis in
  rosso, con due fasci da sirena che girano e il nucleo che lampeggia (più lento mentre si arma, più veloce mentre
  registra), "SENTINELLA ATTIVA" e cosa sta facendo (microfono, notte, registrazione, PC irraggiungibile con gli eventi
  in coda). Il pannello avvisa Jarvis a ogni cambio (`POST /jarvis/sentinella/stato`, evento `allarme`): anche la sfera
  nel visore (Jarvis XR) e quella del pannello di Jarvis diventano rosse e lampeggiano (etichetta "SENTINELLA ATTIVA"),
  se Jarvis non sta parlando o lavorando. Schermo del tablet al minimo: la luce della sfera è poca e i cambi di luce
  generali la sentinella li compensa (provato: nessuno scatto da sola con la sfera animata).
- **Senza scatti da sola**: per 20 s dopo l'accensione non scatta (armamento); ogni cambio dello schermo azzera lo
  sfondo e ferma il movimento per 3 s; la voce di Jarvis che esce dal tablet non conta come rumore.
- **Movimento, "come una Ring"** (`Sentinella.java`): fotogrammi YUV 640×480 (12-30 al secondo, analizzati 5 al
  secondo) ridotti a una griglia 64×48 di medie e confrontati con uno sfondo che segue piano i cambiamenti lenti. Conta la
  **macchia più grande** di celle cambiate che si toccano: una persona piccola e lontana fa una macchia, il rumore del
  sensore fa puntini sparsi. Sensibilità 1-10 (8 di serie): macchia minima da 200 celle a 3 (8 → 8 celle, 0,26%
  dell'immagine), soglia per cella più bassa con la sensibilità alta e sempre sopra il rumore del sensore. Due analisi
  di fila. **Contro i falsi allarmi da luce**: il cambio di luce di tutta l'immagine (esposizione automatica, nuvola) si
  compensa con un guadagno; se cambia più di un terzo dell'immagine tutto nello stesso verso (più chiaro o più scuro:
  sole, lampada, nuvola) è luce, non movimento, e lo sfondo si rifà senza evento (nella 1.11.0 una lampada contava come
  movimento: tolto, chi la accende viene visto muoversi subito dopo). Zone da ignorare (maschera): non ancora.
- **Clip video con pre-registrazione** (`Video.java`): mentre sorveglia l'encoder H.264 del tablet (OMX.Nvidia) codifica
  sempre ~13-15 fotogrammi al secondo a 640×480 (1,2 Mbit/s, un fotogramma chiave al secondo) e tiene in memoria gli
  ultimi ~9 s. Quando scatta: la clip parte dal fotogramma chiave ~5 s prima e dura fino a 12 s dopo, allungata finché
  c'è ancora movimento o rumore (al massimo 30 s); l'audio (anello di 6 s, poi tutto l'evento) diventa AAC e si monta
  nell'MP4 (`MediaMuxer`). Misurato: clip da 17-18 s, ~2,7 MB, audio e video. Se l'encoder non c'è: foto e fotogrammi
  JPEG con WAV come nella 1.11.0. Carico misurato: app ~50% di un core, servizio della telecamera ~47%.
- **Modalità notte automatica** (impostazione `notte`: `auto` di serie, `sempre`, `mai`): se la luce media dei fotogrammi
  resta sotto 40 per 3 s il video e le foto diventano **in bianco e nero**, con il livello del nero tolto, un guadagno
  fino a 8 volte, una curva che schiarisce le ombre e la media con il fotogramma prima (meno rumore); sopra 70 per 5 s
  torna a colori. La telecamera resta impostata uguale (esposizione lunga sempre permessa, 12-30 fotogrammi al secondo),
  così il passaggio non oscilla. **Limite**: il tablet ha solo la telecamera davanti, senza infrarossi né illuminatore:
  al buio totale non si vede nulla, serve almeno un po' di luce (lampione, luce dal corridoio, led di un caricatore); la
  notte alza la luce che c'è, con più grana.
- **Rumore**: livello RMS di blocchi da 80 ms sopra il rumore di fondo (che si adatta: scende subito, sale ~0,4 dB/s)
  di un margine (sensibilità 1-10: da 30 a 10 dB; 5 di serie = 21 dB) per almeno 240 ms di fila. Il microfono è quello
  di Jarvis: se Jarvis lo sta usando la sentinella legge gli stessi blocchi, se no `JarvisServizio` lo apre solo per lei.
- **Col visore addosso** (deciso il 2026-11-25): il microfono del tablet resta **spento** anche per la sentinella, come
  per Jarvis (Jarvis manda al tablet il comando `visore`; senza Jarvis collegato si considera tolto). Con il Quest in
  testa sei a casa, vicino al tablet: il microfono sentirebbe te e il gioco e scatterebbe di continuo. La telecamera
  continua e l'avviso arriva nel visore.
- **Dove finiscono gli eventi** (1.12.0): `Desktop\Sentinella\AAAA-MM-GG\hh.mm.ss movimento|rumore (xxxx)\` con
  `foto.jpg`, `clip.mp4` ed `evento.json` (tipo, ora, valore). Il Desktop si trova con `SHGetKnownFolderPath` (anche se è
  in OneDrive); un'altra cartella con `"cartella_sentinella"` in `config.json`. Gli eventi della 1.11.0
  (`server/sentinella-dati`) vengono spostati lì al primo avvio. Più vecchi di 30 giorni: cancellati.
- **Avvisi**: notifica sul pannello del tablet (contatore e messaggio), Jarvis (`POST /jarvis/sentinella`: avviso sul suo
  pannello e nel visore, che apre anche la foto se lo indossi; a voce "Attenzione: la sentinella ha registrato un
  movimento davanti al tablet alle 14:32", al massimo ogni 45 s, **solo se si accende `voce`**: dal 2026-12-26 parte spenta).
- **PC spento o irraggiungibile**: gli eventi restano nel tablet (`files/sentinella-coda`, al massimo 300 MB e mai sotto
  500 MB liberi, i più vecchi si buttano) e partono appena il PC torna; quelli arrivati con più di 2 minuti di ritardo
  non si dicono a voce. L'indicatore scrive "PC non raggiungibile: N eventi in attesa sul tablet".
- **Guardare gli eventi**: sul tablet 🛡 → evento → "▶ Guarda la clip" (lettore di Android: quello del WebView su questo
  tablet non ottiene il decoder H.264, "Cannot obtain IOmx service", mentre `VideoView` decodifica nel servizio media
  di sistema); sul PC dalla sezione 🛡 delle impostazioni o direttamente dalla cartella sul Desktop. Il pannello serve
  i file anche a pezzi (richieste `Range`, risposta 206), come vogliono i lettori video.
- **Privacy**: niente servizi esterni. Il tablet manda solo al pannello del PC (gli stessi indirizzi USB/Wi-Fi della
  pagina, con la chiave del pannello); il PC tiene tutto in locale.
- **Impostazioni** in `config.json` (chiave `sentinella`, `server/sentinella.py`): `movimento`, `sens_movimento`,
  `rumore`, `sens_rumore`, `armamento` (s), `pausa` (s), `schermo` (`attenuato`/`spento`), `notte`
  (`auto`/`sempre`/`mai`), `voce`, `conserva_giorni`. Il tablet le riceve nel flusso del pannello (parte `sentinella`)
  insieme al comando di accensione (id che cresce, valido 90 s) e le salva.
- **API** (chiave del pannello): `GET /api/sentinella` (impostazioni, stato del tablet, eventi), `GET /api/sentinella/file?id=&nome=`
  (anche a pezzi), `POST /api/sentinella/file?id=&nome=&valore=&ora=` (dal tablet; nomi `foto.jpg`, `clip.mp4`,
  `clip-NN.jpg`, `audio.wav` o `evento`), `POST /api/sentinella/stato` (dal tablet), `/comando`, `/impostazioni`,
  `/visti`, `/cancella`, `/riassunto`. Jarvis: `POST /jarvis/sentinella` (evento), `/jarvis/sentinella/stato` (allarme).
- **Sul telefono, dalla chat di Claude** (2026-11-25 sera, richiesta dell'utente: "voglio che mi arrivano sul telefono
  tramite chat", con pochissimi token): `server/sentinella_attesa.py` aspetta senza consumare niente il prossimo evento
  nuovo in `Desktop\Sentinella`, aspetta foto e clip complete, raccoglie la raffica di pochi secondi e stampa una riga
  JSON per evento (testo pronto, foto, clip), poi esce. Una chat di Claude Code con il modello più leggero (Haiku, sforzo
  basso) lo lancia in background, manda foto, clip e notifica così come sono e lo rilancia: niente ragionamento per
  evento. Gli avvisi di Windows sul PC (zero token) restano. Test: `tests/test_sentinella_attesa.py`.
- **Prova da adb** (per chi sviluppa; solo dalla shell adb, il ricevitore vuole il permesso `DUMP`):
  `adb shell am broadcast -a it.rikyr.pannello.SENTINELLA_PROVA --es tipo movimento` fa scattare un evento come se la
  telecamera avesse visto qualcosa (serve la sentinella armata).
- **Telecamera in comune con Jarvis "guarda"**: se Jarvis chiede una foto (sempre col sì dell'utente) mentre la sentinella
  sorveglia, la sentinella chiude la telecamera, la presta per la foto e poi la riapre (`prestaTelecamera`).
- **Provato 1.11.0**: vedi la storia git (accensione da PC, tablet e Jarvis scritto; ripresa dopo il riavvio; rumore vero
  → evento → voce di Jarvis; visore messo/tolto simulato; pulsante e pressione lunga).
- **Provato 1.12.0** (2026-11-25 mattina, sul tablet): test Python (`tests/test_sentinella.py`, 25, e tutti i 19 file di
  test verdi). **Dal vero**: "Jarvis, attiva la sentinella" e "Jarvis, disattiva la sentinella" detti con una voce
  sintetica locale (Piper) e mandati a Jarvis come dal visore → Whisper ha capito, sentinella accesa e spenta, Jarvis ha
  risposto e lo stato d'allarme di Jarvis (`/jarvis/stato` → `allarme`) è passato da attivo a spento; pulsante 🛡 →
  Attiva e pressione lunga → spenta (1.11.0, stesso codice); indicatore a sirena animato; due rumori veri (−28,9 e −28,4
  dB) e due eventi di prova da adb → clip MP4 da 17-18 s con 5-6 s di pre-registrazione, audio AAC e foto in
  `Desktop\Sentinella`; notte "sempre" → foto e video in bianco e nero schiariti; **pannello fermato** → 2 eventi in coda
  sul tablet, l'indicatore lo diceva, pannello riacceso → arrivati entrambi ("arrivato 44 s dopo") e annunciati da
  Jarvis; evento vecchio della 1.11.0 spostato sul Desktop; clip guardata sul tablet con "▶ Guarda la clip". Nessuno
  scatto da solo in ~10 minuti (stanza ferma, macchia massima 0). **Non provato**: un movimento vero (piccolo e lontano)
  davanti alla telecamera, la notte automatica con la stanza davvero buia, la luce del sole o di una lampada che cambia,
  la sfera d'allarme nel Quest vero e nel pannello di Jarvis (codice controllato, non visto), lo schermo "spento", la foto
  di Jarvis "guarda" con la sentinella attiva.
- **Robustezza (1.12.1, 2026-11-25 sera)**. Il 2026-11-25 dopo le 11:43 il PC non ha più ricevuto niente dalla sentinella
  e alle ~19:12 il tablet si è spento. **Indagine**: nel dropbox del tablet nessun crash, ANR o memoria esaurita dopo le
  10:42 (i riavvii delle 10:29, 10:32, 10:39 e 10:42 erano le installazioni della 1.12.0, che riavviano il tablet); il
  logcat di quelle ore è perso col riavvio e la storia della batteria non ha voci tra le 10:29 e le 19:16. Il pannello
  scrive nel registro lo stato della sentinella solo quando cambia: con la casa vuota "nessuna riga dalle 11:43" può
  voler dire anche solo "nessun evento", e non si può più sapere se sorvegliava. Lo spegnimento delle 19:12 è
  "ordinato" (`persist.sys.boot.reason=shutdown,` senza motivo): non è l'app (spegne il tablet solo con batteria ≤10%,
  era al 76%); il motivo vuoto è quello di una richiesta di spegnimento senza causa; altro non resta. Dopo il riavvio
  delle 19:16 la sentinella è **ripartita da sola** ("attivata (riavvio)", video compreso); poi è stata spenta dal
  tablet alle 19:17:29 e alle 19:18:35 (pulsante o pressione lunga), riaccesa dal PC alle 19:18:00. Trovato anche:
  appena acceso, a volte il servizio dei codec non risponde (l'encoder H.264 non parte: "Failed to find matching codec",
  lo stesso problema del lettore del WebView) e la sentinella va avanti con foto e fotogrammi JPEG; il WebView del
  pannello gira **dentro il processo dell'app** (`Chrome_InProcRendererThread`) e con la pagina animata usava gran parte
  della CPU dell'app.
  **Cosa cambia**:
  - **"Sentinella ferma"** (`Sentinella.controlla_silenzio`, `guardia_sentinella` in pannello.py): se la sentinella era
    accesa e il tablet non manda lo stato da 3 minuti (lo manda ogni 30 s), il PC registra un evento `ferma` nella
    cartella (`Desktop\Sentinella\AAAA-MM-GG\hh.mm.ss ferma (xxxx)\evento.json`, con la nota "non manda più lo stato
    dalle …"), avvisa Jarvis (avviso sul pannello e nel visore; a voce solo se "voce" è acceso) e la pagina del tablet.
    Una volta sola, finché il tablet non si rifà sentire (nel registro: "si fa sentire di nuovo dopo N s"). Spenta di
    proposito non conta: il tablet dice chi l'ha spenta (`da`: "tablet: pressione lunga", "tablet: pulsante", "PC").
  - **Guardia sul tablet** (ogni ~5 s): telecamera senza fotogrammi da 20 s → chiusa e riaperta (`riaperture` nello
    stato); telecamera chiusa con la sentinella accesa → riaperta; encoder video non partito → si riprova ogni 5 minuti.
  - **WebView in pausa** mentre la sentinella sorveglia (è coperto dall'indicatore): `onPause` + `pauseTimers`, ripresa
    quando si spegne. Misurato con la sentinella accesa: app 48% di un core e 161 MB (prima 195 MB).
  - **Indicatore** più leggero: 15 fotogrammi al secondo invece di 20 e niente oggetti grafici nuovi a ogni disegno.
  - Già prima: processo dell'app persistente (Android lo riavvia se muore), servizio in primo piano (`JarvisServizio`,
    START_STICKY), sentinella che riparte da sola con le sue impostazioni.
  **Provato dal vero (1.12.1)**: accesa dal PC → armata, video ok; **crash simulato** (`adb shell am crash
  it.rikyr.pannello`) → processo nuovo in meno di un secondo, "attivata (riavvio)", telecamera e encoder riaperti
  (`am force-stop` invece non ferma un'app persistente); un **movimento vero** (macchia 0,054) → clip di 35 s
  (allungata finché c'era movimento), audio corto perché il visore era addosso. Test Python: 27 sulla sentinella (2
  nuovi: "ferma" dopo 3 minuti di silenzio, una volta sola; spenta di proposito non è "ferma"). **Non provato dal
  vero**: l'evento "ferma" con un tablet che si blocca davvero (solo nei test) e la riapertura della telecamera bloccata.
- **Notifiche senza token** (2026-11-25 sera, richiesta dell'utente: "devono essere tokenless o con pochissimi token
  … usare Opus per questo mi sembra esagerato"). Ogni evento (anche "sentinella ferma") fa comparire sul PC una
  **notifica di Windows** con la foto e un clic che apre la cartella dell'evento (`notifica_windows` in pannello.py:
  API di Windows da PowerShell, niente librerie, niente rete, nessun modello). Si spegne con `"notifica_pc": false`
  nelle impostazioni della sentinella. Anche l'avviso di Jarvis è a testo fisso (nessun modello; a voce solo se
  "voce" è acceso). Nessuna sessione di Claude deve restare in ascolto della cartella per avvisare. Il ponte su
  Internet (in preparazione) non userà le routine di Claude Code per gli avvisi. Provato: notifica mostrata con la foto
  di un evento vero; test (XML con caratteri speciali, notifica spenta, evento "ferma").
- **Schermo sempre acceso** (1.12.2, 2026-11-25 sera, richiesta dell'utente: "non voglio che la modalità sentinella
  spenga lo schermo del tablet, al massimo abbassa la luminosità"). Con la sentinella accesa lo schermo resta acceso con
  la luce al minimo e l'indicatore: l'opzione "schermo: spento" non c'è più (una config vecchia vale "attenuato"); la
  simbiosi con il PC non lo spegne più quando il PC è spento, sospeso o irraggiungibile (`Applicazione.spegniSchermo`);
  se si spegne comunque (tasto, tempo scaduto con un'altra app davanti) la sentinella lo riaccende dopo 3 s con il
  pannello davanti. Provato: tasto di accensione simulato (`KEYCODE_SLEEP`) → schermo riacceso in 3 s ("lo riaccendo
  (attenuato)"). Non provato dal vero il PC spento con la sentinella accesa: il riavvio del debug USB rimetteva il
  tablet in attesa del PC (150 s) e la simbiosi non arrivava a decidere.
- Installare con il Quest collegato via USB: adb vede due dispositivi e lo script si ferma ("more than one device"). Si
  sceglie il tablet con `ANDROID_SERIAL=<seriale del tablet> python android/costruisci.py --installa`.

## Gesti davanti al tablet (dal 2026-11-30, app 1.14.0)
La telecamera davanti del tablet guarda la mano e il PC riconosce il gesto: Jarvis in ascolto senza dire "Hey
Jarvis" e risposte sì/no, Claude in primo piano, luci di Alexa, tasti per giocare, qualsiasi scorciatoia. Richieste
dell'utente del 2026-11-30: tutto in locale, zero token, il tablet non deve lavorare (né scaldare) per niente;
niente play/pausa, avanti e volume (non gli servono), sì a quattro gesti precisi e ad altri per giocare.

- **Chi fa cosa.** Il tablet (`Sentinella.java`, stessa telecamera e stessa analisi del movimento della sentinella)
  tiene la telecamera accesa per i gesti solo se: i gesti sono attivi nelle impostazioni, il PC è acceso (il comando
  arriva nel flusso del pannello ogni secondo, parte `sentinella.gesti`: a PC spento scade in 5 s e la telecamera si
  chiude), la sentinella è spenta (con la sentinella non sei in casa) e il visore non è addosso (le mani le muovi
  per il visore). A riposo fa solo l'analisi leggera del movimento, 5 volte al secondo, senza encoder e senza mandare
  nulla. Quando qualcosa si muove davanti (macchia di almeno 6 celle della griglia 64×48) manda al PC ~10 JPEG al
  secondo 640×480 (qualità 70) per 3 s, allungati finché il PC risponde di aver visto una mano
  (`POST /api/gesti/fotogramma?rot=&davanti=`, un fotogramma per volta: se il PC è lento si saltano). Notifica fissa
  "Gesti attivi" finché la telecamera è accesa per loro.
- **Il PC** (`server/gesti.py`) passa l'ultimo fotogramma a MediaPipe Gesture Recognizer in un **processo a parte**
  (`server/gesti_processo.py`, con le librerie in `server\gesti-librerie`: mediapipe porta `opencv-contrib-python`,
  che nel Python di Jarvis si pesterebbe con `opencv-python-headless`; e le librerie native accanto a quelle di
  Jarvis hanno già fatto cadere un processo). Il processo parte al primo fotogramma e si chiude dopo 10 minuti senza
  fotogrammi. Le immagini restano in memoria: non si salvano e non escono dal PC. Se MediaPipe o il modello mancano,
  il tablet smette di mandare per 10 minuti e l'errore si vede nelle impostazioni.
- **Quali gesti**: i 7 del modello di MediaPipe (✋ ✊ 👍 👎 ☝️ ✌️ 🤟), 5 capiti qui dalle dita alzate
  (`gesti_processo.py` manda quali dita sono alzate, misurando dal polso, e se pollice e indice si toccano): 🤘 corna
  (indice e mignolo), 🤙 telefono (pollice e mignolo), 👌 cerchio dell'ok, 3️⃣ tre dita (indice-medio-anulare o
  pollice-indice-medio), 4️⃣ quattro dita; contano le dita solo se il modello non è sicuro del suo gesto. Più 4 swipe.
- **Quando un gesto vale** (`Interprete`): lo stesso gesto, con la mano quasi ferma, per la sua tenuta (0,5 s di
  serie, la mano aperta 1 s, quattro dita 1,5 s; ognuna impostabile 0,2-3 s) e almeno 3 fotogrammi; poi non riscatta
  finché non lo lasci per 0,4 s (abbassi la mano o cambi gesto). Si ripetono tenendoli solo i gesti la cui azione è
  soltanto volume su/giù, uno ogni 0,6 s. Dopo un gesto 1 s di pausa. **Swipe**: la mano APERTA (almeno un terzo dei
  fotogrammi) si sposta di almeno il 22% dell'immagine in 0,6 s, di lato o in verticale (con la telecamera davanti
  l'immagine è al contrario: "verso destra" è la tua destra); un pugno che passa (la mano che torna sul mouse) non
  conta. Punteggio minimo del modello 0,6.
- **Gesti e azioni di serie** (si cambiano dalle impostazioni, sezione ✋ Gesti). Chiesti dall'utente: ✋ mano aperta
  1 s = Jarvis in ascolto (`jarvis:ascolta`), 👉 swipe a destra = Claude in primo piano (`davanti:Claude`), ✊ pugno =
  spegni tutte le luci (`alexa:spegni tutte le luci`), 👍 = "ok" a Jarvis (`jarvis:sì`). Aggiunti: 👎 = "no" a Jarvis,
  ☝️ = Jarvis zitto, 👈 = alt+tab (torna al gioco), 🤙 = ctrl+shift+M (Discord: microfono), 👌 = win+G (Game Bar),
  3️⃣ = PC muto, 👆 = accendi tutte le luci, 👇 = abbassa la luce; 4️⃣ libero. Il tasto di Discord è quello di serie:
  se l'hai cambiato, cambialo anche qui. Le azioni si scrivono come le scorciatoie a più passi
  (stessi controlli: tasti sconosciuti, acquisti e serrature di Alexa rifiutati). Quando un gesto fa qualcosa il
  pannello del tablet lo mostra in basso per un attimo (`gesto` nel flusso).
- **Iron Man / Minority Report** (2026-11-30 sera, al posto dei tasti di NVIDIA che l'utente non usa): ✌️ = tutte le
  finestre davanti (win+Tab), 🤘 = lancia la finestra sull'altro schermo (win+shift+→), 🤟 = rapporto di stato di
  Jarvis (`jarvis:rapporto`: "Tutti i sistemi operativi. Processore: 11 per cento, 49 gradi..." con CPU, GPU, memoria
  e FPS da `/api/stato`, composto in locale senza modelli né token; anche a voce: "Jarvis, rapporto"), 🫸 spinta =
  repulsore: la mano aperta che si avvicina di colpo al tablet (diventa 1,4 volte più grande in 0,6 s restando quasi
  ferma: `"s"`, polso → base del medio, da `gesti_processo.py`) spazza via tutte le finestre (win+D; rifallo e
  tornano). Le azioni di serie di prima rimaste in `config.json` passano da sole alle nuove (`gesti.VECCHIE`); da ora
  si salvano solo le azioni diverse da quelle di serie.
- **Luci con le routine di Alexa** (2026-11-30): "accendi tutte le luci" mandato come testo all'Echo arrivava ma non
  faceva niente (lo storico lo mostra, senza risposta): le luci tutte insieme l'utente le ha in routine dell'app Alexa
  ("Alexa, accendi tutte le luci", "Alexa, abbassa la luce"...), che a testo non partono. Ora `casa.esegui`, se il
  comando è uguale al nome di una routine (senza "Alexa," e punteggiatura), avvia la routine: vale per gesti,
  pulsanti e Jarvis. Per ✊ (spegni tutte le luci) serve una routine "Alexa, spegni tutte le luci" nell'app Alexa:
  appena c'è, il pugno la usa da solo.
- **👍/👎 a Jarvis** (`POST /jarvis/risposta`, `Jarvis.risposta_gesto`): risponde alla conferma o alla domanda in corso
  (come il tocco sul pannello); se non ce n'è ma Jarvis ha appena fatto una domanda a voce (negli ultimi 2 minuti),
  scrive "ok"/"no" come se l'avessi detto; altrimenti non fa niente (nessun token). Le azioni delicate (conferma
  "alta") vogliono comunque il tocco sul tablet: il pollice, come la voce, può solo annullarle.
- **Accenderli e spegnerli**: impostazioni del PC (sezione ✋ Gesti, con lo stato dal vivo: fotogrammi al secondo,
  millisecondi per fotogramma, gesto visto e punteggio: utile per provare) oppure a voce, senza Claude: "Jarvis,
  attiva i gesti" / "disattiva i gesti". Spenti di serie.
- **Installazione** (facoltativa, ~500 MB con opencv e matplotlib che mediapipe si porta dietro): `installa.ps1` lo chiede; a mano
  `$env:PIP_USER=0; python -m pip install --upgrade --target server\gesti-librerie -r requirements-gesti.txt`. Il modello
  (`gesture_recognizer.task`) si scarica al primo avvio da Hugging Face (litert-community) o dallo storage di
  MediaPipe; si può anche mettere a mano in `server\gesti-librerie`.
- **Limiti**: senza infrarossi al buio non vede la mano; a più di ~2 m la mano è troppo piccola nei 640×480; mentre sei
  seduto al PC e ti muovi il tablet manda fotogrammi spesso (il PC ci mette pochi millisecondi per fotogramma).
- **API** (chiave del pannello): `GET /api/gesti` (impostazioni, nomi, stato), `POST /api/gesti/impostazioni`
  (`attivi`, `tenuta_ms`, `azioni`), `POST /api/gesti/fotogramma` (JPEG grezzo, al massimo 1 MB; risponde
  `{"attivi", "mano"}`).
- **Provato**: test Python senza tablet né MediaPipe (`tests/test_gesti.py`: impostazioni, interprete, gesti dalle
  dita, swipe, spinta, giro dei fotogrammi, processo finto, comandi a voce, 👍/👎 a Jarvis, rapporto;
  `tests/test_pannello_gesti.py`, su Windows: indirizzi HTTP, flusso, azioni; `tests/test_casa.py`: comando uguale a
  una routine). **Dal vero** (2026-11-30): MediaPipe 1.2.3 sul PC (~12 ms a fotogramma), app 1.14.0 sul tablet;
  ✋ Jarvis in ascolto e 👍 "ok" provati dall'utente; 👆/✊/👇 riconosciuti ma le luci non cambiavano (vedi routine).

## Modalità Ultron (dal 2026-12-04, app 1.15.0)
**"Jarvis, attiva modalità Ultron"** e Jarvis resta sempre consapevole di quello che ha intorno: microfono e
telecamera del tablet sempre aperti. Richiesta dell'utente: il modo più efficiente, senza sprechi di token. Si spegne
con "Jarvis, disattiva modalità Ultron". Sono comandi locali (`jarvis/ultron.py`, `ULTRON_SI`/`ULTRON_NO`): non passano da
Claude e funzionano anche in modalità privata. Lo stato lo tiene il pannello (`config.json`, chiave `ultron`) e resta
dopo un riavvio. Mentre è attiva la sfera di Jarvis, a riposo, è un **occhio rosso** che respira: così chi entra sa che
Jarvis vede e sente. Per accenderla serve il verbo ("attiva", "accendi", "avvia", "vai in"...): "modalità Ultron" da
sola può essere Whisper che ripete il suo suggerimento sul rumore. Si accende e spegne anche dal pannello di Jarvis sul
tablet (**Impostazioni > Modalità Ultron**), dove si vede anche cosa sa adesso, gli ultimi eventi e le regolazioni.

- **Come lavora: una cascata a eventi.** Ogni livello si sveglia solo quando quello sotto, più economico, ha visto
  o sentito qualcosa. **Claude non riceve mai audio o video.**
  1. *Tablet*: il confronto leggero del movimento dei gesti. In più manda un fotogramma ogni 5 s anche se niente si
     muove (chi sta fermo non si muove). Finché il PC vede un volto e nessuna mano gli risponde `ritmo_ms` (250): il
     tablet continua a mandare, ma 4 fotogrammi al secondo invece di 10. Il tablet non analizza nient'altro.
  2. *PC, sulla CPU, pochi millisecondi, nei processi di MediaPipe con le librerie dei gesti*:
     - **vista** (`gesti_processo.py`): oltre alla mano, i volti (BlazeFace, ~2 ms) e verso dove guardano (`fronte`:
       quanto il naso sta in mezzo agli occhi). Ogni 2 s anche persone e animali (EfficientDet-Lite0, ~20-40 ms);
     - **udito** (`udito_processo.py`, avviato da Jarvis solo con Ultron): YAMNet sull'audio che arriva già per la
       parola chiave, a pezzi da 0,96 s. Il silenzio e la voce di Jarvis non si analizzano. Riconosce **suoni, non
       parole**: nessuna trascrizione continua;
     - **sensi gratuiti**: da quanto non tocchi tastiera e mouse (`GetLastInputInfo`), telefoni di casa sul Wi-Fi,
       gioco in corso, visore addosso.
     Tutto finisce nella `Stanza`: uno stato in memoria, mai su disco. Al pannello arriva solo un riassunto
     (`POST /jarvis/ultron/vista`: volti, `fronte`, persone, animali, mano) quando cambia o ogni 2 s. L'ultimo
     fotogramma resta in memoria nel pannello solo mentre Ultron è attiva.
  3. *Regole locali, zero modelli* (`principale.py`): sono descritte qui sotto.
  4. *"Jarvis, cosa vedi?"* (anche "chi c'è", "cosa hai sentito"): risponde il modello locale che vede le immagini,
     se llama-server ne ha uno (avviato con `--mmproj`, letto da `/props`: `llm_locale.vede`). Altrimenti risponde il
     riassunto della Stanza, composto qui. Zero token in tutti e due i casi. "Cosa vedi in questo codice?" invece va
     a Claude.
  5. *Claude solo quando gli parli.* Riceve in fondo alla frase gli eventi successi intorno dall'ultima volta (di
     solito nessuno, quindi 0 token in più): per esempio "(Modalità Ultron, successo intorno a te da prima: 22:41
     hanno suonato il campanello.)". Ha anche lo strumento `ambiente` (`visore_mcp.py`) per chiedere il resto quando
     la richiesta dipende da chi c'è.
- **Guardi il tablet e parli: Jarvis ascolta senza "Hey Jarvis"** (`ultron_sguardo`, acceso di serie). Funziona così:
  - a riposo, mentre l'ultimo riassunto della vista dice che guardi dritto il tablet (`ultron_fronte`, 0,6), gira il
    rilevatore di voce. Un riassunto vale fino al prossimo, al massimo 2,6 s (`VALE`): il pannello lo manda quando
    cambia o ogni 2 s, quindi con te fermo davanti ne arriva uno ogni 2 s;
  - **non** in gioco (guardi il monitor e magari parli in chat vocale), **non** col visore e **non** se davanti al
    tablet ci sono due o più persone (volti o persone viste): lì state parlando tra voi e per Jarvis serve "Hey
    Jarvis";
  - con due blocchi di voce di fila si accende senza suono (coprirebbe le tue parole) e tiene i 480 ms di prima;
  - a fine frase la frase vale solo se hai guardato il tablet per almeno metà del tempo (pesato sul tempo, non sul
    numero di riassunti), e dopo Whisper solo se ha
    almeno due parole vere (`frase_per_jarvis`). Altrimenti si butta, senza Claude: parlavi con qualcun altro.
- **Suoni** (`SUONI` in `ultron.py`). Compaiono tutti sul pannello di Jarvis e nel visore. Alcuni anche a voce:
  - allarme antifumo: a voce sempre, e annuncio su tutti gli Echo (`ultron_echo`);
  - vetro rotto: a voce, ma non mentre giochi (nei giochi i vetri si rompono spesso);
  - pianto, campanello, qualcuno che bussa: a voce solo se giochi o hai il visore, quando probabilmente sei in
    cuffia (se no lo senti da te);
  - telefono che squilla e cane: solo sul pannello.
  Ogni suono va sentito una o due volte in ~3 s (dipende dal suono) e poi aspetta 1-5 minuti prima di riavvisare.
  L'**antifumo** invece va sentito in 4 finestre su 12 s (avvisa dopo ~5 s): un allarme vero suona per minuti, quello
  di un film o di un gioco per pochi secondi, e non deve far gridare Jarvis e gli Echo.
- **Chi c'è**: c'è qualcuno se negli ultimi 3 minuti la telecamera ha visto una persona, un volto o una mano, se hai
  toccato tastiera o mouse o se YAMNet ha sentito parlare. Col visore addosso ci sei sempre. **Se dal tablet non
  arrivano immagini da 1 minuto** (spento, staccato, telecamera alla sentinella) Jarvis non sa se la stanza è vuota e
  fa come se ci fossi: niente schermi spenti, promemoria detti subito. Con la **stanza vuota** (o la sentinella accesa):
  - i promemoria e gli annunci delle altre sessioni di Claude non si dicono a nessuno: si tengono da parte;
  - appena torni Jarvis racconta in una frase i suoni importanti di quando non c'eri (antifumo, vetro, pianto,
    campanello, bussare, telefono; il cane no) e poi i promemoria: "Mentre non c'eri: hanno suonato il campanello
    alle 15:02. Promemoria: …". Con la sentinella accesa non dice niente (chi entra potrebbe non essere tu);
  - dopo `ultron_vuota_min` minuti (10; 0 = mai) spegne gli schermi, una volta sola, ma non in gioco e non con un
    video a schermo intero.
- **Telefoni sul Wi-Fi** (facoltativo): in `server/jarvis.json`, `"ultron_telefoni": [{"nome": "Marco", "ip":
  "192.168.1.50", "mac": "aa:bb:cc:dd:ee:ff"}]`, con l'indirizzo fisso (prenotazione DHCP nel router) e, se vuoi, il
  MAC (su iPhone, l'"indirizzo Wi-Fi privato" del Wi-Fi di casa, impostato su *Fisso*, non *A rotazione*). Ogni minuto
  Jarvis toglie il telefono dalla tabella ARP, lo pinga e guarda se ha risposto: un iPhone che dorme non risponde al
  ping ma all'ARP sì. Conta come "uscito" solo dopo 20 minuti che non si vede, perché un iPhone in standby sparisce per
  minuti. Così:
  - tutti fuori da 20 minuti e stanza vuota da 10: si accende la **sentinella** (`ultron_sentinella`);
  - al primo telefono che torna, si spegne solo se l'aveva accesa Ultron ("Bentornati…").
  Senza telefoni impostati questa parte non fa niente.
- **Gesti**: con Ultron la telecamera resta accesa anche coi gesti spenti, ma i gesti **comandano qualcosa solo se
  sono accesi**: un pugno appoggiato al mento non deve spegnere le luci.
- **Con la sentinella o il visore**: la sentinella ha la precedenza sulla telecamera (Ultron è per quando sei in
  casa, la sentinella per quando non ci sei); quando si spegne, Ultron riprende da sola. Col visore addosso il
  microfono del tablet resta spento, come per Jarvis.
- **Quanto costa**: 0 token a riposo, 0 per "cosa vedi?", qualche decina solo quando c'è un evento nuovo da passare a
  Claude. Sul PC: un fotogramma ogni 5 s o 4 al secondo con te davanti (~3 ms l'uno, più ~30 ms ogni 2 s) e ~1 ms
  di YAMNet al secondo. Sul tablet: come i gesti, più la codifica JPEG dei fotogrammi in più. Si scalda un po' più che
  coi soli gesti, meno che con la sentinella (niente encoder video).
- **Installazione**: niente di nuovo. Le librerie sono quelle dei gesti (`requirements-gesti.txt` in
  `server\gesti-librerie`); i tre modelli (`blaze_face_short_range.tflite`, `efficientdet_lite0.tflite`,
  `yamnet.tflite`, ~10 MB in tutto) si scaricano al primo uso dallo storage di MediaPipe, oppure si mettono a mano
  nella stessa cartella. **Serve l'app del tablet 1.15.0** (fotogramma ogni 5 s e ritmo del volto); con la 1.14.0
  Ultron funziona lo stesso, ma vede solo quando qualcosa si muove.
- **API**: pannello `GET/POST /api/ultron` (`{"attiva"}`), `GET /api/ultron/fotogramma` (solo da questo PC);
  Jarvis `GET/POST /jarvis/ultron` (pannello di Jarvis: stato, riassunto, ultimi eventi; accendi/spegni senza voce),
  `POST /jarvis/ultron/stato`, `/jarvis/ultron/vista`, `/jarvis/interno/ambiente`; nel flusso del tablet
  `sentinella.gesti` con `ultron` e `ogni_ms`; nella risposta a `/api/gesti/fotogramma` `ritmo_ms`.
- **Provato**: `tests/test_jarvis_ultron.py` (28 test), senza tablet, modelli né Windows:
  - comandi a voce, compresi quelli che non devono scattare;
  - Stanza: sguardo, suoni con soglie e pause, presenza, nota per Claude, riassunto;
  - telefoni con una prova finta;
  - udito con un processo finto, pezzi da un secondo, silenzio e voce di Jarvis scartati;
  - gesti con Ultron: richieste a MediaPipe, riassunti, ritmo, gesti che non comandano;
  - ascolto senza parola chiave nel ciclo di ascolto vero con modelli finti: guardando sì, girato no, guardando
    solo all'inizio no;
  - regole ogni 5 s: schermi, promemoria tenuti, sentinella accesa e spenta, niente schermi spenti in gioco;
  - (2026-12-05) antifumo solo se dura, stanza "cieca" non vuota, racconto al ritorno, promemoria fermi con la
    sentinella, sguardo spento in gioco e in compagnia, Stanza usata da più thread insieme, interruttore del pannello.
- **Provato sul PC vero il 2026-12-05** (MediaPipe 1.2.3, Python 3.11, modelli scaricati da soli al primo uso):
  - *vista*: volto dritto `fronte` 0,85-0,98, viso girato (simulato) 0,54, mezzo viso 0,75; persona trovata con
    0,88-0,98; immagine nera niente. Tempi: ~20 ms a fotogramma con mano e volti, ~55 ms con persone e animali (ogni
    2 s). La rotazione del tablet va rispettata: con quella sbagliata il volto non si trova;
  - *catena del pannello* (`Gesti` col riconoscitore vero → `Stanza`): con un volto fermo davanti "mi guardi" resta
    vero di continuo e diventa falso appena il volto sparisce. Prima della correzione (validità 0,8 s) era falso per
    più di metà del tempo: l'ascolto senza "Hey Jarvis" sarebbe partito a singhiozzo;
  - *udito* (YAMNet, 1-3 ms a pezzo): voce sintetica di Windows "Speech" 0,97-0,99; bip antifumo a 3,1 kHz
    "Smoke detector" 0,26-0,67 (e "Beep" 0,8); squillo di telefono classico "Telephone" 0,99 (anche "Alarm" 0,94, che
    non conta per l'antifumo); rumore leggero solo "White noise". Con `Orecchio` + `Udito` veri: 3 s di allarme
    nessun avviso, allarme continuo avviso. Un campanello e un bussare **sintetici** non sono stati riconosciuti
    (escono "Music" e "Tick"): vanno provati con quelli veri di casa.
- **Dal vero col tablet** (2026-12-05, app 1.15.0 installata, pannello e Jarvis riavviati): accesa e spenta
  dall'interruttore del pannello di Jarvis; il tablet manda ~9 fotogrammi al secondo (17 ms l'uno sul PC), il
  riassunto dice "Davanti al tablet vedo una persona. Usi il PC in questo momento.", l'udito parte ("in ascolto") e
  allo spegnimento si chiudono riconoscitore e udito.
- **Non provato**:
  - la voce vera: "attiva modalità Ultron" detto, l'ascolto guardando il tablet, i suoni veri di casa;
  - le soglie di `fronte` e dei suoni, che vanno regolate dal vero: il registro di Jarvis scrive `ultron: sentito …`
    con i punteggi e `ultron: frase scartata, guardavi il tablet solo il …%`;
  - l'APK 1.15.0 va ricostruito sul PC (`python android/costruisci.py`).

## Configurazione guidata e cervello locale per tutti (2026-12-05)
Richiesta dell'utente: "fai sì che chiunque possa installarlo e configurarlo creando un pannello facile da configurare
anche per usare un modello locale come facciamo noi".
- **Installazione**: doppio clic su `installa.cmd` (avvia `installa.ps1` con `-ExecutionPolicy Bypass`: niente
  "Esegui con PowerShell" bloccato dai criteri). Se Python manca propone `winget install Python.Python.3.12` e rilegge
  il PATH. Le domande sulle parti facoltative si saltano con Invio (o tutte con `-SoloBase`): si fanno dopo dalla
  configurazione guidata. Alla fine si apre la configurazione guidata.
- **Configurazione guidata**: `web/configura.html`, indirizzo `/configura#<chiave del PC>`, collegamento
  **Pannello PC - Configurazione** sul Desktop e nel menu Start (`pannello.py --collegamenti`), link 🧭 in alto nelle
  impostazioni. Solo dal PC con la chiave delle impostazioni (livello "pc"). Cinque passi con le luci (verde = c'è,
  rossa = manca, grigia = facoltativo) e un pulsante per ogni cosa che manca: Python e psutil, avvio con Windows
  (attività "Pannello PC"), Afterburner/RivaTuner, tablet (abbinamento di 10 minuti, link all'APK), Jarvis (librerie
  ~3 GB, Claude Code con l'installatore ufficiale `irm https://claude.ai/install.ps1 | iex` e `claude auth login` in
  una finestra di PowerShell, "Prova la voce"), cervello locale, extra (Alexa con la logica del Python 3.12, gesti in
  `server/gesti-librerie`, Apollo).
- **Come è fatta** (`server/configura.py`): `controlli()` legge lo stato (`claude auth status` per l'accesso, solo
  "connesso" e abbonamento, niente email); le installazioni sono le stesse di `installa.ps1` e girano in sottofondo
  (`Lavoro`: testo, byte, ultime righe di pip), una per tipo alla volta. La pagina le segue ogni secondo
  (`GET /api/pc/configura/lavori`) e si può chiudere. Indirizzi: `GET /api/pc/configura`, `POST
  /api/pc/configura/installa {cosa: base|avvio|jarvis|casa|gesti|llama}`, `.../modello` (impostazioni),
  `.../modello/scarica {id | link}`, `.../modello/importa` (finestra "Apri" per un .gguf già sul PC: collegamento
  fisso, niente copia), `.../modello/avvia|ferma|prova`, `.../claude {azione: installa|accedi}`. Finita l'installazione
  di Jarvis il pannello avvia il suo custode senza bisogno di riavviarsi.
- **Cervello locale** (`server/modello_locale.py`, impostazioni in `server/modello-locale.json`, fuori da git; lo usano
  sia il pannello sia Jarvis: `jarvis/llm_locale.py` e `jarvis/emergenza.py` non hanno più indirizzo, nome del modello
  e cartella scritti dentro). Quattro modi:
  - *nessuno*;
  - *cartella con script*: `start-server.ps1 [-Mode profilo]` / `stop-server.ps1`, il profilo è `modello_emergenza`
    di Jarvis. È il nostro (`C:\Users\<utente>\llm`) e si sceglie da solo se la cartella c'è: **da noi non cambia
    niente**;
  - *lo installa il pannello*: llama.cpp ufficiale di ggml-org in `server/llm/bin` (CUDA 13.5 con driver 580+, se no
    12.4, con il suo `cudart`; Vulkan per AMD/Intel; CPU) e il modello GGUF da Hugging Face in `server/llm/modelli`,
    con avanzamento e ripresa se si interrompe. Il rilascio "latest" di llama.cpp non va bene (il 2026-12-04 era
    `v1.1.1`, senza build): si prende il primo degli ultimi 10 che ha i file per Windows. llama-server con le stesse
    opzioni del nostro `start-server.ps1` (porta 8099, alias `worker`, `--jinja --reasoning off`, cache q8_0, `-ngl 99
    -fa on`, `-ngl 0` per la build CPU), contesto da 8K a 64K;
  - *ho già un server*: indirizzo e nome del modello di un server acceso da altri (Ollama, llama-server…). Deve parlare
    l'API di Anthropic (`/v1/messages`), perché in emergenza Jarvis usa Claude Code puntato lì: "Prova" lo controlla.
- **Modelli consigliati** (file e dimensioni verificati su Hugging Face il 2026-12-05), con l'etichetta "consigliato" sul
  più grande che entra nella scheda video (da `nvidia-smi`, con 32K di contesto): Qwen3 4B Instruct Q4_K_M (2,3 GB,
  anche senza scheda), Qwen3 8B Q4_K_M (4,7 GB, 8 GB), **Qwen3.8 27B GSQ IQ3_XXS** (9,4 GB, 12 GB: il nostro), Qwen3.8
  27B IQ4_XS (13,4 GB, 16 GB), Qwen3.8 27B Q4_K_XL (16,4 GB, 24 GB). Oppure un link di Hugging Face a qualsiasi .gguf.
- "Jarvis lo usa: Quando serve / Sempre / Mai" nella pagina è l'impostazione `emergenza` di Jarvis.
- **Ogni PC è diverso** (stesso giorno, "pensa anche a cosa la gente potrebbe avere di diverso nella loro configurazione
  per adattare i settings"). `server/rileva.py` legge, senza amministratore, cosa c'è su questo PC e la pagina lo mostra
  in alto ("Cosa ho trovato su questo PC"); ogni passo parte da lì:
  - *scheda video*: NVIDIA da `nvidia-smi`, AMD e Intel dal registro (`HardwareInformation.qwMemorySize` nella classe
    delle schede video: `Win32_VideoController` si ferma a 4 GB; le schede virtuali di Apollo, Virtual Desktop e Meta
    non hanno memoria e restano fuori). llama.cpp: CUDA per NVIDIA, Vulkan per AMD e Intel dedicate (2 GB o più),
    CPU senza scheda dedicata, sempre cambiabile a mano. Senza scheda dedicata i modelli si misurano sulla RAM e si
    consiglia il 4B (un 27B sul processore scrive una parola al secondo);
  - *sensori*, dai dati veri del pannello: cosa arriva al tablet e cosa manca con il rimedio (Afterburner spento o
    senza "Temperatura CPU", scheda non NVIDIA senza Afterburner, RivaTuner che non misura);
  - *Python* del pannello (Store, python.org, Anaconda) e gli altri del lanciatore `py`; per Alexa senza Python 3.12
    c'è "Installa Python 3.12" (winget in una finestra);
  - *Windows*: lingua (pannello e Jarvis parlano italiano: lo si dice se Windows è in un'altra lingua) e Desktop vero
    (anche in OneDrive o con il nome tradotto); *cartelle* con spazi, accenti o apostrofi (gestiti: l'accesso a Claude
    raddoppia l'apostrofo per PowerShell) o in OneDrive (sconsigliato per i modelli);
  - *rete*: un profilo "Pubblico" blocca il tablet e la pagina dice come metterlo "Privato";
  - *porte*: 47800, 47802 o 8099 prese da un altro programma. Il cervello locale gestito sceglie da solo una porta
    libera tra 8100 e 8199 (`"porta"` in `modello-locale.json`); la cartella con script resta sulla 8099;
  - *tablet*: collegato via USB (`adb reverse`, 127.0.0.1) o in Wi-Fi (IP); il limite di carica e lo schermo che segue
    il PC sono "facoltativi" e la pagina spiega che servono root e adb: senza, il resto funziona. **Non ho un tablet**
    nasconde il passo e mette microfono e casse di Jarvis sul PC;
  - *Jarvis*: microfono e casse (tablet o un dispositivo del PC per nome, da `/jarvis/dispositivi`), cartella di
    lavoro (vuota = la cartella del progetto; "La mia cartella utente"); **senza abbonamento Claude**: "Solo cervello
    locale" mette `emergenza` a `sempre` e l'accesso a Claude non conta più come mancante (Claude Code serve
    comunque: è gratis);
  - *extra* che non servono a tutti (Alexa, gesti, Apollo, Quest, iPhone): **Non mi serve** li nasconde
    (`configura_nascosti` in `config.json`) e non contano più come mancanti.
  Le impostazioni di Jarvis passano dal pannello (`POST /api/pc/configura/jarvis`, solo emergenza, profilo, microfono,
  casse e cartella di lavoro): a Jarvis acceso gliele manda con la chiave del pannello, a Jarvis spento le scrive in
  `jarvis.json`, che legge all'avvio.
- **Provato**: `tests/test_configura.py` (19 prove; le 6 dei PC diversi: marche e scheda da usare, AMD/solo CPU/scelta a
  mano con i modelli giusti per memoria e RAM, porta presa da Steam, sensori spiegati, tipi di Python, "Non mi serve" e
  impostazioni di Jarvis a Jarvis spento. Le altre: impostazioni e modo automatico, Jarvis che segue le impostazioni,
  catalogo per 0/8/12/16/24 GB, scelta della build sui nomi veri di b13019, link di Hugging Face, scaricamento ripreso
  da un server finto, estrazione di llama.cpp, comando e avvio, prova con un finto `/v1/messages`, lavori, indirizzi del
  pannello) e tutti gli altri test; la pagina nel browser (luci, pulsanti, catalogo con il 27B consigliato sulla RTX
  3080 Ti, errore di un server esterno spento, "Cosa ho trovato" con i sensori veri, "Non mi serve"); `llama-server` b12633 accetta tutte le opzioni generate
  (arriva al caricamento del modello). **Non provato**: scaricare davvero llama.cpp e un modello dalla pagina,
  l'installazione delle librerie dalla pagina, `installa.cmd` su un PC senza Python, un PC con scheda AMD o Intel o
  senza scheda video (provata solo la logica, con dati finti), la scelta di microfono e casse dalla pagina con Jarvis vero.

## Abbinamento automatico (APK generico, dal 2026-11-15)
- `python android/costruisci.py --generico` crea in `android/build-generico/` un APK senza IP né chiave: è quello
  pubblicato nelle Release per chiunque. La build personale (`costruisci.py` senza opzioni) resta com'era.
- Il tablet non abbinato cerca il PC ogni 3 s: `GET http://127.0.0.1:47800/api/abbina` (USB con `adb reverse`) e
  broadcast UDP `PANNELLO-PC?` sulla porta 47801. Il server risponde con porta, nome del PC e app di Apollo; la
  chiave del pannello solo con l'abbinamento aperto: 10 minuti all'avvio finché nessun tablet si è mai collegato
  (`"abbinato"` in `config.json`), oppure 10 minuti dal pulsante **📲 Abbina un tablet** nelle impostazioni.
- Un tablet già abbinato che non trova il PC per tre giri di indirizzi lo ricerca in rete (IP cambiato) con la
  chiave che ha già.
- **Consenso per il Wi-Fi (2026-12-06).** Prima, ad abbinamento aperto, la chiave andava a *qualsiasi* dispositivo
  della rete che mandasse `PANNELLO-PC?`, e la chiave del tablet apre anche Jarvis (app iPhone, visore). Ora:
  - col cavo USB (`/api/abbina`, solo da 127.0.0.1) niente cambia: la chiave arriva da sola;
  - in Wi-Fi chi chiede diventa una richiesta (`Abbinamento.chiede_rete`) che compare nelle impostazioni e al passo 2
    della configurazione guidata: "Un tablet (192.168.1.23 · nome dal router) chiede di collegarsi", **Consenti** /
    **Rifiuta** (`POST /api/pc/abbina/consenti {ip, ok}`, solo dal PC). Il tablet riprova ogni 3 s e al giro dopo il
    Consenti riceve la chiave (`Abbinamento.risposta_rete`). Con più richieste insieme la pagina avvisa di usare il
    cavo nel dubbio;
  - una richiesta sparisce se il dispositivo smette di chiedere per 20 s; un consenso vale 3 minuti; al massimo 8
    richieste; un rifiuto vale fino alla chiusura dell'abbinamento; aprire o chiudere l'abbinamento le azzera;
  - l'app del tablet **non cambia** (già oggi senza chiave nella risposta riprova). Prove: `tests/test_abbinamento.py`.
  Idea dall'abbinamento con codice di Homedroid (GPL-3.0), riscritta da zero. **Non provato** con il tablet vero in
  Wi-Fi: la prima volta guarda che la richiesta compaia e che dopo Consenti il pannello parta.
- **Wi-Fi in HTTPS con certificato fissato (2026-12-06, app 1.16.0, idea da PhoneBox).** Fino a qui in Wi-Fi il tablet usava
  `http://IP:47800/?t=CHIAVE` e la chiave arrivava nella risposta UDP: chi ascoltava la rete di casa la leggeva, e
  con quella chiave apre anche Jarvis (che lavora sul PC con Claude Code). Ora, con l'HTTPS attivo (pacchetto
  `cryptography`, lo stesso certificato del visore, `xr_https.py`):
  - il tablet fissa l'**impronta** della chiave pubblica del certificato (SHA-256 della SubjectPublicKeyInfo) e accetta
    solo quella: WebView (`onReceivedSslError`), connessioni native e clip della sentinella (`Sicurezza.java`). La
    chiave privata resta la stessa quando il certificato si rifà per un IP nuovo, quindi l'impronta non cambia;
  - il pannello del tablet in Wi-Fi è `https://IP:443/?t=…&tablet=1` (o la 47443); Jarvis passa dall'inoltro
    `/jarvis/*` del pannello (`web/jarvis.js`) e, per microfono e voce nativi, dalla **47803** in HTTPS (stesse API
    della 47802, `avvia_tls` in `jarvis/principale.py`). Col cavo USB resta tutto in http su 127.0.0.1;
  - la risposta UDP non porta più la chiave, solo `https` (porta) e `impronta`. Tablet nuovo: si collega in TLS con
    quell'impronta, sceglie un nonce e chiede (`POST /api/abbina/rete {nonce, nome}`); tablet e PC mostrano lo stesso
    **codice di 6 cifre** (`xr_https.codice_controllo`: SHA-256 di impronta e nonce). Si consente solo se i codici
    coincidono (le impostazioni rimandano il codice visto: `POST /api/pc/abbina/consenti {ip, ok, codice}`); la
    chiave arriva sulla stessa connessione fissata (`GET /api/abbina/rete?id=…`, una volta sola). Chi si mettesse in
    mezzo con un altro certificato farebbe comparire sul tablet un codice diverso;
  - tablet **già abbinato** senza impronta (o con un'impronta cambiata): il PC prova di conoscere la sua chiave con un
    HMAC (`GET /api/abbina/conferma?n=…`, `xr_https.firma_conferma`) e allora l'impronta si fissa, senza riabbinare
    e senza che la chiave viaggi. Lo fa da solo all'avvio dell'app. Col cavo USB l'impronta arriva insieme alla chiave;
  - un tablet che ha un'impronta non torna mai in chiaro (una risposta UDP senza HTTPS la ignora). APK personale
    (`costruisci.py`) fatto su un PC con il certificato: dentro c'è l'impronta e niente indirizzo in chiaro;
  - senza HTTPS (manca `cryptography`) resta il giro di prima: Consenti e chiave in UDP.
  Prove: `tests/test_abbinamento_https.py` (anche fuori da Windows; con `javac` e `ANDROID_JAR` controlla che
  `Sicurezza.java` calcoli codice e firma come il PC e che rifiuti un certificato diverso). **Non provato** con il
  tablet vero: la prima volta in Wi-Fi guarda che il codice compaia uguale su tablet e PC e che il pannello parta.
  Resta in chiaro l'app iPhone a casa (`http://IP:47802`): da fare con lo stesso schema.
- **🔑 Nuova chiave (2026-12-06).** Pulsante in alto nelle impostazioni (`POST /api/pc/chiave/nuova`, solo dal PC,
  `nuova_chiave` in `pannello.py`): cambia `token` in `config.json`, rimette `"abbinato": false` e apre l'abbinamento
  per 10 minuti. La chiave vecchia non apre più pannello né Jarvis (Jarvis rilegge `config.json` quando cambia), e i
  collegamenti lunghi aperti con quella si chiudono: flusso del pannello, eventi, altoparlante e microfono di Jarvis
  (`chiave_vale`, controllo ogni 5 s). Il tablet, quando il PC gli risponde 401 su un canale che non si può falsare
  (cavo USB o HTTPS fissato), non lo prende per "PC giù": scarta la chiave e gli indirizzi che la contengono
  (`chiave_rifiutata`, mai più usata, anche se scritta nell'APK personale), tiene l'impronta e si riabbina (col cavo
  da solo, in Wi-Fi col codice). Visore e app iPhone vanno ricollegati a mano. La chiave delle impostazioni
  (`token_pc`) non cambia. Prove: `test_nuova_chiave`, `test_jarvis_rilegge_la_chiave`.
- `installa.ps1` (senza amministratore): dipendenze, attività pianificata `Pannello PC`, collegamenti alle
  impostazioni (`pannello.py --collegamenti`) e primo avvio.

## Lingue delle pagine (2026-12-06)
- `web/lingue.js` cerca le frasi con gli spazi uniti: i paragrafi che nell'HTML vanno a capo ("trova\n      questo PC")
  restavano in italiano anche se tradotti (13 nelle pagine). Tradotti anche i testi fissi che mancavano (pulsanti
  del tablet come Sospendi/Spegni/Salva, sentinella, impostazioni, configurazione) e le frasi che mancavano solo in
  spagnolo o in inglese.
- `tests/test_lingue.py`: ogni frase tradotta c'è in tutte le lingue con gli stessi `{0}`; ogni testo fisso di
  index/impostazioni/configura/xr ha la traduzione (nomi e comandi uguali ovunque stanno in `UGUALI`). Una frase
  nuova nell'HTML va tradotta nello stesso cambiamento, in tutte e sei le lingue. Le frasi scritte dal JavaScript
  non sono controllate. Idea dai controlli delle traduzioni di Homedroid.

## Quota di Claude e passaggio anticipato al cervello locale (2026-12-06, idea da PhoneBox)
- `server/jarvis/quota.py` legge la quota dell'abbonamento come `/usage` di Claude Code: `GET
  https://api.anthropic.com/api/oauth/usage` (intestazione `anthropic-beta: oauth-2025-04-20`) con il token che Claude
  Code ha salvato in `%USERPROFILE%\.claude\.credentials.json` (o in `CLAUDE_CONFIG_DIR`). Non consuma token del
  modello e non manda nient'altro. Il token si legge soltanto: scaduto o rifiutato (401) non si manda, si aspetta che
  Claude Code lo rinnovi (il file cambia). L'endpoint non è documentato: se la risposta non si capisce resta l'ultima
  lettura e il passaggio di sempre sull'errore di Claude (`emergenza.LIMITE`).
- Una lettura ogni 3 minuti, poi 2, 4, 8 fino a 15 minuti dopo gli errori, e tutto il `Retry-After` di un 429. Il
  momento della lettura dopo e l'ultima lettura stanno in `jarvis-dati/quota-claude.json`: un riavvio non anticipa.
  Due formati di risposta: `limits` (`session`, `weekly_all`, `weekly_scoped` con `percent`) e quello vecchio
  (`five_hour`, `seven_day` con `utilization`). Mai letture in modalità privata o con `quota_claude` spento.
- `emergenza.py`: con `emergenza` su auto, se la sessione di 5 ore o il limite settimanale arrivano a `soglia_quota`
  (90% di partenza; 80, 95 o "mai" nelle impostazioni) Jarvis passa al cervello locale e lo dice ("La sessione di 5
  ore di Claude è al 91%, si azzera alle 18:40: passo al cervello locale…"). Torna a Claude quando la quota scende 5
  punti sotto la soglia o si azzera. Il limite settimanale del solo Opus non conta (Jarvis può usare Sonnet e Haiku).
  Mentre giochi si rimanda, come le altre emergenze. Una lettura più vecchia di 20 minuti non decide nulla.
- Si vede: sul tablet, nel pannello di Jarvis, un chip `CLAUDE 5H 42% · SETT 61%` (verde lontano dalla soglia, rosso
  alla soglia; il dettaglio col dito sopra), con interruttore e soglia nel gruppo Emergenza; nelle impostazioni sul
  PC, sotto lo stato di Jarvis, la riga con percentuali, orari di azzeramento ed età della lettura, più i pulsanti
  della soglia. La quota c'è anche in `/jarvis/stato` e `/jarvis/sistemi` (app iPhone).
- Prove: `tests/test_jarvis_quota.py` (finto api.anthropic.com in locale: due formati, attese, 429, token scaduto o
  rifiutato, privata, soglia, isteresi, partita in corso). **Non provato** col servizio vero: guarda in
  `jarvis.log` la prima lettura ("quota Claude: …" compare solo se c'è un errore) e la riga nelle impostazioni.

## Jarvis: ascolto, luci di Alexa e telefono (2026-12-07)
Richiesta dell'utente (dettata a Jarvis): "mentre parlo lui smette di ascoltare per cominciare ad elaborare e perde
dei pezzi", "l'integrazione con Alexa non funziona al meglio, non mi ha spento le luci", "quando scrivo dal telefono
il tablet non deve parlare".
- **Luci comandate direttamente.** Nel registro: "spegni tutte le luci" -> Jarvis "Fatto." e le luci accese. Il comando
  scritto all'Echo (`Alexa.TextCommand`) arriva senza errori ma con le luci di casa non fa niente (come le frasi delle
  routine, 2026-11-30). Ora `Casa.esegui` prova, dopo le routine con lo stesso nome e prima del testo, il comando
  diretto agli apparecchi, come fa l'app Alexa: GraphQL di alexa.amazon.it, `listEndpoints` (nomi, tipo, acceso/spento,
  raggiungibile) e `setEndpointFeatures` (`power` turnOn/turnOff, `brightness` setBrightness), in `_Alexa.m_apparecchi`
  e `m_imposta` (anche nel processo a parte del Python 3.12). Le luci dell'utente sono interruttori meross per zona
  (Salone, Cucina, Isola, Pensili, Centrale, Ingresso, Perimetro), più Luci Led, TV Backlight e due prese "luce di
  Natale". `piano_diretto` capisce "spegni tutte le luci" / "spegni le luci" (luci, interruttori e prese con
  "luce/lamp/led" nel nome, solo quelle raggiungibili), "spegni le luci del salone", "accendi salone e cucina",
  "soggiorno" = salone, "luce di natale" (= 1 e 2) / "luce di natale 2", "X al 40 per cento" (solo se ha la
  luminosità). Nomi doppi (cinque "TV") e lavatrici, asciugatrici, aspirapolvere restano ad Alexa come testo.
  Dopo il comando si aspettano 2 s e si **rilegge lo stato**: Jarvis dice cosa è cambiato davvero ("Spento: Salone.",
  "Spente tutte: 7 luci.", "Non ha risposto: Isola."); se non cambia niente è un errore, non "Fatto". Con il testo
  all'Echo dice "L'ho chiesto ad Alexa, ma da qui non vedo se l'ha fatto". Lo strumento `casa()` della voce riporta
  lo stesso esito (persona.md). Elenco degli apparecchi tenuto 5 minuti.
- **Tablet in Wi-Fi senza Alexa né sentinella.** Il server HTTPS (dal 2026-12-06 il tablet passa da lì) non riceveva
  `sentinella`, `gesti` e `casa` dal server principale: `'ServerUnico' object has no attribute 'sentinella'` ogni
  20 s nel registro, e i pulsanti di casa dal tablet in Wi-Fi fallivano. Ora `avvia_https_xr` li copia tutti.
- **Ascolto più paziente.** `pausa` 1,4 -> 1,8 s (anche per chi l'aveva salvata: ritocco "2026-12-07"). Se la
  trascrizione anticipata finisce a metà (ultima parola "e", "che", "perché", "quindi"… o una virgola, `frase_sospesa`)
  si aspetta altri `pausa_sospesa` (1,2 s). Prima di mandare la frase si aspetta mezzo secondo per vedere se riprendi
  a parlare (non per le domande già complete). La risposta non comincia mentre stai parlando (al massimo 8 s di
  attesa) e, se riprendi a parlare entro 10 s, la risposta non ancora detta si butta e Claude riceve la frase intera
  ("continua a parlare: riparto con la frase intera"), anche quando Claude aveva già finito di scriverla.
- **Dal telefono il tablet tace.** `/jarvis/scrivi`, `/jarvis/tocca`, `/jarvis/risposta`… parlano solo se la
  richiesta viene dal PC, dal tablet o dal visore (gli indirizzi che hanno aperto altoparlante o microfono di Jarvis,
  `Gestore.da_casa`); il pannello inoltra l'indirizzo vero in `X-Jarvis-Da` (creduto solo se arriva dal PC stesso).
  Da qualunque altro dispositivo la risposta si legge solo sul telefono. L'opzione "Parla anche dal tablet a casa"
  dell'app per iPhone vale solo con `"telefono_parla": true` in `jarvis.json`.
- Provato: `tests/test_casa.py` (comando diretto con apparecchi finti: tutte, per nome, con numero, nomi doppi,
  apparecchio che non risponde), `tests/test_jarvis_remoto.py` (origine delle richieste, frase sospesa), suite intera
  (falliscono solo `test_abbinamento_https`, stack overflow, e `test_jarvis_quota` vicino a mezzanotte, come prima).
  **Dal vero**: lettura degli apparecchi e dello stato dall'account Amazon; un `turnOff` accettato da Amazon su
  "Perimetro", che era già spento (di notte non si accendono luci per prova). **Non provato**: una luce che cambia
  davvero stato, l'ascolto nuovo con la voce vera, una richiesta dal telefono dopo il riavvio (il tablet si era
  scollegato da Jarvis alle 23:05, prima del riavvio).
- **"Le API Meta di oggi pomeriggio"**: nel progetto, nei rami, su GitHub e nei registri non c'era traccia di un
  lavoro su Meta (il PC era spento fino alle 19:10). Era Muse: integrato nella sezione qui sotto.

## Muse di Meta e Jarvis che impara dai suoi errori (2026-12-07, notte)
Richiesta dell'utente: "integra tutti e tre i punti" (Muse come riserva, lavori leggeri, seconda opinione) e "fai sì
che Jarvis si auto migliori ogni volta che interagisce e cresca dai suoi errori e dalle mie domande".
- **Muse sospeso** (2026-12-08, l'utente: "l'API key di Meta comporta pagamenti aggiuntivi"): `"muse": false`
  predefinito e in `jarvis.json`, quindi nessuna chiamata a Meta anche con una chiave. Il codice resta, si riaccende
  dall'interruttore "Usa Muse". Le lezioni restano attive e usano Haiku. Idea dell'utente da valutare: usare le
  funzioni dell'app Muse/Meta AI con il suo account invece dell'API a pagamento (non c'è un'API pubblica per gli
  account personali).
- **Muse** (`server/jarvis/muse.py`, Meta Model API, https://dev.meta.ai): compatibile con OpenAI
  (`POST https://api.meta.ai/v1/chat/completions`, `Authorization: Bearer`) e con il formato Anthropic. Chiave:
  impostazioni di Jarvis > **Muse di Meta** (campo nascosto; va in `server/jarvis-dati/muse.json`, fuori da git) o
  la variabile `MODEL_API_KEY`. Senza chiave, o in modalità privata, tutto resta come prima. Modelli in `jarvis.json`:
  `muse_modello` (`muse-spark-1.3`) e `muse_leggero` (`muse-ember-1.0`, il più economico). `muse_contributor`
  (spento): prezzi più bassi in cambio del permesso a Meta di allenarsi sui testi; le immagini vanno sempre al
  modello Standard. Prezzi a fine 2026 (per milione di token): Spark 1,25 $ in entrata / 4,25 $ in uscita,
  Ember 0,10 / 0,50.
  1. **Riserva** (`muse_riserva`): quota di Claude oltre la soglia o Claude fuori dai limiti, con Internet → Muse
     Spark invece del modello locale (`emergenza.EsecutoreMuse` / `CervelloMuse`: lo stesso Claude Code del cervello
     locale con `ANTHROPIC_BASE_URL=https://api.meta.ai`, strumenti, guardia e schermo uguali). Non usa la scheda
     video: va anche mentre giochi, senza aspettare la fine della partita. Voce edge-tts (Internet c'è). Senza
     Internet si passa al modello locale come prima, e si torna a Muse quando torna; in modalità privata o con
     "Emergenza: sempre" mai Muse.
  2. **Lavori leggeri** (`muse_leggeri`): estrazione dei fatti della memoria, lezioni, riassunto per la voce che
     riparte, frasi di aggiornamento quando il worker locale è spento → Muse Ember invece di Haiku (meno quota di
     Claude). Se Muse non risponde, Haiku come prima.
  3. **Seconda opinione**: strumento `seconda_opinione(domanda, guarda_schermo)` della voce (Muse Spark, con uno
     screenshot dello schermo principale se serve; la voce dice che la risposta è di Muse). "Cosa vedi?" di Ultron
     senza un modello locale che vede (o mentre giochi) manda la foto a Muse (`muse_vista`).
- **Lezioni** (`server/jarvis/lezioni.py`, `server/jarvis-dati/lezioni.json`): la memoria ricorda chi è l'utente,
  le lezioni come Jarvis deve comportarsi. Segnali raccolti senza modelli: correzioni dell'utente ("no", "non hai
  capito", "ti ho detto", "non mi hai spento le luci"…), interruzioni mentre parla, risposta cominciata mentre
  l'utente non aveva finito, comandi di casa non riusciti, errori di Claude. Con un segnale (e ogni 12 scambi, per
  le domande frequenti) un modello leggero (Muse Ember, Haiku o il locale in emergenza; niente durante il gioco né
  in privata) rilegge gli ultimi 6 scambi e le ultime 20 domande e scrive fino a 3 lezioni, rafforza quelle
  confermate e toglie quelle smentite (non quelle dette dall'utente). Ogni lezione passa dallo scanner
  (`sicurezza.py`): gli ordini pericolosi vanno in quarantena e non entrano mai nei prompt. Le 25 più confermate
  entrano nei prompt di voce, esecutore e cervello locale (`memoria.ALTRI_BLOCCHI`), quelle nuove già dalla
  richiesta dopo (`_contesto_richiesta`). La voce ha `impara(lezione)` e `dimentica_lezione(numero)` (persona.md,
  "Imparare dagli errori"); "cosa hai imparato?" lo dice Jarvis da solo; nelle impostazioni: elenco con ✕ e
  "Svuota" (`POST /jarvis/lezioni`).
- Provato: `tests/test_jarvis_muse_lezioni.py` (Muse con un finto api.meta.ai: chiave, modelli, contributor mai
  con le immagini, ripiego senza i campi del ragionamento, chiave sbagliata; riserva Muse/locale/Muse/Claude e mai
  in privata; lezioni da una correzione, rafforzate, superate, quarantena, domande frequenti, rilette dal file);
  suite intera come prima; Jarvis riavviato, `/jarvis/lezioni` e `/jarvis/muse` rispondono attraverso il pannello.
  **Non provato**: l'API vera di Meta (manca la chiave), Claude Code puntato a Muse, una riflessione con il modello
  vero.

## Diario, identità, memoria da un'altra AI e pronuncia di Piper (2026-12-10, idee da rayban-claude)
Richiesta dell'utente: analizzare https://github.com/martucc/rayban-claude (Claude negli occhiali Ray-Ban Meta, MIT)
e portare in Jarvis le idee utili; scelte le prime tre. Codice riscritto, non copiato; la fonte è citata in testa ai
moduli.
- **Diario e identità** (`server/jarvis/diario.py`, `server/jarvis-dati/diario.json`, interruttore `diario`, da
  `Mind.kt`). La memoria ricorda chi è l'utente, le lezioni come comportarsi; il diario cosa avete fatto insieme e
  l'identità il rapporto. Una conversazione finisce dopo 10 minuti senza scambi (o a 20 scambi): un modello
  leggero (`_estrai`: Muse Ember, Haiku o il locale in emergenza; niente durante il gioco né in privata) scrive una
  riga di diario e una parola sull'umore. Appena ci sono 3 righe, e poi ogni 3 giorni con almeno 3 righe nuove,
  Jarvis riscrive in prima persona chi è diventato con l'utente (massimo 150 parole) partendo dalla versione di
  prima, dai fatti, dalle lezioni e dalle ultime 30 righe; si tengono 20 versioni. Righe e identità passano dallo
  scanner (`sicurezza.sospetto`, rigido): se sembrano ordini o contengono credenziali si buttano (in rayban-claude
  questo controllo non c'è). Identità e ultime 5 righe entrano solo nei prompt di voce e cervello locale
  (`memoria.SOLO_VOCE`; `componi(..., voce=False)` per l'esecutore, che lavora e non chiacchiera), alla partenza del
  processo. Il buongiorno aggiunge le righe di ieri. Nella scheda Memoria: identità con "↶ Versione prima", diario
  con ✕ e "Svuota il diario" (`POST /jarvis/memoria` con `identita_indietro`, `togli_diario`, `azzera_diario`).
  La conversazione in corso vive solo in memoria: se Jarvis si riavvia prima della pausa, quella riga si perde.
- **Memoria da un'altra AI** (`memoria.importa`, da `Mind.importFrom`). Nella scheda Memoria, "Importa da un'altra
  AI": si copia la domanda (`memoria.DOMANDA_ALTRA_AI`, pensata per il PC: dispositivi, programmi, giochi) in
  ChatGPT, Gemini o Copilot e si incolla la risposta. Il PC la legge in sottofondo (`importa_memoria`, stato in
  `GET /jarvis/memoria` → `importazione`, la pagina ricontrolla ogni 3 s): a pezzi di 8.000 caratteri a righe
  intere, al massimo 30.000 caratteri (le richieste al server stanno sotto i 64 KB) e 40 fatti, così un import
  lungo non spinge fuori la memoria (massimo 80). Le credenziali si oscurano prima di mandare il testo al modello;
  ogni fatto passa dallo scanner rigido come quelli automatici (ordini e indirizzi web in quarantena) e si vede come
  "importato da un'altra AI". Usa `_estrai_lungo` (fino a 1.500 token di risposta; va anche durante il gioco se il
  modello non è quello locale).
- **Pronuncia per Piper** (`server/jarvis/pronuncia.py`, da `Pronuncia.kt`). Piper legge le parole inglesi
  all'italiana ("ste-am"): prima della sintesi (`emergenza.SintesiLocale`) le parole del PC e dei giochi si
  riscrivono come si dicono (Steam → stìm, driver → dràiver, Windows → uìndous) e le sigle solo se scritte in
  maiuscolo (GPU → gi pi ù, PC → pi cì). edge-tts non cambia. Per aggiungere parole: `PAROLE` e `SIGLE`.
- Provato: `tests/test_jarvis_diario.py` (riga di diario da una conversazione e dopo la pausa, righe sospette o
  vuote buttate, identità che nasce dopo 3 righe e cresce dalla precedente, identità sospetta scartata, identità e
  diario solo nel prompt della voce, import con quarantena, credenziali oscurate e tetto di 40, pezzi a righe
  intere, pronuncia); `test_jarvis_extra` controlla il diario di ieri nel buongiorno; suite intera 42 ok.
  **Non provato**: Jarvis vero riavviato, la scheda Memoria nel browser, una riflessione e un import con il modello
  vero, l'ascolto di Piper con le parole nuove.

## Quanta memoria vuole un modello prima di scaricarlo (2026-12-11, idea da all-uncensored-ai)
Richiesta dell'utente: analizzare https://github.com/51bodila/all-uncensored-ai (`uai`, MIT: sceglie, installa e
regola un modello "uncensored" con Ollama) e vedere come integrarlo con SimbioDeck e il cervello locale. Codice
riscritto, non copiato; la fonte è citata in testa al modulo.
- **Misura del GGUF** (`server/misura_gguf.py`, da `uai/kv.py`). Incollando un link di Hugging Face nella
  configurazione guidata (Cervello locale > 2 · Il modello), sotto il campo compare quanto pesa il file e quanta
  memoria serve con il contesto scelto, e se ci sta nella scheda video (o nella RAM, senza scheda dedicata). Si
  leggono solo i primi MB del file (Range: 2 MB, poi 8 e 32 se il vocabolario è lungo); il peso del file arriva
  dalla stessa risposta (`Content-Range`). Dall'intestazione GGUF: strati, teste KV, lunghezza di chiavi e valori;
  i modelli ibridi (Qwen3.5 e successivi: attenzione solo ogni N strati) e gli strati a finestra scorrevole (Gemma:
  costo fisso) sono contati giusti. Cache q8_0 come `comando_gestito` (34/64 di f16). Riserve stimate: 600 MB di
  calcolo e 500 MB per il desktop; sotto mezzo GB di margine il verdetto è "al limite" e propone il contesto con cui
  si sta larghi. Senza i dati delle teste: stima dai parametri (`general.size_label`), per eccesso, e lo dice. Il
  proiettore delle immagini (mmproj) non è contato. Lo stesso testo apre il registro dello scaricamento
  (`configura.scarica_modello`); se la misura non riesce si scarica lo stesso. Indirizzo:
  `POST /api/pc/configura/modello/misura {link}` → `modello_locale.misura(repo, file)`.
- Con i nostri numeri (Qwen3.8 27B IQ3_XXS, 9,4 GB, 3080 Ti) e l'architettura ibrida dei Qwen 27B recenti il verdetto
  a 32K è "ci sta, ma al limite (con 16K stai largo)": torna con l'uso vero, che va a 32K sulla scheda da 12 GB.
  L'architettura del Qwen3.8 qui è presunta, non letta dal file vero (Hugging Face non era raggiungibile dalla
  sessione).
- **Valutato e lasciato fuori**: Ollama e il `Modelfile` di `my-ai` (il modo "gestito" con llama.cpp fa già lo stesso,
  in più con cache q8_0 e MTP); `uai me` (c'è già `memoria.py`, con estrazione e quarantena); GrokBot (apre un tunnel
  Cloudflare pubblico verso il modello: contro la privacy di Jarvis); i modelli "uncensored" nel catalogo (in
  emergenza Jarvis ha PowerShell e lo schermo: il rifiuto del modello è uno strato di sicurezza in più insieme a
  `guardia.py`, e togliere le censure di solito costa precisione con gli strumenti); l'installatore `irm | iex`.
  Dato utile dal loro elenco (punteggi del UGI Leaderboard): Gemma 4 26B-A4B originale ha NatInt 34,3 contro 26,6
  di Qwen3.8 27B. È un indice di conoscenza, non di capacità con gli strumenti: da confrontare con `prova()` sugli
  stessi comandi prima di cambiare.
- Provato: `tests/test_misura_gguf.py` (intestazione, liste saltate, file non GGUF o tagliato; cache KV di un denso,
  di un ibrido con intervallo o con lista per strato, di Gemma con finestra; lettura a pezzi da un finto Hugging
  Face con `Content-Range` e senza rileggere la seconda volta; stima dai parametri; verdetti su 12 GB, 8 GB e
  solo RAM; riga nello scaricamento e scaricamento senza misura); `test_configura` controlla l'indirizzo nuovo.
  **Non provato**: un file vero su Hugging Face, la pagina nel browser, Windows (qui i test che importano
  `pannello.py` non partono: `ctypes.windll`, come prima del cambiamento).

## Idee prese da altre repo (2026-12-11, branch `idee-da-altre-repo`)
Ricerca tra progetti simili (assistenti vocali locali, agenti per Windows, pannelli da tablet, telecamere, visori) e
le idee che valeva la pena portare qui, riscritte. Escluse quelle già prese (OpenJarvis, rayban-claude, JARVIS-VORNEX,
jarvis-fr, PhoneBox) e quelle contro i vincoli di Jarvis (tutto in casa, niente token in più).
- **Fine del turno dalla voce** (`server/jarvis/fine_turno.py`, Smart Turn v3.2 di Pipecat, BSD-2): prima la frase si
  chiudeva dopo 1,8 s di silenzio fissi. Ora a 0,32 s di silenzio (e di nuovo a 0,96 s) un modello da 8 MB giudica
  dall'intonazione se hai finito; con il riconoscimento veloce (scheda video o Parakeet) si aspetta anche il testo
  anticipato, che vince se finisce a metà ("…e"). Senza modello resta la pausa fissa. Il modello si scarica una
  volta dal pacchetto `pipecat-ai` 1.18.0 su PyPI (controllo SHA-256) in `jarvis-dati/modelli/`. Impostazioni:
  `fine_turno` (interruttore "Capisce quando hai finito"), `soglia_fine_turno` (0,8 al primo controllo).
- **Parakeet v3 sul processore** (`voce_claude.Parakeet`, onnx-asr MIT, modello NVIDIA Open Model License): quando
  la scheda video serve al gioco o al modello locale, Whisper medium impiegava ~3,5 s a frase; Parakeet TDT 0.6B v3
  int8 va decine di volte il tempo reale. `stt_cpu` = `parakeet` (nuovo predefinito, ritocco una volta), poi
  `medium` e `small`. Se onnx-asr o il modello mancano ripiega su Whisper medium. La verifica di "Hey Jarvis" prova
  Parakeet e, se non sente il nome, Whisper con il suggerimento. Il modello (~0,7 GB) si scarica da Hugging Face
  la prima volta. **Da provare** la precisione sulle frasi vere ("Che ore sono" bocciava lo small).
- **Schede di dati** (`server/jarvis/schede.py`, strumento `mcp__visore__mostra_scheda`; idea da adewaskar/jarvis,
  MIT): voce, esecutore e cervello locale mostrano tabelle, elenchi, numeri, barre e foto del PC sul tablet (nella
  chat di Jarvis) e nel visore (pannello dinamico in Jarvis XR web e nativo) invece di leggerli. Schema chiuso
  controllato sul PC, disegnato sempre come testo (niente HTML). `GET /jarvis/schede`, `POST /jarvis/scheda/chiudi`.
- **Zone della sentinella** (idea dalle zone di Frigate): nelle impostazioni del PC, sotto la sentinella, si disegnano
  sull'ultima foto zone **Ignora** (TV, tende: il movimento lì non conta) e **Allarme** (se ce n'è una, scatta solo
  un movimento che la tocca). Il tablet le riporta sulla sua griglia con la rotazione della foto
  (`Sentinella.preparaZone`; gli stessi conti in `sentinella.griglia_zone`, confrontati su 400 punti). Serve
  l'app del tablet **1.17.0** (codice 29, Sentinella.java cambiata): APK generico costruito su Windows il 2026-12-12,
  firmato con la stessa chiave della v1.16.0, pubblicato nella release v1.17.0.
- **Proposte dalle abitudini** (`server/abitudini.py`; idea da "Built for you" di DodaiOS, Apache 2.0): i tocchi del
  pannello (app, comandi della casa, anche da Jarvis) in catene di 3 minuti; una sequenza vista in 3 giorni diversi
  su 14 diventa sul tablet "Lo fai spesso… Un pulsante?": Aggiungi crea una scorciatoia a più passi, No non la
  ripropone più. Dati in `server/abitudini.json` (fuori da git), 30 giorni.
- **CPU senza Afterburner** (`server/lhm.py`): se è aperto LibreHardwareMonitor con Remote Web Server acceso (porta
  8085) il pannello ne legge temperatura, consumo e frequenza della CPU. Usarne una versione con PawnIO (non WinRing0).
- **Chrome, Edge ed Electron** (`schermo_mcp.controlli`): se la prima lettura dei controlli è vuota su una finestra
  Chromium si aspetta 1 s e si rilegge (l'albero dell'accessibilità nasce alla prima richiesta). **Da provare**.
- **Giochi di Playnite** (`server/playnite/SymbioDeck`): copiare la cartella in `%APPDATA%\Playnite\Extensions\`
  e riavviare Playnite; l'estensione scrive `%APPDATA%\SymbioDeck\playnite-giochi.json` e il pannello mette nel
  catalogo i giochi installati che non sono di Steam (Epic, GOG, EA…), avviati con `playnite://playnite/start/<id>`.
  **Da provare** con Playnite vero.
- **Tempo al PC** (`server/jarvis/attivita.py`, strumento della voce `tempo_al_pc`): "quanto ho giocato oggi?" legge
  ActivityWatch (in locale, porta 5600) se è installato.
- **Microgesti nel visore** (`JarvisXrActivity.agganciaMicrogesti`, MicrogesturesSystem dello Spatial SDK): mano
  destra, tocco del pollice sul lato dell'indice = parla con Jarvis (un altro tocco manda), scorri = sfoglia il
  pannello davanti. Compilato con Gradle su Windows il 2026-12-12 (`assembleDebug`, nessun errore): **da provare**
  nel visore.
- Provato qui (Linux): `test_jarvis_fine_turno` (anche con il modello vero), `test_jarvis_parakeet` (con modelli
  finti), `test_jarvis_schede`, `test_sentinella_zone`, `test_abitudini`, `test_lhm`, `test_jarvis_attivita`, la
  scheda sul tablet in un browser senza schermo; e i test di Jarvis di prima. **Non provato**: Windows (i test che
  importano `pannello.py` qui non partono), il tablet, il visore, Parakeet e Smart Turn con la voce vera.
- Su Windows (2026-12-12, portatile, Jarvis non attivato): `python tests/tutti.py` 51 ok, più i test solo pytest
  (`test_xr_https`, `test_visore_ridotta`, `test_jarvis_visore`); onnx-asr 0.13 installato. Corretti: `tutti.py`
  che cadeva stampando su console cp1252; `test_abbinamento_https` e `test_xr_https` che fingevano `windll` anche su
  Windows (il thread di RivaTuner leggeva da un MagicMock e andava in ricorsione); `test_jarvis_memoria` che
  chiedeva il contesto al llama-server vero se acceso; le traduzioni dei testi nuovi (zone, "No, grazie").

## App più usate nella fila del tablet (2026-12-12)
Richiesta: Steam, Firefox, Chrome, Esplora file e Claude fissi, «e 4 app che sono le più usate delle ultime settimane
che cambiano spesso in base a quale utilizzo»; «ignora app come prompt di comandi che lo usi tu»; «fai ricalcolare le
app ogni volta che si accende il pc».
- `server/uso_app.py` + `ContaUso` in `pannello.py`: ogni 10 s la finestra in primo piano vale 10 s alla sua app (se
  mouse o tastiera sono stati usati negli ultimi 5 minuti, o se è a schermo intero). Conti in `server/uso-app.json`
  (fuori da git), 35 giorni; classifica sulle ultime 3 settimane, almeno 2 minuti per entrare.
- Finché i conti del pannello non bastano si parte da **UserAssist** di Windows (tempo in primo piano e ultima
  apertura di ogni programma, nel registro dell'utente): così le 4 app ci sono dal primo giorno.
- Un programma diventa un'app apribile così: gioco Steam (exe nella cartella del gioco) → `steam://rungameid/`;
  AppID della finestra o exe uguale a quelli di un collegamento del menu Start → quel collegamento (nome e icona
  giusti); app dello Store → `shell:AppsFolder\<AppID>`; altrimenti l'exe. Le app fisse si confrontano per identità
  (collegamento, exe e AppID insieme): Esplora file non rientra come "File Explorer.lnk".
- Ignorati: finestre di sistema e terminali/interpreti che usano gli assistenti (cmd, PowerShell, Windows Terminal,
  Git Bash, Python, Node, adb…).
- Si calcolano **all'avvio del pannello** (cioè a ogni accensione del PC) e restano ferme fino alla prossima; si
  ricalcolano anche se cambi le app fisse. `"app_automatiche": N` in `config.json` (0 = spente, al massimo 8).
- Sul tablet stanno in fondo alla fila delle app, con un puntino in alto a destra; in modifica non si vedono.
  `/api/config` le manda in `app_auto`, `/api/azione` `{"tipo": "app_auto", "id": "u0"}` apre solo quelle calcolate.
- Provato sul PC di casa: con le 5 fisse escono EA SPORTS FC 27 Lite, NVIDIA GeForce NOW, qBittorrent e FIFA Mod
  Manager (da UserAssist). Test: `tests/test_uso_app.py`.

## Grafica del tablet rotta: grafico bianco e fila delle app sparita (2026-12-13)
Richiesta: «controlla l app del tablet ha la grafica che non funziona». Visto con screenshot via adb: il grafico
FPS/temperature era un rettangolo bianco e mancavano app e scorciatoie in basso. Tre cause diverse:
- **Grafico bianco**: alle 00:43 la WebView del tablet (88, Tegra K1) è andata in crash; dopo la ripartenza il
  `<canvas>` disegnato dalla GPU falliva sempre (`GL ERROR: unknown program`, `uninitialized SharedImage` nel logcat)
  mentre il resto della pagina si vedeva. Ora il grafico è un **SVG** (`web/pannello.js`, tre `path` e la griglia),
  disegnato come il resto della pagina. Stessa scala e stessi colori di prima.
- **Fila delle app sparita** (anche il 2026-12-08, causa allora non trovata): `test_configura` avviava il pannello
  con `{"token": "tablet-prova", "token_pc": "pc-prova", "app": [], "scorciatoie": [], "abbinato": false}`; la
  chiave del tablet chiudeva l'abbinamento e `salva_config` scriveva quella config sopra `server/config.json` **vero**
  (succede a chi lancia i test dalla cartella da cui gira il pannello). Ora `pannello.py` scrive `config.json` solo
  quando gira davvero (`SCRIVI_CONFIG = __name__ == "__main__"`); `test_configura` controlla che il file vero non
  cambi (togliendo la protezione il test fallisce con "config.json vero toccato"). Sul PC rimesse Steam, Firefox,
  Chrome, Esplora file, Claude e le 6 scorciatoie di serie con `POST /api/config`.
  **Le chiavi del pannello sul PC sono rimaste quelle dei test** (pubbliche, sono nella repo): conviene "Nuova
  chiave" nelle impostazioni; app iPhone e visore, abbinati con la chiave vecchia (persa), vanno ricollegati comunque.
- **App più usate mai arrivate in Wi-Fi**: il tablet passa dal server HTTPS (porta 443), che riceveva solo alcuni
  attributi copiati all'avvio; `app_auto` (calcolate dopo) e `abitudini` mancavano. Ora `ServerGemello` prende dal
  server principale tutto quello che non ha di suo, al momento della richiesta (jarvis e casa, se cambiano, cambiano
  sul principale). Test in `tests/test_xr_https.py`.
- Tra le app più usate non escono più `steamwebhelper` (la finestra di Steam) e `ShellHost` (impostazioni rapide di
  Windows), anche se già contati in `uso-app.json`.

Provato sul tablet vero (Shield, via Wi-Fi HTTPS) dopo il riavvio del pannello: grafico disegnato, 5 app fisse + Path
of Exile 2, WinRAR, EA SPORTS FC 27 Lite, GeForce NOW, scorciatoie; zero errori GL nel logcat. Test: tutti verdi
tranne `test_jarvis_dal_meglio` (`test_voce_pronta_per_le_frasi_brevi`), che fallisce già da `f6d92be` (voce di
riserva) e non riguarda questo lavoro. **Non provato**: un tocco su un'app più usata dal tablet in Wi-Fi.

## Jarvis come Skydive (e oltre): pilota rapido, passi, sovrimpressione e privacy schermo (2026-12-15)
Richiesta: portare su Jarvis tutte le funzioni di OpenAI Skydive (annunciato il 2026-12-14) e superarle.
Piano completo in [docs/piano-skydive.md](docs/piano-skydive.md).

- **Auto-verifica e azioni batch (`server/jarvis/schermo_mcp.py`)**: `clic`, `trascina`, `scorri`, `scrivi`, `tasti`
  e `usa_controllo` hanno `guarda=True` di default e restituiscono subito lo screenshot rapido aggiornato (1024 px,
  dopo auto-assestamento) o i controlli UI Automation aggiornati senza immagini. Nuovo strumento `passi(azioni)`
  (fino a 25 azioni in una sola chiamata, stop al primo errore), `screenshot(..., finestra_attiva=True)`,
  `annota(forme, secondi)` (cerchio, riquadro, freccia, evidenzia, testo, badge numerati `passo`, `tracciato` a mano
  libera, checklist `lista` spuntabile con `aggiorna_lista`, `fumetto`) e `pulisci_annotazioni()`. Rilevamento dello
  spostamento manuale del mouse (`PRESA_CONTROLLO_UTENTE`) per cedere subito il controllo all'utente.
- **Sicurezza (`server/jarvis/guardia.py`)**: ispezione batch di ogni passo dentro `passi`, blocco di combinazioni
  pericolose (`alt+f4`, `shift+delete`, `win+r`, `win+x`, `ctrl+alt+del`) e comandi distruttivi in `scrivi`,
  esenzione sola lettura per `annota`/`aggiorna_lista`/`pulisci_annotazioni`/`screenshot`/`controlli`, e
  `controlla_azione_diretta` fail-closed usata in-process da `PilotaGemini` e `PilotaLive`.
- **Sovrimpressione Jarvis HUD v2 e freno (`server/jarvis/sovrimpressione.py`)**: processo separato Win32 Layered +
  GDI+ click-through escluso dagli screenshot (`WDA_EXCLUDEFROMCAPTURE`): alone perimetrale sfumato + staffe
  angolari HUD, **sfera olografica rotante di Jarvis** in alto al centro (con colori di stato di `jarvis.css`),
  pillola HUD con **pulsante STOP cliccabile** (`WH_MOUSE_LL`), cursore olografico animato (scia + puntatore +
  ripple), lavagna a 9 forme, si nasconde in modalità gioco (`gioco=True`). Hook `WH_KEYBOARD_LL` su `VK_ESCAPE`:
  sia doppio Esc rapido sia Esc tenuto 1 s fermano subito il lavoro via `/jarvis/interno/ferma-lavoro`.
- **Pilota tri-engine e streaming Live (`server/jarvis/pilota.py`, `pilota_live.py`, `pilota.md`, `cervello.py`,
  `voce_mcp.py`, `gemini.py`)**: strumento `pilota(richiesta)` per la voce, instradato di default su
  `PilotaLive` (client WebSocket RFC 6455 in sola stdlib su Gemini Live API `BidiGenerateContent` con stream
  video continuo `dxcam`/`mss`, audio PCM e tool `NON_BLOCKING`), `PilotaGemini` (`gemini-3.8-flash` REST) o
  `PilotaClaude` (`sonnet`/`haiku`, `--no-session-persistence`, solo MCP `schermo`, fallback automatico se manca la
  chiave Gemini), con 3 velocità (`prudente`, `normale`, `razzo`, cambiabili anche a voce a zero token),
  escalation automatica `[PASSA_ESECUTORE]` verso `esec` e log `[PILOTA_METRICHE]`. Con `salva_schermo=False`
  (default), `pulisci_immagini_sessione` rimuove gli screenshot base64 dai `.jsonl` dell'esecutore a fine turno.
- **Impostazioni, configurazione guidata multi-modello e guida facile (`principale.py`, `configura.py`,
  `web/configura.html`, `web/impostazioni.html`, `web/jarvis.js`, `web/lingue/*.json`, `docs/GUIDA-FACILE.md`)**:
  animazioni HUD distinte per attività (`ascolto`, `pensa`, `scrive`, `clicca`, `annota`, `parlo`, `conferma`),
  scelta rapida del motore AI per qualsiasi PC nella configurazione guidata (`Gemini Live`, `Claude Code`, `Solo locale`),
  salvataggio chiave Gemini in `jarvis-dati/gemini.json` (mai in `jarvis.json`), traduzioni complete in 6 lingue e
  manuale passo-passo `docs/GUIDA-FACILE.md`.

**Provato**: `tests/test_jarvis_skydive.py` (17 test su `schermo_mcp` 9 forme, `guardia`, `sovrimpressione` HUD v2 con
UDP loopback, `WebSocketClient` TCP loopback RFC 6455, `PilotaLive` mockato con barge-in/tool `NON_BLOCKING`,
`PilotaClaude`, `PilotaGemini` mockato, pulizia `.jsonl`, `cervello` e `principale`), `tests/test_lingue.py` (5/5),
`tests/test_jarvis_dal_meglio.py`, `tests/tutti.py` (60/60 verdi).
**Non provato**: rendering visivo reale Win32/GDI+ su monitor fisico sul PC di casa (RTX 3080 Ti), click reale sul
tasto STOP HUD, sessione live reale contro `wss://generativelanguage.googleapis.com`, esclusione
`WDA_EXCLUDEFROMCAPTURE` su cattura reale, hook `WH_KEYBOARD_LL` Esc reale, takeover mouse reale e benchmark sui 5
compiti di prova.

### Correzioni dopo la revisione (2026-12-15, sera, PC di casa)
La revisione ha trovato difetti che i test non vedevano. I primi tre sono stati riprodotti a mano prima di correggerli:
- **Pilota che non partiva senza chiave Gemini** (`pilota.py`): con `modello_pilota="live"` (predefinito) e senza
  chiave si passava `--model live` a Claude Code, che lo rifiuta. Ora "live" e "gemini" ripiegano su `sonnet`.
- **Live chiuso dopo 1 s di silenzio** (`pilota_live.py`): il timeout del socket in `ricevi_json` faceva finire la
  sessione con «timed out» appena il modello pensava più di un secondo. Ora l'attesa la fa `select`, il frame si
  legge solo quando è intero (`IN_ATTESA` = niente ancora, connessione buona), e il motivo di chiusura del server
  finisce nel messaggio d'errore.
- **Primo clic nel posto sbagliato**: il modello vede fotogrammi da 1024 px, ma `schermo_mcp` usava la scala
  dell'ultimo screenshot (1.0 all'inizio: su 4K il punto (512,300) restava (512,300) invece di (1920,1125)). Ora
  `StreamSchermo` ricorda la geometria di ogni fotogramma e prima di ogni azione `allinea_riferimento` la applica.
- **Azioni senza attese inutili**: in Live le azioni partono con `guarda=False` (prima aspettavano fino a 350 ms e
  codificavano uno screenshot che il modello non riceveva); dopo ogni azione parte subito un fotogramma assestato,
  prima della risposta dello strumento. Tolto `screenshot` dagli strumenti Live (lo schermo è nel flusso).
- **Strumenti bloccanti**: tolto `NON_BLOCKING` (un'azione dipende dall'esito della precedente). Un `turnComplete`
  subito dopo un'azione non chiude più il compito: si aspetta la continuazione fino a 8 s. L'esito finale è il testo
  dopo l'ultima azione; limiti: 60 s di silenzio del server, 120 azioni.
- **Connessione riusata**: dopo un compito riuscito la WebSocket resta aperta 60 s, il comando dopo non rifà handshake
  e setup (e ricorda il contesto: "ora chiudilo"). Setup con `contextWindowCompression` (col video la sessione
  durerebbe pochi minuti); `setupComplete` atteso prima di mandare richiesta e fotogrammi; audio e video nei campi
  `realtimeInput.audio` / `realtimeInput.video`; mascheratura dei frame su interi (veloce per 150 KB).
- **Modello Live predefinito sbagliato**: `gemini-3.8-flash` non supporta `bidiGenerateContent`. Dall'elenco dei
  modelli dell'API (2026-12-15) quelli Live sono `gemini-3.8-live`, `gemini-4-live`, `gemini-3.1-flash-live-preview`,
  `gemini-2.5-flash-native-audio-*`: predefinito ora `gemini-4-live` (il più preciso nelle prove dal vivo), e un
  valore salvato non-live viene ignorato.
- **Schemi Gemini**: `passi.azioni` e `annota.forme` erano `ARRAY` senza `items` (l'API rifiuta la richiesta
  intera); ora hanno lo schema degli elementi. Guardia: `ctrl+alt+delete` scritto in altro ordine non sfugge più.

- **Prove dal vivo con Gemini Live (chiave dell'utente, credito ricaricato)** hanno trovato altre tre cose, corrette:
  1. i modelli `-live` accettano solo `AUDIO` («response modalities (TEXT) is not supported»): il pilota chiede
     l'audio e prende l'esito dalla trascrizione (`outputAudioTranscription` → `serverContent.outputTranscription`);
  2. **le posizioni arrivano nella scala 0-1000 di Gemini**, non in pixel, anche col prompt che chiede pixel
     (pulsante con centro (160,485) su 1024x576 → (156,842) con entrambi i modelli Live, (161,843) con
     `gemini-3.8-flash` REST). `schermo_mcp` ha ora scale separate per x e y (`scala_y`), `allinea_riferimento` e
     `usa_scala_modello`; Live e `PilotaGemini` le usano, il prompt parla di scala 0-1000. `PilotaClaude` resta in pixel;
  3. un fotogramma mandato nel flusso subito prima della richiesta il modello non lo vede ancora (primo clic sempre
     in (500,500), il centro): lo schermo ora è allegato alla richiesta stessa. Anche `PilotaGemini` parte con lo
     screenshot allegato (risparmia un turno, ~3,5 s).
  Freno nuovo: la stessa azione con gli stessi valori 4 volte di fila (esclusi scorri/tasti) passa all'esecutore —
  `gemini-3.8-live`, con uno schermo che non cambiava, cliccava lo stesso punto all'infinito.

**Provato**: 7 test nuovi in `tests/test_jarvis_skydive.py` con un server WebSocket vero in locale (modello che
risponde dopo 2,5 s, coordinate 0-1000 su 4K → (1920,1123), fotogramma prima della risposta, continuazione dopo un
turno vuoto, riuso della connessione, freno sulle ripetizioni con schermo allegato, `--model sonnet` senza chiave,
`items` in ogni ARRAY, modello live). **Dal vivo** con `PilotaLive` vero, Gemini Live vero e uno schermo finto 4K
(clic simulati, il mouse non si muove, lo schermo vero non è mai stato mandato a Google): setup in 0,4 s;
`gemini-4-live` «Clicca il pulsante blu» → clic in (599,1819) col centro vero in (600,1820) dopo 1,2 s, poi «Ora
clicca quello rosso» → (3049,400) col centro in (3050,400) dopo 0,75 s sulla connessione riusata; esito completo
(trascrizione, fine turno) in 3,7-4,2 s. REST `gemini-3.8-flash` con gli schemi corretti: accettato, 3,6 s per turno.
`tests/tutti.py`: 59/60; fallisce solo `test_jarvis_quota` dopo le 22 circa (l'azzeramento cade dopo mezzanotte e il
messaggio dice «domani alle…»): dipende dall'ora, non da queste modifiche.
- **Sovrimpressione, provata sul PC di casa (2026-12-16)**: con Jarvis avviato dal ramo l'utente ha sentito il mouse
  in forte ritardo. I ganci `WH_MOUSE_LL`/`WH_KEYBOARD_LL` erano sempre installati nel ciclo di disegno, che dorme
  20-50 ms: ogni movimento del mouse di tutto il PC aspettava quel ciclo. Ora i ganci vivono in un thread loro con
  `GetMessageW` e **solo mentre Jarvis lavora** (a riposo nessun gancio); STOP/Esc arrivano al ciclo con un Event.
  Trovato anche che la sovrimpressione **moriva al primo disegno** (`GdipCreateFromHDC`: HDC a 64 bit passato senza
  `argtypes` → OverflowError): non aveva mai disegnato niente. Dichiarati i tipi degli handle; provata in locale con
  sfera, cursore e tutte e 9 le forme: il processo resta vivo. (Non si può verificare da screenshot: è esclusa dalla
  cattura.) Le misure del ritardo con `SendInput` non sono risultate affidabili e non vengono riportate.
- **Widget di Jarvis sempre presente (2026-12-16)**: la sfera in alto al centro compariva solo durante i compiti
  sullo schermo. Ora segue ogni stato di Jarvis (messaggio `presenza`): ascolto, penso, parlo, conferma, seguito, con
  il colore e l'animazione di ognuno; a riposo sparisce. Alone, STOP e ganci su mouse/tastiera restano solo mentre
  lavora. Provato il processo vero con tutti gli stati (resta vivo); test `test_sovrimpressione_presenza_...`.
- **Prove su app vere (2026-12-16 mattina, PC di casa, comandi scritti a Jarvis con `/jarvis/scrivi`)**:
  | Compito | Prima | Dopo le correzioni |
  |---|---|---|
  | Indicare il pulsante Start (`annota`) | 7,6 s, 1 azione | — |
  | Blocco note + scrivere una frase | 9,3 s «fatto» ma niente scritto (errore «percorso non trovato»); poi 57 s con una lettera persa | **11,9 s, 2 azioni, testo esatto** (riletto con UI Automation) |
  | Impostazioni del Bluetooth | 35 s, 12 azioni (aperta anche Gestione attività) | 15 s, 2 azioni; poi corretto un'attesa inutile di 6 s |
  Correzioni: `apri_app` (app dal nome o pagine `ms-settings:`, aspetta la finestra), digitazione a 12 ms per
  carattere (a 4 ms il Blocco note di Windows 11 perdeva lettere), rilettura del testo scritto anche in `passi`,
  registro di ogni azione nel log (`pilota azione: ...`), regola «mai fatto senza averlo visto», niente `win+r`
  (chiede conferma: 46 s persi), sovrimpressione che si chiude con Jarvis (ne erano rimaste 4 aperte).
  Suite completa: 60/60; test Skydive: 28/28.
- **Microfoni**: Jarvis ascolta un microfono alla volta (impostazione «Microfono»: tablet o PC). Sul PC c'è quello
  delle cuffie PlayStation Link: si apre e manda audio, ma il 2026-12-16 il livello era zero (cuffie spente?).
  Non provato a voce.
- **Prima prova a voce dell'utente (2026-12-16 08:05)**: parola chiave ok (falsi richiami scartati da Whisper), ma
  «apri Firefox e scrivi quello che dico» è andato all'esecutore (11 s) invece che al pilota, il dettato non è
  stato scritto (pagina senza campi, il pilota si è fermato) e due frasi sono arrivate fuori tempo. Corretto:
  `persona.md` e `voce_mcp.py` mandano al pilota aprire app e scrivere/dettare; `pilota.md` chiede dove scrivere se
  manca un campo; a ogni richiesta nuova si buttano le frasi vecchie non ancora dette, e un esito pronto di un
  compito di questo turno salta la conferma («Ci provo…») ancora in coda. Suite 60/60, test Skydive 29/29.
  Riprova scritta (08:15): la richiesta va al pilota in 3 s e la conferma superata si salta; il pilota però si è
  fermato per «mouse spostato» dopo il primo clic vero su Firefox. Jarvis usa i pixel veri (DPI per monitor,
  verificato): da capire se l'utente stava muovendo il mouse. **Da riprovare con l'utente al PC.**
- **Audit Skydive v2 (2026-12-16 sera, fatto nel cloud su Linux)**: un altro agente ha visto il video di Skydive e
  ha scritto un audit e un piano in tre blocchi. Fatto, con queste scelte diverse dal piano:
  - *Presa del mouse*: la sospensione per «mouse spostato» ora guarda solo il mouse fisico (Raw Input di
    `mouse_vero.py`: i movimenti iniettati da Jarvis non contano), servono 3 movimenti oltre 35 px in 0,3 s, e
    vale solo entro 12 s da un'azione di Jarvis. Il riferimento si azzera a ogni compito (anche per Claude Code,
    tramite il file `dati/inizio-compito`). Il piano proponeva un hook `WH_MOUSE_LL`: scartato, è quello che
    rallentava il mouse di tutto il PC.
  - *Clic irreversibili*: prima di un clic su un pulsante/voce di menu/link che si chiama Invia, Elimina, Paga,
    Acquista, Conferma ordine, Disinstalla… Jarvis chiede conferma (lettura UI Automation, al massimo 250 ms; se non
    risponde in tempo il clic passa). Il controllo è in `schermo_mcp.py` e non in `guardia.py` come diceva il piano:
    l'hook di Claude Code non conosce la scala dello screenshot. Con «Conferme: mai» non chiede.
  - *Voce di Gemini Live*: la risposta audio di Live si suona subito (24 kHz) invece di passare dalla sintesi
    vocale; impostazione «Voce di Gemini Live», attiva di base. L'esito già detto da Live non si ripete.
  - *Attesa dopo un'azione* adattiva (2,5–8 s, il doppio della reazione più lenta vista) invece di 2,5 s fissi.
  - *Incolla* per testi di una riga oltre 60 caratteri (il piano diceva 25: sotto ~30 non si guadagna), negli
    appunti rimette il contenuto di prima e non tocca appunti con immagini o file.
  - *apri_app* cerca prima nel menu Start (`.lnk`, alias tipo «blocco note», nomi simili) e avvia direttamente;
    la ricerca di Windows resta come riserva.
  - *Sovrimpressione*: firme GDI+ dichiarate per x64, livello della voce alla sfera, ridisegno del solo riquadro
    della sfera quando non c'è altro (meno CPU a riposo), cattura con dxcam se c'è (se no mss), ridimensionamento
    BILINEAR (4K→1024: 32 ms invece di 84).
  - *Lavagna v3*: forma `pillola` arrotondata e `aggiorna_annotazione` per cambiare per `id` testo, colore o
    posizione di una forma senza ridisegnare le altre.
  - *Installazione*: le librerie CUDA solo con scheda NVIDIA (`requirements-jarvis-nvidia.txt`), Jarvis
    installabile senza Claude Code, pulsante «Prova adesso» in Configura (microfono, sfera, schermo, voce).
  - *Turbo* (al posto della Live Diretta, idea dell'utente), la marcia veloce di Maverick: con l'impostazione
    `turbo` (spenta di base; tasto ⚡ o «Jarvis, turbo»; accenderlo accende anche Maverick) le frasi che iniziano con apri, chiudi, clicca, premi, scrivi, digita, incolla,
    seleziona, scorri, vai su/in, torna indietro (anche all'infinito: «puoi aprire…») vanno dritte al pilota senza
    il modello voce, che costava ~3 s (prova scritta del 2026-12-16). Restano alla voce domande, frasi con «?»,
    accendi/metti/cerca (domotica, musica, ricerche), i ritagli della bacchetta, la modalità privata. La voce trova
    una nota con quello che è andato al pilota. Non provato dal vivo.
  - *Non fatto di proposito*: «Modalità Live Diretta» (microfono sempre aperto verso Google: privacy, e l'eco va
    tarata sull'hardware vero) e il doppio microfono. Da fare a casa, con prove dal vivo.
  - Errore nell'audit: `docs/piano-skydive.md` citava già `gemini-4-live` per Live; corretta solo la riga su
    `gemini-3.8-flash` (REST, non Live).
  Provato: suite completa e test Skydive su Linux (tutto verde, i test solo Windows saltati). **Non provato su
  Windows**: Raw Input, UI Automation, appunti, dxcam, GDI+ della pillola, sovrimpressione compatta, avvio diretto
  delle app, «Prova adesso», voce di Live. Da verificare al PC: Firefox con due comandi senza falsi stop, stop vero
  se l'utente muove il mouse, conferma su Invia/Elimina, Blocco note ≤ 4,5 s e Bluetooth ≤ 5 s, interruzione della
  voce di Live parlando, CPU a riposo.
- **Modalità Maverick e app desktop Symbiodeck (2026-12-16 sera, idea dell'utente, fatto nel cloud)**:
  - *Maverick* è il nome del pilota dello schermo: la stessa impostazione di prima, `pilota_attivo` (niente da
    migrare), accesa di base. *Turbo* è la sua marcia veloce (impostazione `turbo`). Tasti ✈ Maverick e ⚡ Turbo
    nella testata del pannello di Jarvis sul tablet (ambra quando accesi; Turbo spento e attenuato se Maverick è
    spento, e toccarlo accende anche Maverick). A voce: «modalità Maverick», «disattiva Maverick», «turbo»,
    «Maverick turbo», «disattiva turbo» (anche «maverik», «mavrick» come li scrive il riconoscimento vocale).
  - *App desktop* `web/app.html` (indirizzo `/app#<chiave del PC>`): schede Jarvis (il pannello del tablet,
    `jarvis.js` con `JARVIS_DESKTOP`: sempre aperto dentro la finestra, niente chiusura automatica, chiave del PC
    che vale solo da loopback), Pannello e casa (`/impostazioni`), Configurazione (`/configura`), e in alto stato di
    Jarvis, ✈ Maverick e ⚡ Turbo (premono i tasti di `jarvis.js`: le regole stanno in un posto solo). Una conferma
    di Jarvis porta la finestra sulla scheda Jarvis; Sì/No col clic funzionano anche senza tablet (`/jarvis/conferma`
    accetta la chiave del PC). `server/app_desktop.py` la apre come app di Edge (poi Chrome, Brave; se no il browser
    predefinito) con `--app=`, avvia il server se è spento (`schtasks /Run "Pannello PC"`, se no
    `avvia-pannello.vbs`) e legge la chiave da `config.json`: nel collegamento non c'è. Collegamento
    **Symbiodeck.lnk** sul Desktop e nel menu Start da `pannello.py --collegamenti` (PowerShell `WScript.Shell`,
    `pythonw`, icona `symbiodeck.ico` fatta con Pillow dall'icona di Jarvis, fuori da git). L'installazione finisce
    aprendo Symbiodeck sulla Configurazione.
  - Scelta: niente app nativa (Electron, .NET) con un'interfaccia sua: sarebbe una terza copia delle impostazioni da
    tenere allineata con tablet e pagine. Edge in modalità app è già su ogni Windows 10/11.
  Provato su Linux: `tests/test_app_desktop.py`, Maverick/Turbo in `test_jarvis_skydive.py`, traduzioni. **Non
  provato su Windows**: collegamento, finestra di Edge, pannello di Jarvis dentro la finestra, tasti sul tablet.
- **Prova su Windows del branch `claude/nifty-lovelace-ietp36` (2026-12-16 mattina, portatile da lavoro)**: non il
  PC di casa. Qui non ci sono Jarvis, il pannello e il tablet, la scheda video è Intel e Firefox non c'è.
  - Provato: `python tests/tutti.py` su Windows 11 con Python 3.14: **62 ok, 0 falliti**, compresi gli 11
    solo-Windows, `test_jarvis_skydive`, `test_mouse_vero`, `test_app_desktop` e `test_jarvis_audio_live`. Non è
    servita nessuna correzione. `crea_collegamento` scrive davvero `Symbiodeck.lnk` (provato in una cartella di
    prova, non sul Desktop): pythonw, `app_desktop.py`, cartella `server` e `symbiodeck.ico` giusti; l'icona resta
    fuori da git. `trova_browser` trova Edge. L'indice del menu Start fa 108 voci in 8 ms; «blocco note», «impostazioni»,
    «esplora risorse», «calcolatrice» ed «edge» danno il programma giusto (senza aprirli).
  - Non provato (resta per il PC di casa): il riavvio di pannello e Jarvis e `pannello.py --collegamenti` sul
    Desktop vero; la finestra Symbiodeck con le schede, Jarvis e le conferme; i tasti ✈/⚡ sul tablet; Maverick e
    Turbo a voce e i tempi con Turbo acceso e spento; Firefox senza falsi «mouse spostato» e lo stop vero col mouse;
    la conferma su Invia/Elimina; Blocco note ≤ 4,5 s e Bluetooth ≤ 5 s; la voce di Gemini Live (subito,
    interruzione, niente esito doppio); la CPU a riposo con la sola sfera e la pillola; «▶ Prova adesso».
- **Verifica dell'audit «Maverick vs Skydive» di Antigravity (2026-12-16, portatile)**: dei 4 punti, uno era vero,
  uno vero ma latente, gli altri no.
  - *«Vado.» di Turbo sopra la voce di Live*: **falso**. `_v_fine("Vado.")` arriva a `_claude_fine` come risultato:
    va solo nel testo sullo schermo, la sintesi legge i pezzi di `_claude_testo` (vuoti in Turbo). E l'uscita audio
    è una coda sola: due voci non si sovrappongono comunque.
  - *Presa del mouse attiva anche se Raw Input non parte*: **vero, corretto**. `_avvia_mouse_fisico` metteva
    `_presa.attivo = True` subito, senza sapere se la registrazione era riuscita: se falliva, niente stop col mouse e
    niente riserva sulla posizione del cursore. Ora `mouse_vero.avvia(..., pronto=)` avvisa solo dopo
    `RegisterRawInputDevices`. Anche `ascolta._procedura` (una sola, sovrascritta da una seconda finestra nello
    stesso processo) è diventata la lista `_procedure`: oggi non capitava, pannello e Jarvis sono processi diversi.
  - *UIA a ogni clic, «al massimo ~4 clic/s»*: **no**. 250 ms è il tetto quando UI Automation non risponde: misurato
    qui `ControlFromPoint` costa 2–8 ms di mediana (un picco a 104 ms). Saltare il controllo in velocità «razzo»,
    come proponeva l'audit, toglierebbe la conferma su Invia/Elimina proprio nella marcia più veloce: non fatto. Da
    misurare su un gioco vero a casa prima di cambiare qualcosa.
  - *Turbo prende 6 frasi su 12 della demo, mancano Live Diretta, doppio microfono, lista spuntabile a mano*: vero, ma
    sono scelte già scritte qui sopra (Turbo apposta stretto: «metti», «cerca» e le domande restano alla voce), non
    difetti.
  - In più, trovato dalla suite su Windows: `test_pannello_gesti` falliva a volte (ConnectionAbortedError). Il
    pannello rispondeva 401/403 a un POST senza leggerne il corpo, e su Windows la chiusura con dati non letti
    manda un reset: con 50 fotogrammi da 200 KB e token sbagliato, 17 non ricevevano il 401. Ora `scarta_corpo()`
    lo legge prima (fino a 4 MB, oltre chiude): 50 su 50. Test nuovi in `test_mouse_vero`, `test_jarvis_skydive`,
    `test_pannello_gesti`, che falliscono sul codice di prima. Suite su Windows: 62 ok, 0 falliti.
**Non ancora provato dal vivo**: comandi a voce (dal tablet e dal microfono del PC) con il widget sullo schermo.
**Ancora da fare**: microfono diretto a Live (oggi la voce passa da STT → modello voce → `pilota`), hook di
mouse/tastiera della sovrimpressione solo durante il lavoro, misure sui 5 compiti di prova.

## Pilota più preciso e più veloce: trova-bersaglio, istantanei, note per app, orologi, sottofondo, profili (2026-12-16)
Richiesta dell'utente: «analizza questa repo [walidboulanouar/freefall] e vedi se possiamo prendere qualcosa», poi
«implementa tutto. per i modelli metti sempre la modalità di scelta ma nel mio personalissimo caso abbiamo
utilizziamo gemini e claude nella loro combinazione piu veloce e affidabile possibile». Idee prese da un progetto MIT (
https://github.com/walidboulanouar/freefall), riscritte in Python; ogni modulo cita il file d'origine. Branch
`main`.
1. **Pulsanti rischiosi anche nei dialoghi** (`rischio.py`): oltre all'etichetta («Elimina») si legge il testo del
   dialogo attorno («l'azione non potrà essere annullata», «modifiche non salvate»): «OK» lì chiede conferma, «Annulla»
   no. Le lettere sosia cirilliche/greche e i caratteri invisibili non ingannano più il controllo (NFKC).
2. **Trova-bersaglio per il pilota Live** (`trova.py`, impostazione `coordinate_live` = trova | libere): invece di
   cliccare coordinate a occhio, Live chiama `trova(descrizione, azione)`; si cerca prima tra i controlli UI
   Automation della finestra (ruoli, ordinali «il secondo risultato», sinonimi cerca/ricerca/search), poi si chiede
   a Gemini il riquadro (`box_2d`) sullo screenshot. Le coordinate libere restano possibili solo vicino a un
   bersaglio trovato.
3. **Comandi istantanei** (`istantanei.py`, `istantanei`): «scorri giù», «ancora», «pagina su», «scheda successiva»,
   «zoom», «indietro»/«ricarica» (nei browser), «premi ctrl s», «clicca qui», «digita …», «apri <app>»: zero modelli,
   ~20 ms, sempre dietro la guardia (conferme e pulsanti rischiosi).
4. **Note per app** (`note_app.py`): «nota per WhatsApp: niente punto finale», «che note hai per WhatsApp»,
   «dimentica le note di WhatsApp»; il pilota le riceve solo quando quell'app è davanti. Restano in
   `jarvis-dati/note-app.json`.
5. **Orologi** (`orologi.py`, `tests/banco_velocita.py`): per ogni compito di Live e Gemini osservazione,
   inferenza, guardia, azione, assestamento, in `jarvis-dati/**/orologi/AAAA-MM-GG.jsonl`; `python -m jarvis.orologi`
   dà p50/p95. Il banco con modello finto (900 ms) ha trovato ~400 ms di «assestamento» a ogni azione in velocità
   normale: da guardare a casa.
6. **Tolleranza del puntatore** (`tolleranza_puntatore` = normale | assistiva): con controller o visore la deriva
   del mouse non ferma il pilota, un clic sì.
7. **Una sola app** (`solo_app.py`, `schermo_condiviso` = tutto | app): il pilota vede solo le finestre dell'app che
   era davanti (il resto dello screenshot è nero) e clic, tasti, scorrimenti e UIA fuori da lì sono rifiutati.
8. **Pilota Gemini in streaming** (`pilota_streaming`): `streamGenerateContent` con SSE, ogni `functionCall` si esegue
   appena arriva, mentre il modello scrive le altre. `GuardiaFlusso` (da `stream_guard.py`): se la connessione cade
   e si riprova, le azioni già fatte non si rifanno; se il nuovo tentativo dice altro ci si ferma e si riguarda.
9. **Sottofondo** (`sottofondo.py`, `input_pilota` = guida | sottofondo): clic con UI Automation (Invoke/Toggle/
   Select) o PostMessage, rotellina, testo con WM_CHAR, tasti singoli: il mouse resta all'utente. Niente scorciatoie
   con Ctrl/Alt/Win e niente trascinamenti (rifiutati con il motivo). Chrome, Electron e i giochi spesso ignorano i
   clic come messaggi: per questo prima UIA.
10. **Profili dei modelli** (`profili.py`, `profilo_modelli`): una scelta che imposta tutti i modelli; quelle una per
   una restano (cambiandone una il profilo torna «personalizzato»). **gemini_claude** (quello dell'utente): voce Haiku,
   compiti Opus (medio), Maverick in Live con `gemini-4-live` e clic con «trova», REST/trova con
   `gemini-3.8-flash`, streaming, Turbo e istantanei accesi. Gli altri: solo_claude, gemini, locale. Nuovo pulsante
   «Gemini + Claude (consigliato)» nella configurazione e righe nelle impostazioni (tablet, PC, 6 lingue).
**Provato** (portatile, senza Jarvis): `tests/test_idee_pilota.py` (20 test, anche Live con WebSocket finto che
usa `trova` e un flusso Gemini che cade a metà senza ripetere il clic), suite completa `python tests/tutti.py`, banco
di velocità con modello finto.
**Non provato dal vivo**: niente Gemini vero, niente UI Automation e PostMessage su app reali, niente voce. Da
provare sul PC di casa: profilo Gemini + Claude, «trova» su 5 compiti veri, sottofondo nel Blocco note e in Chrome,
una sola app con due finestre, e `python -m jarvis.orologi` dopo una giornata d'uso.

## Idee da airglide: frase a metà, coda e «nel frattempo», stop pulito, conferma legata al bersaglio (2026-12-16)
Richiesta dell'utente: «analizza questo repo [castor639/airglide] e vedi se hai altre idee da prendere», poi «Le
prime 4». Idee da airglide (MIT, https://github.com/castor639/airglide, app Swift per Mac), riscritte; analisi
completa nella memoria (`progetti/symbiodeck-idee-airglide.md`).
1. **Frase finita dalle parole** (`principale.py`, da `VoiceEndpoint.swift`): oltre a «e», «di», «per», ora anche
   gli attacchi («puoi», «voglio», «fammi», «mi serve», «e poi») e le preposizioni articolate tengono aperta la
   frase. Se resta a metà anche dopo `attesa_bozza` (6 s) **non parte niente**: la frase va nel campo di testo del
   tablet e del PC (evento `bozza`), da finire a voce o scrivendo. In dettatura no. Le frasi di soli intercalari
   («Ehm…», «Jarvis?») si buttano. «Mi senti?» ha risposta subito, anche mentre lavora.
2. **Coda e «nel frattempo»** (`cervello.py`, da `WorkerCoordinator.swift`): prima un compito nuovo detto mentre
   l'esecutore lavorava finiva mescolato a quello in corso. Ora aspetta il suo turno (coda di 3, «Coda piena» oltre)
   e parte da solo quando l'esecutore è libero; con «nel frattempo», «intanto», «in parallelo» parte subito in un
   secondo Claude Code (`jarvis-dati/parallelo-N`, al massimo 3 al lavoro). Aggiunte e correzioni («e poi…»,
   «anzi…») restano nel lavoro in corso. `esegui` della voce ha il parametro `modo` e risponde com'è andata.
3. **Esiti dei compiti fermati buttati** (`cervello.py`, da `OperationGuard`): dopo «stop» l'esito che il compito
   fermato manda ancora (l'interruzione, o un risultato già in viaggio) non si racconta; la coda si svuota.
4. **Conferma legata al bersaglio** (`schermo_mcp.py`, da `TargetFingerprint`): il «sì» vale per il pulsante che
   avevi davanti. Dopo il sì si rilegge cosa c'è sotto il punto (pulsante, dialogo, finestra): se è cambiato, il
   clic non parte e il pilota deve riguardare lo schermo.
**Provato**: `tests/test_idee_airglide.py` (11 test), suite completa 64 ok. **Non provato dal vivo**: voce vera
(tempi della bozza), due Claude Code insieme sullo stesso PC, conferma su un dialogo vero che cambia.

## Vetro liquido, modalità dimostrativa e README con le clip (2026-12-16)
Richiesta dell'utente: «migliora la descrizione della repo con le funzioni aggiornate e clip come nella repo che ti
ho mandato [airglide]. migliora la grafica di jarvis e dai un carattere meno spoglio a tutta la grafica. magari
introducendo anche un effetto vetro stile ios 27».
- **Vetro** (`web/vetro.css`, `web/vetro.js`), collegato in `index.html`, `impostazioni.html`, `configura.html` e
  `app.html` dopo gli stili di sempre, quindi si toglie levando due righe. Fondale aurora che prende il colore dello
  stato di Jarvis, pannelli traslucidi con il bordo che prende la luce, pulsanti e navigazione a pillola, interruttori
  come su iOS, lente che respira dietro la sfera, bolle di vetro, conferma in vetro rosso. La sfocatura vera
  (`backdrop-filter`) solo con `html.vetro-vero`: desktop, iPhone e Android recenti con più di 4 core; sul tablet
  SHIELD (Android vecchio, 4 core) vetro senza sfocatura e niente fondale animato, perché resti fluido. Anche con
  «riduci trasparenza» o «riduci movimento» del sistema. Si forza con `localStorage.vetro = "si"` o `"no"`. `xr.html`
  (Quest) resta com'era: è una scena 3D sopra la stanza.
- **Modalità dimostrativa** (idea dal `--demo` di airglide): `index.html?demo=1` apre Jarvis che recita un copione con
  gli eventi veri (ascolto, pilota, risposta, «nel frattempo» in parallelo); `?demo=pannello` mostra il pannello con
  dati finti di un gioco. Non si collega al PC e non manda niente.
- **README** (inglese e italiano): sezione «Clip» con la GIF della demo, la GIF di Maverick di prima e tre screenshot
  del vetro (`docs/clip/`), e «Novità di dicembre 2026» con tutto il lavoro di dicembre.
  `docs/clip/gira_clip.py` rigira le clip con Edge senza finestra (tempo virtuale, un fotogramma alla volta, GIF con
  Pillow, senza ffmpeg).
**Provato**: le pagine nel browser integrato e in Edge senza finestra, a 960x600 e 1280x860; la demo di Jarvis e del
pannello. **Non provato**: sul tablet SHIELD vero (fluidità), su iPhone e nel visore; `app.html` dentro l'app desktop.

## PC senza tablet e Claude Code dell'app Claude (2026-12-16)
Richiesta dell'utente, durante la prova sul portatile da lavoro: «claude code gia c'è e l'app deve essere anche
funzionante per chi vuole solo maverick senza tablet».
- **Claude Code dell'app Claude** (`jarvis/esecutore.py`, `claude_app_desktop`): chi ha solo l'app Claude per Windows
  ha già Claude Code in `%LOCALAPPDATA%\Claude-Data\claude_<id>\claude-code\<versione>\<hash>\claude.exe`. Jarvis
  e la configurazione guidata lo trovano (il più nuovo) quando manca quello da riga di comando. Va fatto l'accesso una
  volta («Accedi a Claude»): l'app passa le credenziali solo alle sue sessioni, la configurazione ora lo dice invece di
  «senza abbonamento».
- **Ambiente pulito**: pannello e Jarvis avviati da dentro una sessione di Claude Code (una prova, un'installazione fatta
  da un agente) ne ereditavano le variabili (`CLAUDECODE`, `CLAUDE_CODE_*`, `ANTHROPIC_BASE_URL` del proxy dell'app):
  il Claude Code di Jarvis avrebbe parlato a quella sessione. Si tolgono all'avvio (`pulisci_ambiente`), solo se c'è
  `CLAUDECODE`; le scelte dell'utente (`CLAUDE_CONFIG_DIR`, `CLAUDE_CODE_OAUTH_TOKEN`, una base URL sua) restano.
- **Senza tablet** (`jarvis/principale.py`, `audio_senza_tablet`): finché non si è mai abbinato un tablet e microfono e
  casse non sono scelti a mano, Jarvis usa quelli del PC. La scelta automatica non si salva in `jarvis.json`: al primo
  tablet abbinato, anche con Jarvis già acceso (`_aspetta_tablet`, ogni 10 s), si torna al tablet. Nella
  configurazione il tablet è «facoltativo», non un passo rosso.
- **Abbinamento finto**: Jarvis e il pannello chiamano le API del pannello con la chiave del tablet; il primo giro dava
  il tablet per «abbinato» anche su un PC che non ne ha mai avuto uno (visto qui: «tablet abbinato: 127.0.0.1»). Ora
  le richieste urllib di Python dal PC stesso non abbinano (`Gestore.livello`); il tablet vero (WebView, app Android)
  sì, anche via USB.
- **«Gemini Live (più veloce)»** nella configurazione prometteva «zero quota Claude» ma lasciava la voce a Haiku: ora
  sceglie il profilo `gemini` (voce e Maverick con Gemini). Con solo Gemini Claude Code e il suo accesso sono
  facoltativi (servono per i compiti lunghi).
- **Errori della prova dal vivo sul portatile** (l'utente: «sta facendo tanti errori»):
  - *«Il lavoro è andato storto» a ogni compito*: l'esecutore riprendeva con `--resume` una sessione che non aveva mai
    scritto il suo registro (chiusa prima del primo turno, o con l'accesso a Claude che mancava): Claude Code
    rispondeva subito `error_during_execution`, per sempre. Ora senza registro si parte da una sessione nuova.
  - *La voce chiusa ogni minuto*: «mostra la conversazione nell'app Claude» (`consegna_app`) chiude la voce per
    passarla all'app; `claude --desktop` falliva («can't run … redirected output», Jarvis ha l'uscita rediretta) e
    ci si riprovava ogni 66 s. Ora `--desktop` parte in una console sua nascosta, dopo un errore la voce si riavvia
    subito e dopo 2 errori non si riprova fino al riavvio. Sul portatile fallisce ancora (non indagato oltre: non si
    apre la tua app Claude su una conversazione di prova).
  - *«Apri la calcolatrice» passato al pilota, 11 s*: il comando istantaneo non toglieva l'articolo («la
    calcolatrice» non è un'app). Ora sì.
  - *«Clicca il tasto 1» in 22 s*: prima di Gemini si leggevano i controlli della finestra davanti con UI
    Automation, e su Chrome ci volevano 10,6 s per non trovare niente. Ora al massimo 1,5 s, poi Gemini.
- **Menu della sfera e «Chiudi Jarvis»** (l'utente: «come faccio a chiudere jarvis? quando clicco sul widget devo
  avere le opzioni tra cui chiudi»): un clic sulla sfera in alto al centro apre sotto la pillola dei pulsanti di
  vetro: *Ferma il lavoro* (solo mentre lavora), *Metti in pausa / Riprendi l'ascolto*, *Apri Symbiodeck*, *Chiudi
  Jarvis*. Si chiude con Esc, cliccando di nuovo la sfera o fuori (quel clic arriva comunque alla finestra sotto), o
  da solo dopo 10 s. Fino alla v4 si prendeva solo il cerchio della sfera; dalla v5 si afferra tutta la pillola
  (vedi «Revisione della v5»).
  La sfera c'è solo mentre Jarvis ascolta, pensa o parla, quindi lo stesso menu è anche nell'**icona di Jarvis vicino
  all'orologio** (clic sinistro o destro), che c'è sempre, anche in pausa. Il gancio sul mouse ora è acceso anche
  quando la sfera si vede (prima solo durante il lavoro); a riposo resta spento.
  - *Chiudi*: Jarvis lascia `jarvis-dati/chiuso-dall-utente` ed esce; il pannello non lo riavvia finché il file
    c'è. **Si riapre aprendo Symbiodeck** (collegamento sul Desktop/Start: `app_desktop.py` toglie il file e Jarvis
    riparte in ~3 s; da amministratore l'attività si rilancia al primo controllo). Il pannello resta acceso (tablet,
    visore, casa).
  - Codice: `sovrimpressione.py` (`voci_menu`, `rettangolo_sfera`, `rettangoli_menu`, `clic_hud` puri e testati;
    icona con `Shell_NotifyIconW` e `TrackPopupMenu`), `/jarvis/interno/menu` → `Jarvis.azione_menu`.
  - *Collegamento Symbiodeck sul portatile* (l'utente: «come faccio a provarlo? non ho un exe?»): qui Jarvis era
    installato a mano e il collegamento mancava; fatto con `pannello.py --collegamenti`. Se il pannello è spento,
    `app_desktop.py` lo avvia con `avvia-pannello.vbs`, che usava il `python.exe` del PATH, senza le librerie di
    Jarvis quando è installato in un venv: ora il vbs riceve il Python dell'app (`python_console`). **Provato**:
    pannello fermato, aperto il collegamento → pannello e Jarvis partiti con il Python del venv; poi l'utente ha
    cliccato «Apri Symbiodeck» dal menu (registro: «menu della sfera: apri»).
  - *Sfera sempre visibile* (l'utente: «ma non vedo il widget di jarvis»): a riposo la sfera era nascosta e non
    c'era niente da cliccare. Ora resta una sfera piccola e ferma (grigia in pausa), che si ridisegna solo quando
    cambia qualcosa; si clicca solo il suo cerchio (raggio 20 px), il resto passa alle finestre sotto. Impostazione
    `sfera_sempre` (predefinita sì) in `jarvis.json`.
  - *«Hey Jarvis» non sentito*: microfono e voce provati con «Prova adesso» (arriva suono, «Eccomi» detto), ma dopo
    le 14:22 nessuna parola chiave. Ora il registro scrive «parola chiave sotto la soglia: 0.xx (serve 0.50)» al
    massimo ogni 3 s, per capire se è la sensibilità, l'eco o il rumore. Causa non ancora trovata.
  - *Sfera trascinabile e campo per scrivere* (l'utente: «permetti di spostare jarvis e di scrivere invece di
    parlare: cliccando su jarvis esce dove scrivere»; «quando scrivo parlo direttamente all'esecutore così non ci
    sono altri mediatori»): la sfera si trascina (premi, sposti di più di 6 px, rilasci; la posizione resta in
    `jarvis-dati/sfera.json`, sempre dentro lo schermo); un clic senza trascinare apre il menu con in cima il campo
    `jarvis/campo_scrivi.py` (finestrella tkinter senza bordi, esclusa dagli screenshot, prende la tastiera con un
    Alt finto). Invio manda il testo a `/jarvis/interno/menu` (azione «scrivi») → `Cervello.affida_scritto`: va
    **dritto all'esecutore**, senza la voce. In fondo allo schermo il menu si apre sopra la sfera.
  - *Ogni compito dice che viene da Maverick* (l'utente: «l'esecutore deve sapere che il comando viene da maverick e
    che ogni comando viene in direzione del controllo del pc»): `ORIGINE_COMANDO` in testa a ogni compito, parlato o
    scritto.
  - **Provato**: la finestrella prende il primo piano (lanciata da sola); dopo il riavvio l'utente ha cliccato la
    sfera e il campo si è aperto (processo `campo_scrivi` nel registro dei processi). Test: posizione, menu sopra o
    sotto, clic nel campo che passa, origine nei compiti.
  - *Ascolto di seguito: voce vicina e contesto* (l'utente: «va bene il microfono aperto per avere una discussione
    più naturale ma deve capire i contesti e anche quando parlo io o una voce lontana della stanza»): il microfono
    resta aperto dopo le risposte, con due filtri sulle frasi senza «Hey Jarvis» (`jarvis/chi_parla.py`):
    1. *Voce vicina*: il volume del parlato delle frasi dette dopo «Hey Jarvis» (la tua voce, alla tua distanza) fa
       da riferimento (`jarvis-dati/voce-utente.json`); una frase di seguito più bassa di 12 dB
       (`margine_voce_db`) si scarta senza trascriverla («voce lontana, non la ascolto» nel registro).
       `filtro_voce_lontana` per spegnerlo.
    2. *Contesto*: la frase trascritta e l'ultima cosa detta da Jarvis vanno a Gemini Flash (o al modello leggero):
       «era rivolta a Jarvis?». «Jarvis» nella frase vale sì senza chiedere; nel dubbio o senza risposta si tiene.
       Caso vero del 2026-12-16: «Well you got it.» preso per la risposta a «vuoi che lo salvi?».
       `filtro_contesto` per spegnerlo.
    **Non provato dal vivo**: serve che l'utente dica «Hey Jarvis» qualche volta per il riferimento della voce.
  - *Nome*: l'utente non vuole il nome del progetto da cui sono venute le idee («non usare quel nome»): il test è
    ora `tests/test_idee_pilota.py`, la sezione «Pilota più preciso e più veloce»; il nome resta solo nei crediti.
- **«Disegna un orologio» non funzionava** (due cause, dal registro e dalla sessione dell'esecutore):
  - *Il pilota non poteva disegnare*: con `coordinate_live="trova"` anche `trascina` doveva partire vicino a un
    punto di `trova`, e per disegnare servono proprio punti scelti a occhio: 5 trascinamenti rifiutati → «3 errori
    consecutivi» → esecutore. Ora i limiti valgono solo per i clic. In più `trova(azione="cliccato")` era un errore:
    ora i verbi coniugati («cliccato», «click», «digita») valgono come l'azione.
  - *L'esecutore aveva «tutti gli strumenti bloccati»*: qui Git è installato solo per l'utente
    (`%LOCALAPPDATA%\Programs\Git`) e Claude Code lo cerca in Program Files; senza Git Bash l'hook della guardia non
    può dare il suo verdetto e Claude Code blocca ogni strumento. Ora `trova_git_bash` lo trova (da `git` nel PATH
    o nei posti soliti) e `CLAUDE_CODE_GIT_BASH_PATH` si passa a Claude Code. Provato a mano con il `claude.exe`
    dell'app e le impostazioni di Jarvis: senza la variabile il comando PowerShell è bloccato, con la variabile va.
**Provato**: `tests/test_senza_tablet.py` (9 test), suite 65 ok; menu e Git Bash anche in `test_senza_tablet`, trascina e verbi in `test_idee_pilota`; dal vivo su questo portatile (Intel UHD, nessun
tablet, Python 3.14 in un venv): Jarvis trova il Claude Code dell'app, «nessun tablet abbinato: microfono e casse del
PC», l'abbinamento non scatta più da solo, la configurazione mostra tablet facoltativo e audio del PC. Corretti anche due
test che dipendevano dal PC (`test_configura` fingeva il tablet con urllib; `test_jarvis_fine_turno` senza
onnxruntime). **Non provato**: una frase vera al microfono, l'accesso a Claude e Maverick con la chiave Gemini (li fa
l'utente), il ritorno al tablet con un tablet vero.

## App desktop v3-v5 e revisione (2026-12-16, sera)
Arrivate su `main` senza aggiornare questo file; riassunte qui dalla lettura del codice.
- **v3**: barra di scrittura con scelta tra esecutore, Maverick e automatico; impronta della voce (`chi_parla.py`,
  `filtro_impronta_voce`) e, in chiamata, risposta solo a «Hey Jarvis» (`filtro_in_chiamata`); configurazione in 7 lingue.
- **Exe e installer**: `Symbiodeck.exe` (solo un avviatore, ~27 KB) e `installer/symbiodeck.iss`.
- **v4**: a riposo la pillola «Controlla PC» al posto della sfera piccola, avviso «Connessione lenta», pillole colorate
  e `frecce_gruppo` nella lavagna.
- **v5**: scheda Conferma / Annulla sullo schermo (solo clic fisici), menu con il tasto destro, `guardia_piano.py`
  (avvisa alla seconda azione uguale, si ferma alla quarta), `apri_url`, «hai capito male», `dottore.py`.

**Revisione della v5**, cosa è stato corretto:
- *Scheda di conferma*: `/jarvis/interno/conferma-hud` accettava la chiave interna, che hanno anche l'esecutore e i
  server MCP. Ora serve `X-Conferma-Hud`, una chiave data solo al processo della sovrimpressione. La guardia chiede
  conferma anche per i comandi che chiamano gli indirizzi delle conferme o leggono quelle chiavi. Resta un limite: un
  programma che gira con lo stesso utente di Windows può leggere la memoria degli altri.
- *`Start-Process`*: chiedeva il tocco anche per il Blocco note, mentre `esecutore.md` dice di usarlo. Ora è ad alto
  rischio solo con shell, script, installatori o `-Verb` (vale anche per `start` e `saps`).
- *Testi lunghi*: `scrivi` rifiutava oltre 1000 caratteri; il limite è 20000.
- *Installer*: prendeva tutta la cartella di lavoro, quindi compilato sul PC avrebbe incluso `android/firma`,
  `casa-login.json`, `xr-certificato` e `sentinella-dati`. Ora prende solo i file tracciati da git (`git archive`).
- *`dottore`*: cercava la chiave Gemini nel file sbagliato e proponeva di installare solo `requirements.txt`.
- *`memoria.py`*: mancava `import sys` proprio nel ramo che deve evitare il blocco all'avvio.
- *Test*: in CI mancava `mss`; sei test stavano dopo il blocco che li lancia e tre file non lanciavano niente, quindi
  risultavano OK senza girare.

## Maverick v6: le 16 demo di Skydive, e la sua revisione (2026-12-17)
Richiesta: «analizza questo video e fai in modo che maverick faccia le stesse cose» (video `vinrBhsbUaE`, *ChatGPT
Skydive Is WILD – 16 New Examples*: Click Speed Test, disegno in Excalidraw, pianoforte QWERTY, rotte curve dell'ATC,
2048 e platformer giocati da solo, traduzione dal vivo…). La v6 (`9782f58`) è arrivata su `main` senza questa sezione.
- `raffica_clic`: fino a 200 clic sullo stesso punto, 15-500 ms l'uno dall'altro. Prima di partire c'è il controllo
  dei pulsanti a rischio (Invia, Elimina, Paga…), poi ogni 5 clic quello del mouse preso dall'utente.
- `trascina_percorso`: trascinamento lungo una polilinea di 2-120 punti (disegno a mano libera, rotte curve). Il
  tasto del mouse si rilascia sempre, anche se il percorso si ferma a metà.
- `tasti(..., durata_ms=)` tiene premuto fino a 3 s; `sequenza_tasti` suona fino a 80 tasti o combinazioni a ritmo
  (`{tasti, durata_ms, pausa_ms}`), senza un giro di rete tra una nota e l'altra. Le combinazioni vietate
  (`win+l`, `alt+f4`, `ctrl+alt+canc`…) sono bloccate anche dentro la sequenza, in `guardia.py` e in `schermo_mcp.py`.
- `sottotitolo`: barra in basso al centro per traduzioni, commenti o quiz (fino a 240 caratteri, 1-30 s). Sotto la
  pillola un piccolo badge mostra il tempo di risposta del pilota Live (es. «1.2 s»).
- Modalità autonoma in `pilota_live.py`: se la richiesta è un gioco o un compito continuo («gioca tu», «gara
  wikipedia», «traduci dal vivo»…) il limite sale a 500 azioni e `GuardiaPiano` a 12 ripetizioni. STOP, Esc ×2 e
  il mouse preso fermano sempre.

**Revisione della v6**, cosa è stato corretto:
- *Freno sulle azioni lunghe*: STOP, doppio Esc e «fermati» fermavano il pilota solo all'azione successiva. Una
  `sequenza_tasti` poteva durare quasi 7 minuti (80 × 3 s tenuti + 2 s di pausa), una raffica lenta 100 s, una
  `attendi` dentro `passi` 5 s. Ora c'è un freno (`frena()` in `schermo_mcp.py`): i piloti nello stesso processo
  lo tirano in `ferma()`/`interrompi()`. Per il server MCP di Claude Code, che gira in un altro processo,
  l'esecutore tocca il file `freno-schermo` (variabile `JARVIS_FRENO`). Raffiche, sequenze, tasti tenuti, percorsi
  e attese lo guardano ogni 50 ms al massimo. Quando scatta rilasciano tasti e mouse, poi rispondono come a una
  presa di controllo (`PRESA_CONTROLLO_UTENTE`), così il modello non riprova.
- *Pulsante sconosciuto*: in `clic`, `clic_qui`, `raffica_clic` e `trascina_percorso` un nome come «left» o
  «Sinistro» diventava un clic sinistro senza il controllo dei pulsanti a rischio, che si fa solo per «sinistro».
  Ora un nome sconosciuto dà errore. In `clic` e `clic_qui` il difetto c'era già prima della v6.
- *`passi`*: le azioni in blocco non conoscevano `raffica_clic`, `trascina_percorso` e `sequenza_tasti`, e
  ignoravano `durata_ms` di `tasti`. Ora le eseguono, e lo schema per Gemini le descrive.
- *Tasti e mouse rilasciati sempre*: se qualcosa si rompe a metà, `_premi` rilascia i tasti già premuti e il vecchio
  `trascina` rilascia il tasto sinistro.
- *Raffica lenta*: dopo 12 s (200 clic a 500 ms) il controllo del mouse preso dall'utente smetteva di funzionare,
  perché Jarvis risultava fermo. Ora la raffica tiene aggiornato il momento dell'ultima azione.
- *Sovrimpressione*: un pacchetto firmato ma malformato (per esempio `secondi` non numerico in un sottotitolo)
  faceva cadere il ciclo dell'HUD. Ora si scarta.

**Provato** (Windows, venv): `tests/tutti.py` tutto verde, con 6 test nuovi in `test_jarvis_v6_skydive16.py`
(11/11): freno a metà sequenza, freno via file su una raffica (stessi clic giù e su), tasto tenuto 3 s mollato in
meno di 1 s, pulsante sconosciuto rifiutato senza nessun clic, azioni nuove dentro `passi` e attesa interrotta,
freno tirato da esecutore, pilota Live e pilota Gemini. **Non provato dal vivo**: lo STOP vero su un Click Speed Test o
un pianoforte nel browser, le 16 demo con Gemini Live.

## Grafica del tablet dopo il vetro (2026-12-18)
Richiesta: «la grafica dell'app del tablet si è rovinata. Quando chiamo Jarvis non passa più nell'altra pagina ma
resta in sovraimpressione. Controlla tutta la UI grafica e sistemala».

Controllata dal vivo sul tablet (WebView 88) con DevTools via adb (`adb forward ... localabstract:webview_devtools_remote_*`),
iniettando i CSS nuovi nella pagina prima di pubblicarli.
- *Jarvis trasparente* (la causa): `vetro.css` dava a `#jarvis` uno sfondo con `var(--j-alone)`, e `--j-alone` era un
  `color-mix()`. Il WebView 88 non conosce `color-mix` (arriva con Chrome 111) e, dato che c'è una `var()`, non scarta
  la regola: la annulla al calcolo. Lo sfondo diventava `none` e il pannello del PC si vedeva sotto Jarvis. Ora l'alone
  ha un colore fisso per ogni stato, `#jarvis` ha anche un `background-color` pieno, e i `color-mix` rimasti (riflesso
  delle schede CPU/FPS/GPU) stanno sotto `@supports`. Anche l'alone della sfera usava `color-mix`.
- *Testata di Jarvis*: con Maverick e Turbo era larga circa 1100 px su 960: Turbo usciva dallo schermo e la ✕ per
  chiudere non si vedeva. Ora si accorciano con i puntini i chip lunghi (modo, quota), i pulsanti non si stringono e
  sotto i 1100 px il sottotitolo del logo sparisce.
- *Impostazioni*: le righe con tante scelte («Profilo dei modelli», 5 pulsanti) uscivano dal bordo e schiacciavano la
  descrizione in una colonna di una parola. Ora il controllo va sotto, a destra, se non ci sta accanto.
- *Conferma*: senza sfocatura vera il foglio semitrasparente lasciava leggere le impostazioni attraverso SÌ e NO. Sul
  tablet (niente `vetro-vero`) ora è pieno.
- *Avviso di Jarvis nascosto*: l'ombra arancione spuntava in alto al centro anche a riposo. Ora è nascosto davvero.
- *Pulsanti Invia (Casa) e Attiva (Sentinella)*: avevano il riempimento di serie del browser (1px 6px), minuscoli.

**Provato** sul tablet: Jarvis a pagina piena, testata intera con la ✕, scheda Impostazioni (65 righe, nessun elemento
fuori dal bordo), conferma, finestre Energia, Casa, Sentinella e Portal. **Non provato**: il flusso con «Hey Jarvis» a
Jarvis acceso (era stato chiuso dal menu della sfera) e la conferma vera mandata dal PC.

## Riapri Jarvis dal tablet (2026-12-18)
Richiesta: «una volta chiuso Maverick dal desktop non riesco più ad aprirlo dal tablet».

«Chiudi Jarvis» (menu della sfera o icona vicino all'orologio) lascia `jarvis-dati/chiuso-dall-utente`, e finché
c'è il custode del pannello non lo riavvia. Lo toglieva solo Symbiodeck sul PC: dal tablet non c'era modo, e
Parla, Maverick, Turbo e Invia parlavano con un Jarvis spento («PC ✕»).
- `pannello.py`: il flusso porta `jarvis_chiuso`; `/api/azione {"tipo": "jarvis", "azione": "riapri"}` toglie il file
  (`riapri_jarvis()`), poi il custode lo rilancia (da amministratore con l'attività pianificata). Dal tablet si può
  solo riaprire.
- Tablet: con Jarvis chiuso la sfera è grigia, il chip dice «JARVIS CHIUSO», lo stato «Chiuso sul PC» e il pulsante
  grande diventa «↻ Riapri». Anche Maverick, Turbo e Invia lo riaprono (il testo resta nel campo). Dopo la richiesta
  il tablet si ricollega ogni 3 s per un minuto.
- Test `tests/test_jarvis_riapri.py`.

**Provato** sul PC di casa col tablet: tocco su «Riapri» alle 21:33:56, Jarvis ripartito e tablet ricollegato
(«PC ✓») alle 21:34:01. Suite `tests/tutti.py` 69 ok.

## Il pannello che cadeva da solo: RivaTuner dentro Python (2026-12-18)
Nel log del guardiano (`server/pannello.log`) ci sono due tipi di «server caduto»:
- **codice -1** (12/12 ×4, 13/12 ×2, 15/12, 18/12 20:27:51 e 21:32:39): non sono cadute. È il codice che lascia
  `Stop-Process`: ognuna coincide, a pochi secondi, con una sessione di Claude Code che riavviava il pannello per
  caricare il codice nuovo (trovate tutte e 9 nelle trascrizioni). Nessun evento di errore in Windows.
- **codice -1073740940** (18/12 21:30:10) = 0xC0000374, heap corrotto: la caduta vera. Windows ha salvato il dump
  (`%LOCALAPPDATA%\CrashDumps\python3.11.exe.4688.dmp`). Sullo stack del thread che cade c'è `RTSSHooks64.dll`, il
  gancio CBT globale di RivaTuner (`RTSSCBTProc`), chiamato dentro una finestra del pannello via ctypes/user32;
  dentro RivaTuner libera memoria (`GetModuleHandleA` → `RtlFreeHeap`) e lì Windows trova l'heap rotto.
  RivaTuner entra in ogni programma con una finestra; il pannello ne ha tre (spegnimento/sospensione, mouse vero,
  dock). Prova sul PC di casa: un Python avviato da wscript, come il pannello, ha `RTSSHooks64.dll` già alla prima
  riga di codice.

Correzione (`server/ganci.py`): `pannello.py` avviato dal guardiano fa solo da lanciatore e rilancia se stesso con
la protezione di Windows **DisableExtensionPoints** accesa dalla nascita (la usano Edge e Chrome: niente ganci
globali, AppInit_DLLs, IME vecchi). Il lanciatore aspetta il figlio e restituisce al guardiano il suo codice di
uscita, quindi il log resta uguale. Il figlio sta in un job object: se si termina il lanciatore muore anche lui (niente
pannello orfano sulla porta), mentre i programmi che il pannello avvia (Jarvis, adb...) escono dal job e sopravvivono
come prima. Non servono permessi di amministratore e RivaTuner non si tocca (gli FPS il pannello li legge dalla
memoria condivisa, senza ganci). Nel log, all'avvio: «ganci globali bloccati dalla nascita del processo»; se il
rilancio non riesce il pannello parte lo stesso e blocca i ganci solo da quel momento. Dopo 2 minuti controlla se una
DLL di ganci è entrata lo stesso e lo scrive. Il rilancio non si fa con `--collegamenti`. Test: `tests/test_ganci.py`.

**Provato** sul PC di casa con RivaTuner acceso: un Python figlio normale con una finestra si prende `RTSSHooks64.dll`,
quello nato protetto no; codici di uscita restituiti interi (0, 7, -1073740940); lanciatore terminato → pannello
figlio terminato, un suo programma figlio ancora vivo; catena vera wscript → `pannello.py` del worktree → figlio
protetto (log «bloccati dalla nascita», poi «server già in esecuzione», codice 0 al VBS). `python tests/tutti.py`:
69 ok, 1 fallito (`test_idee_pilota`, che vuole una finestra in primo piano: in quel momento non ce n'era nessuna,
`GetForegroundWindow` = 0; non tocca il pannello). Pannello vero riavviato alle 22:23:47: nel log «ganci
globali bloccati dalla nascita del processo», sulla porta 47800 il figlio protetto senza `RTSSHooks64.dll` (il
lanciatore la ha, ma aspetta e basta), pagina che risponde. **Non provato**: il pannello acceso per ore con la
protezione, quindi che le cadute con heap corrotto non tornino; il dump mostra dove l'heap è stato trovato
rotto, non con certezza chi l'ha rotto.

Se cade di nuovo: Windows salva già da solo il dump in `%LOCALAPPDATA%\CrashDumps` (python3.11.exe.PID.dmp; il PID è
quello dell'evento 1000 «Errore applicazione»). Sullo stack conta la DLL che non è di Windows né di Python. Attenzione:
su questo PC i registri Applicazione e Sistema vengono svuotati a ogni avvio (evento 104 «File di registro cancellato»
alle 21:38:51), quindi gli eventi 1000/41/1001 vanno letti prima di riavviare. Visti nello stesso giorno, da guardare a
parte: Jarvis cade con 0xC0000005 dentro `pyarrow\arrow.dll` (dump del 16/12 e del 18/12, con e senza RivaTuner), e alle
21:38 il PC si è riavviato per una schermata blu (`C:\Windows\Minidump\121826-19484-01.dmp`, leggibile solo da
amministratore). La caduta di Jarvis in pyarrow è spiegata e corretta nella sezione seguente.

## Jarvis che cadeva dentro pyarrow (2026-12-18)
Sette dump di Jarvis (`python -m jarvis`) in `%LOCALAPPDATA%\CrashDumps`, 16/12 e 18/12, tutti 0xC0000005 nello stesso
punto di `pyarrow\arrow.dll` (+0xbc4ee1, lettura dell'indirizzo 0x18), con e senza RivaTuner. Sono di due tipi:
- **al caricamento di arrow.dll** (`python3.11.exe.PID.dmp`, 73 thread): la callback TLS di arrow.dll parte dentro
  `LoadLibraryExW` e cade. Windows ferma l'eccezione, salva il dump e Jarvis va avanti;
- **all'uscita** (`python3.11.exe(1).PID.dmp`, stesso PID, un solo thread rimasto): la stessa callback rifà lo stesso
  errore e questa volta il processo cade. Sono finite così le uscite del 16/12 verso le 08:16 e del 18/12 alle 20:28
  (dopo «riavvio richiesto») e alle 21:11. Il dump da 260-350 MB richiede un minuto, poi il pannello scrive «jarvis
  (amministratore) non risponde: rilancio l'attività».

Chi porta pyarrow: nessun file di Jarvis lo importa. Lo fa `ciclo_ascolto` con `from openwakeword.model import Model`:
`openwakeword/__init__` importa `custom_verifier_model`, che importa sklearn, che importa pandas 3, che importa
pyarrow 24 (installato per streamlit). Perché cade: arrow.dll contiene mimalloc compilato con lo slot TLS **fisso**
(nel file, `.data` ha già 0x2cf, cioè offset 0x1678 del TEB = slot 63). Lo usa senza chiederlo a Windows (`TlsAlloc`).
In un Python vuoto lo slot 63 è libero e funziona; in Jarvis, con più di 300 DLL (CUDA, onnxruntime, ctranslate2...),
lo slot 63 è già di un'altra DLL. mimalloc legge il puntatore di quella DLL come se fosse suo, trova 0 nel primo campo e
legge 0+0x18. Nel dump lo slot 63 del thread vale davvero un puntatore non suo. Quando non cade, mimalloc può anche
scrivere in quello slot, quindi rovinare i dati dell'altra DLL.

Correzione (`server/jarvis/__init__.py`): appena parte il pacchetto `jarvis`, quindi prima di qualsiasi thread e anche
per `python -m jarvis.allena_parola`, `sys.modules.setdefault("pyarrow", None)`. Così `import pyarrow` dà ImportError e
pandas e sklearn vanno avanti senza (lo prevedono: `PYARROW_INSTALLED = False`). Jarvis pyarrow non lo usa. pyarrow
non si disinstalla: lo vuole streamlit, e gli altri programmi Python continuano a usarlo. Test: `tests/test_jarvis_pyarrow.py`.

**Provato** sul PC di casa: un Python vuoto che prende lo slot 63 con `TlsAlloc` e ci mette un puntatore, poi importa
pandas, cade allo stesso indirizzo (arrow.dll +0xbc4ee1, lettura 0x18, dump identico a quelli di Jarvis) e il processo
esce con 0xC0000005. Con `import jarvis` prima, pandas funziona e arrow.dll non entra nel processo, e non c'è nessun
dump. Con `jarvis` importato, `openwakeword` carica `Model` e `VAD` e calcola un punteggio (pandas e sklearn caricati,
pyarrow no). `python tests/tutti.py`: 70 ok, 1 fallito (`test_idee_pilota`, quello che vuole una finestra in primo
piano). **Non provato**: Jarvis vero rilanciato con la correzione (il rilancio stacca il tablet), quindi un «riavvio
richiesto» senza dump e senza attesa. Se torna un dump in arrow.dll vuol dire che pyarrow è entrato prima del
pacchetto `jarvis`, cioè da un processo avviato in un altro modo. Si vede da `sys.modules["pyarrow"]` che non è `None`.

## Barra di scrittura di Jarvis & Maverick rifatta (2026-12-18)
Richiesta: «sistema la grafica di maverick perché è orrenda e la barra di scrittura è fatta male oltre il widget e
non c'è nessun feedback visivo al passaggio del mouse».

Causa: la barra (`server/jarvis/campo_scrivi.py`, Ctrl+Shift+J o «Scrivi» dal menu della sfera) riceve dalla sfera
un riquadro di 560 × 108 pixel veri, ma i font erano in punti: con lo schermo a 200% un 11 pt diventa 40 px per riga
e il contenuto chiedeva ~180 px. Visto dal vivo: campo tagliato a metà, suggerimento che usciva a destra, pillole
Esecutore/Maverick/Auto e «Invia» proprio invisibili. In più bordo bianco di 1 px, blu e bianchi fuori dallo stile.
- Tutto in pixel veri (come la sfera e il suo menu, font 15 px e 12 px) e misure da `disposizione()`, funzione pura:
  margini uguali di 10 px, campo sopra e piede sotto (pillole a sinistra, «Tab cambia», × e Invia a destra). Se la
  sfera desse un riquadro più grande, `scala()` ingrandisce tutto (fino a 2,5×).
- Il testo lungo va a capo dentro il campo e la finestra si allunga riga per riga fino a 4 righe (conta anche gli a
  capo automatici, non solo gli Invio); oltre scorre dentro il campo.
- Disegno su Canvas con angoli arrotondati; finestra con angoli Windows 11 e bordo grigio sottile via DWM.
- Feedback: ogni pulsante ha normale / mouse sopra / premuto (e la manina). Pillola Maverick anticipa l'ambra al
  passaggio, scelta = ambra piena; Esecutore e Auto scelti = bianco. Invia è spento finché il campo è vuoto, al
  passaggio diventa bianco con contorno ambra, poi «Invio…» → «Inviato ✓» verde o «Non inviato» rosso (prima diceva
  «Inviato» prima ancora di sapere). Campo: contorno grigio, più chiaro col mouse sopra, ambra col fuoco.
- Gli oggetti del Canvas si aggiornano sul posto: cancellare e ricreare quello sotto il mouse fa ripartire `<Enter>`
  all'infinito.
- Test `tests/test_campo_scrivi_grafica.py` (tutto dentro la finestra, niente sovrapposizioni, margini, 1-4 righe,
  scala, stati diversi).

**Provato** dal vivo sul PC di casa (4K al 200%), barra lanciata a mano con `JARVIS_OVERLAY_REGISTRABILE=1` e
porta finta: prima/dopo fotografati, hover su Maverick, Invia e ×, clic su Maverick, testo lungo su 2 righe, 5 righe
che si fermano a 4, «Inviato ✓» verde, chiusura dopo l'invio. Suite `tests/tutti.py` 70 ok (al primo giro 1
fallito, non ripetuto nei due giri dopo). **Non provato**: lo stato rosso «Non inviato» a schermo (lo schermo si è
spento durante la prova) e l'apertura dalla sfera vera con Jarvis acceso.

### Seconda passata: barra e menu come un pannello solo, con lo zoom di Windows (2026-12-19)
Richiesta: «ma non è cambiato niente fa sempre schifo e la barra dove scrivere è fatta malissimo».
- «Non è cambiato niente» era vero: Jarvis gira dalla cartella `pc-panel`, rimasta 2 commit indietro, quindi apriva
  ancora la barra vecchia. Fatto `git pull` lì (nessuna modifica locale sui file tracciati).
- Al 200% del PC di casa barra e menu erano minuscoli (560 px veri = 280 punti). `sovrimpressione.py` legge lo zoom
  all'avvio (`SCALA_UI = GetDpiForSystem() / 96`): barra e voci del menu crescono insieme (al 200% la barra è
  1120 × 216 px e `campo_scrivi` scala font e margini da sola). Sfera e pillola restano com'erano. Nei test
  `SCALA_UI` resta 1, quindi le misure di prima non cambiano.
- Il menu sotto la barra era fatto di pillole blu notte con bordo azzurro, ciascuna staccata, con simboli Unicode
  storti (la pausa erano due blocchi) e il testo che partiva da punti diversi. Ora è una scheda unica scura
  `#18181B` larga come la barra, con le righe, icone di Segoe Fluent Icons in una colonna fissa e il testo allineato;
  «Chiudi Jarvis» in rosso.
- Feedback al passaggio del mouse anche sul menu: ogni giro del ciclo legge il cursore (`voce_menu_sotto()`, stessa
  geometria dei clic) e la riga sotto diventa grigia con l'icona ambra.
- La pillola che compare mentre Maverick lavora (e col menu aperto, «PILOTA LIVE») era un rettangolo blu notte
  col bordo azzurro: ora è una pillola scura arrotondata col pallino colorato, come quella a riposo (stessa
  posizione e misure, quindi i clic non cambiano).
- Test in più in `tests/test_campo_scrivi_grafica.py`: misure a zoom 1 e 2, voci allineate alla barra, voce
  evidenziata = voce che il clic prende, icone per tutte le voci.

**Provato** dal vivo con una sovrimpressione di prova registrabile (script fuori dalla repo, chiusa dopo pochi
secondi, Jarvis vero non toccato): menu, barra e pillola al 200% e hover su «Apri Symbiodeck». `tests/tutti.py`
71 ok + `test_idee_pilota` instabile (dipende dalla finestra in primo piano, da solo passa). **Non provato** con la
sfera vera: la sovrimpressione nuova parte solo quando si riavvia Jarvis (la barra invece si rilancia a ogni
apertura). Finché non si riavvia, la sfera vecchia passa ancora il riquadro piccolo.

## Maverick & Holo Desk unificati, modulari e idee da Mark-LVIII (2026-12-19)
Richiesta: unire **Maverick**, **Turbo**, **Holo Desk (webcam PC)** e **Face Lock (opzionale)** in un solo sistema
modulabile, portare le idee migliori da `Mark-LVIII` (CC BY-NC 4.0, https://github.com/FatihMakes/Mark-LVIII — tutto
riscritto da zero in italiano, zero copia codice; modelli ONNX Apache-2.0/MIT scaricati da `opencv/opencv_zoo` in
`server/holodesk-modelli/`, fuori da git), conferme gestuali **solo su comandi reversibili**, UI omogenea con
configurazione e tutorial interattivi, e test direttamente sul PC di casa.

### Moduli aggiunti e integrati
- **`server/webcam.py`**: enumerazione webcam per **nome** (DirectShow vs Media Foundation: distingue automaticamente
  la `Depstech webcam` fisica dalle 7 camere virtuali presenti sul PC), apertura veloce via **PyAV DirectShow MJPG**
  (0,73 s, **30 fps reali** a 1280×720; funziona anche con `opencv-python-headless` 5.1.0), fallback MSMF/DSHOW,
  `sta_filmando()` anti-freeze e `occupata_da()` via registro Windows.
- **`server/holodesk_processo.py`**: tracking locale fino a **2 mani / 21 punti** con `cv2.dnn` e modelli ONNX
  Apache-2.0 (`palm_detection_mediapipe_2023feb.onnx`, `handpose_estimation_mediapipe_2023feb.onnx`, download
  automatico con verifica SHA-256; zero `mediapipe`). Filtro adattivo anti-tremolio, pizzico con isteresi, swipe e
  timestamp `inizio_gesto`.
- **`server/jarvis/holodesk.py`**: orchestratore unificato (`maverick_attivo`, `turbo`, `holodesk_attivo`,
  `modalita_3d`, `facelock`). Accendere Holo Desk o Turbo abilita automaticamente le capacità di Maverick; si registra
  in `contesto_attivo` / `ospite_pannello` così i comandi vocali agiscono dentro Holo Desk; alla chiusura rilascia
  subito webcam e buffer JPEG.
- **`server/jarvis/esito.py`**: contratto a 5 stati (`fatto`, `non_verificato`, `fallito`, `avviato`, `chiedi`) e
  wrapper `non_fidato` / `srotola` con neutralizzazione delimitatori.
- **`server/jarvis/contesto_attivo.py`**: contesto effimero di fine turno (iniettato in `principale._per_jarvis`) +
  instradatore `ospite_pannello`.
- **`server/jarvis/conferma.py`**: porta di conferma non bloccante con guardia temporale `conferma_da` e flag
  `reversibile`: i **gesti (pollice su/giù)** confermano o annullano **solo comandi reversibili** iniziati *dopo* la
  comparsa della richiesta; i comandi irreversibili esigono clic fisico.
- **`server/jarvis/finestre.py` + tool MCP `controlla_finestra` / `annulla_azione`**: gestione finestre per nome app
  (`elenca`, `porta_davanti`, `riduci`, `massimizza`, `ripristina`, `affianca_sx/dx`, `sposta_monitor`, `chiudi`,
  `chiudi_altre` con conferma), esclusione dell'intero albero PID di Jarvis, compensazione bordi invisibili DWM
  (`attr 9`), rilettura di verifica (`esito.*`) e undo in `AnnullaAzioni` (`server/jarvis/annulla.py`, max 10 azioni).
- **`server/jarvis/meteo.py`**: meteo reale **MET Norway** (CC BY 4.0) + Nominatim con cache, `If-Modified-Since` e
  supporto certificati `certifi` (zero chiavi API).
- **`server/jarvis/dispositivi_audio.py`**: selezione microfoni/casse per **nome** (unica host API WASAPI deduplicata)
  + misuratore RMS live.
- **`server/segreti.py`**: cifratura segreti a riposo su Windows con **DPAPI** (`dpapi1:<b64>`, entropia legata al nome
  chiave, lettura trasparente dei valori legacy in chiaro).
- **`server/jarvis/routine.py`**: `ore_silenzio` (blocca iniziative spontanee, lascia suonare promemoria ad ora esatta)
  e finestre di grazia (`grazia`).
- **`server/jarvis/compiti.py`, `ricerca.py`, `agenti/{generale,ricercatore}.md`**: compiti in background con
  checkpoint su disco e ricerca con verifica letterale delle citazioni; gli agenti web non ricevono mai la memoria.
- **`server/jarvis/facelock.py`**: **Face Lock opzionale** (spento di default; richiede obbligatoriamente PIN salato
  PBKDF2 prima di potersi attivare, rallentamento progressivo anti-forza bruta, `YuNet` + `SFace`).
- **UI unificata, modulabile e con tutorial** (`web/holodesk.{html,css,js}`, `web/moduli.html`, `web/app.html`,
  `server/pannello.py`, 7 lingue in `web/lingue/*.json`): barra unificata Maverick/Turbo/Holo Desk/Face Lock, 6
  pannelli trascinabili/ridimensionabili (Maverick Live, Telemetria, Meteo, Nucleo 3D `three.min.js`, Compiti, Note),
  modalità `?demo=1` col mouse, tutorial interattivo passo-passo e hub **Moduli e Tutorial** per configurare e provare
  ogni singola funzione. `web/vetro.css` del tablet lasciato sicuro per WebView 88.

### Provato e non provato
- **Provato dal vivo sul PC di casa (Windows 11, Python 3.11.9, 4K al 200% DPI)**:
  - `Depstech webcam` reale: apertura `0,73 s`, **29,5–30,0 fps**, `62 frame / 2 s`, rilascio pulito (`jpeg_after=0`).
  - Tracker ONNX `cv2.dnn` reale su 15 frame: media **5,2–16 ms/frame**, modelli `YuNet`+`SFace` caricati correttamente.
  - Meteo reale `MET Norway` (Roma): `16,3 °C Nuvoloso` (`certifi`).
  - DPAPI round-trip su Windows, `finestre.elenca_finestre()` (4 finestre reali), `dispositivi_audio.elenca()`.
  - Smoke test HTTP su porta locale temporanea: 13/13 endpoint `200 OK` (`/holodesk`, `/moduli`, `/app`, `/api/*`) +
    POST `avvia(demo)`/`ferma`.
  - Test: `tests/test_holodesk_suite.py` **14/14 OK**, `tests/banco_strumenti.py` **8/8 OK**, `tests/test_lingue.py`
    **5/5 OK**, `tests/test_idee_pilota.py` **8/8 OK**, `tests/tutti.py` **71/73** al primo giro (poi sistemati
    `test_lingue` e verificato `test_idee_pilota` da solo), `py_compile` 18/18 OK.
- **Non provato**:
  - Interazione fisica con la mano davanti alla webcam in diretta dentro Edge `--app=` (verificato tracking su frame
    reali della webcam e rendering HTTP, ma non ancora una sessione visiva manuale completa con pizzico/doppio pizzico).
  - Riavvio dei processi elevati già attivi (`pannello.py` e Jarvis) per caricare i nuovi file in produzione.

## Holo Desk VR: Air Mouse mani, drag&drop file/cartelle e pinch-to-zoom (2026-12-19)
Richiesta: gesture stile visore VR in Holo Desk per prendere cartelle e file del PC con le mani, muovere il mouse reale,
spostare e ridimensionare, e fare **pinch-in / pinch-out** come sui pannelli touch.
- **`server/jarvis/holodesk_mouse.py` (`MouseManiVR`)**:
  - **1 mano**: cursore smussato sul monitor principale con margine attivo `0.12..0.88`; **`pinch` rapido** = clic
    sinistro; **doppio `pinch`** (< 0,48 s) = doppio clic (apre file/cartelle); **`pinch` tenuto** = **drag & drop**
    reale (sposta cartelle, file e barre finestre di Windows); **`pinch_medio`** (pollice+medio) = clic destro;
    **`vittoria`** su/giù = scroll fluido.
  - **2 mani in `pinch`**: **pinch-out / pinch-in** manda `Ctrl + Rotella` (zoom icone/browser/Explorer/foto) oppure,
    con `Zoom: Finestra`, ridimensiona direttamente la finestra attiva (`SetWindowPos`). In Holo Desk ridimensiona
    anche la griglia icone del pannello **File PC** e il Nucleo 3D.
  - **Sicurezza**: spostare il mouse fisico mette in pausa automatica `MouseManiVR` per 3 s; `Esc`/chiusura rilascia
    sempre il tasto sinistro (`LEFTUP`).
- **`server/holodesk_processo.py`**: aggiunto `pinch_medio` (pollice+medio) per il tasto destro.
- **`server/jarvis/holodesk.py` + `server/pannello.py`**: browser file sicuro dentro la cartella utente
  (`/api/holodesk/file`, `/api/holodesk/file/azione`: elenca, apri, sposta con **`AnnullaAzioni`**, blocca percorsi
  di sistema fuori da Home), toggle `mouse_mani` e `mouse_zoom_modo`.
- **`web/holodesk.{html,css,js}` + `web/moduli.html`**: pannello fluttuante **📁 File e Cartelle PC** con drag&drop
  su sottocartelle e zoom icone (`−`/`+`/`Ctrl+Rotella`/pinch 2 mani), raggio laser tra le due mani durante il
  pinch-zoom, pillola azione VR (`CLIC`, `DOPPIO CLIC`, `TRASCINA`, `CLIC DESTRO`, `ZOOM +/−`, `FINESTRA +/−`),
  toggle **`🖱️ Mouse Mani`**, **`Zoom: Rotella/Finestra`**, **`Sfondo`** (cam piena / scura) e tutorial aggiornato.
- **Provato**: `tests/test_holodesk_mouse.py` **6/6 OK**, `tests/test_holodesk_suite.py` **14/14 OK**, `py_compile` OK.
  **Non provato**: sessione manuale completa con le due mani davanti alla `Depstech webcam` sul desktop reale.

### Touch OS su tutto Windows (overlay trasparente click-through, 2026-12-19)
Richiesta: far funzionare il controllo mani non solo dentro il desktop virtuale Holo Desk, ma su **tutto il sistema
operativo**, come un monitor touch comandato con la telecamera.
- **`server/holodesk_overlay.py`**: tre finestre Win32 layered click-through (`WS_EX_LAYERED | WS_EX_TRANSPARENT |
  WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE`, `WDA_EXCLUDEFROMCAPTURE`, scalate al DPI 200%, renderizzate
  con Pillow premoltiplicato + `UpdateLayeredWindow`): **cursore mano 1**, **cursore mano 2** e **pillola `TOUCH OS`**
  in alto al centro (stato, fps, azione VR, `Esc×2 esci`).
- Comunicazione a latenza minima via **UDP loopback (`127.0.0.1:47825`)** da `server/jarvis/holodesk.py`; nessun
  hook tastiera invasivo (`GetAsyncKeyState` su `Esc×2`).
- Toggle **`🖥️ Touch OS`** aggiunto in `web/holodesk.html`, `web/app.html` (sidebar unificata), `web/moduli.html`
  e 6 traduzioni `web/lingue/*.json`.
- **Provato**: test dal vivo su monitor 4K al 200% DPI con pacchetti UDP finti (2 mani, pinch, `ZOOM +`, uscita pulita
  codice `0`), `test_lingue.py` **5/5 OK**, `test_holodesk_mouse.py` **6/6 OK**, `test_holodesk_suite.py` **14/14 OK**.

## Revisione di Holo Desk, Touch OS e Compiti (2026-12-19, Claude Code sul PC di casa)
Richiesta: «symbiodeck è stato aggiornato su questo pc con nuove funzioni. verifica tutto e correggi cose che non vanno.
implementa altre cose che ti vengono in mente». Riletto il lavoro di Antigravity (`d375026`, `5978612`, `c214946`),
provato le pagine nel browser e il pannello vero. Difetti trovati e corretti:
- **I comandi «a Maverick» di Holo Desk andavano alla voce.** Il pannello mandava `{"destinazione": "maverick"}` a
  `/jarvis/scrivi`, che la ignorava. Ora `/jarvis/scrivi` con `destinazione` `maverick`/`esecutore`/`auto` fa come il
  campo della sfera (`azione_menu("scrivi", …)`); senza destinazione (tablet, telefono) resta tutto come prima.
- **Le azioni di Holo Desk erano aperte alla chiave del tablet**: accendere webcam, mouse con le mani, Touch OS e
  mandare comandi a Maverick. Sul PC di casa la chiave del tablet è ancora quella dei test (pubblica nella repo), quindi
  era un telecomando per chiunque in rete. Ora `POST /api/holodesk/azione`, `/api/compiti` e `/api/compiti/ferma`
  vogliono la chiave del PC (solo dal PC stesso). Nessuna pagina del tablet le usa.
- **«Compiti & Ricerca profonda» era un segnaposto** (scriveva solo «Analisi richiesta: …» e segnava «fatto»). Ora il
  compito va all'esecutore di Jarvis (`/jarvis/scrivi`, destinazione `esecutore`, con le istruzioni dell'agente): in
  coda o in parallelo se è già al lavoro, risultato nella chat di Jarvis. Con Jarvis spento il compito risulta
  «fallito», non «fatto».
- **Nucleo 3D vuoto**: `three.min.js` è un modulo ES (lo stesso di `xr.js`) e `holodesk.html` lo caricava come script
  normale («Unexpected token 'export'»). Ora `<script type="module">` mette `window.THREE` e avvisa la pagina.
- **Telemetria «NaN%»**: la pagina leggeva `tel.cpu` come numero; il campionatore manda gruppi (`cpu.carico`,
  `ram.usata/totale`, `fps.ora`).
- **La webcam si accendeva da sola** a ogni apertura della pagina Holo Desk, quindi anche a ogni avvio di Symbiodeck se
  l'ultima scheda vista era Holo Desk, e restava accesa dopo aver chiuso l'app. Ora si accende col pulsante (o con
  `?avvia=1`, che usa «Apri Holo Desk» in Moduli, o in demo) e chiudere la pagina la spegne (`sendBeacon`), tranne
  con Touch OS acceso. Il video si riaggancia quando Holo Desk si riaccende da fuori pagina; senza video niente icona
  di immagine rotta.
- **Webcam chiusa sotto i piedi del decoder**: `ferma_holodesk` chiudeva il contenitore PyAV mentre il thread della
  webcam poteva essere ancora dentro `leggi()`. Ora la chiude solo il suo thread; spento e riacceso di fila aspetta che
  il giro vecchio sia finito (prima restava «acceso» senza webcam).
- **Overlay Touch OS orfano**: esce dal job del pannello, quindi se il pannello cadeva restava sullo schermo coi
  cursori fermi e la porta UDP occupata. Ora riceve `--genitore <pid>` e si chiude entro un secondo se il pannello
  muore; blocca anche i ganci globali come il pannello (RivaTuner, vedi `ganci.py`).
- Barra in alto di Holo Desk: con la finestra stretta Annulla/Tutorial/Esc finivano fuori, con una barra di scorrimento
  grigia; ora le pillole vanno a capo. Link «Tutorial» in Moduli leggibili (erano blu scuro su fondo scuro).
- `test_idee_pilota` falliva quando Windows non ha nessuna finestra in primo piano (succede, anche a metà suite): ora
  controlla la modalità «una sola app» solo se c'è un'app davanti.

Aggiunto:
- L'anello della mano di Touch OS sta dove il mouse VR ha messo davvero la freccia di Windows (dopo margine e
  smorzamento, `MouseManiVR.cursore_normalizzato()`), non sul punto grezzo della webcam: prima si vedevano due puntatori.
- Holo Desk parte con Maverick e Turbo letti da Jarvis (`/jarvis/stato`), non sempre «Maverick acceso»; e accendere
  Holo Desk accende il pilota anche in Jarvis, non solo nel pulsante.

Test: `tests/test_holodesk_revisione.py` (8). `tests/tutti.py`: 75/75 dopo la correzione di `test_idee_pilota`.
**Provato**: pagine Holo Desk e Moduli nel browser col pannello vero (3D, telemetria, meteo, file, barra), overlay
che si chiude quando muore il processo genitore, pannello e Jarvis riavviati (Jarvis ripartito in ~50 s, tablet
ricollegato). **Non provato**: comando a Maverick da Holo Desk eseguito dal pilota vero, compito vero affidato
all'esecutore, Touch OS con le mani davanti alla webcam.
**Chiavi cambiate** (stesso giorno, su richiesta «sì, cambiale»): sul PC di casa le chiavi erano ancora
`tablet-prova`/`pc-prova` dei test. Nuova chiave del PC (scritta in `config.json` a pannello fermo, il guardiano lo
rilancia) e «Nuova chiave» del tablet (`/api/pc/chiave/nuova`); collegamenti rifatti con `pannello.py --collegamenti`.
Le vecchie ora danno 401 su pannello e Jarvis. Il tablet (adb via cavo «offline») si è riabbinato in Wi-Fi col codice
confermato dall'utente sullo schermo; ricollegato a pannello e Jarvis. **Da rifare a mano**: visore e app iPhone
(riabbinamento), e riaprire l'app Symbiodeck se era aperta (usava la chiave vecchia nell'indirizzo). Il tablet si è riavviato alle 14:43 dal
menu di spegnimento (non un crash): batteria al 18% caricata a 500 mA dalla porta USB del PC, serve un alimentatore
da muro.

### Holo Desk e Touch OS che non facevano niente / bloccavano tutto (2026-12-19, sera)
L'utente: «touch os e holo desk non funzionano in nessun modo», «con holo desk non riesco a prendere niente e non fa
nulla. appena attivo touch os si blocca tutto». Provato dal vivo con la mano dell'utente davanti alla Depstech:
- **I modelli funzionavano** (palmo 0,96, mano 0,995), ma i punti della mano uscivano come `numpy.float32`
  (`cv2.invertAffineTransform` dà float32 e con NumPy 2 i conti restano float32), che `json` non sa scrivere. Alla
  prima mano: `/api/holodesk/stato` chiudeva la connessione, il flusso SSE della pagina si fermava (Holo Desk immobile)
  e, con Touch OS, l'invio del pacchetto UDP all'overlay faceva cadere il thread della webcam **col tasto sinistro del
  mouse VR ancora premuto** (un pizzico in corso): Windows restava in un trascinamento infinito, «si blocca tutto».
  Ora `holodesk_processo.py` dà solo numeri Python; in più un fotogramma che va storto non ferma il giro (dopo 30
  errori di fila sì), a ogni fine del giro il mouse VR viene rilasciato e Touch OS spento, e SSE/UDP scrivono i numeri
  numpy con `default=float`.
- **Solo indice alzato = clic destro**: col dito puntato il pollice appoggia sul medio piegato e diventava
  `pinch_medio`. Ora pollice+medio vale solo con anulare o mignolo stesi.
- **Mano aperta letta come «quattro dita»** (il pollice verso la webcam non risulta aperto): `01111` ora è
  `mano_aperta`, così lo swipe funziona.
- Test: `test_mano_rilevata_si_scrive_in_json` (modelli finti, fallisce col codice di prima), casi nuovi in
  `test_holodesk_mouse.py`.
**Provato dal vivo**: gesti letti in Holo Desk (mano aperta, pizzico, indice); Touch OS acceso 30 s con la mano
dell'utente: clic, prese e trascinamenti, pannello sempre pronto (1-27 ms), tasto rilasciato allo spegnimento.
**Non provato**: i pannelli di Holo Desk presi col pizzico nella pagina, Esc×2 durante un trascinamento.

**Calibrazione della mano** («ho spostato la camera perché non prendeva tutto il corpo»): con la camera più lontana la
mano si muoveva in un pezzo piccolo dell'inquadratura (misurato: x 0,54-0,71, y 0,41-0,61) e coi margini fissi
0,12-0,88 il cursore restava in un quadrato al centro. Nuovo pulsante **🎯 Calibra** in Holo Desk
(`{"azione": "calibra"}`): per 5 s si muove la mano fin dove è comodo, il mouse VR resta fermo; la zona (5°-95°
percentile, con un piccolo bordo) diventa tutto lo schermo, salvata in `jarvis-dati/holodesk-zona.json` e usata anche
dall'overlay di Touch OS; `calibra_azzera` torna ai margini di serie. Provato dal vivo: calibrazione con 169 punti,
poi Touch OS 30 s col cursore da bordo a bordo in orizzontale (in verticale fin dove l'utente è arrivato).

**Clic falsi e angoli in alto** («prende click quando non deve e in alto a sinistra e in alto a destra non va»).
Misurato dal vivo: dopo la calibrazione l'utente si era spostato (mano a x 0,60-0,77 invece di 0,47-0,63), quindi un
lato restava irraggiungibile; i clic falsi erano l'indice che si piega abbassando la mano (distanza pollice-indice
0,29-0,31 con soglia 0,32) e pizzichi di un istante a mano in movimento. Corretto:
- **la zona segue la mano**: oltre un bordo si sposta con lei, il cursore resta sul bordo e torna indietro subito;
- **cursore sulle nocche** di indice e medio (punti 5 e 9) invece che sulla punta dell'indice: non salta col pizzico
  né scende piegando il dito (le calibrazioni vecchie, fatte con la punta, vengono ignorate: `"punto": "nocche"`);
- **clic più sicuri**: soglia del pizzico 0,25 (rilascio 0,42), il tasto si preme solo dopo 80 ms di pizzico a mano
  quasi ferma (sotto 0,35 inquadrature/s) e si rilascia dopo 2 fotogrammi senza pizzico (un fotogramma ballerino non
  fa cadere un trascinamento);
- zona di serie al centro grande il 40% dell'inquadratura (margine 0,30), «Calibra» la adatta.
Provato dal vivo: nuova calibrazione, poi Touch OS 30 s: raggiunti tutti e 4 gli angoli, pannello sempre pronto.
Da sentire dall'utente: se i clic falsi sono spariti.

### Mani ripensate: tocco vero, clic precisi, due mani, mira dal desktop e menu a V (2026-12-19, notte)
L'utente: «riesco a spostare il mouse ma quando cerco di cliccare [...] non fa il click in modo preciso e si sposta o
resta premuto. inoltre deve funzionare come un multi touch [...] pinch to zoom. stessa cosa su holo desk. sposta
cartelle e niente piu [...] quando maverick è attivo ha consapevolezza del desktop e traduce gli gesture [...] ripensa
massivamente». Motore riscritto (`server/jarvis/holodesk_mouse.py`, stessi nomi di classe), uguale per Holo Desk,
Mouse Mani e Touch OS:
- **Tocco vero di Windows** (`holodesk_tocco.py`, InjectTouchInput, fino a 2 contatti): misurato che da un processo non
  DPI-aware le coordinate sono **logiche**, e che i flag PRIMARY/CONFIDENCE danno errore 87.
- **Clic preciso**: il punto si blocca dov'era la mano ~0,1 s prima del pizzico (pizzicare sposta la mano); si decide al
  rilascio: fermo = **clic**, oltre **mezzo palmo** = trascinamento (misurato: un pizzico «da clic» sposta la mano fino
  a 0,34 palmi), tenuto 1 s = **tasto destro**, due clic entro 1 s e 60 px = **doppio clic** nello stesso punto. Niente
  resta premuto: mano persa per 4 fotogrammi = rilascio.
- **Trascinamento secondo cosa c'è sotto**: su icone, file, schede, barre del titolo e finestre di Esplora col mouse
  (sposta), sul resto col dito vero (scorre pagine e liste).
- **Due mani**: con entrambe che pizzicano, di serie **Ctrl+rotella** sul punto indicato (zoom che funziona ovunque,
  Firefox senza touch screen ignora il pinch iniettato); in modalità «Dita» due tocchi veri (pinch e rotazione), in
  «Finestra» ridimensiona. Pulsante «Due mani: Zoom/Dita/Finestra» in Holo Desk.
- **Mira assistita dal desktop** con Maverick acceso (`holodesk_bersagli.py`, UI Automation in un thread DPI-aware):
  il pizzico vicino a un pulsante, una voce o un link va al suo centro; la cornice viola del bersaglio si vede
  nell'overlay e nella pagina, e Jarvis sa cosa stai indicando (contesto di Maverick).
- **Maverick e mani insieme**: `pannello.py` legge `/jarvis/stato` ogni 0,4 s; mentre il pilota lavora le mani si
  fermano (HUD «MAVERICK AL LAVORO»), così il cursore non lo disturba.
- **Zona grande quanto la mano** (scalata sulla distanza polso-nocca, la calibrazione salva anche `k_palmi`), mano
  principale stabile (il tracker teneva gli slot in ordine di punteggio, che cambiava).
- **Holo Desk**: i pannelli si toccano davvero (un tocco apre cartelle ed elementi), niente più spostamento in JS.
- **Menu rapido a V** (`holodesk_menu.py`, «vorrei si aprisse un menu contestuale come su meta quest»): V (indice e
  medio alzati, palmo verso la camera) ferma 0,5 s, il puntatore resta fermo; anello di 5 voci disegnato con Pillow
  nell'overlay (Desktop = Win+D, Start, Esplora file = Win+E, Browser predefinito dal registro, Impostazioni =
  `ms-settings:`); si punta la voce e si pizzica, un pizzico fuori o 8 s lo chiudono. Scartati dal vivo: palmo girato
  verso di sé (il segno del «dorso» era negativo anche puntando: il menu si apriva da solo), scelta ruotando il polso
  (imprecisa, apriva voci non chieste), dita puntate verso la camera (viste di punta sembrano un pizzico). La V non
  scorre più (tenendola ferma partiva lo scorrimento): per scorrere si pizzica e si trascina.
**Provato dal vivo** (Touch OS 60 s con Maverick acceso): 12 clic, doppio clic, tasto destro, trascinamenti e zoom a due
mani; poi il menu: aperto 5 volte, scelti Esplora file (2), Browser, Start, una chiusura senza scelta; pannello sempre
pronto. Suite completa 75 ok. **Trovato**: Maverick risultava spento in `jarvis.json` (alle 18:52), riacceso durante le
prove. **Non provato**: Impostazioni e Desktop dal menu, il menu nella pagina di Holo Desk (solo disegnato), due dita
vere su un'app touch.


### Holo Desk ovunque, Holo Start e app a schermo intero (2026-12-20)

Richieste: «le stesse cose però le devi portare su holo desk [...] e replica tutte le funzioni del sistema operativo»,
poi «non riesco ad andare in tutto lo schermo. usa il mouse», «quando attivo holodesk deve funzionare in tutto windows».
- **Holo Desk acceso = mani ovunque**. Con la pagina di Holo Desk (o l'app «Symbiodeck») davanti, il motore lavora in
  pixel della pagina con `DriverPagina`: clic, doppio clic e dita giù/muovi/su diventano eventi numerati
  (`eventi_pagina` nello stato SSE) che la pagina esegue sotto il cerchio della mano, con mira sul pulsante più
  vicino entro 34 px. Il mouse vero non si muove e la zona della mano copre tutta la pagina. In qualsiasi altra
  finestra le mani diventano tocchi veri di Windows (`mouse_vr.sistema`), con l'overlay di Touch OS che disegna
  mani e menu a V. Sulla pagina l'overlay si nasconde; Esc×2 sull'overlay spegne Holo Desk.
- **Sulla pagina**: dito giù e su senza spostarsi = tocco (anche lento); trascinare scorre le liste; su un file o una
  cartella lo sposta: vale la cartella sotto il dito o la più vicina entro 40 px. La presa ferma per 0,45 s «prende»
  invece del tasto destro, che lì non serve. Lo zoom a due mani colpisce cosa sta sotto il primo dito.
- **Holo Start** (`web/holodesk-start.js`, `server/jarvis/holodesk_sistema.py`): App (le app del menu Start con le
  loro icone vere, ricerca, lettere, «usate spesso»), Finestre (porta davanti, riduci, ingrandisci, metà sinistra o
  destra, chiudi con conferma; ora ci sono anche le finestre ridotte a icona), Rapide (volume, tema, multimedia, tasti
  di Windows, pagine di Impostazioni, energia con conferma per riavvio e spegnimento). Si apre dal dock o dal menu a V
  (6 voci, nuova «Finestre»); sulla pagina il menu apre le viste di Holo Start, fuori agisce su Windows.
- **App Symbiodeck**: cliccare Holo Desk va a schermo intero senza barra laterale («⟵ App» torna indietro, ⛶ schermo
  intero). La barra dei pannelli (Start, File PC, Compiti, Note…) sta in alto, sotto la barra principale.
- **App da amministratore** (es. FIFA Mod Manager): Windows (UIPI) scarta gli input iniettati da un programma normale.
  Ora il motore lo riconosce (`finestra_protetta`), ferma le mani e mostra un avviso rosso. Prima i tocchi restavano a
  metà e l'input «impazziva». L'iniettore tiene il conto dei contatti giù e annulla quelli rimasti appesi.
- Diagnosi: la pagina manda al PC cosa ha toccato davvero (`diag_pagina`, letto con l'azione `diag_leggi`).
- **Pagina o Windows con calma** (`_scegli_pagina`): misurato che le mani passavano metà del tempo da un modo all'altro
  (basta un'altra finestra davanti un attimo, anche l'app di Claude) e ogni cambio interrompeva il gesto. Ora mai a
  metà di un gesto, verso Windows solo dopo 0,6 s, verso la pagina subito; durante l'attesa le mani restano vive.
- Le mani (canvas, menu a V, onde dei tocchi) sono disegnate sopra tutto: prima erano sotto Holo Start e le
  impostazioni e si puntava alla cieca. Trascinare scorre la lista di Holo Start aperta da qualunque punto.
- Ricaricare la pagina (Ctrl+R/F5) non spegne più Holo Desk: la chiusura spegne dopo 5 s solo se la pagina non torna
  (`ferma_uscita`).
Provato: 75/75 test; eventi della pagina provati nel browser (tocco su app e finestre, scorrimento, zoom, spostamento
di una cartella); prove dal vivo con l'utente: menu a V aperto, mani su tutto Windows, overlay attivo. Le cartelle e
i tocchi in Holo Start andavano ancora male. Da confermare dal vivo: tocco = giù e su da fermo, mani sopra Holo Start,
scorrimento, cambio di modo con calma. Ancora aperto: il puntatore che in pagina resta spesso sul bordo sinistro.
**Pannello da amministratore** (sì dell'utente, 2026-12-20): l'attività «Pannello PC» ora parte con i privilegi più
elevati, così le mani toccano anche le app elevate (FIFA Mod Manager). Per riavviarlo da una shell normale c'è
`POST /api/pc/riavvia-pannello` (solo dal PC stesso): il pannello esce con codice 3 e `avvia-pannello.vbs` lo
rilancia. Altre analisi in autonomia: passaggio pagina/Windows con calma, Ctrl+R che non spegne, endpoint e log
controllati.

## Il tablet non si riaccendeva all'accensione del PC (2026-12-20, app 1.17.1)
Richiesta dell'utente: «il tablet non ha aperto l app dopo l accensione del pc». PC acceso alle 21:25, tablet rimasto a
schermo spento.
- **Causa**: alle 21:27:02 la simbiosi ha deciso «PC acceso: riaccendo lo schermo», ma l'accensione passava dal thread
  principale dell'app (`principale.post`), che a schermo spento è rimasto fermo per minuti: Android non ha mai
  ricevuto il risveglio (`mLastWakeTime` fermo alle 20:28). Prova: il riabbinamento trovato alle 21:26:59 («PC trovato
  in HTTPS») è stato eseguito solo alle 21:35:16, insieme all'accensione e a uno «spegni» vecchio (`lockNow`) che ha
  rispento lo schermo 25 ms dopo averlo acceso.
- **Correzione** (`Applicazione.java`, `Simbiosi.java`): accendere e spegnere lo schermo si fa direttamente dal thread
  della simbiosi (wake lock con `ACQUIRE_CAUSES_WAKEUP`, `lockNow` e `startActivity` vanno da ogni thread). Dopo
  «riaccendo lo schermo» la simbiosi controlla ogni 2 s che lo schermo sia acceso davvero (`isInteractive`) e, se no,
  riprova ogni 4 s fino a 5 volte; smette appena lo vede acceso, così se poi lo spegne l'utente resta spento. Dopo un
  riabbinamento la simbiosi nuova eredita «schermo spento per via del PC» (prima ripartiva da «acceso» e non lo
  riaccendeva più).
- **Provato** sul tablet vero con la 1.17.1: tutto il traffico verso il PC bloccato con `iptables` (come un PC spento),
  il tablet spegne lo schermo («PC muto»), dopo oltre 2 minuti si riapre il traffico e lo schermo si riaccende con il
  pannello davanti 3 ms dopo «riaccendo lo schermo», senza «spegni» in coda. **Non provato**: un'accensione vera del PC
  da spento con la 1.17.1.
- Release **v1.17.1** con `PannelloPC.apk` (stessa firma della v1.17.0).
- Visto ma non toccato: SystemUI del tablet va in ANR (`TIME_TICK`) e si riavvia ogni 3-10 minuti dalle 15:19 del
  2026-12-20 (`KeyguardBouncer onFullyShown when view was null`); col flusso bloccato il tablet ritrova il PC con
  l'abbinamento UDP e ricrea la simbiosi ogni 10 s.

## Piano di upgrade, primo giro: punti 1-4, 16, 17 e 18 (2026-12-23)
Richieste dell'utente: «serve una revisione del progetto e un upgrade generale a tutto», «mancano miglioramenti delle
funzionalità», «attua i miglioramenti» (piano in 28 punti nella memoria condivisa).
- **1. Privilegi** (`server/avvio_normale.py`): il pannello resta amministratore per le mani di Holo Desk, ma quello che apre
  (app, giochi, siti, file, Holo Start) e Jarvis, se lo avvia lui, partono con il token di Esplora risorse, cioè senza
  privilegi. Se Windows rifiuta: le app passano da `explorer.exe`; Jarvis parte come prima e il registro lo dice. L'attività
  «Pannello PC - Jarvis» (Jarvis da amministratore, scelta a parte) non cambia.
- **2. Guardia** (`guardia.py`): ora chiedono conferma anche `rm` dentro cicli, `bash -c`, `xargs` e `find -exec/-delete`,
  `robocopy /MIR /PURGE /MOVE`, `rsync --delete`, `gh … delete`, `git -C cartella push`. Spegnere le conferme via
  `/jarvis/impostazioni` è ad alto rischio: serve il tocco.
- **3. Chiave del PC**: dietro il pannello Jarvis vedeva sempre 127.0.0.1 e la accettava dalla rete; ora conta
  l'indirizzo vero (`X-Jarvis-Da`).
- **4. CI**: OpenCV fra le dipendenze di test, `test_jarvis_riapri` solo su Windows. `Symbiodeck.exe` e il programma di
  installazione si allegano alla release solo con i test verdi (l'APK si allega a mano prima: quello non è bloccato).
- **16. Automazioni** (`server/automazioni.py`, pagina `/automazioni` dalle impostazioni sul PC): parte o finisce un gioco, orario,
  temperatura, risveglio del PC, telefono che esce o torna (ping all'IP di casa, 10 minuti di silenzio). Fanno i passi delle
  scorciatoie, si creano solo dal PC, non possono rispondere «sì» a Jarvis e ripartono al massimo ogni 60 s.
- **17. Tablet nel gioco**: dopo 10 s di gioco FPS in grande e scorciatoie di quel gioco; a fine partita torna il pannello di
  sempre. Un tocco sugli FPS cambia vista; si spegne dalla pagina. L'app Android non cambia.
- **18. Storico delle partite** (`server/storico_gioco.py`, `server/partite.json`, fuori da git e nel backup): FPS, 1% low,
  temperature e watt; un «segno» confronta prima e dopo una modifica. Spegnendo o sospendendo il PC la partita in corso si salva.
- **Provato**: test nuovi `test_upgrade_sicurezza.py` e `test_upgrade_gioco.py`, suite completa sul PC, pagina e vista di gioco nel
  browser a 960x600 con dati finti. **Non provato**: avvio senza privilegi dal pannello elevato, un gioco vero, Alexa, il
  telefono, il tablet vero (WebView 88). La pagina `/automazioni` è solo in italiano, come `/moduli`.

## Piano di upgrade, secondo giro: punti 19, 21 e 22 (2026-12-23)
Richiesta dell'utente: «lavori ai prossimi».
- **19. Audio** (`server/audio_pc.py`, pulsante 🎚 sul tablet): uscita del PC (cuffie, casse, TV), volume e muto di ogni app.
  Core Audio con comtypes; l'uscita predefinita passa da `IPolicyConfig`, non documentata da Microsoft. A voce, senza modelli
  (`jarvis/audio_voce.py`): «metti l'audio sulle cuffie», «volume di Discord al 30», «muta Firefox». Il nome di ogni uscita si
  sceglie in `/automazioni`; le uscite finte (Oculus, Steam) non contano come «cuffie». `GET/POST /api/audio`.
- **21. Casa**: la finestra 🏠 mostra lo stato vero delle luci, la luminosità, le stanze e le scene. Le stanze si scrivono in
  `/automazioni` e valgono anche a voce («spegni le luci della camera»). Una scena salva le luci come sono; si avvia dal
  tablet, a voce («attiva la scena film») o come passo (`alexa:scena:Film`); tenendola premuta si cancella. Amazon si rilegge
  al massimo ogni 8 s. `/api/casa/luci`, `/api/casa/scena`.
- **22. Sentinella** (`server/riconosci.py`): dice se nella foto o nella clip c'è una persona, un animale o altro, sul PC (NanoDet di
  OpenCV Zoo, Apache-2.0). Il modello (3,8 MB) si installa dalle impostazioni e si controlla con l'impronta; «avvisa per»
  sceglie quali movimenti notificare, gli altri si salvano in silenzio. Senza modello, o nel dubbio, avvisa sempre.
  **Diretta** da PC e telefono (stesse chiavi del pannello): solo a sentinella accesa e finché qualcuno guarda, circa 2
  fotogrammi al secondo, solo in memoria. Serve l'app Android nuova (`Sentinella.java`), da pubblicare.
- **Provato**: `test_upgrade_casa_audio_sentinella.py`, suite completa, lettura e scrittura (a valori uguali) dell'audio sul PC vero,
  finestre nel browser con dati finti, app Android compilata, lettura dello stato delle luci vere. **Non provato**: cambio di
  uscita su un dispositivo diverso, comandi alle luci vere, frasi dal microfono, diretta dal tablet vero.
- **Modello vero** (stesso giorno): con OpenCV 5 le uscite arrivano in un altro ordine e la decodifica falliva (la sentinella
  avvisava sempre); ora si abbinano per forma. Una foto di persona dà 0,74, gli sfondi astratti di Windows fino a 0,58:
  la soglia resta 0,45, meglio un avviso in più. 25 ms a foto. Animali e foto della sentinella vere non provati.

- **App 1.18.0** (codice 31, 2026-12-24): manda la vista in diretta. Installata sul tablet vero, si avvia e si ricollega al PC;
  **non provata** la diretta, perché la sentinella era spenta. `--installa` si è fermato durante il riavvio: appena il tablet
  torna, `carica.py` fa `adb root` e taglia il comando in attesa. In quel caso mancano gli ultimi passaggi dello script
  (schermata iniziale, permessi, Doze): si ripetono a mano. La chiave di firma buona è solo nella cartella principale: in un
  worktree lo script ne crea una nuova e l'APK non si installerebbe come aggiornamento.

## Pubblicazione su GitHub
Ogni miglioramento si pubblica su https://github.com/rikyroky91-commits/symbiodeck (`main`): LEGGIMI aggiornato,
controllo che nel diff non ci siano segreti (config.json, chiave di firma, build e log restano fuori), commit e
push. Se cambia l'app del tablet: nuova versione in `costruisci.py`, APK generico (`--generico`) e release
`vX.Y.Z` con `PannelloPC.apk`. Ultima release: v1.18.0 (2026-12-24, vista in diretta della sentinella); app iPhone/Watch: `jarvis-ios-N`.
La release si crea con l'APK già allegato (`gh release create vX.Y.Z PannelloPC.apk`): il tag fa partire la
compilazione di `Symbiodeck.exe` e `Symbiodeck-Setup.exe`, che si aggiungono alla stessa release. Senza APK il flusso si
ferma, perché README e configurazione guidata mandano a «latest» per scaricarlo.
I commit usano l'indirizzo noreply di GitHub, mai una mail di lavoro.

## Mano di vetro, clip e pagina della repo (2026-12-25)

- **Mano come sui visori** (richiesta: «pensa a quello che fanno Meta con Quest e Apple con Vision Pro»): `web/mano-vetro.js`
  per Holo Desk, `server/jarvis/mano_vetro.py` per Touch OS. Sta sul punto che tocca, i polpastrelli si accendono col
  pizzico, il pulsante che verrà premuto si illumina prima. Si spegne con «Mostra la mano» (`mostra_mano`).
- **Difetti trovati girando le clip e corretti**: finestra presa col pugno che usciva dallo schermo; finestra che si spostava
  e perdeva l'aggancio aprendo la mano; primo gesto perso sulla pagina appena aperta; pannello spostato che finiva dietro.
- **Pagina della repo**: README rifatti, elenco delle funzioni generato da `web/funzioni.json` con
  `docs/clip/elenco_funzioni.py`, foto e tour con `docs/clip/gira_app.py`, clip delle mani con `docs/clip/gira_mani.py`.

**Provato**: prove automatiche; riconoscimento vero davanti a una mano disegnata; overlay vero per 4 secondi (circa 9 ms a
disegno, in un processo a parte). **Non provato**: mani vere davanti alla webcam, Gemini Live con la chiave vera, voce.

## Unito in main e provato dal vivo sul PC di casa (2026-12-25, sera)

Richiesta: «si e testa bene». Difetti usciti solo dal vivo, tutti corretti e coperti da prove:

- **Il pannello cadeva accendendo Holo Desk con la luce spenta** (0xC0000005 in `avdevice`): la webcam vera, buia, veniva
  scartata e si passava alle virtuali; «Camera (NVIDIA Broadcast)» fa cadere PyAV. Ora la vera si usa anche al buio
  (`webcam.come_filma`, immagine schiarita in `holodesk_processo.schiarisci`, avviso di poca luce), le virtuali solo se
  scelte o se non ce n'è una vera, e dopo una prova in un processo a parte (`webcam.py --prova`).
- **`AttributeError: _ultimo_frame`** al primo fotogramma, col messaggio che restava scritto (introdotto in `5815dd4`).
- **App**: falso «Jarvis non risponde» all'avvio (Jarvis carica la voce per un minuto); «Riaccendi» se è stato chiuso dal
  menu della sfera; «Accedi» se l'accesso di Claude è scaduto (prima la chat mostrava l'errore inglese di Claude Code).
- **Maverick**: la verifica finale parte mentre parla e aspetta al massimo 2 s (5 se il clic è andato a vuoto): prima
  «fatto» arrivava 5-13 s dopo il clic giusto. Dice al modello quando un clic ha funzionato (a volte ricliccava e
  richiudeva) e non scrive due volte lo stesso testo nello stesso campo.

**Provato**: webcam vera nel pannello vero, 30 fps a luce 19 su 255, riconoscimento 15-16 ms; le dieci pagine dell'app col
pannello vero, nessun errore; chiave Gemini vera: `trova.da_gemini` 12 su 12 su pagine con dati finti (mediana 2,3 s);
Maverick intero con `gemini-4-live` su una pagina nascosta: 4 compiti su 4 dopo le correzioni (11-29 s, quasi tutto attesa
di Gemini). **Non provato**: Maverick sullo schermo vero e Touch OS con le mani (il PC era in uso), le risposte di Jarvis
(accesso di Claude scaduto: lo rinnova l'utente), la voce al microfono.

## Scorrere con le mani, anche in Esplora file (2026-12-25, notte)

Richiesta: «come faccio a scorrere giu con le mani?», poi «Sì, aggiungilo». Sulle pagine il gesto c'era già ma nell'app non era
scritto; in Esplora file il pizzico prendeva sempre il file.

- **Pizzica e alza la mano = scorre in giù**, abbassandola risale, come il dito sul telefono. In un elenco (Esplora file, voci
  di altri programmi): su o giù subito = scorre; di lato, o fermo 0,6 s («PRESO») e poi dove vuoi = prende la voce e la sposta.
- In Esplora file si usa la rotella, un sesto di scatto per volta (`SCATTO_ROTELLA`): misurato, con scatti di taglie diverse
  perde fino a un quarto della strada; tutti uguali, no.
- Titolo, schede, comandi e barre di scorrimento si trascinano come prima: `holodesk_bersagli._zona` dice di cosa fa parte il
  punto. In Esplora file si legge al momento del pizzico anche con Maverick spento (6-60 ms). Sul desktop le icone si spostano sempre.
- La sosta si misura da dove la mano si ferma, non dal pizzico (chiudendo le dita si sposta sempre un po'); il tasto destro non
  parte più se la mano sta già partendo.
- App: «Pizzica e alza la mano: scorri» tra i gesti e nei primi passi di Holo Desk, in sette lingue.

**Provato**: gesto intero (mano simulata) su un Esplora file vero, finestra fuori schermo con 300 file finti: l'elenco fa 1,1-1,25
volte la strada della mano nei due versi, nessun file preso. **Non provato**: con una mano vera davanti alla webcam.

## Tablet spento e Jarvis muto (2026-12-25, notte)

Richiesta: «l app nel tablet non funziona il tablet ha il monitor spento e jarvis non funziona con il microfono della webcam».

- **Tablet**: alle 21:58:17 è sparito dal cavo USB (solo lui: nessun altro dispositivo si è mosso) e subito dopo dal Wi-Fi. Dal
  PC non si raggiunge più: va riacceso a mano (causa trovata dopo: sezione qui sotto). Tre secondi dopo il pannello è caduto per la
  webcam al buio (già corretto), quindi il tablet non avrebbe comunque trovato il PC.
- **Jarvis** ascoltava e parlava solo dal tablet (`microfono` e `casse` = "tablet"): sparito quello, muto. Ora la guardia
  dell'audio (`Jarvis._guardia_audio`, ogni 3 s) passa la voce alle casse del PC dopo 20 s senza tablet e la riporta sul tablet
  quando torna; riapre il microfono del PC se smette di mandare suono (sospensione, webcam staccata) rileggendo i dispositivi.
  Il microfono del PC non si accende da solo al posto del tablet: l'app lo dice e offre «Ascolta dal PC».
- I nomi lunghi dei microfoni (MME li taglia a 31 caratteri) non finiscono più in silenzio sul predefinito.

**Provato**: microfono della webcam vero, aperto in 0,3 s, 12,2 blocchi al secondo su 12,5. **Non provato**: il ritorno del tablet
vero, la ripresa dopo una sospensione vera.

## Perché il tablet si era spento: carica ferma e adb bloccato (2026-12-25, notte)

Richiesta: «ho dovuto forzare ora si accende ma non trova il pc». Riacceso, ci ha messo circa un minuto: adb via cavo era
bloccato (l'app ha riavviato il debug USB da sola) e il Wi-Fi era rimasto giù dopo il riavvio forzato (`svc wifi disable/enable`).

- **Causa quasi certa**: il limite di carica teneva la carica ferma dal 24 sera; dalle 16:41 del 25 adb falliva ogni 10 secondi
  (`%TEMP%/adb.log`: circa 1.700 errori fino alle 21:58), quindi all'80% nessuno l'ha riaccesa. Al ritorno la batteria era al 26%
  dopo un'ora di carica.
- **Guardia sul tablet** (`carica.comando_guardia`): chi ferma la carica lascia un piccolo script da root che al minimo la riaccende
  anche senza PC. Esce dal gruppo di adbd (`/acct/cgroup.procs`), se no morirebbe a ogni riavvio del debug USB.
- **adb bloccato**: se Windows vede il debug USB sul cavo ma adb non ha dispositivi per 3 giri, il pannello riavvia il server adb
  del PC (al massimo ogni quarto d'ora).

**Provato sul tablet vero**: la guardia sopravvive a due riavvii di adbd e riaccende la carica da sola. **Non provato**: lo sblocco di
adb dal PC durante un blocco vero (non si riproduce a comando).

## «Vai su Reddit a cercare Samsung DeX»: tre minuti a vuoto (2026-12-25, notte)

Richiesta: «sta facendo un loop di azioni con poco senso». Dal registro: Whisper ha scritto «Avrei credito a cercare Samsung DeX» e
poi «Averreddit», quindi il comando istantaneo non è scattato; la voce ha affidato all'esecutore una ricerca molto più larga
(«esperienze degli utenti, problemi…»); l'esecutore ha aperto quattro pagine e riletto Firefox con `controlli`, da 8 a 29 secondi l'una;
intanto Jarvis ripeteva «ancora un attimo: sto guardando lo schermo».

- **Nomi dei siti sentiti male** (`siti.correggi_ascolto`): si corregge il testo, solo dove la parola italiana non ci può stare.
  Suggerire i nomi a Whisper è stato provato e scartato: «GitHub» diventava «YouTube».
- **«Vai su X a cercare Y»** apre subito i risultati, senza modelli. **«Ti ho detto Reddit»** entro 90 secondi rifà lì la ricerca di
  prima e ferma il lavoro sbagliato.
- **`controlli` legge in blocco** (`_raccogli_in_blocco`): 0,15 s invece di 3,1 sulla stessa pagina, al massimo 6 s; vale anche per
  `usa_controllo`.
- **Freno** (`Sguardi`): dal quarto sguardo di fila senza agire l'esecutore si sente dire di concludere.
- **Voce**: lo stesso aggiornamento al massimo una volta al minuto. `persona.md` ed `esecutore.md`: fare quello che è stato chiesto,
  non di più, e non riaprire la stessa pagina in altre versioni.

**Provato**: le frasi vere del registro fino all'indirizzo aperto (browser finto); lettura e clic su una finestra vera di Edge.
**Non provato**: la voce vera dell'utente dopo la correzione; la lettura in blocco sul Firefox dell'utente; un compito lungo su Reddit.
