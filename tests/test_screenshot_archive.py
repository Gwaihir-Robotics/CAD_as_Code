import datetime as dt, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import screenshot_archive as sa

PNG = bytes.fromhex('89504e470d0a1a0a') + b'not-a-real-image'


class Runner:
    """Stands in for subprocess.run on gcloud; records commands and returns a chosen code."""
    def __init__(self, code=0, stdout=''):
        self.code, self.stdout, self.calls = code, stdout, []

    def __call__(self, cmd, **kwargs):
        self.calls.append(cmd)
        return subprocess.CompletedProcess(cmd, self.code, self.stdout, 'boom' if self.code else '')


class ScreenshotArchiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.image = self.dir / 'Section View.PNG'
        self.image.write_bytes(PNG)
        when = dt.datetime(2026, 11, 10, 4, 15, 30, tzinfo=dt.timezone.utc).timestamp()
        os.utime(self.image, (when, when))
        self.settings = {'bucket': 'shots', 'account': 'me@example.com', 'project': '', 'config_path': 'cfg'}
        self.lines = []

    def tearDown(self):
        self.tmp.cleanup()

    def test_slug_is_lowercase_kebab(self):
        self.assertEqual(sa.slug('IRA-76 / Section_View!'), 'ira-76-section-view')
        self.assertEqual(sa.slug(None), '')

    def test_object_name_convention(self):
        when = dt.datetime(2026, 3, 7, 23, 59, 1, tzinfo=dt.timezone(dt.timedelta(hours=-6)))
        # The stamp and the folders are UTC, so an evening capture files under the next day.
        self.assertEqual(sa.object_name('Motor Pipeline', when, 'IRA 76', 'Half Section', '.PNG'),
                         'motor-pipeline/2026/03/20260308T055901Z__ira-76__half-section.png')
        self.assertEqual(sa.object_name('p', when, '', '', '.jpg'), 'p/2026/03/20260308T055901Z.jpg')

    def test_plan_uses_the_file_time_and_never_absolute_paths(self):
        item = sa.plan(self.image, self.settings, project='demo', subject='plate', note='why', cwd=self.dir)
        self.assertEqual(item['object'], 'demo/2026/11/20261110T041530Z__plate__section-view.png')
        side = item['sidecar']
        self.assertEqual((side['schema'], side['captured_at'], side['bytes']), (sa.SCHEMA, '2026-11-10T04:15:30Z', len(PNG)))
        self.assertNotIn(str(self.dir), json.dumps(side))
        with self.assertRaises(ValueError):
            other = self.dir / 'notes.txt'; other.write_text('x'); sa.plan(other, self.settings, project='demo')

    def test_settings_come_from_the_environment_before_the_file(self):
        cfg = self.dir / 'screenshots.json'
        cfg.write_text(json.dumps({'bucket': 'gs://from-file/', 'gcloud_account': 'file@example.com'}))
        self.assertEqual(sa.load_settings({}, cfg)['bucket'], 'from-file')
        got = sa.load_settings({'CAD_SCREENSHOT_BUCKET': 'from-env', 'CAD_SCREENSHOT_PROJECT': 'P'}, cfg)
        self.assertEqual((got['bucket'], got['account'], got['project']), ('from-env', 'file@example.com', 'P'))
        self.assertEqual(sa.load_settings({}, self.dir / 'missing.json')['bucket'], '')

    def test_put_uploads_image_then_sidecar_without_overwriting(self):
        run = Runner()
        result = sa.put([self.image], self.settings, 'demo', 'plate', 'iso', runner=run, out=self.lines.append)
        self.assertEqual(result, [{'object': 'demo/2026/11/20261110T041530Z__plate__iso.png', 'status': 'archived'}])
        self.assertEqual(len(run.calls), 2)
        for call in run.calls:
            self.assertEqual(call[:4], ['gcloud', 'storage', 'cp', '--no-clobber'])
            self.assertEqual(call[-1], '--account=me@example.com')
        self.assertTrue(run.calls[0][5].endswith('__plate__iso.png'))
        self.assertTrue(run.calls[1][5].endswith('__plate__iso.png.json'))

    def test_unconfigured_or_dry_run_touches_nothing(self):
        run = Runner()
        self.assertEqual(sa.put([self.image], dict(self.settings, bucket=''), runner=run, out=self.lines.append), [])
        self.assertIn('not configured', self.lines[-1])
        sa.put([self.image], self.settings, 'demo', dry_run=True, runner=run, out=self.lines.append)
        self.assertEqual(run.calls, [])
        self.assertTrue(self.lines[-1].startswith('would upload gs://shots/demo/2026/11/'))

    def test_failed_upload_is_queued_and_flush_sends_it(self):
        outbox = self.dir / 'outbox'
        result = sa.put([self.image], self.settings, 'demo', 'plate', runner=Runner(code=1), outbox=outbox, out=self.lines.append)
        self.assertEqual(result[0]['status'], 'queued')
        self.assertEqual(len(list(outbox.iterdir())), 2)
        self.assertEqual(sa.flush(self.settings, runner=Runner(code=1), outbox=outbox, out=self.lines.append), 0)
        self.assertEqual(len(list(outbox.iterdir())), 2)
        run = Runner()
        self.assertEqual(sa.flush(self.settings, runner=run, outbox=outbox, out=self.lines.append), 1)
        self.assertEqual(list(outbox.iterdir()), [])
        self.assertTrue(run.calls[0][5].startswith('gs://shots/demo/2026/11/20261110T041530Z__plate__'))

    def test_backfill_stages_everything_and_uploads_once(self):
        root = self.dir / 'output'
        when = dt.datetime(2026, 9, 21, 12, 0, 0, tzinfo=dt.timezone.utc).timestamp()
        for rel in ('api-4310/r01/review.png', 'api-4310/r01/review-print.jpg', 'api-4310/r02/dfm/housing.png', 'loose.png'):
            f = root / rel; f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(PNG + rel.encode()); os.utime(f, (when, when))
        staged = {}
        def run(cmd, **kwargs):
            source = Path(cmd[5])
            staged.update({str(p.relative_to(source.parent)): p.read_text() if p.suffix == '.json' else None
                           for p in source.rglob('*') if p.is_file()})
            run.calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, '', '')
        run.calls = []
        result = sa.backfill(root, self.settings, project='demo', exclude=['*-print.jpg'], runner=run, cwd=self.dir, out=self.lines.append)
        self.assertEqual(len(run.calls), 1)                       # one recursive copy, not one per file
        self.assertEqual(run.calls[0][:5], ['gcloud', 'storage', 'cp', '--no-clobber', '--recursive'])
        self.assertEqual(run.calls[0][6:], ['gs://shots/', '--account=me@example.com'])
        names = sorted(k for k in staged if not k.endswith('.json'))
        self.assertEqual(names, ['demo/2026/09/20260921T120000Z__api-4310__r01-review.png',
                                 'demo/2026/09/20260921T120000Z__api-4310__r02-dfm-housing.png',
                                 'demo/2026/09/20260921T120000Z__output__loose.png'])
        self.assertEqual([r['status'] for r in result], ['archived'] * 3)
        side = json.loads(staged['demo/2026/09/20260921T120000Z__api-4310__r01-review.png.json'])
        self.assertTrue(side['backfilled'])
        self.assertEqual(side['note'], 'backfilled from api-4310/r01/review.png')
        self.assertIn('backfilled 3 pictures', self.lines[-1])
        dry = Runner()
        sa.backfill(root, self.settings, project='demo', dry_run=True, runner=dry, cwd=self.dir, out=self.lines.append)
        self.assertEqual(dry.calls, [])

    def test_listing_keeps_images_and_gallery_index_groups_by_month(self):
        run = Runner(stdout='gs://shots/demo/2026/11/a.png\ngs://shots/demo/2026/11/a.png.json\n')
        self.assertEqual(sa.listing(self.settings, 'Demo', 2026, runner=run), ['gs://shots/demo/2026/11/a.png'])
        self.assertEqual(run.calls[0][3], 'gs://shots/demo/2026/**')
        month = self.dir / 'g' / '11'; month.mkdir(parents=True)
        (month / '20261110T041530Z__plate__iso.png').write_bytes(PNG)
        (month / '20261110T041530Z__plate__iso.png.json').write_text(json.dumps(
            {'captured_at': '2026-11-10T04:15:30Z', 'subject': 'plate', 'label': 'iso', 'note': 'first <look>'}))
        text = sa.write_index(self.dir / 'g', 'demo', 2026).read_text()
        self.assertIn('<h2>2026-11</h2>', text)
        self.assertIn('first &lt;look&gt;', text)
        self.assertIn('src="11/20261110T041530Z__plate__iso.png"', text)


if __name__ == '__main__':
    unittest.main()
