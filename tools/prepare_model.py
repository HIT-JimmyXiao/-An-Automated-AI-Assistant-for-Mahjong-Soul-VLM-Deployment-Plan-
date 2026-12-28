"""Install a verified, revision-pinned tile classifier. Requires only Python."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from paths import MODEL

REPO = 'xzhe121/mahjong_soul_vision-onnx'
REVISION = 'd1da028b53b97e309e67ddfed6e4b61e85603f65'
FILES = {
    'LICENSE': (11358, 'cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30'),
    'README.md': (2089, '9b0303dbae026d77ecbc7b29e116219c8273d9aaeb5f561231e20bf3c8b023bb'),
    'config.json': (1723, '086fd81a962469a0feed7b117f389062ab88287a0996425ac6af2faa49562543'),
    'preprocessor_config.json': (325, 'a34861a24e781942424ad790b82bc99348404a2e64ea882de88c40905851698d'),
    'model.onnx': (344641310, '07fd9d39409ff453d6ad06bc83be3f74aa359b24365f5cd70c839237c0fab239'),
}


def verify(stream, name, output=None):
    size, expected = FILES[name]
    digest = sha256()
    count = 0
    while chunk := stream.read(1024 * 1024):
        count += len(chunk)
        if count > size:
            return False
        digest.update(chunk)
        if output is not None:
            output.write(chunk)
    return count == size and digest.hexdigest() == expected


def prepare(folder, verify_only=False):
    if not verify_only:
        folder.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        dest = folder / name
        if dest.is_file():
            with dest.open('rb') as src:
                if verify(src, name):
                    print('Verified', name)
                    continue
            if verify_only:
                raise ValueError(f'SHA-256 mismatch for {name}')
        elif verify_only:
            raise FileNotFoundError(f'Missing {name}')
        print('Downloading', name, flush=True)
        url = f'https://huggingface.co/{REPO}/resolve/{REVISION}/{name}'
        with urlopen(url, timeout=60) as response:
            tmp = NamedTemporaryFile(dir=folder, prefix='.' + name + '-', delete=False)
            try:
                with tmp:
                    if not verify(response, name, tmp):
                        raise ValueError(f'Unexpected size or SHA-256 for {name}')
                os.replace(tmp.name, dest)
            except BaseException:
                # Remove only the incomplete file created by this download.
                Path(tmp.name).unlink(missing_ok=True)
                raise
        print('Verified', name)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-only', action='store_true', help='Never download or modify files')
    parser.add_argument('--directory', type=Path, default=MODEL, help='Defaults to model/ in the project')
    args = parser.parse_args()
    try:
        prepare(args.directory, args.verify_only)
    except (OSError, ValueError) as error:
        parser.exit(1, f'Model setup failed: {error}\n')
