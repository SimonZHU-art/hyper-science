param([switch]$Setup, [switch]$Embeddings, [switch]$OCR, [switch]$Tables, [ValidateRange(1024,65535)][int]$Port = 8765)
$ErrorActionPreference = 'Stop'
$taskProjectRoot = $PSScriptRoot
Set-Location -LiteralPath $taskProjectRoot
$taskAddress = "http://127.0.0.1:$Port"
try {
    $taskHealth = Invoke-RestMethod -Uri "$taskAddress/api/health" -TimeoutSec 2
} catch { }
$taskAlreadyRunning = $taskHealth.version -eq '0.5.4-prototype' -and $taskHealth.mode -eq 'local-single-workspace'
if ($taskAlreadyRunning -and -not ($Setup -or $Embeddings -or $OCR -or $Tables)) {
    Write-Host "Hyper Science 已运行：$taskAddress"
    exit 0
}
if (-not $taskAlreadyRunning -and (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)) {
    throw "端口 $Port 已使用，请用 -Port 指定空闲端口。"
}
$taskPython = Join-Path $taskProjectRoot '.venv-prd\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $taskPython)) {
    if (Get-Command uv -ErrorAction SilentlyContinue) { uv venv .venv-prd --python 3.11 }
    else { python -m venv .venv-prd }
    if ($LASTEXITCODE -ne 0) { throw '创建Python环境失败' }
    $Setup = $true
}
if ($Setup) {
    if (Get-Command uv -ErrorAction SilentlyContinue) { uv pip install --python $taskPython -r app/requirements-lock.txt }
    else { & $taskPython -m pip install -r app/requirements-lock.txt }
    if ($LASTEXITCODE -ne 0) { throw '安装Python依赖失败' }
}
if ($Embeddings) {
    if (Get-Command uv -ErrorAction SilentlyContinue) { uv pip install --python $taskPython -r app/requirements-embeddings.txt }
    else { & $taskPython -m pip install -r app/requirements-embeddings.txt }
    if ($LASTEXITCODE -ne 0) { throw '安装语义检索运行时失败' }
    & $taskPython -m app.embeddings install
    if ($LASTEXITCODE -ne 0) { throw '安装语义检索模型失败' }
}
if ($OCR) {
    if (Get-Command uv -ErrorAction SilentlyContinue) { uv pip install --python $taskPython -c app/requirements-lock.txt -r app/requirements-ocr.txt }
    else { & $taskPython -m pip install -c app/requirements-lock.txt -r app/requirements-ocr.txt }
    if ($LASTEXITCODE -ne 0) { throw '安装本机扫描件OCR失败' }
}
if ($Tables) {
    if (Get-Command uv -ErrorAction SilentlyContinue) { uv pip install --python $taskPython -c app/requirements-lock.txt -r app/requirements-tables.txt }
    else { & $taskPython -m pip install -c app/requirements-lock.txt -r app/requirements-tables.txt }
    if ($LASTEXITCODE -ne 0) { throw '安装本机表格提取组件失败' }
}
if ($taskAlreadyRunning) {
    Write-Host "Hyper Science 已运行：$taskAddress"
    exit 0
}
if (-not (Test-Path -LiteralPath (Join-Path $taskProjectRoot 'web\dist\index.html'))) {
    if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw '缺少前端产物，请先安装兼容版本Node.js并在web运行npm ci、npm run build' }
    npm ci --prefix web --no-audit --no-fund
    if ($LASTEXITCODE -ne 0) { throw '安装前端依赖失败' }
    npm run build --prefix web
    if ($LASTEXITCODE -ne 0) { throw '构建前端失败' }
}
$env:PYTHONUTF8 = '1'
$env:HYPER_SCIENCE_PORT = "$Port"
Write-Host "Hyper Science：$taskAddress"
Write-Host '研究数据保存在本项目.hyper-science目录；关闭本终端中的服务不会删除课题。'
& $taskPython -m app.server
