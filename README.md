# bsharp-transcribe

Turn a recording of a piano piece into MIDI. bsharp-transcribe is a small wrapper around
[Transkun](https://github.com/Yujia-Yan/Transkun), a piano transcription model. It adds an
installer, a command line, a menu and a worker for other programs. The MIDI it writes has
the notes with their velocities and release times, and the sustain and soft pedals.

It runs on macOS, Linux and Windows, entirely on your machine: after the install, nothing
touches the network.

- [Install](#install)
- [Transcribe from the command line](#transcribe-from-the-command-line)
- [The menu](#the-menu)
- [Finder Quick Action (macOS)](#finder-quick-action-macos)
- [serve: a worker for other programs](#serve-a-worker-for-other-programs)
- [Formats](#formats)
- [Devices](#devices)
- [Speed and memory](#speed-and-memory)
- [Licenses](#licenses)
- [Contributing](#contributing)

[docs/usage.md](docs/usage.md) is the full command reference.

## Install

bsharp-transcribe installs from git with [uv](https://docs.astral.sh/uv/), at a release tag:

```sh
uv tool install --python 3.12 git+https://github.com/mojo5000/bsharp-transcribe@v0.1.0
bsharp-transcribe doctor
```

uv fetches Python 3.12 and the dependencies (Transkun with its checkpoint, and PyTorch) into
a separate environment, then puts `bsharp-transcribe` on your PATH. On a Mac that's about
300 MB to download and about 1 GB on disk. Linux takes more, since PyTorch brings its CUDA
libraries there. `doctor` checks Python, Transkun and its checkpoint, devices and decoders,
and says how to fix anything that fails. uv needs `git`: on a Mac, run
`xcode-select --install` first if `git --version` fails.

### macOS and Linux, without uv

`scripts/bootstrap.sh` installs uv (with its official installer) if it's missing, runs the
install line above, then `bsharp-transcribe doctor`:

```sh
curl -LsSf https://raw.githubusercontent.com/mojo5000/bsharp-transcribe/v0.1.0/scripts/bootstrap.sh | sh
```

or, from a clone, `sh scripts/bootstrap.sh`. It is safe to run again, and exits non-zero if
doctor finds a failure. Open a new terminal afterwards so `uv` and `bsharp-transcribe` are on
your PATH.

### Windows

Install uv in PowerShell, open a new terminal, then install the tool:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
uv tool install --python 3.12 git+https://github.com/mojo5000/bsharp-transcribe@v0.1.0
```

Then run `bsharp-transcribe doctor`. uv needs [Git for Windows](https://git-scm.com/download/win)
(`winget install Git.Git`).

### Upgrade and uninstall

To move to a newer release, run the install line with its tag; uv replaces the old install.
`uv tool uninstall bsharp-transcribe` removes it.

## Transcribe from the command line

```sh
bsharp-transcribe transcribe nocturne.wav            # writes nocturne.transkun.mid beside it
bsharp-transcribe transcribe recordings/ --out midi/ # every audio file in the folder
bsharp-transcribe transcribe take.m4a --open         # opens the MIDI when it's done
```

Each input `<name>.<ext>` becomes `<name>.transkun.mid`, beside the input or in `--out`. A
MIDI file that already exists is skipped; `--force` overwrites it. A file that fails doesn't
stop the others. Ctrl-C lets the file in progress finish and cancels the rest; a second
Ctrl-C stops at once.

| Option | Meaning |
| --- | --- |
| `--out DIR` | Write the MIDI files into `DIR` instead of beside each input. |
| `--device auto\|cpu\|cuda\|mps` | Where to run the model; see [Devices](#devices). |
| `--force` | Overwrite MIDI files that already exist. |
| `--open` | Open the MIDI files in the default app when the run ends. |
| `--app NAME` | Open them in `NAME`, e.g. `--app GarageBand` (macOS only). |
| `--json` | Print machine-readable [JSON lines](docs/protocol.md) instead of text. |

It exits `0` when every file was transcribed or skipped, `1` if any failed, `2` on bad
arguments and `3` when the model or the device isn't available. Then
`bsharp-transcribe doctor` says what to fix.

## The menu

Run `bsharp-transcribe` with no arguments in a terminal for a menu:

- **Transcribe** (`t`) asks for files or folders (browse to them with the arrow keys, or
  choose "Type a path…" to type one or drag it in from Finder or a file manager), the
  device, and whether to overwrite existing MIDI files.
- **Doctor** (`d`) checks the install.
- **Open last result** (`o`) opens the MIDI files the last run wrote.
- `q` quits.

The menu does what the command line does, with prompts instead of options.

## Finder Quick Action (macOS)

```sh
bsharp-transcribe install-quick-action
```

This adds **Transcribe to MIDI** to Finder's Quick Actions menu. Select audio or video files,
right-click, choose Quick Actions > Transcribe to MIDI, and each file gets its
`.transkun.mid` beside it, with a notification when it's done. `uninstall-quick-action`
removes it.

## serve: a worker for other programs

```sh
bsharp-transcribe serve
```

`serve` is for programs that drive bsharp-transcribe, such as a Mac app. It reads one JSON
request per line on stdin (`transcribe`, `cancel`, `ping`, `shutdown`) and writes each job's
progress as JSON lines on stdout. It loads the model once and keeps it, so each job after
the first starts at once. [docs/protocol.md](docs/protocol.md) is the contract: every
request, event and error code, with a worked session.

## Formats

Anything with an audio track, mono or stereo, at any sample rate:

- **WAV, AIFF, CAF, FLAC, OGG, Opus and MP3**, read by soundfile.
- **m4a/AAC, WMA, WavPack, Matroska audio, and video files such as `.mp4`, `.mov`, `.mkv`
  and `.webm`**, read by PyAV, whose ffmpeg libraries come with the install.
- **Anything else ffmpeg reads**, if an `ffmpeg` is on your PATH. It's optional; `doctor`
  says how to install it.

16-, 24- and 32-bit integer and float files all come in at their true level. Transkun's own
reader assumes 16-bit audio, so bsharp-transcribe does its own decoding;
[docs/upstream/transkun-readaudio.md](docs/upstream/transkun-readaudio.md) is a fix drafted
for Transkun.

The output is a standard MIDI file: one piano track, notes with velocities, and the sustain
(CC64) and soft (CC67) pedals as control changes.

## Devices

| `--device` | Where the model runs |
| --- | --- |
| `auto` (default) | An NVIDIA GPU (`cuda`) if there is one, else the CPU. |
| `cpu` | The processor. Works everywhere. |
| `cuda` | An NVIDIA GPU, with a CUDA build of PyTorch. |
| `mps` | The GPU of an Apple-silicon Mac. `auto` never picks it, so ask for it. |

`bsharp-transcribe doctor` lists the devices your machine has. A device it doesn't have
fails the run with exit code `3`.

## Speed and memory

Measured on an Apple M2 Max (12 cores, 32 GB) with Transkun 2.0.1 and PyTorch 2.12, on a
synthetic piano-like recording with about 3.5 notes a second:

| Recording | `--device cpu` | `--device mps` |
| --- | --- | --- |
| 2 minutes | 49 s (2.5× real time) | 28 s (4.4× real time) |
| 5 minutes | 109 s (2.7× real time) | 65 s (4.6× real time) |

- **Loading the model** takes 4 to 7 seconds, once per run (once per worker with `serve`).
  The first run after installing takes longer, up to about 17 seconds.
- **Dense music takes longer** than these figures: part of the work grows with the number of
  notes, and it runs on the CPU whatever the device.
- **Memory** grows with the recording's length: on the CPU, the process peaked at about
  1.5 GB for 2 minutes and 2.3 GB for 5 minutes. `doctor` warns when less than 4 GB is free.
  For a very long recording, split it into parts.
- On an Apple-silicon Mac, `--device mps` was about 1.7 times faster than the CPU here, with
  the same notes.

## Licenses

bsharp-transcribe is licensed under the Apache License 2.0; see [LICENSE](LICENSE) and
[NOTICE](NOTICE).

It ships no model weights and no third-party code. The install downloads its dependencies
from their upstreams, each under its own license:

| Dependency | License |
| --- | --- |
| [Transkun](https://github.com/Yujia-Yan/Transkun), with its pretrained 2.0 checkpoint (it ships inside the `transkun` package on PyPI) | MIT |
| [PyTorch](https://pytorch.org/) | BSD-3-Clause |
| [soundfile](https://github.com/bastibe/python-soundfile) | BSD-3-Clause; its wheels include libsndfile (LGPL-2.1) |
| [PyAV](https://github.com/PyAV-Org/PyAV) | BSD-3-Clause; its wheels include ffmpeg libraries (LGPL) |
| [soxr](https://github.com/dofuuz/python-soxr) | LGPL-2.1-or-later |
| [click](https://click.palletsprojects.com/) | BSD-3-Clause |
| [blockhead-clikit](https://github.com/mojo5000/blockhead-clikit) | MIT |
| [setuptools](https://github.com/pypa/setuptools) | MIT |

The rest of the install comes in as dependencies of Transkun and PyTorch, under their own
licenses. On Linux, PyTorch also brings NVIDIA's CUDA libraries, under NVIDIA's proprietary
license. [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) lists every package the install
brings, with its license.

**The model and its training data.** Transkun is by Yujia Yan and Zhiyao Duan. Its papers
train on the [MAESTRO](https://magenta.tensorflow.org/datasets/maestro) dataset, which is
licensed CC BY-NC-SA 4.0 (non-commercial). The checkpoint itself is released under MIT, but
whether a dataset's non-commercial terms carry over to a model trained on it is unsettled; if
you plan commercial use, judge that for yourself. If you use bsharp-transcribe in research,
please cite Transkun: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md#the-model) has the
references.

## Contributing

Contributions are welcome: bug reports, fixes, docs and new features.
[CONTRIBUTING.md](CONTRIBUTING.md) covers the setup, the checks, and signing off your commits.
Everyone taking part follows the [Code of Conduct](CODE_OF_CONDUCT.md). To report a security
problem, see [SECURITY.md](SECURITY.md) rather than opening an issue.
