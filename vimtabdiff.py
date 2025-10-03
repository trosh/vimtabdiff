#!/usr/bin/python3

# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.

import os
import argparse
import itertools
import tempfile
import subprocess
import shlex
import stat
from pathlib import Path
from typing import TypeVar
from collections.abc import Iterator, Callable

R = TypeVar('R')


def star(f: Callable[..., R]) -> Callable[[tuple], R]:
    """ see https://stackoverflow.com/q/21892989 """
    return lambda args: f(*args)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Show diff of files from two directories in vim tabs",
        epilog="See https://github.com/balki/vimtabdiff for more info")
    parser.add_argument("pathA", type=Path)
    parser.add_argument("pathB", type=Path)
    parser.add_argument("--vim", help="vim command to run", default="vim")
    parser.add_argument(
        "--onlydiffs", help="only open files where there is a diff", action="store_true"
    )
    parser.add_argument(
        "--skipmissing", help="skip non-existent files", action="store_true"
    )
    parser.add_argument(
        "--swap", help="swap directory contents before editing", action="store_true"
    )
    return parser.parse_args()


def get_dir_info(dirpath: Path | None) -> tuple[list[Path], list[Path]]:
    if not dirpath:
        return [], []
    dirs, files = [], []
    for p in dirpath.iterdir():
        if p.is_dir():
            dirs.append(p)
        else:
            files.append(p)
    return dirs, files


def get_pairs(aPaths: list[Path],
              bPaths: list[Path]) -> Iterator[tuple[Path | None, Path | None]]:
    aItems = [(item, 'A') for item in aPaths]
    bItems = [(item, 'B') for item in bPaths]
    abItems = aItems + bItems
    abItems.sort(key=star(lambda item, tag: (item.name, tag)))
    for _, items in itertools.groupby(abItems,
                                      key=star(lambda item, _: item.name)):
        match list(items):
            case [(aItem, _), (bItem, _)]:
                yield aItem, bItem
            case [(item, 'A'),]:
                yield item, None
            case [(item, 'B'),]:
                yield None, item


def get_file_pairs(
        a: Path | None,
        b: Path | None) -> Iterator[tuple[Path | None, Path | None]]:
    aDirs, aFiles = get_dir_info(a)
    bDirs, bFiles = get_dir_info(b)
    yield from get_pairs(aFiles, bFiles)
    for aDir, bDir in get_pairs(aDirs, bDirs):
        yield from get_file_pairs(aDir, bDir)


def main() -> None:
    args = parse_args()
    if args.swap:
        with tempfile.TemporaryDirectory() as tmpdirname:
            tmpdir = Path(tmpdirname)
            for child in args.pathA.iterdir():
                relchild = child.relative_to(args.pathA)
                child.rename(tmpdir / relchild)
            for child in args.pathB.iterdir():
                relchild = child.relative_to(args.pathB)
                child.rename(args.pathA / relchild)
            for child in tmpdir.iterdir():
                relchild = child.relative_to(tmpdir)
                child.rename(args.pathB / relchild)
        for root, dirs, files in args.pathA.walk():
            for name in files:
                (root / name).chmod((root / name).stat().st_mode & ~stat.S_IWUSR)
        for root, dirs, files in args.pathB.walk():
            for name in files:
                (root / name).chmod((root / name).stat().st_mode | stat.S_IWUSR)
    vimCmdFile = tempfile.NamedTemporaryFile(mode='w', delete=False)
    with vimCmdFile:
        cmds = f"""
        let s:spr = &splitright
        set splitright
        """
        print(cmds, file=vimCmdFile)
        for a, b in get_file_pairs(args.pathA, args.pathB):
            aPath = a.resolve() if a else os.devnull
            bPath = b.resolve() if b else os.devnull
            if (
                (args.skipmissing and (not a or not b)) or
                (args.onlydiffs
                    and a and b
                    and open(aPath, mode="rb").read() == open(bPath, mode="rb").read())
            ):
                continue
            print(f"tabedit {aPath} | vsp {bPath}", file=vimCmdFile)
        cmds = f"""
        let &splitright = s:spr
        tabdo windo :1
        tabdo windo diffthis
        tabdo windo diffupdate
        tabfirst | tabclose
        call delete("{vimCmdFile.name}")
        """
        print(cmds, file=vimCmdFile)
    subprocess.run(shlex.split(args.vim) + ["-S", vimCmdFile.name])


if __name__ == '__main__':
    main()
