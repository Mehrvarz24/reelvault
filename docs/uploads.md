# Resumable uploads

Use this API from a trusted backend or the first-party admin page over HTTPS.
All requests require `Authorization: Bearer <admin API key>`. Keep the original
`POST /v1/videos` for one-shot multipart clients. This sequential protocol is
specific to Reelvault. A tus client needs an adapter.

| Method and path | Contract |
|---|---|
| POST /v1/uploads | JSON with filename, byte size, optional title and metadata object. Returns 201 with id, chunk_size and offset. |
| GET /v1/uploads | Incomplete transfers, newest update first, without digests. |
| GET /v1/uploads/{id} | Current committed byte offset and ordered SHA-256 hashes (lowercase hex). |
| PATCH /v1/uploads/{id} | Raw bytes, Upload-Offset header. Send exactly min(chunk_size, size - offset) bytes. Returns updated offset. |
| POST /v1/uploads/{id}/complete | Requires every byte. Returns the video id. Safe to repeat while the video exists. |
| DELETE /v1/uploads/{id} | Discard a pending transfer and remove its partial file. Returns 204. |

After a lost response or HTTP 409, GET the transfer again. Check the original file
size and verify all newly acknowledged chunks before sending more. A client cannot
identify a changed suffix it has never sent. Use the same original file. Chunk
length errors return 422 and over-limit requests return 413. After a lost completion
response, retry completion with the same id. If upload lookup returns 404, also
check GET /v1/videos/{id} in case another client completed it.

The Studio client sends at most two files concurrently with 4 MiB chunks.
A new browser session needs the file selected again and a secure context for
Web Crypto (HTTPS or localhost). No source file or API key goes into localStorage.
Close the tab or sign out to clear the session key.

The server syncs each file write before recording progress. SQLite serializes
local commits. No DB lock is held during the network transfer. Completion moves
the row into the worker queue in a single transaction without copying video
bytes. On restart queued and processing videos are recovered. Keep one application
process and persistent local staging space even with S3. Incomplete uploads
remain until completed or discarded. Monitor free space and clean up abandoned
transfers via DELETE. The upload size limit is per file.

## Library endpoints

- GET /v1/videos?q=lesson&status=ready&limit=12&offset=0 searches titles and IDs
  using literal substrings with SQLite ASCII case folding. Counts span all
  statuses matching the query. Total applies the status filter too.
- GET /v1/videos/{id}/thumbnail returns a local JPEG or JSON containing a short-lived
  remote image URL. Browsing thumbnails does not mint viewer links.
- POST /v1/videos/{id}/retry requeues a failed conversion if its source is on disk.
  The successful transition returns 202 and emits video.retried. Repeated requests
  while queued or processing return 409.
