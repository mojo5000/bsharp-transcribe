# Protocol v1

bsharp-transcribe reports what it is doing as a stream of JSON lines. The same lines come out
of three places:

- `bsharp-transcribe transcribe --json …`: one run, its events on stdout.
- `bsharp-transcribe serve`: a long-lived worker that reads requests on stdin and writes
  each job's events on stdout, tagged with the job's id.
- The Mac app, which drives `serve`.

This document is the contract between them. The types live in
[`src/bsharp_transcribe/events.py`](../src/bsharp_transcribe/events.py) and
[`src/bsharp_transcribe/errors.py`](../src/bsharp_transcribe/errors.py), and
`tests/test_events.py` fails if a field table here and a class there disagree.

## Lines

- Each line is one JSON object in UTF-8, ended by `\n`. Writers emit compact JSON; readers
  must not depend on spacing or key order.
- stdout carries protocol lines only. Logs, warnings and progress text for humans go to
  stderr.
- Every line carries `"v": 1`. An **additive** change (a new event, a new field, a new error
  code) keeps `v` at 1, so readers ignore events and fields they don't know. A **removal or
  rename** bumps `v`.

## Common fields

Every event line starts with these.

| Field | Type | Meaning |
| --- | --- | --- |
| `v` | integer | Protocol version, `1`. |
| `event` | string | The event's name, one of the headings below. |
| `id` | string or null | The serve job this event belongs to; `null` on the CLI. |

## Events

A run emits, in order:

1. `run_started`, once.
2. `model_loading` then `model_loaded`, at most once, before the first `file_started`. They
   appear only when the model is actually loaded: a run whose files are all skipped may not
   load it, and a serve worker loads it for its first job and keeps it.
3. For each input, in input order, one of:
   - `file_started` then `file_finished` (transcribed);
   - `file_started` then `file_failed` (failed while transcribing);
   - `file_failed` alone (failed before it could start, e.g. the audio can't be read);
   - `file_skipped` (not transcribed, e.g. its output already exists).
4. `run_finished`, once. Its `succeeded + skipped + failed` equals the number of inputs.

There is no fractional progress in v1. `file_started` carries the file's duration, so a UI can
draw an estimated bar from the speed it measured on earlier files.

Paths are strings, as given in the job for inputs and as written for outputs. `index` is the
0-based position of the file in `run_started.inputs`. Times are seconds as numbers (floats),
measured on the wall clock.

### `run_started`

| Field | Type | Meaning |
| --- | --- | --- |
| `inputs` | array of strings | The input files, in the order they will be processed. |
| `device` | string | The device the run uses (`cpu`, `cuda` or `mps`), with `auto` resolved; the requested device when it is unavailable. |
| `model` | string | The transcription model, `transkun`. |
| `model_version` | string | The model's version, e.g. `2.0.1`. |

### `model_loading`

No fields beyond the common ones. Loading takes seconds, so a UI can show it.

### `model_loaded`

| Field | Type | Meaning |
| --- | --- | --- |
| `seconds` | number | How long loading took. |

### `file_started`

| Field | Type | Meaning |
| --- | --- | --- |
| `index` | integer | The file's position in `inputs`. |
| `input` | string | The input file. |
| `output` | string | The MIDI file it will write. |
| `duration_seconds` | number | The length of the audio. |

### `file_finished`

| Field | Type | Meaning |
| --- | --- | --- |
| `index` | integer | The file's position in `inputs`. |
| `output` | string | The MIDI file written. |
| `notes` | integer | Notes in the MIDI file. |
| `pedal_events` | integer | Sustain-pedal events in the MIDI file. |
| `seconds` | number | How long transcribing the file took. |

### `file_skipped`

| Field | Type | Meaning |
| --- | --- | --- |
| `index` | integer | The file's position in `inputs`. |
| `input` | string | The input file. |
| `output` | string | The MIDI file it would have written. |
| `reason` | string | A [skip reason](#skip-reasons). |

### `file_failed`

| Field | Type | Meaning |
| --- | --- | --- |
| `index` | integer | The file's position in `inputs`. |
| `input` | string | The input file. |
| `error` | object | An [error object](#the-error-object). |

### `run_finished`

| Field | Type | Meaning |
| --- | --- | --- |
| `succeeded` | integer | Files transcribed. |
| `skipped` | integer | Files skipped. |
| `failed` | integer | Files that failed, cancelled ones included. |
| `seconds` | number | How long the whole run took, model loading included. |

### `pong`

Serve only: the reply to `ping`. No fields beyond the common ones; `id` is `null`.

### `error`

Serve only: a request the worker could not act on. `id` is the request's `id` when it had
one, else `null`.

| Field | Type | Meaning |
| --- | --- | --- |
| `error` | object | An [error object](#the-error-object). |

## The error object

| Field | Type | Meaning |
| --- | --- | --- |
| `code` | string | An [error code](#error-codes). |
| `message` | string | A sentence for a human. Don't parse it. |

## Error codes

A closed set: a reader can switch on `code`. A new code is an additive change.

| Code | Meaning |
| --- | --- |
| `unreadable_audio` | The input is missing, unreadable, or not decodable audio. |
| `unsupported_format` | The input is in a format the audio stack can't decode. |
| `output_exists` | The output path is taken by something that can't be overwritten, even with `force` (a directory, a read-only file). |
| `model_unavailable` | The model's checkpoint is missing or won't load. An environment error. |
| `device_unavailable` | The requested device isn't available on this machine. An environment error. |
| `cancelled` | The job was cancelled before this file finished. |
| `bad_request` | Serve only: the request was malformed, had an unknown `op` or `v`, reused a running job's `id`, or named a job that doesn't exist. |
| `internal` | Anything else: a bug. The message says what happened. |

When the model or the device is unavailable, every file not yet finished fails with that code.

## Skip reasons

| Reason | Meaning |
| --- | --- |
| `output_exists` | The output file already exists and the job didn't set `force`. |

## The job

What to transcribe: the CLI's arguments, and the body of a serve `transcribe` request.

| Field | Type | Meaning |
| --- | --- | --- |
| `inputs` | array of strings | Audio files to transcribe; at least one. |
| `out_dir` | string or null | Where to write the MIDI files; `null` writes each beside its input. Each output is named after its input, with `.mid` for the extension. Default `null`. |
| `force` | boolean | Overwrite existing outputs instead of skipping them. Default `false`. |
| `device` | string | `auto`, `cpu`, `cuda` or `mps`. Default `auto`, which picks the best available. |

## Exit codes

The CLI's exit code, with or without `--json`.

| Code | Meaning |
| --- | --- |
| `0` | Every file succeeded or was skipped. |
| `1` | At least one file failed. |
| `2` | Usage error: bad arguments. Nothing is written to stdout. |
| `3` | Environment error: the model, the device or the audio decoder is missing. Wins over `1`. |

A failure with `model_unavailable` or `device_unavailable` makes the exit code `3`. A missing
audio decoder is found before the run starts: the CLI writes the reason to stderr and exits
`3` with nothing on stdout.

`serve` exits `0` after `shutdown` or at the end of stdin; per-job failures are reported as
events, not exit codes.

## Serve requests

`serve` reads one JSON request per line on stdin. Each request carries `"v": 1` (a request
without `v` is read as v1) and an `op`.

| Op | Fields | What happens |
| --- | --- | --- |
| `transcribe` | `id` (string, chosen by the client, unique among live jobs) and the [job](#the-job) fields | Queues the job. Jobs run one at a time, in the order received, so their events don't interleave. Every event of the job carries its `id`. |
| `cancel` | `id` | Cancels that job, running or queued. The file in progress and every file not yet started get `file_failed` with `cancelled`, then `run_finished`. A queued job still starts with `run_started`. |
| `ping` | none | Replies `pong`. |
| `shutdown` | none | Cancels every job as `cancel` would, then exits `0`. End of stdin does the same. |

A request the worker can't act on gets an `error` line with `bad_request`, and the worker
keeps reading.

## Example: a two-file CLI run

```console
$ bsharp-transcribe transcribe --json --out-dir midi nocturne.wav etude.m4a
```

stdout, exit code `0`:

```jsonl
{"v":1,"event":"run_started","id":null,"inputs":["nocturne.wav","etude.m4a"],"device":"mps","model":"transkun","model_version":"2.0.1"}
{"v":1,"event":"model_loading","id":null}
{"v":1,"event":"model_loaded","id":null,"seconds":3.82}
{"v":1,"event":"file_started","id":null,"index":0,"input":"nocturne.wav","output":"midi/nocturne.mid","duration_seconds":312.4}
{"v":1,"event":"file_finished","id":null,"index":0,"output":"midi/nocturne.mid","notes":2214,"pedal_events":186,"seconds":41.7}
{"v":1,"event":"file_started","id":null,"index":1,"input":"etude.m4a","output":"midi/etude.mid","duration_seconds":148.0}
{"v":1,"event":"file_finished","id":null,"index":1,"output":"midi/etude.mid","notes":1630,"pedal_events":42,"seconds":19.9}
{"v":1,"event":"run_finished","id":null,"succeeded":2,"skipped":0,"failed":0,"seconds":65.6}
```

Run again without `--force`, with a third input that isn't audio: both outputs exist, the
model never loads, and the exit code is `1`.

```jsonl
{"v":1,"event":"run_started","id":null,"inputs":["nocturne.wav","etude.m4a","notes.txt"],"device":"mps","model":"transkun","model_version":"2.0.1"}
{"v":1,"event":"file_skipped","id":null,"index":0,"input":"nocturne.wav","output":"midi/nocturne.mid","reason":"output_exists"}
{"v":1,"event":"file_skipped","id":null,"index":1,"input":"etude.m4a","output":"midi/etude.mid","reason":"output_exists"}
{"v":1,"event":"file_failed","id":null,"index":2,"input":"notes.txt","error":{"code":"unreadable_audio","message":"notes.txt is not an audio file the decoder recognises."}}
{"v":1,"event":"run_finished","id":null,"succeeded":0,"skipped":2,"failed":1,"seconds":0.04}
```

## Example: a serve session

Lines starting `>` are requests the client writes to stdin; lines starting `<` are what the
worker writes to stdout. The markers aren't part of the protocol.

The client pings, sends a one-file job, queues a two-file job and cancels it partway, sends a
request with an unknown `op`, and shuts down.

```text
> {"v":1,"op":"ping"}
< {"v":1,"event":"pong","id":null}
> {"v":1,"op":"transcribe","id":"job-1","inputs":["/Users/ana/Music/prelude.wav"],"out_dir":null,"force":false,"device":"auto"}
< {"v":1,"event":"run_started","id":"job-1","inputs":["/Users/ana/Music/prelude.wav"],"device":"mps","model":"transkun","model_version":"2.0.1"}
< {"v":1,"event":"model_loading","id":"job-1"}
> {"v":1,"op":"transcribe","id":"job-2","inputs":["/Users/ana/Music/sonata-1.flac","/Users/ana/Music/sonata-2.flac"],"out_dir":"/Users/ana/MIDI","force":true,"device":"auto"}
< {"v":1,"event":"model_loaded","id":"job-1","seconds":3.9}
< {"v":1,"event":"file_started","id":"job-1","index":0,"input":"/Users/ana/Music/prelude.wav","output":"/Users/ana/Music/prelude.mid","duration_seconds":95.2}
< {"v":1,"event":"file_finished","id":"job-1","index":0,"output":"/Users/ana/Music/prelude.mid","notes":804,"pedal_events":61,"seconds":12.6}
< {"v":1,"event":"run_finished","id":"job-1","succeeded":1,"skipped":0,"failed":0,"seconds":16.6}
< {"v":1,"event":"run_started","id":"job-2","inputs":["/Users/ana/Music/sonata-1.flac","/Users/ana/Music/sonata-2.flac"],"device":"mps","model":"transkun","model_version":"2.0.1"}
< {"v":1,"event":"file_started","id":"job-2","index":0,"input":"/Users/ana/Music/sonata-1.flac","output":"/Users/ana/MIDI/sonata-1.mid","duration_seconds":421.0}
> {"v":1,"op":"cancel","id":"job-2"}
< {"v":1,"event":"file_failed","id":"job-2","index":0,"input":"/Users/ana/Music/sonata-1.flac","error":{"code":"cancelled","message":"The job was cancelled."}}
< {"v":1,"event":"file_failed","id":"job-2","index":1,"input":"/Users/ana/Music/sonata-2.flac","error":{"code":"cancelled","message":"The job was cancelled."}}
< {"v":1,"event":"run_finished","id":"job-2","succeeded":0,"skipped":0,"failed":2,"seconds":8.3}
> {"v":1,"op":"pause","id":"job-3"}
< {"v":1,"event":"error","id":"job-3","error":{"code":"bad_request","message":"Unknown op 'pause'."}}
> {"v":1,"op":"shutdown"}
```

The worker then exits `0`. Job 2 didn't load the model again, so it has no `model_loading`
or `model_loaded`.
