# Security policy

## Reporting a vulnerability

Please use GitHub's private reporting: go to the
[Security tab](https://github.com/Maestro8484/attune/security/advisories/new) of this
repository and open a draft advisory. That keeps the report private until there's a fix.

If that isn't available to you, open a normal issue saying only that you have a security
report and how to reach you. Don't put the details in a public issue.

This is a one-person project. Expect an acknowledgement within a week, not within a day.

## What's in scope

Attune runs on your own machine, on your own files. The things worth reporting:

- Anything that lets a **machine other than yours** reach a route that changes settings,
  writes files, or sends your Plex key somewhere. The app binds to `127.0.0.1` by default
  and the sensitive routes refuse non-local callers even when it's told to bind wider; a
  way around either of those is a real bug.
- Anything that gets past the **Home network** door (Preferences, off by default, port
  8780): a browser that has not paired reaching more than the pairing page, a paired
  browser reaching a route outside `PAIRED` in `web/lanaccess.py`, a caller outside the
  home address ranges getting an answer, or a way to pair without the code the PC shows.
- Anything that **leaks your Plex key**, into a log, a playlist file, a served page, or an
  API response.
- Anything that makes Attune **write or delete a file outside the place you pointed it at**,
  including through a crafted filename or tag.
- Anything that makes a **crafted audio file** do more than fail to analyse.
- Anything that lets a **playlist or library file** cause code to run.

## What's out of scope

- **No password on the local web server.** That's the design. It listens on `127.0.0.1` and
  assumes your own machine is yours. Another computer needs the pairing code instead (with
  Home network on, or with `--host 0.0.0.0`), and the door is plain HTTP for a trusted home
  network: someone already on that network who can watch its traffic is out of scope.
  Don't put it on the internet.
- **The `bridge/` component** binds to your whole network with no authentication, on
  purpose, and says so in its own README. That's a stated trust model, not a defect.
- **The installer isn't code-signed.** Known, stated in the README and the release notes.
- **A page in your own browser reading from Attune's local server.** It can ask, the same as
  it can ask any program listening on your machine, but it can't see the answer. Changing
  something is another matter: since 0.2.3 Attune takes changes only from its own window or a
  program on your PC and refuses everything sent under another site's name, so a way round
  that IS in scope and worth reporting.
- **Vulnerabilities in bundled third-party components.** Report those upstream. Tell us too
  if Attune ships a version you can reach, and we'll update it.

## Checking what you downloaded

`SHA256SUMS.txt` on the [Releases page](https://github.com/Maestro8484/attune/releases)
covers both the installer and the portable zip.

```
Get-FileHash .\AttuneSetup-0.2.5.exe -Algorithm SHA256
```

The releases are not code-signed, so the checksum is the only thing tying the file you have
to the one that was published. Get it from the Releases page, not from a mirror.

## Supported versions

The newest release is the supported one. Fixes go into the next release; there are no
backports.
