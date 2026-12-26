"""opam-overlay.py: xynolog/opam-overlay, and the dune projects that build through it.

dune fetches a locked package's archive from the one URL its opam file
gives and reads no mirrors, so a lock whose archive lives off GitHub fails
whenever that host does. xynolog/opam-overlay holds, for each such package
version, the opam file dune picks from the repositories toolchain.json pins
(dune's overlay before opam-repository), with its url's src alone rewritten
to an asset of the overlay's `archives` release. The asset is named by the
strongest checksum the file states and keeps the archive's suffix, by which
dune picks its unpacker; the overlay's workflow uploads it from opam's
archive cache, refusing bytes whose checksum differs. NOTICE.md lists each
archive with its upstream source and the licenses of the packages it serves.
A project lists the overlay first in each of its lock directories'
repositories, and for an identical version dune takes the first repository's.

opam-overlay.py projects PROJECT...  names each project whose dune-workspace
  does not pin the overlay at toolchain.json's xynologOverlay or does not list
  it first, and each source of its dune.lock fetched from off GitHub.
opam-overlay.py sources LOCK...  names each source of each lock directory
  fetched from off GitHub: a package version to add to the overlay.
opam-overlay.py check  names each entry of the pinned overlay, and its
  NOTICE.md, that differs from its derivation, and each entry whose upstream
  archive is on GitHub.
opam-overlay.py add OVERLAY NAME.VERSION...  writes those package versions'
  entries, and NOTICE.md, into the overlay checkout OVERLAY.
"""
import contextlib
import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlparse

PINS = json.loads((Path(__file__).resolve().parent / 'toolchain.json').read_text())
UPSTREAMS = [('ocaml-dune/opam-overlays', PINS['duneOverlay']),
             ('ocaml/opam-repository', PINS['opamRepository'])]
REPOSITORY = 'https://github.com/xynolog/opam-overlay'
RELEASE = REPOSITORY + '/releases/download/archives/'
FETCH_TRIES = 6
GITHUB_HOSTS = {'github.com', 'raw.githubusercontent.com'}
# Strongest first, as opam orders hashes.
HASHES = ['sha512', 'sha256', 'md5']
# Longest first, so that .tar.gz is not read as .gz.
SUFFIXES = ['.tar.bz2', '.tar.gz', '.tar.xz', '.tbz', '.tgz', '.txz', '.zip', '.tar']
URL_BLOCK = re.compile(r'^url \{(.*?)\}', re.M | re.S)
SRC = re.compile(r'(src:\s*")([^"]+)(")')


def on_github(url):
    return urlparse(url).hostname in GITHUB_HOSTS


class Entry:
    """A package version's overlay entry, derived from its upstream opam file."""

    def __init__(self, nv, upstream):
        block = URL_BLOCK.search(upstream)
        if block is None:
            raise SystemExit(f'{nv}: its opam file has no url block')
        srcs = SRC.findall(block.group(1))
        if len(srcs) != 1:
            raise SystemExit(f'{nv}: its url block has {len(srcs)} srcs, not one')
        self.nv = nv
        self.upstream_src = srcs[0][1]
        hashes = dict(re.findall(r'"(' + '|'.join(HASHES) + r')=([0-9a-f]+)"', block.group(1)))
        strongest = next((kind for kind in HASHES if kind in hashes), None)
        if strongest is None:
            raise SystemExit(f'{nv}: its url block states no checksum')
        suffix = next((s for s in SUFFIXES if urlparse(self.upstream_src).path.endswith(s)), None)
        if suffix is None:
            raise SystemExit(f'{nv}: {self.upstream_src} has no archive suffix dune unpacks by')
        self.asset = f'{strongest}-{hashes[strongest]}{suffix}'
        start, end = block.span(1)
        self.opam = (upstream[:start]
                     + SRC.sub(lambda m: m.group(1) + RELEASE + self.asset + m.group(3), block.group(1))
                     + upstream[end:])
        license = re.search(r'^license:\s*(.+)$', upstream, re.M)
        if license is None:
            raise SystemExit(f'{nv}: its opam file states no license')
        self.licenses = re.findall(r'"([^"]+)"', license.group(1))

    def path(self, overlay):
        return overlay / 'packages' / self.nv.split('.', 1)[0] / self.nv / 'opam'


def notice(entries):
    """NOTICE.md for the overlay's entries: one row per archive, in order of the first package it serves."""
    archives = {}
    for entry in sorted(entries, key=lambda entry: entry.nv):
        archives.setdefault(entry.asset, []).append(entry)
    rows = [f'| `{asset}` | {served[0].upstream_src} | '
            + '<br>'.join(f'{entry.nv}: {", ".join(entry.licenses)}' for entry in served) + ' |'
            for asset, served in archives.items()]
    return '\n'.join([
        '# Third-party archives',
        '',
        'The `archives` release of this repository holds unmodified copies of these',
        'upstream source archives. Each is under the licenses of the packages it',
        'serves, which the archive itself carries; the license of this repository',
        'covers none of them. An asset is named by the strongest checksum that the',
        "packages' opam files state for it, which dune checks on every fetch. The",
        "opam files under `packages/` are the pinned opam repositories' (CC0-1.0),",
        "each with only its url's src rewritten. xynolog/build-tools'",
        '`ocaml/opam-overlay.py` writes this file.',
        '',
        '| Asset | Upstream | Package: license |',
        '|---|---|---|',
        *rows,
        '',
    ])


def entries_in(overlay):
    return sorted(path.parent.name for path in (overlay / 'packages').glob('*/*/opam'))


def differences(overlay, upstreams):
    """Each way the overlay differs from its derivation from UPSTREAMS, each NAME.VERSION's upstream opam file."""
    found = []
    entries = []
    for nv in entries_in(overlay):
        entry = Entry(nv, upstreams[nv])
        entries.append(entry)
        if on_github(entry.upstream_src):
            found.append(f'{nv}: its archive is on GitHub ({entry.upstream_src}), so its entry serves nothing')
        if entry.path(overlay).read_text() != entry.opam:
            found.append(f'{nv}: its entry is not the pinned opam file with src {RELEASE}{entry.asset}')
    if (overlay / 'NOTICE.md').read_text() != notice(entries):
        found.append('NOTICE.md is not the one the entries derive')
    return found


def off_github(lock):
    """Each source of the lock directory fetched from off GitHub; a directory locking nothing is one failure."""
    packages = sorted(lock.glob('*.pkg'))
    if not packages:
        return [f'{lock}: locks no package']
    return [f'{lock}: {path.name} fetches {url}, off GitHub: add {path.stem} to xynolog/opam-overlay'
            for path in packages
            for url in re.findall(r'\(url\s+"?([^\s")]+)"?\)', path.read_text())
            if not on_github(url)]


def project_failures(root):
    """Each way the project fails to build through the pinned overlay."""
    workspace = (root / 'dune-workspace').read_text()
    pinned = re.findall(r'\(repository\s+\(name\s+([^)\s]+)\)\s+\(url\s+"git\+'
                        + re.escape(REPOSITORY) + r'\.git#([0-9a-f]+)"\)\)', workspace)
    found = []
    if [commit for _, commit in pinned] != [PINS['xynologOverlay']]:
        found.append(f'{root}: dune-workspace pins xynolog/opam-overlay at {[c for _, c in pinned]}, '
                     f"not ['{PINS['xynologOverlay']}']")
    else:
        name = pinned[0][0]
        for listed in re.findall(r'\(repositories\s+([^)]*)\)', workspace):
            if listed.split()[0] != name:
                found.append(f'{root}: (repositories {listed}) does not list {name}, the overlay, first')
    return found + off_github(root / 'dune.lock')


def git(repository, *arguments):
    return subprocess.run(['git', '-C', repository, *arguments], check=True, stdout=subprocess.PIPE).stdout


def fetch(repository, url, commit):
    """Fetches the commit alone into the git repository.

    GitHub now and then refuses a request it serves moments later. git's exit
    status is the same for every failure, so each one is asked again, after
    2 s and then twice as long each time, about a minute in all. A server that
    sends nothing for a minute has failed too. No filter leaves files out: git
    would ask for each of those by itself, as it is read, outside this.
    """
    for left in reversed(range(FETCH_TRIES)):
        fetched = subprocess.run(['git', '-C', repository, '-c', 'http.lowSpeedLimit=1', '-c', 'http.lowSpeedTime=60',
                                  'fetch', '--quiet', '--depth', '1', url, commit],
                                 stderr=subprocess.PIPE, text=True)
        if fetched.returncode == 0:
            return
        failure = f'{url} did not give {commit}: {fetched.stderr.strip()}'
        if not left:
            raise SystemExit(f'{failure}\nIt was asked {FETCH_TRIES} times')
        wait = 2 ** (FETCH_TRIES - left)
        print(f'{failure}\nAsking again in {wait} s', file=sys.stderr)
        time.sleep(wait)


@contextlib.contextmanager
def pinned_upstreams():
    """A git repository that holds each pinned opam repository's commit."""
    with tempfile.TemporaryDirectory() as repository:
        git(repository, 'init', '--quiet')
        for name, commit in UPSTREAMS:
            fetch(repository, f'https://github.com/{name}.git', commit)
        yield repository


def upstream_opam(upstreams, nv):
    """The opam file dune picks for NAME.VERSION from the pinned repositories."""
    path = f"packages/{nv.split('.', 1)[0]}/{nv}/opam"
    for _, commit in UPSTREAMS:
        if git(upstreams, 'ls-tree', commit, path):
            return git(upstreams, 'cat-file', 'blob', f'{commit}:{path}').decode()
    raise SystemExit(f'{nv}: neither pinned repository has it')


def report(failures, success):
    for failure in failures:
        print(failure, file=sys.stderr)
    if failures:
        raise SystemExit(1)
    print(success)


def check():
    with tempfile.TemporaryDirectory() as checkout, pinned_upstreams() as upstreams:
        git(checkout, 'init', '--quiet')
        fetch(checkout, REPOSITORY + '.git', PINS['xynologOverlay'])
        git(checkout, 'checkout', '--quiet', PINS['xynologOverlay'])
        overlay = Path(checkout)
        report(differences(overlay, {nv: upstream_opam(upstreams, nv) for nv in entries_in(overlay)}),
               'The pinned opam overlay is what the pinned opam repositories derive')


def add(overlay, nvs):
    with pinned_upstreams() as upstreams:
        for nv in nvs:
            entry = Entry(nv, upstream_opam(upstreams, nv))
            if on_github(entry.upstream_src):
                raise SystemExit(f'{nv}: its archive is on GitHub already ({entry.upstream_src})')
            entry.path(overlay).parent.mkdir(parents=True, exist_ok=True)
            entry.path(overlay).write_text(entry.opam)
        (overlay / 'NOTICE.md').write_text(
            notice([Entry(nv, upstream_opam(upstreams, nv)) for nv in entries_in(overlay)]))


def main(arguments):
    command, operands = (arguments[0], arguments[1:]) if arguments else (None, [])
    if command == 'projects' and operands:
        report([failure for root in operands for failure in project_failures(Path(root))],
               'Every project builds through the pinned opam overlay, and every locked source is on GitHub')
    elif command == 'sources' and operands:
        report([failure for lock in operands for failure in off_github(Path(lock))],
               'Every locked source is on GitHub')
    elif command == 'check' and not operands:
        check()
    elif command == 'add' and len(operands) >= 2:
        add(Path(operands[0]), operands[1:])
    else:
        raise SystemExit('usage: opam-overlay.py projects PROJECT... | sources LOCK... | check'
                         ' | add OVERLAY NAME.VERSION...')


if __name__ == '__main__':
    main(sys.argv[1:])
