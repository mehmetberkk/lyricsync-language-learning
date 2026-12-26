Set WshShell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
pythonw = dir & "\.venv\Scripts\pythonw.exe"
If Not fso.FileExists(pythonw) Then
    pythonw = dir & "\.venv\Scripts\python.exe"
End If
WshShell.CurrentDirectory = dir
WshShell.Run """" & pythonw & """ """ & dir & "\main.py""", 0, False
