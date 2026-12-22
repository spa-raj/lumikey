"""Build the mobile-friendly Lumikey VM test page from ~/lumikey-vmtests/results.

    python3 make_page.py RESULTS_DIR OUT.html [--running NAME] [--updated "text"]
"""
import base64, html, io, os, sys

DISTROS = [("ubuntu-26.04", "Ubuntu 26.04 LTS"), ("ubuntu-24.04", "Ubuntu 24.04 LTS"),
           ("debian-13", "Debian 13 (trixie)"), ("debian-12", "Debian 12 (bookworm)"),
           ("debian-sid", "Debian sid (unstable)"),
           ("arch", "Arch Linux"), ("fedora-45", "Fedora 45"), ("opensuse-tw", "openSUSE Tumbleweed"),
           ("mint-22.3", "Linux Mint 22.3"), ("mint-27", "Linux Mint 27"),
           ("lmde-7", "Linux Mint Debian Edition 7"),
           ("pop-24.04", "Pop!_OS 24.04"), ("pop-26.04", "Pop!_OS 26.04"),
           ("zorin-18", "Zorin OS 18"), ("elementary-8", "elementary OS 8.1"), ("kde-neon", "KDE neon"),
           ("steamos-sim", "SteamOS (stand-in)"), ("nix-flake", "NixOS / Nix"),
           ("fedora-atomic", "Bazzite / Fedora Atomic (stand-in)")]
TESTS = {
    "apt_update": "Package lists update", "pm_refresh": "Package lists update",
    "build_pkg": "Build the package from source", "install_pkg": "Install the package",
    "namcap_lint": "namcap package check", "rpmlint_check": "rpmlint package check",
    "service_enabled_globally": "Service turned on for all users",
    "service_running_after_install": "Service running right after install",
    "usr_readonly": "/usr is read-only", "gui_deps": "Layer a virtual screen for the app test",
    "uninstall_pkg": "rpm-ostree uninstall", "removed_in_next_deployment": "Gone from the next boot",
    "install_nix": "Install Nix", "nix_build": "Build with Nix (runs the unit tests)",
    "module_eval": "NixOS module sets everything", "nix_flake_check": "nix flake check",
    "unit_file": "User service file is valid", "native_app": "Native app opens", "removal": "Removed cleanly",
    "readonly_usr": "/usr is read-only (like SteamOS)", "install_script": "install.sh into the home folder",
    "uninstall_script": "uninstall.sh removes everything", "usr_still_readonly": "/usr never written to",
    "derivative_setup": "Switch to the distribution's own packages",
    "tests_stopped": "Remaining tests", "download_deb": "Download the .deb",
    "install_deb": "Install the .deb with apt", "files": "Installed files in place",
    "cli_version": "lumikey --version", "cli_list_keys": "lumikey list-keys",
    "udev_rule": "udev rule is valid", "unit_verify": "systemd unit is valid",
    "uinput": "uinput (macro keys) available", "service_start": "Background service starts",
    "service_logs": "Service log", "cli_status": "lumikey status",
    "deps_for_source": "Install GTK/libadwaita deps", "clone": "Clone the repo",
    "unit_tests": "Unit tests", "sim_status": "Simulated keyboard: status",
    "sim_static": "Simulated: static colour", "sim_keys": "Simulated: per-key colours",
    "sim_effect": "Simulated: wave effect", "sim_brightness": "Simulated: brightness",
    "sim_profiles": "Simulated: profiles", "sim_off": "Simulated: lights off",
    "gui_screenshot": "App opens (screenshot)", "sim_daemon_log": "Simulated service log",
    "build_deb": "Build .deb from source", "web_panel": "Browser panel is served",
    "ui_fallback": "lumikey ui opens the browser panel", "purge": "Uninstall cleanly",
}
# Stand-ins for Ubuntu-based distributions: they only count once their setup passed.
DERIVED = {"mint-22.3", "mint-27", "pop-24.04", "pop-26.04", "zorin-18", "elementary-8", "lmde-7", "kde-neon"}
# Markers that explain a stop rather than test something; shown, but not scored.
NOT_SCORED = {"tests_stopped"}
PLANNED = ["install_deb", "files", "cli_version", "udev_rule", "uinput", "service_start", "web_panel",
           "unit_tests", "sim_static", "sim_effect", "gui_screenshot", "build_deb", "purge"]
e = html.escape


def load(d, name):
    p = os.path.join(d, name + ".log")
    if not os.path.exists(p):
        return None
    lines = open(p, errors="replace").read().splitlines()
    r = {"lines": lines, "done": "ALLDONE" in lines, "info": {}, "res": [], "out": {}}
    if lines and lines[0].startswith("SKIPPED"):
        r["skipped"] = lines[0][8:]
        return r
    for l in lines:
        parts = l.split("|")
        if parts[0] == "LOG" and len(parts) >= 3:
            r["info"][parts[1]] = "|".join(parts[2:])
        elif parts[0] == "RESULT" and len(parts) >= 3:
            r["res"].append((parts[1], parts[2], "|".join(parts[3:])))
        elif parts[0] == "OUT" and len(parts) >= 3:
            r["out"].setdefault(parts[1], []).append("|".join(parts[2:]))
    png = os.path.join(d, name + ".png")
    b64 = "".join(l[4:].split("OUT|")[0] for l in lines if l.startswith("PNG|"))
    if b64:
        try:
            open(png, "wb").write(base64.b64decode(b64))
        except Exception:
            pass
    if os.path.exists(png) and os.path.getsize(png) > 1000:
        try:
            from PIL import Image
            im = Image.open(png).convert("RGB")
            im.thumbnail((900, 900))
            b = io.BytesIO(); im.save(b, "JPEG", quality=78)
            r["shot"] = "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()
        except Exception:
            r["shot"] = "data:image/png;base64," + base64.b64encode(open(png, "rb").read()).decode()
    return r


def state(r, name, running):
    if r is None:
        return ("running", "Running now") if name == running else ("queued", "Queued")
    if "skipped" in r:
        return "skip", "Skipped"
    if not r["done"]:
        return ("running", "Running now") if name == running else ("fail", "Didn't finish")
    fails = [t for t, s, _ in r["res"] if s == "FAIL" and t not in NOT_SCORED]
    if name in DERIVED and not any(t == "derivative_setup" and s == "PASS" for t, s, _ in r["res"]):
        return "fail", "Setup not verified"
    if any(t in ("install_deb", "download_deb", "install_pkg", "build_pkg") for t in fails):
        return "fail", "Doesn't install"
    return ("fail", f"{len(fails)} failed") if fails else ("pass", "All passed")


def main():
    d, out = sys.argv[1], sys.argv[2]
    running = sys.argv[sys.argv.index("--running") + 1] if "--running" in sys.argv else None
    updated = sys.argv[sys.argv.index("--updated") + 1] if "--updated" in sys.argv else ""
    only = sys.argv[sys.argv.index("--only") + 1].split(",") if "--only" in sys.argv else None
    unknown = set(only or []) - {n for n, _ in DISTROS}
    if unknown:
        raise SystemExit(f"unknown distribution in --only: {', '.join(sorted(unknown))}")
    distros = [x for x in DISTROS if not only or x[0] in only]
    rows, cards = [], []
    counts = {"pass": 0, "fail": 0, "skip": 0, "queued": 0, "running": 0}
    for name, label in distros:
        r = load(d, name)
        st, txt = state(r, name, running)
        counts[st] += 1
        res = r["res"] if r and "res" in r else []
        n_pass = sum(s == "PASS" for t, s, _ in res if t not in NOT_SCORED)
        n_tot = sum(s in ("PASS", "FAIL") for t, s, _ in res if t not in NOT_SCORED)
        pct = round(100 * n_pass / n_tot) if n_tot else 0
        score = f"{n_pass}/{n_tot}" if n_tot else "–"
        rows.append(f'<a class="row {st}" href="#{name}"><span class="dot"></span>'
                    f'<span class="nm">{e(label)}</span><span class="st">{e(txt)}</span>'
                    f'<span class="sc">{score}</span><span class="bar"><i style="width:{pct}%"></i></span></a>')
        # detail card
        body = []
        if r is None:
            body.append('<p class="muted">Waiting its turn.</p>' if name != running else
                        '<p class="muted">Tests are running in its VM now.</p>')
        elif "skipped" in r:
            body.append(f'<p class="muted">Skipped: {e(r["skipped"])}</p>')
        else:
            info = r["info"]
            facts = [("Python", info.get("python", "")),
                     ("libadwaita", info.get("pkg_libadwaita-1-0", info.get("pkg_libadwaita", info.get("libadwaita_candidate", "")))),
                     ("GTK 4", info.get("pkg_libgtk-4-1", info.get("pkg_gtk4", info.get("gtk4_candidate", "")))),
                     ("systemd", info.get("pkg_systemd", info.get("systemd", ""))), ("Kernel", info.get("kernel", ""))]
            body.append('<dl>' + "".join(f"<div><dt>{k}</dt><dd>{e(v or '–')}</dd></div>" for k, v in facts) + "</dl>")
            trs = []
            for t, s, note in res:
                if t in ("service_logs", "sim_daemon_log"):
                    continue
                trs.append(f'<li class="t {s.lower()}"><b>{e(s)}</b><span>{e(TESTS.get(t, t))}'
                           f'{"<small>" + e(note) + "</small>" if note else ""}</span></li>')
            body.append('<ul class="tests">' + "".join(trs) + "</ul>")
            for t, s, _ in res:
                if s == "FAIL" and r["out"].get(t):
                    body.append(f'<details><summary>Output: {e(TESTS.get(t, t))}</summary>'
                                f'<pre>{e(chr(10).join(r["out"][t][-20:]))}</pre></details>')
            if r.get("shot"):
                body.append(f'<figure><img src="{r["shot"]}" alt="Lumikey window on {e(label)}">'
                            f'<figcaption>The app on {e(label)}, simulated keyboard</figcaption></figure>')
            if not r["done"] and name != running:
                body.append('<p class="alert">The VM stopped before the last test (timeout or crash).</p>')
        cards.append(f'<section class="card {st}" id="{name}"><h3><span class="dot"></span>{e(label)}'
                     f'<em>{e(txt)}</em></h3>{"".join(body)}</section>')

    finished = counts["pass"] + counts["fail"] + counts["skip"]
    if finished == 0 and counts["running"]:
        title = "Tests are running"
        lede = f"{len(distros)} systems, one VM at a time."
    elif finished == 0:
        title = "Tests haven't started yet"
        lede = f"{len(distros)} systems, one VM at a time."
    elif counts["queued"] or counts["running"]:
        title = f"{finished} of {len(distros)} systems tested so far"
        lede = f'{counts["pass"]} passed everything, {counts["fail"]} had failures.'
    else:
        title = f'Lumikey works on {counts["pass"]} of {len(distros)} systems'
        lede = "All runs finished." if not counts["fail"] else \
            f'{counts["fail"]} need a look, details below.'
    page = TEMPLATE.replace("{TITLE}", e(title)).replace("{LEDE}", e(lede)) \
        .replace("{ROWS}", "".join(rows)).replace("{CARDS}", "".join(cards)) \
        .replace("{UPDATED}", e(updated)).replace("{PLAN}", '<ul class="plan">' + "".join(f"<li>{e(TESTS[t])}</li>" for t in PLANNED) + "</ul>")
    open(out, "w").write(page)


TEMPLATE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Lumikey test results</title>
<meta name="claude:search" content="A phone-friendly report of automated tests for the Lumikey Linux keyboard app, run in virtual machines on several Ubuntu and Debian versions. Each system shows pass or fail, a progress bar, the individual test results and a screenshot of the app. Like a CI build status board.">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@62..125,400..900&display=swap" rel="stylesheet">
<style>
:root{color-scheme:light dark;--bg:light-dark(#fff,#0e0e0e);--ink:light-dark(#111,#f2f2f2);--mut:light-dark(#6b6b6b,#9a9a9a);--line:light-dark(#e6e6e6,#262626);--red:#e4002b;--ok:light-dark(#0a7d3c,#3ccf7a);--wait:light-dark(#b8b8b8,#4a4a4a);--run:light-dark(#111,#f2f2f2)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 Archivo,system-ui,sans-serif;overflow-x:clip}
main{max-width:760px;margin:0 auto;padding:max(20px,env(safe-area-inset-top)) 18px 48px}
@media (prefers-reduced-motion:reduce){*,*::before,*::after{animation:none!important;transition:none!important}}
.pass{--c:var(--ok)}.fail{--c:var(--red)}.skip,.queued{--c:var(--wait)}.running{--c:var(--run)}
.dot{width:12px;height:12px;border-radius:50%;background:var(--c);flex:none;display:inline-block}
.running .dot{animation:pulse 1.2s ease-in-out infinite}@keyframes pulse{50%{opacity:.25}}
</style></head><body><main>
<style>
header{border-top:6px solid var(--ink);padding-top:14px}
.k{font-size:14px;color:var(--mut);margin:0}
h1{font-stretch:112%;font-weight:800;font-size:clamp(34px,9vw,52px);line-height:1.03;margin:8px 0 10px;letter-spacing:-.01em}
.lede{font-size:17px;margin:0 0 22px}
.board{display:grid;gap:2px;background:var(--line);border-block:2px solid var(--ink)}
.row{display:grid;grid-template-columns:12px 1fr auto;grid-template-areas:"d n s" ". b sc";gap:6px 12px;align-items:center;padding:14px 2px;background:var(--bg);color:inherit;text-decoration:none;min-height:44px}
.row .dot{grid-area:d}.nm{grid-area:n;font-weight:700;font-size:18px}.st{grid-area:s;font-size:14px;color:var(--c);font-weight:700}
.sc{grid-area:sc;font-variant-numeric:tabular-nums;font-size:14px;color:var(--mut)}
.bar{grid-area:b;height:8px;background:var(--line)}.bar i{display:block;height:100%;background:var(--c)}
.upd{font-size:13px;color:var(--mut);margin:10px 0 0}
</style>
<header><p class="k">Lumikey v0.5.1 · VM tests</p><h1>{TITLE}</h1><p class="lede">{LEDE}</p></header>
<nav class="board" aria-label="Systems">{ROWS}</nav>
<p class="upd">{UPDATED}</p>
<details class="planbox"><summary>What each system is tested on</summary>{PLAN}</details>
<style>
.card{border-top:2px solid var(--ink);margin-top:36px;padding-top:12px;scroll-margin-top:16px}
.card h3{display:flex;align-items:center;gap:10px;font-stretch:112%;font-weight:800;font-size:24px;margin:0 0 12px;flex-wrap:wrap}
.card h3 em{font-style:normal;font-size:14px;color:var(--c);margin-left:auto}
dl{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px 16px;margin:0 0 14px}
dt{font-size:13px;color:var(--mut)}dd{margin:0;font-weight:700;overflow-wrap:anywhere}
.tests{list-style:none;margin:0;padding:0;border-top:1px solid var(--line)}
.t{display:flex;gap:12px;padding:10px 0;border-bottom:1px solid var(--line);align-items:baseline}
.t b{flex:none;width:44px;font-size:13px}.t.pass b{color:var(--ok)}.t.fail b{color:var(--red)}.t.warn b,.t.skip b{color:var(--mut)}
.t small{display:block;color:var(--mut);font-size:13px}
.plan{margin:0;padding:0 12px 12px 32px;color:var(--mut)}
details{margin-top:12px;border:1px solid var(--line)}summary{padding:12px;cursor:pointer;font-weight:700;min-height:44px}
pre{margin:0;padding:12px;font-size:12px;line-height:1.45;overflow-x:auto;background:light-dark(#f5f5f5,#161616);white-space:pre}
figure{margin:16px 0 0}img{width:100%;height:auto;display:block;border:1px solid var(--line)}
figcaption{font-size:13px;color:var(--mut);margin-top:6px}
.muted{color:var(--mut)}.alert{color:var(--red);font-weight:700}
footer{margin-top:44px;border-top:6px solid var(--ink);padding-top:12px;font-size:14px;color:var(--mut)}
</style>
{CARDS}
<footer>Each system runs in its own 2 GB KVM virtual machine with a simulated keyboard, so lighting on real hardware isn't covered here. Source: github.com/spa-raj/lumikey</footer>
</main></body></html>"""

if __name__ == "__main__":
    main()
