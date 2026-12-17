"""Verify generated modular input schemes with available Splunk runtimes."""
import os
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
APP=ROOT/'output/TA-solarwinds-orion'
env=dict(os.environ, SPLUNK_HOME='/opt/splunk', SPLUNK_DB='/opt/splunk/var/lib/splunk', LD_LIBRARY_PATH='/opt/splunk/lib')
for version in ('3.9','3.13'):
    runtime=Path('/opt/splunk/bin/python'+version)
    if not runtime.exists():
        raise SystemExit('Required verification runtime is absent: '+str(runtime))
    for name in ('solarwinds_query','solarwinds_alerts','solarwinds_node_inventory'):
        result=subprocess.run([str(runtime),'-B',str(APP/'bin'/(name+'.py')),'--scheme'],env=env,check=True,text=True,capture_output=True)
        scheme=ET.fromstring(result.stdout)
        assert scheme.tag=='scheme'
        assert scheme.findtext('use_external_validation')=='true'
        assert scheme.find('.//arg[@name="global_account"]') is not None if name=='solarwinds_query' else scheme.find('.//arg[@name="solarwinds_account"]') is not None
        print(version,name,'scheme OK')
