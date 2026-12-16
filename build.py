"""Build a self-contained Windows portable directory. Run with Python 3.13."""
import shutil
import subprocess
import sys
import importlib.metadata
from pathlib import Path
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / ".deps"))
sys.path.insert(0, str(ROOT))
from backend import VERSION
import PyInstaller.__main__

if __name__ == "__main__":
    subprocess.run([sys.executable, str(ROOT / "tools/make_icon.py")], check=True)
    PyInstaller.__main__.run([
        str(ROOT / "main.py"), "--name=昱圭年会签到抽奖系统", "--noconfirm", "--windowed", "--onedir",
        "--paths=" + str(ROOT / ".deps"), "--icon=" + str(ROOT / "app.ico"),
        "--add-data=" + str(ROOT / "web") + ";web", "--add-data=" + str(ROOT / "app.ico") + ";.",
        "--hidden-import=uvicorn.logging", "--hidden-import=uvicorn.loops.auto", "--hidden-import=uvicorn.protocols.http.h11_impl",
        "--hidden-import=uvicorn.lifespan.on", "--hidden-import=openpyxl", "--hidden-import=PIL.JpegImagePlugin",
        "--hidden-import=PIL.PngImagePlugin", "--hidden-import=PIL.WebPImagePlugin",
        "--exclude-module=pytest", "--exclude-module=tkinter", "--exclude-module=matplotlib", "--exclude-module=numpy",
        "--distpath=" + str(ROOT / "dist-v0.3"), "--workpath=" + str(ROOT / "build-v0.3"), "--specpath=" + str(ROOT),
    ])
    release = ROOT / "dist-v0.3" / "昱圭年会签到抽奖系统"
    for name in ("昱圭年会签到抽奖系统使用说明.md", "昱圭年会员工名单模板.csv", "昱圭年会表彰员工模板.csv"):
        shutil.copy2(ROOT / name, release / name)
    (release / "data").mkdir(exist_ok=True)
    licenses = release / "_internal" / "开源许可"
    licenses.mkdir(parents=True, exist_ok=True)
    versions = []
    for dist in importlib.metadata.distributions(path=[str(ROOT / ".deps")]):
        name = dist.metadata.get("Name", "dependency")
        versions.append(name + " " + dist.version)
        for f in dist.files or []:
            if any(part.lower().startswith(("license", "copying", "notice")) for part in Path(f).parts):
                source = Path(dist.locate_file(f))
                if source.is_file():
                    target = licenses / name / str(f).replace("..", "_")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, target)
    (licenses / "依赖版本.txt").write_text("\n".join(sorted(versions)) + "\n\nQt/PySide源码：https://download.qt.io/official_releases/\nPySide：https://code.qt.io/cgit/pyside/pyside-setup.git/\n", encoding="utf-8")
    shutil.make_archive(str(ROOT / f"昱圭年会签到抽奖系统-v{VERSION}-Windows"), "zip", ROOT / "dist-v0.3", release.name)
    print("便携版已生成：", release)
