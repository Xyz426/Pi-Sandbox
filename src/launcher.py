#!/usr/bin/python3 -I
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, load, sandbox

cfg, tools = load()
args = sys.argv[1:]
model = cfg['pi']['model']
if model and not any(a == '--model' or a.startswith('--model=') for a in args):
    args = ['--model', model, *args]
mode = cfg.get('preflight', 'off')
if mode not in ('off', 'warn', 'enforce'):
    sys.exit('Invalid preflight: expected off, warn or enforce')
command = [tools['pi'], *args]
if mode != 'off':
    command = [str(ROOT / 'check.py'), '--launch', mode, *args]
sandbox(cfg, tools, command)
