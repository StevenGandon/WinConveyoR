# Installs, uses and removes the Windows installer, for the current user:
# installer/windows/test.ps1 <file-setup.exe>
param([Parameter(Mandatory)][string]$Setup)
$ErrorActionPreference = 'Stop'
$setup  = (Resolve-Path $Setup).Path
$temp   = [IO.Path]::GetTempPath()
$target = Join-Path $temp 'wcr-install'

$p = Start-Process -FilePath $setup -Wait -PassThru -ArgumentList @(
  '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/CURRENTUSER',
  "/DIR=$target", '/COMPONENTS=core,server,devtools', '/TASKS=addtopath,devenv',
  "/LOG=$temp\wcr-setup.log")
if ($p.ExitCode -ne 0) { Get-Content "$temp\wcr-setup.log" -Tail 50; throw "Setup exited with $($p.ExitCode)" }

$expected = @(
  'bin\wcr.exe', 'bin\wcrmgr.exe', 'bin\wcrmirror.exe',
  'bin\wcrpackager.exe', 'bin\wcrgenkey.exe', 'bin\wcrgencert.exe', 'bin\header_gen.exe',
  'bin\libwconr.dll', 'lib\libwconr.dll', 'LICENSE.txt')
foreach ($f in $expected) {
  if (-not (Test-Path (Join-Path $target $f))) { throw "Missing installed file: $f" }
}
if (-not (Get-ChildItem (Join-Path $target 'include') -Recurse -File)) { throw 'Headers were not installed' }

$userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
if ($userPath -notlike "*$target\bin*") { throw 'PATH entry was not added' }
if ([Environment]::GetEnvironmentVariable('WINCONVEYOR_HOME', 'User') -ne $target) { throw 'WINCONVEYOR_HOME not set' }

python (Join-Path $PSScriptRoot '..\check_programs.py') (Join-Path $target 'bin')
if ($LASTEXITCODE -ne 0) { throw 'An installed program does not work' }

Start-Process -FilePath (Join-Path $target 'unins000.exe') -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -Wait
$deadline = (Get-Date).AddSeconds(60)
while ((Test-Path (Join-Path $target 'bin\wcr.exe')) -and ((Get-Date) -lt $deadline)) { Start-Sleep -Seconds 2 }
if (Test-Path (Join-Path $target 'bin\wcr.exe')) { throw 'Uninstall did not remove files' }
if ([Environment]::GetEnvironmentVariable('Path', 'User') -like "*$target\bin*") { throw 'Uninstall left PATH entry behind' }
Write-Host 'Windows installer smoke test passed.'
