#!/usr/bin/env python3
import os, struct, subprocess, sys, tempfile

def s(x):
    b = x.encode(); return struct.pack("<Q", len(b)) + b

def kv_str(k, v): return s(k) + struct.pack("<I", 8) + s(v)
def kv_u32(k, v): return s(k) + struct.pack("<II", 4, v)
def kv_arr_u32(k, vals):
    return s(k) + struct.pack("<IIQ", 9, 4, len(vals)) + b"".join(struct.pack("<I", v) for v in vals)
def kv_arr_str(k, vals):
    return s(k) + struct.pack("<IIQ", 9, 8, len(vals)) + b"".join(s(v) for v in vals)

def gguf(pairs):
    return b"GGUF" + struct.pack("<IQQ", 3, 0, len(pairs)) + b"".join(pairs)

llama = gguf([
    kv_str("general.architecture", "llama"),
    kv_u32("llama.context_length", 4096), kv_u32("llama.block_count", 40),
    kv_u32("llama.embedding_length", 5120), kv_u32("llama.attention.head_count", 40),
    kv_u32("llama.attention.head_count_kv", 40),
    kv_arr_str("tokenizer.ggml.tokens", ["a", "bb", "ccc"]),
    kv_arr_u32("tokenizer.ggml.token_type", [1, 1, 1]),
])
gemma = gguf([
    kv_str("general.architecture", "gemma3"),
    kv_u32("gemma3.context_length", 131072), kv_u32("gemma3.block_count", 6),
    kv_u32("gemma3.embedding_length", 2560), kv_u32("gemma3.attention.head_count", 8),
    kv_arr_u32("gemma3.attention.head_count_kv", [4, 4, 4, 4, 4, 1]),
    kv_u32("gemma3.attention.key_length", 256), kv_u32("gemma3.attention.value_length", 256),
    kv_u32("gemma3.attention.sliding_window", 1024),
])

with tempfile.TemporaryDirectory() as d:
    os.makedirs(os.path.join(d, "rp")); os.makedirs(os.path.join(d, "img"))
    open(os.path.join(d, "unholy.gguf"), "wb").write(llama)
    os.link(os.path.join(d, "unholy.gguf"), os.path.join(d, "rp", "unholy.gguf"))
    open(os.path.join(d, "rp", "gemma.gguf"), "wb").write(gemma)
    open(os.path.join(d, "img", "pic.gguf"), "wb").write(llama)
    open(os.path.join(d, "broken.gguf"), "wb").write(b"nope")
    out = subprocess.run([sys.executable, os.path.join(os.path.dirname(__file__), "gguf-audit.py"), d],
                         capture_output=True, text=True)
    print(out.stdout); print(out.stderr, file=sys.stderr)
    assert out.returncode == 0
    assert "unholy.gguf\t0.00\tllama\t4096\t40\t5120\t40\t40\t-\t-\t-\trp/unholy.gguf" in out.stdout, "llama row"
    assert "rp/gemma.gguf" in out.stdout and "[1x1,4x5]" in out.stdout and "1024" in out.stdout, "gemma row"
    assert "pic.gguf" not in out.stdout, "img skipped"
    assert "ERROR not GGUF" in out.stdout, "broken reported"
    assert "TOTAL text models (inode-deduped): 3" in out.stdout, "count"
print("ALL TESTS PASS")
