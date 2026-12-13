' MathLibrary - hidden background launcher
' Starts the permanent service without any console window.
Option Explicit

Dim shell, fso, projectDir, serviceBat, cmd
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

projectDir = fso.GetParentFolderName(WScript.ScriptFullName)
serviceBat = fso.BuildPath(projectDir, "MathLibrary-Service.bat")

shell.CurrentDirectory = projectDir
cmd = "cmd /c """ & serviceBat & """"
shell.Run cmd, 0, False
