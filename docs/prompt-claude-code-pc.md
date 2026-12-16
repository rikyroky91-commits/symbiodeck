# Prompt per Claude Code sul PC di casa (2026-12-16)

Da incollare in Claude Code aperto nella cartella del repo Symbiodeck sul PC.

---

Lavori sul repo Symbiodeck di questo PC (rikyroky91-commits/symbiodeck). Una sessione cloud ha fatto delle modifiche
che non ha potuto provare su Windows. Le trovi sul branch `claude/nifty-lovelace-ietp36`. Il tuo compito è provarle
qui, correggere quello che non va e scrivere cosa hai visto. Rispondimi in italiano. Prima la conclusione, poi i
dettagli.

1. **Branch.** Controlla che `git status` sia pulito (se non lo è, fermati e chiedimi). Poi esegui
   `git fetch origin claude/nifty-lovelace-ietp36` e `git checkout claude/nifty-lovelace-ietp36`. Non unire niente
   su `main` e non aprire PR senza chiedermelo.
2. **Memoria.** Leggi `docs/memoria-claude/2026-12-16-skydive-maverick.md` e riportala in `~/memoria-claude`,
   seguendo le convenzioni che trovi lì (file, indice, nomi). Se qualcosa contraddice la memoria esistente,
   dimmelo e non sovrascrivere.
3. **Contesto.** Leggi in `LEGGIMI.md`, nella sezione Skydive, i punti «Audit Skydive v2» e «Modalità Maverick e
   app desktop», e in `docs/GUIDA-FACILE.md` le domande su Symbiodeck, Maverick e Turbo.
4. **Test automatici.** Esegui `python tests/tutti.py`. Qui girano anche gli 11 test solo-Windows, tra cui
   `test_mouse_vero`. Correggi i fallimenti veri. Non saltare test e non disattivarli.
5. **Riavvio.** Riavvia pannello e Jarvis, così caricano il codice nuovo. Poi esegui
   `python server\pannello.py --collegamenti` e controlla che sul Desktop e nel menu Start ci sia `Symbiodeck.lnk`.
6. **Prove con me al PC.** Guidami una prova alla volta, guarda i log (`server\pannello.log`, il registro di
   Jarvis) e segna ok/ko con il dato visto:
   - **App Symbiodeck.** Si apre dal collegamento come finestra senza barre del browser. Le schede Jarvis, Pannello e
     casa, Configurazione funzionano. Jarvis risponde dalla finestra. I tasti ✈ Maverick e ⚡ Turbo cambiano stato e
     il tablet lo vede subito. Una conferma di Jarvis porta sulla scheda Jarvis, e Sì/No col clic funzionano.
     Funziona anche col tablet spento e il microfono del PC.
   - **Tablet.** I tasti ✈ e ⚡ nella testata del pannello di Jarvis. Turbo è attenuato se Maverick è spento, e
     toccarlo accende Maverick.
   - **A voce.** «Jarvis, modalità Maverick», «disattiva Maverick», «turbo», «disattiva turbo».
   - **Turbo.** «apri il blocco note» deve arrivare al pilota senza passare dal modello voce (nel log:
     «Maverick turbo: dritto al pilota»). Misura il tempo da fine frase alla prima azione, con Turbo acceso e spento.
   - **Mouse.** Su Firefox, due comandi di fila senza falsi «mouse spostato». Se muovo davvero il mouse mentre
     Jarvis lavora, deve fermarsi.
   - **Conferme.** Un clic su un pulsante «Invia» o «Elimina» deve chiedere conferma prima del clic.
   - **Tempi.** «Apri il Blocco note e scrivi ciao» in 4,5 s o meno; impostazioni Bluetooth in 5 s o meno.
   - **Voce di Gemini Live.** Si sente subito; se le parlo sopra si interrompe; l'esito non viene ripetuto due volte.
   - **Sovrimpressione.** Con la sola sfera accesa la CPU a riposo deve stare bassa (confronta con prima, se
     riesci). Fai disegnare una «pillola» con `annota`: deve avere i lati arrotondati e il testo centrato.
   - **Configurazione.** Il pulsante «▶ Prova adesso» dà microfono, sfera, schermo e voce con ✓ o ✗.
7. **Esito.** In `LEGGIMI.md` aggiorna «Provato / Non provato» con data e risultati veri, compresi i ko.
   Controlla che nel diff non ci siano segreti (config.json, chiavi, log). Poi fai commit sul branch e
   `git push -u origin claude/nifty-lovelace-ietp36`. Aggiorna anche la nota in `~/memoria-claude`.
8. **Promemoria.** Ricordami di rinnovare `claude auth login` prima del 19–22 dicembre.
