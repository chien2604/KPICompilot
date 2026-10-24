# Install the bundled Caudex faces for the current Windows user.
$ErrorActionPreference = 'Stop'
$source = Join-Path $PSScriptRoot '../fonts/caudex'
$destination = Join-Path $env:LOCALAPPDATA 'Microsoft/Windows/Fonts'
$registry = 'HKCU:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts'
$faces = @{
    'Caudex-Regular.ttf' = 'Caudex (TrueType)'
    'Caudex-Bold.ttf' = 'Caudex Bold (TrueType)'
    'Caudex-Italic.ttf' = 'Caudex Italic (TrueType)'
    'Caudex-BoldItalic.ttf' = 'Caudex Bold Italic (TrueType)'
}

# Validate every bundled file before changing the Windows installation.
Add-Type -AssemblyName System.Drawing
foreach ($name in $faces.Keys) {
    $collection = New-Object System.Drawing.Text.PrivateFontCollection
    try {
        $collection.AddFontFile((Join-Path $source $name))
        if (@($collection.Families | Where-Object Name -eq 'Caudex').Count -eq 0) {
            throw "Invalid Caudex font: $name"
        }
    } finally {
        $collection.Dispose()
    }
}

Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class ChatFontInstaller {
    [DllImport("gdi32.dll", CharSet=CharSet.Unicode)]
    public static extern int AddFontResourceEx(string path, uint flags, IntPtr reserved);
    [DllImport("user32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    public static extern IntPtr SendMessageTimeout(IntPtr window, uint message, UIntPtr wparam,
        IntPtr lparam, uint flags, uint timeout, out UIntPtr result);
}
'@

New-Item -ItemType Directory -Path $destination -Force | Out-Null
New-Item -Path $registry -Force | Out-Null
foreach ($name in $faces.Keys) {
    $target = Join-Path $destination $name
    $fontSource = Join-Path $source $name
    if (-not (Test-Path -LiteralPath $target) -or
        (Get-FileHash -LiteralPath $target).Hash -ne (Get-FileHash -LiteralPath $fontSource).Hash) {
        Copy-Item -LiteralPath $fontSource -Destination $target -Force
    }
    New-ItemProperty -Path $registry -Name $faces[$name] -Value $target -PropertyType String -Force | Out-Null
    if ([ChatFontInstaller]::AddFontResourceEx($target, 0, [IntPtr]::Zero) -eq 0) {
        throw "Windows could not register $name"
    }
    Write-Output "Installed $name"
}
[UIntPtr]$result = [UIntPtr]::Zero
[void][ChatFontInstaller]::SendMessageTimeout([IntPtr]0xffff, 0x001D, [UIntPtr]::Zero,
    [IntPtr]::Zero, 2, 5000, [ref]$result)
Write-Output 'Caudex is ready. Restart Office applications that were already running.'
