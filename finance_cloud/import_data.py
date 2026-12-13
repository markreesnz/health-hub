#!/usr/bin/env python3
"""Load a copy of the Home Assistant Finance data onto the cloud volume.

Run on the cloud machine (fly ssh console) after uploading a tarball made from the
Home Assistant /share folder that holds `financial/` and `finance_connector/`:

    python3 /usr/local/bin/import_data.py /data/upload/finance-share.tar.gz [--replace]

It refuses to overwrite existing cloud data unless --replace is given (then the old copy is
moved aside, never deleted), extracts only those two folders, rejects unsafe paths and links,
validates the current state with the app's own rules, and prints a fingerprint to compare
with the Home Assistant copy. Bank tokens are never part of the data: any retired token keys
found in old backups are removed on the way in and reported by file name only.
"""
import hashlib
import json
import shutil
import sys
import tarfile
import time
from pathlib import Path

sys.path.insert(0, '/finance-app')
from state_store import validate_state  # noqa: E402

DATA = Path('/data')
ALLOWED = {'financial', 'finance_connector'}
TOKEN_KEYS = ('akahuAppToken', 'akahuUserToken')


def safe_members(archive):
    for member in archive.getmembers():
        parts = Path(member.name).parts
        while parts and parts[0] in ('.', 'share'):
            parts = parts[1:]
        if not parts or parts[0] not in ALLOWED:
            continue
        if member.issym() or member.islnk() or member.isdev() or '..' in parts or Path(member.name).is_absolute():
            raise SystemExit(f'Refusing unsafe archive entry: {member.name}')
        member.name = str(Path(*parts))
        yield member


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    tarball, replace = Path(sys.argv[1]), '--replace' in sys.argv[2:]
    target = DATA / 'financial' / 'current-state.json'
    if target.exists():
        if not replace:
            raise SystemExit('Cloud data already exists. Re-run with --replace to move it aside and load this copy.')
        aside = DATA / ('pre-import-' + time.strftime('%Y%m%d-%H%M%S'))
        aside.mkdir()
        for name in ALLOWED:
            if (DATA / name).exists():
                shutil.move(str(DATA / name), str(aside / name))
        print(f'Moved the previous cloud copy to {aside}')
    staging = DATA / ('.staging-' + str(int(time.time())))
    staging.mkdir(mode=0o700)
    with tarfile.open(tarball) as archive:
        archive.extractall(staging, members=list(safe_members(archive)), filter='data')
    current = json.loads((staging / 'financial' / 'current-state.json').read_text())
    validate_state(current['state'])
    if type(current.get('revision')) is not int or current['revision'] < 1:
        raise SystemExit('The copied current-state.json has no valid revision; nothing was loaded.')
    flagged = []
    for path in staging.rglob('*.json'):
        try:
            text = path.read_text()
        except Exception:
            continue
        if any(f'"{k}"' in text for k in TOKEN_KEYS):
            # Old app versions kept the bank tokens in saved state. Drop them on the way in.
            data = json.loads(text)
            holders = [data, data.get('state')] if isinstance(data, dict) else []
            for holder in holders:
                if isinstance(holder, dict):
                    for key in TOKEN_KEYS:
                        holder.pop(key, None)
            path.write_text(json.dumps(data))
            flagged.append(str(path.relative_to(staging)))
    for name in ALLOWED:
        if (staging / name).exists():
            shutil.move(str(staging / name), str(DATA / name))
    shutil.rmtree(staging)
    state = current['state']
    digest = hashlib.sha256((DATA / 'financial' / 'current-state.json').read_bytes()).hexdigest()
    print(json.dumps({
        'revision': current['revision'],
        'transactions': len(state['transactions']),
        'snapshots': len(state['snapshots']),
        'payee_rules': len([v for v in state['payeeOverrides'].values() if v]),
        'backups': len(list((DATA / 'financial' / 'backups').glob('*.json'))),
        'planning_files': sorted(p.name for p in (DATA / 'finance_connector' / 'planning').glob('*') if p.is_file()),
        'current_state_sha256': digest,
        'files_cleaned_of_old_token_keys': flagged,
    }, indent=2))
    print('Loaded. Restart the machine (fly machine restart) so the Finance app starts on this copy.')


if __name__ == '__main__':
    main()
