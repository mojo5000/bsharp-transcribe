# Upstream patch: Transkun's `readAudio` assumes 16-bit audio

A fix for [Yujia-Yan/Transkun](https://github.com/Yujia-Yan/Transkun), drafted here for
Steve to send. bsharp-transcribe doesn't need it: `bsharp_transcribe.audio.load_audio`
stays our loader whether or not upstream takes the patch.

- **Upstream:** `Yujia-Yan/Transkun`, branch `main` at `c5cb8370e17b4a1650b5971ba87ee4b0d208e5b6`
  (last commit to `transkun/transcribe.py` is `2034cef8f3`, 2024-09-27).
- **Files:** `transkun/transcribe.py`, `setup.py`, `requirements.txt`.
- **Related upstream issues:** #38 (MP3-only decoder, 16-bit assumption, in its comments),
  #29 (`audioop` was removed in Python 3.13, and pydub imports it), #18 (formats beyond MP3).

## The bug

```python
def readAudio(path,  normalize= True):
    import pydub
    audio = pydub.AudioSegment.from_mp3(path)
    y = np.array(audio.get_array_of_samples())
    y = y.reshape(-1, audio.channels)
    if normalize:
        y =  np.float32(y)/2**15
    return audio.frame_rate, y
```

`get_array_of_samples()` returns integers at the file's sample width, but the code always
divides by 2^15. A 16-bit file lands in [-1, 1]. pydub widens 24-bit audio to 32-bit
samples, so 24-bit and 32-bit PCM come back 2^16 = 65536 times too loud (+96 dB). On `main`,
the call is also `from_mp3`. The PyPI release 2.0.1 has `from_file` there; otherwise the
function is the same, and so is the bug.

**What it changes in practice.** The CLI's MIDI output barely changes.
`TransKun.processFramesBatch` normalizes each segment by its std before the network sees it,
so the scale mostly cancels out. A 24-bit test arpeggio gave identical notes and velocities
before and after the patch. The bug hurts anyone who calls `readAudio` as a library, for
example to resample, mix, check levels or feed another model: they get samples peaking near
32768 instead of 1.0, without any warning. The PR text below says this up front, so the fix
isn't oversold.

## Minimal repro

Needs `transkun` and `soundfile` (`pip install transkun soundfile`). No ffmpeg is needed:
pydub reads PCM WAV in pure Python.

```python
import tempfile

import numpy as np
import soundfile as sf
from transkun.transcribe import readAudio

fs = 44100
tone = 0.5 * np.sin(2 * np.pi * 440 * np.arange(fs) / fs)  # 1 s of A4 at -6 dBFS

with tempfile.TemporaryDirectory() as d:
    for subtype in ("PCM_16", "PCM_24", "PCM_32"):
        path = f"{d}/tone-{subtype}.wav"
        sf.write(path, tone, fs, subtype=subtype)
        _, y = readAudio(path)
        print(f"{subtype}: peak {np.abs(y).max():.4f}")
```

Output with transkun 2.0.1, then with the patch applied (run 2026-12-11, Python 3.12,
soundfile 0.14.0, libsndfile 1.2.2):

```text
before                    after
PCM_16: peak 0.5000       PCM_16: peak 0.5000
PCM_24: peak 32767.9844   PCM_24: peak 0.5000
PCM_32: peak 32767.9922   PCM_32: peak 0.5000
```

All three files hold the same signal, so all three should peak at 0.5.

## The patch

It reads with soundfile as float32. libsndfile scales every sample format (16, 24 and 32-bit
int, float) to [-1, 1], and reads WAV, AIFF, FLAC, OGG and, from libsndfile 1.1, MP3.
soundfile 0.12 and later ship that libsndfile in their wheels. pydub stays as the fallback
for formats libsndfile can't read (m4a/AAC and other ffmpeg-only formats). The fallback now
uses `from_file` rather than `from_mp3`, and divides by the full scale of the decoded sample
width. `normalize=False` keeps its old behaviour: raw integers from pydub. The diff is
against `main` and applies with `git apply` (checked with `git apply --check` on
`c5cb837`). On the 2.0.1 sources, the `from_mp3` context line differs.

```diff
diff --git a/requirements.txt b/requirements.txt
index 39d9e09..16bb571 100644
--- a/requirements.txt
+++ b/requirements.txt
@@ -12,4 +12,5 @@ tqdm
 torch_optimizer
 sox
 soxr
+soundfile>=0.12
 moduleconf
diff --git a/setup.py b/setup.py
index 44e3cda..ed72353 100644
--- a/setup.py
+++ b/setup.py
@@ -20,6 +20,7 @@ requirements = [
 "torch_optimizer",
 "sox",
 "soxr",
+"soundfile>=0.12",
 "moduleconf"
 ]
 
diff --git a/transkun/transcribe.py b/transkun/transcribe.py
index 1ff45ba..ddac524 100644
--- a/transkun/transcribe.py
+++ b/transkun/transcribe.py
@@ -8,12 +8,24 @@ from .Util import computeParamSize
 
 
 def readAudio(path,  normalize= True):
+    # With normalize, samples come back as float32 in [-1, 1] whatever the
+    # file's bit depth (16-bit, 24-bit, 32-bit int or float).
+    if normalize:
+        import soundfile
+        try:
+            y, fs = soundfile.read(path, dtype="float32", always_2d=True)
+            return fs, y
+        except soundfile.LibsndfileError:
+            # a format libsndfile cannot read (m4a, aac, ...): use pydub/ffmpeg
+            pass
+
     import pydub
-    audio = pydub.AudioSegment.from_mp3(path)
+    audio = pydub.AudioSegment.from_file(path)
     y = np.array(audio.get_array_of_samples())
     y = y.reshape(-1, audio.channels)
     if normalize:
-        y =  np.float32(y)/2**15
+        # full scale for the decoded sample width, not always 16-bit
+        y =  np.float32(y)/2**(8*audio.sample_width-1)
     return audio.frame_rate, y
 
 
```

### What was checked

- The repro above, before and after: 16, 24 and 32-bit PCM all peak at 0.5 after the patch.
  So does a float WAV.
- The fallback path, by forcing `soundfile.read` to raise `LibsndfileError`: 16 and 24-bit
  WAV through pydub peak at 0.5. `normalize=False` still returns pydub's int32 samples.
- An MP3 written by libsndfile reads through soundfile at the right level and length.
- `soundfile.read` raises `LibsndfileError` for an unrecognized format ("Format not
  recognised") and for a missing file. The missing file then falls through to pydub, which
  raises `FileNotFoundError`, as before.
- The patched `transkun` CLI on a 24-bit WAV gives the same MIDI as 2.0.1.
- **Not checked:** m4a/AAC through the pydub fallback, because the machine's ffmpeg was
  broken (a missing Homebrew dylib). The fallback's code path is the one 2.0.1 already uses,
  apart from the divisor.

## PR text

The title and body to paste. They don't name this project, and they carry no tool
attribution links.

**Title:** `readAudio: normalize by the file's bit depth, read with soundfile`

**Body:**

> `readAudio` divides samples by 2^15 whatever the bit depth. pydub returns 24-bit and
> 32-bit PCM as 32-bit integers, so those files come back 65536 times too loud (peaks near
> 32768 instead of 1.0). It also decodes with `from_mp3` on `main` (see #38).
>
> **Repro** (needs `soundfile` to write the test files):
>
> ```python
> import tempfile
> import numpy as np
> import soundfile as sf
> from transkun.transcribe import readAudio
>
> fs = 44100
> tone = 0.5 * np.sin(2 * np.pi * 440 * np.arange(fs) / fs)
> with tempfile.TemporaryDirectory() as d:
>     for subtype in ("PCM_16", "PCM_24", "PCM_32"):
>         path = f"{d}/tone-{subtype}.wav"
>         sf.write(path, tone, fs, subtype=subtype)
>         print(subtype, np.abs(readAudio(path)[1]).max())
> ```
>
> Before: `PCM_16 0.5`, `PCM_24 32767.98`, `PCM_32 32767.99`. After: `0.5` for all three.
>
> **The change**
>
> - Read with `soundfile` as float32 first. libsndfile scales every sample format (16, 24
>   and 32-bit int, float) to [-1, 1], and reads WAV, AIFF, FLAC, OGG and MP3.
> - Keep pydub as the fallback for formats libsndfile can't read (m4a/AAC and others that
>   need ffmpeg). Use `from_file` rather than `from_mp3`, and divide by the full scale of
>   the decoded sample width rather than always 2^15.
> - `normalize=False` behaves as before.
> - Add `soundfile>=0.12` to `setup.py` and `requirements.txt`. Its wheels bundle libsndfile
>   with MP3 support, so there's nothing extra to install.
>
> **Impact.** The CLI's transcriptions barely change, because `processFramesBatch` normalizes
> each segment's gain before the network. A 24-bit test file gave identical MIDI before and
> after. The fix matters for code that uses `readAudio` directly and expects samples in
> [-1, 1]. As a side effect, WAV/FLAC/OGG/MP3 no longer import pydub at all, which helps on
> Python 3.13, where pydub's `audioop` import fails (#29).
>
> Tested with the repro above, plus the pydub fallback forced on 16 and 24-bit WAVs, and an
> end-to-end `transkun` run on a 24-bit WAV.

## Sending it

Steve does this step (the plan reserves it for him):

1. Fork `Yujia-Yan/Transkun` on GitHub and clone the fork.
2. `git checkout -b fix/readaudio-bit-depth origin/main`
3. Save the diff above as `readaudio.patch`, then run `git apply readaudio.patch`.
4. Run the repro against the working tree (`pip install -e .` in a fresh venv, then run the
   script). Expect 0.5 for all three files.
5. Commit, push, and open a PR to `Yujia-Yan/Transkun:main` with the title and body above.
   Optionally mention it on #38.
6. Transkun is an outside project. If the fork lands under `clones/`, give it a row in the
   "Contributing to outside projects" table and the same two hooks.
