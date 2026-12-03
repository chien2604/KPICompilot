param(
    [Parameter(Mandatory=$true)][string]$InputPath,
    [Parameter(Mandatory=$true)][string]$OutputPath,
    [Parameter(Mandatory=$true)][string]$FontsPath
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$application = $null
$document = $null
$ownsApplication = $false
$resultCode = 1
$stage = 'fonts'

Add-Type -AssemblyName System.Drawing
Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class ChatOfficeProcess {
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr window, out uint processId);
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode)] public static extern IntPtr OpenJobObject(uint access, bool inherit, string name);
    [DllImport("kernel32.dll")] public static extern IntPtr OpenProcess(uint access, bool inherit, uint processId);
    [DllImport("kernel32.dll")] public static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);
    [DllImport("kernel32.dll")] public static extern bool CloseHandle(IntPtr handle);
}
'@

try {
    $fontCollection = New-Object System.Drawing.Text.InstalledFontCollection
    $availableFonts = New-Object 'System.Collections.Generic.HashSet[string]'
    foreach ($family in $fontCollection.Families) { [void]$availableFonts.Add($family.Name.ToLowerInvariant()) }
    $requiredFonts = ConvertFrom-Json -InputObject (Get-Content -LiteralPath $FontsPath -Raw -Encoding UTF8)
    $missingFonts = New-Object 'System.Collections.Generic.List[string]'
    foreach ($font in $requiredFonts) {
        if (-not $availableFonts.Contains(([string]$font).ToLowerInvariant())) { $missingFonts.Add([string]$font) }
    }
    $fontCollection.Dispose()
    if ($missingFonts.Count -gt 0) {
        @{error='MISSING_FONTS'; fonts=$missingFonts.ToArray()} | ConvertTo-Json -Compress
        exit 32
    }

    $extension = [IO.Path]::GetExtension($InputPath).ToLowerInvariant()
    $program = switch ($extension) { '.docx' {'Word'} '.xlsx' {'Excel'} '.pptx' {'PowerPoint'} default {throw 'Unsupported format'} }
    $existingProcessIds = @(Get-Process -Name WINWORD,EXCEL,POWERPNT -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
    $stage = 'create'
    $application = New-Object -ComObject "$program.Application"
    $stage = 'identify'
    [uint32]$officeProcessId = 0
    if ($program -eq 'Word') {
        # Word exposes HWND on a document Window, not on Application.
        $created = @(Get-Process -Name WINWORD -ErrorAction SilentlyContinue | Where-Object { $existingProcessIds -notcontains $_.Id })
        if ($created.Count -eq 1) { $officeProcessId = $created[0].Id }
    } else {
        $windowHandle = $application.Hwnd
        [void][ChatOfficeProcess]::GetWindowThreadProcessId([IntPtr]$windowHandle, [ref]$officeProcessId)
    }
    if ($officeProcessId -eq 0 -or $existingProcessIds -contains [int]$officeProcessId) {
        # Never alter or close an Office instance already in use by the person.
        throw 'Office did not create an isolated instance'
    }
    $ownsApplication = $true
    $stage = 'isolate'
    $job = [ChatOfficeProcess]::OpenJobObject(1, $false, $env:KPI_PREVIEW_JOB_NAME)
    $officeProcess = [ChatOfficeProcess]::OpenProcess(0x101, $false, $officeProcessId)
    try {
        if ($job -eq [IntPtr]::Zero -or $officeProcess -eq [IntPtr]::Zero -or -not [ChatOfficeProcess]::AssignProcessToJobObject($job, $officeProcess)) {
            throw 'Cannot isolate Office process'
        }
    } finally {
        if ($job -ne [IntPtr]::Zero) { [void][ChatOfficeProcess]::CloseHandle($job) }
        if ($officeProcess -ne [IntPtr]::Zero) { [void][ChatOfficeProcess]::CloseHandle($officeProcess) }
    }
    $application.AutomationSecurity = 3
    $stage = 'export'
    if ($program -eq 'Word') {
        $application.Visible = $false
        $application.DisplayAlerts = 0
        $application.Options.UpdateLinksAtOpen = $false
        $application.Options.SaveNormalPrompt = $false
        $document = $application.Documents.Open($InputPath, $false, $true, $false)
        # PDF/A embeds fonts; restricted fonts are rendered as bitmaps.
        $document.ExportAsFixedFormat($OutputPath, 17, $false, 0, 0, 1, 1, 0, $true, $true, 1, $true, $true, $true)
    } elseif ($program -eq 'Excel') {
        $application.Visible = $false
        $application.DisplayAlerts = $false
        $application.AskToUpdateLinks = $false
        $document = $application.Workbooks.Open($InputPath, 0, $true)
        # Export the workbook with its original print areas, margins and scaling.
        $document.ExportAsFixedFormat(0, $OutputPath, 0, $true, $false)
    } else {
        $application.DisplayAlerts = 1
        $stage = 'open-presentation'
        $document = $application.Presentations.Open($InputPath, -1, 0, 0)
        $stage = 'export-presentation'
        $range = $document.PrintOptions.Ranges.Add(1, $document.Slides.Count)
        $document.ExportAsFixedFormat($OutputPath, 2, 2, 0, 1, 1, 0, $range, 4, '', $true, $true, $true, $true, $true)
    }
    $resultCode = 0
} catch {
    # Never expose document contents or COM parser diagnostics.
    @{error='OFFICE_EXPORT_FAILED'; stage=$stage; hresult=$_.Exception.HResult} | ConvertTo-Json -Compress
} finally {
    if ($document) {
        try { if ($program -eq 'PowerPoint') { $document.Close() } else { $document.Close($false) } } catch {}
        [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($document)
    }
    if ($application) {
        if ($ownsApplication) { try { $application.Quit() } catch {} }
        [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($application)
    }
    [GC]::Collect()
    [GC]::WaitForPendingFinalizers()
}
exit $resultCode
