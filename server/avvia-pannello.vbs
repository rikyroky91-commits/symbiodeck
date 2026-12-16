' Avvia il server del Pannello PC senza finestre e lo tiene in vita.
' Usa python.exe (consentito da Windows Firewall sulla rete privata) con la console nascosta.
'
' Se il server cade (l'8/12/2026 si e' chiuso dopo 8 minuti, probabilmente per un heap corrotto, e il
' tablet e' rimasto senza PC fino all'accesso dopo) lo si riavvia. Codice 0 = uscito da se' (un altro server gia'
' acceso, vedi il mutex in pannello.py): allora ci si ferma. Per spegnerlo davvero: prima si termina l'attivita'
' "Pannello PC" (questo script), poi python.
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
cartella = fso.GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = cartella
' Python da usare: il primo argomento, se c'e' (app_desktop.py passa il suo, cosi' un Jarvis installato in un
' ambiente virtuale riparte con le sue librerie); se no python.exe del PATH.
python = "python.exe"
If WScript.Arguments.Count > 0 Then python = WScript.Arguments(0)

Sub Registra(testo)
    On Error Resume Next
    Dim f, d
    d = Now
    Set f = fso.OpenTextFile(cartella & "\pannello.log", 8, True)
    f.WriteLine Year(d) & "-" & Right("0" & Month(d), 2) & "-" & Right("0" & Day(d), 2) & " " & _
        Right("0" & Hour(d), 2) & ":" & Right("0" & Minute(d), 2) & ":" & Right("0" & Second(d), 2) & " " & testo
    f.Close
End Sub

Do
    inizio = Now
    codice = shell.Run("""" & python & """ """ & cartella & "\pannello.py""", 0, True)
    If codice = 0 Then Exit Do
    durata = DateDiff("s", inizio, Now)
    ' caduto subito (librerie rotte, porta occupata): si riprova piu' piano per non girare a vuoto
    If durata < 60 Then attesa = 60 Else attesa = 5
    Registra "server caduto (codice " & codice & ", dopo " & durata & " s): lo riavvio tra " & attesa & " s"
    WScript.Sleep attesa * 1000
Loop
