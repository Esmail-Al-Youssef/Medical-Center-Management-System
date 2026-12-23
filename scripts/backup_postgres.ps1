[CmdletBinding()]
param(
    [string]$OutputDirectory = "backups"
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

if (-not (Test-Path '.env')) { throw 'ملف .env غير موجود. أنشئه أولاً من .env.example.' }
$dbName = Read-DotEnvValue 'DB_NAME' 'medical_center_db'
$dbUser = Read-DotEnvValue 'DB_USER' 'medical_center_user'
$dbHost = Read-DotEnvValue 'DB_HOST' '127.0.0.1'
$dbPort = Read-DotEnvValue 'DB_PORT' '5432'
$dbPassword = Read-DotEnvValue 'DB_PASSWORD'
if ([string]::IsNullOrWhiteSpace($dbPassword) -or $dbPassword.StartsWith('replace-with-')) {
    throw 'DB_PASSWORD غير مضبوط في .env.'
}

$pgDump = Get-Command 'pg_dump' -ErrorAction SilentlyContinue
$pgRestore = Get-Command 'pg_restore' -ErrorAction SilentlyContinue
if (-not $pgDump -or -not $pgRestore) { throw 'لم يتم العثور على pg_dump و pg_restore. أضف مجلد bin الخاص بـ PostgreSQL إلى PATH.' }

New-Item -ItemType Directory -Force -Path $OutputDirectory | Out-Null
$timestamp = Get-Date -Format 'yyyyMMdd_HHmmss'
$backupPath = Join-Path $OutputDirectory "$($dbName)_$timestamp.dump"
$env:PGPASSWORD = $dbPassword
try {
    & $pgDump.Source --format=custom --no-owner --no-acl --host=$dbHost --port=$dbPort --username=$dbUser --file=$backupPath $dbName
    if ($LASTEXITCODE -ne 0) { throw "فشل pg_dump برمز خروج $LASTEXITCODE." }
    if (-not (Test-Path $backupPath) -or (Get-Item $backupPath).Length -le 0) { throw 'ملف النسخة الاحتياطية غير موجود أو فارغ.' }
    & $pgRestore.Source --list $backupPath | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'تعذر قراءة فهرس النسخة الاحتياطية بواسطة pg_restore.' }
    Write-Host "تم إنشاء نسخة احتياطية والتحقق من فهرسها: $backupPath" -ForegroundColor Green
    if ((Test-Path 'media') -and (Get-ChildItem 'media' -Recurse -File -ErrorAction SilentlyContinue | Select-Object -First 1)) {
        $mediaZip = Join-Path $OutputDirectory "media_$timestamp.zip"
        Compress-Archive -Path 'media\*' -DestinationPath $mediaZip -Force
        Write-Host "تم أرشفة مجلد media (الصور الشخصية ومرفقات الأشعة): $mediaZip" -ForegroundColor Green
    }
    Write-Host 'احتفظ بنسخة ثانية خارج جهاز التشغيل، وانسخ مجلد media بصورة منفصلة إذا كان يحتوي مرفقات.' -ForegroundColor Yellow
}
finally {
    Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
}
