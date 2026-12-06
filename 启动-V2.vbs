Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
base = fso.GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = base

' DaFeiMao V2 silent launcher.
' Delegates to the .bat launcher so the Python version checks are shared.
' The .bat filename is built with ChrW so this file stays pure ASCII
' and cannot be mangled by a non-UTF8 console code page.
batName = ChrW(&H542F) & ChrW(&H52A8) & "-V2.bat"
shell.Run "cmd /c """ & batName & """", 0, False
