$ErrorActionPreference = 'Stop'
# Generate a real Office fixture once; never attach to a person's open PowerPoint.
if (Get-Process POWERPNT -ErrorAction SilentlyContinue) { throw 'Close the test PowerPoint instance before generating this fixture.' }
$application = $null
$presentation = $null
try {
    $application = New-Object -ComObject PowerPoint.Application
    $application.AutomationSecurity = 3
    $application.DisplayAlerts = 1
    $presentation = $application.Presentations.Add(0)
    $presentation.PageSetup.SlideWidth = 720
    $presentation.PageSetup.SlideHeight = 540
    $presentation.SlideMaster.Theme.ThemeFontScheme.MajorFont(1).Name = 'Arial'
    $presentation.SlideMaster.Theme.ThemeFontScheme.MinorFont(1).Name = 'Arial'
    $slide = $presentation.Slides.Add(1, 12)
    $shape = $slide.Shapes.AddTextbox(1, 72, 72, 576, 120)
    # Use character codes so this script also works in Windows PowerShell 5's
    # ANSI interpretation of UTF-8 scripts without a BOM.
    $shape.TextFrame.TextRange.Text = ('B' + [char]0x00e1 + 'o c' + [char]0x00e1 + 'o Office slide')
    $shape.TextFrame.TextRange.Font.Name = 'Arial'
    $shape.TextFrame.TextRange.Font.Size = 24
    $shape.TextFrame.TextRange.Font.Bold = -1
    $shape.TextFrame.TextRange.Font.Color.RGB = 128
    $presentation.SaveAs((Join-Path $PSScriptRoot 'chat-preview.pptx'), 24)
} finally {
    if ($presentation) { $presentation.Close(); [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($presentation) }
    if ($application) { $application.Quit(); [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($application) }
    [GC]::Collect()
    [GC]::WaitForPendingFinalizers()
}
