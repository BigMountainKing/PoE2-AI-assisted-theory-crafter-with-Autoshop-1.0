"""Check Git's index before sharing. This is an extra review aid, not a guarantee."""
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent
ALLOWED_XML = {"guide/progression.xml", "examples/spark.xml", "examples/slam.xml", "examples/bow.xml",
               "examples/minions.xml"}
SENSITIVE = {
    "local home path": r"(?i)(?:[A-Z]:[\\/]+Users[\\/]+|/(?:home|Users)/)[^/\s\\]+",
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "access credential": r"(?i)(?:\b(?:gh[pousr]_|github_pat_)[a-z0-9_]{20,}|Bearer\s+[a-z0-9._\-]{20,}|(?:POESESSID|lastRefreshToken|lastToken)\s*=\s*['\"]?[a-z0-9._\-]{10,})",
    "PoB identity": r"(?i)\b(?:lastCharacterHash|lastAccountHash|lastAccountName|lastAccountRealm)\s*=\s*['\"][^'\"]+",
    "embedded build or long opaque string": r"[a-zA-Z0-9_\-/+=]{950,}",
}


def git(*args):
    return subprocess.check_output(["git", *args],cwd=ROOT)


def audit():
    records = git("ls-files","--stage","-z").decode().rstrip("\0").split("\0")
    if not records[0]:
        raise ValueError("No files in the index.")
    problems = []
    total = 0
    for record in records:
        header, name = record.split("\t",1)
        mode, oid, stage = header.split()
        path = PurePosixPath(name)
        if (mode not in ("100644","100755") or stage!="0"
                or {"work","vendor","builds","cache","__pycache__"}.intersection(name.lower().split("/"))
                or path.name.lower() in ("settings.xml","poe_api_response.json")
                or path.name.lower().startswith(".env")
                or path.suffix.lower() in (".exe",".dll",".zip",".bundle",".build",".pob",".log",".pem",".key")):
            problems.append((name,"private path, binary or unreviewed file type"))
            continue
        data = git("cat-file","blob",oid)
        total += len(data)
        try:
            text=data.decode("utf-8-sig")
        except UnicodeError:
            problems.append((name,"unexpected binary"))
            continue
        if len(data)>512*1024:
            problems.append((name,"over 512 KiB"))
        for label,pattern in SENSITIVE.items():
            if re.search(pattern,text):
                problems.append((name,label))
        if path.suffix.lower()==".xml":
            if name not in ALLOWED_XML:
                problems.append((name,"unreviewed XML export"))
            elif ET.fromstring(data).find("Import") is not None:
                problems.append((name,"import metadata"))
    for name, label in problems:
        print(f"Review {name} ({label})",file=sys.stderr)
    print(f"Checked {len(records)} indexed files, {total:,} bytes. {len(problems)} findings.")
    return int(bool(problems))


if __name__=="__main__":
    sys.exit(audit())
