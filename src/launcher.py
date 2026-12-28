#!/usr/bin/python3 -I
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import load, sandbox

cfg, tools = load()
args = sys.argv[1:]
model = cfg['pi']['model']
if model and not any(a == '--model' or a.startswith('--model=') for a in args):
    args = ['--model', model, *args]
sandbox(cfg, tools, [tools['pi'], *args])
