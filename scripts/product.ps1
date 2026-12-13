param(
    [ValidateSet('setup','setup-ai','migrate','create-admin','backend','frontend','build','start','test','e2e','backup','restore')]
    [string]$Action = 'start',
    [switch]$Simulation,
    [string]$Username,
    [string]$Config,
    [string]$Archive,
    [string]$Destination
)
$ErrorActionPreference = 'Stop'
$productRoot = Split-Path -Parent $PSScriptRoot
$pythonExe = Join-Path $productRoot '.venv-product\Scripts\python.exe'
$frontendDir = Join-Path $productRoot 'product\frontend'
$nodeDir = Join-Path $productRoot 'runtime\product\tools\node-v26.14.0-win-x64'
$oldPath = $env:PATH
$oldSimulation = $env:ROBONOSE_PRODUCT_SIMULATION
$oldConfig = $env:ROBONOSE_PRODUCT_CONFIG
Push-Location $productRoot
try {
    if ($Simulation) { $env:ROBONOSE_PRODUCT_SIMULATION = '1' }
    if ($Config) { $env:ROBONOSE_PRODUCT_CONFIG = (Resolve-Path -LiteralPath $Config).Path }
    if ($Action -eq 'setup') {
        if (!(Test-Path -LiteralPath $pythonExe)) {
            & py -3.11 -m venv (Join-Path $productRoot '.venv-product')
            if ($LASTEXITCODE -ne 0) { throw 'Cannot create product Python 3.11 environment' }
        }
        & $pythonExe -c "import sys,struct; assert sys.version_info[:2]==(3,11) and struct.calcsize('P')==8, 'Python 3.11 x64 required'"
        if ($LASTEXITCODE -ne 0) { throw 'Unsupported Python environment' }
        & $pythonExe -m pip --isolated install --index-url https://pypi.org/simple -r product/backend/requirements-lock.txt
        if ($LASTEXITCODE -ne 0) { throw 'Backend dependency installation failed' }
        & $pythonExe scripts/product_tools.py
        if ($LASTEXITCODE -ne 0) { throw 'Portable Node installation failed' }
    }
    if (!(Test-Path -LiteralPath $pythonExe)) { throw 'Run -Action setup first' }
    if ($Action -eq 'setup-ai') {
        & $pythonExe -m pip --isolated install --index-url https://pypi.org/simple -r product/backend/requirements-ai.txt
        if ($LASTEXITCODE -ne 0) { throw 'AI dependency installation failed' }
        & $pythonExe -m pip check
        if ($LASTEXITCODE -ne 0) { throw 'AI dependency check failed' }
    }
    $env:PATH = $nodeDir + ';' + $env:PATH
    $npmExe = Join-Path $nodeDir 'npm.cmd'
    function Invoke-ProductNpm([string[]]$NpmArgs) {
        if (!(Test-Path -LiteralPath $npmExe)) { throw 'Run -Action setup to install portable Node' }
        Push-Location $frontendDir
        try { & $npmExe @NpmArgs; if ($LASTEXITCODE -ne 0) { throw ('npm failed: ' + ($NpmArgs -join ' ')) } }
        finally { Pop-Location }
    }
    if ($Action -eq 'setup') {
        Invoke-ProductNpm -NpmArgs @('ci','--offline=false','--registry=https://registry.npmjs.org')
        & $pythonExe -m pip check
        if ($LASTEXITCODE -ne 0) { throw 'Dependency check failed' }
    }
    if ($Action -in @('setup','migrate','start')) {
        & $pythonExe -m product.backend.cli migrate
        if ($LASTEXITCODE -ne 0) { throw 'Database migration failed; data was not reset' }
    }
    if ($Action -eq 'create-admin') {
        if (!$Username) { $Username = Read-Host 'Admin username' }
        & $pythonExe -m product.backend.cli create-admin --username $Username
        if ($LASTEXITCODE -ne 0) { throw 'Admin creation failed' }
    }
    if ($Action -in @('setup','build','start')) { Invoke-ProductNpm -NpmArgs @('run','build') }
    if ($Action -eq 'frontend') { Invoke-ProductNpm -NpmArgs @('run','dev') }
    if ($Action -eq 'test') {
        & $pythonExe -m pytest tests/product --confcutdir=tests/product -q
        if ($LASTEXITCODE -ne 0) { throw 'Backend tests failed' }
        Invoke-ProductNpm -NpmArgs @('test')
    }
    if ($Action -eq 'e2e') {
        & $pythonExe scripts/product_e2e.py
        if ($LASTEXITCODE -ne 0) { throw 'Browser tests failed' }
    }
    if ($Action -eq 'backup') {
        & $pythonExe -m product.backend.cli backup
        if ($LASTEXITCODE -ne 0) { throw 'Backup failed; stop the product server first' }
    }
    if ($Action -eq 'restore') {
        if (!$Archive -or !$Destination) { throw 'Restore requires -Archive and a new -Destination' }
        & $pythonExe -m product.backend.cli restore --archive $Archive --destination $Destination
        if ($LASTEXITCODE -ne 0) { throw 'Restore failed; original DB was not replaced' }
    }
    if ($Action -in @('backend','start')) {
        Write-Host 'RoboNose Product: one device owner. Mode follows config; default simulation. Ctrl+C closes the session safely.'
        & $pythonExe -m product.backend.cli serve
        if ($LASTEXITCODE -ne 0) { throw 'Product server stopped with an error' }
    }
} finally {
    $env:PATH = $oldPath
    $env:ROBONOSE_PRODUCT_SIMULATION = $oldSimulation
    $env:ROBONOSE_PRODUCT_CONFIG = $oldConfig
    Pop-Location
}
