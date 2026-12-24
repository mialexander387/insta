# Переезд двух заводов по папкам: всё от YouTube уходит в D:\СА\Контент-завод\YouTube,
# клон insta — в D:\СА\Контент-завод\Insta\content-farm. Вызывается из pereezd.cmd.
# Сначала показывает план и ничего не трогает. Переносит только после слова "да".
param([string]$pk = "")
$ErrorActionPreference = "Stop"
$root  = "D:\СА\Контент-завод"
$yt    = Join-Path $root "YouTube"
$insta = Join-Path $root "Insta"
$cel   = Join-Path $insta "content-farm"
$zhurnal = @()

function Say($t, $c = "Gray") { Write-Host $t -ForegroundColor $c; $script:zhurnal += $t }
function Stop-Here($t) {
  Say ""; Say ("СТОП: " + $t) "Red"
  Say "Ничего больше не делаю. Что уже перенесено, написано выше." "Red"
  exit 1
}

if (-not (Test-Path -LiteralPath $root)) { Stop-Here "не нашёл папку $root" }
if (-not $pk) { Stop-Here "запускай через pereezd.cmd" }
$repo = (Resolve-Path -LiteralPath (Join-Path $pk "..\..\..")).Path.TrimEnd('\')
if (-not (Test-Path -LiteralPath (Join-Path $repo ".git"))) { Stop-Here "$repo не похож на клон репозитория" }
$url = (& git -C $repo remote get-url origin 2>$null)
if ("$url" -notmatch "insta") { Stop-Here "клон $repo смотрит на '$url', а не на insta. Не переношу." }

# ---------- что переносим ----------
$ne = @($yt.ToLower(), $insta.ToLower(), $repo.ToLower())
$vse = @(Get-ChildItem -LiteralPath $root -Force)
$perenos = @(); $ostayutsya = @()
foreach ($x in $vse) {
  $p = $x.FullName.TrimEnd('\').ToLower()
  if ($ne -contains $p) { $ostayutsya += $x; continue }
  if ($repo.ToLower().StartsWith($p + "\")) { $ostayutsya += $x; continue }   # внутри лежит клон insta
  $perenos += $x
}
$konflikt = @($perenos | Where-Object { Test-Path -LiteralPath (Join-Path $yt $_.Name) })

# ---------- что мешает ----------
$smotr = @(Get-CimInstance Win32_Process | Where-Object {
  $_.CommandLine -and $_.CommandLine -match "smotritel" -and $_.ProcessId -ne $PID })
$capcut = @(Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.ProcessName -match "CapCut|JianyingPro" })
$rabota = @(Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.ProcessName -match "^(ffmpeg|ffprobe)$" })

Say "=== ПЛАН ПЕРЕЕЗДА (пока ничего не тронуто) ===" "Cyan"
Say "Клон insta сейчас: $repo"
Say "Перенесу в $yt :"
if ($perenos.Count -eq 0) { Say "  (нечего переносить)" } else { $perenos | ForEach-Object { Say ("  " + $_.Name) } }
Say "Останется на месте:"
$ostayutsya | ForEach-Object { Say ("  " + $_.Name) }
if ($repo.ToLower() -ne $cel.ToLower()) { Say "Клон insta перенесу в $cel" } else { Say "Клон insta уже на месте." }
Say "Смотрителей остановлю: $($smotr.Count) процесс(ов)."
Say ""
if ($konflikt.Count -gt 0) { Stop-Here ("в $yt уже есть: " + (($konflikt | ForEach-Object { $_.Name }) -join ", ") + ". Разберись руками и запусти снова.") }
if ($capcut.Count -gt 0) { Stop-Here "открыт CapCut. Если правил нарезку руками — сначала экспортируй. Закрой CapCut и запусти снова." }
if ($rabota.Count -gt 0) { Stop-Here ("сейчас что-то работает: " + (($rabota | ForEach-Object { $_.ProcessName } | Select-Object -Unique) -join ", ") + ". Похоже, идёт сборка ролика. Дождись конца и запусти снова.") }
if ((Test-Path -LiteralPath $cel) -and ($repo.ToLower() -ne $cel.ToLower())) { Stop-Here "$cel уже существует, а клон лежит в другом месте. Разберись руками." }

Say "Проверь список глазами: если в нём есть что-то НЕ от YouTube, закрой окно и убери это из $root." "Yellow"
Say "Табло в Docker этот скрипт не трогает. Если оно смотрит в переносимые папки, останови его сам." "Yellow"
$otvet = Read-Host 'Переносим? Напиши да'
if ($otvet.Trim().ToLower() -ne "да") { Say "Отмена. Ничего не тронуто."; exit 0 }

# ---------- 1. смотрители ----------
foreach ($t in @("KontentZavod-Smotritel", "Kanal2-Smotritel")) {
  Stop-ScheduledTask -TaskName $t -ErrorAction SilentlyContinue
}
foreach ($p in $smotr) { Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep -Seconds 3
Say "1. Смотрители остановлены." "Green"

# ---------- 3–4. перенос YouTube ----------
if (-not (Test-Path -LiteralPath $yt)) { New-Item -ItemType Directory -Path $yt | Out-Null }
foreach ($x in $perenos) {
  try { Move-Item -LiteralPath $x.FullName -Destination $yt; Say ("  перенёс: " + $x.Name) }
  catch { Stop-Here ("не смог перенести " + $x.Name + ": " + $_.Exception.Message) }
}
Say "3-4. Папки YouTube перенесены в $yt." "Green"

# ---------- 5. hranenie.md ----------
$h = Join-Path $yt "content-farm\ferma\hranenie.md"
if (Test-Path -LiteralPath $h) {
  $b = [IO.File]::ReadAllBytes($h)
  $bom = ($b.Length -ge 3 -and $b[0] -eq 0xEF -and $b[1] -eq 0xBB -and $b[2] -eq 0xBF)
  $enc = New-Object System.Text.UTF8Encoding($bom)
  $txt = [IO.File]::ReadAllText($h, $enc)
  $pat = "(?m)^([^\r\n]*(?:Медиапапка|База монтажа):[^\r\n]*?)" + [regex]::Escape($root) + "(?!\\YouTube)"
  $n = ([regex]::Matches($txt, $pat)).Count
  if ($n -gt 0) {
    $txt2 = [regex]::Replace($txt, $pat, { param($m) $m.Groups[1].Value + $yt })
    [IO.File]::WriteAllText($h, $txt2, $enc)
    Say "5. hranenie.md: поправлено строк — $n." "Green"
  } else { Say "5. hranenie.md: строк «Медиапапка» и «База монтажа» со старым путём не нашёл. Проверь руками." "Yellow" }
} else { Say "5. Не нашёл $h. Строки пути поправь руками." "Yellow" }

# ---------- 6. смотритель YouTube ----------
$ay = Join-Path $yt "content-farm\avtozapusk.cmd"
if (Test-Path -LiteralPath $ay) {
  Start-Process -FilePath "cmd.exe" -ArgumentList "/c", "`"$ay`"" -WorkingDirectory (Split-Path -Parent $ay)
  Say "6. Запустил avtozapusk.cmd YouTube-завода (откроется своё окно)." "Green"
} else { Say "6. Не нашёл $ay. Смотрителя YouTube запусти руками." "Yellow" }

# ---------- 7. клон insta ----------
Set-Location $env:TEMP
if ($repo.ToLower() -ne $cel.ToLower()) {
  if (-not (Test-Path -LiteralPath $insta)) { New-Item -ItemType Directory -Path $insta | Out-Null }
  try { Move-Item -LiteralPath $repo -Destination $cel; Say "7. Клон insta перенесён в $cel." "Green" }
  catch { Stop-Here ("не смог перенести клон insta: " + $_.Exception.Message + ". Закрой окна и программы, открытые в $repo, и перенеси папку руками.") }
}
$pk2 = Join-Path $cel "instagram-proekt\kanal-2-test\pk"
Remove-Item -LiteralPath (Join-Path $pk2 ".smotritel.lock") -ErrorAction SilentlyContinue
if (Get-ScheduledTask -TaskName "Kanal2-Smotritel" -ErrorAction SilentlyContinue) {
  & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $pk2 "avtozapusk.ps1")
  Say "   Автозапуск смотрителя канала 2 переписан на новый путь, смотритель запущен." "Green"
} else {
  Start-Process -FilePath "cmd.exe" -ArgumentList "/c", "`"$(Join-Path $pk2 'smotritel.cmd')`"" -WorkingDirectory $pk2
  Say "   Смотритель канала 2 запущен (окно «Канал 2 — смотритель»)." "Green"
}

Say ""
Say "=== ГОТОВО. Проверь сам ===" "Cyan"
Say "- журнал YouTube-смотрителя: первая строка с «медиапапка $yt», без ошибок про ненайденные папки;"
Say "- CapCut: проект нарезки мог потерять файлы, он хранит полные пути;"
Say "- табло в Docker: http://localhost:8080;"
Say "- старый путь в README.md и raspisanie.md фермы устарел, это правится в сессии YouTube-завода."
try { [IO.File]::WriteAllLines((Join-Path $insta "pereezd-otchet.txt"), $zhurnal, (New-Object System.Text.UTF8Encoding($true))) ; Write-Host "Отчёт: $insta\pereezd-otchet.txt" } catch {}
