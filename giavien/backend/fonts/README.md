# Fonts used by Office previews

Caudex is bundled in `caudex/` with its SIL Open Font License (`OFL.txt`), from
https://github.com/google/fonts/tree/main/ofl/caudex. It includes Regular, Bold,
Italic and BoldItalic. Docker installs these fonts when the backend is built.
To install them for the current user on Windows, run from the repository root:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File backend/scripts/install_chat_fonts.ps1
```

Restart any Office applications already open after installation. Caudex will be
used when the original document specifies that font; other document fonts are
preserved. PDF previews use the fonts embedded during export.

Place the exact TTF, OTF or TTC font files used by your documents here before
building the backend Docker image. Include regular, bold, italic and bold italic
faces. Private local font files placed directly in this directory are excluded
from Git; bundled Caudex and its license are tracked in its subdirectory.

Typical Vietnamese Office documents use Times New Roman, Arial, Calibri and
Cambria. The converter checks installed font families and reports a missing font
instead of silently substituting it. On Windows the native Office exporter uses
the fonts installed in Windows.
