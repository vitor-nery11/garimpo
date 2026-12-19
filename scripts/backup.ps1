<#
.SYNOPSIS
    Gera um backup compactado (.zip) do banco PostgreSQL (garimpo) e do backend/.env.
#>
param(
    [string]$OutputDir = (Join-Path $PSScriptRoot "..\backups"),
    [int]$KeepLast = 14
)

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$OutputDir = [System.IO.Path]::GetFullPath($OutputDir)
if (-not (Test-Path $OutputDir)) {
    New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null
}

$Timestamp = Get-Date -Format "yyyy-MM-dd_HHmmss"
$TempDir = Join-Path $OutputDir "tmp_$Timestamp"
New-Item -ItemType Directory -Path $TempDir -Force | Out-Null

try {
    $DumpPath = Join-Path $TempDir "garimpo.dump"

    # Verifica se o container PostgreSQL está em execução
    $Running = docker ps --filter "name=^garimpo_postgres$" --format "{{.Names}}"
    if ($Running -ne "garimpo_postgres") {
        throw "Container 'garimpo_postgres' não está rodando. Inicie com 'docker compose up -d'."
    }

    # Gera dump customizado do PostgreSQL via stdout para evitar arquivos temporários no container
    Write-Host "Gerando dump do PostgreSQL (garimpo)..."
    cmd /c "docker exec garimpo_postgres pg_dump -U garimpo -d garimpo -F c > `"$DumpPath`""
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $DumpPath) -or (Get-Item $DumpPath).Length -eq 0) {
        throw "Falha ao gerar dump do PostgreSQL."
    }

    # Inclui backend/.env se existir
    $EnvPath = Join-Path $RepoRoot "backend\.env"
    if (Test-Path $EnvPath) {
        Copy-Item -Path $EnvPath -Destination (Join-Path $TempDir "backend.env") -Force
    }

    $ZipPath = Join-Path $OutputDir "garimpo_backup_$Timestamp.zip"
    Compress-Archive -Path (Join-Path $TempDir "*") -DestinationPath $ZipPath -Force

    # Rotação: mantém apenas os $KeepLast backups mais recentes
    $OldBackups = Get-ChildItem -Path $OutputDir -Filter "garimpo_backup_*.zip" |
        Sort-Object LastWriteTime -Descending |
        Select-Object -Skip $KeepLast
    foreach ($Old in $OldBackups) {
        Remove-Item -Path $Old.FullName -Force
    }

    $SizeKB = [math]::Round((Get-Item $ZipPath).Length / 1KB, 1)
    Write-Host "Backup criado com sucesso: $ZipPath ($SizeKB KB)"
    Write-Output $ZipPath
}
finally {
    if (Test-Path $TempDir) {
        Remove-Item -Path $TempDir -Recurse -Force
    }
}
