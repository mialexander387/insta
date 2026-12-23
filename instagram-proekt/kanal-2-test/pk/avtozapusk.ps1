# Автозапуск смотрителя канала 2 при входе в Windows. Вызывается из avtozapusk.cmd.
param([string]$cmd = "")
$name = "Kanal2-Smotritel"
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
if ($cmd -eq "udalit") {
  Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction SilentlyContinue
  Write-Host "Автозапуск смотрителя канала 2 выключен."
  exit 0
}
$target = Join-Path $dir "smotritel.cmd"
if (-not (Test-Path $target)) { Write-Host "Не нашёл $target"; exit 1 }
$action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c start `"Канал 2`" /min `"$target`"" -WorkingDirectory $dir
$trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$trigger.Delay = "PT3M"
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -StartWhenAvailable
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings -RunLevel Limited -Description "Канал 2: смотритель очереди монтажа (pk\smotritel.py)" -Force | Out-Null
Write-Host "Готово: смотритель канала 2 будет запускаться сам через 3 минуты после входа в Windows (свёрнутым окном)."
Remove-Item (Join-Path $dir ".smotritel.lock") -ErrorAction SilentlyContinue
Start-ScheduledTask -TaskName $name
Write-Host "Запустил."
