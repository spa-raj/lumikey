import sys, os, glob
d = sys.argv[1]
print("# Lumikey VM test report\n")
for f in sorted(glob.glob(os.path.join(d, "*.log"))):
    if f.endswith(".console.log"):
        continue
    name = os.path.basename(f)[:-4]
    lines = open(f, errors="replace").read().splitlines()
    print(f"## {name}\n")
    if lines and lines[0].startswith("SKIPPED"):
        print(lines[0] + "\n"); continue
    info = [l.split("|", 2)[1:] for l in lines if l.startswith("LOG|")]
    for k, v in info:
        print(f"{k}: {v}  ")
    res = [l.split("|", 3)[1:] for l in lines if l.startswith("RESULT|")]
    print("\n| test | result | note |\n|---|---|---|")
    for t, s, n in res:
        print(f"| {t} | {s} | {n} |")
    fails = [t for t, s, _ in res if s == "FAIL"]
    derived = os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "setup", name + ".sh"))
    if derived and not any(t == "derivative_setup" and s == "PASS" for t, s, _ in res):
        print("\n**Not verified: this distribution's own packages were never set up, so these results are not evidence for it.**")
    if not any(l == "ALLDONE" for l in lines):
        print("\n**Tests did not finish (VM timed out or crashed).**")
    for t in fails:
        out = [l.split("|", 2)[2] for l in lines if l.startswith(f"OUT|{t}|")]
        print(f"\n### {t} output\n```\n" + "\n".join(out[-20:]) + "\n```")
    if os.path.exists(os.path.join(d, name + ".png")):
        print(f"\nScreenshot: {name}.png")
    print()
