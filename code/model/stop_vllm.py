"""Stop only project-owned vLLM processes; validate /proc command lines before signals."""
import os,signal,time
from pathlib import Path
ROOT=Path('/mnt/f/_JavaProject/yunlandaojia/code')
matched=[]
for p in Path('/proc').iterdir():
    if not p.name.isdigit():continue
    try:args=(p/'cmdline').read_bytes().replace(b'\0',b' ').decode()
    except (OSError,UnicodeError):continue
    if 'vllm.entrypoints.openai.api_server' in args and str(ROOT)+'/models/' in args or 'vllm.entrypoints.openai.api_server' in args and str(ROOT)+'/model-output/' in args:
        os.kill(int(p.name),signal.SIGTERM);matched.append(int(p.name))
for _ in range(30):
    if not any(Path('/proc',str(pid)).exists() for pid in matched):break
    time.sleep(.5)
for pid in matched:
    if Path('/proc',str(pid)).exists():raise RuntimeError('vLLM did not stop gracefully; inspect PID '+str(pid))
print('Project vLLM stopped',matched)
