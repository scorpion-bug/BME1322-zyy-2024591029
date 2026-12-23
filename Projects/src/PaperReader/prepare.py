"""Download and verify the recorded open access corpus and model."""
import csv, hashlib, shutil, subprocess, urllib.request
from pathlib import Path
root = Path(__file__).resolve().parent
def fetch(url, path, expected):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        temp = path.with_suffix(path.suffix + ".part")
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent":"PaperReader course reproduction"}), timeout=120) as response, temp.open("wb") as out:
            shutil.copyfileobj(response, out)
        if hashlib.sha256(temp.read_bytes()).hexdigest() != expected:
            raise ValueError(f"SHA256 mismatch: {path.name}")
        temp.replace(path)
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError(f"SHA256 mismatch: {path.name}")
    print("PASS", path.name)
with (root / "papers.csv").open(encoding="utf-8-sig", newline="") as f:
    for row in csv.DictReader(f):
        fetch(row["pdf_url"], root / "课程论文" / row["filename"], row["sha256"])
origin = "https://huggingface.co/Xenova/multilingual-e5-small/resolve/761b726dd34fb83930e26aab4e9ac3899aa1fa78/"
for remote, local, digest in [
    ("onnx/model_quantized.onnx", "model_quantized.onnx", "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193"),
    ("tokenizer.json", "tokenizer.json", "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39")
]:
    fetch(origin + remote, root / "semantic" / local, digest)
node = shutil.which("node.exe")
if not node:
    raise SystemExit("Install Node.js 24.17.0 x64 and add it to PATH.")
print(subprocess.check_output([node,"-v"],text=True).strip())
shutil.copyfile(node, root / "experiments" / "node.exe")
