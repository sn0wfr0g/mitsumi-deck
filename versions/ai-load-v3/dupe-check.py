#!/usr/bin/env python3
# Read-only: hash only same-size, different-inode files under ai/models.
import hashlib, os, sys
from collections import defaultdict

root = sys.argv[1] if len(sys.argv) > 1 else "/home/tsumi/ai/models"
by_size = defaultdict(dict)  # size -> inode -> [paths]
for dirpath, dirnames, filenames in os.walk(root):
    dirnames[:] = [d for d in dirnames if d != ".cache"]
    for name in filenames:
        p = os.path.join(dirpath, name)
        st = os.stat(p)
        if st.st_size > 1024 * 1024:
            by_size[st.st_size].setdefault(st.st_ino, []).append(os.path.relpath(p, root))

found = 0
for size, inodes in sorted(by_size.items(), reverse=True):
    if len(inodes) < 2:
        continue
    print("same size %.2f GiB: %s" % (size / 1024**3,
          " | ".join(", ".join(v) for v in inodes.values())))
    hashes = defaultdict(list)
    for paths in inodes.values():
        h = hashlib.sha256()
        with open(os.path.join(root, paths[0]), "rb") as f:
            for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
                h.update(chunk)
        hashes[h.hexdigest()].append(paths)
    for digest, groups in hashes.items():
        if len(groups) > 1:
            found += 1
            print("  IDENTICAL %s: %s" % (digest[:12],
                  " | ".join(", ".join(g) for g in groups)))
        else:
            print("  different: %s" % ", ".join(groups[0]))
print("identical different-inode groups: %d" % found)
