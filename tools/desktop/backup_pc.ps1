Param(
  [string]$Path = $env:USERPROFILE,
  [string]$Mode = "inventory", # inventory|copy
  [double]$Confidence = 0.9,
  [string]$Purpose = "inventory folder",
  [string]$Scope = "general",
  [string]$Retention = "30d",
  [string]$Source = "cli"
)

$event = @{
  event_id = [guid]::NewGuid().ToString("N")
  event_type = "INGEST_FOLDER"
  timestamp = (Get-Date).ToUniversalTime().ToString("o")
  source = $Source
  purpose = $Purpose
  scope = $Scope
  retention = $Retention
  confidence = $Confidence
  payload = @{ path = $Path; mode = $Mode }
}

$tmp = [System.IO.Path]::GetTempFileName()
$event | ConvertTo-Json -Depth 5 | Out-File -Encoding UTF8 $tmp
python -m omnisystem.packages.agent_smith.cli submit $tmp
Remove-Item $tmp -Force
