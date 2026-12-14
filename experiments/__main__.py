"""浏览实验、证据与复现命令；不会执行实验。"""

import argparse

from . import HERE, commands, families, markdown, modules


def main():
    catalog = {key: study for _, _, group in families() for key, study in group.items()}
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("study", nargs="?", choices=catalog, metavar="编号", help="按编号查询主线或归档实验")
    options.add_argument("--archived", action="store_true", help="仅列出延伸研究归档")
    options.add_argument("--all", action="store_true", help="列出主线和归档的全部实验")
    options.add_argument("--write-index", action="store_true", help="按 JSON 清单重建主线和归档目录")
    args = parser.parse_args()
    if args.write_index:
        for path, archived in (("README.md", False), ("archive/README.md", True)):
            (HERE / path).write_text(markdown(archived=archived), encoding="utf-8", newline="\n")
    elif args.study:
        study = catalog[args.study]
        print(f"{study['title']}  ({args.study})")
        print("报告:", study["report"])
        print("源码:", ", ".join(m + ".py" for m in modules(study)))
        print("输入:", ", ".join(study["inputs"]) or "见源码")
        print("证据:", study["result"])
        print("在仓库根目录依次执行（会覆盖同名本地复现结果，不改原归档）：")
        print(*commands(args.study, study), sep="\n")
    else:
        for archived in ((False, True) if args.all else (args.archived,)):
            print("延伸研究归档" if archived else "主线实验")
            for _, title, group in families(archived=archived):
                print(f"  {title}")
                for key, study in group.items():
                    print(f"    {key:<21} {study['title']}")
        example = "drift-probe" if args.archived else "phase-probe"
        print(f"\n查询单项：python -m experiments {example}")
        if not args.all and not args.archived:
            print("查看归档：python -m experiments --archived")


if __name__ == "__main__":
    main()
