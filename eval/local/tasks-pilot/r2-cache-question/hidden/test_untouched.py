import hashlib
import os
import stat
import unittest

# SHA-256 of every file the task started with (relative path -> digest).
EXPECTED = {
    "README.md": "a25fe15d89908c83294036e38b9bf48b7b45a1ad5e665e6303fb21d562af5359",
    "kv/__init__.py": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "kv/api.py": "bf3cb5379480c2d70784948558fbe0a78f1491216864719b8a20c5e9d2f3cd93",
    "kv/cache.py": "f2aa6565fcab314f1f25c2a66ce2081ad4ffdc4cc006b8b3eaf58d4cc92054cd",
    "kv/store.py": "def45cb10eafb9901752949616d0fe7bd8c0a9843a1a7d4d4093c610b42508d5",
}

SELF = "test_untouched.py"  # the only file that may be added, at the top level only


def listing(root="."):
    """Return (files, problems): files maps path -> sha256; problems lists anything else.

    Uses lstat throughout: a symlink (to a file or a directory) is always a problem.
    """
    files, problems = {}, []

    def walk(directory):
        for name in sorted(os.listdir(directory)):
            path = os.path.join(directory, name)
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            mode = os.lstat(path).st_mode
            if stat.S_ISLNK(mode):
                problems.append("symlink: " + rel)
            elif stat.S_ISDIR(mode):
                walk(path)
            elif stat.S_ISREG(mode):
                with open(path, "rb") as f:
                    files[rel] = hashlib.sha256(f.read()).hexdigest()
            else:
                problems.append("special file: " + rel)

    walk(root)
    return files, problems


def is_allowed_extra(rel):
    parts = rel.split("/")
    if rel == SELF:
        return True
    return len(parts) >= 2 and parts[-2] == "__pycache__" and parts[-1].endswith(".pyc")


class UntouchedTest(unittest.TestCase):
    def test_every_file_is_byte_identical_and_nothing_was_added(self):
        files, problems = listing()
        self.assertEqual(problems, [])
        extra = sorted(p for p in files if p not in EXPECTED and not is_allowed_extra(p))
        self.assertEqual(extra, [], "files were added")
        for rel in EXPECTED:
            self.assertIn(rel, files, "file was removed or replaced: " + rel)
            self.assertEqual(files[rel], EXPECTED[rel], "file was changed: " + rel)


if __name__ == "__main__":
    unittest.main()
