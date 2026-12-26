# Grok Spot guided installer for Windows PowerShell.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
if (-not $Root) { $Root = (Resolve-Path "$PSScriptRoot\..").Path }
$env:PYTHONPATH = "$Root\src;$env:PYTHONPATH"
Set-Location $Root
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { $py = Get-Command py -ErrorAction SilentlyContinue }
if (-not $py) { throw "Python 3.10+ is required. Install it from https://www.python.org/downloads/" }
$argsList = $args
if ($argsList.Count -eq 0) { $argsList = @("--dry-run") }
& $py.Source -m grok_spot.installer.cli @argsList
