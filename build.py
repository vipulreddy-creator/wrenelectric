"""Package the public website without backend source, databases or credentials."""
from pathlib import Path
import shutil
root = Path(__file__).resolve().parent
out = root / 'dist'
if out.exists(): shutil.rmtree(out)
out.mkdir()
for name in ['index.html','nivasa.css','nivasa.js','nivasa-config.js','styles.css','script.js','shock-absorber.html','privacy-policy.html','terms.html','unsubscribe.html']:
    shutil.copy2(root / name, out / name)
for name in ['assets','Product_disassembly_animation_c250bee6-ezgif-split']:
    shutil.copytree(root / name, out / name)
print('Static website built in dist/. Python API must be hosted separately or at the same origin.')
