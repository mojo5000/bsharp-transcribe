# bsharp-transcribe
Turn a recording of a piano piece into MIDI: a small wrapper around Transkun, with an installer and a menu.

## Install

bsharp-transcribe installs from git with [uv](https://docs.astral.sh/uv/), at a release tag:

```sh
uv tool install --python 3.12 git+https://github.com/mojo5000/bsharp-transcribe@v0.1.0
bsharp-transcribe doctor
```

uv fetches Python 3.12 and the dependencies (Transkun, PyTorch and its checkpoint, about
1 GB) into a separate environment, then puts `bsharp-transcribe` on your PATH. `doctor` checks
Python, Transkun and its checkpoint, devices and decoders, and says how to fix anything that
fails. uv needs `git`: on a Mac, run `xcode-select --install` first if `git --version` fails.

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

## Use

```sh
bsharp-transcribe transcribe recording.wav        # writes recording.mid beside it
bsharp-transcribe transcribe recordings/ --out midi/
bsharp-transcribe --help
```

## The model

Transcription runs [Transkun](https://github.com/Yujia-Yan/Transkun) (MIT). Its pretrained
checkpoint is not in this repo: it ships inside the `transkun` package, which the install
downloads from PyPI under the same MIT license. The Transkun paper trains and evaluates its
models on the [MAESTRO](https://magenta.tensorflow.org/datasets/maestro) dataset
(CC BY-NC-SA 4.0).

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
