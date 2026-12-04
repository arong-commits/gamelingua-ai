# Create benchmark WAV files and manifest.json with the speech synthesizer built into Windows.
# The sentences (and therefore the WER references) come from sentences.json.
# TTS speech is clean and regular: results do NOT represent real game or video audio.
# Other sentence sets: -SentencesFile negative_sentences.json -OutDir data/negative
param([string]$SentencesFile = "sentences.json", [string]$OutDir = "data")
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Speech

$data = Join-Path $PSScriptRoot $OutDir
New-Item -ItemType Directory -Force $data | Out-Null
$sentences = Get-Content (Join-Path $PSScriptRoot $SentencesFile) -Raw -Encoding utf8 | ConvertFrom-Json

$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$english = $synth.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -like "en-*" } |
    Select-Object -First 1
if ($null -eq $english) { throw "No English TTS voice is installed." }
$synth.SelectVoice($english.VoiceInfo.Name)
$format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000,
    [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)

$items = @()
foreach ($entry in $sentences.PSObject.Properties) {
    $synth.SetOutputToWaveFile((Join-Path $data "$($entry.Name).wav"), $format)
    $synth.Speak($entry.Value)
    $synth.SetOutputToNull()
    $items += @{ id = $entry.Name; wav = "$($entry.Name).wav"; reference = $entry.Value }
}
# Translation-only items: the same English text without speech recognition in between.
foreach ($entry in $sentences.PSObject.Properties) {
    $items += @{ id = "text-$($entry.Name)"; text = $entry.Value }
}
$synth.Dispose()
$json = @{ items = $items } | ConvertTo-Json -Depth 4
[System.IO.File]::WriteAllText((Join-Path $data "manifest.json"), $json)
Write-Output "voice: $($english.VoiceInfo.Name); wrote $($items.Count) items to $data\manifest.json"
