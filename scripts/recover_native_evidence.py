"""Read the exact original CI ZIP from the verified pre-expiry retention run."""
from datetime import datetime, timezone
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import subprocess
import zipfile

RUN = 46196483710
SOURCE = 'afa962c158c0d5397e5e8487bee87f63e63c9eee'
# Original artifact -> (retention artifact, bytes, outer ZIP digest).
RETAINED = {
    13062911920: (15283816821, 86133896, 'sha256:38f6bd9899d1397ef3a18a83a308053686e830f01cda82a3ffba0924f5016194'),
    13160423506: (15284061388, 99842172, 'sha256:8eaa80c44e32d4d9312b238e7a4a15a0c5aba69af8f7bf638527fd152c6c58fb'),
    13160628709: (15283153496, 99842067, 'sha256:73e8288c84c16966fe886d7b429dffd9e2248ddef6a202b2fd9fce38622f4d76'),
    13417387630: (15283588966, 101304426, 'sha256:35bb6d036ee35f428bb0d73f8973715a36e514c9e71ec7f833b73bc551608df8'),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verify(row, producer, run, artifact, data):
    wrapper, size, digest = RETAINED[row['id']]
    require(datetime.now(timezone.utc) >= datetime.fromisoformat(row['expires_at'].replace('Z', '+00:00')),
            'Original lock has not expired')
    require(producer['id'] == row['run'] and producer['head_sha'] == row['sha']
            and producer['conclusion'] == 'success' and producer['path'] == row['workflow']
            and producer['repository']['id'] == row['repo_id'], 'Original run mismatch')
    require(run['id'] == RUN and run['head_sha'] == SOURCE and run['conclusion'] == 'success'
            and run['path'] == '.github/workflows/preserve-native-evidence.yml'
            and run['repository']['id'] == row['repo_id'], 'Retention run mismatch')
    owner = artifact['workflow_run']
    require(artifact['id'] == wrapper and artifact['name'] == f"retained-exact-native-{row['id']}"
            and artifact['expired'] is False and owner['id'] == RUN and owner['head_sha'] == SOURCE
            and owner['repository_id'] == row['repo_id'], 'Retention artifact mismatch')
    require(len(data) == size == artifact['size_in_bytes']
            and 'sha256:' + sha256(data).hexdigest() == digest == artifact['digest'],
            'Retention archive mismatch')
    name = f"original-{row['id']}.zip"
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        require(sorted(archive.namelist()) == [name, 'receipt.json'], 'Unexpected retention members')
        receipt = json.loads(archive.read('receipt.json'))
        require(receipt['original'] == row and receipt['retention_source'] == SOURCE,
                'Original identity mismatch')
        require(archive.getinfo(name).file_size == row['bytes'], 'Original size mismatch')
        original = archive.read(name)
        require('sha256:' + sha256(original).hexdigest() == row['digest'], 'Original digest mismatch')
        return original


def main():
    row = json.loads(os.environ['ENTRY'])
    wrapper = RETAINED[row['id']][0]
    root = Path(os.environ['RUNNER_TEMP'])

    def api(path):
        return subprocess.check_output(['gh', 'api', f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/{path}"])

    original = verify(row, json.loads((root / 'native-run.json').read_bytes()),
                      json.loads(api(f'runs/{RUN}')), json.loads(api(f'artifacts/{wrapper}')),
                      api(f'artifacts/{wrapper}/zip'))
    with (root / 'evidence' / f"original-{row['id']}.zip").open('xb') as output:
        output.write(original)
    print(f"Verified original {row['id']} via retained artifact {wrapper} from run {RUN}")


if __name__ == '__main__':
    main()
