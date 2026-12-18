from pathlib import Path
p = Path("app.py")
s = p.read_text(encoding="utf-8")
if "pool_pre_ping" in s:
    print("already fixed")
else:
    anchor = 'RATELIMIT_STORAGE_URI=os.getenv("RATELIMIT_STORAGE_URI", "memory://"),'
    if s.count(anchor) != 1:
        print("anchor not found")
    else:
        s = s.replace(anchor, anchor + '\n    SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True, "pool_recycle": 280},')
        p.write_text(s, encoding="utf-8")
        print("fixed")
