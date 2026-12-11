# 0001: The Mac app's runtime and distribution

- Status: proposed. The owner approves the recommendation before the Mac app's build is
  planned (see "Sign-off").
- Date: 2026-12-11
- Task: BST-22.
- Covers how the Mac app gets Python, torch, Transkun and the Transkun checkpoint, how it is
  signed and notarized, how it is updated, and what works offline.

## Context

The Mac app is a SwiftUI front end for the same engine the CLI runs. It doesn't transcribe
anything itself: it starts `bsharp-transcribe serve` and talks to it only through
[Protocol v1](../protocol.md), JSON lines on the worker's stdin and stdout. So the question
here is where that worker, and the Python environment under it, comes from.

What that environment weighs, measured on the locked dependencies (`uv.lock`, macOS arm64,
Python 3.12):

| | Download | On disk |
| --- | --- | --- |
| Every wheel the tool installs | about 270 MB | about 850 MB |
| of which torch 2.12.1 | 88 MB | 387 MB |
| of which transkun 2.0.1, with its 56 MB checkpoint `pretrained/2.0.pt` | 51 MB | 54 MB |
| A managed CPython 3.12 (python-build-standalone) | about 20 MB | about 55 MB |

That environment holds 305 native libraries (`.so` and `.dylib`): torch's, numpy's,
scipy's, and PyAV's ffmpeg build, among others. The checkpoint ships inside the `transkun`
wheel on PyPI, so whoever installs the tool downloads the weights from their upstream; this
repo never carries them (the licenses rule in `CLAUDE.md`).

Two facts hold whichever option wins:

- **Apple silicon and macOS 14 or later only.** torch 2.12.1 publishes one macOS wheel,
  `macosx_14_0_arm64`. An Intel Mac can't run the locked environment at all.
- **No Mac App Store.** The worker reads recordings and writes MIDI wherever the user points
  it, and a child process of a sandboxed app inherits the sandbox. The app ships outside the
  store as a Developer ID–signed, notarized disk image.

## Options

### (a) Bundle a signed `uv` and build a pinned environment on first launch

The app carries the `uv` binary and a pin of the whole environment. On first launch it uses
`uv` to download a managed Python and the pinned wheels into
`~/Library/Application Support/bsharp-transcribe`, then starts `serve` from there.

- **Notarization:** easy. The bundle holds two executables, the app and `uv`, both signed by
  us with the hardened runtime. What `uv` downloads later is not in the bundle, so Apple
  never sees it and it needs no signature of ours: files a process downloads with its own
  HTTP client aren't quarantined, so Gatekeeper doesn't assess them, and the interpreter runs
  as its own process rather than loading into the app's, so the app's library validation
  doesn't apply to it. Integrity comes from hashes instead (see "How (a) works").
- **App size:** about 40 MB (the app plus `uv`'s 36 MB), a disk image of about 20 MB.
- **First launch:** about 290 MB downloaded and about 1 GB on disk, a few minutes on a home
  connection. The app needs a screen for it.
- **Updates:** each app version pins one environment. A new app version that changes the pin
  builds the new environment on its first launch; one that doesn't reuses the old one.
- **Offline:** the first launch needs the network (PyPI, and GitHub for Python). After that,
  nothing does: transcription never touches the network.
- **Licenses:** we redistribute `uv` (MIT or Apache-2.0) and our own code. torch, PyAV's
  LGPL ffmpeg libraries and the checkpoint are fetched by the user's install from their
  upstreams, exactly as the CLI's install fetches them.

### (b) Bundle a full Python and torch runtime in the app

The build makes a relocatable Python environment with every dependency installed and copies
it into `Contents/Resources`. The app starts `serve` from inside its own bundle.

- **Notarization:** hard. Every one of the 305 native libraries and the interpreter has to be
  re-signed inside out with the hardened runtime and a secure timestamp, and notarization
  rejects the upload if one is missed. torch and ctypes will likely need extra hardened-runtime
  exceptions (`com.apple.security.cs.allow-unsigned-executable-memory`, perhaps
  `disable-library-validation`), each one weakening what the hardened runtime is for. The
  bundle's seal also breaks if anything writes into it, so the build has to precompile every
  `.pyc` and the app has to stop Python writing bytecode.
- **App size:** about 900 MB installed and a disk image near 300 MB, uploaded to Apple for
  every release.
- **First launch:** instant.
- **Updates:** every release, even a one-line Python fix, is a 300 MB download, unless we
  also build delta updates.
- **Offline:** works offline from the first launch.
- **Licenses:** we'd redistribute torch, its `libomp`, PyAV's LGPL ffmpeg libraries (LGPL
  obligations to meet in a signed bundle the user can't modify without breaking its
  signature), and the Transkun checkpoint, which breaks this repo's rule that the weights
  come from their upstream at install time. The checkpoint is trained on MAESTRO, whose
  license is CC BY-NC-SA 4.0, so redistributing it is a question we'd rather not own.

### (c) Require the CLI installed separately

The app is only the front end. The user installs the CLI first (`uv tool install
git+https://github.com/mojo5000/bsharp-transcribe`), and the app finds `bsharp-transcribe`
and runs `serve`.

- **Notarization:** trivial; the bundle holds the app alone.
- **App size:** a few MB.
- **First launch:** the user has to install `uv`, then the tool, in Terminal, before the app
  does anything. An app started from the Finder doesn't see the shell's `PATH`, so it also
  has to search `~/.local/bin` and the like, or ask where the tool is.
- **Updates:** two things the user updates on their own schedule. An app and a CLI from
  different releases have to agree: protocol v1 tolerates additive changes, but a feature the
  app shows and the installed CLI lacks fails at run time.
- **Offline:** as (a): the install needs the network, nothing after it does.
- **Licenses:** as (a), and we redistribute nothing but the app.

### Side by side

| | (a) uv, built on first launch | (b) full runtime bundled | (c) separate CLI |
| --- | --- | --- | --- |
| Signed executables in the bundle | 2 | about 300 | 1 |
| Disk image | about 20 MB | about 300 MB | a few MB |
| First launch | a few minutes, online | instant, offline | after a Terminal install |
| A Python-side fix ships as | an app release; a new environment is built | a 300 MB app release | the user reinstalls the CLI |
| App and engine versions | pinned together | pinned together | can drift |
| Redistributes torch, ffmpeg, weights | no | yes | no |
| Who it suits | anyone with a Mac | anyone, at a size cost | developers |

## Decision

**Option (a).** The app bundles a signed `uv` and builds a pinned environment under
`~/Library/Application Support/bsharp-transcribe` on first launch.

torch and the checkpoint stay outside the signed bundle, so the app stays small, notarizing
it is the routine two-executable job, and the user's install fetches the weights from
upstream as the CLI's does. The app and the environment are pinned together, so they never
drift as they would with (c). The cost is a first launch that needs the network and a few
minutes; (b) is the only option that avoids that, and it pays with a 300 MB download per
release, 300 signatures, and redistributing the weights and LGPL libraries.

(c) stays as a developer override, not a way to ship: a setting (or an environment variable
for the SwiftUI spike, BST-24) points the app at any `bsharp-transcribe` executable, and the
app runs its `serve` instead of the managed one.

## How (a) works

### In the bundle

```
bsharp-transcribe.app/Contents/
  MacOS/<app binary>
  Helpers/uv                          re-signed by us with the hardened runtime
  Resources/runtime/
    python-version                    the exact CPython, e.g. 3.12.9
    requirements.txt                  exported from uv.lock, every line with its hashes
    wheels/bsharp-transcribe-*.whl    built at release time
    wheels/blockhead-clikit-*.whl     built at release time
```

The release build exports `requirements.txt` from `uv.lock` (`uv export --locked --no-dev
--format requirements-txt`, with hashes). The tool itself and `blockhead-clikit` are git
dependencies, so the build replaces those two lines with wheels it builds and ships in the
bundle: the user needs no `git` (and no Xcode command line tools) on their Mac.

### On disk

```
~/Library/Application Support/bsharp-transcribe/
  python/                             managed CPython (UV_PYTHON_INSTALL_DIR)
  envs/<runtime-id>/                  one environment per pin
  setup.log                           uv's output from the last build
~/Library/Caches/bsharp-transcribe/uv/  uv's cache (UV_CACHE_DIR)
```

`<runtime-id>` is a hash of `python-version`, `requirements.txt` and the bundled wheels. Two
app versions with the same pin share an environment. On APFS, `uv` clones files from its
cache into the environment, so the cache and the environment share most of their blocks;
macOS may purge `Caches`, which costs only a re-download on the next rebuild.

### First launch, and any launch whose environment is missing

1. Run `uv python install <python-version>`.
2. Create `envs/<runtime-id>.partial` with `uv venv --python <python-version>`.
3. Install into it with `uv pip sync --require-hashes`: `requirements.txt` plus the bundled
   wheels. `uv` refuses any wheel whose hash isn't the pinned one, and checks the Python
   download against the checksums built into that `uv` release.
4. Check it: run `bsharp-transcribe doctor --json` from the new environment and require no
   `fail`, then start `serve` and require `pong` to a `ping`.
5. Rename `envs/<runtime-id>.partial` to `envs/<runtime-id>`. Only a complete, checked
   environment ever has the final name; a failed or interrupted build leaves a `.partial`
   that the next attempt deletes and starts again.

Every `uv` call runs with `UV_NO_CONFIG=1`, `UV_PYTHON_PREFERENCE=only-managed`,
`UV_PYTHON_INSTALL_DIR` and `UV_CACHE_DIR` set as above, so the user's own `uv`
configuration, Pythons and `PYTHONPATH` never leak in. `HTTPS_PROXY` passes through for
networks that need one. The app shows `uv`'s progress and, on failure, the tail of
`setup.log` with a Retry button; the screens themselves are BST-23's.

### Running

The app starts `envs/<runtime-id>/bin/bsharp-transcribe serve` as a child process, writes
requests to its stdin, reads events from its stdout, and sends its stderr to a log. Everything
between them is [Protocol v1](../protocol.md): the app checks `"v": 1`, ignores events and
fields it doesn't know, and sends `shutdown` when it quits.

`doctor`'s fixes are written for the CLI (`uv tool install …`). The app shows its own fix
instead: Rebuild, which deletes the environment and runs the first-launch steps again.

### Updates

- The app updates as a whole, by a new disk image. Whether a later release adds an
  in-app updater (Sparkle, for one) is its own decision.
- An app version whose pin differs builds its environment on its first launch, as above,
  while the old one stays in place. Once the new one passes its check, the old one is
  deleted. If the build fails, offline say, and the old environment speaks the same protocol
  version, the app runs the old one and says so.
- Nothing updates torch, Transkun or the checkpoint behind the user's back: they change only
  when an app release changes the pin.
- The app's environment is separate from a CLI installed with `uv tool install`. Someone who
  has both has two copies on disk.

### Signing and notarization

The same recipe as bsharp's `docs/macos-release.md` (in the bsharp repository):

1. Once: a **Developer ID Application** certificate in the login keychain, and notarization
   credentials stored as a `notarytool` keychain profile.
2. Each release: sign inside out with the hardened runtime and a secure timestamp: first
   `Helpers/uv`, then the app, then the disk image.
3. Submit the disk image with `xcrun notarytool submit --wait`, then `xcrun stapler staple`
   it. A rejected submission stops the release; `xcrun notarytool log <id>` says why.

Neither executable needs an entitlement: the app isn't sandboxed, loads no plugins, and
starting a child process takes none. `uv` keeps library validation. The bundle identifier
must be settled before the first release, since macOS keys preferences by it.

## Consequences

- Apple silicon and macOS 14 or later only (true of every option while torch publishes only
  that wheel).
- The disk image is about 20 MB; the first launch downloads about 290 MB and leaves about
  1 GB on disk.
- A new user can't start offline. That's the price of keeping the weights and torch out of
  the bundle. If it matters later, an offline installer (the wheels and Python in a second,
  larger download that `uv` installs from) can be added without changing this decision.
- First launch depends on PyPI and python-build-standalone's GitHub releases. A pinned file
  that disappears upstream breaks new installs of that app version, and the fix is a release
  with a new pin.
- The release needs a script that exports the requirements, builds the two wheels, assembles
  the bundle, signs, notarizes and staples. That's the build re-plan's work, not this
  record's.
- If macOS starts assessing executables a process downloads for itself, as it does quarantined
  ones, the downloaded interpreter would need a signature we can't give it, and this decision
  should be revisited.

## Sign-off

The owner approves option (a) before the Mac app's build is planned. Until then this record
is proposed.
