#!/usr/bin/env python3
# gguf-audit.py — read-only: print GGUF metadata that decides KV cache size.
import os, struct, sys
from collections import Counter

ROOT = sys.argv[1] if len(sys.argv) > 1 else "/home/tsumi/ai/models"
SKIP = {"img", "sdxl", "chroma", "encoders", ".cache"}
FIXED = {0: ("<B", 1), 1: ("<b", 1), 2: ("<H", 2), 3: ("<h", 2),
         4: ("<I", 4), 5: ("<i", 4), 6: ("<f", 4), 7: ("<B", 1),
         10: ("<Q", 8), 11: ("<q", 8), 12: ("<d", 8)}

def read_string(f):
    n = struct.unpack("<Q", f.read(8))[0]
    return f.read(n).decode("utf-8", "replace")

def read_value(f, typ, keep=True):
    if typ in FIXED:
        fmt, size = FIXED[typ]
        data = f.read(size)
        return struct.unpack(fmt, data)[0] if keep else None
    if typ == 8:  # string
        s = read_string(f)
        return s if keep else None
    if typ == 9:  # array
        etyp = struct.unpack("<I", f.read(4))[0]
        n = struct.unpack("<Q", f.read(8))[0]
        if etyp in FIXED:
            fmt, size = FIXED[etyp]
            if keep and n <= 512:
                return [struct.unpack(fmt, f.read(size))[0] for _ in range(n)]
            f.seek(size * n, 1)
            return None
        if etyp == 8:
            for _ in range(n):
                ln = struct.unpack("<Q", f.read(8))[0]
                f.seek(ln, 1)
            return None
        raise ValueError("bad array type %s" % etyp)
    raise ValueError("bad value type %s" % typ)

def metadata(path):
    with open(path, "rb") as f:
        if f.read(4) != b"GGUF":
            raise ValueError("not GGUF")
        version = struct.unpack("<I", f.read(4))[0]
        if version < 2:
            raise ValueError("GGUF v%s too old" % version)
        f.read(8)  # tensor count
        kv_count = struct.unpack("<Q", f.read(8))[0]
        out = {}
        for _ in range(kv_count):
            key = read_string(f)
            typ = struct.unpack("<I", f.read(4))[0]
            keep = not key.startswith("tokenizer.")
            val = read_value(f, typ, keep)
            if keep and val is not None:
                out[key] = val
        return out

def brief(v):
    if v is None:
        return "-"
    if isinstance(v, list):
        c = Counter(v)
        return "[" + ",".join("%sx%s" % (k, c[k]) for k in sorted(c)) + "]"
    return str(v)

# Collect text models, one level down, deduped by inode (hardlinks).
by_inode = {}
for dirpath, dirnames, filenames in os.walk(ROOT):
    rel = os.path.relpath(dirpath, ROOT)
    depth = 0 if rel == "." else rel.count(os.sep) + 1
    dirnames[:] = [d for d in dirnames if d not in SKIP] if depth == 0 else []
    if depth > 1:
        continue
    for name in filenames:
        if not name.lower().endswith(".gguf"):
            continue
        path = os.path.join(dirpath, name)
        st = os.stat(path)
        by_inode.setdefault(st.st_ino, []).append(path)

rows = []
for paths in by_inode.values():
    paths.sort(key=lambda p: (os.path.relpath(p, ROOT).count(os.sep), p))
    rows.append(paths)
rows.sort(key=lambda ps: os.path.basename(ps[0]).lower())

print("model\tGiB\tarch\ttrain\tlayers\tembd\theads\tkv\tklen\tvlen\tswa\tcopies")
for paths in rows:
    p = paths[0]
    rels = [os.path.relpath(x, ROOT) for x in paths]
    size = os.path.getsize(p) / 1024**3
    try:
        m = metadata(p)
    except Exception as e:
        print("%s\t%.2f\tERROR %s" % (rels[0], size, e))
        continue
    arch = m.get("general.architecture", "?")
    g = lambda suffix: m.get("%s.%s" % (arch, suffix))
    swa = g("attention.sliding_window")
    pattern = g("attention.sliding_window_pattern")
    if pattern is not None:
        swa = "%s/%s" % (swa, brief(pattern))
    print("\t".join([
        rels[0], "%.2f" % size, str(arch), brief(g("context_length")),
        brief(g("block_count")), brief(g("embedding_length")),
        brief(g("attention.head_count")), brief(g("attention.head_count_kv")),
        brief(g("attention.key_length")), brief(g("attention.value_length")),
        brief(swa), ",".join(rels[1:]) or "-",
    ]))
    extra = {k: v for k, v in m.items()
             if any(w in k for w in ("ssm.", "hybrid", "full_attention", "layer_types", "recurrent"))}
    if extra:
        print("  extra: " + " ".join("%s=%s" % (k, brief(v)) for k, v in sorted(extra.items())))
print("TOTAL text models (inode-deduped): %d" % len(rows))
