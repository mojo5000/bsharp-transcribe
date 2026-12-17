# Usage

The full command reference for `bsharp-transcribe`. The [README](../README.md) covers
installing it; [protocol.md](protocol.md) covers the JSON lines that `--json` and `serve`
write.

```text
bsharp-transcribe [--version] [--help] [COMMAND] [ARGS]...
```

| Command | What it does |
| --- | --- |
| *(none)* | Opens [the menu](#the-menu) in a terminal. Anywhere else it prints the help and exits `2`. |
| [`transcribe`](#transcribe) | Transcribes audio files, or folders of them, to MIDI. |
| [`doctor`](#doctor) | Checks the install and says how to fix what's wrong. |
| [`serve`](#serve) | Runs a long-lived worker that takes JSON requests on stdin. |
| [`install-quick-action`](#install-quick-action-and-uninstall-quick-action) | Adds a "Transcribe to MIDI" Quick Action to Finder (macOS). |
| [`uninstall-quick-action`](#install-quick-action-and-uninstall-quick-action) | Removes it. |

`--version` prints the installed version. `--help` works on every command, e.g.
`bsharp-transcribe transcribe --help`.

## transcribe

```text
bsharp-transcribe transcribe [OPTIONS] INPUTS...
```

Transcribes each input to a MIDI file. An input is an audio file or a folder.

| Option | Meaning |
| --- | --- |
| `--out DIR`, `--out-dir DIR` | Write the MIDI files into `DIR` (created if missing) instead of beside each input. |
| `--device auto\|cpu\|cuda\|mps` | Where to run the model. Default `auto`; see [Devices](#devices). |
| `--force` | Overwrite MIDI files that already exist. Without it they are skipped. |
| `--json` | Print [protocol v1](protocol.md) JSON lines on stdout and nothing else. Logs and hints go to stderr. |
| `--open` | Once the run ends, open each MIDI file it wrote in the default app. |
| `--app NAME` | Open them in the app called `NAME` instead, e.g. `--app GarageBand`. macOS only; elsewhere the default app is used, with a warning. Implies `--open`. |

```sh
bsharp-transcribe transcribe nocturne.wav
bsharp-transcribe transcribe take1.m4a take2.m4a --out ~/MIDI --open
bsharp-transcribe transcribe recordings/ --out-dir midi/ --device cpu --force
```

### Inputs and outputs

- **Output names.** Each input `<name>.<ext>` becomes `<name>.transkun.mid`, beside the
  input or in `--out`. `nocturne.wav` gives `nocturne.transkun.mid`.
- **Folders** expand to the audio files directly inside them (not in subfolders), sorted by
  name, hidden files left out. The extensions counted as audio are `.wav`, `.aif`, `.aiff`,
  `.aifc`, `.caf`, `.flac`, `.ogg`, `.oga`, `.opus`, `.mp3`, `.m4a`, `.aac`, `.wma`, `.wv`,
  `.mka`, and the video files `.mp4`, `.m4v`, `.mov`, `.mkv`, `.webm`, `.avi` and `.3gp`.
  The menu's browser lists the same ones. A file named directly is tried whatever its
  extension.
- **Existing outputs** are skipped unless you pass `--force`. A run whose files are all
  skipped doesn't load the model, so it finishes at once.
- **Two inputs, one output.** If two inputs would write the same file (`take.wav` and
  `take.flac`), the second fails with `output_exists` and the first is kept.
- **No partial files.** A MIDI file is written under a temporary name and renamed when
  complete, so a failed or interrupted file never leaves a half-written `.mid` that a later
  run would skip.
- **One bad file doesn't stop the run.** It is reported as failed and the run goes on.

### What it prints

One line per file: a tick with the notes found, the seconds taken and the output path; a
dash and the reason for a skip; or a cross and the reason for a failure. A summary line
ends the run. In a terminal a spinner shows the model loading and the file in progress.

```text
Transcribing 2 files
Model loaded in 5.4 s
✓ nocturne.wav  2,214 notes  41.7 s  → nocturne.transkun.mid
– etude.m4a  skipped: etude.transkun.mid already exists (use --force to overwrite)
1 transcribed, 1 skipped, 0 failed in 47.3 s
```

With `--json`, stdout carries the [protocol v1](protocol.md) events instead, one JSON object
per line.

### Stopping a run

The first Ctrl-C lets the file in progress finish, fails the rest as `cancelled`, and exits
`130`. A second Ctrl-C stops at once.

### Exit codes

| Code | Meaning |
| --- | --- |
| `0` | Every file was transcribed or skipped. |
| `1` | At least one file failed. |
| `2` | Bad arguments. Nothing is written to stdout. |
| `3` | Environment error: the model won't load, or the device isn't available. Wins over `1`. |
| `130` | Stopped with Ctrl-C. |

After an environment error the CLI prints a hint on stderr, such as running
`bsharp-transcribe doctor`.

## The menu

Run `bsharp-transcribe` with no arguments in a terminal to get a menu of the same actions:

| Key | Item | What it does |
| --- | --- | --- |
| `t` | Transcribe | Asks for one or more files or folders, the device, and whether to overwrite any MIDI files that already exist, then runs the job as `transcribe` would and writes each output beside its input. |
| `d` | Doctor | Shows the [doctor](#doctor) table. |
| `o` | Open last result | Opens the MIDI files the last Transcribe wrote. |
| `q` | Quit | |

Transcribe opens a browser in the folder you started from. It lists folders, then audio
files:

- ↑/↓ (or `j`/`k`) to move, Enter to open a folder or pick a file.
- `..` or ← goes up a folder.
- "Use this folder" picks the folder you're in: every audio file in it, as with a folder
  given to `transcribe`.
- "Type a path…" takes a typed path, or one dragged in from Finder or a file manager;
  quoted paths and escaped spaces both work. A typed folder opens in the browser.
- Backspace or Esc goes back to the menu.

After each pick it asks whether to add another; the next browse opens where the last one
left off. A folder with no audio files is left out with a warning.

Ctrl-C during a run works as in [`transcribe`](#stopping-a-run), then the menu comes back. If
the model won't load, the menu shows the doctor checks that failed. The menu remembers
nothing between sessions.

## doctor

```text
bsharp-transcribe doctor [--json]
```

Checks the install without loading the model, and prints a table: each check's status, what
it found and, when something is wrong, the command that fixes it.

| Check | What it looks at |
| --- | --- |
| Python | Python is 3.12, the version Transkun needs. |
| Transkun | The `transkun` package imports. |
| Checkpoint 2.0 | Transkun's pretrained `2.0.pt` and `2.0.conf` are present. |
| setuptools | `pkg_resources` imports (Transkun needs it; setuptools 81 removed it). |
| torch | PyTorch imports. |
| Devices | Which of `cpu`, `mps` and `cuda` this machine has, and what `--device auto` picks. |
| soundfile | Which of WAV, AIFF, FLAC, OGG and MP3 it reads. |
| PyAV | PyAV imports, for m4a/AAC and video files. |
| ffmpeg | An `ffmpeg` on PATH, the optional last-resort decoder, and that it starts: one that's found but won't run `-version` (say, a library it needs was upgraded away) is a warning naming why, with how to repair it. |
| Memory | At least 4 GB of memory is free. |

A status is `ok`, `info`, `warn` or `fail`. Only `fail` counts: doctor exits `0` when
nothing failed and `3` otherwise.

`--json` prints one object instead of the table:

```json
{"v":1,"checks":[{"name":"Python","status":"ok","detail":"3.12.12","fix":""}]}
```

## serve

```text
bsharp-transcribe serve [--device auto|cpu|cuda|mps]
```

A long-lived worker for programs that drive bsharp-transcribe, such as the Mac app. It reads
one JSON request per line on stdin and writes JSON lines on stdout. It loads the model for
its first job and keeps it, so later jobs start at once.

- On start it writes a `ready` line with its version:
  `{"v":1,"event":"ready","id":null,"version":"0.1.0"}`.
- The requests are `transcribe` (a job with a client-chosen `id`), `cancel`, `ping` and
  `shutdown`. Jobs run one at a time, in the order received; each of a job's events carries
  its `id`.
- `--device` is the device for jobs that don't name one. Default `auto`. The first job that
  loads the model fixes the device for the worker's lifetime; later jobs run there whatever
  they ask for.
- A request the worker can't act on gets an `error` line with `bad_request`, and the worker
  keeps going.
- It exits `0` after `shutdown` or at the end of stdin, cancelling any jobs left. A failed
  file is an event, never an exit code.
- stdout carries protocol lines only; anything else goes to stderr.

```sh
printf '%s\n' '{"v":1,"op":"transcribe","id":"a","inputs":["nocturne.wav"]}' \
  | bsharp-transcribe serve
```

[protocol.md](protocol.md) has every request, event and field, and a worked session.

## install-quick-action and uninstall-quick-action

```text
bsharp-transcribe install-quick-action
bsharp-transcribe uninstall-quick-action
```

macOS only. `install-quick-action` copies a "Transcribe to MIDI" Quick Action into
`~/Library/Services`. Select audio or video files in Finder, then choose Quick Actions >
Transcribe to MIDI from the right-click menu: each file gets its `.transkun.mid` beside it,
and a notification gives the counts when it's done. Existing MIDI files are skipped.

The Quick Action records the full path of the `bsharp-transcribe` it was installed from.
After moving or reinstalling the tool somewhere else, run `install-quick-action` again; it
replaces the old copy. `uninstall-quick-action` removes it. On other systems both commands
exit `2` and do nothing.

## Formats

Audio is read at its own bit depth (16-, 24- or 32-bit integer, or float) and resampled to
44.1 kHz, so every file comes in at the right level. Mono and stereo both work. Three
decoders are tried in turn:

1. **soundfile**: WAV, AIFF, FLAC, OGG and MP3.
2. **PyAV**: m4a/AAC, and the audio track of video files such as `.mp4` and `.mov`. Its
   ffmpeg libraries come with the install.
3. **ffmpeg**, if one is on your PATH: anything else it can read. Optional; doctor says how
   to install it.

A file none of them can read fails with `unreadable_audio`, and the message says what each
decoder reported.

## Devices

| Device | Where the model runs |
| --- | --- |
| `auto` | `cuda` if an NVIDIA GPU is available, else `cpu`. It never picks `mps`. |
| `cpu` | The processor. Works everywhere. |
| `cuda` | An NVIDIA GPU, with a CUDA build of PyTorch. |
| `mps` | The GPU of an Apple-silicon Mac. |

Naming a device this machine doesn't have fails every file with `device_unavailable` and
exits `3`. `bsharp-transcribe doctor` lists the devices you have. The README's
[Speed and memory](../README.md#speed-and-memory) section has timings for `cpu` and `mps`.
