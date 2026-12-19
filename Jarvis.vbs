Set shell = CreateObject("WScript.Shell")
Set arquivos = CreateObject("Scripting.FileSystemObject")

pasta = arquivos.GetParentFolderName(WScript.ScriptFullName)
python = arquivos.BuildPath(pasta, ".venv\Scripts\pythonw.exe")
interface = arquivos.BuildPath(pasta, "interface.py")

If Not arquivos.FileExists(python) Then
    MsgBox "Configure o ambiente .venv conforme o README.md.", vbExclamation, "Jarvis"
    WScript.Quit 1
End If

shell.CurrentDirectory = pasta
shell.Run """" & python & """ """ & interface & """", 0, False
