r"""
==============================================================
  link_skills.py — 将 U:\skills 下指定的技能链接到项目 .agents 目录
==============================================================

功能说明：
  按 SKILL_NAMES 配置的技能名称列表，将中央技能仓库 U:\skills
  下对应的技能目录通过 NTFS 目录联接 (Junction) 映射到项目的
  .agents/skills/ 下，不占用额外磁盘空间。

  不再区分 AtomCode / Trae / OpenCode 等不同工具，统一链接到
  .agents 一处即可。

使用方法：
  1. 在下方 SKILL_NAMES 中填写需要链接的技能目录名（可配置多个）
  2. python link_skills.py

前置条件：
  - 中央技能仓库 `SKILLS_REPO_DIR` 已存在
  - Windows + Python 3.x

==============================================================
"""  # fmt: skip  (keep the docstring clean)

import os
import sys
import subprocess


# ============================================================
#  ⚙️  配置区域 — 按需修改
# ============================================================

# 需要链接的技能名称列表（对应 U:\skills 下的子目录名，可配置多个）
SKILL_NAMES = ["ponytail"]

# 中央技能仓库根目录（存放所有技能文件的地方）
SKILLS_REPO_DIR = r"U:\skills"

# 统一链接到项目的 .agents 目录（不再分不同 agent 工具）
AGENTS_DIR_NAME = ".agents"

# 技能链接的二级子目录；设为空字符串 "" 则直接链接到 .agents 下
SKILLS_LINK_SUBDIR = "skills"

# ============================================================
#  以下代码无需修改
# ============================================================

# 当前项目根目录（脚本所在目录）
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))

# 技能链接的最终存放目录：<项目>/.agents/skills
LINK_ROOT = os.path.join(PROJECT_ROOT, AGENTS_DIR_NAME, SKILLS_LINK_SUBDIR)


def remove_existing_entry(path: str) -> bool:
    """
    移除已存在的链接或空目录，为重建链接让路。

    使用 os.rmdir：对 Junction / 目录符号链接 / 空目录有效，
    遇到真实文件或非空真实目录会报错并放弃，避免误删数据。
    """
    if not os.path.lexists(path):
        return True
    try:
        os.rmdir(path)
        print(f"  移除已存在的链接/空目录: {path}")
        return True
    except OSError:
        print(f"  ❌ 目标已存在且不是可移除的链接（真实文件或非空目录）: {path}")
        return False


def create_junction(link_path: str, target: str) -> bool:
    """
    在 link_path 处创建指向 target 的 NTFS 目录联接 (Junction)。

    Args:
        link_path: Junction 的路径（新建目录）
        target: 目标目录的路径（真实技能文件所在位置）

    Returns:
        bool: 是否成功创建
    """
    try:
        os.makedirs(os.path.dirname(link_path), exist_ok=True)

        if not remove_existing_entry(link_path):
            return False

        result = subprocess.run(
            ["cmd", "/c", "mklink", "/J", link_path, target],
            capture_output=True,
            text=True,
            errors="replace",
        )
        if result.returncode != 0:
            msg = (result.stderr or result.stdout).strip()
            print(f"  ❌ Junction 创建失败: {link_path}")
            print(f"    错误: {msg}")
            return False

        print(f"  ✅ Junction 创建成功: {link_path}")
        return True

    except Exception as e:
        print(f"  ❌ 发生未知错误: {e}")
        return False


def verify_link(link_path: str) -> bool:
    """验证链接是否有效，通过列出其目录内容。"""
    try:
        items = os.listdir(link_path)
        print(f"  ✅ 验证通过: 包含 {len(items)} 项")
        return True
    except Exception as e:
        print(f"  ❌ 验证失败: {e}")
        return False


def main():
    """主流程：将 SKILL_NAMES 中指定的技能链接到 .agents 目录"""
    print("=" * 60)
    print("  🔗  项目技能链接工具")
    print("=" * 60)
    print(f"\n📂 项目根目录:     {PROJECT_ROOT}")
    print(f"🏪 技能仓库路径:   {SKILLS_REPO_DIR}")
    print(f"📁 链接目标目录:   {LINK_ROOT}")
    print(f"📦 待链接技能:     {', '.join(SKILL_NAMES) if SKILL_NAMES else '（空）'}")
    print()

    if not SKILL_NAMES:
        print("❌ SKILL_NAMES 为空，请先在配置区域填写需要链接的技能名称。")
        sys.exit(1)

    if not os.path.isdir(SKILLS_REPO_DIR):
        print(f"❌ 技能仓库目录不存在: {SKILLS_REPO_DIR}")
        print("   请确认路径是否正确。")
        sys.exit(1)

    success_count = 0
    fail_count = 0

    for skill_name in SKILL_NAMES:
        source_path = os.path.join(SKILLS_REPO_DIR, skill_name)
        if not os.path.isdir(source_path):
            print(f"🔗 创建技能链接 [{skill_name}]...")
            print(f"  ❌ 技能目录不存在: {source_path}")
            print()
            fail_count += 1
            continue

        link_path = os.path.join(LINK_ROOT, skill_name)
        print(f"🔗 创建技能链接 [{skill_name}]...")
        print(f"  源: {source_path}")
        print(f"  目标: {link_path}")

        if create_junction(link_path, source_path) and verify_link(link_path):
            success_count += 1
        else:
            fail_count += 1
        print()

    total = len(SKILL_NAMES)
    print("=" * 60)
    print(f"  📊 结果汇总: 成功 {success_count} / 失败 {fail_count} / 总计 {total}")
    print("=" * 60)

    if success_count == total:
        print(f"\n🎉 全部创建成功！指定技能已链接到 {AGENTS_DIR_NAME}/{SKILLS_LINK_SUBDIR}")
    elif success_count > 0:
        print(f"\n部分成功（{success_count}/{total}），请检查上面的错误信息。")
    else:
        print("\n全部失败，请检查：")
        print("  1. 技能名称是否与仓库中的目录名一致")
        print("  2. 技能仓库路径是否正确")
        print("  3. 磁盘是否有写入权限")


if __name__ == "__main__":
    main()