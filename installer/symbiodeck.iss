; Script Inno Setup per SymbioDeck (nessun privilegio di amministratore richiesto)
; I file vengono da dist\sorgenti, riempita con `git archive` (vedi .github/workflows/build-windows-exe.yml): solo
; quelli tracciati da git. Mai dalla cartella di lavoro: li' ci sono la chiave di firma, gli accessi e i dati personali.
;   git archive --format=zip -o dist\sorgenti.zip HEAD
;   Expand-Archive dist\sorgenti.zip dist\sorgenti
#if !FileExists(AddBackslash(SourcePath) + "..\dist\sorgenti\installa.ps1")
  #error Manca dist\sorgenti: prima estrai li' dentro il risultato di git archive
#endif

[Setup]
AppId={{9A7B2C5D-4E11-4F90-B2B1-7D54F8C30011}
AppName=SymbioDeck
AppVersion=3.0
AppPublisher=rikyroky91-commits
AppPublisherURL=https://github.com/rikyroky91-commits/symbiodeck
DefaultDirName={localappdata}\SymbioDeck
DefaultGroupName=SymbioDeck
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=Symbiodeck-Setup
SetupIconFile=..\server\symbiodeck.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "italian"; MessagesFile: "compiler:Languages\Italian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "..\Symbiodeck.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\server\symbiodeck.ico"; DestDir: "{app}\server"; Flags: ignoreversion
Source: "..\dist\sorgenti\*"; DestDir: "{app}"; Excludes: "\Symbiodeck.exe,\tests\*,\installer\*,\.github\*"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\SymbioDeck"; Filename: "{app}\Symbiodeck.exe"
Name: "{autodesktop}\SymbioDeck"; Filename: "{app}\Symbiodeck.exe"

[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\installa.ps1"" -SoloBase"; StatusMsg: "Configurazione ambiente Python SymbioDeck..."; Flags: runhidden waituntilterminated
Filename: "{app}\Symbiodeck.exe"; Parameters: "--scheda configura"; Description: "Avvia SymbioDeck (Configurazione guidata)"; Flags: nowait postinstall skipifsilent
