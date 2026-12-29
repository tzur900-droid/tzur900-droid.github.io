"""The editor's signs page of each volume (data/front/signs.html -> data/front/<volume>.pdf): the
sign of Rashi's letters names the commentators of that volume. python3 tools/signs_pages.py"""
import os, subprocess, sys, tempfile
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, D)
COMM = {"א": "בפירוש רבינו יונה ובר\"ן", "ד": "בפירוש נימוקי יוסף ובר\"ן"}
js = """const {chromium}=require('playwright');(async()=>{const b=await chromium.launch();const p=await b.newPage();
await p.goto('file://'+process.argv[2]);await p.evaluate(()=>document.fonts.ready);
await p.pdf({path:process.argv[3],width:'176mm',height:'250mm',printBackground:true});await b.close()})()"""
src = open(f"{D}/data/front/signs.html", encoding="utf-8").read().replace("@SHAS@", "file://" + os.path.realpath(f"{D}/../shas"))
with tempfile.TemporaryDirectory() as t:
    open(f"{t}/p.js", "w").write(js)
    for v, who in COMM.items():
        open(f"{t}/p.html", "w", encoding="utf-8").write(src.replace("@COMM@", who))
        subprocess.run(["node", f"{t}/p.js", f"{t}/p.html", f"{D}/data/front/סימני המהדיר {v}.pdf"], check=True)
        print(v, who)
