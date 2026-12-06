param([Parameter(Mandatory=$true)][ValidateSet('Admin','Runtime')][string]$Kind,
      [Parameter(Mandatory=$true)][string]$Directory,
      [string]$File)
$ErrorActionPreference='Stop'
if($PSVersionTable.PSEdition -ne 'Desktop'){throw 'Windows PowerShell 5.1 is required'}
$identity=[Security.Principal.WindowsIdentity]::GetCurrent()
if(!([Security.Principal.WindowsPrincipal]::new($identity)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)){throw 'Explicit Administrator approval/session required'}
$repo=[IO.Path]::GetFullPath((Split-Path $PSScriptRoot -Parent)).TrimEnd('\')+'\'
$path=[IO.Path]::GetFullPath($Directory).TrimEnd('\')
if(($path+'\').StartsWith($repo,[StringComparison]::OrdinalIgnoreCase)){throw 'Private identity files must be outside repository'}
$owner=if($Kind -eq 'Admin'){'S-1-5-32-544'}else{$identity.User.Value}
$aces=if($Kind -eq 'Admin'){'(A;OICI;FA;;;BA)(A;OICI;FA;;;SY)'}else{'(A;OICI;FA;;;'+$owner+')'}
$expected=[Security.AccessControl.DirectorySecurity]::new()
$expected.SetSecurityDescriptorSddlForm('O:'+$owner+'D:P'+$aces)
if(!(Test-Path -LiteralPath $path)){
 if(![IO.Directory]::Exists((Split-Path $path -Parent))){throw 'Select an existing trusted parent; recursive directory creation refused'}
 [IO.Directory]::CreateDirectory($path,$expected)>$null
}
$item=Get-Item -Force -LiteralPath $path
if($item.Attributes -band [IO.FileAttributes]::ReparsePoint){throw 'Linked private directory refused'}
$actual=[IO.Directory]::GetAccessControl($path)
$rules=@($actual.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier]))
$allowed=if($Kind -eq 'Admin'){@('S-1-5-32-544','S-1-5-18')}else{@($owner)}
if(!$actual.AreAccessRulesProtected -or $actual.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne $owner -or $rules.Count -ne $allowed.Count -or @($rules|Where-Object {$_.IdentityReference.Value -notin $allowed -or $_.AccessControlType -ne 'Allow' -or $_.FileSystemRights -ne [Security.AccessControl.FileSystemRights]::FullControl}).Count){throw 'Existing directory security differs; it was not changed'}
if($File){
 if([IO.Path]::GetFileName($File) -ne $File -or $File -in @('.','..')){throw 'Private filename must be a basename'}
 $acl=[Security.AccessControl.FileSecurity]::new()
 $fileAces=if($Kind -eq 'Admin'){'(A;;FA;;;BA)(A;;FA;;;SY)'}else{'(A;;FA;;;'+$owner+')'}
 $acl.SetSecurityDescriptorSddlForm('O:'+$owner+'D:P'+$fileAces)
 $stream=[IO.FileStream]::new((Join-Path $path $File),[IO.FileMode]::CreateNew,[Security.AccessControl.FileSystemRights]::Write,[IO.FileShare]::None,4096,[IO.FileOptions]::None,$acl)
 $stream.Dispose()
}
# No Set-Acl on an existing file/directory; no credentials accepted as arguments.
