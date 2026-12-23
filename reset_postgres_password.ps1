# Safely change the postgres password only after authenticating as the current administrator.
# This intentionally does not use postgres --single mode or bypass PostgreSQL authentication.
$ErrorActionPreference = 'Stop'
$psqlCommand = Get-Command psql -ErrorAction SilentlyContinue
$psql = if ($psqlCommand) { $psqlCommand.Source } else { $null }
if (-not $psql) {
    $versions = Get-ChildItem 'C:\Program Files\PostgreSQL' -Directory -ErrorAction SilentlyContinue | Where-Object { $_.Name -match '^\d+(\.\d+)?$' } | Sort-Object { [version]$_.Name } -Descending
    foreach ($v in $versions) { $candidate = Join-Path $v.FullName 'bin\psql.exe'; if (Test-Path $candidate) { $psql = $candidate; break } }
}
if (-not $psql) { Write-Host 'لم يتم العثور على psql.exe. ثبّت أدوات PostgreSQL أو أضف مجلد bin إلى PATH.' -ForegroundColor Red; exit 1 }
$hostName = Read-Host 'PostgreSQL host (افتراضي 127.0.0.1)'
if ([string]::IsNullOrWhiteSpace($hostName)) { $hostName = '127.0.0.1' }
$port = Read-Host 'PostgreSQL port (افتراضي 5432)'
if ([string]::IsNullOrWhiteSpace($port)) { $port = '5432' }
$adminSecure = Read-Host 'أدخل كلمة مرور postgres الحالية للمصادقة (لن تظهر)' -AsSecureString
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($adminSecure)
try { $adminPassword = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
$env:PGPASSWORD = $adminPassword
try {
    & $psql -X -U postgres -h $hostName -p $port -d postgres -c '\password postgres'
    if ($LASTEXITCODE -ne 0) { throw 'فشل تغيير كلمة المرور. يلزم نجاح المصادقة بكلمة المرور الإدارية الحالية.' }
    Write-Host 'تم تغيير كلمة المرور عبر psql بعد المصادقة الحالية. لم يتم إيقاف خدمة PostgreSQL أو تجاوز المصادقة.' -ForegroundColor Green
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
} finally {
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
    $adminPassword = $null
}
