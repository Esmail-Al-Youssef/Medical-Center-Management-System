<#
  يسجّل مهام Windows Task Scheduler اليومية (تشغيل مرة واحدة كمسؤول):
    1) نسخة احتياطية يومياً 02:00  (scripts\backup_postgres.ps1 + أرشيف media)
    2) مهام النظام اليومية 07:30    (تنبيه صلاحية الأدوية + تذكير المواعيد)
  الاستخدام:  powershell -ExecutionPolicy Bypass -File scripts\register_daily_tasks.ps1
  للإزالة:    Unregister-ScheduledTask -TaskName 'MCMS Backup','MCMS Daily' -Confirm:$false
#>
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root 'venv\Scripts\python.exe'
if (-not (Test-Path $python)) { throw "لم يُعثر على $python. شغّل run_all.bat أولاً لإنشاء البيئة." }

$backupAction = New-ScheduledTaskAction -Execute 'powershell.exe' `
    -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$root\scripts\backup_postgres.ps1`"" -WorkingDirectory $root
Register-ScheduledTask -TaskName 'MCMS Backup' -Action $backupAction -Trigger (New-ScheduledTaskTrigger -Daily -At 2:00am) `
    -Description 'نسخة احتياطية يومية لقاعدة بيانات المركز الطبي' -Force | Out-Null

$dailyCmd = "& `"$python`" manage.py check_stock_expiry; & `"$python`" manage.py send_appointment_reminders"
$dailyAction = New-ScheduledTaskAction -Execute 'powershell.exe' `
    -Argument "-NoProfile -ExecutionPolicy Bypass -Command `"$dailyCmd`"" -WorkingDirectory $root
Register-ScheduledTask -TaskName 'MCMS Daily' -Action $dailyAction -Trigger (New-ScheduledTaskTrigger -Daily -At 7:30am) `
    -Description 'تنبيه صلاحية الأدوية وتذكير المواعيد' -Force | Out-Null

Write-Host 'تم تسجيل المهمتين: MCMS Backup (02:00) و MCMS Daily (07:30).' -ForegroundColor Green
