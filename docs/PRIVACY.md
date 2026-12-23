# What leaves your machine

Short answer: nothing, unless you set up Plex yourself.

Longer answer, with the file and the function behind every claim so you can check rather than trust.
Everything below was read out of the source on 2026-09-21 and checked against it again on 2026-12-19.

## There is no telemetry

No analytics, no crash reporting, no usage counting, no update check, no licence check, no
account, no sign-in. There is nothing in Attune that contacts the project, its author, or
any third party, at any time, for any reason. The window is drawn by Microsoft's WebView2 runtime, which belongs to Windows and not to Attune; whether that runtime talks to Microsoft on its own account was not measured here.

Attune makes network calls in exactly four places in the installed app, and they're all listed
below. You can confirm the list yourself:

```
grep -rn "urlopen\|urllib.request\|socket.create_connection" src/ web/ desktop/
```

That returns five files, not four. `web/plexsyncjob.py` matches on the word "urlopen" inside
an error message it is testing for, not on a call.

One more thing reaches your own network, and only while you have **Home network** switched on:
Attune announces the name `attune.local` there so a laptop can find it (see the end of this
page). That is `web/lanaccess.py`, through the zeroconf library, which the search above does
not show.

## The four outbound calls in the app

**1. Your own Plex server.** In `src/export.py`, the `PlexExporter` class and `probe_plex`. The address is whatever you typed into Preferences, under Plex, in the **Server address** field, and nothing goes there until you've set one up. Once you have, Attune asks that server for its playlists when the window opens and about every 30 seconds while the window is showing (which is how a change made in Plexamp turns up in Attune), and it talks to it again whenever you press **Test connection**, send or mirror a playlist, open or change a playlist under **On Plex**, or set a star rating with **Also send ratings to Plex** ticked. With that box ticked, **Read ratings from files** also sends Plex every rating it changes in the library, which replaces the rating Plex held for that song. Your Plex key goes in the request header, because that's how Plex authenticates; it goes nowhere else.

**2. A MusicIP Mixer on this machine.** `_get` in `src/musicip_engine.py`, default
`http://localhost:10002`. Only reached if you actually have that old program running. It's
the loopback address, meaning this computer talking to itself; nothing reaches the network.

**3 and 4. Two probes asking whether that MusicIP is running.** `main` in `web/app.py` and
`_musicip_alive` in `desktop/app_desktop.py`. Same loopback address, a quarter-second connect timeout,
and a `GET /api/version` if something answers. If nothing answers, Attune uses its own engine
and says no more about it.

That's the whole list. `requests` appears once as an import near the top of
`desktop/app_desktop.py` and is marked `noqa: F401`, because it's there to make the packaging tool include the library,
not to make a call.

## Two things that open your browser

Attune doesn't fetch either page. It hands the address to your normal browser and your
browser goes. Both routes refuse any caller that isn't this machine.

**Show me where, on Plex's site**, beside the Key field, opens Plex's own page explaining how
to find your key (`help_plex_key` in `web/app.py`). The address is fixed in the source and cannot be
supplied by anything else. Once your browser is on plex.tv, Plex's own privacy policy applies
to that visit, the same as if you had typed the address yourself.

**See it in Plex**, after a folder mirror, opens the playlist on your own Plex server.
That is `ps_open` in `web/plexsyncjob.py`. The address is built from the server you configured, and the
route refuses anything that is not a link to it.

## Your Plex key

Stored in your settings file on this machine. It is never written to a log, never put in a
playlist file, never rendered into a page, and never returned by any of Attune's own
endpoints, including the one the Preferences window reads its values from. The routes that
could change where it's sent, or send it, refuse any caller that isn't this machine.

**Forget this server**, beside the Key field, clears the address, the key and the chosen
library together.

## Where your data sits

| What | Where |
|---|---|
| Settings, including the Plex key | `%APPDATA%\Attune\settings.json` |
| Where you left off: the queue, the song and second, the open list and mix, with those songs' file paths | `%APPDATA%\Attune\session.json` |
| The analysed library | the database file named in Preferences, under Advanced |
| Logs | `%APPDATA%\Attune\logs\`, readable from Preferences, under Advanced |
| Copies of Plex playlists kept before a delete, a new order or a removal of several songs | `%APPDATA%\Attune\plex-backups\` |
| Playlist files as they stood before Attune wrote over them | `%APPDATA%\Attune\playlist-backups\` |
| A list of the mixes and playlists Attune has saved or sent, with their songs | `%APPDATA%\Attune\ledger.jsonl` |

`%APPDATA%` is `C:\Users\<you>\AppData\Roaming`. Uninstalling deliberately leaves that folder
alone so a reinstall doesn't cost you another overnight scan. Delete it by hand if you want
no trace.

The analysed library lists every music file path, album and track name on your machine. It's
ordinary personal data. Don't post it in a bug report.

## What the analysis stores

For each track: the file path, the tags already in the file, and two sets of numbers derived
from the audio. No audio is kept. The numbers aren't reversible into sound.

## One more, from source only

If you install from a source checkout, `tools/fetch_model.py` downloads the audio model from
this project's own GitHub release assets (`MODEL_URL` in `tools/fetch_model.py`). That's a
deliberate command you type, once, and it isn't part of the installed app, which already has
the model inside it.

The optional `bridge/` and the research scripts in `eval/` and `tools/` are not part of the
app either. `bridge/bridge.py` talks to MusicIP, and `bridge/README.md` explains its own
trust model, which is different from the app's and worth reading before you run it.

## Attune serves a local web page, and that is worth understanding

Under the window, Attune is a small web server that your machine talks to. By default it
listens on `127.0.0.1` only, which nothing else on your network can reach.

With **Home network** turned on in Preferences (off until you turn it on), it also listens
on port 8780 on every address of this PC, so a browser on another computer in your house can
use it, the way a home media server does. There's no code or password: only callers from a
home network address (10.x, 172.16 to 31.x, 192.168.x) are answered at all, a page from any
other web site can neither change anything nor reach Attune by another site's name, and
saving turns it on or off at once. A computer on the home network can make and save
playlists, send to Plex and change stars, tags and cover art. Like the window, it sees each
song's file path, the playlist folder's path, and your music folder as this PC, the network
and Plex spell it. It never gets the rest of your settings (the Plex address, where ffmpeg
lives), the folder browser, scans, Copy to
USB, the Plex folder mirror, or any way to change your settings or reach your Plex key. The
connection inside the house is plain, unencrypted HTTP. Don't expose it to the internet. The rules are in `web/lanaccess.py`, and
`tests/test_lan_access.py` walks every route to hold them.

While **Home network** is on, Attune also answers to the name `attune.local` on your home network, the way a network printer or a smart plug announces itself (mDNS, on UDP port 5353), so the address to type is `http://attune.local:8780`. The announcement says the name, this PC's home-network address and the port, and it stays inside your network. Nothing is announced while Home network is off.

The developer's `--host 0.0.0.0` switch on `web/app.py` gets the same rules.
