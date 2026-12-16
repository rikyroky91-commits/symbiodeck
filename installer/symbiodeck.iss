; Script Inno Setup per SymbioDeck (nessun privilegio di amministratore richiesto)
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
Source: "..\*"; DestDir: "{app}"; Excludes: "\.git\*,\dist\*,\tests\*,\installer\*,\server\jarvis-dati\*,\server\config.json,\server\llm\*,\**\__pycache__\*"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\SymbioDeck"; Filename: "{app}\Symbiodeck.exe"
Name: "{autodesktop}\SymbioDeck"; Filename: "{app}\Symbiodeck.exe"

[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\installa.ps1"" -SoloBase"; StatusMsg: "Configurazione ambiente Python SymbioDeck..."; Flags: runhidden waituntilterminated
Filename: "{app}\Symbiodeck.exe"; Parameters: "--scheda configura"; Description: "Avvia SymbioDeck (Configurazione guidata)"; Flags: nowait postinstall skipifsilent
