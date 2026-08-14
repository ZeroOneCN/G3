# -*- coding: utf-8 -*-
"""
戴尔G3 G模式（Game Shift）调用程式

原理说明：
    戴尔G3笔记本的G模式通过 FN+F7 物理组合键触发。由于 Fn 键是键盘控制器
    （EC）级别的硬件按键，操作系统无法识别，因此无法通过 SendInput 等
    普通键盘模拟API从外接键盘发送该组合键。

    本程式绕过键盘层，直接调用戴尔AWCC（Alienware Command Center）的WMI接口
    (ROOT\WMI:AWCCWmiMethodFunction)，达到与按下 FN+F7 完全相同的效果。

    经实测确认（Dell G3 3590）：
      - 开启G模式：Thermal_Control(0xAB01)  => 返回 0x00000000 = 成功
        参数编码：profile=0xAB (GMODE) << 8 | opcode=0x01 (激活)
      - 查询G状态：Thermal_Information(11)  => 返回 0xAB=G模式开, 0xA0=G模式关
      - 关闭G模式：Thermal_Control(0xA001)  => 切回平衡模式(BALANCED profile=0xA0)
        参数编码：profile=0xA0 (BALANCED) << 8 | opcode=0x01 (激活)

    关键补充（实测发现）：
      G 模式完整效果 = WMI 标志位（风扇提速）+ Windows 电源计划切换到「高性能」
      (CPU/GPU 性能释放)。本程式同时执行这两步，等效于真 FN+F7。
      注意：不要在程式开启G模式后打开 AWCC UI，它会重置G模式状态。

用法：
    g_mode.exe                进入交互式菜单模式（双击推荐）
    g_mode.exe menu           同默认，进入菜单
    g_mode.exe toggle         切换G模式状态（开 <-> 关）
    g_mode.exe on             开启G模式
    g_mode.exe off            关闭G模式
    g_mode.exe status         查询当前G模式状态
    g_mode.exe --help         显示帮助

交互式菜单（双击模式）：
    运行后显示 1-4 选项，操作完成后保持窗口不关闭，
    可重复选择操作，按 0 或 Ctrl+C 退出。

注意：
    - 需要管理员权限访问WMI接口
    - 适用于安装了 Alienware Command Center (AWCC) 的戴尔G3/G5/G15笔记本
    - WMI 类 AWCCWmiMethodFunction 必须存在于 ROOT\WMI 命名空间
"""

import argparse
import ctypes
import subprocess
import sys
import time

try:
    import wmi  # 需要 pip install WMI
    _HAS_WMI_LIB = True
except ImportError:
    _HAS_WMI_LIB = False


# ============ AWCC 服务常量 ============
AWCC_SERVICE_NAME = "AWCCService"
AWCC_PROCESSES = ("AWCC", "AWCC.Background.Server")  # 重启服务时一并终止的UI进程

# ============ Windows 电源计划 GUID（G模式完整方案需要切换电源计划）============
# 实测：真 FN+F7 开启G模式时，Windows电源计划会自动切到"高性能"
POWER_SCHEME_BALANCED = "381b4222-f694-41f0-9685-ff5bb260df2e"      # 平衡
POWER_SCHEME_HIGH_PERF = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"    # 高性能


# ============ AWCC WMI 常量 ============
WMI_NAMESPACE = r"ROOT\WMI"
WMI_CLASS_NAME = "AWCCWmiMethodFunction"

# 方法名
METHOD_THERMAL_CONTROL = "Thermal_Control"        # WmiMethodId 21
METHOD_THERMAL_INFORMATION = "Thermal_Information"  # WmiMethodId 20

# Thermal_Control 参数（u32 位编码：profile<<8 | opcode）
OPCODE_ACTIVATE = 0x01      # 激活某个 profile
PROFILE_GMODE = 0xAB       # G模式（Game Shift）档案码
PROFILE_BALANCED = 0xA0    # 平衡模式档案码

ARG_ENABLE_GMODE = (PROFILE_GMODE << 8) | OPCODE_ACTIVATE       # 0xAB01 = 43777
ARG_DISABLE_GMODE = (PROFILE_BALANCED << 8) | OPCODE_ACTIVATE   # 0xA001 = 40961

# Thermal_Information 操作码
OP_GET_GMODE_STATUS = 11   # 查询 Game Shift 状态

# G模式状态值
GMODE_STATE_ON = 0xAB       # Thermal_Information(11) 返回 0xAB = G模式开启
GMODE_STATE_OFF = 0xA0      # Thermal_Information(11) 返回 0xA0 = G模式关闭

# 调用成功返回值
WMI_SUCCESS = 0
WMI_ERROR = 0xFFFFFFFF


def is_admin():
    """检测当前是否以管理员权限运行"""
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False


def relaunch_as_admin():
    """请求UAC提权重启自身"""
    params = " ".join('"{}"'.format(a) for a in sys.argv)
    rc = ctypes.windll.shell32.ShellExecuteW(
        None, "runas", sys.executable, params, None, 1
    )
    if rc <= 32:
        print("[错误] 用户拒绝了管理员权限提升请求。")
        sys.exit(1)
    sys.exit(0)


def refresh_awcc_service(verbose=True):
    """
    [已废弃] 重启 AWCC.Service 会重置G模式状态，导致风扇降速。
    保留函数仅为兼容性，不再调用。
    """
    return True


def set_power_scheme(scheme_guid, name=""):
    """切换 Windows 电源计划"""
    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    try:
        subprocess.run(
            ["powercfg", "/setactive", scheme_guid],
            capture_output=True, text=True, startupinfo=startupinfo
        )
        if name:
            print(f"     [OK] 电源计划已切换到「{name}」")
        return True
    except Exception as e:
        print(f"     [警告] 切换电源计划失败: {e}")
        return False


def get_active_power_scheme():
    """获取当前活动电源计划名称"""
    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    try:
        r = subprocess.run(
            ["powercfg", "/getactivescheme"],
            capture_output=True, text=True, startupinfo=startupinfo
        )
        return (r.stdout or "").strip()
    except Exception:
        return ""


# ============ AWCC WMI 调用 ============
def _get_awcc_instance():
    """获取 AWCCWmiMethodFunction 的首个实例，找不到返回 None"""
    c = wmi.WMI(moniker=f"//./{WMI_NAMESPACE}")
    instances = []
    # 优先用 wmi 库自动暴露的类属性
    try:
        instances = list(getattr(c, WMI_CLASS_NAME)())
    except Exception:
        try:
            instances = c.query(f"SELECT * FROM {WMI_CLASS_NAME}")
        except Exception:
            instances = []
    if not instances:
        return None
    return instances[0]


def _call_thermal_control(arg):
    """调用 Thermal_Control 方法，返回 argr 值（0=成功，0xFFFFFFFF=失败）"""
    inst = _get_awcc_instance()
    if inst is None:
        raise RuntimeError(
            f"未找到 WMI 类 {WMI_CLASS_NAME} 的实例。\n"
            "请确认：\n"
            "  1) 本机为戴尔G3/G5/G15等支持G模式的笔记本\n"
            "  2) 已安装 Alienware Command Center (AWCC)\n"
            f"  3) WMI 命名空间 {WMI_NAMESPACE} 下存在 {WMI_CLASS_NAME} 类"
        )
    method = getattr(inst, METHOD_THERMAL_CONTROL, None)
    if method is None or not callable(method):
        raise RuntimeError(
            f"WMI 类 {WMI_CLASS_NAME} 上未找到可调用的 {METHOD_THERMAL_CONTROL} 方法。"
        )
    # wmi 库对单参数方法的调用约定
    for arg_name in ("arg2", "Arg2", "arg"):
        try:
            result = method(**{arg_name: arg})
            return _parse_wmi_return(result)
        except TypeError:
            continue
    # 按位置传参
    try:
        result = method(arg)
        return _parse_wmi_return(result)
    except Exception as e:
        raise RuntimeError(f"调用 {METHOD_THERMAL_CONTROL} 失败: {e}")


def _call_thermal_information(arg):
    """调用 Thermal_Information 方法，返回 argr 值"""
    inst = _get_awcc_instance()
    if inst is None:
        raise RuntimeError(f"未找到 WMI 类 {WMI_CLASS_NAME} 的实例。")
    method = getattr(inst, METHOD_THERMAL_INFORMATION, None)
    if method is None or not callable(method):
        raise RuntimeError(
            f"WMI 类 {WMI_CLASS_NAME} 上未找到可调用的 {METHOD_THERMAL_INFORMATION} 方法。"
        )
    for arg_name in ("arg2", "Arg2", "arg"):
        try:
            result = method(**{arg_name: arg})
            return _parse_wmi_return(result)
        except TypeError:
            continue
    try:
        result = method(arg)
        return _parse_wmi_return(result)
    except Exception as e:
        raise RuntimeError(f"调用 {METHOD_THERMAL_INFORMATION} 失败: {e}")


def _parse_wmi_return(result):
    """解析 WMI 方法调用的返回值（兼容多种 wmi 库返回结构）"""
    if hasattr(result, "ReturnValue"):
        return result.ReturnValue
    if hasattr(result, "argr"):
        return result.argr
    if isinstance(result, (list, tuple)):
        if not result:
            return None
        first = result[0]
        if hasattr(first, "ReturnValue"):
            return first.ReturnValue
        if hasattr(first, "argr"):
            return first.argr
        return first
    return result


# ============ PowerShell 回退方案（当 wmi 库不可用时）============
def _call_via_powershell(method_name, arg):
    """通过 PowerShell 调用 WMI 方法"""
    import subprocess
    ps_script = (
        f"$awcc = Get-WmiObject -Namespace '{WMI_NAMESPACE}' "
        f"-Class '{WMI_CLASS_NAME}'; "
        f"if ($null -eq $awcc) {{ Write-Output 'NOT_FOUND'; exit 2 }}; "
        f"$r = $awcc.{method_name}({arg}); "
        f"Write-Output $r.argr"
    )
    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    result = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
        capture_output=True, text=True, startupinfo=startupinfo
    )
    out = (result.stdout or "").strip()
    if result.returncode == 2 or out == "NOT_FOUND":
        raise RuntimeError(
            f"未找到 WMI 类 {WMI_CLASS_NAME} 的实例。\n"
            "请确认本机为戴尔G系列笔记本且 AWCC 已安装。"
        )
    if result.returncode != 0:
        err = (result.stderr or "").strip()
        raise RuntimeError(f"PowerShell 调用失败 (exit={result.returncode}): {err}")
    try:
        return int(out)
    except ValueError:
        return out


# ============ 统一调用入口 ============
def call_thermal_control(arg):
    """调用 Thermal_Control（wmi 库失败时回退 PowerShell）"""
    if _HAS_WMI_LIB:
        try:
            return _call_thermal_control(arg)
        except RuntimeError:
            raise
        except Exception as e:
            try:
                return _call_via_powershell(METHOD_THERMAL_CONTROL, arg)
            except Exception:
                raise e
    else:
        return _call_via_powershell(METHOD_THERMAL_CONTROL, arg)


def call_thermal_information(arg):
    """调用 Thermal_Information（wmi 库失败时回退 PowerShell）"""
    if _HAS_WMI_LIB:
        try:
            return _call_thermal_information(arg)
        except RuntimeError:
            raise
        except Exception as e:
            try:
                return _call_via_powershell(METHOD_THERMAL_INFORMATION, arg)
            except Exception:
                raise e
    else:
        return _call_via_powershell(METHOD_THERMAL_INFORMATION, arg)


# ============ G模式操作 ============
def get_gmode_status():
    """查询G模式状态：返回 True=G模式开启, False=关闭, None=无法查询"""
    ret = call_thermal_information(OP_GET_GMODE_STATUS)
    if ret is None or ret == WMI_ERROR:
        return None
    try:
        val = int(ret) & 0xFF  # 只取低字节
    except (TypeError, ValueError):
        return None
    if val == GMODE_STATE_ON:
        return True
    if val == GMODE_STATE_OFF:
        return False
    return None  # 未知状态


def enable_g_mode():
    """开启G模式：WMI Thermal_Control(0xAB01) + 切换电源计划到高性能"""
    # 1) 调用 WMI 设置 G 模式标志位（风扇提速 + 性能模式）
    ret = call_thermal_control(ARG_ENABLE_GMODE)
    if ret != WMI_SUCCESS:
        print(f"[错误] 开启G模式失败，返回值: 0x{ret:08X}")
        sys.exit(1)
    print("[OK] 已开启 G模式（Game Shift 性能模式）")
    print(f"     Thermal_Control(0x{ARG_ENABLE_GMODE:04X}) 返回值: 0x{ret:08X}")
    print("     效果等同于按下 FN+F7 开启G模式")

    # 2) 切换 Windows 电源计划到「高性能」（G模式的性能释放部分）
    set_power_scheme(POWER_SCHEME_HIGH_PERF, "高性能")

    # 3) 等待风扇提速（AWCC需要几秒响应WMI状态变化并下发EC风扇指令）
    print("     [等待风扇提速...]")
    time.sleep(5)

    # 4) 查询确认
    status = get_gmode_status()
    if status is True:
        print("     ✓ 状态确认：G模式已开启（风扇应已提速，电源计划已切到高性能）")
    elif status is False:
        print("     ⚠ 状态确认：G模式仍为关闭（AWCC服务异常？）")
    print("     ⚠ 提示：不要在此期间打开 AWCC UI，它会重置G模式状态")


def disable_g_mode():
    """关闭G模式：WMI Thermal_Control(0xA001) + 切换电源计划回平衡"""
    # 1) 调用 WMI 切回平衡模式
    ret = call_thermal_control(ARG_DISABLE_GMODE)
    if ret != WMI_SUCCESS:
        print(f"[错误] 关闭G模式失败，返回值: 0x{ret:08X}")
        sys.exit(1)
    print("[OK] 已关闭 G模式（切回平衡模式）")
    print(f"     Thermal_Control(0x{ARG_DISABLE_GMODE:04X}) 返回值: 0x{ret:08X}")
    print("     效果等同于再次按下 FN+F7 关闭G模式")

    # 2) 切换 Windows 电源计划回「平衡」
    set_power_scheme(POWER_SCHEME_BALANCED, "平衡")

    # 3) 等待风扇降速
    print("     [等待风扇降速...]")
    time.sleep(5)

    # 4) 查询确认
    status = get_gmode_status()
    if status is False:
        print("     ✓ 状态确认：G模式已关闭（风扇应已降速，电源计划已切回平衡）")
    elif status is True:
        print("     ⚠ 状态确认：G模式仍为开启")


def toggle_g_mode():
    """切换G模式状态（开<->关）"""
    current = get_gmode_status()
    if current is None:
        print("[!] 无法查询当前G模式状态，默认执行开启G模式")
        enable_g_mode()
        return
    if current:
        print("当前状态: G模式 [开启]")
        disable_g_mode()
    else:
        print("当前状态: G模式 [关闭]")
        enable_g_mode()


def show_status():
    """显示当前G模式状态 + 电源计划状态"""
    status = get_gmode_status()
    if status is None:
        print("[!] 无法查询当前G模式状态")
        print("     可能原因：")
        print("       - 本机非戴尔G系列笔记本")
        print("       - AWCC 未安装或服务未运行")
        print(f"       - WMI 命名空间 {WMI_NAMESPACE} 下无 {WMI_CLASS_NAME} 类")
        return
    # 电源计划
    power = get_active_power_scheme()
    print("─" * 56)
    if status:
        print("当前状态: G模式 [开启] (性能模式)")
        print("         Game Shift 已激活，风扇全速，处理器性能释放")
    else:
        print("当前状态: G模式 [关闭] (平衡模式)")
        print("         Game Shift 未激活，正常散热策略")
    if power:
        print(f"电源计划: {power}")
    print("─" * 56)


def menu_mode():
    """交互式菜单模式：显示1-4选项，操作后保持窗口不关闭，可重复操作"""
    # 菜单模式需要管理员权限
    if not is_admin():
        print("[!] 需要管理员权限才能调用WMI接口，正在请求提权...")
        relaunch_as_admin()
        return

    while True:
        try:
            # 每次菜单前清屏并显示当前状态
            print("\n" + "=" * 56)
            print("  戴尔G3 G模式（Game Shift）控制中心  [菜单模式]")
            print("  通过AWCC WMI接口模拟 FN+F7")
            print("=" * 56)

            # 显示当前状态
            try:
                show_status()
            except Exception as e:
                print(f"[!] 无法查询状态: {e}")

            print()
            print("可选操作：")
            print("  1  —  开启G模式（风扇全速 + 高性能电源计划）")
            print("  2  —  关闭G模式（风扇降速 + 平衡电源计划）")
            print("  3  —  切换G模式（开 <-> 关）")
            print("  4  —  重新查询当前状态")
            print("  0  —  退出程序")
            print()

            try:
                choice = input("请输入选项 [0-4]: ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                print("已退出。")
                return

            if choice == "0":
                print("已退出。")
                return
            elif choice == "1":
                _banner = "—" * 56
                print(f"\n{_banner}\n   ▶ 执行：开启G模式\n{_banner}")
                enable_g_mode()
            elif choice == "2":
                _banner = "—" * 56
                print(f"\n{_banner}\n   ▶ 执行：关闭G模式\n{_banner}")
                disable_g_mode()
            elif choice == "3":
                _banner = "—" * 56
                print(f"\n{_banner}\n   ▶ 执行：切换G模式\n{_banner}")
                toggle_g_mode()
            elif choice == "4":
                _banner = "—" * 56
                print(f"\n{_banner}\n   ▶ 执行：查询状态\n{_banner}")
                show_status()
            else:
                print("⚠ 无效选项，请输入 0~4 之间的数字。")

            print()
            try:
                input("按回车键返回菜单...")
            except (EOFError, KeyboardInterrupt):
                print()
                print("已退出。")
                return

        except SystemExit:
            # 某个子命令调用 sys.exit(1) 报错时，不退出整个菜单，返回继续
            print()
            try:
                input("⚠ 上一步操作失败，按回车键返回菜单...")
            except (EOFError, KeyboardInterrupt):
                print()
                print("已退出。")
                return
        except KeyboardInterrupt:
            print()
            print("已退出。")
            return


def _single_command_mode(command):
    """单次命令模式（on/off/toggle/status）：执行一次并退出"""
    # 管理员权限检查
    if command != "status" and not is_admin():
        print("[!] 需要管理员权限才能调用WMI接口，正在请求提权...")
        relaunch_as_admin()
        return

    try:
        if command == "on":
            enable_g_mode()
        elif command == "off":
            disable_g_mode()
        elif command == "toggle":
            toggle_g_mode()
        elif command == "status":
            show_status()
    except SystemExit:
        raise
    except Exception as e:
        print(f"[错误] {e}")
        print()
        print("排查建议：")
        print("  1. 确认本机为戴尔G3/G5/G15等支持G模式的笔记本")
        print("  2. 安装/更新 Alienware Command Center (AWCC)")
        print("  3. 以管理员身份运行本程式")
        print(f"  4. 验证 WMI 接口可用:")
        print(f"     Get-WmiObject -Namespace {WMI_NAMESPACE} -Class {WMI_CLASS_NAME}")
        sys.exit(1)

    print()
    print("=" * 56)
    print("  提示：双击运行EXE进入菜单模式；命令行可用 menu/on/off/toggle/status")
    print("=" * 56)


def main():
    parser = argparse.ArgumentParser(
        description="戴尔G3 G模式（Game Shift）调用程式 - 通过AWCC WMI接口模拟FN+F7",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "原理：戴尔G模式由键盘EC层面的FN+F7触发，OS无法模拟Fn键。\n"
            "本程式直接调用AWCC WMI接口达到相同效果。\n\n"
            "技术参数：\n"
            "  WMI 命名空间: ROOT\\WMI\n"
            "  WMI 类:       AWCCWmiMethodFunction\n"
            "  开启G模式:    Thermal_Control(0xAB01)  # profile=0xAB<<8|opcode=0x01\n"
            "  关闭G模式:    Thermal_Control(0xA001)  # profile=0xA0<<8|opcode=0x01\n"
            "  查询状态:      Thermal_Information(11)  # 返回 0xAB=开, 0xA0=关\n\n"
            "示例：\n"
            "  g_mode.exe (无参数)  交互式菜单（双击推荐，窗口不关闭）\n"
            "  g_mode.exe menu      同上，菜单模式\n"
            "  g_mode.exe toggle    切换G模式（开<->关）执行一次并退出\n"
            "  g_mode.exe on        开启G模式\n"
            "  g_mode.exe off       关闭G模式\n"
            "  g_mode.exe status    查询当前状态\n"
        ),
    )
    parser.add_argument(
        "command",
        nargs="?",
        default="menu",
        choices=["menu", "on", "off", "toggle", "status"],
        help="操作命令：menu=菜单(默认/双击), on=开, off=关, toggle=切换, status=查询",
    )
    args = parser.parse_args()

    print("=" * 56)
    print("  戴尔G3 G模式（Game Shift）调用程式")
    print("  通过AWCC WMI接口模拟 FN+F7")
    print("=" * 56)

    # 菜单模式（双击默认进入）
    if args.command == "menu":
        menu_mode()
        return

    # 单次命令模式
    _single_command_mode(args.command)

    # 命令行执行后暂停（让用户看到输出）
    if sys.stdin.isatty():
        try:
            input("按回车键退出...")
        except (EOFError, KeyboardInterrupt):
            pass


if __name__ == "__main__":
    main()
