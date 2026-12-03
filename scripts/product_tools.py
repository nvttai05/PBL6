"""Install a pinned portable Node into ignored runtime; no global PATH edits."""
import hashlib
from pathlib import Path
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
NODE_VERSION = "26.14.0"


def main():
    name = f"node-v{NODE_VERSION}-win-x64"
    target = ROOT / "runtime/product/tools"
    executable = target / name / "node.exe"
    if executable.is_file():
        print(executable)
        return
    target.mkdir(parents=True, exist_ok=True)
    url = f"https://nodejs.org/dist/v{NODE_VERSION}/"
    sums = urllib.request.urlopen(url + "SHASUMS256.txt", timeout=60).read().decode()
    filename = name + ".zip"
    expected = next(line.split()[0] for line in sums.splitlines() if line.split()[-1] == filename)
    archive = target / filename
    urllib.request.urlretrieve(url + filename, archive)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != expected:
        raise RuntimeError("Node SHA256 mismatch; archive was not extracted")
    with zipfile.ZipFile(archive) as z:
        for item in z.infolist():
            if not (target / item.filename).resolve().is_relative_to(target.resolve()):
                raise RuntimeError("Archive path escapes tool directory")
        z.extractall(target)
    print(executable)


if __name__ == "__main__":
    main()
