# Changelog

Notable changes to bsharp-transcribe. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/). Each release is a git tag, `vX.Y.Z`.

## Unreleased

### Added

- Contributor docs: CONTRIBUTING (with DCO sign-off), a Code of Conduct, a security policy,
  and issue and pull request templates.
- THIRD_PARTY_NOTICES.md: every package the install brings, with its license, and the
  model's authors, papers and training data. The README's Licenses section now names the
  training data too.
- CI on macOS, Linux and Windows, a secret scan, and a sign-off check on pull requests.
- An SPDX license header on every source file.

### Changed

- The menu's Transcribe picks files and folders by browsing: arrow through folders, Enter
  on an audio file, or "Use this folder" for all the audio in one. "Type a path…" still
  takes a typed, pasted or dragged-in path. Each pick after the first opens where the last
  left off.
- A folder input, and the menu's browser, now also take `.aifc`, `.oga`, `.opus`, `.wma`,
  `.wv`, `.mka`, `.m4v`, `.mkv`, `.webm`, `.avi` and `.3gp` files.

### Fixed

- `doctor` runs `ffmpeg -version` rather than only finding `ffmpeg` on PATH. One that won't
  start, such as a Homebrew ffmpeg whose libraries were upgraded from under it, is now a
  warning with the reason and how to repair it, instead of "ok". The ok line shows its
  version.

## 0.1.0 - 2026-12-11

The first release.

### Added

- `transcribe`: audio files or folders to `<name>.transkun.mid`, with notes, velocities,
  release times and the sustain and soft pedals. `--out`, `--device auto|cpu|cuda|mps`,
  `--force`, `--open` and `--app`, and `--json` for machine-readable progress.
- A menu: `bsharp-transcribe` with no arguments, in a terminal.
- `doctor`: checks the install and says how to fix what fails.
- `install-quick-action` and `uninstall-quick-action`: a Finder Quick Action on macOS.
- `serve`: a long-lived JSON-lines worker for other programs, specified in
  [docs/protocol.md](docs/protocol.md).
- Audio decoding at any bit depth: WAV, AIFF, FLAC, OGG, MP3, m4a/AAC and video files.
- `scripts/bootstrap.sh`: a one-line install on macOS and Linux.
