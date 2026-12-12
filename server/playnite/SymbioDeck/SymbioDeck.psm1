# SymbioDeck: esporta i giochi installati di Playnite per il pannello (server/pannello.py, giochi_playnite).
# Scrive %APPDATA%\SymbioDeck\playnite-giochi.json all'avvio di Playnite e dopo ogni aggiornamento della libreria.
# Solo lettura della libreria: non cambia niente in Playnite. Il pannello avvia i giochi con
# playnite://playnite/start/<id>, cioè passando da Playnite (launcher giusto, tempo di gioco contato).

function Esporta-Giochi {
    $cartella = Join-Path $env:APPDATA "SymbioDeck"
    New-Item -ItemType Directory -Force -Path $cartella | Out-Null
    $giochi = foreach ($g in $PlayniteApi.Database.Games) {
        if (-not $g.IsInstalled -or $g.Hidden) { continue }
        $icona = $null
        if ($g.Icon) { $icona = $PlayniteApi.Database.GetFullFilePath($g.Icon) }
        $copertina = $null
        if ($g.CoverImage) { $copertina = $PlayniteApi.Database.GetFullFilePath($g.CoverImage) }
        $fonte = ""
        if ($g.Source) { $fonte = $g.Source.Name }
        [PSCustomObject]@{ id = $g.Id.ToString(); nome = $g.Name; fonte = $fonte; icona = $icona; copertina = $copertina }
    }
    $json = ConvertTo-Json -InputObject @($giochi) -Depth 3
    $tmp = Join-Path $cartella "playnite-giochi.tmp"
    [IO.File]::WriteAllText($tmp, $json, (New-Object Text.UTF8Encoding $false))
    Move-Item -Force $tmp (Join-Path $cartella "playnite-giochi.json")
}

function OnApplicationStarted() { Esporta-Giochi }
function OnLibraryUpdated() { Esporta-Giochi }
