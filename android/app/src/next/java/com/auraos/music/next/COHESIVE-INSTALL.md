# Strata Music 2.29.0 — The Cohesive Update

Target: `100kbrazy-a11y/auraos-music-android`, `native-next`, base release 2.28.0. Audited tree `41c4eaf5d837b6d13ffb93e10e429f5046e6d946`.

## Read first
This is an integration package, not a precompiled APK or a complete repository. It contains two complete new Kotlin files, a deterministic integration script, and a replacement for the existing native-next workflow. The integration script generates the seven revised existing Kotlin files and updates release.json without erasing past notes. The GitHub connector exposes the originals but this environment cannot clone the repository into its build container. No GitHub files were changed by the assistant. No Android build was executed here. The existing screen/rendering components are reused, not redesigned.

## GitHub-only installation
1. Open the repository, choose **native-next**, and optionally create a backup branch at the current revision.
2. Extract the ZIP. Upload the contents of the package (not the containing directory) to the repository root, preserving paths. Ideally do this in one commit. Upload the two Kotlin files, `scripts/apply-cohesive-update.py`, and `.github/workflows/native-next.yml`. The two documentation files are optional; do not replace README.md.
3. The workflow is a replacement of the existing `native-next.yml`, not a second native build workflow. If the web uploader hides `.github`, open that directory explicitly and use the existing workflow editor to replace the file. GitHub requires permission to modify workflows. If uploading in separate commits, the old build may temporarily fail because the integration is incomplete. Put the workflow in place last.
4. Commit to native-next with a message like `Strata 2.29.0 — The Cohesive Update`. Open Actions > Build native Next (test app) > the newest run. It will check the original blob hashes, integrate source, create a full source artifact, compile and sign, and run the existing smoke/decoder/speech tests. The publish job runs only after those steps pass. The existing signing credentials and Discord SDK process are reused, not changed.
5. In the run's Artifacts section, download `Strata-2.29.0-full-source` (GitHub may wrap the inner ZIP). It contains all 10 full replacement files at exact paths. Extract the inner ZIP and upload those files into native-next, replacing their existing versions. This persists the integrated source into GitHub instead of depending on the integration at build time. The script recognizes its integration markers and won't apply the same edits twice. Keep the script and workflow for this update. Once integrated, a future feature release should remove the integration step from the workflow (or revise the script for the new version); the script intentionally refuses a different newest release number.
6. Check the `Strata-Music-Next-apk` artifact. If all existing CI tests pass, the workflow publishes `next-v2.29.0` and refreshes the existing `next` release if present. Install the signed APK over the existing Next app; do not uninstall. This update stays in `com.auraos.music.next` and does not take over the legacy package.

## Easier local Git route (if you have a checkout)
```sh
git switch native-next
git pull --ff-only
# Extract ZIP contents into the existing repo root. Don't put them into a nested cohesive-update folder.
python3 scripts/apply-cohesive-update.py --check
python3 scripts/apply-cohesive-update.py --artifact /tmp/Strata-2.29.0-full-source.zip
git diff --stat
git add android/app/src/next scripts/apply-cohesive-update.py .github/workflows/native-next.yml
git commit -m 'Strata 2.29.0 — The Cohesive Update'
git push origin native-next
```
The script validates all input files before changing any. It refuses a changed base unless you explicitly use `--allow-changed-base` after reviewing source differences. The release history is preserved. Keep the original branch backup until the APK has been tested.

## What to test on the phone
- Long press an album, artist, playlist and Favorites; compare these menus with page menus. Use a song from a filtered list, search result, Now Playing, queue, and playlist. Confirm each action targets the right item and no repeated action labels conflict.
- Select two songs inside an album; choose Select All. Confirm only album songs are selected. Repeat inside a filtered Songs view, playlist and search. Select from a playlist, remove from this playlist, and confirm the underlying audio stays intact.
- Export a single song and a 3-song album, including two songs with identical names. Try Original, Opus, AAC, FLAC and WAV as the device supports; inspect audio and file tags. Confirm the new temporary directories do not delete previous exports. Share a prepared single audio file and a multi-song ZIP; save to a chosen folder and to Music. Ensure playback stays smooth during export.
- Stop an export part-way through; verify previously completed files are retained. Close the export sheet, then reopen it via the export status indicator or Settings > Library > Exports. Inspect partial failures. The app process must stay alive; this is not a persistent Android foreground service or a job that resumes after force-stop/reboot. Test the folder picker on Android 7–9 and 10+.
- Export an album Music Pack and re-import it using a separate test library. Export Lyrics & metadata and inspect LRC, enhanced LRC, original timestamps, plain text, JSON. This separate ZIP doesn't automatically re-import and Music Packs retain their existing schema.
- Edit shared metadata for two tracks with different titles. Confirm blank fields aren't changed. Change artwork and use existing album artwork lookup; import lyrics; test song radio. Back up music before testing destructive operations.
- Pair a computer with Sphere. Use Play on and Send to, check remote-only songs don't show local destructive actions, and confirm queue-only deletion doesn't delete audio.
- Test portrait/landscape, different themes, motion off, glass off and on, and text scaling. Existing localization table has not been translated for new labels.

## Important limitations
The code is an implementation candidate, not a verified release. The installer has exact anchors checked against the audited branch, but a real Kotlin/Gradle build and phone UX testing are required. Existing test suite is not comprehensive coverage of new features. Export cancellation is cooperative between files, not instant cancellation of the active codec. One export runs at a time in the app process. Artwork and metadata changes use the existing store and may move audio files. Remote-only tracks are not automatically fetched for export. The archive does not include any signing keys, secrets, media, or user library data. Existing UI styling is reused, including expressive artwork shapes, glass, haptics and motion, rather than adding another UI framework. New labels use the existing T/Lang mechanism with English text; additional translations can be added later.

## Files included / generated
Included: `CohesiveActions.kt`, `CohesiveExports.kt`, integration script, native-next workflow, instructions and release notes.
Generated: `Ui.kt`, `Library.kt`, `PlayerUi.kt`, `Exporter.kt`, `Packs.kt`, `NextActivity.kt`, `SettingsScreen.kt`, `release.json`, and the two new Kotlin files.
