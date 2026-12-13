"""Build the bundled v0.5.4 release and import it into the v0.5.5 SDK workspace."""
import argparse
import subprocess
import sys
from pathlib import Path
import build

HERE=Path(__file__).resolve().parent
SDK=HERE/'SDK-Dev'

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--package',help='Path to installed tu154m-fs-native (auto-detect by default)')
    p.add_argument('--workspace',type=Path,default=SDK/'SDKProject',help='New workspace outside addon library')
    a=p.parse_args()
    try:
        build.guard()
        base=build.find_base(a.package)
        dest=a.workspace.absolute()
        if dest.exists() or dest.is_symlink():
            raise ValueError(f'Workspace already exists: {dest}. Your edits are preserved. Use --workspace with a new folder.')
        if any(x.name.lower() in ('community','community2024','msfs2024_addons') for x in [dest,*dest.parents]) or base.parent.resolve() in dest.resolve().parents or dest.resolve()==base.parent.resolve():
            raise ValueError('Workspace must be OUTSIDE addon library and Community')
        if base.parent.resolve() in HERE.resolve().parents or HERE.resolve()==base.parent.resolve():
            raise ValueError('Extract this toolkit OUTSIDE the addon library and Community.')
        if not (SDK/'dev_project.py').is_file():raise ValueError('SDK-Dev folder missing; extract the entire ZIP.')
        release=base.parent/build.MOD
        print('Step 1/2: Building bundled sound release v0.5.4',flush=True)
        subprocess.run([sys.executable,str(HERE/'build.py'),'--package',str(base),'--install','--replace'],check=True)
        print('Step 2/2: Importing release into SDK v0.5.5',flush=True)
        subprocess.run([sys.executable,str(SDK/'dev_project.py'),'init','--mod',str(release),'--workspace',str(dest)],check=True)
        print('PASS: full setup complete. Keep release package DISABLED in Addons Linker when using DEV.')
        print(f'Open in MSFS Project Editor: {dest / "Tu154M-Audio-Dev.xml"}')
        return 0
    except (OSError,ValueError,RuntimeError,subprocess.CalledProcessError) as e:
        print('ERROR:',e,file=sys.stderr)
        print('If step 1 succeeded, the release package is available. If step 2 failed, retry import using SDK-Dev\\INIT.cmd --mod <release path>.',file=sys.stderr)
        return 1
if __name__=='__main__':sys.exit(main())
