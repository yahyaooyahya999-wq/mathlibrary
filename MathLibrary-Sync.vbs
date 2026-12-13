' MathLibrary - hidden sync launcher
' Starts the permanent synchronisation agent without any console window.
Option Explicit

Dim shell, fso, projectDir, serviceBat, cmd
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

projectDir = fso.GetParentFolderName(WScript.ScriptFullName)
serviceBat = fso.BuildPath(projectDir, "Sync-Service.bat")

shell.CurrentDirectory = projectDir
cmd = "cmd /c """ & serviceBat & """"
shell.Run cmd, 0, False
