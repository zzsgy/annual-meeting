# 昱圭年会签到抽奖系统

适用于公司年会的本地签到、抽奖与荣誉展示系统，当前版本 **v0.3.0**。一台 Windows 电脑运行总控台，扩展屏展示独立大屏；手机连接同一局域网后扫码签到并上传照片。

## 功能

- **扫码签到**：姓名、工号、部门和现场照片上传，名单核验、重复签到检查及记录导出。
- **签到墙**：动态照片墙、3D头像球体、螺旋墙、环形照片长廊、文字与图案汇聚，以及自动轮播。
- **年会抽奖**：支持导入名单、已签到人员、签到与导入名单核验三种人员池；每轮可选滚动、时空隧道、3D旋转或大转盘，并设置本轮背景。保留中奖记录和未揭晓轮次。
- **荣誉颁奖**：CSV/XLSX批量导入表彰员工，匹配签到照片或导入照片，单人或多人在大屏展示。
- **祝福上墙**：可审核或免审核上墙，各展示页可叠加滚动祝福。
- **音乐与视觉**：各页独立音乐、原创红金/舞台背景、动态光效；可调整背景、文字、元素位置、布局及二维码大小。
- **双屏总控**：控制栏固定在总控台底部，后台操作留在主屏，展示窗口在扩展屏全屏运行。

## 现场连接

不依赖微信公众号、小程序或云服务器，静态素材随程序提供。当前签到方案要求**手机与电脑位于可互通的同一局域网**；手机仅使用移动数据时，无法访问电脑的局域网签到地址。

系统分别提供 Wi-Fi 连接码和签到网址码。手机先扫码连接现场网络，再扫码进入签到网页；不保证一个二维码自动完成连接网络并打开网页。

## 从源码运行

建议使用 Windows 10/11 64位及 Python 3.13。在项目目录执行：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py
```

默认监听端口为8765，被占用时会依次尝试后续端口。使用本机打开的桌面总控台配置活动名称、现场网卡IP、Wi-Fi信息和展示屏。

单独演练可指定数据目录：

```powershell
python main.py --data-dir ./demo-data
```

仅启动服务：

```powershell
python main.py --headless --port 8765 --data-dir ./demo-data
```

无桌面模式不提供管理令牌的局域网获取接口，正常使用推荐桌面程序。

## 测试与打包

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest tests -q
python build.py
```

`build.py` 在 Windows 上生成自带运行依赖的便携版目录和ZIP。需要保留 EXE 旁的 `_internal` 文件夹，不可仅复制 EXE。打包产物与运行数据不提交到源码仓库。

当前本机使用 `.deps` 和 `.qa` 独立依赖目录；内嵌Python可按以下方式运行已有测试：

```powershell
python -c "import sys,os;sys.path[:0]=[os.getcwd(),'.deps','.qa'];import pytest;raise SystemExit(pytest.main(['tests','-q']))"
```

`tools/ui_check_v3.py` 使用虚构人员和独立数据目录检查界面；`tools/native_flow_check.py` 检查本机控制台与独立展示窗口。`tools/deploy_*.py` 是当前工作区的本机升级工具，包含特定目录和版本约定，其他机器应先阅读再使用。

## 数据与项目结构

```text
main.py           桌面程序与本机服务启动
backend.py        签到、人员池、抽奖、荣誉、祝福及音乐接口
presentation.py   各场景的配置与校验
web/              控制台、手机端、大屏和原创素材
tests/            业务测试
tools/            构建、界面检查及本机升级工具
data/             运行时数据（自动创建，不入库）
```

运行数据保存于 `data/event.sqlite3`，照片和音乐位于 `data/uploads/`。备份、真实员工名单、签到照片、中奖及祝福记录、网络密码、运行日志均保存在本机，已通过忽略规则排除。

## 后续同步

本工作区后续完成系统修改和验证后，会提交并推送至本仓库。相关授权与数据排除约定记录于 [AGENTS.md](AGENTS.md)。

详细操作见 [昱圭年会签到抽奖系统使用说明](昱圭年会签到抽奖系统使用说明.md)。两幅舞台背景由内置 imagegen 生成，提示词见 [素材说明](web/art/素材说明.md)。
