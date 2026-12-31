# Start REE on Windows

From PowerShell in the project folder, run:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\start_ree.ps1
```

The script uses `venv\Scripts\python.exe` directly, starts Ollama, FastAPI, and Streamlit only when they are not already responding, and opens `http://127.0.0.1:8502`. Startup logs go to `%TEMP%\ree-startup-logs`.

The installed interpreter is Python 3.12.10. The existing venv’s `pyvenv.cfg` was created from the Microsoft Store app-execution alias. That alias is registered to the installed Python package and the venv works in a normal Windows process; the earlier launch failure came from a restricted process sandbox that cannot start WindowsApps aliases. Use the project venv path instead of a bare `python` command so PowerShell does not choose a different interpreter from `PATH`.

If the venv executable itself stops working after a Python package update, repair it from the registered Python 3.12 package without installing Python system-wide:

```powershell
$python = (Get-ItemProperty 'HKCU:\Software\Python\PythonCore\3.12\InstallPath').ExecutablePath
& $python -m venv --upgrade .\venv
& .\venv\Scripts\python.exe -m pip install -r .\requirements.txt
& .\venv\Scripts\python.exe -m pip check
```

The pinned requirements file is used as-is; the install command does not request upgrades beyond its pinned versions.
