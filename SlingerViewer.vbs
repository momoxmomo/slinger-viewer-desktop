Option Explicit
' Slinger Viewer launcher: starts the app without a command prompt window.
Dim sh, fso, dir, py, marker
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = dir
py = dir & "\.venv\Scripts\pythonw.exe"
marker = dir & "\.venv\setup_ok"

If Not fso.FileExists(marker) Then
    sh.Run """" & dir & "\setup_windows.bat""", 1, True
End If

If fso.FileExists(marker) And fso.FileExists(py) Then
    sh.Run """" & py & """ """ & dir & "\run.py""", 0, False
End If
