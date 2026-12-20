import copy
from hashlib import sha256
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import recover_native_evidence as evidence


class RetainedEvidence(unittest.TestCase):
    def setUp(self):
        self.raw = b'original bytes'
        self.row = dict(id=1, run=2, sha='source', workflow='original.yml', repo_id=3,
                        name='original', bytes=len(self.raw), digest='sha256:' + sha256(self.raw).hexdigest(),
                        expires_at='2001-01-01T00:00:00Z')
        self.producer = dict(id=2, head_sha='source', path='original.yml', conclusion='success',
                             repository={'id': 3})
        self.run = dict(id=evidence.RUN, head_sha=evidence.SOURCE, conclusion='success',
                        path='.github/workflows/preserve-native-evidence.yml', repository={'id': 3})
        self.receipt = dict(original=copy.deepcopy(self.row), retention_source=evidence.SOURCE)
        self.wrapper = dict(id=4, name='retained-exact-native-1', expired=False,
                            workflow_run=dict(id=evidence.RUN, head_sha=evidence.SOURCE, repository_id=3))

    def verify(self, data=None, extra=False, corrupt=False):
        out = io.BytesIO()
        with zipfile.ZipFile(out, 'w') as archive:
            archive.writestr('receipt.json', json.dumps(self.receipt))
            archive.writestr('original-1.zip', self.raw if data is None else data)
            if extra:
                archive.writestr('other', b'')
        packed = out.getvalue()
        digest = 'sha256:' + sha256(packed).hexdigest()
        self.wrapper.update(size_in_bytes=len(packed), digest=digest)
        if corrupt:
            packed = b'!' + packed[1:]
        with patch.dict(evidence.RETAINED, {1: (4, len(packed), digest)}):
            return evidence.verify(self.row, self.producer, self.run, self.wrapper, packed)

    def test_recovers_exact_bytes(self):
        self.assertEqual(self.verify(), self.raw)

    def test_wrong_or_expired_source(self):
        for record, field, value in ((self.producer, 'head_sha', 'bad'), (self.run, 'conclusion', 'failure'),
                                     (self.wrapper, 'expired', True), (self.wrapper, 'id', 9),
                                     (self.wrapper['workflow_run'], 'repository_id', 9),
                                     (self.row, 'expires_at', '2999-01-01T00:00:00Z')):
            with self.subTest(field=field), patch.dict(record, {field:value}), self.assertRaises(ValueError):
                self.verify()

    def test_wrong_receipt(self):
        self.receipt['original']['name'] = 'substituted'
        with self.assertRaisesRegex(ValueError, 'identity'):
            self.verify()

    def test_wrong_bytes_and_members(self):
        for options in ({'data':b''}, {'data':self.raw[::-1]}, {'extra':True}, {'corrupt':True}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.verify(**options)
