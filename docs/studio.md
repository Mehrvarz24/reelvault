# Studio 0.5

## Review a lesson or edit

Select the notebook icon on a ready video. Focus the text field to pause at the
current position. Save a private note to flag work for another editor, or choose
**Public chapter** to put a title in the signed player. The selector resets to
private after each submission. A chapter appears in subsequent page loads,
including on older links that still work. Anyone with admin access can see all
notes. JSON exports contain private notes as well as chapters.

Click a timestamp to jump back. Loop replays three seconds on each side of the
current point, clipped at the beginning and end. Use the check mark to resolve
or reopen a note. Sharing a marker fills in the start time without putting
the note text in the URL. The player reads the optional fragment `#t=12.5` in
seconds. It takes priority over resume. Raw HLS links do not include this hint.

All routes below require the same bearer key as the upload API. Each path is
relative to `/v1/videos/{id}`.

| Method and path | Behavior |
|---|---|
| GET /markers | Ordered notes and chapters under data |
| POST /markers | JSON with at in seconds, text (1–400 characters) and kind (note by default or chapter). Returns 201 with id. |
| PATCH /markers/{mid} | JSON with done set to true or false. Notes only. |
| DELETE /markers/{mid} | Remove the marker. Deleting a video also clears its markers. |

The marker.created event carries id, marker_id, kind and at. It omits editor
text. Chapter times must be unique within the video.

## Share for a limited data plan

New conversions measure the actual TS bytes of each rendition. When the source
has sound, FFmpeg also writes a separate mono AAC stream targeting 48 kb/s.
This consumes extra disk space. The adaptive master remains video-only in its
choice of variants, with sound included where available.

Enter a decimal MB budget in Share. Studio selects the highest resolution whose
complete segment payload fits, then tries audio only. If nothing fits it reports
the minimum and disables link generation. A manual selection clears the budget.
These numbers cover a single full playback. They omit images, manifests,
player code, network overhead, seeks and retries. They do not enforce a quota.

POST /v1/videos/{id}/playback accepts mode=auto (default), mode=audio or a
rendition name such as mode=360p. Unavailable modes return 422. The result
includes both the selected HLS URL and an embed URL. Modes and start times
are playback preferences. A valid token still authorizes the entire video, so
do not use audio mode as a permission boundary.

## Upgrade and extension

Stop the service and back up the data directory and .env. Keep the existing
credentials and storage paths. Startup adds the markers table and audio_bytes
column. Old videos retain playback and gain review tools. For measured sizes
and audio-only streams, upload the original again as a new video. Keep the old
video if links or stats need to be preserved. Update any custom nginx HLS
allow-list to handle audio/index.m3u8 and audio/seg_*.ts.

Inside reelvault/static/studio, add a locale by copying fa.js, translating
the values and registering the code in locale.js. Include the code in rtl
where appropriate. English keys are the fallback. Each client loads only its
active translation. Keep translation files trusted and plain text.
For a palette, add an entry in preferences.js, a matching data-theme and
data-choice pair in themes.css and translations for the display name. No
frontend build step or external fonts are required.
