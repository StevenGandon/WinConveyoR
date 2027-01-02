from glob import glob
from gzip import GzipFile
from hashlib import md5, sha256
from os import mkdir, walk
from os.path import basename, getsize, isdir, join
from tarfile import TarFile, TarInfo

from ..common import hash_file
from ..wizard import PackageWizard
from .package_info import PackageInfo


def _normalize(info: TarInfo) -> TarInfo:
    info.mtime = 0
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    return (info)

class _Counter:
    """what TarFile writes, on its way to the compression"""

    def __init__(self, fileobj, total: int, on_progress):
        self.fileobj = fileobj
        self.total = total
        self.on_progress = on_progress
        self.done = 0

    def write(self, data) -> int:
        self.done += len(data)
        self.on_progress(self.done, self.total)
        return (self.fileobj.write(data))

    def tell(self) -> int:
        return (self.fileobj.tell())

def _directory_size(directory: str) -> int:
    return (sum(getsize(join(parent, item)) for parent, _, files in walk(directory) for item in files))

def pack_directory(directory: str, output_path: str, level: int = 6, on_progress = None):
    """Same input, same archive: no build date, owner or directory order inside.
    on_progress(done, total) follows the bytes read."""
    with open(output_path, "wb") as fp:
        with GzipFile(filename="", mode="wb", compresslevel=level, fileobj=fp, mtime=0) as gz:
            content = _Counter(gz, _directory_size(directory), on_progress) if on_progress else gz
            with TarFile(fileobj=content, mode="w") as tar:
                for path in sorted(glob(join(directory, "*"), include_hidden=True)):
                    tar.add(path, basename(path), filter=_normalize)

class PackageBuilder:
    def __init__(self, asset_path, pkg_info, temp_dir = "./temp"):
        self.asset_path = asset_path
        self.pkg_info: PackageInfo = pkg_info
        self.temp_dir = temp_dir
        self.hashs = {}
        self.hash = ""

        self.wizard = PackageWizard()

        if (not isdir(self.temp_dir)):
            mkdir(self.temp_dir)

        self._generate_hashs()
        self._generate_global_hash()

        if (not isdir(join(self.temp_dir, self.hash))):
            mkdir(join(self.temp_dir, self.hash))

    def _generate_global_hash(self):
        computed = sha256()

        for item in sorted(self.hashs.keys()):
            computed.update(self.hashs[item]["sha256"].encode())
        self.hash = computed.hexdigest()

    def _generate_hashs(self):
        for parent, _, files in walk(self.asset_path):
            for item in files:
                full_path = join(parent, item)
                self.hashs[full_path.replace('\\', '/').replace(self.asset_path.replace('\\', '/'), '').lstrip('/')] = {
                    "sha256": hash_file(full_path),
                    "md5": hash_file(full_path, md5),
                }

    def pack_assets(self, output_path: str, on_progress = None):
        pack_directory(self.asset_path, output_path, on_progress=on_progress)

    def pack_package(self, output_path: str):
        pack_directory(join(self.temp_dir, self.hash), output_path, 1) # package.tar.gz is already compressed

    def generate_package(self, on_progress = None) -> tuple:
        """returns the paths of the archive and of its infos_ file"""
        info = self.pkg_info
        name = f"{info.name}_{info.architecture}_{info.machine}_{info.version.replace('.', '-')}"
        archive, infos = join(self.temp_dir, f"{name}.tar.gz"), join(self.temp_dir, f"infos_{name}")

        self.pkg_info.generate_json(infos)

        self.pack_assets(join(self.temp_dir, self.hash , "package.tar.gz"), on_progress)

        self.wizard.write(join(self.temp_dir, self.hash, ".WIZARD"))

        with open(join(self.temp_dir, self.hash, ".PACK"), "wb+") as fp:
            content = bytearray()
            byte_order = "big"

            content.extend(b"\xff\x45\x87\x90")
            content.extend(len(self.hashs).to_bytes(8, byte_order))

            for item in sorted(self.hashs):
                encoded = item.encode()

                content.extend(len(encoded).to_bytes(8, byte_order))
                content.extend(encoded)
                content.extend(int(self.hashs[item]["sha256"], 16).to_bytes(32, byte_order))
                content.extend(int(self.hashs[item]["md5"], 16).to_bytes(16, byte_order))

            fp.write(bytes(content))

        self.pack_package(archive)
        return (archive, infos)
