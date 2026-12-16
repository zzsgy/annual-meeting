"""Verify the running v0.3 portable installation and preserved activity data."""
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
source=(ROOT/'tools/check_deployment.py').read_text(encoding='utf-8').replace('0.2.0','0.3.0').replace('qa-output-v2','qa-output-v3')
exec(compile(source,str(ROOT/'tools/check_deployment.py'),'exec'),{'__file__':str(ROOT/'tools/check_deployment.py'),'__name__':'__main__'})
