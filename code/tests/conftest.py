"""Unit/API tests must never use the developer's live checkpoint database or private config."""
import os
import sys
import tempfile

runtime = tempfile.TemporaryDirectory(prefix='yunlan-unit-tests-')
os.environ['YUNLAN_RUNTIME_DIR'] = runtime.name
os.environ['YUNLAN_CONFIG_FILE'] = ''


def pytest_sessionfinish(session, exitstatus):
    api = sys.modules.get('agent.app')
    if api:
        api.connection.close()
        api.audit.close()
    runtime.cleanup()
