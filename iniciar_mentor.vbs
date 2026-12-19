
Set shell = CreateObject("WScript.Shell")
Set arquivos = CreateObject("Scripting.FileSystemObject")
pasta = arquivos.GetParentFolderName(WScript.ScriptFullName)
shell.Run "wscript.exe """ & arquivos.BuildPath(pasta, "Jarvis.vbs") & """", 0, False
