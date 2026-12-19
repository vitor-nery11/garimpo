<#
.SYNOPSIS
    Restaura um backup (.zip) do banco PostgreSQL (garimpo) e opcionalmente do backend/.env.
#>
param(
    [string]$BackupZip,
    [switch]$RestoreEnv
)

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$BackupsDir = Join-Path $RepoRoot "backups"

if (-not $BackupZip) {
    $Latest = Get-ChildItem -Path $BackupsDir -Filter "garimpo_backup_*.zip" -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending |
        Select-Object -First 1
    if (-not $Latest) {
        throw "Nenhum arquivo garimpo_backup_*.zip encontrado em $BackupsDir. Informe -BackupZip <caminho>."
    }
    $BackupZip = $Latest.FullName
}

if (-not (Test-Path $BackupZip)) {
    throw "Arquivo de backup não encontrado: $BackupZip"
}

$TempDir = Join-Path ([System.IO.Path]::GetTempPath()) ("garimpo_restore_" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $TempDir -Force | Out-Null

try {
    Expand-Archive -Path $BackupZip -DestinationPath $TempDir -Force
    $DumpPath = Join-Path $TempDir "garimpo.dump"
    if (-not (Test-Path $DumpPath)) {
        throw "O arquivo garimpo.dump não foi encontrado dentro de $BackupZip."
    }

    if ($RestoreEnv) {
        $EnvBackup = Join-Path $TempDir "backend.env"
        if (Test-Path $EnvBackup) {
            Copy-Item -Path $EnvBackup -Destination (Join-Path $RepoRoot "backend\.env") -Force
            Write-Host "backend/.env restaurado."
        }
    }

    Write-Host "Pausando api e worker para restauração segura..."
    docker compose -f (Join-Path $RepoRoot "docker-compose.yml") stop api worker

    Write-Host "Restaurando banco PostgreSQL (garimpo)..."
    cmd /c "docker exec -i garimpo_postgres pg_restore -U garimpo -d garimpo --clean --if-exists --no-owner --no-privileges < `"$DumpPath`""
    if ($LASTEXITCODE -ne 0) {
        throw "Falha ao restaurar o dump no PostgreSQL."
    }

    Write-Host "Reiniciando api e worker..."
    docker compose -f (Join-Path $RepoRoot "docker-compose.yml") start api worker

    Write-Host "Restauração concluída com sucesso a partir de: $BackupZip"
}
finally {
    if (Test-Path $TempDir) {
        Remove-Item -Path $TempDir -Recurse -Force
    }
}
