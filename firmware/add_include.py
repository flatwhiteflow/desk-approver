Import("env")
import os
import subprocess
import sys

root = env.subst("$PROJECT_DIR")
# The project path may contain spaces, which -I in build_flags can't handle.
env.Append(CPPPATH=[os.path.join(root, "src")])

# Logos are generated from the app icons on this Mac (never committed). Build them if missing.
logos = os.path.join(root, "src", "assets", "logos.c")
if not os.path.exists(logos):
    script = os.path.join(root, "tools", "make_assets.py")
    try:
        subprocess.run([sys.executable, script], check=True)
    except Exception as e:
        sys.exit(f"Could not generate {logos}: {e}\nInstall Pillow for PlatformIO's Python, or run: python3 {script}")
