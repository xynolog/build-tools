"""check-toolchain.py PROJECT...: hold each dune project to the OCaml toolchain's pins.

toolchain.json, beside this script, is the one statement of the pins: the
compiler, dune, ocamlformat, the opam repository, dune's overlay and
xynolog's, and the image they are built on; opam-overlay.py holds a project
to xynolog's. A project is a directory with its dune-project,
dune-workspace, .ocamlformat and the lock directory dune.lock. Its lock must
hold the pinned compiler, which the project builds on whatever range its
packages admit; dune-project must name dune's language once, at most the
pinned dune's minor version, and the pinned ocamlformat, under whichever
filter; and dune-workspace the pinned repositories. dune's language and the
pinned dune are two facts: the language is the floor the project's users
need (a published package's dune constraint follows it), and the pin is the
dune that builds it, which may be newer. A project that names ocamlformat-lib
names the pinned ocamlformat's. Every disagreement is printed, naming its
project, and any fails the run.

check-toolchain.py --base-image prints the image the pins are built on.
"""
import json
import re
import sys
from pathlib import Path

pins = json.loads((Path(__file__).resolve().parent / 'toolchain.json').read_text())


def disagreements(project_root):
    project = (project_root / 'dune-project').read_text()
    workspace = (project_root / 'dune-workspace').read_text()
    ocamlformat = (project_root / '.ocamlformat').read_text().strip()
    wanted = [
        ('the compiler', sorted(path.name[len('ocaml.'):-len('.pkg')] for path in (project_root / 'dune.lock').glob('ocaml.*.pkg')), [pins['ocaml']]),
        ('ocamlformat', re.findall(r'\(ocamlformat \(and :[a-z-]+ \(= ([^)]+)\)\)\)', project), [pins['ocamlformat']]),
        ('.ocamlformat', [ocamlformat], ['version=' + pins['ocamlformat']]),
        ('the opam repository', re.findall(r'git\+https://github.com/ocaml/opam-repository.git#([a-f0-9]+)', workspace), [pins['opamRepository']]),
        ("dune's overlay", re.findall(r'git\+https://github.com/ocaml-dune/opam-overlays.git#([a-f0-9]+)', workspace), [pins['duneOverlay']]),
    ]
    languages = re.findall(r'\(lang dune ([0-9]+)\.([0-9]+)\)', project)
    pinned = tuple(int(part) for part in pins['dune'].split('.')[:2])
    if len(languages) != 1 or tuple(map(int, languages[0])) > pinned:
        found = ['.'.join(language) for language in languages]
        language = [f"{project_root}: dune's language is {found}, not one at most the pinned dune's {pinned[0]}.{pinned[1]}"
                    " (the language is the floor the project's users need, the pin the dune that builds it)"]
    else:
        language = []
    libraries = re.findall(r'\(ocamlformat-lib \(= ([^)]+)\)\)', project)
    if libraries:
        wanted.append(('ocamlformat-lib', libraries, [pins['ocamlformat']]))
    return language + [f'{project_root}: {what} is {found}, not {expected}'
                       for what, found, expected in wanted if found != expected]


if sys.argv[1:] == ['--base-image']:
    print(pins['baseImage'])
elif not sys.argv[1:] or '--base-image' in sys.argv[1:]:
    raise SystemExit('usage: check-toolchain.py PROJECT... | --base-image')
else:
    failures = [failure for root in sys.argv[1:] for failure in disagreements(Path(root))]
    for failure in failures:
        print(failure, file=sys.stderr)
    if failures:
        raise SystemExit(1)
    print('OCaml toolchain constraints agree')
