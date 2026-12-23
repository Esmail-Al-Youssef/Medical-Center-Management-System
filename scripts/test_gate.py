"""سجل نجاح الاختبارات الشاملة وبصمة المشروع (يستخدمه run_all.bat / run_all.sh).

    python scripts/test_gate.py status            # يطبع السطر الأول: NONE | SAME | CHANGED ثم رسائل للعرض
    python scripts/test_gate.py record <strict|compat> <log>   # يسجّل نجاح مجموعة من مخرجات manage.py test (لا يسجّل الفشل/المتخطى/صفر اختبار أبداً)

السجل في .runtime/test_gate.json ولا يحوي أسراراً. نتيجة أي نسخة لا تُعرض كأنها نتيجة نسخة مختلفة.
"""
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RECORD = ROOT / ".runtime" / "test_gate.json"
SKIP_DIRS = {"venv", ".runtime", "__pycache__", ".git", "media", "staticfiles", "backups", "node_modules", ".venv"}
EXTS = {".py", ".html", ".po", ".txt", ".json", ".ps1", ".bat", ".sh", ".yml", ".yaml", ".js", ".css", ".md", ".toml", ".ini", ".cfg"}


def _files():
    for path in sorted(ROOT.rglob("*")):
        rel = path.relative_to(ROOT)
        if any(part in SKIP_DIRS for part in rel.parts) or not path.is_file():
            continue
        if path.name.startswith(".env") and path.name != ".env.example":
            continue
        if path.suffix.lower() in EXTS:
            yield rel, path


def fingerprint():
    parts = {"code": hashlib.sha256(), "migrations": hashlib.sha256(), "deps": hashlib.sha256()}
    for rel, path in _files():
        key = "deps" if rel.name.startswith("requirements") else "migrations" if "migrations" in rel.parts else "code"
        data = path.read_bytes().replace(b"\r\n", b"\n")
        for bucket in (parts[key], parts["code"]) if key != "code" else (parts["code"],):
            bucket.update(str(rel).encode() + b"\0" + data + b"\0")
    return {k: v.hexdigest() for k, v in parts.items()}


GROUPS = ("strict", "compat")  # كلاهما إلزامي؛ لكل مجموعة سجلها المنفصل


def _load():
    if not RECORD.exists():
        return None
    try:
        rec = json.loads(RECORD.read_text(encoding="utf-8"))
        if not isinstance(rec.get("groups"), dict):
            return None
        return rec
    except Exception:
        return None


def status():
    rec = _load()
    if rec is None or any(rec["groups"].get(g, {}).get("state") != "PASSED" for g in GROUPS):
        print("NONE")
        print("لا يوجد سجل نجاح كامل لمجموعتي الاختبارات (الآمنة strict والتوافق compat): ستُشغَّل كلتاهما (إلزامي أول مرة).")
        return
    now = fingerprint()
    same = all(rec["groups"][g]["fingerprint"]["code"] == now["code"] for g in GROUPS)
    print("SAME" if same else "CHANGED")
    for g in GROUPS:
        r = rec["groups"][g]
        print(f"[{g}] آخر نجاح: {r['date']} | ناجح {r['passed']} | فاشل {r['failed']} | متخطى {r['skipped']}")
    if same:
        print("اختُبرت هذه النسخة نفسها من الملفات بنجاح في المجموعتين.")
    else:
        changed = [n for n in ("migrations", "deps") if any(rec["groups"][g]["fingerprint"][n] != now[n] for g in GROUPS)]
        print("تحذير: تغيّر الكود/الملفات منذ آخر اختبار ناجح؛ النتيجة السابقة تخص نسخة أخرى (يمكنك المتابعة بـ Enter على مسؤوليتك).")
        if changed:
            print("   تغيّر أيضاً: " + "، ".join({"migrations": "Migrations", "deps": "التبعيات"}[c] for c in changed))


def _read_log(path):
    """يقرأ سجل الاختبار أياً كان ترميزه (UTF-8 أو UTF-16 كما يكتبه Tee-Object في PowerShell 5.1)."""
    data = Path(path).read_bytes()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = data.decode("utf-16", errors="replace")
    elif data.count(b"\x00") > len(data) // 4:
        text = data.decode("utf-16-le", errors="replace")
    else:
        text = data.decode("utf-8-sig", errors="replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def record(group, log_path):
    """يسجّل نجاح مجموعة واحدة فقط إن: نُفّذ ≥1 اختبار، OK صريح، بلا فشل، وبلا أي اختبار متخطى (كل الاختبارات إلزامية)."""
    if group not in GROUPS:
        sys.exit("مجموعة غير معروفة: " + group)
    text = _read_log(log_path)
    ran = re.search(r"^Ran (\d+) tests?", text, re.M)
    total = int(ran.group(1)) if ran else 0
    skipped_match = re.search(r"^OK \(.*skipped=(\d+)", text, re.M)
    skipped = int(skipped_match.group(1)) if skipped_match else 0
    if total == 0 or re.search(r"^FAILED", text, re.M) or not re.search(r"^OK", text, re.M):
        print(f"لم يُسجَّل نجاح المجموعة {group}: لا اختبارات منفّذة أو توجد إخفاقات.")
        sys.exit(1)
    if skipped:
        print(f"لم يُسجَّل نجاح المجموعة {group}: يوجد {skipped} اختبار متخطى والاختبارات إلزامية.")
        sys.exit(1)
    rec = _load() or {"groups": {}}
    rec["groups"][group] = {
        "state": "PASSED",
        "date": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "total": total, "passed": total, "failed": 0, "skipped": 0,
        "fingerprint": fingerprint(),
    }
    RECORD.parent.mkdir(exist_ok=True)
    RECORD.write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"سُجّل نجاح المجموعة {group}: {total} اختبار.")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "status":
        status()
    elif cmd == "record" and len(sys.argv) > 3:
        record(sys.argv[2], sys.argv[3])
    else:
        sys.exit("usage: test_gate.py status | record <strict|compat> <log>")
