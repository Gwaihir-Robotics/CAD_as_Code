#!/usr/bin/env python3
"""Archive review screenshots to one shared Google Cloud Storage bucket.

One bucket holds every project, so a year can be reviewed project by project:

    gs://<bucket>/<project>/<YYYY>/<MM>/<YYYYMMDDTHHMMSSZ>__<subject>__<label>.png
    gs://<bucket>/<project>/<YYYY>/<MM>/<same name>.json      (sidecar: note, git commit, sha256)

The timestamp is the image's modification time in UTC, so a render uploaded
later still sorts where it was made. Names are lowercase kebab-case.

    screenshot_archive.py put render.png --subject ira-76 --label section --note "first layout"
    screenshot_archive.py put out/*.png --subject fixture-plate      # label defaults to each file's name
    screenshot_archive.py list --project motor-pipeline --year 2026
    screenshot_archive.py gallery --project motor-pipeline --year 2026 --out /tmp/review
    screenshot_archive.py backfill output --exclude '*-print.jpg'    # catch up on pictures made before the archive
    screenshot_archive.py flush                                      # retry uploads that failed offline
    screenshot_archive.py where                                      # show the resolved settings

Settings live outside the repo, because the bucket is yours and this repo is
public. Resolution order:

1. environment: CAD_SCREENSHOT_BUCKET, CAD_SCREENSHOT_ACCOUNT, CAD_SCREENSHOT_PROJECT
2. ~/.config/cad-as-code/screenshots.json: {"bucket": "...", "gcloud_account": "..."}

With no bucket configured, `put` says so and exits 0: archiving never blocks
CAD work. A failed upload is kept in ~/.cache/cad-as-code/screenshot-outbox
and `flush` sends it later. Uploads never overwrite (`--no-clobber`).

Standard library only; shells out to `gcloud storage`. The bucket should be
private (uniform access, public access prevention). This tool never changes
permissions and never makes a link public.
"""
import argparse
import datetime as dt
import fnmatch
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCHEMA = 'cad-screenshot/1'
IMAGE_SUFFIXES = ('.png', '.jpg', '.jpeg', '.webp', '.gif', '.svg', '.pdf')
CONFIG_PATH = Path(os.environ.get('XDG_CONFIG_HOME', Path.home() / '.config')) / 'cad-as-code' / 'screenshots.json'
OUTBOX = Path(os.environ.get('XDG_CACHE_HOME', Path.home() / '.cache')) / 'cad-as-code' / 'screenshot-outbox'


def slug(text):
    """Lowercase kebab-case: letters, digits and single hyphens."""
    s = re.sub(r'[^a-z0-9]+', '-', str(text or '').lower()).strip('-')
    return s[:80].strip('-')


def load_settings(env=None, config_path=None):
    env = os.environ if env is None else env
    path = Path(config_path) if config_path else CONFIG_PATH
    cfg = json.loads(path.read_text()) if path.exists() else {}
    return {
        'bucket': (env.get('CAD_SCREENSHOT_BUCKET') or cfg.get('bucket') or '').removeprefix('gs://').strip('/'),
        'account': env.get('CAD_SCREENSHOT_ACCOUNT') or cfg.get('gcloud_account') or '',
        'project': env.get('CAD_SCREENSHOT_PROJECT') or '',
        'config_path': str(path),
    }


def git_info(start):
    """Repository facts for the sidecar; empty when the file is not in a repository."""
    def run(*args):
        try:
            r = subprocess.run(['git', '-C', str(start), *args], capture_output=True, text=True, timeout=10)
            return r.stdout.strip() if r.returncode == 0 else ''
        except (OSError, subprocess.TimeoutExpired):
            return ''
    top = run('rev-parse', '--show-toplevel')
    if not top:
        return {}
    return {'repo': Path(top).name, 'root': top, 'branch': run('rev-parse', '--abbrev-ref', 'HEAD'),
            'commit': run('rev-parse', '--short=12', 'HEAD'), 'dirty': bool(run('status', '--porcelain'))}


def default_project(image, settings, cwd=None):
    """Explicit setting, else the repository the work is in, else the working folder."""
    if settings.get('project'):
        return slug(settings['project'])
    cwd = Path(cwd or Path.cwd())
    for start in (cwd, Path(image).resolve().parent):
        info = git_info(start)
        if info:
            return slug(info['repo'])
    return slug(cwd.name)


def object_name(project, captured, subject='', label='', suffix='.png'):
    stamp = captured.astimezone(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    parts = [stamp] + [p for p in (slug(subject), slug(label)) if p]
    return f'{slug(project)}/{stamp[:4]}/{stamp[4:6]}/' + '__'.join(parts) + suffix.lower()


def plan(image, settings, project=None, subject='', label='', note='', cwd=None, info=None):
    """Where one image goes and what its sidecar says. Reads the file, uploads nothing.

    `info` is the result of git_info() when the caller already has it (a batch of files).
    """
    image = Path(image).resolve()
    if not image.is_file():
        raise FileNotFoundError(image)
    if image.suffix.lower() not in IMAGE_SUFFIXES:
        raise ValueError(f'{image.name}: not an image type this archive takes {IMAGE_SUFFIXES}')
    cwd = Path(cwd or Path.cwd())
    captured = dt.datetime.fromtimestamp(image.stat().st_mtime, dt.timezone.utc)
    project = slug(project) if project else default_project(image, settings, cwd)
    name = object_name(project, captured, subject, label or image.stem, image.suffix)
    if info is None:
        info = git_info(cwd) or git_info(image.parent)
    relative = ''
    if info:
        try:
            relative = str(image.relative_to(Path(info['root']).resolve()))
        except ValueError:
            relative = ''
    data = image.read_bytes()
    sidecar = {'schema': SCHEMA, 'project': project, 'subject': slug(subject), 'label': slug(label or image.stem),
               'note': note, 'captured_at': captured.strftime('%Y-%m-%dT%H:%M:%SZ'), 'object': name,
               'original_name': image.name, 'path_in_repo': relative, 'bytes': len(data),
               'sha256': hashlib.sha256(data).hexdigest(),
               'git': {k: info[k] for k in ('repo', 'branch', 'commit', 'dirty')} if info else None}
    return {'image': image, 'object': name, 'sidecar': sidecar}


def gcloud(args, settings, runner=subprocess.run):
    cmd = ['gcloud', 'storage', *args]
    if settings.get('account'):
        cmd.append('--account=' + settings['account'])
    return runner(cmd, capture_output=True, text=True, timeout=300)


def upload(item, settings, runner=subprocess.run):
    """Send the image, then its sidecar. Returns (ok, message)."""
    base = f'gs://{settings["bucket"]}/{item["object"]}'
    with tempfile.TemporaryDirectory() as tmp:
        side = Path(tmp) / 'sidecar.json'
        side.write_text(json.dumps(item['sidecar'], indent=2) + '\n')
        for src, dst in ((item['image'], base), (side, base + '.json')):
            try:
                r = gcloud(['cp', '--no-clobber', str(src), dst], settings, runner)
            except (OSError, subprocess.TimeoutExpired) as exc:
                return False, f'{type(exc).__name__}: {exc}'
            if r.returncode != 0:
                return False, (r.stderr or r.stdout or 'gcloud failed').strip().splitlines()[-1]
    return True, base


def queue(item, outbox=None):
    """Keep a failed upload: a copy of the image and its sidecar, to send with `flush`."""
    outbox = Path(outbox or OUTBOX)
    outbox.mkdir(parents=True, exist_ok=True)
    stem = item['object'].replace('/', '___')
    shutil.copy2(item['image'], outbox / stem)
    (outbox / (stem + '.json')).write_text(json.dumps(item['sidecar'], indent=2) + '\n')
    return outbox / stem


def put(images, settings, project=None, subject='', label='', note='', dry_run=False, runner=subprocess.run,
        outbox=None, out=print):
    if not settings.get('bucket'):
        out(f'screenshot archive not configured (set CAD_SCREENSHOT_BUCKET or write {settings["config_path"]}); skipped')
        return []
    results = []
    for image in images:
        item = plan(image, settings, project, subject, label if len(images) == 1 else '', note)
        target = f'gs://{settings["bucket"]}/{item["object"]}'
        if dry_run:
            out('would upload ' + target)
            results.append({'object': item['object'], 'status': 'dry-run'})
            continue
        ok, message = upload(item, settings, runner)
        if ok:
            out('archived ' + target)
            results.append({'object': item['object'], 'status': 'archived'})
        else:
            kept = queue(item, outbox)
            out(f'upload failed ({message}); kept in {kept}. Run `flush` later.')
            results.append({'object': item['object'], 'status': 'queued'})
    return results


def backfill(directory, settings, project=None, subject='', exclude=(), dry_run=False, runner=subprocess.run,
             cwd=None, out=print):
    """Archive the pictures already under a folder, each at the time it was made.

    Subject defaults to the first folder under `directory` (a design or SKU), and the label to the
    rest of the path. All files go up in one recursive, no-overwrite copy. Sidecars are marked
    `backfilled` and carry no commit, because the commit at capture time is not known.
    """
    if not settings.get('bucket'):
        out(f'screenshot archive not configured (set CAD_SCREENSHOT_BUCKET or write {settings["config_path"]}); skipped')
        return []
    directory = Path(directory).resolve()
    cwd = Path(cwd or Path.cwd())
    info = git_info(cwd) or git_info(directory)
    project = slug(project) if project else default_project(directory / 'x', settings, cwd)
    today = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d')
    items, seen = [], set()
    for image in sorted(p for p in directory.rglob('*') if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES):
        rel = image.relative_to(directory)
        if any(fnmatch.fnmatch(str(rel), pattern) or fnmatch.fnmatch(image.name, pattern) for pattern in exclude):
            continue
        parts = rel.with_suffix('').parts
        sub = subject or (parts[0] if len(parts) > 1 else directory.name)
        rest = '-'.join(parts[1:] if (len(parts) > 1 and not subject) else parts)
        label = slug(rest)
        if len(label) > 60:                       # keep long paths distinct after trimming
            label = label[:60].strip('-') + '-' + hashlib.sha1(rest.encode()).hexdigest()[:6]
        item = plan(image, settings, project, sub, label, f'backfilled from {rel}', cwd, info or {})
        base, n = item['object'], 2
        while item['object'] in seen:
            stem, dot, suffix = base.rpartition('.')
            item['object'] = f'{stem}-{n}{dot}{suffix}'
            n += 1
        seen.add(item['object'])
        item['sidecar'].update(object=item['object'], backfilled=True, backfilled_on=today)
        if item['sidecar'].get('git'):
            item['sidecar']['git'].update(branch=None, commit=None, dirty=None)
        items.append(item)
    if not items:
        out('nothing to backfill')
        return []
    stamps = sorted(i['sidecar']['captured_at'] for i in items)
    size = sum(i['sidecar']['bytes'] for i in items)
    summary = (f'{len(items)} pictures, {size / 1e6:.1f} MB, captured {stamps[0][:10]} to {stamps[-1][:10]}, '
               f'into gs://{settings["bucket"]}/{project}/')
    if dry_run:
        out('would backfill ' + summary)
        for i in items[:5]:
            out('  ' + i['object'])
        return [{'object': i['object'], 'status': 'dry-run'} for i in items]
    with tempfile.TemporaryDirectory() as tmp:
        for i in items:
            target = Path(tmp) / i['object']
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(i['image'], target)
            Path(str(target) + '.json').write_text(json.dumps(i['sidecar'], indent=2) + '\n')
        try:
            r = gcloud(['cp', '--no-clobber', '--recursive', str(Path(tmp) / project), f'gs://{settings["bucket"]}/'],
                       settings, lambda cmd, **kw: runner(cmd, **{**kw, 'timeout': 3600}))
        except (OSError, subprocess.TimeoutExpired) as exc:
            out(f'backfill failed: {type(exc).__name__}: {exc}')
            return []
        if r.returncode != 0:
            out('backfill failed: ' + (r.stderr or r.stdout or 'gcloud failed').strip().splitlines()[-1])
            return []
    out('backfilled ' + summary)
    return [{'object': i['object'], 'status': 'archived'} for i in items]


def flush(settings, runner=subprocess.run, outbox=None, out=print):
    outbox = Path(outbox or OUTBOX)
    sent = 0
    for side in sorted(outbox.glob('*.json')) if outbox.exists() else []:
        image = side.with_suffix('')
        if not image.exists():
            continue
        sidecar = json.loads(side.read_text())
        ok, message = upload({'image': image, 'object': sidecar['object'], 'sidecar': sidecar}, settings, runner)
        if ok:
            image.unlink()
            side.unlink()
            sent += 1
            out('archived ' + message)
        else:
            out(f'still failing: {sidecar["object"]} ({message})')
    out(f'{sent} sent from the outbox')
    return sent


def listing(settings, project, year=None, runner=subprocess.run):
    prefix = f'gs://{settings["bucket"]}/{slug(project)}/' + (f'{year}/' if year else '')
    r = gcloud(['ls', prefix + '**'], settings, runner)
    if r.returncode != 0:
        return []
    return [line.strip() for line in r.stdout.splitlines() if line.strip().lower().endswith(IMAGE_SUFFIXES)]


def gallery(settings, project, out_dir, year=None, runner=subprocess.run, out=print):
    """Download one project (or one year of it) and write a static index.html, newest month first."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    prefix = f'gs://{settings["bucket"]}/{slug(project)}' + (f'/{year}' if year else '')
    r = gcloud(['rsync', '--recursive', prefix, str(out_dir)], settings, runner)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip())
    index = write_index(out_dir, slug(project), year)
    out(f'gallery written to {index}')
    return index


def write_index(out_dir, project, year=None):
    out_dir = Path(out_dir)
    months = {}
    for image in sorted(p for p in out_dir.rglob('*') if p.suffix.lower() in IMAGE_SUFFIXES):
        side = Path(str(image) + '.json')
        meta = json.loads(side.read_text()) if side.exists() else {}
        months.setdefault(image.name[:6], []).append((image, meta))
    title = f'{project} screenshots' + (f', {year}' if year else '')
    body = [f'<!doctype html><meta charset="utf-8"><title>{html.escape(title)}</title>',
            '<style>body{font:14px system-ui;margin:24px;background:#fafafa;color:#222}'
            'h2{margin-top:32px;border-bottom:1px solid #ccc}'
            '.g{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:16px}'
            'figure{margin:0;background:#fff;border:1px solid #ddd;padding:8px}'
            'img{width:100%;height:auto}figcaption{font-size:12px;margin-top:6px;word-break:break-word}</style>',
            f'<h1>{html.escape(title)}</h1>']
    for month in sorted(months, reverse=True):
        body.append(f'<h2>{month[:4]}-{month[4:]}</h2><div class="g">')
        for image, meta in months[month]:
            rel = html.escape(str(image.relative_to(out_dir)))
            git = meta.get('git') or {}
            caption = ' · '.join(x for x in (meta.get('captured_at', image.name[:16]), meta.get('subject'),
                                             meta.get('label'), git.get('commit'), meta.get('note')) if x)
            shown = f'<img loading="lazy" src="{rel}">' if image.suffix.lower() != '.pdf' else 'PDF'
            body.append(f'<figure><a href="{rel}">{shown}</a><figcaption>{html.escape(caption)}</figcaption></figure>')
        body.append('</div>')
    index = out_dir / 'index.html'
    index.write_text('\n'.join(body) + '\n')
    return index


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('put', help='archive one or more images')
    p.add_argument('images', nargs='+')
    p.add_argument('--project', help='top-level folder; defaults to the git repository name')
    p.add_argument('--subject', default='', help='what is shown: a design, part or SKU id')
    p.add_argument('--label', default='', help='which view; defaults to the file name')
    p.add_argument('--note', default='', help='one line on why this was captured')
    p.add_argument('--dry-run', action='store_true')
    p = sub.add_parser('backfill', help='archive pictures that already exist under a folder')
    p.add_argument('directory')
    p.add_argument('--project', help='top-level folder; defaults to the git repository name')
    p.add_argument('--subject', default='', help='one subject for all; default is the first folder under the directory')
    p.add_argument('--exclude', action='append', default=[], metavar='GLOB', help='skip matching paths or names')
    p.add_argument('--dry-run', action='store_true')
    sub.add_parser('flush', help='retry uploads kept in the outbox')
    p = sub.add_parser('list', help='list archived images of a project')
    p.add_argument('--project', required=True)
    p.add_argument('--year')
    p = sub.add_parser('gallery', help='download a project and write a static index.html')
    p.add_argument('--project', required=True)
    p.add_argument('--year')
    p.add_argument('--out', required=True)
    sub.add_parser('where', help='show the resolved settings')
    args = parser.parse_args(argv)
    settings = load_settings()
    if args.command == 'put':
        put(args.images, settings, args.project, args.subject, args.label, args.note, args.dry_run)
    elif args.command == 'backfill':
        backfill(args.directory, settings, args.project, args.subject, args.exclude, args.dry_run)
    elif args.command == 'flush':
        flush(settings)
    elif args.command == 'list':
        print('\n'.join(listing(settings, args.project, args.year)))
    elif args.command == 'gallery':
        gallery(settings, args.project, args.out, args.year)
    else:
        print(json.dumps({**settings, 'outbox': str(OUTBOX)}, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
