[CmdletBinding()]
param(
    [switch]$EnableQuickTunnel,
    [switch]$SetupOnly,
    [ValidateSet('1','2','3')][string]$Mode = ''
)

# One-command setup. The default mode is local-only; no public listener or tunnel.
$ErrorActionPreference = 'Stop'
# ترميز موحّد UTF-8 (يمنع تشويه العربية بين PowerShell وPython ويجعل سجلات الاختبار UTF-8).
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8; $OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUTF8 = '1'
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot

# قائمة التشغيل (محلي / رابط عام / تجهيز فقط) تظهر عند التشغيل بلا معاملات. run_tunnel.bat أو -EnableQuickTunnel يتخطاها.
if ($Mode -eq '2') { $EnableQuickTunnel = $true }
elseif ($Mode -eq '3') { $SetupOnly = $true }

# قائمة طريقة التشغيل (تظهر فقط عند التشغيل بلا معاملات؛ run_tunnel.bat يمرّر -EnableQuickTunnel فلا تظهر).
if ([string]::IsNullOrEmpty($Mode) -and -not $EnableQuickTunnel -and -not $SetupOnly) {
    Write-Host ''
    Write-Host 'اختر طريقة التشغيل:' -ForegroundColor Cyan
    Write-Host '  [1] تشغيل محلي (رابط محلي على هذا الجهاز فقط: http://127.0.0.1:8000/)' -ForegroundColor Cyan
    Write-Host '  [2] تشغيل برابط عام مؤقت (DEMO فقط؛ يطلب تأكيدات أمان إضافية)' -ForegroundColor Cyan
    Write-Host '  [3] تجهيز بيئة المشروع فقط (بدون تشغيل الخادم)' -ForegroundColor Cyan
    $modeAnswer = (Read-Host 'اكتب 1 أو 2 أو 3 (Enter = 1 تشغيل محلي)').Trim()
    if ($modeAnswer -eq '2') { $EnableQuickTunnel = $true }
    elseif ($modeAnswer -eq '3') { $SetupOnly = $true }
    elseif ($modeAnswer -ne '' -and $modeAnswer -ne '1') { Write-Host 'إدخال غير معروف؛ سأعتمد التشغيل المحلي (1).' -ForegroundColor Yellow }
}

function Stop-WithMessage([string]$Message) {
    Write-Host "`n[خطأ] $Message" -ForegroundColor Red
    exit 1
}
function Sql-Literal([string]$Value) { return "'" + $Value.Replace("'", "''") + "'" }
function Sql-Identifier([string]$Value) { return '"' + $Value.Replace('"', '""') + '"' }
function Read-EnvFile([string]$Path) {
    $values = @{}
    foreach ($line in Get-Content -LiteralPath $Path) {
        if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)\s*$') {
            $value = $matches[2].Trim()
            if ($value.Length -ge 2 -and $value.StartsWith('"') -and $value.EndsWith('"')) {
                $value = $value.Substring(1, $value.Length - 2)
                $value = $value.Replace('\\', '\').Replace('\"', '"')
            } elseif ($value.Length -ge 2 -and $value.StartsWith("'") -and $value.EndsWith("'")) {
                $value = $value.Substring(1, $value.Length - 2)
            }
            $values[$matches[1]] = $value
        }
    }
    return $values
}
function Write-EnvValue([string]$Path, [string]$Key, [string]$Value) {
    # python-dotenv understands double-quoted values; escaping keeps #, $, spaces,
    # and quote/backslash characters from being parsed as comments or syntax.
    $encoded = '"' + $Value.Replace('\', '\\').Replace('"', '\"') + '"'
    $lines = [System.Collections.Generic.List[string]]::new()
    $found = $false
    foreach ($line in Get-Content -LiteralPath $Path) {
        if ($line -match ('^\s*' + [regex]::Escape($Key) + '\s*=')) {
            $lines.Add($Key + '=' + $encoded)
            $found = $true
        } else {
            $lines.Add($line)
        }
    }
    if (-not $found) { $lines.Add($Key + '=' + $encoded) }
    [System.IO.File]::WriteAllText($Path, (($lines -join "`r`n") + "`r`n"), (New-Object System.Text.UTF8Encoding($false)))
}
function Invoke-PsqlNative([string]$PsqlPath, [string[]]$Arguments) {
    # Windows PowerShell 5.1 can turn native stderr into a terminating NativeCommandError
    # when ErrorActionPreference=Stop. Keep the failure in LASTEXITCODE so setup can
    # deliberately fall back to the PostgreSQL administrator recovery path.
    $previousPreference = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        $output = @(& $PsqlPath @Arguments 2>$null)
        $nativeExitCode = $LASTEXITCODE
        return [pscustomobject]@{ ExitCode = $nativeExitCode; Output = ($output -join "`n") }
    } finally {
        $ErrorActionPreference = $previousPreference
    }
}
function Invoke-Psql([string]$PsqlPath, [string]$Database, [string]$Sql, [string]$User, [string]$HostName, [string]$Port) {
    $sqlFile = Join-Path $env:TEMP ("mcms-" + [guid]::NewGuid().ToString('N') + '.sql')
    try {
        [System.IO.File]::WriteAllText($sqlFile, $Sql, (New-Object System.Text.UTF8Encoding($false)))
        # Restrict the transient SQL file (may contain a newly generated DB password) to this Windows account.
        $currentAccount = "$($env:USERDOMAIN)\$($env:USERNAME)"
        & icacls $sqlFile /inheritance:r /grant:r "${currentAccount}:(F)" "*S-1-5-18:(F)" "*S-1-5-32-544:(F)" *> $null
        if ($LASTEXITCODE -ne 0) { throw 'تعذر تقييد صلاحيات ملف SQL المؤقت؛ أوقفت العملية لحماية كلمة المرور.' }
        $result = Invoke-PsqlNative $PsqlPath @('-w','-X','-U',$User,'-h',$HostName,'-p',$Port,'-d',$Database,'-v','ON_ERROR_STOP=1','-f',$sqlFile)
        return $result.ExitCode
    } finally {
        Remove-Item -LiteralPath $sqlFile -Force -ErrorAction SilentlyContinue
    }
}

function Invoke-DjangoTests([string]$Py, [string[]]$Groups = @('strict', 'compat')) {
    # مجموعتان إلزاميتان بسجلين منفصلين (scripts\test_gate.py):
    #  strict : الوضع الآمن MCMS_STRICT_TESTS=1 (بلا أي توافق قديم) للاختبارات الموسومة strict
    #  compat : اختبارات الانحدار القديمة في وضع التوافق (بقية الاختبارات)
    # لا يُسجَّل نجاح إن وُجد فشل أو اختبار متخطى أو صفر اختبار.
    New-Item -ItemType Directory -Force -Path (Join-Path $ProjectRoot '.runtime') | Out-Null
    $previous = $ErrorActionPreference
    $overall = 0
    foreach ($group in $Groups) {
        $log = Join-Path $ProjectRoot ".runtime\last_test_run_$group.log"
        Set-Content -LiteralPath $log -Value '' -Encoding UTF8
        try {
            $ErrorActionPreference = 'Continue'
            if ($group -eq 'strict') {
                $env:MCMS_STRICT_TESTS = '1'
                Write-Host '--- مجموعة الاختبارات الآمنة (strict) ---' -ForegroundColor Cyan
                & $Py manage.py test --noinput --tag strict 2>&1 | ForEach-Object { $line = if ($_ -is [System.Management.Automation.ErrorRecord]) { $_.Exception.Message } else { "$_" }; Add-Content -LiteralPath $log -Value $line -Encoding UTF8; $line } | Out-Host
            } else {
                Remove-Item Env:MCMS_STRICT_TESTS -ErrorAction SilentlyContinue
                Write-Host '--- مجموعة اختبارات الانحدار (compat) ---' -ForegroundColor Cyan
                & $Py manage.py test --noinput --exclude-tag strict 2>&1 | ForEach-Object { $line = if ($_ -is [System.Management.Automation.ErrorRecord]) { $_.Exception.Message } else { "$_" }; Add-Content -LiteralPath $log -Value $line -Encoding UTF8; $line } | Out-Host
            }
            $code = $LASTEXITCODE
        } finally {
            $ErrorActionPreference = $previous
            Remove-Item Env:MCMS_STRICT_TESTS -ErrorAction SilentlyContinue
        }
        if ($code -eq 0) {
            & $Py scripts\test_gate.py record $group $log | Out-Host
            if ($LASTEXITCODE -ne 0) { $overall = 1 }
        } else { $overall = $code }
    }
    return $overall
}

Write-Host '=== Medical Center Management System: One-Command Setup ===' -ForegroundColor Cyan
$buildFile = Join-Path $ProjectRoot 'BUILD_ID.txt'
if (Test-Path $buildFile) { Write-Host ("النسخة: " + (Get-Content $buildFile -TotalCount 1)) -ForegroundColor Cyan }
Write-Host 'الوضع الافتراضي محلي فقط. النفق العام لا يعمل إلا عند تمرير -EnableQuickTunnel.' -ForegroundColor Cyan

# 1) Verify Python and keep the existing venv whenever it still works.
$pythonCommand = Get-Command python -ErrorAction SilentlyContinue
if (-not $pythonCommand) { Stop-WithMessage 'Python غير موجود في PATH. ثبّت Python 3.11+ مع Add Python to PATH.' }
$pythonVersion = & python -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
if ($LASTEXITCODE -ne 0) { Stop-WithMessage 'تعذر تشغيل Python.' }
$versionParts = $pythonVersion.Split('.')
if ([int]$versionParts[0] -lt 3 -or ([int]$versionParts[0] -eq 3 -and [int]$versionParts[1] -lt 11)) {
    Stop-WithMessage "Python $pythonVersion غير مدعوم. المطلوب Python 3.11 أو أحدث."
}
Write-Host "[OK] Python $pythonVersion" -ForegroundColor Green

$venvPython = Join-Path $ProjectRoot 'venv\Scripts\python.exe'
$venvHealthy = $false
if (Test-Path $venvPython) {
    & $venvPython --version *> $null
    $venvHealthy = ($LASTEXITCODE -eq 0)
}
if (-not $venvHealthy) {
    $venvPath = Join-Path $ProjectRoot 'venv'
    if (Test-Path $venvPath) {
        $backupName = 'venv.broken.' + (Get-Date -Format 'yyyyMMdd-HHmmss')
        Rename-Item -LiteralPath $venvPath -NewName $backupName
        Write-Host "احتفظت بالبيئة المعطوبة باسم $backupName بدلاً من حذفها." -ForegroundColor Yellow
    }
    & python -m venv venv
    if ($LASTEXITCODE -ne 0) { Stop-WithMessage 'فشل إنشاء البيئة الافتراضية.' }
}

Write-Host '[1/8] تثبيت المكتبات الناقصة والتحقق من تعارضاتها...' -ForegroundColor Cyan
# pip install -r is idempotent; avoid upgrading pip on every launch and avoid needless network work.
& $venvPython -m pip --version
if ($LASTEXITCODE -ne 0) { Stop-WithMessage 'pip غير متاح داخل البيئة الافتراضية.' }
& $venvPython -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { Stop-WithMessage 'فشل تثبيت مكتبات requirements.txt.' }
& $venvPython -m pip check
if ($LASTEXITCODE -ne 0) { Stop-WithMessage 'اكتشف pip تعارضاً بين المكتبات؛ راجع تفاصيل pip check أعلاه.' }

# 2) Create a private local .env only when absent. Never overwrite an existing one.
$envPath = Join-Path $ProjectRoot '.env'
$createdEnvNow = $false
if (-not (Test-Path $envPath)) {
    if (-not (Test-Path '.env.example')) { Stop-WithMessage 'الملف .env.example مفقود.' }
    Copy-Item '.env.example' '.env'
    $secretKey = & $venvPython -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
    if ($LASTEXITCODE -ne 0) { Stop-WithMessage 'تعذر إنشاء DJANGO_SECRET_KEY.' }
    $generatedDbPassword = & $venvPython -c "import secrets; print(secrets.token_urlsafe(32))"
    if ($LASTEXITCODE -ne 0) { Stop-WithMessage 'تعذر إنشاء كلمة مرور قاعدة البيانات.' }
    Write-EnvValue $envPath 'DJANGO_SECRET_KEY' $secretKey
    Write-EnvValue $envPath 'DB_PASSWORD' $generatedDbPassword
    $createdEnvNow = $true
    Write-Host '[OK] أنشأت .env بمفتاح سري وكلمة مرور عشوائيين. لا تتم مشاركة هذا الملف.' -ForegroundColor Green
}
# Restrict secrets to the current Windows account, SYSTEM, and local Administrators.
$currentAccount = "$($env:USERDOMAIN)\$($env:USERNAME)"
& icacls $envPath /inheritance:r /grant:r "${currentAccount}:(F)" "*S-1-5-18:(F)" "*S-1-5-32-544:(F)" *> $null
if ($LASTEXITCODE -ne 0) { Stop-WithMessage 'تعذر تأمين صلاحيات ملف .env عبر icacls؛ لم أتابع تشغيل المشروع.' }
$cfg = Read-EnvFile $envPath
foreach ($key in @('DJANGO_SECRET_KEY','DB_NAME','DB_USER','DB_PASSWORD','DB_HOST','DB_PORT')) {
    if (-not $cfg.ContainsKey($key) -or [string]::IsNullOrWhiteSpace([string]$cfg[$key]) -or $cfg[$key] -match '^replace-') {
        Stop-WithMessage "القيمة $key غير مضبوطة في .env. أكملها ثم أعد تشغيل الأمر. لن أستبدل ملف البيئة الموجود."
    }
}
if ($cfg['DB_NAME'] -notmatch '^[A-Za-z_][A-Za-z0-9_]{0,62}$' -or $cfg['DB_USER'] -notmatch '^[A-Za-z_][A-Za-z0-9_]{0,62}$') {
    Stop-WithMessage 'DB_NAME وDB_USER يجب أن يكونا معرفين صالحين في PostgreSQL (حروف إنجليزية وأرقام وشرطة سفلية، وبداية حرف/شرطة سفلية).'
}
if ($cfg['DB_HOST'] -notin @('localhost','127.0.0.1','::1')) {
    Stop-WithMessage 'لأمان هذا المشغّل، يجب أن يكون DB_HOST محلياً (localhost أو 127.0.0.1 أو ::1). لا تفتح PostgreSQL على الإنترنت.'
}
if ($cfg['DB_PORT'] -notmatch '^\d{1,5}$' -or [int]$cfg['DB_PORT'] -lt 1 -or [int]$cfg['DB_PORT'] -gt 65535) {
    Stop-WithMessage 'DB_PORT غير صالح.'
}
# Keep Django's environment identical to the validated .env values. This avoids
# inherited machine-level DB_* variables silently pointing Django elsewhere.
$env:DB_NAME = $cfg['DB_NAME']
$env:DB_USER = $cfg['DB_USER']
$env:DB_PASSWORD = $cfg['DB_PASSWORD']
$env:DB_HOST = $cfg['DB_HOST']
$env:DB_PORT = $cfg['DB_PORT']

# 3) PostgreSQL tools, role/database bootstrap (create-if-missing only).
Write-Host '[2/8] فحص PostgreSQL وقاعدة البيانات...' -ForegroundColor Cyan
# Detect a locally installed Windows service before treating a failed TCP probe
# as a credentials/database problem. Starting a stopped service always requires
# an explicit user confirmation; no service configuration is changed.
$postgresServices = @(Get-Service -ErrorAction SilentlyContinue | Where-Object {
    $_.Name -match '^postgresql(?:[-_].*)?$' -or $_.DisplayName -match 'PostgreSQL'
})
$runningPostgresServices = @($postgresServices | Where-Object { $_.Status -eq 'Running' })
if ($runningPostgresServices.Count -eq 0 -and $postgresServices.Count -eq 1 -and $postgresServices[0].Status -eq 'Stopped') {
    $service = $postgresServices[0]
    Write-Host "تم العثور على خدمة PostgreSQL '$($service.Name)' لكنها متوقفة." -ForegroundColor Yellow
    $startServiceChoice = Read-Host 'هل تريد تشغيل الخدمة الآن؟ لن تتغير إعداداتها. اكتب Y للموافقة أو N للإلغاء'
    if ($startServiceChoice -match '(?i)^(?:y|yes)$') {
        try {
            Start-Service -Name $service.Name -ErrorAction Stop
            $service = Get-Service -Name $service.Name -ErrorAction Stop
            $service.WaitForStatus([System.ServiceProcess.ServiceControllerStatus]::Running, [TimeSpan]::FromSeconds(30))
            Write-Host "[OK] خدمة PostgreSQL '$($service.Name)' أصبحت تعمل." -ForegroundColor Green
        } catch {
            Stop-WithMessage "تعذر تشغيل خدمة PostgreSQL '$($service.Name)'. قد تحتاج إلى صلاحية مسؤول Windows. لم يتم تعديل إعدادات الخدمة. التفاصيل: $($_.Exception.Message)"
        }
    } else {
        Stop-WithMessage "ألغيت تشغيل خدمة PostgreSQL '$($service.Name)'. شغّلها يدوياً ثم أعد run_all.bat."
    }
} elseif ($runningPostgresServices.Count -eq 0 -and $postgresServices.Count -gt 1) {
    $serviceSummary = ($postgresServices | ForEach-Object { "$($_.Name) [$($_.Status)]" }) -join '; '
    Stop-WithMessage "عُثر على عدة خدمات PostgreSQL ولا يمكن اختيار النسخة الصحيحة بأمان: $serviceSummary. شغّل خدمة المنفذ المحدد في .env يدوياً ثم أعد التشغيل."
}
$psqlCommand = Get-Command psql -ErrorAction SilentlyContinue
$psql = if ($psqlCommand) { $psqlCommand.Source } else { $null }
if (-not $psql) {
    $pgRoot = 'C:\Program Files\PostgreSQL'
    $pgVersions = Get-ChildItem $pgRoot -Directory -ErrorAction SilentlyContinue | Where-Object { $_.Name -match '^\d+(\.\d+)?$' } | Sort-Object { [version]("$($_.Name).0") } -Descending
    foreach ($pgVersion in $pgVersions) {
        $candidate = Join-Path $pgVersion.FullName 'bin\psql.exe'
        if (Test-Path $candidate) { $psql = $candidate; break }
    }
}
if (-not $psql) { Stop-WithMessage 'لم يتم العثور على psql.exe. أعد تشغيل مثبت PostgreSQL واختر أدوات سطر الأوامر أو أضف مجلد bin إلى PATH.' }

$dbHost = $cfg['DB_HOST']; $dbPort = $cfg['DB_PORT']; $dbName = $cfg['DB_NAME']; $dbUser = $cfg['DB_USER']; $dbPassword = $cfg['DB_PASSWORD']
$appConnectionOk = $false
$env:PGPASSWORD = $dbPassword
try {
    $appProbe = Invoke-PsqlNative $psql @('-w','-X','-U',$dbUser,'-h',$dbHost,'-p',$dbPort,'-d',$dbName,'-tAc','SELECT 1;')
    $appConnectionOk = ($appProbe.ExitCode -eq 0)
} finally { Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue }

if (-not $appConnectionOk) {
    Write-Host 'لم ينجح اتصال مستخدم التطبيق. سأتحقق من وجود الدور/القاعدة دون تعديل الموجودين.' -ForegroundColor Yellow
    $adminSecure = Read-Host 'أدخل كلمة مرور PostgreSQL الإدارية للمستخدم postgres (لن تظهر)' -AsSecureString
    $adminPtr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($adminSecure)
    try { $adminPassword = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($adminPtr) } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($adminPtr) }
    $env:PGPASSWORD = $adminPassword
    try {
        $adminProbe = Invoke-PsqlNative $psql @('-w','-X','-U','postgres','-h',$dbHost,'-p',$dbPort,'-d','postgres','-tAc','SELECT 1;')
        if ($adminProbe.ExitCode -ne 0) { Stop-WithMessage 'فشل الاتصال الإداري بـ PostgreSQL. تحقق من الخدمة وكلمة المرور والمنفذ.' }
        $roleQuery = Invoke-PsqlNative $psql @('-w','-X','-U','postgres','-h',$dbHost,'-p',$dbPort,'-d','postgres','-tAc',("SELECT 1 FROM pg_roles WHERE rolname = " + (Sql-Literal $dbUser) + ';'))
        if ($roleQuery.ExitCode -ne 0) { Stop-WithMessage 'تعذر التحقق من دور PostgreSQL.' }
        $roleExists = $roleQuery.Output.Trim()
        if ($roleExists -ne '1') {
            $createRoleSql = 'CREATE ROLE ' + (Sql-Identifier $dbUser) + ' LOGIN PASSWORD ' + (Sql-Literal $dbPassword) + ';'
            $rc = Invoke-Psql $psql 'postgres' $createRoleSql 'postgres' $dbHost $dbPort
            if ($rc -ne 0) { Stop-WithMessage 'تعذر إنشاء دور PostgreSQL الخاص بالمشروع.' }
            Write-Host "[OK] أنشأت دور PostgreSQL $dbUser دون CREATEDB أو BYPASSRLS." -ForegroundColor Green
        } else {
            # First test the configured application credential against the maintenance
            # database. A missing target database must never be mistaken for a bad password.
            $env:PGPASSWORD = $dbPassword
            try {
                $roleCredentialProbe = Invoke-PsqlNative $psql @('-w','-X','-U',$dbUser,'-h',$dbHost,'-p',$dbPort,'-d','postgres','-tAc','SELECT 1;')
            } finally { $env:PGPASSWORD = $adminPassword }   # keep the postgres admin credential for the next admin step (was lost here)
            if ($roleCredentialProbe.ExitCode -ne 0) {
                Write-Host "[تحذير أمني] دور PostgreSQL '$dbUser' موجود، لكن DB_PASSWORD الحالية لا تسمح بتسجيل الدخول." -ForegroundColor Yellow
                Write-Host "تغيير كلمة المرور يؤثر في كل خدمة تستخدم هذا الدور. لن تتغير ملكية القاعدة أو الجداول أو البيانات." -ForegroundColor Yellow
                $expectedApproval = 'CHANGE ' + $dbUser
                $approval = Read-Host "للموافقة الصريحة على تغيير كلمة مرور الدور إلى DB_PASSWORD الحالية، اكتب حرفياً: $expectedApproval (أي إدخال آخر يلغي)"
                if ($approval -cne $expectedApproval) {
                    Stop-WithMessage "لم يتم تغيير كلمة المرور. حدّث DB_PASSWORD في .env إلى كلمة المرور الحالية للدور '$dbUser'، أو أعد التشغيل ووافق صراحةً إذا أردت تغييرها."
                }
                $resetRoleSql = 'ALTER ROLE ' + (Sql-Identifier $dbUser) + ' LOGIN PASSWORD ' + (Sql-Literal $dbPassword) + ';'
                $rc = Invoke-Psql $psql 'postgres' $resetRoleSql 'postgres' $dbHost $dbPort
                if ($rc -ne 0) { Stop-WithMessage 'تعذر تغيير كلمة مرور دور التطبيق بعد الموافقة الصريحة.' }
                Write-Host "[OK] تم تغيير كلمة مرور الدور '$dbUser' بعد الموافقة الصريحة." -ForegroundColor Green
            } else {
                Write-Host "[OK] كلمة مرور الدور '$dbUser' صحيحة؛ لم يتم تغييرها. إذا كانت قاعدة المشروع غير موجودة فسيتم إنشاؤها فقط." -ForegroundColor Green
            }
        }
        $databaseQuery = Invoke-PsqlNative $psql @('-w','-X','-U','postgres','-h',$dbHost,'-p',$dbPort,'-d','postgres','-tAc',("SELECT 1 FROM pg_database WHERE datname = " + (Sql-Literal $dbName) + ';'))
        if ($databaseQuery.ExitCode -ne 0) { Stop-WithMessage 'تعذر التحقق من قاعدة بيانات PostgreSQL.' }
        $databaseExists = $databaseQuery.Output.Trim()
        if ($databaseExists -ne '1') {
            $createDbSql = 'CREATE DATABASE ' + (Sql-Identifier $dbName) + ' OWNER ' + (Sql-Identifier $dbUser) + ';'
            $rc = Invoke-Psql $psql 'postgres' $createDbSql 'postgres' $dbHost $dbPort
            if ($rc -ne 0) { Stop-WithMessage 'تعذر إنشاء قاعدة البيانات. لم يتم حذف أو استبدال أي قاعدة موجودة.' }
            Write-Host "[OK] أنشأت قاعدة البيانات $dbName لأنّها لم تكن موجودة." -ForegroundColor Green
        } else {
            Write-Host "قاعدة البيانات $dbName موجودة؛ لم أغير ملكيتها أو جداولها أو بياناتها." -ForegroundColor Yellow
        }
        # Ensure the application role can open the existing database. CONNECT is
        # database-level only; this does not change ownership or grant table access.
        $grantConnectSql = 'GRANT CONNECT ON DATABASE ' + (Sql-Identifier $dbName) + ' TO ' + (Sql-Identifier $dbUser) + ';'
        $grantConnectRc = Invoke-Psql $psql 'postgres' $grantConnectSql 'postgres' $dbHost $dbPort
        if ($grantConnectRc -ne 0) { Stop-WithMessage 'تعذر منح CONNECT لدور التطبيق على قاعدة المشروع.' }
        # Required by appointment exclusion constraints; safe/idempotent, and never drops data.
        $extensionInstall = Invoke-PsqlNative $psql @('-w','-X','-U','postgres','-h',$dbHost,'-p',$dbPort,'-d',$dbName,'-v','ON_ERROR_STOP=1','-c','CREATE EXTENSION IF NOT EXISTS btree_gist;')
        if ($extensionInstall.ExitCode -ne 0) { Stop-WithMessage 'تعذر تثبيت امتداد btree_gist. اطلب من مسؤول PostgreSQL تثبيته في قاعدة المشروع.' }
    } finally {
        Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
        $adminPassword = $null
    }
    $env:PGPASSWORD = $dbPassword
    try {
        $recheck = Invoke-PsqlNative $psql @('-w','-X','-U',$dbUser,'-h',$dbHost,'-p',$dbPort,'-d',$dbName,'-tAc','SELECT 1;')
        if ($recheck.ExitCode -ne 0) {
            Stop-WithMessage "لا يستطيع $dbUser الاتصال بـ $dbName. لم أغير صلاحيات قاعدة موجودة. راجع كلمة المرور والمالك والمنح في PostgreSQL."
        }
    } finally { Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue }
}

# If we connected without admin privileges, check the required PostgreSQL extension via the app account.
$env:PGPASSWORD = $dbPassword
try {
    $extensionQuery = Invoke-PsqlNative $psql @('-w','-X','-U',$dbUser,'-h',$dbHost,'-p',$dbPort,'-d',$dbName,'-tAc',"SELECT 1 FROM pg_extension WHERE extname = 'btree_gist';")
    if ($extensionQuery.ExitCode -ne 0) { Stop-WithMessage 'تعذر التحقق من امتداد btree_gist.' }
    $extensionExists = $extensionQuery.Output.Trim()
    if ($extensionExists -ne '1') {
        Write-Host 'امتداد btree_gist غير مثبت؛ يلزم تثبيته مرة واحدة في قاعدة المشروع.' -ForegroundColor Yellow
        $extensionAdminSecure = Read-Host 'أدخل كلمة مرور postgres الحالية لتثبيت الامتداد المطلوب (لن تظهر)' -AsSecureString
        $extensionPtr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($extensionAdminSecure)
        try { $extensionAdminPassword = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($extensionPtr) } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($extensionPtr) }
        $env:PGPASSWORD = $extensionAdminPassword
        try {
            $extensionAdminProbe = Invoke-PsqlNative $psql @('-w','-X','-U','postgres','-h',$dbHost,'-p',$dbPort,'-d','postgres','-tAc','SELECT 1;')
            if ($extensionAdminProbe.ExitCode -ne 0) { Stop-WithMessage 'فشل المصادقة الإدارية؛ لم أتمكن من تثبيت btree_gist.' }
            $extensionInstall = Invoke-PsqlNative $psql @('-w','-X','-U','postgres','-h',$dbHost,'-p',$dbPort,'-d',$dbName,'-v','ON_ERROR_STOP=1','-c','CREATE EXTENSION IF NOT EXISTS btree_gist;')
            if ($extensionInstall.ExitCode -ne 0) { Stop-WithMessage 'تعذر تثبيت btree_gist داخل قاعدة المشروع.' }
        } finally {
            Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
            $extensionAdminPassword = $null
        }
    }
    $createDbQuery = Invoke-PsqlNative $psql @('-w','-X','-U',$dbUser,'-h',$dbHost,'-p',$dbPort,'-d',$dbName,'-tAc','SELECT rolcreatedb FROM pg_roles WHERE rolname = current_user;')
    if ($createDbQuery.ExitCode -eq 0) { $canCreateDb = $createDbQuery.Output.Trim() } else { $canCreateDb = 'f' }
} finally { Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue }
Write-Host "[OK] PostgreSQL connection: $dbName @ $dbHost`:$dbPort" -ForegroundColor Green

# 4) Django: consistency checks, unapplied migrations only, then non-destructive tests when permitted.
Write-Host '[3/8] فحص Django وتطبيق migrations الناقصة فقط...' -ForegroundColor Cyan
& $venvPython manage.py check
if ($LASTEXITCODE -ne 0) { Stop-WithMessage 'فشل manage.py check.' }
& $venvPython manage.py makemigrations --check --dry-run
if ($LASTEXITCODE -ne 0) { Stop-WithMessage 'هناك تغييرات Models بلا migrations. توقفت دون إنشاء migrations تلقائياً.' }
# حماية بيانات قاعدة قائمة قبل الترحيل: (1) يجب أن تكون مصنّفة صراحةً قاعدة تطوير MCMS_DB_ROLE=development،
# (2) نسخة احتياطية قابلة للتحقق قبل أي ترحيل ناقص، وإلا لا ترحيل تلقائي. لا حذف ولا إعادة إنشاء ولا استبدال أسرار.
$pending = $false
& $venvPython manage.py migrate --check *> $null
if ($LASTEXITCODE -ne 0) { $pending = $true }
$env:PGPASSWORD = $dbPassword
try {
    # خطوتان: لا يجوز مرجع مباشر لجدول غير موجود في نفس الاستعلام (يفشل التحليل على قاعدة فارغة).
    $tableProbe = Invoke-PsqlNative $psql @('-w','-X','-U',$dbUser,'-h',$dbHost,'-p',$dbPort,'-d',$dbName,'-tAc','SELECT CASE WHEN to_regclass(''public.django_migrations'') IS NULL THEN 0 ELSE 1 END;')
    if ($tableProbe.ExitCode -eq 0 -and $tableProbe.Output.Trim() -eq '0') {
        $hasAppliedRows = $tableProbe   # الجدول غير موجود: قاعدة فارغة
    } elseif ($tableProbe.ExitCode -eq 0) {
        $hasAppliedRows = Invoke-PsqlNative $psql @('-w','-X','-U',$dbUser,'-h',$dbHost,'-p',$dbPort,'-d',$dbName,'-tAc','SELECT CASE WHEN EXISTS (SELECT 1 FROM django_migrations) THEN 1 ELSE 0 END;')
    } else { $hasAppliedRows = $tableProbe }
} finally { Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue }
if ($hasAppliedRows.ExitCode -ne 0) { Stop-WithMessage 'تعذّر فحص حالة القاعدة قبل الترحيل؛ لن أرحّل دون التحقق (فشل آمن).' }
$existingDb = ($hasAppliedRows.Output.Trim() -eq '1')
if ($pending -and $existingDb) {
    $cfgNow = Read-EnvFile $envPath
    if ($cfgNow['MCMS_DB_ROLE'] -ne 'development') {
        Stop-WithMessage 'القاعدة موجودة وفيها بيانات وهناك migrations ناقصة. لن أرحّلها تلقائياً ما لم تُصنَّف صراحةً قاعدة تطوير: أضف MCMS_DB_ROLE=development إلى .env إن كانت كذلك فعلاً. (لا ترحيل تلقائي لقاعدة إنتاج.)'
    }
    $pgDump = if ($psql) { Join-Path (Split-Path -Parent $psql) 'pg_dump.exe' } else { $null }
    $pgRestore = if ($psql) { Join-Path (Split-Path -Parent $psql) 'pg_restore.exe' } else { $null }
    if (-not $pgDump -or -not (Test-Path $pgDump) -or -not (Test-Path $pgRestore)) {
        Stop-WithMessage 'تعذّر العثور على pg_dump/pg_restore بجانب psql: لا يمكن أخذ نسخة احتياطية، فلن أرحّل القاعدة الموجودة تلقائياً.'
    }
    $backupDir = Join-Path $ProjectRoot 'backups'
    New-Item -ItemType Directory -Force -Path $backupDir | Out-Null
    $backupFile = Join-Path $backupDir ('pre_migrate_' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.dump')
    $env:PGPASSWORD = $dbPassword
    try {
        $previousEap = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
        & $pgDump -w -Fc -U $dbUser -h $dbHost -p $dbPort -f $backupFile $dbName 2>$null
        $dumpRc = $LASTEXITCODE
        & $pgRestore --list $backupFile *> $null
        $verifyRc = $LASTEXITCODE
        $ErrorActionPreference = $previousEap
    } finally { Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue }
    if ($dumpRc -ne 0 -or $verifyRc -ne 0 -or -not (Test-Path $backupFile) -or (Get-Item $backupFile).Length -lt 1024) {
        Stop-WithMessage 'فشل أخذ/التحقق من النسخة الاحتياطية قبل الترحيل. لم أرحّل القاعدة ولم أغيّر شيئاً.'
    }
    Write-Host "[OK] نسخة احتياطية موثّقة قبل الترحيل: $backupFile" -ForegroundColor Green
}
& $venvPython manage.py migrate --noinput
if ($LASTEXITCODE -ne 0) { Stop-WithMessage 'فشل تطبيق migrations. لم أحذف أو أعد إنشاء قاعدة البيانات. إن ذكر الخطأ فروعاً بلا مستشفى: شغّل  venv\Scripts\python manage.py assign_legacy_hospital --name "اسم المستشفى"  ثم أعد run_all.bat.' }
# جدول الكاش المشترك (حدّ محاولات الدخول ورموز 2FA) + قائمة التداخلات الدوائية المرجعية؛ كلاهما آمن التكرار.
& $venvPython manage.py createcachetable
if ($LASTEXITCODE -ne 0) { Stop-WithMessage 'فشل createcachetable.' }
& $venvPython manage.py load_interactions
if ($LASTEXITCODE -ne 0) { Stop-WithMessage 'فشل load_interactions.' }
# مدير النظام: إن لم يوجد أي مدير يُطلب إنشاؤه الآن (اسم مستخدم + كلمة مرور قوية).
$hasAdmin = (& $venvPython manage.py shell -c "from accounts.models import User; print(User.objects.filter(role='ADMIN', is_active=True).exists())" 2>$null | Select-Object -Last 1)
if ($hasAdmin -eq 'False') {
    Write-Host 'لا يوجد مالك منصة. أدخل بياناته الآن مرة واحدة (كلمة المرور لا تظهر ولا تُخزَّن في أي ملف):' -ForegroundColor Yellow
    & $venvPython manage.py createsuperuser
    if ($LASTEXITCODE -ne 0) { Stop-WithMessage 'فشل إنشاء مدير النظام.' }
}

Write-Host '[4/8] فحوص المصدر والقوالب ومسارات URL...' -ForegroundColor Cyan
& $venvPython scripts\static_audit.py
if ($LASTEXITCODE -ne 0) { Stop-WithMessage 'فشل الفحص الساكن للمصدر والقوالب.' }
& $venvPython scripts\audit_urls.py
if ($LASTEXITCODE -ne 0) { Stop-WithMessage 'فشل فحص مسارات URL.' }
& $venvPython scripts\check_template_balance.py
if ($LASTEXITCODE -ne 0) { Stop-WithMessage 'فشل فحص توازن القوالب.' }
& $venvPython scripts\check_po_coverage.py
if ($LASTEXITCODE -ne 0) { Stop-WithMessage 'فشل فحص تغطية الترجمة.' }
& $venvPython manage.py install_db_guards
if ($LASTEXITCODE -ne 0) { Stop-WithMessage 'فشل تثبيت ضوابط قاعدة البيانات (db guards).' }

# قرار الاختبارات: Enter يتخطاها (حتى في أول تشغيل)، وR يشغّلها. فحوص البيئة/القاعدة أعلاه لا تُتخطى أبداً.
$gate = @(& $venvPython scripts\test_gate.py status)
if ($gate.Count -gt 0 -and $gate[0] -ne 'NONE') {
    $gate | Select-Object -Skip 1 | ForEach-Object { Write-Host $_ -ForegroundColor Yellow }
} else {
    Write-Host 'لا يوجد سجل نجاح سابق لاختبارات هذه النسخة.' -ForegroundColor Yellow
}
Write-Host 'اضغط Enter لتخطي الاختبارات وتكملة التشغيل (تبقى غير مُشغَّلة ولا يُسجَّل أي نجاح).' -ForegroundColor Cyan
Write-Host 'اكتب Q للاختبار السريع (اختبارات الأمان strict فقط ~ دقيقتان).' -ForegroundColor Cyan
$gateAnswer = Read-Host 'أو اكتب R للاختبارات الشاملة (strict + compat، أبطأ بكثير)'
if ($gateAnswer -match '^[Rr]$') { $testMode = '1'; $groupsToRun = @('strict', 'compat') }
elseif ($gateAnswer -match '^[Qq]$') { $testMode = '2'; $groupsToRun = @('strict') }
else { $testMode = '3'; $groupsToRun = @('strict') }
$testsRan = $false

if ($testMode -eq '3') {
    Write-Host '[5/8] تخطي الاختبارات بطلبك (Enter). لم تُشغَّل اختبارات في هذا التشغيل.' -ForegroundColor Yellow
} elseif ($canCreateDb -eq 't') {
    Write-Host '[5/8] تشغيل اختبارات Django على قاعدة الاختبار المنفصلة (قاعدة جديدة كل مرة --noinput)...' -ForegroundColor Cyan
    $testCode = Invoke-DjangoTests $venvPython $groupsToRun
    if ($testCode -ne 0) { Stop-WithMessage 'فشلت اختبارات Django. لم أبدأ الخادم. (أعد التشغيل واضغط Enter لتخطي الاختبارات.)' }
    $testsRan = $true
} else {
    Write-Host '[5/8] دور التطبيق لا يملك CREATEDB، ولن أمنحه هذه الصلاحية.' -ForegroundColor Yellow
    $testAdminUser = Read-Host 'أدخل اسم مستخدم PostgreSQL مخصصاً للاختبار ويملك CREATEDB (Enter لتخطي الاختبارات)'
    if ([string]::IsNullOrWhiteSpace($testAdminUser)) {
        Write-Host '[SKIPPED] اختبارات Django: لم يُقدَّم حساب اختبار إداري.' -ForegroundColor Yellow
    } elseif ($testAdminUser -eq $dbUser) {
        Write-Host '[SKIPPED] يجب أن يكون حساب الاختبار منفصلاً عن دور التطبيق المحدود.' -ForegroundColor Yellow
    } elseif ($testAdminUser -notmatch '^[A-Za-z_][A-Za-z0-9_]{0,62}$') {
        Write-Host '[SKIPPED] اسم حساب الاختبار غير صالح؛ لم تُمنح أي صلاحية.' -ForegroundColor Yellow
    } else {
        $testAdminSecure = Read-Host 'أدخل كلمة مرور حساب الاختبار (لن تُحفظ في .env)' -AsSecureString
        $testAdminPtr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($testAdminSecure)
        try { $testAdminPassword = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($testAdminPtr) } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($testAdminPtr) }
        $env:PGPASSWORD = $testAdminPassword
        try {
            $testAdminProbe = Invoke-PsqlNative $psql @('-w','-X','-U',$testAdminUser,'-h',$dbHost,'-p',$dbPort,'-d','postgres','-tAc','SELECT rolcreatedb FROM pg_roles WHERE rolname = current_user;')
        } finally { Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue }
        if ($testAdminProbe.ExitCode -ne 0 -or $testAdminProbe.Output.Trim() -ne 't') {
            Write-Host '[SKIPPED] حساب الاختبار غير قادر على الاتصال أو لا يملك CREATEDB؛ لم أغير صلاحيات أي دور.' -ForegroundColor Yellow
            $testAdminPassword = $null
        } else {
            # حساب الاختبار مؤقت داخل العملية فقط ولا يُكتب في .env؛ تُستعاد بيانات التطبيق المحدودة بعد الاختبار.
            $previousDbUser = [Environment]::GetEnvironmentVariable('DB_USER', 'Process')
            $previousDbPassword = [Environment]::GetEnvironmentVariable('DB_PASSWORD', 'Process')
            $testExitCode = 1
            try {
                $env:DB_USER = $testAdminUser
                $env:DB_PASSWORD = $testAdminPassword
                Write-Host "[5/8] تشغيل اختبارات Django على قاعدة test_$dbName بحساب الاختبار المؤقت..." -ForegroundColor Cyan
                $testExitCode = Invoke-DjangoTests $venvPython $groupsToRun
            } finally {
                if ($null -eq $previousDbUser) { Remove-Item Env:DB_USER -ErrorAction SilentlyContinue } else { $env:DB_USER = $previousDbUser }
                if ($null -eq $previousDbPassword) { Remove-Item Env:DB_PASSWORD -ErrorAction SilentlyContinue } else { $env:DB_PASSWORD = $previousDbPassword }
                $testAdminPassword = $null
            }
            if ($testExitCode -ne 0) { Stop-WithMessage 'فشلت اختبارات Django على قاعدة الاختبار. لم أبدأ الخادم. (أعد التشغيل واضغط Enter لتخطي الاختبارات.)' }
            $testsRan = $true
        }
    }
}

# اختار المستخدم 1 أو 2 ولم تُنفَّذ الاختبارات فعلاً (مثلاً لا حساب اختبار): لا نعتبرها نجحت ولا نخفي ذلك.
if ($testMode -ne '3' -and -not $testsRan) {
    Stop-WithMessage 'طلبت تشغيل الاختبارات (Q/R) لكنها لم تُنفَّذ (لا يوجد حساب اختبار صالح). أعد التشغيل واضغط Enter لتخطيها، أو وفّر حساب اختبار بصلاحية CREATEDB.'
}

if ($SetupOnly) {
    Write-Host '[DONE] اكتمل الإعداد والفحوص المتاحة. لم يتم تشغيل خادم أو نفق.' -ForegroundColor Green
    exit 0
}

# Check every loopback listener before starting anything. Combined mode uses
# a local development listener on 8000 and a separate production Waitress
# origin on 8001 for cloudflared; both bind to loopback only.
$portsToCheck = if ($EnableQuickTunnel) { @(8000, 8001) } else { @(8000) }
foreach ($portToCheck in $portsToCheck) {
    $existingListener = Get-NetTCPConnection -LocalPort $portToCheck -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($existingListener) {
        Stop-WithMessage "المنفذ $portToCheck مستخدم بالفعل (PID $($existingListener.OwningProcess)). لن أشغّل نسخة ثانية؛ أوقف الخدمة السابقة أو غيّر المنفذ."
    }
}

if (-not $EnableQuickTunnel) {
    Write-Host '[6/8] تشغيل الخدمة المحلية فقط...' -ForegroundColor Cyan
    $runtimeDir = Join-Path $ProjectRoot '.runtime'
    New-Item -ItemType Directory -Force -Path $runtimeDir | Out-Null
    $localOut = Join-Path $runtimeDir 'waitress-local.stdout.log'
    $localErr = Join-Path $runtimeDir 'waitress-local.stderr.log'
    $localStopFile = Join-Path $runtimeDir 'stop_waitress_8000.request'
    Remove-Item $localStopFile -Force -ErrorAction SilentlyContinue
    $oldLocalSettings = $env:DJANGO_SETTINGS_MODULE
    $oldLocalHosts = $env:DJANGO_ALLOWED_HOSTS
    $oldLocalCsrf = $env:DJANGO_CSRF_TRUSTED_ORIGINS
    $oldLocalRedirect = $env:DJANGO_SECURE_SSL_REDIRECT
    $oldLocalPort = $env:WAITRESS_PORT
    $oldLocalStop = $env:WAITRESS_STOP_FILE
    $oldLocalProbe = $env:PROBE_PORT
    $localServerProcess = $null
    try {
        $env:DJANGO_SETTINGS_MODULE = 'config.settings.local_waitress'
        $env:DJANGO_ALLOWED_HOSTS = 'localhost,127.0.0.1'
        $env:DJANGO_CSRF_TRUSTED_ORIGINS = ''
        $env:DJANGO_SECURE_SSL_REDIRECT = 'False'
        & $venvPython manage.py collectstatic --noinput
        if ($LASTEXITCODE -ne 0) { Stop-WithMessage 'فشل collectstatic للمستمع المحلي؛ لم أبدأ Waitress.' }
        $env:WAITRESS_PORT = '8000'
        $env:WAITRESS_STOP_FILE = $localStopFile
        $env:PROBE_PORT = '8000'
        $localServerProcess = Start-Process -FilePath $venvPython -ArgumentList @('scripts\run_waitress.py') -WorkingDirectory $ProjectRoot -PassThru -WindowStyle Hidden -RedirectStandardOutput $localOut -RedirectStandardError $localErr
        $localReady = $false
        $lastLocalProbe = ''
        for ($attempt = 0; $attempt -lt 80; $attempt++) {
            $localServerProcess.Refresh()
            if ($localServerProcess.HasExited) { break }
            $probe = & $venvPython (Join-Path $ProjectRoot 'scripts\probe_waitress.py') 2>&1
            $probeExit = $LASTEXITCODE
            $lastLocalProbe = (($probe | Out-String).Trim())
            if ($probeExit -eq 0) { $localReady = $true; break }
            Start-Sleep -Milliseconds 750
        }
        if (-not $localReady) {
            $details = ''
            if (Test-Path $localOut) { $details += Get-Content $localOut -Raw }
            if (Test-Path $localErr) { $details += Get-Content $localErr -Raw }
            Stop-WithMessage "الخادم المحلي لم يستجب؛ لن أعرض الرابط. $lastLocalProbe $details"
        }
        Write-Host 'الرابط المحلي الجاهز: http://127.0.0.1:8000/' -ForegroundColor Green
        Write-Host 'الخادم مربوط على loopback فقط. اضغط Ctrl+C لإيقافه.' -ForegroundColor Yellow
        Write-Host 'ملاحظة: هذا وضع محلي HTTP، ولا يصلح للاستضافة العامة أو بيانات المرضى الحقيقية.' -ForegroundColor Red
        while (-not $localServerProcess.HasExited) { Start-Sleep -Seconds 2; $localServerProcess.Refresh() }
        if ($localServerProcess.ExitCode -ne 0) { Stop-WithMessage 'توقف Waitress المحلي بخطأ؛ راجع .runtime\waitress-local.stderr.log.' }
    } finally {
        if ($localServerProcess -and -not $localServerProcess.HasExited) {
            New-Item -ItemType File -Force -Path $localStopFile | Out-Null
            $localServerProcess.WaitForExit(10000) | Out-Null
            if (-not $localServerProcess.HasExited) { Stop-Process -Id $localServerProcess.Id -Force -ErrorAction SilentlyContinue }
        }
        if ($null -eq $oldLocalSettings) { Remove-Item Env:DJANGO_SETTINGS_MODULE -ErrorAction SilentlyContinue } else { $env:DJANGO_SETTINGS_MODULE = $oldLocalSettings }
        if ($null -eq $oldLocalHosts) { Remove-Item Env:DJANGO_ALLOWED_HOSTS -ErrorAction SilentlyContinue } else { $env:DJANGO_ALLOWED_HOSTS = $oldLocalHosts }
        if ($null -eq $oldLocalCsrf) { Remove-Item Env:DJANGO_CSRF_TRUSTED_ORIGINS -ErrorAction SilentlyContinue } else { $env:DJANGO_CSRF_TRUSTED_ORIGINS = $oldLocalCsrf }
        if ($null -eq $oldLocalRedirect) { Remove-Item Env:DJANGO_SECURE_SSL_REDIRECT -ErrorAction SilentlyContinue } else { $env:DJANGO_SECURE_SSL_REDIRECT = $oldLocalRedirect }
        if ($null -eq $oldLocalPort) { Remove-Item Env:WAITRESS_PORT -ErrorAction SilentlyContinue } else { $env:WAITRESS_PORT = $oldLocalPort }
        if ($null -eq $oldLocalStop) { Remove-Item Env:WAITRESS_STOP_FILE -ErrorAction SilentlyContinue } else { $env:WAITRESS_STOP_FILE = $oldLocalStop }
        if ($null -eq $oldLocalProbe) { Remove-Item Env:PROBE_PORT -ErrorAction SilentlyContinue } else { $env:PROBE_PORT = $oldLocalProbe }
    }
    exit 0
}

# 5) Public demo tunnel is opt-in, protected by Cloudflare email OTP, and never treated as production hosting.
# The generated URL is provisional until Waitress responds locally and cloudflared
# confirms at least one registered edge connection (prevents premature Error 1033).
Write-Host '[6/8] إعداد نفق تجريبي محمي بالبريد...' -ForegroundColor Cyan
$allowedText = Read-Host 'أدخل بريد/عناوين البريد المسموح بها للوصول (افصل بينها بفواصل؛ لا تستخدم نطاقاً عاماً). أو اكتب NOGATE لتعطيل التحقق بالبريد (رابط مفتوح لأي شخص)'
$noEmailGate = ($allowedText.Trim() -ceq 'NOGATE')
if ($noEmailGate) {
    Write-Host 'تحذير: لن يُطلب تحقق بالبريد. أي شخص يملك الرابط يستطيع الوصول إلى شاشة دخول النظام.' -ForegroundColor Red
    $openConfirm = Read-Host 'للتأكيد اكتب حرفياً: OPEN DEMO'
    if ($openConfirm -cne 'OPEN DEMO') { Stop-WithMessage 'تم إلغاء النفق المفتوح.' }
    $allowedEmails = @()
} else {
    $allowedEmails = @($allowedText -split '[,;]' | ForEach-Object { $_.Trim().ToLowerInvariant() } | Where-Object { $_ })
    if ($allowedEmails.Count -eq 0) { Stop-WithMessage 'يلزم إدخال بريد واحد على الأقل لتفعيل الحماية بالبريد، أو اكتب NOGATE.' }
    foreach ($email in $allowedEmails) {
        if ($email -notmatch '^[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}$') { Stop-WithMessage "عنوان بريد غير صالح في قائمة السماح: $email" }
    }
}
$demoConfirm = Read-Host 'تأكيد أمان: اكتب DEMO فقط إذا كانت قاعدة البيانات تحتوي بيانات تجريبية/غير حقيقية ولا يوجد مرضى حقيقيون'
if ($demoConfirm -cne 'DEMO') { Stop-WithMessage 'تم إلغاء النفق. لا تسمح بتعريض بيانات طبية حقيقية عبر Quick Tunnel.' }

# Verify cloudflared against the independently published SHA-256 for the pinned
# official Cloudflare release. Never execute or retain an unverified download.
$cloudflaredPath = Join-Path $ProjectRoot 'cloudflared.exe'
$expectedCloudflaredHash = 'd5c1d82031da6253dcdcff64c944cd0fe063016edeb2e4fd088075fc9bd52d0a'
$downloadUri = 'https://github.com/cloudflare/cloudflared/releases/download/2026.11.0/cloudflared-windows-amd64.exe'
$runtimeDir = Join-Path $ProjectRoot '.runtime'
New-Item -ItemType Directory -Force -Path $runtimeDir | Out-Null

function Test-CloudflaredFile([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { return $false }
    $item = Get-Item -LiteralPath $Path
    if ($item.Length -lt 1000000) { return $false }
    $hash = (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
    return ($hash -eq $expectedCloudflaredHash)
}

$actualHash = ''
if (Test-CloudflaredFile $cloudflaredPath) {
    $actualHash = (Get-FileHash -LiteralPath $cloudflaredPath -Algorithm SHA256).Hash.ToLowerInvariant()
} else {
    if (Test-Path -LiteralPath $cloudflaredPath) {
        $badHash = (Get-FileHash -LiteralPath $cloudflaredPath -Algorithm SHA256).Hash.ToLowerInvariant()
        $quarantine = Join-Path $runtimeDir ('cloudflared.unverified.' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.exe')
        Move-Item -LiteralPath $cloudflaredPath -Destination $quarantine -Force
        Write-Host "[تحذير] الملف السابق غير موثوق (SHA-256: $badHash)، عُزل في: $quarantine" -ForegroundColor Yellow
    }

    Write-Host 'تنزيل cloudflared الرسمي والتحقق من كل محاولة قبل اعتماده...' -ForegroundColor Cyan
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $downloadErrors = [System.Collections.Generic.List[string]]::new()
    $verified = $false

    # Each attempt uses a fresh temporary file. A file is promoted to cloudflared.exe
    # only after its size and SHA-256 both match the pinned official artifact.
    for ($attempt = 1; $attempt -le 3 -and -not $verified; $attempt++) {
        $candidate = Join-Path $runtimeDir ('cloudflared.download.' + [guid]::NewGuid().ToString('N') + '.tmp')
        try {
            Invoke-WebRequest -Uri $downloadUri -OutFile $candidate -UseBasicParsing -TimeoutSec 120
            if (-not (Test-Path -LiteralPath $candidate) -or (Get-Item -LiteralPath $candidate).Length -lt 1000000) {
                throw 'استجابة التنزيل فارغة أو أصغر من الحجم المتوقع.'
            }
            $candidateHash = (Get-FileHash -LiteralPath $candidate -Algorithm SHA256).Hash.ToLowerInvariant()
            if ($candidateHash -ne $expectedCloudflaredHash) {
                throw "SHA-256 غير مطابق. المتوقع $expectedCloudflaredHash، والمستلم $candidateHash، الحجم $((Get-Item -LiteralPath $candidate).Length) بايت. قد تكون الاستجابة صفحة حظر/Proxy أو ملفاً معدلاً."
            }
            Move-Item -LiteralPath $candidate -Destination $cloudflaredPath -Force
            $verified = $true
            $actualHash = $candidateHash
        } catch {
            $downloadErrors.Add("Invoke-WebRequest محاولة ${attempt}: $($_.Exception.Message)")
            Remove-Item -LiteralPath $candidate -Force -ErrorAction SilentlyContinue
            if ($attempt -lt 3) { Start-Sleep -Seconds (2 * $attempt) }
        }
    }

    # Independent transfer client fallback, still using the same official URL and
    # exact pinned checksum. No checksum bypass and no system DNS/hosts changes.
    if (-not $verified) {
        $curl = Get-Command 'curl.exe' -ErrorAction SilentlyContinue
        if ($curl) {
            $candidate = Join-Path $runtimeDir ('cloudflared.curl.' + [guid]::NewGuid().ToString('N') + '.tmp')
            try {
                & $curl.Source '--location' '--fail' '--show-error' '--silent' '--retry' '2' '--retry-all-errors' '--connect-timeout' '20' '--max-time' '240' '--output' $candidate $downloadUri
                if ($LASTEXITCODE -ne 0) { throw "curl فشل برمز خروج $LASTEXITCODE." }
                if (-not (Test-Path -LiteralPath $candidate) -or (Get-Item -LiteralPath $candidate).Length -lt 1000000) {
                    throw 'استجابة curl فارغة أو أصغر من الحجم المتوقع.'
                }
                $candidateHash = (Get-FileHash -LiteralPath $candidate -Algorithm SHA256).Hash.ToLowerInvariant()
                if ($candidateHash -ne $expectedCloudflaredHash) {
                    throw "SHA-256 غير مطابق. المتوقع $expectedCloudflaredHash، والمستلم $candidateHash، الحجم $((Get-Item -LiteralPath $candidate).Length) بايت."
                }
                Move-Item -LiteralPath $candidate -Destination $cloudflaredPath -Force
                $verified = $true
                $actualHash = $candidateHash
            } catch {
                $downloadErrors.Add("curl fallback: $($_.Exception.Message)")
                Remove-Item -LiteralPath $candidate -Force -ErrorAction SilentlyContinue
            }
        } else {
            $downloadErrors.Add('curl.exe غير متوفر للمحاولة المستقلة.')
        }
    }

    if (-not $verified) {
        $details = $downloadErrors -join ' | '
        Stop-WithMessage "تعذر الحصول على نسخة cloudflared مطابقة للبصمة الرسمية. لم يتم تشغيل أي ملف غير موثوق. تحقق من VPN/Proxy/برنامج الحماية أو جرّب شبكة أخرى، ثم أعد التشغيل. التفاصيل: $details"
    }
}
if (-not (Test-CloudflaredFile $cloudflaredPath)) {
    Stop-WithMessage 'فشل التحقق النهائي من cloudflared؛ تم منع تشغيله.'
}
$actualHash = (Get-FileHash -LiteralPath $cloudflaredPath -Algorithm SHA256).Hash.ToLowerInvariant()
Write-Host "[OK] cloudflared SHA-256 verified: $actualHash" -ForegroundColor Green

$runtimeDir = Join-Path $ProjectRoot '.runtime'
New-Item -ItemType Directory -Force -Path $runtimeDir | Out-Null
$pidFile = Join-Path $runtimeDir 'cloudflared.pid'
if (Test-Path $pidFile) {
    $oldPidText = (Get-Content $pidFile -Raw).Trim()
    $oldProcess = $null
    if ($oldPidText -match '^\d+$') { $oldProcess = Get-Process -Id ([int]$oldPidText) -ErrorAction SilentlyContinue }
    if ($oldProcess) { Stop-WithMessage "توجد عملية cloudflared مرتبطة بالمشروع (PID $oldPidText). أوقفها أولاً لتجنب إنشاء نفق مكرر." }
    Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
}
$tunnelOut = Join-Path $runtimeDir 'cloudflared.stdout.log'
$tunnelErr = Join-Path $runtimeDir 'cloudflared.stderr.log'
$serverOut = Join-Path $runtimeDir 'waitress-public.stdout.log'
$serverErr = Join-Path $runtimeDir 'waitress-public.stderr.log'
$localServerOut = Join-Path $runtimeDir 'waitress-local.stdout.log'
$localServerErr = Join-Path $runtimeDir 'waitress-local.stderr.log'
$localStopFile = Join-Path $runtimeDir 'stop_waitress_8000.request'
$publicStopFile = Join-Path $runtimeDir 'stop_waitress_8001.request'
Remove-Item $tunnelOut,$tunnelErr,$serverOut,$serverErr,$localServerOut,$localServerErr,$localStopFile,$publicStopFile -Force -ErrorAction SilentlyContinue
$tunnelArgs = @('tunnel','--url','http://127.0.0.1:8001','--no-autoupdate')
foreach ($email in $allowedEmails) { $tunnelArgs += @('--allowed-mail',$email) }
$tunnelProcess = $null
$serverProcess = $null
$localServerProcess = $null
$oldSettings = $env:DJANGO_SETTINGS_MODULE
$oldHosts = $env:DJANGO_ALLOWED_HOSTS
$oldCsrf = $env:DJANGO_CSRF_TRUSTED_ORIGINS
$oldRedirect = $env:DJANGO_SECURE_SSL_REDIRECT
$oldWaitressPort = $env:WAITRESS_PORT
$oldWaitressStopFile = $env:WAITRESS_STOP_FILE
$oldProbePort = $env:PROBE_PORT
try {
    $tunnelProcess = Start-Process -FilePath $cloudflaredPath -ArgumentList $tunnelArgs -WorkingDirectory $ProjectRoot -PassThru -WindowStyle Hidden -RedirectStandardOutput $tunnelOut -RedirectStandardError $tunnelErr
    Set-Content -LiteralPath $pidFile -Value $tunnelProcess.Id -Encoding ascii
    $publicUrl = $null
    for ($attempt = 0; $attempt -lt 60; $attempt++) {
        Start-Sleep -Seconds 1
        if ($tunnelProcess.HasExited) {
            $details = if (Test-Path $tunnelErr) { Get-Content $tunnelErr -Raw } else { '' }
            Stop-WithMessage "توقفت cloudflared قبل إنشاء الرابط. $details"
        }
        $logText = ''
        if (Test-Path $tunnelOut) { $logText += Get-Content $tunnelOut -Raw }
        if (Test-Path $tunnelErr) { $logText += Get-Content $tunnelErr -Raw }
        if ($logText -match 'https://[a-zA-Z0-9-]+\.trycloudflare\.com') { $publicUrl = $matches[0]; break }
    }
    if (-not $publicUrl) { Stop-WithMessage 'لم يظهر رابط trycloudflare خلال 60 ثانية. راجع .runtime\cloudflared.stderr.log.' }
    $publicHost = ([uri]$publicUrl).Host

    $env:DJANGO_SETTINGS_MODULE = 'config.settings.production'
    $env:DJANGO_ALLOWED_HOSTS = "localhost,127.0.0.1,$publicHost"
    $env:DJANGO_CSRF_TRUSTED_ORIGINS = "https://$publicHost"
    # False here on purpose: Django's forced HTTP->HTTPS redirect relies on
    # Cloudflare's X-Forwarded-Proto header reaching Waitress on every single
    # request. When that header is missing/stripped for even one request,
    # Django 301-redirects to the same https URL forever -> browser shows
    # ERR_TOO_MANY_REDIRECTS. trycloudflare.com is HTTPS-only at the edge
    # already, so this redirect adds no real security here and we disable it
    # to remove that failure mode. Secure cookies/CSRF/HSTS are unaffected.
    $env:DJANGO_SECURE_SSL_REDIRECT = 'False'
    Write-Host '[7/8] فحص إعدادات الإنتاج وتجميع static...' -ForegroundColor Cyan
    & $venvPython manage.py check --deploy
    if ($LASTEXITCODE -ne 0) { Stop-WithMessage 'فشل فحص إعدادات النشر؛ لم أبدأ Waitress.' }
    & $venvPython manage.py collectstatic --noinput
    if ($LASTEXITCODE -ne 0) { Stop-WithMessage 'فشل collectstatic؛ لم أبدأ الخوادم.' }

    # Local UI and public demo intentionally use separate loopback listeners.
    # Local Waitress uses production middleware/static assets with only the
    # loopback HTTP redirect/cookie requirements disabled.
    $publicAllowedHosts = $env:DJANGO_ALLOWED_HOSTS
    $publicCsrfOrigins = $env:DJANGO_CSRF_TRUSTED_ORIGINS
    $publicRedirectSetting = $env:DJANGO_SECURE_SSL_REDIRECT
    $env:DJANGO_SETTINGS_MODULE = 'config.settings.local_waitress'
    $env:DJANGO_ALLOWED_HOSTS = 'localhost,127.0.0.1'
    $env:DJANGO_CSRF_TRUSTED_ORIGINS = ''
    $env:DJANGO_SECURE_SSL_REDIRECT = 'False'
    $env:WAITRESS_PORT = '8000'
    $env:WAITRESS_STOP_FILE = $localStopFile
    $env:PROBE_PORT = '8000'
    $localServerProcess = Start-Process -FilePath $venvPython -ArgumentList @('scripts\run_waitress.py') -WorkingDirectory $ProjectRoot -PassThru -WindowStyle Hidden -RedirectStandardOutput $localServerOut -RedirectStandardError $localServerErr

    $localReady = $false
    $lastLocalProbeError = ''
    for ($attempt = 0; $attempt -lt 80; $attempt++) {
        $localServerProcess.Refresh()
        if ($localServerProcess.HasExited) {
            $stdoutDetails = if (Test-Path $localServerOut) { Get-Content $localServerOut -Raw } else { '' }
            $stderrDetails = if (Test-Path $localServerErr) { Get-Content $localServerErr -Raw } else { '' }
            Stop-WithMessage "توقف الخادم المحلي قبل الجاهزية. $stdoutDetails`n$stderrDetails"
        }
        $probeOutput = & $venvPython (Join-Path $ProjectRoot 'scripts\probe_waitress.py') 2>&1
        $probeExit = $LASTEXITCODE
        $lastLocalProbeError = (($probeOutput | Out-String).Trim())
        if ($probeExit -eq 0) { $localReady = $true; break }
        Start-Sleep -Milliseconds 750
    }
    if (-not $localReady) { Stop-WithMessage "الخادم المحلي لم يستجب على http://127.0.0.1:8000/؛ لم أعرض الرابط. $lastLocalProbeError" }

    # Restore production settings for the public listener. This is the only
    # listener cloudflared can reach, and it is bound by run_waitress.py to loopback.
    $env:DJANGO_SETTINGS_MODULE = 'config.settings.production'
    $env:DJANGO_ALLOWED_HOSTS = $publicAllowedHosts
    $env:DJANGO_CSRF_TRUSTED_ORIGINS = $publicCsrfOrigins
    $env:DJANGO_SECURE_SSL_REDIRECT = $publicRedirectSetting
    $env:WAITRESS_PORT = '8001'
    $env:WAITRESS_STOP_FILE = $publicStopFile
    $env:PROBE_PORT = '8001'
    $serverProcess = Start-Process -FilePath $venvPython -ArgumentList @('scripts\run_waitress.py') -WorkingDirectory $ProjectRoot -PassThru -WindowStyle Hidden -RedirectStandardOutput $serverOut -RedirectStandardError $serverErr

    $originReady = $false
    $lastProbeError = ''
    for ($attempt = 0; $attempt -lt 80; $attempt++) {
        $serverProcess.Refresh()
        if ($serverProcess.HasExited) {
            $stdoutDetails = if (Test-Path $serverOut) { Get-Content $serverOut -Raw } else { '' }
            $stderrDetails = if (Test-Path $serverErr) { Get-Content $serverErr -Raw } else { '' }
            Stop-WithMessage "توقف Waitress العام أثناء بدء التشغيل. $stdoutDetails`n$stderrDetails"
        }
        $probeOutput = & $venvPython (Join-Path $ProjectRoot 'scripts\probe_waitress.py') 2>&1
        $probeExit = $LASTEXITCODE
        $lastProbeError = (($probeOutput | Out-String).Trim())
        if ($probeExit -eq 0) { $originReady = $true; break }
        Start-Sleep -Milliseconds 750
    }
    if (-not $originReady) {
        $stdoutDetails = if (Test-Path $serverOut) { Get-Content $serverOut -Raw } else { '' }
        $stderrDetails = if (Test-Path $serverErr) { Get-Content $serverErr -Raw } else { '' }
        Stop-WithMessage "Waitress العام لم يصبح جاهزاً على 127.0.0.1:8001 خلال 60 ثانية. آخر فحص: $lastProbeError. $stdoutDetails`n$stderrDetails"
    }

    # A trycloudflare URL can be printed before an edge connection is registered.
    # Error 1033 is shown when Cloudflare cannot resolve an active tunnel. Wait
    # for an explicit registered-connection log before declaring the URL ready.
    $tunnelReady = $false
    for ($attempt = 0; $attempt -lt 40; $attempt++) {
        if ($tunnelProcess.HasExited) {
            $details = if (Test-Path $tunnelErr) { Get-Content $tunnelErr -Raw } else { '' }
            Stop-WithMessage "توقفت cloudflared قبل تسجيل اتصال النفق. $details"
        }
        $connectionLog = ''
        if (Test-Path $tunnelOut) { $connectionLog += Get-Content $tunnelOut -Raw }
        if (Test-Path $tunnelErr) { $connectionLog += Get-Content $tunnelErr -Raw }
        if ($connectionLog -match 'Registered tunnel connection') {
            $tunnelReady = $true
            break
        }
        Start-Sleep -Milliseconds 750
    }
    if (-not $tunnelReady) {
        $details = if (Test-Path $tunnelErr) { Get-Content $tunnelErr -Raw } else { '' }
        Stop-WithMessage "لم يسجل Cloudflare أي اتصال نشط خلال 30 ثانية؛ لن أعرض رابطاً قد يعطي Error 1033. راجع .runtime\cloudflared.stderr.log. $details"
    }

    # Verify the actual public HTTPS edge path (TLS certificate validation stays
    # enabled). A Cloudflare email challenge may return 3xx/4xx; 5xx/1033 is failure.
    $publicReady = $false
    $lastPublicProbe = ''
    for ($attempt = 0; $attempt -lt 8; $attempt++) {
        $publicProbeOutput = & $venvPython (Join-Path $ProjectRoot 'scripts\probe_public_tunnel.py') $publicUrl 2>&1
        $publicProbeExit = $LASTEXITCODE
        $lastPublicProbe = (($publicProbeOutput | Out-String).Trim())
        if ($publicProbeExit -eq 0) { $publicReady = $true; break }
        Start-Sleep -Seconds 2
    }
    if (-not $publicReady) { Stop-WithMessage "الرابط العام لم يجتز فحص HTTPS الخارجي؛ لن أعرضه على أنه جاهز. $lastPublicProbe" }

    Write-Host ''
    Write-Host '============================================================' -ForegroundColor Green
    Write-Host 'تم التحقق من استجابة الرابطين:' -ForegroundColor Green
    Write-Host 'الرابط المحلي (هذا الكمبيوتر فقط): http://127.0.0.1:8000/' -ForegroundColor Yellow
    Write-Host $(if ($noEmailGate) { 'الرابط العام HTTPS (مفتوح بدون تحقق بالبريد):' } else { 'الرابط العام HTTPS (محمي بالبريد):' }) -ForegroundColor Green
    Write-Host $publicUrl -ForegroundColor Yellow
    Write-Host 'الخادمان مربوطان على 127.0.0.1 فقط: المحلي 8000، وأصل Cloudflare الإنتاجي 8001.' -ForegroundColor Green
    Write-Host 'الوصول عبر النفق يتطلب تحقق Cloudflare بالبريد، ثم تسجيل دخول Django والصلاحيات.' -ForegroundColor Green
    Write-Host 'هذا Quick Tunnel تجريبي مؤقت وليس استضافة إنتاج طبية أو رابطاً دائماً.' -ForegroundColor Red
    Write-Host 'اضغط Ctrl+C لإيقاف النفق والخادم.' -ForegroundColor Cyan
    Write-Host '============================================================' -ForegroundColor Green
    while (-not $serverProcess.HasExited -and -not $localServerProcess.HasExited -and -not $tunnelProcess.HasExited) { Start-Sleep -Seconds 2 }
    if ($serverProcess.HasExited) { Write-Host 'توقف Waitress العام. راجع .runtime\waitress-public.stderr.log' -ForegroundColor Red }
    if ($localServerProcess.HasExited) { Write-Host 'توقف الخادم المحلي. راجع .runtime\waitress-local.stderr.log' -ForegroundColor Red }
    if ($tunnelProcess.HasExited) { Write-Host 'انقطع Cloudflare Tunnel. راجع .runtime\cloudflared.stderr.log' -ForegroundColor Red }
} finally {
    if ($serverProcess -and -not $serverProcess.HasExited) {
        New-Item -ItemType File -Force -Path $publicStopFile | Out-Null
        $serverProcess.WaitForExit(10000) | Out-Null
        if (-not $serverProcess.HasExited) { Stop-Process -Id $serverProcess.Id -Force -ErrorAction SilentlyContinue }
    }
    if ($localServerProcess -and -not $localServerProcess.HasExited) {
        New-Item -ItemType File -Force -Path $localStopFile | Out-Null
        $localServerProcess.WaitForExit(10000) | Out-Null
        if (-not $localServerProcess.HasExited) { Stop-Process -Id $localServerProcess.Id -Force -ErrorAction SilentlyContinue }
    }
    if ($tunnelProcess -and -not $tunnelProcess.HasExited) {
        Stop-Process -Id $tunnelProcess.Id -ErrorAction SilentlyContinue
        Start-Sleep -Milliseconds 500
        if (-not $tunnelProcess.HasExited) { Stop-Process -Id $tunnelProcess.Id -Force -ErrorAction SilentlyContinue }
    }
    Remove-Item -LiteralPath $pidFile -Force -ErrorAction SilentlyContinue
    if ($null -eq $oldSettings) { Remove-Item Env:DJANGO_SETTINGS_MODULE -ErrorAction SilentlyContinue } else { $env:DJANGO_SETTINGS_MODULE = $oldSettings }
    if ($null -eq $oldHosts) { Remove-Item Env:DJANGO_ALLOWED_HOSTS -ErrorAction SilentlyContinue } else { $env:DJANGO_ALLOWED_HOSTS = $oldHosts }
    if ($null -eq $oldCsrf) { Remove-Item Env:DJANGO_CSRF_TRUSTED_ORIGINS -ErrorAction SilentlyContinue } else { $env:DJANGO_CSRF_TRUSTED_ORIGINS = $oldCsrf }
    if ($null -eq $oldRedirect) { Remove-Item Env:DJANGO_SECURE_SSL_REDIRECT -ErrorAction SilentlyContinue } else { $env:DJANGO_SECURE_SSL_REDIRECT = $oldRedirect }
    if ($null -eq $oldWaitressPort) { Remove-Item Env:WAITRESS_PORT -ErrorAction SilentlyContinue } else { $env:WAITRESS_PORT = $oldWaitressPort }
    if ($null -eq $oldWaitressStopFile) { Remove-Item Env:WAITRESS_STOP_FILE -ErrorAction SilentlyContinue } else { $env:WAITRESS_STOP_FILE = $oldWaitressStopFile }
    if ($null -eq $oldProbePort) { Remove-Item Env:PROBE_PORT -ErrorAction SilentlyContinue } else { $env:PROBE_PORT = $oldProbePort }
}
