"""Inspect private credential ACL; never set or relax permissions."""
import base64
import os
import subprocess
from pathlib import Path


def assert_private_file(path):
    path=Path(path)
    if not path.is_file() or path.is_symlink():raise ValueError('Private configuration file missing or linked')
    if os.name=='nt':
        script=("$ErrorActionPreference='Stop';$p='"+str(path.resolve()).replace("'","''")+"';"
          "$sid=[Security.Principal.WindowsIdentity]::GetCurrent().User;"
          "if((Get-Item -Force -LiteralPath $p).Attributes -band [IO.FileAttributes]::ReparsePoint){exit 1};"
          "$a=[IO.File]::GetAccessControl($p);$r=@($a.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier]));"
          "if($a.GetOwner([Security.Principal.SecurityIdentifier]) -ne $sid -or !$r.Count -or @($r|Where-Object {$_.IdentityReference -ne $sid -or $_.AccessControlType -ne 'Allow'}).Count){exit 1}")
        result=subprocess.run(['powershell.exe','-NoProfile','-EncodedCommand',base64.b64encode(script.encode('utf-16le')).decode()],capture_output=True)
        if result.returncode:raise ValueError('Runtime credentials require pipeline-account-only owner/ACL')
    elif path.stat().st_uid!=os.getuid() or path.stat().st_mode&0o077:
        raise ValueError('Runtime credentials must be owner-only')
