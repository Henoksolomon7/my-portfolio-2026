from pathlib import Path
p = Path("auth.py")
s = p.read_text(encoding="utf-8")
s = s.replace('redirect("/admin" if user.role', 'redirect("/superadmin" if user.role')
s = s.replace('[("Platform admin", "/admin")]', '[("Super Admin", "/superadmin"), ("Original site editor", "/admin")]')
p.write_text(s, encoding="utf-8")
print("fixed" if "/superadmin" in s else "pattern not found")
