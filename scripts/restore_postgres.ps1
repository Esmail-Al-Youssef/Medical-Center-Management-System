[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$BackupFile,
    [switch]$ConfirmRestore
)

$ErrorActionPreference = 'Stop'

function Read-DotEnvValue([string]$Name, [string]$DefaultValue = '') {
    $line = Get-Content '.env' | Where-Object { $_ -match "^\s*$([regex]::Escape($Name))\s*=" } | Select-Object -Last 1
    if (-not $line) { return $DefaultValue }
    $value = ($line -replace "^\s*$([regex]::Escape($Name))\s*=", '').Trim()
    if (($value.StartsWith('"') -and $value.EndsWith('"')) -or ($value.StartsWith("'") -and $value.EndsWith("'"))) {
        $value = $value.Substring(1, $value.Length - 2)
    }
    return $value
}

if (-not $ConfirmRestore) {
    throw 'الاستعادة لم تبدأ. راجع قاعدة الهدف وخذ نسخة احتياطية منها، ثم أعد التشغيل مع -ConfirmRestore.'
}
if (-not (Test-Path '.env')) { throw 'ملف .env غير موجود.' }
if (-not (Test-Path $BackupFile -PathType Leaf)) { throw "ملف النسخة غير موجود: $BackupFile" }
$dbName = Read-DotEnvValue 'DB_NAME' 'medical_center_db'
$dbUser = Read-DotEnvValue 'DB_USER' 'medical_center_user'
$dbHost = Read-DotEnvValue 'DB_HOST' '127.0.0.1'
$dbPort = Read-DotEnvValue 'DB_PORT' '5432'
$dbPassword = Read-DotEnvValue 'DB_PASSWORD'
if ([string]::IsNullOrWhiteSpace($dbPassword) -or $dbPassword.StartsWith('replace-with-')) {
    throw 'DB_PASSWORD غير مضبوط في .env.'
}
$pgRestore = Get-Command 'pg_restore' -ErrorAction SilentlyContinue
if (-not $pgRestore) { throw 'لم يتم العثور على pg_restore. أضف مجلد bin الخاص بـ PostgreSQL إلى PATH.' }

Write-Host "سيتم الاستعادة إلى قاعدة البيانات: $dbName على $dbHost`:$dbPort" -ForegroundColor Yellow
Write-Host 'يجب أن تكون قاعدة الهدف فارغة. هذا السكربت لا يحذف الجداول الموجودة ولا ينفذ --clean.' -ForegroundColor Yellow
$env:PGPASSWORD = $dbPassword
try {
    & $pgRestore.Source --list $BackupFile | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'الملف ليس نسخة PostgreSQL قابلة للقراءة.' }
    & $pgRestore.Source --exit-on-error --single-transaction --no-owner --no-acl --host=$dbHost --port=$dbPort --username=$dbUser --dbname=$dbName $BackupFile
    if ($LASTEXITCODE -ne 0) { throw "فشلت الاستعادة برمز خروج $LASTEXITCODE. افحص أن قاعدة الهدف فارغة وأن الامتدادات المطلوبة متاحة." }
    Write-Host 'اكتملت الاستعادة. نفّذ فحوص Django والاختبارات قبل إعادة استخدام النظام.' -ForegroundColor Green
}
finally {
    Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
}
