"""Upgrade the local portable program while keeping its full activity data."""
import json,runpy,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
# Reuse the already exercised rollback-capable local deploy process.
source=(ROOT/'tools/deploy_v2.py').read_text(encoding='utf-8')
source=source.replace('dist-v0.2','dist-v0.3').replace('deployed-v0.1.0-','deployed-v0.2.0-').replace('qa-output-v2','qa-output-v3')
exec(compile(source,str(ROOT/'tools/deploy_v2.py'),'exec'),{'__file__':str(ROOT/'tools/deploy_v2.py'),'__name__':'__main__'})
