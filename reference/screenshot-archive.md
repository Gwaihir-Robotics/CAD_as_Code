# Screenshot archive

Review screenshots go to **one private Google Cloud Storage bucket shared by
every project**, so a year of work can be looked back over project by project.
The tool is `tools/screenshot_archive.py`: standard library only, and it shells
out to `gcloud storage`.

## When to archive

Archive an image when you rendered or captured it **to look at the model**: to
check a change, to compare options, or to show the user. That is the picture a
year-in-review wants.

- Do archive: the section you inspected before saying "this fits", the
  before and after of a fix, the view sent for review, a failed result worth
  remembering.
- Do not archive: every frame of a batch, regenerated marketing renders, or a
  picture nobody looked at.
- Never archive: anything showing credentials or a private page that is not
  the CAD under review.

Archiving is a side effect and must never block the CAD work. With no bucket
configured the tool says so and exits 0. A failed upload is kept locally and
sent later with `flush`.

## Layout and names

```
gs://<bucket>/<project>/<YYYY>/<MM>/<YYYYMMDDTHHMMSSZ>__<subject>__<label>.png
gs://<bucket>/<project>/<YYYY>/<MM>/<same name>.json
```

| Part | Meaning | Default |
|---|---|---|
| `project` | one folder per project | the git repository's folder name |
| `YYYY/MM` | year and month of capture, UTC | from the image's modification time |
| timestamp | capture time, UTC, sortable | the image's modification time |
| `subject` | what is shown: a design, part or SKU id | empty, and then left out |
| `label` | which view: `section`, `iso`, `exploded` | the file name |

Names are lowercase kebab-case. The timestamp is when the picture was made, not
when it was uploaded, so a late upload still sorts correctly. Uploads never
overwrite an existing object.

The `.json` sidecar carries what the file name cannot: the one-line note, the
git repository, branch and commit, whether the tree was dirty, the path inside
the repository, the byte count and the SHA-256. It holds no absolute path, user
name or host name.

## Commands

```sh
T=~/.claude/skills/cad-as-code/tools/screenshot_archive.py

python3 $T put out/section.png --subject ira-76 --label section --note "first layout, 26 mm stack"
python3 $T put renders/*.png --subject fixture-plate          # label = each file's name
python3 $T put shot.png --dry-run                             # print the target, upload nothing
python3 $T list --project motor-pipeline --year 2026
python3 $T gallery --project motor-pipeline --year 2026 --out /tmp/review-2026   # download + index.html
python3 $T backfill output --exclude '*-print.jpg' --dry-run  # catch up on pictures that already exist
python3 $T flush                                              # retry the local outbox
python3 $T where                                              # resolved settings
```

`gallery` downloads one project, or one year of it, and writes a static
`index.html` grouped by month with each sidecar's note as the caption. That
page is the year in review.

## Catching up on older work

`backfill <folder>` archives the pictures already under a folder, each filed
at the time it was made. The subject is the first folder under it, usually a
design or SKU, and the label is the rest of the path. Everything goes up in
one recursive copy that never overwrites, so it is safe to run again.
Sidecars are marked `backfilled` and carry no commit, because the commit at
capture time is unknown. Leave out vendor photos, customer-supplied images
and print duplicates with `--exclude`; run `--dry-run` first.

## Settings

The bucket name is not in this repository. Resolution order:

1. Environment: `CAD_SCREENSHOT_BUCKET`, `CAD_SCREENSHOT_ACCOUNT` (the gcloud
   account to upload as), `CAD_SCREENSHOT_PROJECT` (override the project folder).
2. `~/.config/cad-as-code/screenshots.json`:

   ```json
   {"bucket": "your-bucket-name", "gcloud_account": "you@example.com"}
   ```

Naming the account keeps uploads working when another gcloud account is the
active one on the machine.

## Creating the bucket

One bucket, private, in a project with billing:

```sh
gcloud storage buckets create gs://your-bucket-name --project=<project-id> \
  --location=US --uniform-bucket-level-access --public-access-prevention
```

Keep it private. The tool never changes permissions, never signs a URL and
never makes an object public. Share a picture by downloading it.

## Checks

`python3 -m unittest tests.test_screenshot_archive` covers the naming
convention, settings order, the no-overwrite upload, the offline outbox and the
gallery index, with gcloud replaced by a stub.
