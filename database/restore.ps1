[CmdletBinding()]
param(
    [string]$DbHost = '127.0.0.1',
    [ValidateRange(1, 65535)][int]$Port = 55432,
    [string]$Database = 'interlearn',
    [string]$DbUser = 'interlearn',
    [string]$PgBin
)

$ErrorActionPreference = 'Stop'

function Find-PgTool([string]$Name) {
    if ($PgBin) {
        return (Get-Item -LiteralPath (Join-Path $PgBin "$Name.exe")).FullName
    }
    return (Get-Command "$Name.exe" -CommandType Application | Select-Object -First 1).Source
}

function Assert-PackageFile([string]$File, [string]$ExpectedHash, [long]$ExpectedSize) {
    $item = Get-Item -LiteralPath $File
    if ($item.PSIsContainer -or $item.Length -ne $ExpectedSize -or
        (Get-FileHash -LiteralPath $File -Algorithm SHA256).Hash -ne $ExpectedHash) {
        throw "Package integrity check failed for $File."
    }
}

$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$manifest = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'manifest.json') -Raw | ConvertFrom-Json
$dump = Join-Path $PSScriptRoot 'interlearn-demo.dump'
Assert-PackageFile $dump $manifest.dump.sha256 $manifest.dump.bytes
foreach ($file in $manifest.hosted_files) {
    if ($file.storage_key -cnotmatch '^[0-9a-f]{32}\.pdf$') {
        throw "Invalid hosted file key: $($file.storage_key)"
    }
    Assert-PackageFile (Join-Path (Join-Path $root 'storage') $file.storage_key) $file.sha256 $file.bytes
}

$psql = Find-PgTool 'psql'
$restore = Find-PgTool 'pg_restore'
$target = @('-h', $DbHost, '-p', "$Port", '-U', $DbUser, '-d', $Database)
$sql = @'
SELECT current_setting('server_version_num') || '|' || count(*)
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')
  AND n.nspname NOT LIKE 'pg_%'
  AND c.relkind IN ('r','p','v','m','S','f');
'@
$identity = & $psql @target -X -A -t -v ON_ERROR_STOP=1 -c $sql
if ($LASTEXITCODE -ne 0 -or $identity -notmatch '^(17[0-9]{4})\|0$') {
    throw "Use a reachable, empty PostgreSQL 17 target database. Check its address, role and ownership."
}

& $restore @target --exit-on-error --single-transaction --no-owner --no-privileges --no-tablespaces $dump
if ($LASTEXITCODE -ne 0) { throw "Restore failed. PostgreSQL rolled back the restore transaction." }

$revision = & $psql @target -X -A -t -v ON_ERROR_STOP=1 -c 'SELECT version_num FROM public.alembic_version'
if ($LASTEXITCODE -ne 0 -or $revision -ne $manifest.alembic_head) {
    throw 'The restored schema revision could not be confirmed.'
}
Write-Output "Restored $Database at $DbHost on port $Port ($revision)."
Write-Output "Set INTERLEARN_FILE_STORAGE to $(Join-Path $root 'storage') before starting FastAPI."
