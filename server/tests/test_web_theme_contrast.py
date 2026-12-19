"""WEB84-04: every palette keeps AA contrast (4.5) for its text, links and status colours on the surfaces they sit on."""

import os
import shutil
import subprocess
import unittest
from pathlib import Path

THEMES = Path(__file__).resolve().parents[1] / "loro_api/web/static/themes.js"
NODE = shutil.which("node") or "/opt/homebrew/bin/node"

SCRIPT = r"""
global.window = {}; require(process.argv[process.argv.length - 1]);
const L = (h) => { const c=[1,3,5].map(i=>parseInt(h.slice(i,i+2),16)/255).map(v=>v<=0.03928?v/12.92:((v+0.055)/1.055)**2.4); return 0.2126*c[0]+0.7152*c[1]+0.0722*c[2]; };
const cr = (a,b) => { const x=L(a), y=L(b); return (Math.max(x,y)+0.05)/(Math.min(x,y)+0.05); };
const pairs = [['text','bg'],['text','surfaceLow'],['text','surfaceHigh'],['textMuted','bg'],['textMuted','surfaceLow'],
  ['textMuted','surfaceContainer'],['textMuted','surfaceHigh'],['primary','bg'],['error','bg'],['error','surfaceLow'],
  ['success','bg'],['tertiary','bg'],['onPrimary','primary'],['onPrimaryContainer','primaryContainer'],
  ['onErrorContainer','errorContainer'],['onSuccessContainer','successContainer']];
const out = [];
for (const t of window.LoroThemes.list()) for (const mode of ['dark','light']) { const p=t[mode]; if(!p) continue;
  for (const [f,b] of pairs) { if(!p[f]||!p[b]) continue; const r=cr(p[f],p[b]);
    if (r<4.5) out.push(`${t.id}/${mode} ${f} on ${b}: ${r.toFixed(2)}`); } }
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node") or os.path.exists(NODE), "node is not installed")
class ThemeContrastTests(unittest.TestCase):
    def test_palettes_reach_aa_contrast(self) -> None:
        done = subprocess.run([NODE, "-e", SCRIPT, str(THEMES)], capture_output=True, text=True, check=True, timeout=30)
        self.assertEqual(done.stdout.strip(), "[]", done.stdout)


if __name__ == "__main__":
    unittest.main()
