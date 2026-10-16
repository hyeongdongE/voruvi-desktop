"""Fixed stdlib-only test entry point, mounted read-only inside the sandbox.

Customer assertions are not an independent Review. Empty/all-skipped suites do
not produce a passing test result. No package installation or network is used.
"""
import json
import hashlib
import os
from datetime import datetime, timezone
import sys
import unittest

if 'CONTEXT_PACKAGE_SHA256' in os.environ:
    with open('/context.json', encoding='utf-8') as stream:
        package = json.load(stream)
    expected = package.pop('package_sha256')
    digest = hashlib.sha256(json.dumps(package, ensure_ascii=False, sort_keys=True,
                           separators=(',', ':')).encode()).hexdigest()
    assert digest == expected == os.environ['CONTEXT_PACKAGE_SHA256'], 'Context package integrity mismatch'
    assert hashlib.sha256(package['context'].encode()).hexdigest() == package['context_sha256']
    assert datetime.fromisoformat(package['issued_at']) <= datetime.now(timezone.utc) < datetime.fromisoformat(package['expires_at']), 'Context request expired'
    assert package['permissions']['network'] is False and package['permissions']['provider'] is None
    print(json.dumps({'context_received': digest, 'context_id': package['context_id']}), flush=True)

sys.path.insert(0, "/source")
suite = unittest.defaultTestLoader.discover("/source/tests")
result = unittest.TextTestRunner(verbosity=2).run(suite)
print(json.dumps({"tests": result.testsRun, "skipped": len(result.skipped),
                  "failures": len(result.failures), "errors": len(result.errors)}))
sys.exit(0 if result.testsRun > len(result.skipped) and result.wasSuccessful() else 1)
