"""浏览实验、证据与复现命令；不会执行实验。"""

import argparse

from . import HERE, commands, families, markdown, modules


def main():
    catalog = {key: study for _, _, group in families() for key, study in group.items()}
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("study", nargs="?", choices=catalog, metavar="编号", help="留空列出全部实验")
    options.add_argument("--write-index", action="store_true", help="按 JSON 清单重建 experiments/README.md")
    args = parser.parse_args()
    if args.write_index:
        (HERE / "README.md").write_text(markdown(), encoding="utf-8", newline="\n")
    elif args.study:
        study = catalog[args.study]
        print(f"{study['title']}  ({args.study})")
        print("报告:", study["report"])
        print("源码:", ", ".join(m + ".py" for m in modules(study)))
        print("输入:", ", ".join(study["inputs"]) or "见源码")
        print("归档:", study["result"])
        print("在仓库根目录依次执行（会覆盖同名本地复现结果，不改原归档）：")
        print(*commands(args.study, study), sep="\n")
    else:
        for _, title, group in families():
            print(title)
            for key, study in group.items():
                print(f"  {key:<21} {study['title']}")
        print("\n示例：python -m experiments multi-switch")


if __name__ == "__main__":
    main()
