# Windows PowerShell 5.1 / PowerShell 7. Copies only the release manifest to a clean Git checkout.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][ValidatePattern('^https://[a-zA-Z0-9.-]+/(?:[a-zA-Z0-9_.-]+/)+[a-zA-Z0-9_.-]+$')][string]$Repository,
    [ValidatePattern('^git@[a-zA-Z0-9.-]+:(?:[a-zA-Z0-9_.-]+/)+[a-zA-Z0-9_.-]+$')][string]$SshRemote,
    [switch]$Push
)
$ErrorActionPreference = 'Stop'
$items = @(
    '.gitattributes','.gitignore','.python-version','LICENSE','README.md','TOOLFORGE.md',
    'Procfile','project.toml','service.template','requirements.txt',
    'collect.py','gwanbo.py','transcribe.py','publish.py','tf.py','dashboard.py',
    'dashboard.css','storage.py','oauth_login.py','limits.py','Send-Source.ps1','Toolforge.ps1',
    'jobs.py','harvest.py','portal.py','posting.py','wiki_api.py','OAUTH.md'
)
if ($Repository -match '[\r\n]' -or $SshRemote -match '[\r\n]') { throw 'Invalid remote' }
foreach ($name in $items) {
    $file = Get-Item -LiteralPath (Join-Path $PSScriptRoot $name) -Force
    if ($file.PSIsContainer -or ($file.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw "Invalid release file $name" }
}
Write-Host "Target main branch at $Repository"
Write-Host ($items -join ', ')
if (-not $Push) { Write-Host 'Preview only. Review LICENSE and files, then add -Push to publish.'; return }
$null = Get-Command git -ErrorAction Stop
$dest = Join-Path ([IO.Path]::GetTempPath()) ("KoGwanbo-src-" + [Guid]::NewGuid().ToString('N'))
$remote = $Repository
if ($SshRemote) {
    if (($SshRemote -replace '^git@','https://' -replace ':(?=[^/])','/' -replace '\.git$','') -cne ($Repository -replace '\.git$','')) {
        throw 'The SSH and HTTPS repository paths must match.'
    }
    $remote = $SshRemote
}
function Invoke-KoGit([string[]]$Arguments) {
    & git @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Git command failed ($LASTEXITCODE). No forced push is used." }
}
Invoke-KoGit -Arguments @('clone','--no-tags','--',$remote,$dest)
Write-Host "Local checkout: $dest"
& git -C $dest rev-parse --verify --quiet refs/remotes/origin/main | Out-Null
if ($LASTEXITCODE -eq 0) {
    Invoke-KoGit -Arguments @('-C',$dest,'switch','main')
} else {
    & git -C $dest rev-parse --verify --quiet HEAD | Out-Null
    if ($LASTEXITCODE -eq 0) { throw 'Use an empty repository or a repository with a main branch.' }
}
$tracked = @(Invoke-KoGit -Arguments @('-C',$dest,'ls-files'))
if ($tracked.Count -gt 0 -and -not ($tracked -contains 'tf.py' -and $tracked -contains 'gwanbo.py')) {
    throw 'Repository contains other files. Use a dedicated empty repository or merge the source manually.'
}
foreach ($name in $items) {
    $target = Join-Path $dest $name
    if (Test-Path -LiteralPath $target) {
        $oldFile = Get-Item -LiteralPath $target -Force
        if ($oldFile.PSIsContainer -or ($oldFile.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw "Invalid target $name" }
    }
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $name) -Destination $target -Force
}
Invoke-KoGit -Arguments (@('-C',$dest,'add','--') + $items)
& git -C $dest diff --cached --quiet
if ($LASTEXITCODE -eq 0) { Write-Host 'No changes.'; return }
if ($LASTEXITCODE -ne 1) { throw 'Cannot inspect the staging area.' }
Invoke-KoGit -Arguments @('-C',$dest,'commit','-m','Deploy KoGwanbo 0.3.0 for Toolforge')
Invoke-KoGit -Arguments @('-C',$dest,'push','origin','HEAD:refs/heads/main')
Write-Host 'Published main. Next: Toolforge.ps1 -Action Build'
