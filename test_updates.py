import hashlib
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from updates import REPO, VERSION, available, download


class UpdateTests(unittest.TestCase):
    def release(self, value):
        name = f"JHR-Bend-Setup-{value}-x64.exe"
        asset = dict(state="uploaded", name=name, size=4,
                     browser_download_url=f"https://github.com/{REPO}/releases/download/v{value}/{name}",
                     digest="sha256:"+hashlib.sha256(b"test").hexdigest())
        return dict(tag_name="v"+value, prerelease=False, draft=False, assets=[asset])

    def test_only_new_stable_installer(self):
        new = self.release("999.10.0")
        for excluded in (dict(prerelease=True),dict(draft=True),dict(assets=[])):
            self.assertIsNone(available([new | excluded]))
        self.assertIsNone(available([self.release(VERSION)]))
        self.assertEqual(available([new,self.release("999.9.9")])[0],"v999.10.0")
        for field in ("digest","name","browser_download_url","state"):
            bad = self.release("999.10.0")
            bad["assets"][0][field] = "incorrect"
            self.assertIsNone(available([bad]))

    def test_download(self):
        info = available([self.release("999.10.0")])
        with TemporaryDirectory() as folder, patch.dict("os.environ", LOCALAPPDATA=folder):
            for bad in (b"oops",b"te",b"tests"):
                with patch("updates.fetch", return_value=BytesIO(bad)), self.assertRaises(ValueError):
                    download(info)
            self.assertFalse(list(Path(folder).rglob("*.exe")))
            with patch("updates.fetch", return_value=BytesIO(b"test")):
                self.assertEqual(download(info).read_bytes(),b"test")
