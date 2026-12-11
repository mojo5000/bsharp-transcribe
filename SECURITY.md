# Security policy

## Reporting a vulnerability

Please don't report security problems in public issues. Report them privately instead:

- with GitHub's [private vulnerability reporting](https://github.com/mojo5000/bsharp-transcribe/security/advisories/new), or
- by email to [agent@iamblockhead.com](mailto:agent@iamblockhead.com).

Say what you found, how to reproduce it, and the version (`bsharp-transcribe --version`). We
aim to acknowledge a report within a week, and will keep you told as we work on a fix. Once a
fix is released we publish an advisory, crediting you unless you'd rather we didn't.

## Supported versions

Fixes go into the latest release only. Upgrade by running the install line with the newest
tag; see the README's [Upgrade and uninstall](README.md#upgrade-and-uninstall) section.

## Scope

bsharp-transcribe runs locally and opens no network connections after the install. The most
relevant problems are in how it reads files (audio decoding, paths in `serve` requests) and
how it installs itself (`scripts/bootstrap.sh`, the Finder Quick Action). Problems in
Transkun, PyTorch, FFmpeg or another dependency belong with that project; tell us too if
bsharp-transcribe exposes them in a way it shouldn't.
