# 戴尔G3 G模式（Game Shift）调用程式

通过 Python 直接调用戴尔 AWCC（Alienware Command Center）的 WMI 接口，等效于按下 **FN+F7**，解决外接屏幕/外接键盘无法触发笔记本 G 模式的问题，并打包为 EXE。

## 背景与原理

戴尔 G3 / G5 / G15 系列笔记本的 G 模式（Game Shift）默认由物理组合键 **FN+F7** 触发，用以将风扇拉满、解锁处理器高性能模式。

由于 `Fn` 键由键盘控制器（EC）直接处理，**操作系统无法识别 Fn 键**，因此无法通过任何软件键盘模拟 API（SendInput、keybd_event 等）从外接键盘发出该组合键。

本程式绕过键盘层，直接调用戴尔官方 AWCC 的 WMI 接口：

| 项 | 值 |
|---|---|
| WMI 命名空间 | `ROOT\WMI` |
| WMI 类 | `AWCCWmiMethodFunction` |
| 开启G模式方法 | `Thermal_Control(0xAB01)` |
| 关闭G模式方法 | `Thermal_Control(0xA001)` |
| 状态查询方法 | `Thermal_Information(11)` |

**参数位编码（实测确认于 Dell G3 3590）：**

```
Thermal_Control 的 u32 参数：profile_code << 8 | opcode
  opcode  = 0x01  激活 profile
  profile = 0xAB  GMODE      (G模式)    -> arg = 0xAB01
  profile = 0xA0  BALANCED   (平衡模式)  -> arg = 0xA001

Thermal_Information(11) 返回 Game Shift 状态：
  0xAB = G模式开启
  0xA0 = G模式关闭
```

该接口与 Alienware Command Center 内部使用的是同一接口，效果与按下 FN+F7 完全一致。

### 关键补充：G模式完整方案（WMI + 电源计划）

实测发现：真 FN+F7 按下后，G 模式同时执行**两个动作**：

1. **WMI 标志位**：`Thermal_Control(0xAB01)` 设置 Game Shift 标志位 → 风扇全速
2. **Windows 电源计划**：自动切换到「高性能」(GUID `8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c`) → CPU/GPU 性能释放

本程式同时执行这两步，等效于真 FN+F7。

**重要提示**：
- 不要在程式开启G模式后打开 AWCC UI，它会重置G模式状态
- 不要重启 AWCC.Service，它会重置G模式状态
- 程式执行 `on/off` 后会等待 5 秒确保风扇控制生效

## 文件结构

```
Dell-G-Model/
├── g_mode.py          主程序
├── requirements.txt   Python 依赖
├── build.bat          一键打包为 EXE 的脚本
├── dist/g_mode.exe    编译后的单文件 EXE
└── README.md          本说明
```

## 用法

### 直接运行 Python 脚本

```bash
python g_mode.py             # 切换G模式（开<->关）
python g_mode.py on          # 开启G模式
python g_mode.py off         # 关闭G模式
python g_mode.py status      # 查询当前状态
```

### 运行打包后的 EXE

#### 方式一：交互式菜单（双击推荐，窗口不关闭 ✅）

```
双击 g_mode.exe  或  g_mode.exe  或  g_mode.exe menu
```

进入菜单模式，显示 1-4 选项，操作后保持窗口不关闭，可重复操作：

```
========================================================
  戴尔G3 G模式（Game Shift）控制中心  [菜单模式]
========================================================
────────────────────────────────────────────────────────
当前状态: G模式 [关闭] (平衡模式)
电源计划: 高性能 GUID: ...
────────────────────────────────────────────────────────
可选操作：
  1  —  开启G模式（风扇全速 + 高性能电源计划）
  2  —  关闭G模式（风扇降速 + 平衡电源计划）
  3  —  切换G模式（开 <-> 关）
  4  —  重新查询当前状态
  0  —  退出程序

请输入选项 [0-4]:
```

选择 1 开启后回到菜单 → 想关闭选 2 → 想退出选 0，全程不用再双击 EXE。

#### 方式二：命令行单次执行（脚本化场景）

```
g_mode.exe on                开启G模式（执行一次退出）
g_mode.exe off               关闭G模式
g_mode.exe toggle            切换G模式（开<->关）
g_mode.exe status            查询状态
```

> 首次执行会弹出 UAC 提权请求（WMI 接口需要管理员权限），请点击“是”。

## 打包为 EXE

### 方式一：一键脚本（推荐）

```bash
build.bat
```

脚本会自动：升级 pip → 安装 pyinstaller 与 WMI 库 → 调用 PyInstaller 打包为单文件 EXE。产物位于 `dist\g_mode.exe`。

### 方式二：手动打包

```bash
python -m pip install pyinstaller WMI
python -m PyInstaller --onefile --name g_mode --console --collect-all wmi --hidden-import wmi --hidden-import pywintypes --hidden-import win32com --hidden-import win32com.client --hidden-import pythoncom --clean --noconfirm g_mode.py
```

## 运行环境要求

- Windows 10 / 11
- Python 3.8+（仅打包时需要；运行 EXE 不需要 Python）
- 戴尔 G3 / G5 / G15 等支持 G 模式的笔记本
- 已安装 Alienware Command Center (AWCC)

## 故障排查

| 现象 | 可能原因 | 处理 |
|---|---|---|
| 提示“未找到 WMI 类 AWCCWmiMethodFunction 的实例” | 未安装 AWCC | 从戴尔官网下载安装 Alienware Command Center |
| 开启G模式失败 (返回 0xFFFFFFFF) | AWCC 服务未运行或参数不被本机型支持 | 启动 AWCC 服务；本机型可能用旧版 EC 编码 |
| UAC 被拒绝 | 未以管理员身份运行 | 右键“以管理员身份运行” |
| WMI 库调用失败 | 库未正确安装 | 程序会自动回退到 PowerShell 调用 |

手动验证 WMI 接口是否可用（管理员 PowerShell）：

```powershell
Get-WmiObject -Namespace ROOT\WMI -Class AWCCWmiMethodFunction
```

若返回实例对象，则接口可用。

手动测试开启 G 模式（管理员 PowerShell）：

```powershell
$awcc = Get-WmiObject -Namespace ROOT\WMI -Class AWCCWmiMethodFunction
$awcc.Thermal_Control(0xAB01)   # 开启G模式，应返回 argr=0
$awcc.Thermal_Information(11)   # 查询状态，0xAB=开, 0xA0=关
$awcc.Thermal_Control(0xA001)   # 关闭G模式
```

## 技术参考

- Linux kernel alienware-wmi 驱动文档：https://www.kernel.org/doc/html/latest/wmi/devices/alienware-wmi.html
- 开源参考项目：[tcc-g15](https://github.com/AlexIII/tcc-g15)（AWCC WMI 接口逆向工程）
- Dell G3 3590 官方说明：`Fn+F7`（非英文键盘）即 Game Shift 键
