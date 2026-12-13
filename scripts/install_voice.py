"""Install the optional, pinned Mandarin Vosk model under ignored local data."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import httpx

ROOT = Path(__file__).resolve().parents[1] / "data_local"
NAME = "vosk-model-small-cn-0.22"
SHA256 = "3af8b0e7e0f835ae9d414ce5df580237a3cfb08d586c9fbbb0f7ff29ad5b14ba"


def install():
    ROOT.mkdir(exist_ok=True)
    dest = ROOT / NAME
    if dest.exists():
        if not (dest / "am/final.mdl").is_file():
            raise RuntimeError("Incomplete model directory. Inspect it before installing again.")
        print("Already installed:", dest)
        return
    with TemporaryDirectory(dir=ROOT) as folder:
        zip_path = Path(folder) / "voice.zip"
        digest = sha256()
        url = "https://alphacephei.com/vosk/models/" + NAME + ".zip"
        with httpx.stream("GET", url, timeout=90, follow_redirects=True) as r, zip_path.open("xb") as out:
            r.raise_for_status()
            for chunk in r.iter_bytes():
                if out.tell() + len(chunk) > 50 * 1024 * 1024:
                    raise ValueError("Unexpected model archive size")
                digest.update(chunk)
                out.write(chunk)
        if digest.hexdigest() != SHA256:
            raise ValueError("Unexpected speech model checksum")
        with ZipFile(zip_path) as archive:
            if any(not n.startswith(NAME + "/") or ".." in n or "\\" in n for n in archive.namelist()):
                raise ValueError("Unexpected archive layout")
            archive.extractall(folder)
        (Path(folder) / NAME).rename(dest)
        print("Installed:", dest)


if __name__ == "__main__":
    install()
