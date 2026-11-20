"""Owner-directory wrapped key provider for isolated synthetic custody tests."""

from contextlib import closing
import os
from pathlib import Path
import re
from secrets import token_bytes
import stat
from tempfile import NamedTemporaryFile

from jarvos.application.ontology.key_custody import KeyMaterial

from .crypto import decrypt_bytes, encrypt_bytes
from .ontology_codec import decode, encode


def validate_material(material, dataset, generation):
    if (not isinstance(material, KeyMaterial) or material.dataset != dataset or material.generation != generation
            or type(generation) is not int or generation < 1
            or any(type(key) is not bytes or len(key) != 32
                   for key in (material.encryption_key, material.index_key))
            or material.encryption_key == material.index_key):
        raise OSError("Ontology custody unavailable")
    return material


def _crypt_key(key):
    if type(key) is not bytes or len(key) != 32:
        raise OSError("Ontology custody unavailable")
    return key


def _wrap(material, key, purpose):
    return encrypt_bytes(_crypt_key(key), encode((
        purpose, material.dataset, material.generation, material.encryption_key.hex(), material.index_key.hex(),
    )))


def _unwrap(dataset, generation, payload, key, purpose):
    try:
        label, owner, number, encryption, index = decode(decrypt_bytes(_crypt_key(key), payload))
        if label != purpose:
            raise ValueError("Wrong custody domain")
        return validate_material(KeyMaterial(owner, number, bytes.fromhex(encryption), bytes.fromhex(index)),
                                 dataset, generation)
    except Exception:
        raise OSError("Ontology custody unavailable") from None


class SyntheticFileKeyProvider:
    """The wrapping key and this directory must be supplied independently of SQLite."""

    def __init__(self, directory: Path, wrapping_key):
        self.directory = Path(directory).absolute()
        self.wrapping_key = wrapping_key

    def _path(self, dataset, generation):
        info = self.directory.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077
                or self.directory.resolve() != self.directory
                or not re.fullmatch(r"[0-9a-f]{32}", dataset)
                or type(generation) is not int or not 0 < generation < 2**63):
            raise OSError("Ontology custody unavailable")
        return self.directory / f"{dataset}.{generation}.wrapped"

    def load(self, dataset, generation):
        path = self._path(dataset, generation)
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with closing(os.fdopen(fd, "rb")) as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or info.st_mode & 0o077 or info.st_nlink != 1 or not 0 < info.st_size <= 4096):
                raise OSError("Ontology custody unavailable")
            return _unwrap(dataset, generation, stream.read(4097), self.wrapping_key(), "ontology-wrap-v1")

    def _publish(self, material):
        path = self._path(material.dataset, material.generation)
        payload = _wrap(material, self.wrapping_key(), "ontology-wrap-v1")
        with NamedTemporaryFile(dir=self.directory) as staged:
            staged.write(payload)
            staged.flush()
            os.fsync(staged.fileno())
            os.link(staged.name, path)
        directory = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)

    def provision(self, dataset):
        material = KeyMaterial(dataset, 1, token_bytes(32), token_bytes(32))
        self._publish(material)
        return material

    def stage_rotation(self, current):
        if self.load(current.dataset, current.generation) != current:
            raise OSError("Ontology custody unavailable")
        generation = current.generation + 1
        try:
            material = self.load(current.dataset, generation)
        except FileNotFoundError:
            material = KeyMaterial(current.dataset, generation, token_bytes(32), current.index_key)
            self._publish(material)
        if material.index_key != current.index_key or material.encryption_key == current.encryption_key:
            raise OSError("Invalid ontology rotation generation")
        return material

    def recovery_capsule(self, dataset, generation, recovery_key):
        return _wrap(self.load(dataset, generation), recovery_key, "ontology-recovery-v1")

    def recover(self, dataset, generation, capsule, recovery_key, verify):
        material = _unwrap(dataset, generation, capsule, recovery_key, "ontology-recovery-v1")
        verify(material)
        try:
            self._publish(material)
        except FileExistsError:
            if self.load(dataset, generation) != material:
                raise OSError("Conflicting ontology key material") from None
