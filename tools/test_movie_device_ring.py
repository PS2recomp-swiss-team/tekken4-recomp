"""Native movie device ring tests extracted from patch 99r; no game or audio endpoint."""
from pathlib import Path
import os
import subprocess
import unittest

ROOT=Path(__file__).resolve().parent.parent
BUILD=ROOT/'build/review/audio/tests'
PATCH=ROOT/'patches/99r-Movie-device-PCM-bounded-ring.patch'

class MovieDeviceRingTest(unittest.TestCase):
    def test_native_ring(self):
        BUILD.mkdir(parents=True,exist_ok=True)
        for name in ('OPENRECOMP_HOME','APPDATA','LOCALAPPDATA','TEMP','TMP','PS3_SAVEDATA_DIR'):
            profile=BUILD/'profile'/name
            profile.mkdir(parents=True,exist_ok=True)
            os.environ[name]=str(profile)
        text=PATCH.read_text(encoding='utf-8')
        marker='+++ b/ps2xRuntime/src/lib/ps2_movie_device_ring.h'
        added=text[text.index(marker):].splitlines()[2:]
        header='\n'.join(s[1:] for s in added if s.startswith('+'))+'\n'
        (BUILD/'ps2_movie_device_ring.h').write_text(header,encoding='utf-8')
        helper=ROOT/'build/review/native_compile.py'
        if helper.exists():
            import importlib.util
            spec=importlib.util.spec_from_file_location('native_compile',helper)
            native=importlib.util.module_from_spec(spec);spec.loader.exec_module(native)
            result=native.compile(['/W4','/WX','/I'+str(BUILD),str(ROOT/'tools/movie_device_ring_test.cpp'),'/Fe'+str(BUILD/'test.exe'),'/Fo'+str(BUILD/'test.obj')],cwd=BUILD,capture_output=True,text=True,timeout=60)
        else:
            vswhere=Path(os.environ.get('ProgramFiles(x86)',r'C:\Program Files (x86)'))/'Microsoft Visual Studio/Installer/vswhere.exe'
            found=subprocess.run([str(vswhere),'-latest','-products','*','-requires','Microsoft.VisualStudio.Component.VC.Tools.x86.x64','-property','installationPath'],capture_output=True,text=True,check=True,timeout=30).stdout.strip()
            self.assertTrue(found,'MSVC required for native proof')
            script=BUILD/'build.cmd'
            script.write_text('@echo off\ncall "'+str(Path(found)/'VC/Auxiliary/Build/vcvars64.bat')+'" >nul || exit /b 1\ncl /nologo /std:c++17 /EHsc /W4 /WX /O2 /I"'+str(BUILD)+'" "'+str(ROOT/'tools/movie_device_ring_test.cpp')+'" /Fe"'+str(BUILD/'test.exe')+'" /Fo"'+str(BUILD/'test.obj')+'"\n',encoding='ascii')
            result=subprocess.run(['cmd','/c',str(script)],cwd=BUILD,capture_output=True,text=True,timeout=60)
        (BUILD/'compile.log').write_text(result.stdout+result.stderr,encoding='utf-8')
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        result=subprocess.run([str(BUILD/'test.exe')],cwd=BUILD,capture_output=True,text=True,timeout=60)
        (BUILD/'result.log').write_text(result.stdout+result.stderr,encoding='utf-8')
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn('all passed',result.stdout)
        print(result.stdout)

if __name__=='__main__': unittest.main(verbosity=2)
