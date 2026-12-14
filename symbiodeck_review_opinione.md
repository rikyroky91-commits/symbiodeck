# Opinione sulla review di SymbioDeck

- **Review valutata**: `symbiodeck_review.md` (commit analizzato `98a8f05`, 2026-12-14)
- **Metodo**: ogni rilievo tecnico è stato confrontato con il codice allo stesso commit. Dove scrivo "verificato" ho letto le righe citate; dove scrivo "non verificato" mi fido della descrizione.
- **Data**: 2026-12-14

## Verdetto

La review è accurata nei fatti ma sbaglia le priorità. Quasi tutti i problemi segnalati esistono, però due dei tre P0 non sono i P0 veri, alcune correzioni proposte romperebbero funzioni esistenti e la parte sulle feature è una lista di desideri da ridurre a tre o quattro voci.

Il punto che la review non mette a fuoco: **il token del tablet vale già come le chiavi di casa**. Chi lo possiede può chiedere a Jarvis di eseguire qualsiasi cosa e può anche confermare le azioni ad alto rischio, perché `conferma_alta` è proprio il tocco sul tablet. Quindi separare i privilegi tra tablet e PC conta poco; conta proteggere il token in transito e impedire che Claude disattivi da solo la guardia. Le priorità vanno riordinate attorno a questi due punti.

## Priorità che propongo

| Ordine | Intervento | Rilievi della review |
|---|---|---|
| 1 | Proteggere token e segreti: HTTPS + pinning su `Jarvis.kt`, visore che rifiuta UNC prima di `realpath` ed esclude la cartella del progetto, validazione di `claude_exe` e `cartella_lavoro` | SEC-04, SEC-02, parte di SEC-01 |
| 2 | Guardia: fail-closed, conferma obbligatoria per modificare `guardia.py`, le impostazioni dell'hook e la cartella Startup, niente avvio da amministratore di default | SEC-03 |
| 3 | CI con test Python e controllo i18n, `requirements-dev.txt`, bug piccoli in un solo commit | BUG-01..08, BUG-10, sezione 7.4 |
| 4 | Hardening restante | SEC-05..10 |
| 5 | Feature selezionate | FEAT-07, FEAT-16, FEAT-03, FEAT-10 |

## Sicurezza

| ID | Priorità review | Mia priorità | Giudizio |
|---|---|---|---|
| SEC-01 | P0 | P1 | Fatto vero, diagnosi e correzione sbagliate |
| SEC-02 | P0 | P1 | Vero, con un errore e un caso peggiore di come descritto |
| SEC-03 | P0 | **P0** | Vero; il punto serio è l'auto-modifica della guardia |
| SEC-04 | P1 | **P0** (Wi-Fi non tua) / P1 (casa) | Vero e sottovalutato |
| SEC-05 | P1 | P3 | Rischio reale vicino a zero |
| SEC-06 | P1 | P3 | Vero, rischio basso, correzione di una riga |
| SEC-07 | P2 | P2 | Vero; il rinnovo del certificato serve davvero |
| SEC-08 | P2 | P2 | Ragionevole |
| SEC-09 | P2 | P3 | Vero, sorgente HTTPS ufficiale: rischio basso |
| SEC-10 | P2 | P2 | Ragionevole |

### SEC-01: il fatto è vero, la correzione romperebbe l'app

Verificato: `Gestore.autorizzato()` (`server/jarvis/principale.py:2829`) restituisce un booleano e accetta il token tablet per tutto; `trova_claude()` (`server/jarvis/esecutore.py:25`) usa `claude_exe` così com'è, purché il file esista.

Non regge però la lettura come "escalation di privilegi". Con il token tablet si può già mandare a Jarvis una richiesta qualsiasi e rispondere "sì" alle conferme, comprese quelle ad alto rischio. Restringere al livello `pc` le impostazioni non toglie a chi ha rubato il token nulla che non abbia già per altre vie.

La lista `CHIAVI_SOLO_PC` proposta rompe tre cose:

- `/impostazioni` è servita al tablet (`server/pannello.py:1913`) e scrive su `/jarvis/impostazioni` (`web/impostazioni.html:776`);
- anche `web/jarvis.js:456` scrive su `/jarvis/impostazioni`;
- `web/xr.js:499` attiva e disattiva `privata` dal visore.

In più tutte le chiamate dal tablet passano dal proxy di `pannello.py` (`inoltra_jarvis`, riga 1629), quindi arrivano a Jarvis da loopback: bisogna ragionare sul token, non sull'indirizzo.

**Correzione che propongo**: validare `claude_exe` (file esistente con nome `claude`, `claude.exe` o `claude.cmd`) e `cartella_lavoro` (cartella esistente, non di sistema). Così un token rubato non porta direttamente all'esecuzione di un binario arbitrario senza passare dalla guardia. La separazione tablet/PC ha senso solo se in futuro le conferme ad alto rischio verranno legate a qualcosa che il token da solo non dà.

### SEC-02: vero, ma con un errore e un caso peggiore di come descritto

Verificato in `server/jarvis/visore.py:94-110`.

- **Errore della review**: `~/.ssh`, `~/.claude` e `~/.aws` non sono esposti. La riga 101 scarta già qualunque percorso con una cartella che inizia con un punto.
- **Caso peggiore**: su Windows `os.path.realpath` apre il percorso per risolverlo. Con un percorso UNC la connessione SMB (e il possibile invio dell'hash Net-NTLMv2) parte **prima** del controllo, non dopo. La correzione proposta nella review va bene solo se rifiuta `\\` sulla stringa grezza, prima di chiamare `realpath`. Vanno rifiutati anche `\\?\UNC\` e `//`.
- **Punto valido**: se SymbioDeck sta nella home, il visore espone la cartella del progetto. Il problema non è tanto `config.json` (il `token_pc` vale solo da loopback, il token tablet l'attaccante ce l'ha già) quanto `casa-login.json` (credenziali Amazon) e la chiave privata in `server/xr-certificato/`, che permette di impersonare il PC e annulla il pinning del tablet. Questi sono segreti che escono dal perimetro di Jarvis.

**Correzione che propongo**: UNC rifiutato sulla stringa grezza, esclusione dell'intera cartella del progetto, blocco delle estensioni `.key/.pem/.pfx/.p12/.kdbx`. L'allowlist di cartelle configurabile è un miglioramento successivo, non necessario per chiudere il problema.

### SEC-03: è il vero P0

Verificato in `server/jarvis/guardia.py`. L'esecutore avvia Claude Code con `bypassPermissions` (`esecutore.py:127`) e `jarvis-amministratore.ps1:40` usa `RunLevel Highest`.

- **Fail-open su JSON malformato** (`main()`): rischio teorico, perché quell'input lo genera Claude Code e non un attaccante. Renderlo fail-closed costa però una riga: va fatto.
- **Auto-modifica della guardia**: questo è il punto serio. Con il livello predefinito "irreversibili", `valuta()` non chiede nulla per `Edit` su un file esistente fuori da Windows/Program Files. Una prompt injection letta da una pagina web o da un file può modificare `guardia.py`, le impostazioni dell'hook, `permessi.json` o mettere uno script in Startup. Da lì in poi la guardia non esiste più, e con Jarvis da amministratore l'effetto è sull'intero sistema.
- **Normalizzazione dei percorsi**: vero, `\\?\C:\Windows\` e i link simbolici eludono `_CARTELLE_SISTEMA`. Va usato `realpath` dopo aver tolto il prefisso `\\?\`.
- **Blocklist aggirabile**: vero, ma va detto chiaramente che una blocklist di espressioni regolari non sarà mai un confine di sicurezza. Aggiungere `-enc`, `-encodedcommand`, `iex`, `invoke-expression`, `frombase64string`, `certutil`, `bitsadmin` riduce gli errori in buona fede di Claude; non ferma un attacco deliberato.

**Correzione che propongo**: fail-closed; conferma obbligatoria (alto rischio, tocco sul tablet) per `Write`/`Edit`/`Bash` che toccano `server/`, `jarvis-dati/`, `.claude/` e Startup; normalizzazione dei percorsi; e soprattutto niente avvio come amministratore di default. Quest'ultima è la sola difesa che regge anche quando la blocklist viene aggirata.

### SEC-04: sottovalutato

Verificato: `jarvis-xr/app/src/main/AndroidManifest.xml:29` (`usesCleartextTraffic`), ricerca UDP `PANNELLO-PC?` in `Jarvis.kt:59`, `NSAllowsArbitraryLoads` in `apple/project.yml:41,60`, `UserDefaults.standard` in `apple/Shared/Jarvis.swift:9`.

Dato che tutta la sicurezza dipende dal token, questo è il rilievo più importante. Il Quest nativo manda il token in chiaro, e la ricerca UDP accetta la risposta del primo che risponde: chiunque sulla stessa Wi-Fi può fingersi il PC e ricevere il token. Su una rete domestica fidata resta P1; se il Quest o l'iPhone vengono usati su reti che non controlli (hotel, ufficio, amici) è P0.

L'implementazione TLS + SPKI del tablet esiste già: portarla su `Jarvis.kt` è soprattutto riuso. Lato Apple, Keychain al posto di `UserDefaults` è una modifica piccola; il pinning con `URLSessionDelegate` è più lavoro ma è lo stesso schema. Se si passa a HTTPS su Apple, il limite di validità ATS per i certificati (circa 398 giorni) rende obbligatorio anche il punto di SEC-07.

### SEC-05: CORS `*`

Verificato (`principale.py:2771`). Ogni endpoint protetto richiede `X-Token`; una pagina web esterna non conosce il token e quindi non può leggere nulla di protetto, con o senza `*`. Il rischio reale riguarda solo eventuali endpoint senza autenticazione. Restringere l'origine costa poco e va bene farlo, ma non è un P1.

### SEC-06: `sessione` in `cmd /c`

Verificato (`esecutore.py:51`). `sessione` è l'id che Claude Code assegna (UUID) e non arriva dall'utente. Rischio basso; la validazione con `re.fullmatch(r"[A-Za-z0-9_-]{1,128}", ...)` è comunque una riga e va aggiunta.

### SEC-07: certificato del visore

Verificato: validità 825 giorni (`xr_https.py:63`), scrittura della chiave non atomica (riga 68), `settimeout(None)` dopo l'handshake (riga 137). Il rinnovo automatico con la **stessa** chiave privata è il punto pratico: senza, tra poco più di due anni il visore smette di collegarsi. Il timeout dopo l'handshake va messo, escludendo gli stream di eventi.

### SEC-08, SEC-09, SEC-10

- **SEC-08** (verificato in parte: la regola a `sicurezza.py:32` usa `.{0,40}` senza `re.S`): ragionevole. La normalizzazione NFKC e la rimozione dei caratteri invisibili prima della scansione sono economiche.
- **SEC-09** (verificato: `extractall` a `modello_locale.py:311`): lo zip arriva dalle release ufficiali di llama.cpp in HTTPS, quindi ZipSlip è improbabile. Il controllo dei percorsi costa poche righe e va aggiunto; la verifica dell'hash solo se la release lo espone.
- **SEC-10** (verificato `usesCleartextTraffic` in `android/AndroidManifest.xml:25`, non verificati i punti `innerHTML`): la configurazione di rete che limita il traffico in chiaro a `127.0.0.1` è giusta. Gli `innerHTML` con messaggi di errore sono un rischio basso ma vanno convertiti a `textContent`.

## Bug

| ID | Priorità review | Mia priorità | Giudizio |
|---|---|---|---|
| BUG-01 | P1 | P3 | Vero, impatto limitato al visore di file |
| BUG-02 | P1 | P3 | Vero, scenario raro |
| BUG-03 | P1 | P3 | Vero in teoria, finestra minima |
| BUG-04 | P2 | P3 | Vero in teoria, finestra minima |
| BUG-05 | P2 | P3 | Vero, correzione banale |
| BUG-06 | P2 | P2 | Vero, conseguenza peggiore di quanto scritto |
| BUG-07 | P2 | P3 | Plausibile |
| BUG-08 | P2 | P2 | Vero |
| BUG-09 | P2 | P3 solo per `shell=True` | **Non concordo su targetSdk** |
| BUG-10 | P3 | P3 | In parte non è un bug |

- **BUG-01** (verificato, `principale.py:2785`): un `Range` oltre la fine del file produce un `Content-Length` negativo e un `Content-Range` malformato. Va corretto con un `416`, ma riguarda solo il visore di file locali.
- **BUG-02** (verificato, `esecutore.py:239`): se `exe` è `None`, `subprocess.run` solleva `TypeError`. Se esiste una sessione, Claude Code era installato: succede solo se viene disinstallato nel frattempo.
- **BUG-03 e BUG-04** (verificati): `interrompi()` e `decisione()`/`elenco()` non prendono il lock. Le finestre sono di microsecondi, ma le correzioni sono una riga ciascuna.
- **BUG-05** (verificato, `principale.py:455`): `self.imp` resta modificato a metà se `ultron_telefoni` non è valido. Copia, valida, assegna.
- **BUG-06** (verificato, `guardia.py`): la review dice che lo storico accumula "voci fantasma". La conseguenza concreta è peggiore: dopo un'azione rifiutata, "annulla l'ultima modifica" ripristina la copia fantasma (identica al file) invece della modifica reale precedente. L'utente crede di aver annullato e non è così. Va spostata `copia_per_annullare()` dopo la decisione.
- **BUG-07** (non verificato nel dettaglio): plausibile; la gestione di `416` sul file `.part` è utile.
- **BUG-08** (verificato, `installa.ps1:8,76`): con `$ErrorActionPreference = "Stop"`, `& py` senza `py.exe` interrompe l'installazione. `Get-Command py -ErrorAction SilentlyContinue` prima del ciclo.
- **BUG-09**: **non sono d'accordo sull'aumento di `TARGET_SDK`**. L'app del tablet si installa a mano e non passa dal Play Store; `android/costruisci.py:25` mostra che 28 è una scelta deliberata. Portarla a 33/34 introduce limiti sugli avvii in background, tipi obbligatori per i foreground service, permessi delle notifiche e comportamento del keyguard: rischia di rompere la Sentinella e la sveglia dello schermo senza dare nulla in cambio. Va sistemato solo `shell=True` nella firma con `apksigner`.
- **BUG-10**: i 26 test "falliti" **non sono un bug**. `numpy` è dichiarato in `requirements-jarvis.txt`; il revisore non lo ha installato. Manca invece davvero `pytest`. Le chiavi in più in `fr.json` e `zh.json` vanno tolte, e i dieci `except Exception: pass` vanno almeno registrati nel log.

## Architettura e repository

| Proposta | Giudizio |
|---|---|
| `.gitattributes` con `linguist-vendored` | Sì, cinque minuti |
| `LICENSE` alla radice | Sì. La licenza la scegli tu; `jarvis-xr` resta GPL-3.0 per Moonlight indipendentemente dal resto |
| CI (`ci.yml`) | **Sì, il miglior rapporto costo/valore di tutta la review.** Partire con i test che già girano su Linux, `numpy` installato e controllo delle chiavi i18n; i moduli solo Windows dopo, su `windows-latest` |
| `requirements-dev.txt` | Sì |
| Lint di `jarvis-xr` con baseline | Sì, è il modo giusto per riattivarlo senza bloccare la build |
| `SECURITY.md` con il modello di minaccia | Sì, breve. Deve dire chiaramente che il token tablet equivale al controllo del PC |
| Git LFS per `.tflite` e `.a` | **No.** Spostarli adesso non riduce lo storico senza riscriverlo, e la quota di banda LFS gratuita di GitHub (1 GB al mese) si consuma a ogni clone, CI compresa. 30 MB non lo giustificano |
| Spezzare i file monolitici | Solo quando ci lavori, non come progetto a sé. Eccezione: estrarre `server/http_comune.py` con autenticazione, `Range` e risposte JSON condivise, perché la duplicazione tra `pannello.py` e Jarvis è proprio il motivo per cui l'autenticazione si è divisa |
| Ambienti virtuali / `uv` | Non prioritario. Le installazioni `--target` per Casa e Gesti esistono per un motivo (Python 3.12 per `aioamazondevices`, MediaPipe isolato); cambiarle è lavoro senza un problema concreto da risolvere |
| Nome unico SymbioDeck | Sì per la documentazione; non rinominare attività pianificate o file di configurazione esistenti |
| Dividere `LEGGIMI.md` in `docs/` | Bassa priorità |

## Feature

Diciotto proposte sono troppe e alcune ricopiano il backlog che è già in `jarvis-xr/PARITA.md`. Questa è la mia selezione.

### Da fare

| ID | Perché |
|---|---|
| **FEAT-07** Comandi vocali a zero token per le sequenze | Miglior rapporto valore/costo: le sequenze esistono già, serve un'associazione frase → sequenza intercettata prima di svegliare Claude. Risposta immediata, funziona anche offline |
| **FEAT-16** Backup cifrato | Utile davvero quando cambi PC. Per default deve **escludere** la chiave privata del visore e `casa-login.json`; includerle solo su richiesta esplicita |
| **FEAT-03** Promemoria ricorrenti | Estensione naturale del parser locale; i trigger contestuali ("quando chiudo il gioco") vengono dopo |
| **FEAT-10** Riepilogo della sessione di gioco | Basso costo se FPS e temperature sono già campionati; si appoggia alle schede esistenti |

### Da valutare se ti servono

| ID | Nota |
|---|---|
| FEAT-08 Profili griglia per app in primo piano | Buona idea, ma utile solo se usi davvero scorciatoie diverse per app diverse |
| FEAT-09 Mixer per app e cambio uscita audio | Utile; `IPolicyConfig` non è un'API documentata e può cambiare tra versioni di Windows |
| FEAT-04 Pulsanti nelle schede | Utile, ma ogni azione deve passare dalla guardia come una richiesta normale |
| FEAT-11 Home Assistant | Solo se hai già Home Assistant |
| FEAT-12 Sentinella 2.0 | Il filtro persona/animale sì; le notifiche push fuori casa aprono un canale verso l'esterno da progettare con cura |
| FEAT-15 Live Activities e Watch | Lavoro sostanzioso lato Apple; dopo SEC-04 |

### Da scartare o rimandare

| ID | Perché |
|---|---|
| FEAT-01 Verifica della voce **come sicurezza** | Si aggira con una registrazione e dà falsi rifiuti. Il controllo vero è già il tocco sul tablet. Come comodità (rispondere solo a te) va bene |
| FEAT-02 TTS locale nuovo | Migliora la modalità di emergenza, che si usa poco. Non prioritario |
| FEAT-05 Ricerca FTS5 | L'esecutore può già cercare nei file di `jarvis-dati` con i suoi strumenti. Prima va misurato se diario e memoria sono davvero troppo grandi |
| FEAT-06 Appunti condivisi | Utile ma è un nuovo canale di dati tra dispositivi; da fare solo dopo SEC-04 |
| FEAT-13, FEAT-14 | Sono già in `PARITA.md`: la review li ricopia, non aggiunge nulla |
| FEAT-17 Catalogo plugin MCP | Claude Code ha già la sua configurazione MCP; un'interfaccia sopra è solo manutenzione |
| FEAT-18 Multilingua completo | Ha senso solo se il progetto è pensato per altri utenti |

## Cosa farei per primo

1. `server/jarvis/visore.py`: rifiuto UNC sulla stringa grezza, esclusione della cartella del progetto e delle chiavi.
2. `server/jarvis/esecutore.py`: validazione di `claude_exe` e `sessione`, controllo di `exe` in `mostra_nell_app()`, lock in `interrompi()`.
3. `server/jarvis/guardia.py`: fail-closed, protezione dei file di controllo e di Startup, normalizzazione dei percorsi, `copia_per_annullare()` dopo la decisione.
4. `jarvis-xr/.../Jarvis.kt`: HTTPS + pinning riusando lo schema del tablet.
5. CI con `requirements-dev.txt` e controllo i18n.

I primi tre punti stanno in un pomeriggio e chiudono i rischi reali più grandi; il quarto è il più importante ma anche il più lungo.
