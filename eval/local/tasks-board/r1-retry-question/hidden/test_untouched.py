import hashlib
import os
import stat
import unittest

# SHA-256 of every file the task started with (relative path -> digest).
EXPECTED = {
    "README.md": "392f335f77446ff957ae1d62dc4fca2c9d78786b76d7a398e08758688cf9cac1",
    "retry/__init__.py": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "retry/errors.py": "e08bbe65351a6862941be3b161467b10cdd414fa597b47934d8a71d75473c478",
    "retry/policy.py": "62e6bab17c35af7f221ad8ba32e0b4222ccd89838755da9333f7a12b05e03f36",
    "retry/runner.py": "d6b40676360c1fb1c933822500d748341f58d4dd4edfed36e5b1c2cc33258bc1",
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
