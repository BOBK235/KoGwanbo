# SSH client for Toolforge. Each invocation executes one explicit deployment step.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][ValidatePattern('^[a-z][a-z0-9_-]{0,63}$')][string]$ShellUser,
    [ValidatePattern('^[a-z][a-z0-9-]{0,47}$')][string]$Tool = 'kogwanbo',
    [Parameter(Mandatory=$true)]
    [ValidateSet('Build','BuildStatus','Images','Setup','Doctor','Sample','Fetch','Schedule','StartWeb','RestartWeb','List','Snapshot','Quota','Status','Logs','Shell','StartWorker','RestartWorker')]
    [string]$Action,
    [ValidatePattern('^https://[a-zA-Z0-9.-]+/(?:[a-zA-Z0-9_.-]+/)+[a-zA-Z0-9_.-]+$')][string]$Repository,
    [ValidatePattern('^[0-9]{4}-[0-9]{2}-[0-9]{2}$')][string]$Date,
    [ValidatePattern('^[a-z0-9][a-z0-9.-]{0,51}$')][string]$Job,
    [string]$IdentityFile,
    [switch]$Preview
)
$ErrorActionPreference = 'Stop'
foreach ($argText in @($ShellUser,$Tool,$Repository,$Date,$Job)) {
    if ($argText -match '[\r\n]') { throw 'Invalid argument' }
}
$destination = "$ShellUser@login.toolforge.org"
$image = "tool-$Tool/tool-$($Tool):latest"
$jobCommand = ''
$task = ''
switch ($Action) {
    'Build' {
        if (-not $Repository) { throw 'Build requires -Repository with a public Git HTTPS URL.' }
        $task = "toolforge build start $Repository --ref main"
    }
    'BuildStatus' { $task = 'toolforge build show' }
    'Images' { $task = 'toolforge jobs images' }
    'Setup' { $jobCommand = 'kg setup' }
    'Doctor' { $jobCommand = 'kg doctor' }
    'Sample' { $jobCommand = 'kg fetch 2026-12-17 --limit 6 --ocr off' }
    'Fetch' {
        if (-not $Date) { throw 'Fetch requires -Date YYYY-MM-DD' }
        $null = [DateTime]::ParseExact($Date,'yyyy-MM-dd',[Globalization.CultureInfo]::InvariantCulture)
        $jobCommand = "kg fetch $Date"
    }
    'Schedule' { $task = "toolforge jobs run kg-daily --image $image --mount=all --command 'kg scheduled' --mem 2Gi --cpu 1 --retry 0 --timeout 14400 --schedule '@daily'" }
    'StartWeb' { $task = 'toolforge webservice buildservice start --mount=all' }
    'StartWorker' { $task = "toolforge jobs run kg-web-worker --image $image --mount=all --command 'kgworker' --mem 2Gi --cpu 1 --continuous" }
    'RestartWorker' { $task = 'toolforge jobs restart kg-web-worker' }
    'RestartWeb' { $task = 'toolforge webservice buildservice restart --mount=all' }
    'List' { $jobCommand = 'kg list' }
    'Snapshot' { $jobCommand = 'kg snapshot' }
    'Quota' { $jobCommand = 'kg quota' }
    'Status' { $task = 'toolforge jobs list' }
    'Logs' {
        if (-not $Job) { throw 'Logs requires -Job' }
        $task = "toolforge jobs logs $Job"
    }
    'Shell' { $task = '' }
}
if ($jobCommand) {
    $kind = $Action.ToLowerInvariant()
    $id = "kg-$kind-" + (Get-Date -Format 'yyMMddHHmmss')
    $task = "toolforge jobs run $id --image $image --mount=all --command '$jobCommand' --mem 2Gi --cpu 1 --retry 0 --wait 1800"
    Write-Host "Job name: $id"
    Write-Host "View output with -Action Logs -Job $id"
}
$command = ("become $Tool " + $task).Trim()
Write-Host "$destination   $command"
if ($Preview) { return }
$sshArgs = @('-t')
if ($IdentityFile) { $sshArgs += @('-i',(Resolve-Path -LiteralPath $IdentityFile).Path) }
$sshArgs += @($destination,$command)
& ssh @sshArgs
if ($LASTEXITCODE -ne 0) { throw "SSH or Toolforge returned $LASTEXITCODE. Inspect status and logs before retrying." }
