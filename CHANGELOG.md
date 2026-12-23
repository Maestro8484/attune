# Changelog

All notable changes to Attune are documented here.
Format loosely follows [Keep a Changelog](https://keepachangelog.com/).

## [Unreleased]

## [0.3.0] - 2026-12-23

### Added (2026-12-23, one press to music)

Each of the three ways in below took a few steps before a song played, and each now has one press that goes straight to a playing mix.

- **Play a mix of this.** With **Describe** on and a description typed, the top line of the list has a **Play a mix of this** button. One press makes a mix that opens with the few songs that sound most like your words (up to five, no two by the same artist), carries on between them and starts playing, and you can save it or send it like any other mix. If you would rather start from one song, click it and press **Create Mix** as before.
- **Mix, on the Rediscover row.** The Rediscover row in the side column has a **Mix** button. One press picks one of your forgotten favorites to start from, makes a mix drawn only from the others and starts playing, without opening the list first. If you have not rated or loved anything yet, it says so and leaves the mix on screen as it is, with a link to your Library to rate a few and a link that makes a mix anyway from a song you have not played in a year. The same goes when your favorites were all played in the last year, or when too few are waiting to fill a mix: a link makes one from a favorite anyway. The same kind of link comes up if an Earfeel word has too few songs behind it, and none of these notices is in red.
- **Earfeel mix.** A new group in the side column, under Rediscover, has a row each for Pulse, Glow, Heat, Voice and Grain with a button for each end (still or driving, somber or bright, cool or fiery, wordless or sung, circuit or wood). One press makes a mix kept to the third of your library furthest that way and starts playing, and the song it opens with comes from the far end of that third. It is shown for a library on the current kind of sound fingerprint, the same as the Earfeel choices in **Options**.
- After a press on **Mix** or on an Earfeel end, your next mixes keep to those songs too. The words in the top bar say so (only: Heat fiery, for example; on a narrower window they are cut short, and resting the mouse on them shows them whole), and the x beside them lets any song in again. A mix made from a description is kept to those songs as well while they are there.

### Fixed (2026-12-23, found by trying 0.3.0 as a newcomer would, before it went out)

- **A zip that Windows has blocked now says so.** A portable zip downloaded with a browser and unzipped with Windows itself never opened: all you saw was a box of error text. Attune now says that Windows has marked the files as downloaded and what to do (right-click the zip, Properties, Unblock, unzip again). The install guide says it too. The installer never had this.
- **Fingerprint every song again will not start while your music is out of reach.** On a library from Attune 0.1, that button cleared the old fingerprints first and then read every file, so with the music drive unplugged it left the library with no fingerprints and no mixes (the copy it makes first was the only way back). It now checks that the files are there before it clears anything, and says how many are missing and where if they are not.
- **Not Mixable says the right thing for a library from Attune 0.1.** A new song read into such a library was shown as waiting on a rescan, which could not help. It now says the library needs bringing across and where (Preferences, Library, Sound fingerprints), and that page now also says Describe and the Earfeel mixes are not offered until then.
- **Preferences no longer says the audio reader is not found when it is there.** On a PC with no ffmpeg of its own the line read "not found" while songs were being read with the copy Attune comes with.
- **Only one row of the side column is lit at a time.** Rediscover stayed lit after you went to Library, Mix or Now Playing.
- **A page from another web site can no longer ask Attune for anything.** It could already change nothing. It could still send a question blind, without seeing the answer, and one long enough held the window for up to half a minute, or loaded the 501 MB description file. Attune now refuses those, and a filter with more than 60 rules is refused with a sentence instead of being worked through.
- **A bad filter sent to Attune gets a plain sentence back**, where some shapes used to get an error page, and one odd character in a saved mix can no longer stop Attune keeping where you were.
- **The first scan says what it is doing in plain words.** The line under the bar read "Embed (onnx)" while the fingerprints were being made. It now reads Reading tags, Listening to each song, Making sound fingerprints and Measuring loudness.
- **A click beside the Welcome box no longer puts it away.** One stray click during the first scan closed it for good, and the Start mixing button it ends with never came up. Its X and Skip for now still close it.
- **A press that comes too soon says so.** Pressing a second one-press button while the first mix was still being made did nothing and said nothing. It now says the last mix is still being made.
- **The Describe box can be read at the window's ordinary size.** Its hint was longer than the box, so it showed the first few words and a cut. The hint is now "Describe a sound" and the examples come up when you hover over the box, as do the words that say what your mixes are kept to.

### Fixed (2026-12-23)

- **A damaged description model says so.** If that file is cut short or damaged on disk, Describe used to say only that it would not load. It now says the file is damaged and that installing Attune again puts a good one back, with your library and settings left as they are.

### Added (2026-12-23, where the method came from, and how to cite it)

- **A dated account of the rediscovery method**, [docs/REDISCOVERY.md](docs/REDISCOVERY.md): what Rediscover, Earfeel and Describe it are, how each works, what is the author's and what is borrowed and from whom, who else does parts of it, and the dates.
- **A citation file**, `CITATION.cff`, which GitHub shows as "Cite this repository" on the project page.
- **OpenAI is credited for the description model's vocabulary.** The roberta-base vocabulary is the one OpenAI published with GPT-2, so its notice now sits beside Facebook's in the notices.

### Added (2026-12-22, three ways to find the music you forgot you had)

Attune is about rediscovery as much as it is about songs that sound alike, and until now most roads into the library started from a song you already remembered. These three do not.

- **Describe it.** Press **Describe** in the search box (on a narrow window the switch shows as a pencil, and says Describe when the mouse rests on it) and type what you want to hear instead of a name: calm instrumental piano, driving rock, sad and slow. Attune lists the 100 songs in your library that sound most like the words, best match first, and you start a mix from any of them the usual way. It looks only among what you have selected, so a genre, an artist or an album picked in the panes narrows it, and so does Rediscover or a Smart View when one of those is open (playlists, auto-playlists, collections and folders do not narrow it yet: a description always searches the library); click a column header to sort the 100 another way. The words are matched against how the songs sound, never against titles or tags, and nothing leaves the PC. The first description takes a second or two while the description model is read from the disk (about 1.3 seconds on my PC, which has a fast solid-state disk, and longer from a hard disk), and later ones are immediate. It needs a library on the current kind of sound fingerprint and the description model, a 501 MB file; where either is missing the switch says which, and a library with nothing scanned yet is told to scan first.
- **Rediscover.** A new list near the top of the side column: every song you rated 4 stars or more, or loved, that you have not played in Attune in the last year. Open it to browse them, or press **Make mixes pick only these** on its top line (the same thing as **Only favorites not played in a year** in **Options**) and every mix you make is drawn from those songs alone until you turn it off. It is also a rule you can use in an auto-playlist.
- **Earfeel you can use.** Pulse, Glow, Heat, Voice and Grain were things Attune showed you about a song. Now you can ask for them. Under **Only songs where** in **Options**, each has a choice of its two ends: Pulse still or driving, Glow somber or bright, Heat cool or fiery, Voice wordless or sung, Grain circuit or wood. Picking an end keeps a mix to the third of your library furthest that way. In an auto-playlist each is a number from 0 to 100, so "Heat is at least 80" or "Voice is between 0 and 20" are rules like any other. Like Describe, the Earfeel choices need a library on the current kind of sound fingerprint; on the earlier kind they are not shown.

### Fixed (2026-12-22, Attune opens where you closed it)

- **Close Attune and open it again, and it is where you left it.** The same queue, the same song stopped at the same second (within one second, and paused: press play to carry on), the same list on screen, whether that was a mix, a playlist, a Plex playlist, a collection, an auto-playlist, Now Playing or the library with its search, genre and artist choice and sort. The mix you had built is still there with its votes and removals, the list is scrolled to where it was, and the volume, shuffle, repeat, equalizer, radio and crossfade are as you set them. Before, the installed program forgot all of this at every close. It is kept in a small file, `session.json`, beside the settings file. If songs were added to or removed from the library in between, each song in the queue and the mix is found again by its file, and one that is gone simply drops out. Not kept: which rows were selected, and the Undo history.

### Added (2026-12-21, a menu bar across the top)

- **Attune now has the row of menus a Windows program has: File, Edit, View, Controls, Tools and Help, at the very top of the window.** What you do most is in it under the name you would look for: make and save a mix under File, undo, select, tags, stars and Preferences under Edit, what is on screen and which columns show under View, the player under Controls, the library, recipes, Plex and the Preferences pages under Tools. Nothing was taken away or moved; the buttons, the right-click menus and the keys all work as before. Click a name to open it and slide across the others, or use the keyboard: Alt goes to the row, Alt with a name's underlined letter opens that menu, the arrow keys move, Enter picks, Escape steps back. Each item shows its shortcut key where it has one, a tick where it is switched on, and hover help; an item that cannot be used right now is greyed and says why when you rest on it. Two things are new with it: File, Exit closes the window, and Help opens Attune's page and its list of versions in your browser. From a laptop on your home network the same row shows without the items that stay at the PC.

### Added (2026-12-21, an address you can type)

- **Attune answers to `http://attune.local:8780` on your home network.** While Let other computers on my home network open Attune is on, the PC now also goes by the name attune.local, the way a smart plug or a network music player does, so there is no PC name or row of numbers to remember. Preferences, Home network shows it first, with the PC's own name and address after it as before. A phone or laptop that cannot find names ending in .local (some older Android phones) still gets in by the numbers. If two PCs in one house run Attune, the first one keeps the name and the second offers its own name only.

## [0.2.6] - 2026-12-21

### Added (2026-12-21, a right-click menu on everything in the side column)

- **Right-click anything in the left column and get what you can do with it.** A saved playlist, an auto-playlist, a collection, a Plex playlist, a folder, a smart view, each heading and the items at the top each open a menu that fits: Open, Play, Play next, Add to queue, Rename, Duplicate, Edit rules, Open location, Remove and the like. Play and Add to queue on a folder take the songs of its subfolders too, so an artist's folder plays the artist (the first 500 songs of a bigger folder). The Menu key and Shift+F10 open the same menu on the item last clicked. A saved playlist can now be renamed or deleted from its menu; a deleted one is kept as a copy in playlist-backups first.

### Added (2026-12-21, a library you scanned is never thrown away by an update)

- **Every new version is checked against the libraries the old ones made.** A small sample library written by each published version, 0.1.0 to 0.2.5, is opened by the new code on every change; it has to keep every song, sound reading, fingerprint, star and play count, keep its kind of fingerprint, and still make a mix, or the change is stopped. No update may ask you to delete your library or scan it again.

### Changed (2026-12-21, Preferences say where everything is kept)

- **Preferences now writes out the real folder of everything Attune keeps, from your playlists to the settings file and the safety copies, each with an Open folder button, on a new Where things are kept page and under the setting it belongs to.**
- **In a mix, the export box now takes the songs you selected, as it already did in a playlist; with nothing selected it takes the whole mix, and a new mix starts with nothing selected.**
- **Save to playlist folder now opens the playlist it saved, as Save as new already did, and the Genius button's hover text says Genius picks the song itself.**
- **The Preferences button stays on screen in a window 1024 wide; the top bar drops the Undo and Redo words and shortens its two labels to make room.**

### Fixed (2026-12-21, the count over an Adventure)

- **The line over an Adventure counts the songs on the way and nothing else.** A full one of 100 songs read "99 stops of 98", because the song it ends on was counted as a stop too. It now reads "98 stops of 98".

### Fixed (2026-12-21, a playlist saved over another of the same name)

- **Save to playlist folder keeps the playlist it writes over.** Saving under a name that was already taken replaced the old playlist with nothing kept. The old one now goes into playlist-backups first, and the window says where it is.
- **Only playlists are opened from the playlist folder.** Another file in that folder could be asked for by name, and its lines came back, also to a computer on your home network. Anything that isn't a playlist file is refused now.

### Fixed (2026-12-20, getting a mix into Plex for the first time)

- **A Plex server on Windows finds your songs.** Attune finds each song on Plex by where its file is, and it always wrote that path with forward slashes, while a Plex server on Windows keeps its paths with backslashes. Not one song matched, so every mix sent to Plex came back with nothing found and every song in an On Plex playlist showed greyed. Paths are now compared whatever their slashes, and whatever their capital letters, so one letter of difference between the two spellings of a folder no longer loses a song. On the reference library (Plex on a NAS) 2,000 songs picked at random matched 1,998 where they matched 1,997 before, and the On Plex playlists show exactly the same songs as before.
- **Plex can be set up from the Plex page alone.** Sending a mix to Plex also needs the folder your music sits under, as this PC sees it and as Plex sees it, and those two fields were only on the Playlists and export page, greyed out unless the matching path style was chosen, and took effect only after a restart. Someone who followed the walkthrough had a working connection and a Plex playlist button that kept saying Plex was not set up. Preferences, Plex now has **Your music folder** with both fields, they take effect when you save, and the walkthrough has the step.
- **Attune offers both folders.** After Test connection, the Plex side offers the folder Plex says it keeps the library in, with a **Use this** button; a library Plex keeps in several folders is offered as the folder they share. The PC side offers the folder your library is scanned from. Neither is filled in by itself.

### Added (2026-12-20, Attune from a laptop on your home network)

- **Attune opens in a web browser on another computer in your house.** Preferences has a new Home network page: tick **Let other computers on my home network open Attune**, press Save, and it opens at once and shows the address to type on the laptop. No code and no password, the way a home media server works. The laptop makes, steers and saves mixes, edits playlists (Plex ones too), sends to Plex and changes stars, tags and cover art; the music plays on the laptop. Preferences, scans, repairing the library, removing songs, renaming or deleting a saved playlist file, opening a folder, Copy to USB and the Plex folder mirror stay at the PC.
- **Off in every copy until its owner turns it on.** Only computers on the home network get an answer, never the internet, and a page from another web site cannot change anything through it. On a network that isn't your home, untick it.

## [0.2.5] - 2026-12-20

### Changed (2026-12-20, a more compact side column)

- **Each list in the side column folds shut on a click of its heading.** Auto-Playlists, Collections, Playlists and On Plex fold the way Smart Views and Folders already did, so the list you are using gets the height. Which of these four are shut is remembered (Smart Views and Folders still open the way they always start).
- **A section with nothing in it is one line.** Auto-Playlists and Collections say "none" beside the heading where they used to spend a row on "No auto-playlists yet".
- **The headings between the lists are shorter**, which gives the lists about two more rows in a small window.
- **Collections takes only the rows it has.** One collection used to be given a third of the spare height.
- **The Find a playlist field stays when Playlists is folded**, because it narrows On Plex as well.

### Fixed (2026-12-20, side-list heights in a short window)

- **A side list can be dragged taller in a short window.** With the window short enough that the column was full, every list sat at its smallest and a drag could not make one taller at all. A list can now be dragged up to nearly the height of the column, and the column scrolls for what no longer fits. The edge you drag is drawn faintly all the time, so it can be found.

### Fixed (2026-12-20, the window's layout)

- **The song list and the side lists are the way you left them the next time Attune starts.** Column widths, which columns are shown, the heights of the lists in the side column, which of them are folded shut and the fields of the mix filter are kept in the settings file now. Still not kept, among others: the widths of the side column and the right pane, whether Smart Views and Folders are open, list or album view, and the player's own settings such as the volume, shuffle, the equalizer and the play queue. Before this they lasted only until Attune was closed: the installed program gives its window a clean start every time, so what the window kept for itself was gone.

## [0.2.4] - 2026-12-20

### Added (2026-12-19, list heights in the side column)

- **Each list in the side column can be made taller or shorter.** Folders, Auto-Playlists, Collections, Playlists and On Plex each have an edge under them: drag it up or down, the way a column's edge is dragged sideways. A double-click on the edge puts it back. A drag stops when the lists around it are down to their smallest, and if the window is later too short for the heights you set, the column scrolls so no list is out of reach.

### Fixed (2026-12-19, the side column)

- **Collections no longer vanish in a crowded column.** With a dozen auto-playlists, a long playlist folder and the Plex list in a short window, the Collections heading and its list were squeezed to a sliver. The heading keeps its height and the list keeps two rows.

### Added (2026-12-19, a filter on the mix)

- **Only songs where.** Mix options has a new block under the collection: hold a mix to a span of years, to songs you rated so many stars or more, to any of several genres, or to the rules of one of your auto-playlists. Attune applies it before it picks, so you get the closest songs that pass, not a list with the others pulled out afterwards. The line under the fields counts the songs that pass as you fill them in ("Leaves 2,204 of 21,183 songs"). A pill beside the collection pill shows the filter, and its x clears it. It holds for a mix, a blend, an adventure, radio and the list you get after a vote, and with a collection a song has to be in the collection and pass.
- **The song you start from doesn't have to pass.** A 1966 song can start a mix of songs from 2011 on. It sets the sound, sits at the top marked "starting song, outside the filter", still plays, and is left out of what you save, export or send.
- **What the filter decides stops scoring.** With a year in the filter, year no longer counts for or against a song, since every song left has already passed; the same goes for genre. The line under the filter says when that is happening.
- **A filter that leaves too few says so.** Ask for 100 when only 27 songs pass, and the line under the fields says so before you make the mix. With the Year fields, a song with no year never passes.

### Changed (2026-12-19)

- **A collection takes up to 5,000 songs from what is on screen.** It used to take the first 500 and stop without a word. Past 5,000 the window says so and points at the filter above, which has no limit.
- **Preferences says what MusicIP is for.** The Engine field now reads "Auto: use MusicIP Mixer if it is running, else Attune's own", with a line under it, and the walkthrough has a paragraph on it. Nobody needs MusicIP; it is there for people who still run it.
- **Track numbers are kept, not read from the file each time.** With the Track column on, every page used to open each of its songs to read the number. Attune now reads them once in the background (about three and a half minutes for 21,000 songs, the first time only) and keeps them. A page with the column on then comes up in about a quarter of a second, where one not seen before took 1.6. Editing a tag, or changing a file, updates the kept number.
- **Opening Attune twice gives you the window you already have.** A second copy used to open beside the first, and the two wrote over each other's settings (with both saving as fast as they could, 130 of 600 saves failed). Now the second one brings the open window forward, out of the taskbar if it was minimized, and closes.
- **The first pass of a scan is a little quicker, and writes the same numbers.** Six of the measurements each worked out the same picture of the song for themselves; they now share one. On 30 songs, with the analyzer in the last version and the new one side by side, that pass took about a tenth less time in two runs of three (the other run went the other way), and every stored number was the same.

### Changed (2026-12-19, faster, and every list the same)

Timed on a library of 21,183 songs, and on a made-up one of 511,440 built from it to see what a very large library does. Before and after, 709 mixes, radio batches, blends, adventures and list pages were compared song for song and score for score: none moved.

- **Library pages come up at once.** Every page of the song list used to open all 200 of its song files to read the track number, for a column that has been hidden unless you turn it on since September. A page of songs not looked at before took 1.5 to 2 seconds. It now takes about 20 milliseconds. The Track column is still there to turn on (right-click the column headings).
- **A new mix appears sooner, for the same reason.** Its 100 songs were each opened for that hidden number, about 0.7 seconds on top of making the mix. That is now a few milliseconds.
- **The first mix after opening Attune no longer makes you wait.** It used to take about 1.5 seconds, because one table was built the first time it was needed. That table is now built as soon as the library has loaded, and built in a third of the time.
- **Every mix is made faster:** about 60 milliseconds down to about 10 on 21,000 songs, and 1.2 seconds down to about a quarter of a second on 511,000.
- **Adventure is faster:** 0.57 seconds down to 0.10, and 14 seconds down to under 3 on 511,000 songs.
- **A very large library needs far less memory for its first mix:** on 511,000 songs it took 35 seconds and 21 GB; it now takes under a second, and the most Attune holds at any point is 9 GB, while the library loads. Opening a library that size takes longer than it did, 58 seconds where it took 42 (one timing each), and it holds about 4 GB once open where it held 3.5.

### Fixed (2026-12-19)

- **The line "This list was chosen mostly by..." now follows the dials you moved.** A mix made with a dial moved (Era turned down to 0, say) was made correctly, but the shares shown for it were worked out with the dials where they were saved, so it could say year carried a fifth of a list that year had no part in.

## [0.2.3] - 2026-12-19

### Added (2026-12-19, the window says which version it is)

- **Attune tells you its version.** Open Preferences and the version sits at the top, beside the title, so when something goes wrong you can say which one you're on without hunting for the installer you downloaded.

### Changed (2026-12-19)

- **The export panel no longer warns you about a network share you don't have.** With no network folder set, the line under **Path style** used to read like a fault ("Paths will stay local: Attune still needs..."), although the playlist saved and played fine on the PC it was made on. It now says the paths will be this PC's own, which is all you need to play the list here, and where to set a network folder if you want another device to play it.
- **Removing several songs from a Plex playlist saves the list first.** One song is put back by adding it again, but Ctrl+A then Delete could empty a playlist with nothing kept. Removing more than one song at once now writes the playlist's songs to a file in `plex-backups` first, the same as a delete or a whole-order change, and the window says where the file is.
- **A playlist file is kept before Attune writes over it.** Saving into a playlist from your playlist folder writes the whole file again, with every path in the **Path style** you chose, and that file may be one another program made. The first save of the day now keeps the file as it stood in `playlist-backups` beside Attune's settings, and the window says where.
- **A "Save this order" that fails part way says where the copy is.** The order is saved by emptying the playlist on Plex and filling it again, so if Plex stops answering in the middle the playlist is left short. The message now names the file the songs were saved to first.

### Fixed (2026-12-19, the pages against the program)

- **The privacy page says when Attune talks to your Plex server.** It used to say nothing went there until you pressed a button. Once a server is set up, Attune asks it for its playlists when the window opens and about every 30 seconds while the window is showing (which is how a change made in Plexamp turns up), and a star rating goes there too while **Also send ratings to Plex** is ticked.
- **The first-run page says what writes into a song file.** Uninstalling never touches your music, which is what the page meant, but a star rating and **Edit Tags** do write into the file, and the page now says so. It also says that Attune puts the file's date back afterwards, so a backup that goes by date may not notice the change and an .sfv or .md5 file kept beside an album will no longer match that song.
- **The notices credit Music Assistant** for the prompt pairs behind the five Earfeel directions (Apache-2.0). The source had said so for a while and the notice pages had not.
- **The "no music library" message stops telling you to open Preferences,** which can't be reached from the screen that shows it.
- **The README says how big the download is and how long the first scan takes.** About 450 MB for the installer (about 900 MB once installed) and about three seconds a song on my desktop PC, so close to an hour for every 1,000 songs. It used to say only that a big collection takes hours. It also lists the Plex playlist editing, which it had left out.
- **The engines page and the validation guide match the program.** The Engine field starts on Auto, the two tick boxes are called what the window calls them, and the 79-number descriptor is described as kept in V2 (the page had it as dropped).

### Security (2026-12-19)

- **A web page can no longer talk Attune into changing anything.** Attune runs a small server on your own PC for its window to talk to, and it used to trust anything that came from the same PC, which includes a page open in your browser. It now refuses a request that changes anything unless it comes from Attune's own window or a program on your PC, and it refuses everything sent under another site's name.
- **Four of the libraries that come inside the installer were moved to their patched versions** (certifi, urllib3, Werkzeug and msgpack), after their makers published security fixes for the ones 0.2.2 carried.

### Added (2026-12-18, every Plex playlist editable in the window)

- **On Plex, in the sidebar.** Every audio playlist on your Plex server is listed, whichever app made it. Open one and change it right there: drag to reorder, Delete to remove, drop songs on its name to add, Rename and Delete in its bar. Each change goes to Plex the moment you make it, and the list on screen is read back from Plex afterwards.
- **Changes made in Plexamp or Plex Web show up in Attune** within about 30 seconds, without exporting anything again.
- **Smart playlists open read-only**, marked with a lock, because Plex builds them from a rule.
- **A copy is saved before anything that can't be undone.** Before a delete or a whole-order change, the playlist's songs go into a file in `plex-backups` beside Attune's settings.

### Changed (2026-12-18)

- **A playlist from your playlist folder saves itself when you drag a song.** The Save button now appears only after a column sort, as **Save this order**.

## [0.2.2] - 2026-11-09

### Fixed (2026-11-09, a rescan that would not stop)

- **Closing Attune now stops the scan.** Closing the window during a scan used to leave the
  analyzer running in the background for hours, on every processor core, saving nothing, until
  it was ended from Task Manager. The analyzer is now tied to the window: however Attune ends,
  Windows ends the analyzer with it, within seconds. The analyzer also stops by itself when
  nothing is reading its progress any more.
- **A changed file date no longer sends the whole library back through analysis.** A scan used
  to decide a song had changed by its "date modified" alone, so editing tags or syncing dates
  between two drives queued every song to be listened to again, about four hours on a library of
  21,000. A scan now checks the audio itself and re-listens only to songs whose audio changed.
  A library made by an earlier version is covered from its next scan on.
- **The same music under a second folder is refused, not listed twice.** Scanning a folder
  whose songs are already in the library under another folder or drive letter (a NAS copy of
  the same music, for one) used to add every song a second time. The scan now stops before
  importing anything and says which folder already holds them.
- **The scan log no longer reads like a failing scan.** The MP3 decoder's remarks about odd tag
  frames and stray bytes, hundreds of lines saying "error" for songs that decoded perfectly,
  are counted in one line per stage instead of written out. A song that really could not be
  read is still counted and named.

### Added (2026-10-06, loudness measured the broadcast way)

- **Every song's loudness, measured the way radio and streaming services measure it.**
  `tools/loudness_scan.py` reads each song once with ffmpeg's EBU R128 meter and stores its
  integrated loudness (LUFS), loudness range and true peak in a new table beside the library.
  It copies the library first and checks the copy, picks up where it stopped if interrupted,
  measures a song again when its file changes, and never writes into a music file. On a library
  of about 21,000 songs it took 80 minutes. A scan now measures its new and changed songs by
  itself, as its last step, about a quarter of a second a song; if that step fails, the scan
  still counts as done and the next one measures what it missed.
- **Loudness as an ingredient the engine can weigh, off by default.** The `loud` weight scores
  how near a song's loudness sits to the seed's, the same way the year is scored. Scored on 198
  seeds by three outside judges, it brought the lists closer to MusicIP Mixer's and further from
  what listeners play together, so it ships at 0 and no list changes. The library stats report
  it and a mix accepts `loud=`, ready for a dial. A library without the table scores exactly as
  before.
- **Radio holds loudness by the measured number.** Radio's steady, rising, falling and wave
  settings used to judge loudness by a rough average of the waveform, which treats quiet and loud
  songs unevenly. In a library with the loudness table they now use the measured loudness, and a
  song added since the last measurement gets an estimate from that rough average. On about
  21,000 songs, 200 random seeds: "hold steady" kept 88 in 100 songs about as loud as the seed
  (within two steps on the broadcast scale), up from 70, and the rising, falling and wave
  shapes follow their target more closely. A library without the table plays Radio exactly as
  before.

### Added (2026-10-06, the knobs in the fold, and the hand-offs in the list)

- **When fewer than 10 songs sound enough like the seed, the folded line says so and points
  to the fix:** "only 9: widen it" opens the fold at the cut-off.
- **The cut-off is a slider in the open fold, tied both ways to the dashed ring in the
  drawing: drag either one.** The count and the dots over the cut-off move at once, read from
  the run's own record, and the list re-mixes while the pointer is still held (about a quarter
  of a second on the reference library), without the reveal. Beside it, "Never fewer than" and
  the length do the same. Each knob writes the same setting Mix options holds (the cut-off is
  now called Cut-off there too), so the two never disagree; a whole drag is one step for Undo,
  and one entry in Runs. "Lower the cut-off" moves the slider to the dotted ring it previews.
- **The list carries the hand-offs in its left edge:** a link from each song to the next, as
  thick as the two sound alike, the weakest one red with a dot, the same numbers as the thread
  in the drawing. Shown while the list is in play order, like the cut-off line.
- **The MusicIP-taught profile is named where it is on:** a small pill in the top bar, the
  engine name in Mix options, and its own chip in Presets (the V2 chips give way to it, as
  they do to the sound profile's). The pill, like the "from:" pill beside it, opens Mix
  options; neither did until now.

### Changed (2026-10-06, easier to read)

- **The faintest grey text is one step brighter** (halfway to the second grey, in every
  theme) and **no text is smaller than 11 pixels** (37 places were 9 to 10.5), the drawing's
  own labels included.

### Changed (2026-10-06, lists fill, and one recording once)

- **The sound profile's cut-off moved from 0.54 to 0.30,** on the owner's yes, placed where a
  100-song list fills for nearly every seed, as MusicIP's does: measured on 100 random seeds,
  at 0.54 the median list kept 28 songs and a third kept under 10; at 0.30 the median keeps 100
  and 2 in 100 seeds keep under 10. The picks and their order are unchanged. Three outside
  judges (Last.fm, ListenBrainz links, two blind readers) ranked this profile's picks above
  MusicIP's and above the MusicIP-taught head's, so the count was the whole of what was short.
- **One recording once, without a catalog.** A song the library holds in two files (another
  album, a compilation, a live take) is taken once: the walk blocks a song carrying the name of
  the seed or of a song already on the list (artist and title, the title without its live,
  remastered or bracketed note). The seed's own twin is never the first pick. The trace counts
  them as duplicates, the word it already had; the same recording under a different title is
  still the near-twin re-pick's job, as before. On the reference library 2,759 names are held by
  6,929 files, and on 100 random seeds the block fired in 71 lists.

### Added (2026-10-06, a head taught by MusicIP Mixer, selectable by name)

- **A third scoring profile, `musicip`, started with `--profile musicip`.** The fingerprint
  and the 79 sound descriptors go through a small head taught by MusicIP Mixer's own lists,
  pulled through its local API for every song it knows at the owner's setting (style 5,
  variety 0), and nothing else is scored. On 198 seeds it was never taught, its 99 best
  share 21.9 songs with MusicIP's 99 (the engine's walk 20.5) where the sound profile shares
  5.6, the plain fingerprint 6.0 and a random list 0.6; MusicIP agrees with itself 99 of 99
  at that setting. Candidates limited to the 17,124 songs MusicIP knows; the whole pool is
  21,118. Its cut-off sits where the fit stops predicting MusicIP's picks, so a 100-song
  list fills for every seed, as MusicIP's does. Never chosen for a library on its own: a
  trained-weight library still gets the sound profile, and this one refuses a library of
  the earlier fingerprint kind. Not yet judged by ear. `src/models/musicip_head.npz`,
  `eval/train_musicip_head.py`, `eval/musicip_agreement.py`, `eval/musicip_line.py`.
- **A head may read the sound descriptors beside the fingerprint.** The head file carries
  the z-score it was trained with; the engine runs it with numpy alone, as before.

### Changed (2026-10-06, the mix gets its room back, and the connections drawn)

- **The card over a fresh mix folds to one line.** An arrow, a small drawing and the
  sentence that decided the list ("Only 9 songs you own sound enough like Sandstorm"). The
  card and its six bars took up to 340 pixels of a small window, so four songs of fifty
  were in view; folded it takes 32, and sixteen are. Open it with the arrow, the drawing
  or the sentence for the explanation, the controls and the bars; it stays as you leave it.
- **The connections, drawn.** Every song Attune looked at sits around the seed, nearer the
  middle the more it sounds like it, a line from the seed to each; the cut-off is a dashed
  ring, songs held back are red, and the list is threaded through in play order, round
  clockwise from the top, each hand-off thicker the closer it is. It sits beside the
  sentence over the list, large when the card is open, and at the top of Show the magic.
  Hover a bar ("9 sound enough like it") and only those songs stay lit; click a song for
  Why this pick.
- **The reveal plays for five seconds and draws the connections.** The way the list was
  built, in the order it happened: every song scored, a ring walking out from the seed with
  each song appearing as it passes, the cut-off, the songs held back, the list threaded
  through. One line beside it says what is happening and the bars count in step. Then the
  drawing shrinks into the small one over the list. Any click or Esc still skips it, and
  Preferences, Appearance still says when it plays.

### Added (2026-10-06, the engine's work shown where you already look)

- **The drawing and the list point at each other.** Rest the pointer on a song in the list
  and its dot and its line from the seed light in the drawing; rest it on a dot and its row
  lights. The song playing glows on the thread, and the part of the list already played is
  drawn solid, so you can see where the mix has got to.
- **The list shows the cut-off.** A dashed amber line runs between the last song over the
  cut-off and the first one filled in, labelled with the cut-off; the Status column says
  "the seed", "over cut-off" or "filled in"; every Fit meter has a tick where the cut-off
  sits. The header counts "50 songs + the seed" instead of 51 tracks.
- **Lower the cut-off says what it would do.** Hover it and a dotted ring shows in the
  drawing where the cut-off would go, just under the best song that missed, with how many
  of the songs looked at sit in between.
- **The side panel under the cover says what this song is to the mix**: its place, how
  close it is to the seed, how alike the hand-offs in and out are, and its Earfeel beside the
  seed's. With nothing playing from the list, what carried the mix, its years and the
  list's Earfeel on average.
- **The green display carries the mix while a song of it plays**: its place, its fit and its
  hand-off, after the title.
- **After a vote or a change, the songs that came in are marked** with a + by their number,
  and the fold line counts them ("36 new · 15 stayed"); click it for the full comparison.

### Fixed (2026-10-06)

- **Why this pick drew its ingredient bars empty.** They draw again.
- **Fit reads as a percent in the list**, as the drawing and the sentences say it (93%, not
  0.93).
- **The count bars say they are on a log scale**, and "looked at" says its true share ("1 in
  101 of those scored"), since 209 drew longer than half of 21,118.
- **A fresh mix no longer shows the Library's sort arrow** over a list that is in play order.

## [0.2.1] - 2026-10-05

### Changed (2026-10-05, the sound-alike cut-off after a vote, by ear)

- **A voted list keeps far more of its songs.** After a More or Less Like This, a list is
  judged on sound alone against a cut-off that was placed at 79% by a rule of thumb, and
  it kept two or three of fifty. The cut-off now sits at 66%, placed by ear: four
  playlists from one steered list, down to a song at 67%, all heard as still sounding like
  the seed. One seed, one vote; a second seed would make it firmer.

### Changed (2026-10-05, the icon)

- **Attune has its own icon on the taskbar, the desktop and in the Start menu.** The
  window's mark: the amber diamond from the top bar on a gunmetal tile, with an eighth note
  cut out of it. Until now the program file carried no icon of its own, so Windows showed
  the build tool's stock picture, a floppy disk with a feather. The window's tab shows the
  same mark, and the setup program too.

### Added (2026-10-05, evening: the numbers in words, and Show the magic)

- **The mix header says what happened in a listener's words.** In place of a line like
  "9 of 100 fit the line of 0.54 ... the first, at 0.511", a card over the list reads:
  "Only 9 songs you own sound enough like Sandstorm. You asked for 100. Attune kept going
  to 50 so you have something to play; the 41 marked ~ are past the cut-off. The best of
  those, Love Island, missed it by a little (51% of a twin's score; the cut-off is 54%).
  On the way, 55 close songs were held back so no artist repeats within three songs."
  Every sentence is built only from counts the engine kept. Under it sit the controls that
  change the outcome, as buttons: Lower the cut-off, Ask for 50 instead, Clear the votes.
- **The sieve.** The numbers of the run as bars sized by count, narrowing in the order the
  code ran them: in your library, can be mixed, looked at, taken, sound enough like it, on
  the list. The deciding bar glows; the cut-off is a dashed line; a list filled in past the
  cut-off shows the fit share solid and the rest hatched. Click a bar and the list becomes
  that population.
- **Show the magic**, a view of its own under Mix in the side list: the card and the sieve,
  the hill (every song looked at, closest first, its fit as height, the cut-off dashed),
  what the score is made of in a sentence ("chosen mostly by how the songs sound (41%) and
  their genre tags (36%)"), every song looked at with what happened to it, the arc, what
  changed, the runs of this session compared, and "Why isn't it here?". The drawer under the
  list is gone; this is its one home. T opens it from a mix.
- **The reveal.** The moment a fresh list arrives, the recorded numbers replay over the
  list for three seconds, the deciding bar flares, the headline writes itself, and the card
  flies into Show the magic, which lights up. Never a progress bar; any click or Esc skips
  it, and the list under it is already live. Preferences, Appearance, "Showing the magic"
  says when it plays: every new mix, the first of a session, or never. Not for Radio
  batches or the step buttons, which update the card in place.
- **Fit in words, everywhere.** A song's fit on hover, in Why this pick and in "Why isn't
  it here?" now reads as its place among the songs you own ("the 2nd closest song you own
  to Sandstorm") and its share of an identical song's score ("93% of what an identical
  song would"); a song under the cut-off missed it "by a hair", "by a little" or "by a long
  way". The raw numbers stay one hover away.

### Added (2026-10-05, the mix process made visible)

- **A mix now shows how it was made, from the engine's own record.** Above the list a strip
  reads the stages in the order they ran: the seed (or the seeds of a Blend, the steer),
  how many songs were in the pool, how many the walk looked at, how many fit the line, and
  the count delivered; the stage that decided where the list ended is lit in the accent
  colour. A **Fit** column gives each song's fit, a meter from the fit line to a perfect
  twin and the exact number; songs taken past the line stay dimmed with a tilde.
- **Why this pick says it in the recipe's words.** Right-click a song, or click its Fit
  meter: its place in the ranking, its fit, and what made its score (Sound fingerprint,
  Genre tags, Year, Artist links, Earfeel, each with its weight applied). For a Blend it
  shows how close the song sits to each seed and to their shared centre; for a steered list
  how close it sits to the songs you voted on.
- **The funnel: the numbers of the run, and the songs behind each one.** Above a mix the
  stages read as numbers in the order the code ran them: in the library, to choose from,
  looked at, taken by the walk, fit the line, on the list; the one that decided where the
  list ended is lit. Click a number and the list becomes that population, best first, with
  a column saying what happened to each song (on the list, taken past the line, passed over
  for the same artist within 3, the same recording, a duplicate, set aside for variety, cut
  for the count, or next in rank beyond where the walk stopped). Every song ranked past
  where the walk stopped was never considered, and the view says so. Back to the list is
  one click.
- **The list as an arc.** A List / Arc switch above a mix: the arc draws how loud each song
  is along the sequence (the same loudness Radio's energy arc steers by), Earfeel Heat
  under it, and the closeness of each hand-off as the ground, with the weakest hand-off
  marked and the shape said in words. It reports; whether it sounds right is your ear.
- **Runs.** The drawer keeps this session's runs (a mix, a vote, a Blend, new dials), twenty
  deep, and compares any two: the inputs side by side (seeds, recipe, line, collection,
  votes, count), the songs kept, gone and new, and which kept songs moved. Where two runs
  score on different scales (the recipe against sound alone) only places are compared, and
  it says so.
- **Why isn't this song here?** Type a song in the drawer: the answer comes from the same
  ranking that built the list. The seed; here at #n; considered and passed over, with the
  reason; never considered, with its rank and where the walk stopped; below the line; not
  mixable; or outside the collection.
- **What carried the list.** How it was built now shows each ingredient's share of the say
  over the songs on the list, and a Blend shows how many songs lean to each seed.
- **Radio shows how each batch was picked.** While Radio is on, Now Playing carries the
  same strip and drawer for the last batch it added, with the coins that passed a song
  over named in Left out.
- **The Trace drawer**, under the list and closed until asked for (the Trace button, the T
  key, or a click on a stage). **How it was built** lists the stages with their counts,
  what the score is made of, and how each song leads into the next (the closeness between
  neighbours, with the weakest hand-off named). **Left out** lists every song the walk
  reached and did not keep, best first, with the reason: same artist within 3, the same
  recording, below the line, removed, blocked, a duplicate, set aside for variety, or
  passed over by Radio's coins. **What changed** says what the last step kept, dropped and
  added, with the songs named. Nothing in any of it is generated: a count the code did not
  keep is not shown, and the MusicIP engine, which Attune cannot see inside, shows none.

### Changed (2026-10-05, the window)

- **The chrome is flat in every theme**, with one accent for what matters: Create Mix, the
  seed, the song playing, the lit stage of the trace, keyboard focus. Genius is a quiet
  labelled button beside Create Mix instead of a second loud one. The display, the
  waveform and the player buttons keep their hardware feel.
- **The Attune theme is the house look again**, brought up to date: gunmetal, amber, the
  green display, the heavy bevels reduced to one edge light. It is the default for a fresh
  install; a theme you chose yourself is kept.


### Added (2026-10-02, every tag, and ratings that other players see)

- **Edit Tags now edits everything a modern player does.** Twenty-two fields (title, artist,
  album artist, album, track and disc numbers, year, original year, genre, composer,
  performer, conductor, grouping, BPM, compilation, label, ISRC, copyright, encoded by,
  website, comment and lyrics), the cover inside the file (shown, replaced from a JPEG or
  PNG, or removed), and the star rating, with the tag format (ID3v2.3, Vorbis comments) and
  the file's facts beside them. A field that holds several values, two genres say, shows
  them joined with "; " and keeps them several. A write keeps the file's own tag version
  (a v2.3 file stays v2.3, which Windows Media Player needs) and puts the file's modified
  time back, so the song is not analyzed again for a tag change. Press F2 on a song, or
  Edit Tags on the right-click menu.
- **Star ratings go into the song file, and come out of it.** A rating set in Attune is now
  written into the file as well, in the tag Windows Media Player, MusicBee, MediaMonkey and
  foobar2000 share (POPM on MP3; RATING and FMPS_RATING on FLAC), so every player shows
  the same stars; a frame another player already wrote is updated rather than doubled.
  Preferences, Library has "Read ratings from files", which reads the rating every file
  carries into the library (the file wins). On the reference library that found 3,536
  rated files, 2,636 of them rated by MusicBee, where the library knew 15.
- **Ratings reach Plex.** When Plex is set up, a rating set in Attune is sent to the Plex
  server too (its 0 to 10 scale), including the ratings read in from files. A switch in
  Preferences, Library turns this off.

### Fixed (2026-10-05, the desktop build)

- **A built Attune.exe could not start since 2026-10-02.** The tag editor's file layer was
  not on the build's file list, so the app opened its splash and stopped with "Couldn't
  start the engine". The published 0.2.0 is not affected. A test now holds every module
  under web/ on the list.

### Fixed (2026-10-02, every tag)

- **Saving a comment in Edit Tags failed on every MP3** with "'comment' is not a valid
  key". It saves now.

### Fixed (2026-10-02, a mix is never empty)

- **One Less Like This can no longer empty a mix.** A Blend of three songs, then Less Like
  This on a fourth, came back with no songs at all. A disliked song was pushed away with the
  same force a liked song pulls (0.75), which moved the mix's target to a sound no song in
  the library came close to; the textbook weights for this kind of feedback make the push
  a fifth of the pull (0.15), and that is what Attune uses now. On a 21,000-song library
  the same vote now keeps 71 of the Blend's 100 songs instead of 8, and the sound-alike
  line still finds 100 that fit.
- **A mix keeps at least half the count asked for, even when songs stop fitting.** With
  "Stop when songs stop fitting" on, the walk now carries on past the line until it has
  that share, best first, and marks those songs in the list (dimmed, with a tilde) so you
  can see where the line fell. The share is a box under the two lines in Mix options, "But
  never fewer than ... % of the count"; 0 brings back the old behaviour, which stopped dead
  at the line with a reason. Radio keeps playing the same way. An Adventure still leaves
  out a stop that has no song near the path.

## [0.2.0] - 2026-10-02

### Fixed (2026-10-02)

- **The window mixes a new library the new way.** The five mix dials and the two fit lines
  were written into the page with the old recipe's numbers, and the window sends them with
  every mix, so a library under the sound profile was mixed with era 0.1 instead of 1.5,
  timbre and tempo at 0.4 and 0.3 instead of off, and a sound-alike line of 0.990. On a copy
  of a 21,000-song library with trained-weight fingerprints, five Blends of two songs each
  came back with no songs at all, and a mix shared 9 to 19 of 25 songs with the sound
  profile's own. The window now starts its dials and both lines from the engine's numbers
  for the library loaded, the header says "Attune sound profile", and the presets offer
  "Sound profile (default)" in place of the two V2 ones. After "Load now" brings a library
  across, the dials and lines move with it. A library on the old recipe sees no change.
- **The Timbre dial is switched off under the sound profile,** where the engine leaves the
  timbre descriptor out and the dial changed nothing. A fit line you typed is kept with the
  recipe it was typed under: when the library comes up under the other one, including after
  a crossing finished with the window closed, the line starts from the engine's again.
- **The download no longer carries numba's compile cache.** `--collect-all librosa` copied
  95 cache files from the build machine into the analyzer, every release up to 0.1.2
  included, and they named the build machine's folders, user name and all. The build now
  removes them and the release script refuses a folder that still holds one. Nothing about
  how the app runs changes: numba compiles on first use.

### Changed (2026-10-02, the model file carries the trained weights)

- **Attune now fingerprints songs with the model its makers trained.** Every version up to
  0.1.2 analyzed with the Hugging Face release of the fingerprint model, and that release
  turned out to hold a network that was never trained. The model file is now exported from the
  makers' own checkpoint (`music_audioset_epoch_15_esc_90.14`, CC0-1.0): the same model, the
  same 512 numbers per song, the same file name, different numbers inside. On a reference
  library of 21,101 songs, 520 picked at random were fingerprinted by the app from the audio
  files and compared with fingerprints made by the reference program: 518 came out identical,
  with the same 50 nearest songs. The other 2 are damaged files the reference program read only
  a fragment of, and the app reads whole.
- **A new library is mixed the new way from its first scan.** The first fingerprint written
  into a library records which model made it, so a library scanned by this version comes up
  under the sound profile described below.
- **A library made by an earlier version keeps working, and stays as it was.** Its fingerprints
  and the new ones are unrelated numbers, so new songs are not fingerprinted into it: a scan
  says so and stops at that stage, and mixes go on as before with the songs already there.
  If the scan found new songs it says where to go, in a sentence, instead of reporting a failure.
- **Preferences, Library has a new row for such a library: Sound fingerprints.** It appears
  only when there is something to do. It says what the library is, how many songs it holds and
  roughly how long fingerprinting them again takes on this PC, and has one button,
  "Fingerprint every song again". Pressing it asks once, makes a copy of the library beside
  it, clears the earlier fingerprints and does every song again with the current model, with
  the same progress bar and log as a scan. It can be stopped; the row then says how many songs
  are still waiting and the button reads "Continue". When it finishes, "Load now" brings the
  library up under the sound profile. Measured on 200 songs: 1.6 seconds a song on the
  processor of one desktop PC, so about 9 hours for 21,000 songs. From a command line the same
  steps are `tools/refingerprint.py --db <library> --yes`.
- **The model file says what it is.** The file carries the name of its weights inside it, and
  the fingerprint stage reads that before writing anything. A copy of the earlier file left in
  place stops the stage with the reason, instead of writing its fingerprints under the new
  name. `tools/fetch_model.py` knows the new file and replaces the earlier one.
- **Some MP3 files that nothing could open now open.** An MP3 with a tag in front of a RIFF
  wrapper made ffmpeg guess the wrong container and give up. When the guess returns nothing,
  ffmpeg is now told the file is MP3. The reference library held 18 such files: 17 can now be
  fingerprinted, 15 of them read to their full length.
- **Text search uses the trained text half** for a library with trained-weight fingerprints
  (`src/textsearch.py`, a from-source tool). Asked for "classical orchestral music" on the
  reference library it returned Dvorak, Bizet, Wagner and Mozart; before, every prompt
  returned the same songs.
- **The older learned engine does not start on a library with trained-weight fingerprints.**
  Its head was trained on the earlier kind. `--engine learned` on such a library stops with a
  sentence saying so.
- **The small trained head is taught by ListenBrainz data alone.** The head reshapes a
  fingerprint so that songs by artists listeners play together sit closer. Its first version
  learned that from Last.fm and ListenBrainz together and was never published: Last.fm's terms
  allow non-commercial use only and no relicensing, which does not sit under this project's
  licence. ListenBrainz data carries no conditions (CC0). Scored on the same bench as before,
  the ListenBrainz-only head came out level: 48.8 against 48.6 on the reference library's own
  tags, 55.2 against 55.5 with catalog tags.
- **The fit line of the sound profile moved from 0.55 to 0.54**, placed by the same rule on the
  reference library itself with the head above. It is still a starting point, not a tuned value.

### Added (2026-10-01, sound lab)

- **A library with trained-weight fingerprints is mixed a new way.** A library can now say
  which weights of the fingerprint model made its fingerprints (one line in its own records).
  One that says "the trained weights" gets the sound profile; one that does not say is mixed
  exactly as before, to the last song. Under the sound profile a mix is sorted by five things
  put on one common scale: the fingerprint, passed through a small trained head; shared genre
  tags; how near the two songs' years are; Earfeel; and, where the library holds the table,
  how often listeners play the two artists together. Tempo and the older sound descriptors
  take no part: once the fingerprint came from trained weights they added nothing that could
  be measured.
- **How it was chosen.** Not by listening, on the owner's ruling for this work: 158 versions
  were scored on two things that know nothing of the sound, which artists real listeners play
  together and the catalog's styles, with the artists used for scoring held out of everything
  trained. On a reference library of 21,098 songs, of the 50 songs each version picked by
  other artists, the share by an artist listeners play with the seed's artist was 33.1 in 100
  for the app as it is, 55.5 for this profile with catalog tags, and 48.5 with the library's own
  tags; 16.3 is what random picks score.
- **No released download makes such a library.** The model file in every release up to 0.1.2
  is the one that was never trained, so a library made by a released version keeps the old
  recipe. The file was replaced on 2026-10-02 (the section above).
- **The head** is `models/sound_head.npz`, 3 MB: two layers that reshape the 512 numbers of a
  fingerprint into 256 so that songs by artists listeners play together sit closer. It runs
  with the libraries the app already carries and nothing is downloaded.
- **Earfeel comes with the app.** `models/earfeel.json` is now in the download. It is read
  only for a library with trained-weight fingerprints, where its five scores mean what they
  say, so no Earfeel column appears on a library analyzed with today's model file.
- **The fit switch draws its line for the library in front of it.** "Count as a maximum" ends
  a list where songs stop fitting; where that line sits depends on the scale, so the sound
  profile and trained-weight fingerprints each have their own starting line (0.55, and 0.79
  for the blend and adventure walks). A library on the old recipe keeps 0.70 and 0.99.
- **New songs are never fingerprinted into a library of the other kind.** Fingerprints from
  the trained weights and from the release that was never trained are unrelated numbers. A
  scan now stops before its fingerprint stage, and says why, when the library was made with
  one kind and the app carries the other, instead of quietly mixing the two.
- **For the listening tools:** a named version `sound-lab`, and the tools now build every
  version from the old recipe whatever the library says.

### Added (2026-10-01, engine fuel)

- **The genre ingredient can work in two tiers. Off by default.** With the switch on,
  two songs with the same genre still get full credit, two songs in the same broad
  family but with different genres (Punk and Grunge are both Rock) get a set share of
  it, and a song from another family gets none. A shared style still grades in between.
  The families come from a small table of genre values, loaded with
  `tools/import_catalog.py --families`; a library without that table is unchanged
  whatever the switch says. Set in `engine_v2.json` as `scoring.family_credit`, 0 to 1.
  Nothing about a mix changes until a listening test rules on it.
- **A scan can read what a tagger wrote into the files. Off by default.** With the
  setting `read_catalog_tags` on, a scan also reads each file's MusicBrainz recording
  and artist ids, its original release date and its STYLE tag, under the standard names
  MusicBrainz Picard uses, so the facts above arrive with the music and survive a
  rescan with no import step. MP3 (both ID3 versions), FLAC, Ogg, MP4 and WAV. Reading
  them from the files and importing them from a file give the same result.

### Changed (2026-10-01, engine fuel)

- **The code says Earfeel.** The engine setting, the data file (`models/earfeel.json`),
  the page's column ids and the listening-test names said `feel`; they now say
  `earfeel`, and the five units are Pulse, Glow, Heat, Voice and Grain throughout.
  Voice runs from wordless to sung. Nothing you see changes: the download still
  carries no Earfeel file, so no such column is offered yet.

### Added (2026-10-01, catalog enrichment)

- **What a tagger knows about each song can inform a mix.** `tools/import_catalog.py`
  loads two files into the library database (backing it up first): each song's
  MusicBrainz recording and artist ids, original release year and style, and which
  artists listeners play together (Last.fm and ListenBrainz). With them loaded, a mix
  uses the year the song first came out rather than the year of the compilation it
  sits on, gives partial genre credit for a shared style, and never plays the same
  recording twice even when it is in the library as two files. An optional `artist`
  weight (off unless set in `engine_v2.json`) adds how often listeners play the two
  artists together. A library without these tables mixes exactly as before.

### Changed (2026-10-01, catalog enrichment)

- **"Covers" is not a genre.** A song tagged "Punk; Covers" now gets full genre credit
  against other punk songs, instead of half, and is no longer pulled toward covers of
  every other genre. This applies to a library that has loaded the tagger's files; a
  library without them keeps today's genre scoring until the listening test rules.

### Added (2026-10-01)

- **Undo and Redo.** Every change you make while building and refining a mix can be
  taken back and put back: a new mix, Blend or Adventure, More or Less Like This (song
  or artist), Remove from Mix, Block This Artist, dropping a filter chip, Clear all, a
  sort or a drag of the mix, Play Next, Add to Queue, removing, clearing, shuffling or
  re-ordering the queue, a rating, Love, a tag edit, and Select Artist / Album / Genre.
  Press **Ctrl+Z** and **Ctrl+Y** (or Ctrl+Shift+Z), the **Undo** and **Redo** buttons
  in the top bar, or the two lines at the top of the right-click menu; each names the
  step it would take back. Undo puts back the exact list you had, it does not ask for a
  new mix. The history lasts while the window is open and is not kept across restarts.
  Not undoable: playing a song, sending songs to a folder, Locate file, and Remove from
  library, which still asks first.
- **Earfeel columns in the song list, ready for when they exist.** Earfeel is a set of
  sensations measured from the sound itself, never from genre: Pulse (still to driving),
  Glow (somber to bright), Heat (cool to fiery), Voice (wordless to sung) and Grain
  (circuit to wood). When the engine has an Earfeel file, each can be turned on from the
  right-click menu on the column headers, shown as 0 to 100 for where the song sits in
  your library, sorted highest first. They are off by default. The download carries no
  Earfeel file yet, so for now no such column is offered.
- **Right-click the song that is playing.** The display in the bottom bar, the Track
  Info panel and the mini player now open the same right-click menu as a song in a list.
- **Three scoring switches in the engine, all off.** Nothing about a mix changes: with
  the switches off the score is computed exactly as before, and the regression check
  confirms the same 16 playlists byte for byte. The switches exist so different ways of
  scoring can be compared in a blind listening test before any of them is turned on.
  *Fusion* puts every ingredient of the score (sound fingerprint, sound descriptors,
  genre tags, tempo, year) on one scale before its weight applies, so a weight means a
  share of say. *Fingerprint space* compares fingerprints with the library's average
  removed. *Feel* adds closeness in a set of per-song scores read from a small file,
  when one is present; none ships yet. `eval/influence.py` reports how much say each
  ingredient has under each version, and `eval/abtest.py` can now export any version
  as a blinded playlist and record rankings given outside its own prompt.

### Changed (2026-10-01)

- **Seed songs stay in their mix.** The songs a mix was built from are never removed
  by refining it. Remove from Mix and Less Like This refuse them and say so, and every
  re-mix keeps them at the head of the list; an Adventure's destination stays at the
  end. Before this only the first seed was held, so steering a Blend dropped its other
  seeds and steering an Adventure dropped its destination. All of a Blend's seeds are
  now marked as seeds in the list.

- **Steering a Blend or an Adventure keeps it one.** More or Less Like This, Remove,
  Block This Artist and the filter chips used to rebuild any list as a plain mix around
  its first song, so a Blend lost the sound of its other picks and an Adventure lost its
  walk. Now a steered Blend is ranked from the middle of all its picks, and a steered
  Adventure is walked again from start to destination: removed and blocked songs stay
  off the path, a song you like stays on it at the point it sounds closest to, and every
  vote bends the path toward or away from those songs. Reset rebuilds a Blend or an
  Adventure as itself. Create Mix is unchanged.

### Added (2026-09-30)

- **Collections: draw a mix from a smaller set of your own songs.** Mix options now
  has a **Draw from** choice: the full library, or a named collection you saved. Save
  one from anything on screen (a search, a filter, a smart view, a playlist, a mix, or
  the songs you have selected), up to 500 songs, with **Save what's on screen as a
  collection**. Collections are listed in the side panel, where clicking a name shows
  its songs and the star beside it makes it the source for the next mix. The pill in
  the top bar always says which one the next mix draws from. A mix, Blend, Adventure,
  Radio batch, steering re-rank or export made from a collection never contains a song
  from outside it, and a song from outside it cannot be the seed. Collections are files
  in Attune's own settings folder; the library itself is not touched.

- **A mix stops when songs stop fitting.** The count you ask for is now a maximum, not
  a quota: ask for 50 and you get the songs that fit, 12 if 12 fit, and none at all,
  with the reason, if none do. The mix header says why it stopped in one sentence and
  names the weakest song kept and the strongest one left out. The switch **Stop when
  songs stop fitting** in Mix options is on by default; turn it off to get the old
  behaviour, where the list is padded to the count with the nearest songs however
  poor. **The line itself is provisional.** It starts at 0.70 (a song fits when its
  score is at least seven tenths of a perfect twin's) for Create Mix and Radio, and
  at 0.990 (plain sound closeness) for Blend, steering and Adventure. Both are
  starting values placed inside the range the scores occupy so the switch does
  something on day one; neither is tuned to anything, neither is justified by any
  number, and both are yours to move in Mix options. Where the line belongs is decided
  by ear. The mix header names the weakest song kept and the strongest left out, and
  when Radio's variety passed over songs that fit, it says how many.
  Adventure treats it per stop: a stop with no song near enough to the path is left
  out and the path is shorter, the two ends always kept.

## [0.1.2] - 2026-09-28

### Changed (2026-09-28)

- **Export is where the list ends, and it says where it goes.** Every list that is a
  playlist (a mix, Now Playing, an opened playlist, an auto-playlist) now has a SEND TO
  bar along its foot, the way a Winamp playlist window keeps its buttons at the bottom:
  a readout of how many songs and how long, then two named destinations, **Plex
  playlist** and **USB / car folder**, each one click. Plex writes the playlist straight
  away and the bar reports "On Plex now" with the count. USB opens the folder picker at
  the last folder you used and copies on OK, with a progress bar in the same strip. If
  Plex is not connected yet the button stays, dashed, and clicking it opens Preferences,
  Plex. **More...** holds what the old Export panel held: download a playlist file, save
  it to the playlist folder, choose the path style, and mirror a folder to Plex. The
  Copy to USB and Export buttons left the row above the list. Reasoning and before and
  after pictures: `docs/GUI-ASSESS-2026-09-28.md`.

### Fixed (2026-09-28)

- **Nothing grows when the pointer rests on it.** Rating stars, the heart and album
  cards used to scale up or lift on hover, which made the row jitter under the pointer.
  They now only change colour.

- **No black window while scanning.** When Attune falls back to FFmpeg's ffprobe to read
  the tags of a file it could not open itself, that program now runs hidden like every
  other one Attune starts. A test reads the source and fails if any new call forgets.

## [0.1.1] - 2026-09-23

### Security (2026-09-23)

- **Only the machine Attune runs on can change anything.** Every request that changes
  something (saving, rating, tagging, scanning, exporting, pushing to Plex) is refused
  unless it comes from the same PC. Before this, seventeen of those commands had each
  forgotten their own copy of the check. It is one check now, in one place, and a test
  walks every command the app has and fails if any of them can be reached from another
  machine. Nothing changes on default settings, which only ever listen to this PC; it
  matters if you start the app with `--host 0.0.0.0`, where other machines can now browse
  and play but not change anything.

### Added (2026-09-22)

- **Resizable song list columns.** Drag the right edge of any column header to make that
  column wider or narrower; Attune remembers the width. Double-click the edge to put the
  column back. Titles get a larger share of the row by default, so fewer are cut short.

### Changed (2026-09-22): a calmer window, and the song list is the playlist

- **What you see is what saves.** Every list that is a playlist (a mix, Now Playing, an
  opened playlist, an auto-playlist) numbers its songs 1, 2, 3 in play order, and the mix,
  the queue and an opened playlist can be re-ordered by dragging. A bar above the list
  holds the next steps: **Play**, **Save as new** (asks for a name, never overwrites one
  already taken), **Save** (writes an opened playlist back in place), **Copy to USB**, and
  **Export**. The album's own track number column is off by default; the header menu
  still offers it.
- **Less on screen at once.** Shuffle and Export left the top bar. The genre, artist and
  album boxes fold away behind one button in the Library. Smart Views fold shut.
  Diagnostics moved to Preferences, Advanced. The side panel shows the playing song's
  details only, narrower. The status line says songs, albums, artists and running time,
  once each.
- **The player looks pressable.** Previous, Play, Stop and Next are raised buttons;
  shuffle, repeat, Auto-DJ and Radio are lit switches beside them. The rating stars are
  bigger and light up under the pointer.
- **Display colour.** Preferences, Appearance offers green phosphor, amber, hi-fi blue and
  modern white for the readout and spectrum.
- **The first run ends in music.** "Start mixing" after the first scan now picks a song,
  builds a mix and plays it.
- **Playlists can be found.** A find box above the Playlists list, and every subfolder of
  the playlist folder is a folded group under the playlists at its top, closed until clicked.
- **Help on hover, everywhere.** Every button, dial, setting, column, song row and readout
  says what it does when the pointer rests on it, in a popup that follows the theme.
- **Stop is back** beside Play, and the four play modes (Shuffle, Repeat, Auto-DJ, Radio)
  are larger, with their names written under their icons.
- Dropdown lists, the EQ presets among them, are dark in dark themes instead of white.
- "MMR variety" and "Flow ordering" read "Avoid near-identical picks" and "Arrange for
  flow". Same switches.

### Fixed (2026-09-22)

- **Download .m3u8 and Create Plex playlist use the list as you see it.** They used to
  rebuild the mix from its first song, so a mix you had re-ordered or trimmed came out as
  the original. A playlist that is not a mix is now named for itself in Plex.
- **The Auto-Playlists and Playlists headings show again** with a long playlist folder.
  They were squeezed to slivers by the list below them.

- **Album view works.** Every album tile was drawn as a two-pixel line, so the view showed a
  field of faint stripes. The tiles now show their cover and album name at full size.
- **The Library view no longer shows the queue's buttons or an empty "Filtered out" bar.**
  Both were meant to appear only in Now Playing and after More or Less Like This, and showed
  everywhere.
- **The duplicates dropdown in Mix options can be read.** It was a white box with pale text.
- **The Radio variety hint no longer points at a dial you cannot see.** It referred to the
  Similarity dial, which only the MusicIP engine shows. What Radio does is unchanged.

### Changed (2026-09-22)

- **The learned head has a licence now.** `NOTICE.md` section 8 says `metric_head.onnx` and
  `learned_norm.json` are offered under the same MIT licence as the code, as the author's own
  work, with the disclosure in section 4 standing beside it. Before this the code was MIT and
  the head was described but not licensed.
- **The FFmpeg source sentence says what is true.** Section 3 used to promise to send the
  corresponding source for the exact build; nothing here holds it. It now points at FFmpeg's
  own release and at the library list inside gyan.dev's download, and offers to help find
  them. Fetching FFmpeg on first run instead of bundling it is on the roadmap for 0.2.
- **The notices now say that MusicIP's own licence agreement was read, and what it
  actually restricts.** Its one clause on the subject covers reverse-engineering,
  decompiling, modifying or disassembling the object code of the program, and no object
  code was touched here: MusicIP was run, watched through its own local interface, and two
  data files it had written were looked at as raw bytes. That is in NOTICE.md section 4, so
  a reader can check the scope against the agreement instead of taking the section on
  trust. Section 2's summary line used to stop at "nothing here reads any MusicIP file
  format", which was true but left the byte-level examination for somebody to find forty
  lines later; it now names it in the same breath and points at section 4.
- **The preset button says "V2 (default)" instead of "V2 (shipped)".** Same preset, same
  five slider values, only the word changed, because "shipped" is a word from software
  work and not a word about music. The sliders already open on that combination.
- **The pages a listener reads say what the app says.** The README, the walkthrough and
  the privacy page dropped "seed" and "shipped" for the words the buttons use, and
  "engine" is explained once where it first matters. The settings and command-line
  switches keep their names, so nothing on screen changed.

### Fixed (2026-09-22)

- **The default engine's own docstring still said V2 "won a blind" listening test, with
  the ratings sheet cited by a filename that is not in this repository.** Found by the legal
  re-audit. It now says what the public pages say: five songs, partly blind, came out ahead,
  and the sheet lives in the private research folder. The embedder's docstring had the same
  "blind-tested" phrase and three research citations named only "the MusicIP workspace";
  all reworded the same way.
- **The notices said the model weights under `src/models/` were in the repository and not
  Attune's to license.** The CLAP weights are a release asset the repository does not carry,
  and the learned head is the author's own. Section 1 now says which is which. The CLAP
  model's Apache-2.0 licence was re-read from its model card on 2026-09-22.
- **The licence folder carried an Apache-2.0 text for Intel oneTBB, a component that is not
  in the box.** The notices generator was re-run against the built app to confirm it: no
  oneTBB, and its output matched the committed notices byte for byte. The orphan text is gone
  from the repository. The two 0.1.0 downloads still carry it; that is harmless and they are
  not being rebuilt for it.
- **The heritage page read as if the style and variety knobs were invented independently.**
  It now has a section saying what was measured off the running program, what was not, and
  where the full account is.
- **A comment in the default engine described the MusicIP work with a word the project's
  own public pages forbid.** It said the variety mechanism came from "reverse-engineering";
  it came from measuring the running program through its own local HTTP interface, which is
  what every other page says. Five source comments also cited a research document by bare
  filename without saying it lives in a private folder outside this repository, which left a
  reader of the code with a dead reference.

## [0.1.0] - 2026-09-22 (initial public cut)

Published at https://github.com/Maestro8484/attune/releases/tag/v0.1.0 from tag `v0.1.0`.
Three fixes landed on this branch after that tag and are NOT in the 0.1.0 download:
the truncated-song rescue, the library-reload lock, and `scan.py analyze --force`.
They belong to the next release.

### Added (release campaign, 2026-09-20 to 2026-09-21)

- **The song list says whether a track is analyzed, pending or unanalyzable, and why.**
  It used to say "Analyzed" or "Not analyzed", and that second word was covering two
  completely different situations: a song Attune has not reached yet, and a song Attune
  tried and cannot use. They looked identical, so the list could not separate what needs
  patience from what needs attention. Pending is amber, Unanalyzable is red, and hovering
  the Status of a row gives the reason in plain English -- "only 0.3 seconds of audio could
  be decoded from a 2.0 MB file", not an error code. The **Not Mixable** view is where this
  shows: its Status column used to hold a whole sentence inside a narrow column, and now
  holds the word with the sentence on hover, and its summary line splits the count into how
  many are still waiting and how many cannot be used. Sorting by Status goes analyzed, then
  pending, then unanalyzable.

### Fixed (2026-09-21)

- **A machine without Microsoft's WebView2 runtime is told so, instead of getting a dead
  window.** Proved in Windows Sandbox on 2026-09-21: without that runtime the window
  opened, said "Starting..." and never said anything else, while everything behind it
  worked. Attune now checks for the runtime before it opens a window and, if it is
  missing, shows one plain message naming it and Microsoft's download page, then exits.
- **The portable zip now carries Attune's own licence paperwork.** The installer already
  laid `licenses/`, `THIRD_PARTY_NOTICES.md`, `NOTICE.md` and `LICENSE.txt` beside
  `Attune.exe`; the zip carried none of them, only the licence files belonging to the
  bundled Python packages. Both downloads now hold the same four, and the release script
  refuses to finish a zip without them.
- **The third-party notices tool refuses to run under the wrong Python.** It reads the
  Python version out of each frozen program and stops, without writing anything, when the
  interpreter running it is a different one. Run under a newer Python it used to report
  four genuine standard-library modules as unattributed third-party code.
- **Folders you tell Attune to skip are now skipped by every scan.** The excluded-folders
  list in Preferences was obeyed by the Rescan button and ignored by the scan that runs when
  Attune starts and by the folder watcher, which are the two that actually run once it is
  set up. Junk you had excluded came back into the library on its own.
- **An empty library no longer sends you to the wrong button.** The one instruction a new
  person got was to open Preferences "the gear at the top right". The gear is Options, which
  opens the mix sliders. The Preferences button now carries the word Preferences instead of
  being an unlabelled symbol, and both messages name it.
- **"Learned metric" has been removed from the engine list in Preferences.** Choosing it did
  not choose it: every mix still came out the same, and it also switched off Radio, Blend,
  Adventure, thumbs-up steering and Explain. It is still there behind a command-line flag for
  anyone developing it, and it stays out of the window until it has passed a listening test.
- **Building from source works from the recipe in the README**, which installed a version
  that could not load the model it then told you to download.
- **A build that is missing the listening model now refuses before it deletes anything.**
  It used to wipe the finished application first and explain afterwards.

- **A Plex section in Preferences.** Type the server address, paste the key, press Test
  connection, pick the music library from a list Attune fills in by asking the server, and
  press Save. No section number and no machine id is ever typed. Before this the Plex
  connection was readable only from a hidden `.env` file in the developer's own workspace,
  which an installed copy can never find, so every Plex feature including the folder mirror
  was unreachable by anyone else. Preferences went from four tabs and twelve fields to eight
  sections and thirty-one rows: folders to skip, the playlist name pattern with a live
  preview, how paths are written, the USB copy layout, the default recipe and the theme.
- `THIRD_PARTY_NOTICES.md` and a `licenses/` folder naming every third-party component
  inside the built Windows application, with each one's licence text. Generated from the
  built app rather than hand-kept, by the new `tools/gen_third_party_notices.py`, which
  reads the frozen archives in both programs and the build environment's metadata.
  48 Python packages and 15 native libraries and programs; no import name and no binary
  file in the bundle is left unaccounted for.
- `VERSION` at the repository root is now the single source of the version number.
  `pyproject.toml`, the Inno Setup script and both release scripts read it; nothing
  hardcodes a version any more.
- `tools/make_release.py`: one command turns a built app folder into
  `AttuneSetup-<version>.exe`, `Attune-<version>-win64.zip` and `SHA256SUMS.txt` in a
  staging folder outside the repository. No network, no git, no publishing.
- `desktop/build_installer.py --zip` produces the portable archive, with 7-Zip when it is
  installed and Python's `zipfile` when it is not. The archive layout is verified after
  packing, so it always unpacks to a single `Attune` folder.
- `desktop/requirements-build.txt`: the pinned package list of the environment that freezes
  the app (Python 3.12.10, 50 packages), so the build machine can be rebuilt.
- A GitHub Actions workflow on `windows-latest`: the test suite and the personal-data scan
  on every push and pull request. The CLAP model is a release asset fetched by
  `tools/fetch_model.py`, and the workflow deliberately does not fetch it, nor build the
  installer.
- The installer refuses an install folder long enough to break Windows' 259-character path
  limit, before copying anything, instead of failing partway through.
- `docs/WALKTHROUGH.md`: the guide a stranger keeps open beside the app. Three journeys
  click by click, first run to first mix, a mix onto a USB stick, and a mix into Plex
  including the folder mirror. Every control is named by the words printed on it.
- `docs/FIRST_RUN.md`: both passes of the first scan, where settings, the database and the
  logs live, what uninstall leaves behind on purpose, how upgrading works, and what to do
  when the first run goes wrong.
- `docs/PRIVACY.md`: what leaves the machine, which is nothing unless you configure Plex,
  with the file and line behind every claim.
- `docs/RELEASING.md`: how a release is cut, ending at the step only the maintainer can
  perform. It was referenced twice from `tools/make_release.py` and did not exist.
- `SECURITY.md`: how to report privately, what is in scope, and what is deliberately out of
  scope with the reason.
- `.github/ISSUE_TEMPLATE/`: bug report, feature request, a template for a mix that sounded
  wrong, and a config file pointing security reports at private disclosure.
- `tools/check_links.py`: every relative link and image in the repository's Markdown, plus
  same-file and cross-file anchors, checked by a script. Stdlib only. Exits non-zero so it
  can gate a release.
- `docs/img/README.md`: the screenshot capture checklist, including the rule that no capture
  may show a real library.
- **The database now records how much audio each analysis actually read**
  (`features.analyzed_seconds`). This is the missing fact that let a song judged on a
  fragment of itself look identical to one judged on all of itself. Rows written before this
  existed read as empty, which honestly says nobody recorded it; a rescan fills them in. Not
  a schema break: an existing library gains the column in place and keeps every vector.

### Changed (release campaign)

- **The install is smaller: ffprobe.exe (141 MB) is gone.** Track tags now come from
  mutagen, which was already inside both halves of the app. On 238 real library files
  mutagen matched ffprobe on 225 and was right on all 13 that differed, including two albums
  ffprobe dated to the year 197.
- Tag reading during import is no longer one ffprobe process per file: 245 files in one
  second.
- Windows Media (.wma) and .wav files now import with their metadata. A wav carries its tags
  in a RIFF INFO chunk that the old reader never looked at, and .ogg and .opus tags were
  being missed entirely.
- **ffmpeg.exe still ships**, after measuring. 7.33% of a random 300-file mp3 sample cannot
  be decoded without it, so dropping it would have moved roughly one mp3 in fourteen into
  Not Mixable. Building the app without it is now refused rather than allowed quietly,
  because the resulting install looks perfectly healthy until you scan a library.
- **mutagen is a core dependency**, not an optional extra. Importing a library has not
  worked without it since tag reading moved off ffprobe. It is GPL-2.0-or-later, which is
  what makes the built application GPL-3.0-or-later; see `NOTICE.md` section 3.
- `NOTICE.md` rewritten. It now states that the source stays MIT while the installed
  application is offered under GPL-3.0-or-later, because the build bundles mutagen
  (GPL-2.0-or-later) and a GPLv3 ffmpeg, and says what that does and does not mean. Adds a
  section on the two model files, including the origin of the optional learned engine.
  Corrects the old claim that all dependencies were permissive and that users install ffmpeg
  themselves.
- **The 263 MiB CLAP model is no longer in the repository.** `git clone` now takes seconds
  and needs no git-lfs; `python tools/fetch_model.py` downloads the model from a pinned
  release asset and verifies its SHA256 before putting it in place. The installer is
  unaffected: it carries the model inside. Running the analyzer without the model now prints
  one sentence naming the fix instead of an ONNX stack trace.
- **Personal data removed from the published tree.** Four evaluation result files holding
  about 2,100 real track filenames are gone, the two small result files behind
  `eval/SIGNAL_REPORT.md` keep their numbers with paths and playlist names replaced by
  placeholders, and the report's prose no longer names a private drive, machine or share.
  `eval/abtest.py` no longer falls back to writing into a personal playlist folder.
- `tools/leak_check.py` rewritten. It matches private strings case-insensitively and in the
  spellings JSON and URLs produce, reads UTF-16 files, skips binary files by extension rather
  than guessing, covers files that are not committed yet, and withholds the matching value
  from its own report unless asked for it. New `--history` reads every reachable blob, path,
  commit message and tag message; new `--authors` reports commit email domains. A git failure
  now reports an incomplete scan instead of a clean one, and `--require-patterns` refuses to
  run at all when no private strings were loaded.
- Attune creates a library only at its own default path in the user's data folder. Any other
  library path must already exist; a missing one is refused with a plain message instead of
  being silently replaced by an empty library.
- Messages a first-time user sees no longer name files, flags or environment variables. The
  first-run wizard, the empty library list, the Create Mix button, the Not Mixable reasons
  and the scan failures all name something to press.
- The installer's default source path now resolves inside any clone of the repository. It
  previously walked up three directories into a sibling folder that had to be named
  `attune`, which worked only on one machine.
- Upgrading now removes the old `_internal` and `analyzer` folders before writing the new
  ones, so a stale module from an older version can no longer be left behind and silently
  imported. A cancelled upgrade therefore has to be run again; the trade is deliberate and is
  written into the installer script and the release notes.
- `pyproject.toml` lists all twenty modules under `src/` instead of nine, so
  `pip install -e .` installs the whole product. New `app` and `dev` extras. The version is
  read from `VERSION`. It states that this release is not published to PyPI.
- `desktop/package.py` is named for what it is, a private test bundle that folds a personal
  library database into the app folder, and refuses to run without
  `--i-know-this-contains-my-library`.
- `README.md` rebuilt around the application. It described a Python library needing ffmpeg on
  PATH and listed a local web UI as a roadmap item; the product is a Windows app that needs
  neither, and all of that roadmap except Jellyfin shipped.
- `INSTALL.md` rebuilt as three paths: the installer, from source, and development. It now
  names the model fetch step, the right extra to install, and the one thing a fresh clone
  does not have.
- `CONTRIBUTING.md`: the "good first issues" were four-sixths already built. Replaced with
  work that is genuinely open, plus how to run the tests without the model and how to test a
  ranking change against synthesised audio instead of real music.
- `docs/ARCHITECTURE.md`: the two-program layout, the four database tables and both
  descriptors, rather than a single-program diagram that stopped being true.
- `docs/ENGINES.md`: three engines rather than two, with the librosa engine named as the
  from-source baseline instead of one of the three.
- `docs/MUSICIP_HERITAGE.md`: the comparison table called the local API, the web UI, `.m3u`
  export and Plex roadmap items. All four shipped.
- `desktop/README.md`, `bridge/README.md`, `examples/README.md` brought up to date.
- Licence texts under `licenses/` are exempt from line-ending normalisation, so git never
  rewrites a byte of a legal document.

### Fixed (release campaign)

- **Songs that were never too short.** A damaged MP3 can make the audio reader hand back two
  seconds of a five-minute song and report success, so Attune analyzed the fragment, decided
  the file was too short, and left the song out of every playlist with a reason that was
  simply untrue. Attune now asks ffmpeg directly whenever a decode comes back with too little
  to work with, and keeps whichever reader got more of the song. On the library this was
  found in, 14 of 18 silently lost tracks come back.
- **The part of that fix that reaches the mix.** The neural embedder decoded the same files
  through the same call and had the same hole, so a rescued song could still be listened to
  as three seconds of audio padded with silence. It now uses the same second decoder, and a
  recovered song reaches the mix pool described by the whole of itself.
- **Failure reasons that say what happened.** A file that cannot be read now says so and says
  how much was readable, instead of claiming to be short. When there is no ffmpeg on the
  machine, that reason is marked as one worth trying again, so installing ffmpeg retries it
  by itself.
- Rows recorded as "too short" by an older version get one more attempt on the next scan,
  once, when a decoder is available.
- An ffmpeg that is present but cannot actually run is no longer reported as installed. It
  passed a name check before, which made every message about it wrong and left those tracks
  stranded for good.
- A stale embedding built from a fragment is discarded when the track's audio has to be
  decoded a second time, so the new embedding describes the song rather than its first two
  seconds.
- A track whose tags contained a character outside the Windows console codepage imported with
  no artist, album, genre, year or length at all, just a file name. 3.8% of a 238-file sample.
- A track that could not be analyzed was never tried again, however the reason was fixed.
  Tracks that failed only because no audio decoder was available now retry by themselves as
  soon as one is present.
- "Not Mixable" now says what is actually wrong in plain words instead of showing a Python
  exception name. The worst case used to read "load: NoBackendError:" with nothing after it.
- Rebuilding only the GUI (`build.py --gui-only`) deleted the analyzer and never rebuilt it,
  leaving an install that could not analyze anything. It is now preserved across the rebuild,
  and the build refuses rather than risk it.
- **A machine on the network could redirect where the Plex key was sent.** Saving settings
  had no loopback guard and accepted every stored key, and the app can be started on
  `0.0.0.0`. Two requests and no action by the owner: rewrite the Plex address to your own
  host, ask for a Plex export, and the key arrives in your server's logs. Saving settings and
  exporting to Plex are now refused from anywhere but this machine, matching what the folder
  mirror and the copy export already did. Reading settings stays open, because it never
  returns the key.
- **A settings file merely locked at launch was replaced by defaults.** A backup agent or an
  antivirus scanner holding the file for two seconds was enough to lose the library path,
  export roots and Plex key with nothing said. Attune now tells missing, unreadable and
  corrupt apart, refuses to write over a file it could not read, and keeps a corrupt file by
  renaming it rather than overwriting it.
- The playlist name pattern governed the Download button alone, while the window claimed it
  governed every playlist. Save-to-folder now uses it too. The contents stay exactly the rows
  on screen, and the USB copy keeps its own folder name.
- "How paths are written" was a field nothing ever read. Both export routes now fall back to
  the stored choice when none is passed.
- An ordinary Save could clear the default recipe, because its list arrives after the window
  opens. It is now sent only once the list has arrived, and a saved recipe that no longer
  exists is carried rather than silently vanishing.
- The address, the library key, the two path choices and the name pattern are now checked and
  normalised on the server, not only hinted at in the browser. A name and password embedded
  in a server address is refused outright rather than stored.
- First run on a machine with no library no longer dead-ends. Attune used to open a message
  window saying to set a library in Preferences, inside an app that had not started. It now
  creates an empty library in the user's data folder, opens Studio with the Welcome wizard,
  and scans the folder the user picks.
- An empty library is a normal state throughout. The web app, the hybrid engine, the learned
  engine and the library index all load over zero tracks instead of exiting.
- A scan started from the wizard loads itself when it finishes. No restart, and no hunting
  for the "Load now" button.
- A scan resumed after a cancel is no longer mistaken for one that did nothing: the scan
  status reports newly analyzed and newly embedded tracks as well as newly imported ones.
- A release can no longer carry a personal library database. Three independent guards: the
  Python release scripts refuse a build folder containing one, the installer script refuses
  to compile from a folder holding `mixer.db`, and the installer's file list excludes every
  SQLite database and sidecar however it is invoked.
- The Windows installer now places `licenses/`, `THIRD_PARTY_NOTICES.md`, `NOTICE.md` and
  `LICENSE` beside `Attune.exe`, so the licences travel with the installed application
  instead of only with the source.
- `INSTALL.md` claimed "136 passing" tests. Run on a clean clone it is 97 passed and 40
  skipped, and the skips are correct rather than a problem.
- Several documents said m4a, aac and wma need an ffmpeg the user supplies. The app bundles
  one, so that limit does not exist for anyone installing it.
- `docs/VALIDATION.md` still called the project a clean-room implementation, which
  `NOTICE.md` had already retired as inaccurate.
- `docs/MUSICIP_HERITAGE.md` and `docs/VALIDATION.md` had no link into them from anywhere
  public. The first is where the MusicIP community and the `lms-mipmixer` authors are
  credited, so an unreachable page was a dropped credit.
- `desktop/README.md` promised the app "always starts" and "never crashes".
- `desktop/package.py` and `desktop/worker_entry.py` carried sentences that other streams'
  work had made false: Plex needing a `.env` file, and the release build shipping no ffmpeg.
- `pyproject.toml`'s ffmpeg comment said the scan shells out to `ffprobe` to read tags, which
  it stopped doing when tag reading moved to mutagen. The same sentence in `requirements.txt`
  is corrected too.
- A database opened by its file path worked while the same database opened by URI did not, at
  fourteen places in the code.


### Added
- **Audit of the Plex folder-mirror (2026-09-01), one real defect fixed.** "Only add,
  never remove anything" was removing tracks. The job always orders the playlist, and
  ordering had become clear-and-re-add of the *folder's* list, so anything in the
  playlist the folder did not contain was wiped by the reorder step and reported as
  `removed: 0`. **Caught by a scratch test, not by reading:** six tracks, sync three with
  prune off, three left. `set_order` now re-adds everything that was in the playlist and
  not in the wanted list, *after* the wanted list, in its existing relative order —
  ordering is not pruning, and dropping tracks is the caller's decision through `prune`,
  never a side effect. **Same test after the fix:** six stay six, the wanted three first
  in the asked order, the other three kept; a real prune still prunes to three. The
  docstring had also kept claiming "items not in keys are left alone" from the move-based
  version — corrected. **The exe was rebuilt and carries the fix.**
  Smaller things the same pass turned up: `zone_chooser` existed as two identical copies
  (CLI and web job) and now lives in `plexmatch` once; the job re-executed `plexmatch.py`
  and `export.py` by file path on every request and worker run (stateless, harmless,
  pointless on a 700 ms poll) and now loads them once at `register()`; the CLI's shuffle
  was seeded with the *track count*, making "shuffle" one permutation forever, and is now
  seeded with today's date so the .bat's two separate processes agree within a day; the
  Cancel button showed during the write, where `cancel()` has no effect, and is hidden
  in that phase; the live name hint said "a new playlist each day" for any token,
  including `{year}`, and now says "whenever that part of the name changes"; a freshly
  created playlist reported "already up to date"; "Folder order — same as the USB stick"
  was a claim about the car's head unit this code cannot make and is now "A to Z, same
  every time"; the .txt report says "or not scanned by Plex yet" as the panel already did.
  **Observed from the rebuilt exe:** the audited labels are in the served page, a full
  preview runs from bundled code (128 of 130), and — the one claim that had only ever
  been seen from the dev server — **"See it in Plex" pressed on the frozen exe opened a
  browser.** Regression gate 16/16 byte-identical; `mixer.db` never opened, SHA256
  unchanged.
- **Playlist names are templates, and the template decides what the sync DOES**
  (`plexmatch.resolve_title`, `DEFAULT_TITLE_TEMPLATE`). `DrivingTunesUSB ({date})`
  resolves to `DrivingTunesUSB (26-09-01)`; `{ymd}`, `{month}` and `{year}` also expand,
  an unknown token is left standing as literal text (a name still visibly saying `{foo}`
  tells the operator he mistyped; a silently blank one does not), and any other text is
  left exactly as typed. A name carrying `{date}` mints a fresh playlist each day and
  leaves the previous one standing; a fixed name updates one forever. Because that choice
  is invisible in the template itself, the panel renders the **resolved name live** as he
  types and the check reports it back.
  **Expanded ONCE, during preview, and carried to apply.** Expanding again at write time
  would let a run started at 23:59 create a playlist under a different name than the one
  approved — the same class of gap the preview/apply split exists to close. `start_apply`
  therefore matches on the *template* on screen and writes under the *resolved* name the
  preview stamped.
- **A running order you choose** (`plexmatch.ORDERS` / `order_resolved`): folder order
  (matches the USB stick, the default), shuffled, or artist-then-album. Shuffle is a
  **seeded Fisher-Yates driven by the preview's own start time**, not `random.shuffle`, so
  the order previewed is the order written — a shuffle that re-rolled between looking and
  applying would break the preview contract for the option most likely to be used.
- **`PlexExporter.set_order()` is clear-and-re-add, and the reason is in the docstring
  because the failure was invisible.** Plex does support moving one item at a time
  (`PUT /playlists/<k>/items/<playlistItemID>/move`, optionally `after=<pid>`) and at small
  size it is exactly right: **a full reversal of 8 items landed perfectly in 7 moves.** At
  real size it did not — **a full reversal of 127 items took 237 moves across two passes
  and still came out wrong from position 15 onward.** `DELETE /playlists/<k>/items` clears
  in a single call and re-adding lands the exact order: **127 tracks reordered in 0.1 s,
  byte-exact.** The playlist's own ratingKey is untouched, so every link and client
  pointing at it keeps working; only internal slot ids change, and nothing outside the
  server holds those.
  `sync_playlist` returns **`ordered`, read back off the server** via `order_matches()` —
  an observation, not a claim about the requests sent. When it is false the panel and the
  log say the tracks are all there but the running order is not what was asked for,
  instead of swallowing it. A freshly created playlist is already in build order, so it is
  only checked, never rewritten.
  Also new: `rename` is possible through the same API (`PUT /playlists/<k>?title=`), used
  once to move the operator's existing playlist onto the new naming scheme without minting
  a duplicate — same id, same link, 128 tracks.
- **Two new settings** (`plex_sync_order`, and `plex_sync_title` is now a template rather
  than a literal). The template is stored **as typed**, never as the name it resolved to —
  storing the resolved name would silently freeze today's date into tomorrow's run.
  **Observed from the rebuilt exe:** a dated template resolves and finds the existing
  playlist, artist order previews, and the served page carries the live name preview and
  the order dropdown. **Observed against the live server:** folder order and shuffle both
  read back equal to what was previewed, at 128 tracks. **Regression gate 16/16
  byte-identical**; `mixer.db` never opened, SHA256 unchanged.
- **The folder mirror is a panel in Attune now, not a script** (`web/plexsyncjob.py`,
  new; `web/static/studio.{html,js,css}`; wired in `web/app.py`; two keys in
  `src/config.py`). It sits under Export, beside "Take it with you", and it is
  **two buttons on purpose**. *Check the folder* reads the folder and the Plex library,
  reports, and writes nothing. *Update Plex* then writes EXACTLY the list that check
  produced — `start_apply()` refuses unless a completed preview for the same folder AND
  the same title is parked in memory, and the Update button retracts the moment either
  field is edited. One button would let the folder change between looking and writing,
  and the operator would be approving a list nobody had read. Shape cloned from
  `exportjob.py`: one job at a time behind a module-level `_START_LOCK`, lock-free
  `/status` reads, `register(app, ctx)`, loopback-guarded like `/api/export/copy`.
  **Observed with a real click in a real browser** (not a synthetic event): clicking
  *Check the folder* ran the check and revealed the *Update Plex* and *See it in Plex*
  buttons; the panel read "128 of 130 matched, 1 not in your library, 1 duplicate — the
  playlist holds 128 today — Plex is still scanning…". Guards proven by request: apply
  before any preview → 409, apply with a different title → 409, a folder that does not
  exist → 400.
- **"See it in Plex" — the confirmation is the operator's eyes, not our number**
  (`PlexExporter.web_url()`, `POST /api/plexsync/open`). Attune reporting "128 tracks"
  is Attune's word for it. This opens the actual playlist in Plex's own web app, and
  `sync_playlist()` now reads its count back off the server after the write instead of
  counting what was sent. Deliberately **server-side `webbrowser.open`** rather than a
  link in the page: Attune's shipped surface is a pywebview window, where an external
  link can land in the embedded view or nowhere. The endpoint refuses any URL that is
  not a `/web/` link on the configured server, so a caller-supplied url cannot turn it
  into an open-anything hole. **Observed:** `POST /api/plexsync/open` → 200, Chrome
  launched three seconds later; a junk url → 400.
- **"Rescan Plex library", and honest wording while a scan is running**
  (`PlexExporter.rescan()` / `scan_activity()`, `POST /api/plexsync/rescan`). Earned by
  a real failure: a track restored to the library minutes earlier is genuinely absent
  from Plex's index, so the report called it "not in your library" — honestly, and
  uselessly. The status payload now carries Plex's own scan progress and the report says
  "not in your library, **or not scanned yet**", so "still scanning" and "really missing"
  stop looking identical. `rescan()` goes through `_verb` rather than `_get` because
  Plex answers the refresh with an **empty body** and `_get` assumes JSON.
  **Observed:** `/api/plexsync/rescan` → `{ok: true, scanning: true, pct: 99}`.
- **Everything in the folder counts, subfolders at any depth** (`plexmatch.list_folder`
  now defaults `recursive=True`). Operator ruling 2026-09-01: "if it's in there it's on
  the playlist - including folders that could be dropped in there now or later." The
  earlier non-recursive default was justified by four unrelated sub-projects that
  happened to sit in that folder; he deleted them and ruled the other way, so that
  rationale is **deleted from the code, not merely overridden**, and recursion is not a
  setting in the app — there is no switch to drift out of step with it.
  **Observed** on a scratch tree: a file three levels down is picked up; the flat view
  survives only as `recursive=False`, which nothing in Attune passes.
- **Bug found by reading the real response, not the code:** `/api/settings` answers
  `{settings, path, restart_keys, env_overrides}` and the panel was reading the top
  level. It looked like it worked and silently left both remembered fields blank on
  every load.
- **`web/plexsyncjob.py` and `src/plexmatch.py` are in `desktop/build.py`'s `GUI_DATA`.**
  Both are loaded by importlib-path, which PyInstaller cannot see — the exact gap that
  shipped the `ledger.py` and `audioinfo.py` boot crashes. **Observed after the rebuild:**
  the frozen exe boots with window title "Attune Studio", and runs the whole feature out
  of bundled code — preview (128 of 130 matched), the Plex web link, and the rescan
  endpoint. **Regression gate 16/16 byte-identical**; production `mixer.db` never opened
  by any of this code and SHA256 (`1d9aa7a3…a27944`) identical across the whole session.
- **A folder of loose mp3s can now become, and stay, a Plex playlist**
  (`src/plexmatch.py` and `src/plexsync.py`, both new; `src/export.py` extended,
  additively — 132 insertions, 0 deletions). The existing Plex export
  (`PlexExporter.match`) resolves a track by swapping the library root out of its
  path, which is correct and which cannot work here: a hand-built roster folder like
  `D:\Audio\MP3 CD` sits OUTSIDE the library root, so `PathMapper` refuses every
  path in it (ruling (a), MORNING_REPORT_2026-07-29 §5.1 — and refusing is right; a
  prefix swap on a path outside the prefix is the "drive letter in the middle of a
  UNC path" bug). So `plexmatch` asks a different question: which track in the Plex
  library is the same recording as this file?
  **Three tiers, every one gated on duration**: identical file name, then normalised
  ID3 artist+title, then title with an artist substring. Plex's own `duration` and
  the source file's real length (mutagen, already a lean-venv dependency) decide;
  a candidate more than 2 s off is demoted out of its tier and one more than 8 s off
  does not resolve there at all. That is what keeps "Life During Wartime" from
  silently becoming "Life During Wartime (live)" — same artist, same title, 10.65 s
  apart, and the report names it instead.
  **No fuzzy string matching anywhere**, deliberately: near-miss edit distance is the
  silent-wrong-answer failure ruling (a) exists to prevent, and duration discriminates
  far better. Every resolution carries a grade (`exact` / `strong` / `probable` /
  `weak`) and its drift in seconds; anything below `strong` is listed under "MATCHED,
  BUT WORTH A LOOK", and a file with no honest answer is printed under "NOT IN YOUR
  LIBRARY" with what was searched for — never resolved to a plausible neighbour.
  The report leads with the failures, because one that opens with 127 successes
  trains the reader to stop before the one that matters.
  **Observed on the operator's real roster, 2026-09-01:** 128 files → 126 distinct
  Plex tracks, 1 genuine residue (a track the library does not contain), 1 in-folder
  duplicate collapsed, 4 flagged; grades 99 exact / 24 strong / 1 probable / 2 weak.
  Filename matching alone reached 101 of 128, which is the whole reason tags and
  duration are the primary evidence and the file name is only the fast path.
- **`PlexExporter` can now read and rewrite a playlist, not just create one**
  (`src/export.py`): `_put`/`_delete`/`_verb`, `build_meta_index()` (the same paging
  as `build_index`, wider projection — title, artist, album, originalTitle, duration),
  `find_playlist()` (exact title, never a prefix match — picking the wrong existing
  playlist would rewrite someone's real list), `playlist_items()` (returns
  `playlistItemID`, which is the slot id `DELETE .../items/<id>` needs, NOT the
  ratingKey), and `sync_playlist()`.
  `sync_playlist` **adds and prunes against the existing playlist rather than
  recreating it**, because recreating mints a new ratingKey and every phone and car
  head unit already pointing at the playlist goes stale — and rotation is the entire
  point of the feature. `prune=False` makes it add-only.
  **Observed against Plex Media Server 1.43.4, 2026-09-01:** create 200, add via
  `PUT .../items` 200 (the server de-duplicates, so re-sending the full desired set
  adds only what is missing), remove via `DELETE .../items/<playlistItemID>` 200,
  delete playlist 204. Rotation proven on a scratch playlist over three runs from a
  scratch folder of copies: 5 → dropped 2 and added 1 → `5 -> 4, +1, -2`, same
  playlist id throughout; then `--no-prune` → `4 -> 5, +1, -0`. Scratch playlist
  deleted afterwards and confirmed gone.
  No new dependency: python-plexapi was considered and rejected rather than add a
  package to a frozen exe to make HTTP requests this repo already makes correctly.
  **Regression gate 16/16 byte-identical** against REGRESSION_BASELINE_20260804 on a
  scratch copy of the live DB; production `mixer.db` SHA256 identical before and
  after (`1d9aa7a3…a27944`), and nothing in this change opens it at all.
- **Real bitrate, sample rate, channels and codec, read off the files**
  (`web/audioinfo.py`, new). Windows Explorer and MusicBee both show a bitrate
  column; Attune could not, because `tracks` stores no encoding data at all.
  Deliberately NOT computed as `bytes*8/seconds` — that average includes the ID3
  tag and any embedded cover art (a 2 MB jacket on a four-minute track inflates it
  by ~66 kbps) and cannot tell CBR from VBR. **Uses mutagen, already a dependency
  of the lean runtime venv and already used by `userdata.py`** — so no new
  dependency and no entanglement with the pending ruling to drop ffmpeg/ffprobe
  from the bundle. `audioinfo` is a new additive table outside `db.py`'s
  SCHEMA_VERSION guard, same contract as `filestate`/`usermeta`/`recipes`. The fill
  pass runs on a background thread only, never in a request thread (`libverify.py`'s
  rule for the SMB library), auto-starts once when rows are missing, and
  `POST /api/lib/audioinfo?force=1` re-reads everything so a bad pass can be
  corrected. **Observed** on a scratch copy of the live DB: all 21,215 pool tracks
  read in 80 s, 2 unreadable (one a known-broken Chemical Brothers track), 4,437
  CBR / 3,707 VBR / 4 ABR / 13,067 that declare no mode.
  **Bug found and fixed during verification, worth recording because the repr
  lies:** mutagen's `BitrateMode` prints as `<BitrateMode.CBR: 1>` but is a bare
  `int` subclass with **no `.name` attribute** (`__mro__` is
  `(BitrateMode, int, object)`; `isinstance(BitrateMode, enum.EnumMeta)` is False).
  Reading `.name` yielded None for every file and silently blanked the mode on
  5,200 rows before it was caught. Parsed off `str()` instead; re-verified against
  raw mutagen over 200 mp3s with zero disagreements.
- **Seven new library columns** (`web/studio.py`, `web/static/studio.js`,
  `studio.css`): BPM, Bitrate, Format, Size, File date, Added, File path. All off
  by default, toggled from the existing right-click menu on the column headers, all
  sortable through the existing `SORTS` map, all persisted by the existing
  `store.set('cols', …)`. **BPM was already in the database** — librosa computes a
  tempo for every track during analysis and 21,237 rows carry one; it had never been
  shown in the app. `bytes`/`mtime` were likewise already in `tracks` and only ever
  SUMmed for the footer total. Unread bitrate and absent BPM render blank and sort
  last, never as `0`, because a zero is a claim the file never made.
  **Observed:** after a cold reload with the columns persisted, rows render e.g.
  `BPM 136 · 320 CBR · MP3 · 14.0 MB · 2026-01-02 · D:\Audio\…`, and
  `GET /api/lib/tracks?sort=bitrate` returns the 192 kHz FLAC at 5,251 kbps first.
- **Make a playlist from what is in the queue** (`web/static/studio.html`,
  `web/static/studio.js`, `studio.css`). "✦ Playlist from these" in the Now Playing
  toolbar uses the selected rows when any are selected and otherwise everything
  still to come; "✦ Playlist from what's next" in the Up Next rail always means the
  remainder, since that list has no selection of its own and appears only when two
  or more tracks are still queued. Both route through the existing `doBlend()` and
  the existing `/api/mix/blend`, which already accepted N seeds — no new endpoint.
  **The result opens as a mix and never overwrites the queue** (ruling C4: a
  playlist is a capture in time). **Seed count is capped at 25 and the toast says
  when it bit** — the centre of a very large seed set converges on the library
  average, which is the more-of-the-same failure LAW 1 exists to prevent, and
  cohesion over that many seeds carries no information. Threshold provisional
  pending ears, like the 0.5 cohesion warning. **Observed** on a scratch DB:
  rail button → 106-track mix, queue untouched at 6; three rows selected in the
  queue → blend seeded by exactly those three; the pre-existing right-click Blend
  still works after the signature change; an empty queue refuses without throwing
  and the rail button hides itself; 40 queued produced
  `"Playlist from 25 tracks from the queue · cohesion 0.95 · used the first 25,
  ignored 15"`.
  **NOT verified: a physical mouse click on either new button.** The Browser pane
  does not composite in this environment and — correcting a claim carried in
  HANDOFF_RESUME since S13 — **ref-clicks do not land either**: a capture-phase
  probe on `document` recorded zero click events for a ref-click reported as
  delivered. What was verified instead: both handlers are bound, and
  `document.elementFromPoint()` at each button's centre returns that button, so
  nothing overlays them. The handlers themselves were then invoked directly and did
  the full real thing, network call included.
- `web/audioinfo.py` added to `desktop/build.py`'s GUI bundle list. A new
  `web/*.py` that app.py loads by file path has crashed the frozen exe on boot
  twice (`applog.py`, then `ledger.py` at `7dd30bc`); this is the same class and
  the list entry is the fix.
- **Multi-seed mixes: blend and adventure** (`src/hybrid.py`, `src/engine.py`,
  `web/app.py`), rulings A1-A4 of RULINGS_SHEET_2026-08-04.md per
  PROPOSAL_MULTISEED_2026-08-04.md. `GET /api/mix/blend?i=..&i=..` (repeat `i` per
  seed, 2+) ranks the pool against the seeds' CLAP centroid — `refine()`'s
  liked-centroid math with no starting seed — and reports `cohesion` (the seeds'
  mean pairwise cosine) so the UI can warn when seeds do not blend instead of
  quietly serving the centroid of nothing. `GET /api/mix/adventure?a=..&b=..&size=..`
  walks normalized-lerp waypoints from A to B, each snapped to the nearest unused
  track: the Plexamp Sonic Adventure shape on Attune's own stored vectors, zero
  cloud. Both are CLAP-only by design (the weight dials deliberately do not apply
  to a virtual seed), both sit behind a new `multiseed` capability (V2-only, 501
  on other engines), both are deterministic. **Observed** on a scratch copy of the
  live DB: byte-identical responses on repeated calls for both routes; a two-seed
  blend returned cohesion 0.974 and 20 tracks; adventure 100->9000 at size 12
  returned exactly 12 tracks starting at A and ending at B; one-seed blend and
  a==b both answer 400. Ear sets per ruling A6 are owed at the next bench sitting.
- **Blend and Adventure in the right-click menu** (`web/static/studio.html`,
  `web/static/studio.js`): select two or more rows, right-click, "Blend
  Selected (2+)" mixes against all of them; with exactly two, "Adventure:
  First → Last" walks from the first selected row to the last, endpoints
  included. Results land in the same mix pane as Create Mix; the blend toast
  reports cohesion and warns below 0.5 (provisional threshold, ears will tune
  it). **Observed**: the Studio page boots with zero console errors and the
  underlying routes are verified deterministic server-side. **NOT yet
  verified: the click path itself with a real mouse** — the Browser pane did
  not composite this session (the standing displayed-pane limitation); the
  check that closes this is two ctrl-clicks, a right-click, and each menu
  entry producing a mix on screen.
- **The hands-out ledger** (`web/ledger.py`; wired in `web/app.py`,
  `web/studio.py`, `web/exportjob.py`), ruling B1: one JSON line per mix served
  and per export written, appended to `<config_dir>/ledger.jsonl` — when, what
  kind, where it went, the seed, and for exports the tracklist. It records what
  the app HANDS OUT, never listening behavior, and it is the baseline a future
  stick read diffs against (the rotation-survivor signal, HANDOFF_RESUME S17 C3).
  A sidecar jsonl, not a DB table, so SCHEMA_VERSION stays untouched and a write
  failure can never break a mix or an export. **Observed**: kinds
  mix/blend/adventure/export_m3u/export_dir/export_copy all appended during a
  scratch-server session, the export_copy lines carrying destination, tracklist
  and playlist name.

### Changed
- **Verified-missing files leave the mix pool** (`src/hybrid.py`), ruling C6: a
  library row whose audio file is gone (per libverify's `filestate`, populated by
  "Check files now") can only ever serve dead picks, so the engine now drops it at
  pool build and says so ("pool: excluded N verified-missing file(s)"). Relinking
  or a fresh verify restores it at the next reload. **Observed** against the live
  DB 2026-08-04: first full prod verify found 22 missing of 21,236 checked; after
  reload the pool read 21,214 (later 21,215 with one new import) and the loader
  printed the exclusion line. The regression baseline was re-sealed the same day
  (workspace `tools/regression_gate.py` now points at
  REGRESSION_BASELINE_20260804; 16/16 against it).
- **Scans can exclude folders** (`src/scan.py`, `src/config.py`,
  `web/scanjob.py`), ruling B2: new `exclude_folders` setting, folder prefixes
  `import-folder` prunes during its walk. Born from `_SYNCAPP\Versioning`, a sync
  tool's version-history folder that seeded 199 dead rows. **Observed**: setting
  saved via /api/settings; scan started with exclude args logged.
- **`POST /api/track/delete` accepts `{path}`** (`web/userdata.py`) for rows the
  pool never held: analysis failures live in `tracks` but have no pool index, so
  the ruled cleanup of the 199 dead rows had no addressable handle. Same loopback
  guard, same lock, same transactional core, still never touches the audio file.
  **Observed**: 199/199 dead rows deleted via the endpoint against the live DB
  (log kept in the workspace audit folder); unknown path answers 404.
- **A verify pass survives a transient write error** (`web/libverify.py`): the
  per-file filestate write now retries up to three times before aborting the
  pass. **Observed**: the first prod verify died at 16,671/21,236 on one
  "attempt to write a readonly database"; after the retry change a full pass
  completed 21,236/21,236 with no error.
- **Selection-scope Send-to no longer writes an .m3u8** (`web/exportjob.py`),
  ruling B4: the numbered filenames already carry play order on a dumb device, so
  a hand-picked handful of tracks got a clutter playlist it never asked for.
  Whole-mix copies still write one. **Observed**: an ids-form copy landed
  `01..03`-prefixed files and no playlist (response `playlist:false`); the i-form
  landed files plus the playlist.
- **Exports are named `like-<seed>`** (`web/app.py`, `web/studio.py`,
  `web/exportjob.py`), ruling C9 — the operator's own naming convention since
  2021, now produced by the app itself. The .m3u8 download filename, the
  playlist-folder default name, and the copied-folder playlist all follow it; an
  explicit client-supplied name still wins. **Observed**:
  `Content-Disposition: attachment; filename="like-Early Every Morning.m3u8"` on
  the download; the playlist-folder save defaulted to the same name; the copy job
  wrote the same stem into its destination folder.
- **Built-in recipes can no longer be deleted** (`web/recipes.py`): `POST
  /api/recipe/delete` now answers 403 for a `builtin=1` row instead of deleting it.
  They stay editable via save (a builtin is a starting point, not immutable); delete
  was the one unrecoverable action, since `_seed_builtins` only runs on a fresh
  schema. Closes the "built-in recipe delete is destructive and unguarded" note from
  `AUDIT_BETA_2026-07-26.md`, per the operator's 2026-08-04 ruling. **Observed** on a
  scratch copy of the live DB: deleting a builtin returns 403 and the row survives;
  saving then deleting a user recipe still returns ok and removes it.

### Fixed
- **`find_env()` can no longer adopt an unrelated machine-level `.env`**
  (`src/export.py`). The upward walk used to reach the drive root, so a real
  `C:\.env` belonging to another tool was parsed whenever the process cwd sat
  outside the workspace, while the docstring claimed exactly the opposite
  (HANDOFF_RESUME S15 finding, ledger T-002). The walk now only accepts a `.env`
  whose directory is Attune-shaped (an `attune/` checkout beside it, or a
  pyproject.toml/.git repo root); `ATTUNE_ENV` remains the explicit escape hatch.
  **Observed**: from `cwd=C:\` `find_env()` returns None; from the workspace root
  it still returns the workspace `.env`; regression gate 16/16 byte-identical
  after the change.

### Added
- **Attune stops guessing your library folder, and says so instead** (`src/export.py`,
  `web/app.py`, `web/studio.py`, `web/static/studio.js`, `web/static/studio.html`,
  `web/static/prefs.js`), per the operator's ruling (a) on
  `MORNING_REPORT_2026-07-29.md` §5.1. The derived local root shipped one release earlier
  came out one folder too deep on the real library and sent **21,236 of 21,236** exports to
  a wrong network path while the server reported success. Now: no root is ever derived or
  defaulted, `PathMapper` refuses a rewrite it cannot make honestly (unset local root, or a
  track that sits outside it), the export still completes with LOCAL paths, and both export
  buttons say what happened — `X-Attune-Export-Fallback-Count` / `-Total` / `-Reason`
  headers on `GET /api/export/m3u`, a `fallback` object on `POST /api/export/m3u_dir`.
  A whole local path can no longer be pasted after the target root (that is where
  `\\NAS\music\Music Library\M:\Music Library\...` came from). Two additions the
  ruling implies: `PathMapper.coverage()` counts how many tracks a root that IS set can
  actually rewrite, so a root typed one folder off is caught up front rather than silently
  producing 17,244 wrong paths; and `suggest_local_root()` (was `derive_local_root`) now
  reads every path instead of the first 5,000 and is only ever SHOWN, never applied.
  **Observed** against a scratch copy of the live DB with no `.env` and no configured
  roots: HTTP 200 with all paths local and `X-Attune-Export-Fallback: 1`; with UNC set but
  the local root still unset, still a refusal (a rewrite needs both); with both set, 0
  fallbacks and correct UNC paths, including the one stray `M:` track in the library;
  with the old too-deep root, a refusal instead of a pasted path; and the two export
  buttons writing byte-identical path lists for the same mix. Coverage measured at
  21,236/21,236 for the correct root, 17,244/21,236 for the old guess, 0 for a bogus one.
- **"Not Mixable": the tracks the library holds that never reached a mix** (`web/studio.py`,
  `web/static/studio.js`, `web/static/studio.html`, `web/static/studio.css`), per
  `MORNING_REPORT_2026-07-29.md` §4.1. `GET /api/lib/stats` now reports `db_tracks` and
  `failed` beside the pool count, so a library with unusable tracks can no longer read as
  100% analyzed; a loopback-only `GET /api/lib/failures` lists them with the reason
  analysis gave and the file path; and a sidebar view shows them, appearing only when the
  count is non-zero. Pool contents are untouched — that is mix semantics, gated by LAW 1.
  **Observed** on the real library: 217 rows, 21,453 tracks against a 21,236 pool, reasons
  read off the analysis tables. 199 of the 217 turned out to be a sync tool's own backup
  folder (`_SYNCAPP\Versioning`) whose files no longer exist; 18 are real library tracks.
- **The file check behind Missing Files can now be started** (`web/studio.py`,
  `web/static/studio.js`, `web/static/studio.html`, `web/static/studio.css`), per the
  operator's ruling on `MORNING_REPORT_2026-07-29.md` §4.2 (view only, no pool change).
  The verify pass has existed since S13 but nothing in the window ever ran it, so
  `filestate` stayed empty and the view sat at 0 — which reads as "all your files are
  there" and actually meant "nobody looked". A "Check files now" button with live progress
  and a stop control, plus a `verified` count in stats so an empty list says which of the
  two it is. Fixed alongside: "Hide missing files" used to empty the Missing Files view
  itself. **Observed** on a scratch copy of the live DB: 21,236 checked, **22 missing**,
  the same 22 the report measured; the view lists them; the hide toggle no longer empties
  it while still hiding missing rows everywhere else.
- **Export roots move to settings.json + Preferences, unconfigured flavors degrade
  gracefully** (`src/config.py`, `src/export.py`, `web/app.py`, `web/static/prefs.js`,
  `web/static/studio.html`), per `PROPOSAL_EXPORT_ROOTS_2026-07-28.md`'s ruling and its
  same-day amendment. Three new settings keys (`local_library_root`, `unc_library_root`,
  `plex_library_root`) are the new home for the paths that used to live only in `.env`;
  `.env` stays a dev override plus Plex's real connection secrets. `local_library_root`
  additionally derives from the DB's own track-path common prefix when nothing configures
  it (`export.derive_local_root`) — **superseded 2026-07-29: that derivation was wrong on
  the real library and has been removed; see ruling (a) at the top of this section.
  `derive_local_root` is now `suggest_local_root` and is only ever shown, never applied** —
  UNC and Plex are never guessed. A one-time migration
  copies existing `.env` values into settings.json on first run after this build. The
  actual bug fix: `GET /api/export/m3u` for an unconfigured UNC/Plex root used to 400 with
  an empty file — it now falls back to local paths and reports the fallback via
  `X-Attune-Export-*` response headers (the route's body is the playlist file itself, not
  JSON). Playlist export's default flavor stays `unc`, unchanged, per the amendment. The
  path-style dropdown (`#flavor` in Preferences -> Export) now remembers your last choice
  across sessions via `localStorage`. **Observed** over HTTP against a scratch copy of
  `mixer.db`: a fresh, fully-unconfigured install returns HTTP 200 (not 400) for
  `flavor=unc` and `flavor=plex`, with `X-Attune-Export-Fallback: 1` and a body
  byte-identical to the same request with `flavor=local`; with roots configured (via a
  scratch `.env`), `flavor=unc`/`plex` return `X-Attune-Export-Fallback: 0` and correctly
  remapped paths; the migration writes settings.json once and is idempotent on a second
  run; `POST /api/settings` accepts and round-trips the three new keys with
  `needs_restart` correctly listing all three. Sticky-flavor restore-on-load and
  persist-on-change were each confirmed via a real browser navigation/reload against the
  live page, not a simulated event.
- **Structured logging, first slice, server side** (`web/applog.py` new,
  `web/scanjob.py`, `web/app.py`): `AUDIT_FABLE_2026-07-28.md` S2 item 9 — "prove the
  pattern on one path before spreading." Uses stdlib `logging` +
  `logging.handlers.RotatingFileHandler` (prior art, not a hand-rolled writer), one file
  per component under `<config_dir()>/logs/`, capped at ~12 MB total via rotation
  (2 MB x 6 files), directory created lazily on first write. Instruments scanjob's
  already-captured subprocess output with timestamps and originating stage — job start,
  every stage transition, completion, cancellation, error — without touching scan
  behaviour, return values, or the S13 cancelled-vs-failed guard (applog only observes
  via logging calls). Two new read-only endpoints, loopback-guarded like the existing
  `/api/fs/dirs`: `GET /api/diag/logs` lists log files (empty list, not an error, if the
  dir doesn't exist yet); `GET /api/diag/logs/tail?name=&lines=` returns the last N lines
  (default 200, max 2000). `name` containment follows the same sanitise-then-verify-
  on-realpath proof `app.py`'s folder picker already uses: a strict allow-list regex,
  then a realpath check that also catches a dots-only name escaping via the parent dir.
  No delete or write endpoint. This is the server half only; the browser Diagnostics
  view is a separate stream building against this fixed contract. **Observed** over HTTP
  against a scratch DB/scratch APPDATA: a real scan (3 copied tracks) produced real
  `scan.log` lines from start through `scan completed: new_tracks=0` (already-imported,
  idempotent re-run), visible via both endpoints; three containment probes — a `../`
  traversal, an absolute Windows path, and a name with an embedded `/` — each returned
  400 `{"error": "invalid log file name"}`, as did a legal-under-the-regex `..`; a
  well-formed but absent name returned 400 `{"error": "no such log file"}`; a
  non-integer `lines` returned 400 `{"error": "lines must be an integer"}`.
- **Reopens the mix you last had open, on restart** (`web/static/studio.js`) — crash/restart
  slice 3 (slices 1-2: window geometry, throttled seek restore, above). Persisted only
  while the Mix view is the one actually on screen (the same `store`/localStorage helper
  every other persisted-UI-state key already uses), so a deliberate "back to Library"
  before quitting is honoured on the next launch instead of silently overridden.
  Rehydration reads rows via the existing read-only `/api/lib/rows`, the exact call
  `showMix()` already makes to paint — never `/api/mix`, so reopening never recomputes a
  mix (no metric ever gets to pick what ships on restart, any more than it does the rest
  of the time). A track deleted/relinked between sessions just drops out of the restored
  list; fewer than 2 survivors (the seed plus at least one companion) falls back silently
  to the ordinary empty-state Library view. **Observed** against a scratch copy of the
  production DB (`_scratch-p5b/mixer.b.db`, 21,236 tracks) across real page reloads: a
  101-track mix came back with the same seed and exact track order after reload (only
  `/api/lib/rows` on the wire, zero `/api/mix` calls); returning to Library first cleared
  it and a following reload correctly stayed on Library; a fabricated single-survivor
  entry correctly fell back to Library rather than showing a broken 1-track mix.
- **A-Z jump bar beside the Library list** (`web/static/studio.js`, `web/static/studio.html`,
  `web/static/studio.css`) — audit item 11. No server endpoint exists for "give me the row
  offset for letter X" (this stream doesn't own `studio.py`), so it binary-searches the
  offset space against the existing `/api/lib/tracks` endpoint with `limit=1` probes
  (~15 round trips for the current library), then loads the real page at the offset it
  converges on — the target row is genuinely fetched, never a jump to nothing. Forces the
  list to artist-sorted ascending on click, same as clicking the Artist column header
  would. List view only (hidden in the album grid, a folder, or Diagnostics).
  **Observed** live against the 21,236-track scratch DB: `#` landed on offset 0
  (`10cc`/`112`, the numeric-prefixed names), `A` on offset 13 (`A Fine Frenzy`), `M` on
  offset 10889 (`M`/`M.O.P.`) after 14 probes converging exactly right, `Z` on offset
  21173 (`Zac Brown Band`) — console clean throughout.
- **Read-only Diagnostics view** (`web/static/studio.js`, `web/static/studio.html`,
  `web/static/studio.css`) — audit item 9's structured-logging first slice, client half.
  File list on the left, tailed lines on the right, a refresh control, honest empty
  states. Server contract is fixed and owned by a parallel stream:
  `GET /api/diag/logs` -> `{dir, files:[{name,size,mtime}]}`, `GET /api/diag/logs/tail`
  -> `{name, lines, truncated}`. No delete, no edit, no download — read-only end to end.
  Degrades to a plain "not available" message if the endpoints 404 (expected until that
  stream merges) rather than throwing. **Observed**: a real request to
  `/api/diag/logs` in this tree returned 404 and the view degraded to the unavailable
  message with a clean console; render logic (file list, size/date formatting, tail
  display, the `truncated` banner, and the 400-bad-name error path) was separately
  exercised against a mocked `fetch` shaped exactly to the fixed contract, since the real
  endpoint doesn't exist in this worktree yet — **not** verified against Stream C's
  actual implementation, which is the owed check once it merges.
- **"Send to folder", from the right-click menu, in two scopes** (`web/static/studio.js`
  context menu, `web/static/studio.html`): **Send selection** copies exactly the rows you
  have selected; **Send whole mix** copies the mix. Both route through the **existing**
  S8 export-copy job, which already handles destination containment, FAT-safe names,
  collisions and the relative `.m3u8`. `web/exportjob.py` is byte-identical to before
  this change: the two scopes are just which `ids` array the client sends, so there is
  no second copy pipeline. **Observed** over HTTP against a scratch DB: selection scope
  into an empty folder produced exactly the three selected tracks plus the playlist and
  nothing else; whole-mix produced 20 tracks plus the playlist. Note both scopes write
  an `.m3u8`, because the underlying job always does.
- **Folder picker behaves like Explorer** (`web/static/prefs.js`, `web/static/studio.html`,
  `web/static/studio.css`, `web/app.py`), in every context the one shared picker opens
  (first-run wizard, Preferences -> Library, export destinations). The path is now a real
  `<input>`, so it is selectable and copyable, and typing or pasting a path navigates
  there (Enter commits, Escape reverts). New **"+ New folder"** with inline rename, backed
  by two new loopback-guarded endpoints `POST /api/fs/mkdir` and `POST /api/fs/rename`.
  Both reduce the supplied name to a single path component and then prove containment on
  the resolved real path, the same pattern `exportjob.py` already used. **Observed:**
  a name of `../../escaped` and a name of `C:/Windows/evil` each landed inside the parent
  folder as a plain leaf, `C:\Windows\evil` was never created, and renaming a drive root
  is refused with a 400.
- **The desktop window reopens where you left it** (`desktop/app_desktop.py`,
  `src/config.py` new `window_geometry` key). Position and size persist to the existing
  settings.json (the one store the desktop app, server and analyzer already share) via
  pywebview's own `resized` / `moved` events, throttled, with a synchronous save on
  `closing`. Geometry that is off every attached monitor, malformed, or too small falls
  back to the previous hardcoded default instead of opening invisibly. **Observed** by a
  real launch, move, close, relaunch cycle: the window reopened at exactly the moved
  rect, and a hand-written off-screen `(-32000,-32000)` reopened at the default.
- **Seek position survives a restart**, alongside the queue that already did
  (`web/static/player.js`). Throttled so a playing track is not writing constantly, and
  the restore only applies when the saved track still matches the one being restored.
  Still paused on boot: Attune never starts making noise by itself.
- **A real installer icon** (`desktop/installer/attune.ico`, wired at
  `desktop/installer/attune.iss`). Rasterized from the app's own inline favicon artwork,
  multi-resolution 256/64/48/32/16 at 32bpp. **This is a placeholder; final art is the
  operator's call.** Verified by parsing the committed `.ico` back with an independent
  reader: 5 entries, exactly those sizes.

### Fixed
- **Download .m3u8 could not see the server's own warnings** (`web/static/studio.js`). It
  navigated the browser to the export URL, and a plain navigation cannot read a response
  header, so the button quietly handed over local paths while the Save-to-folder button
  beside it reported the same situation honestly. It now fetches and saves the blob, the
  shape `web/app.py`'s own /mix page already used. **Observed with real clicks:** the
  download reports the flavour actually used, and a fallback shows as a warning.
- **The live `scan.log` showed as 0 B in Diagnostics** (`web/applog.py`). `list_logs` read
  `DirEntry.stat()`, which on Windows comes from the cached directory entry — and Windows
  does not update it while a handle is open for writing, so the one log anybody wants to
  read reported 0 bytes and a frozen timestamp. Now `os.stat(e.path)`. **Observed,
  reproduced 3/3 on a live `RotatingFileHandler`:** `DirEntry.stat()` 0 bytes,
  `os.stat()` 4,540 bytes, same file, same moment. (The earlier "buffered until it
  flushes" reading in `MORNING_REPORT_2026-07-29.md` §5.2 was wrong: the bytes are on
  disk the whole time.)
- **An A-Z letter no artist starts with emptied the table with no explanation**
  (`web/static/studio.js`). The binary search converges on where the letter would be and
  loads whatever is there, or nothing at all past the end of the list. It now says which
  happened, and a later successful jump restores the ordinary count line instead of
  leaving the previous letter's message behind. **Observed with real clicks** on a
  filtered library: "Z" gives "No artist starts with Z" in both the subtitle and the empty
  state, then "L" loads 67 rows and the subtitle returns to "67 songs · 4.8 h".
- **The export path-style hint named the wrong place and said nothing about what would
  happen** (`web/static/studio.js`). It read "Not configured in .env" when Preferences is
  the documented home, and never mentioned that an unset root means the playlist keeps
  local paths. It now says what the paths will read, in operator language, and warns when
  a root that IS set does not cover the whole library. **Observed:** correct root and
  path text for all three styles on the live configuration.
- **Preferences root fields were silently outranked by `.env`** (`web/app.py`,
  `web/static/prefs.js`, `web/static/studio.html`, `web/static/studio.css`). A dev `.env`
  beats settings.json by design, and nothing said so: you could edit a root, save, restart
  and find the old value back. `GET /api/settings` now reports `env_overrides`, and each
  shadowed field says which value is actually in force. **Observed with real clicks** on
  the operator's own machine: all three root fields flagged, each quoting the `.env` value.
- **Saving a new auto-playlist under an existing name destroyed the old one silently**
  (`web/smartlists.py`). `sl_save` used `INSERT OR REPLACE` on a UNIQUE name, so a
  name collision quietly overwrote curated rules with no undo. It now mirrors
  `recipes.py`: a plain `INSERT`, `sqlite3.IntegrityError` caught, and a clear 400.
  Editing an existing list by id is unaffected. **Observed:** second save of the same
  name returned 400 and the original rules were still intact afterwards.
- **Now Playing went stale after queue edits** (`web/static/studio.js`). Adding to the
  queue repainted only the right-rail Up Next, never the open Now Playing table, so the
  view you were looking at silently disagreed with the queue. All three call sites
  (context menu Play Next, context menu Add to Queue, and the `q` shortcut) now repaint
  it. **Observed with real clicks:** with Now Playing open, Add to Queue took the table
  from one row to two in place, with no view switch.
- **A cancelled scan reported itself as failed** (`web/scanjob.py`). Cancelling
  terminates the child process, which returns a nonzero code, and all three stage guards
  tested that code alone, so the app told users who had just pressed Cancel that the scan
  had failed. Each guard now checks `self.cancelled` first. **Observed** by starting a
  real scan against a throwaway folder, cancelling mid-run, and reading status: cancelled
  true, error empty.
- **Smart views re-sorted themselves when you scrolled past row 200**
  (`web/static/studio.js`). `loadLibrary` respected a smart view's natural sort until the
  user clicked a header, but `maybeLoadMore` set the sort unconditionally, so paging
  crossed into a different ordering mid-scroll. The guard is now factored into one helper
  used by both. **Observed** against Recently Added: the two pages are contiguous in one
  ordering across the boundary, where forcing the old behaviour jumped 28 hours and
  reshuffled alphabetically.
- **A duplicate track in the queue dragged playback onto the wrong copy**
  (`web/static/player.js`). Removing or reordering re-derived the play position with
  `indexOf`, which always finds the *first* occurrence, so editing a queue containing
  duplicates could jump playback to a different slot. Position is now adjusted
  positionally on both the remove and the reorder path. Per-slot queue identity remains
  deliberately deferred. **Observed** across nine cases including the duplicate-before-
  position repro, run through the real `player.js`.
- **The Preferences engine dropdown was missing the learned engine**
  (`web/static/studio.html`). `config.py`, `app.py` and `libreload.py` all wire four
  engines while the dropdown offered three, so selecting the learned metric needed
  hand-edited JSON. It is now selectable. It is still **not** the default: per the
  project's first law that remains gated on a blind ear test.

### Added (earlier in this release)
- **"Mix from this"** — a button on the right rail's Track Info tab that starts a
  new mix seeded on the track you are hearing (`web/static/studio.{html,css,js}`).
  Same `doMix()` path as Create Mix with a different seed integer, so exports and
  the engine are untouched by construction; with nothing playing it toasts instead.
  Verified by real clicks + elementFromPoint hit-testing on a scratch-DB server:
  the rendered mix matched the pinned `/api/mix` capture for the same seed
  track-for-track; regression gate 16/16 before and after.
- **MusicBee-style layout, a global player bar, and a new default skin**
  (`web/static/{studio.html,studio.css,studio.js,player.js,prefs.js}`; no server code, no
  new files, no build changes). Rebuilds the Studio frame around MusicBee's documented
  anatomy (`_scratch-uiresearch/MUSICBEE_SPEC.md`) while preserving every existing element
  ID, so every `getElementById` contract in the JS keeps resolving.
  - **`#grid` is now five columns**: `--leftw` | splitter | main panel | splitter |
    `--rightw`. The left rail is the **Navigator only**. The art, LCD, visualizer and
    transport that used to be stacked underneath it have moved out.
  - **New `#rightRail`**, MusicBee's signature right sidebar: **Up Next** and **Track
    Info** as two tabs. Resizable via a new `#splitRight` (`--rightw`, localStorage
    persisted, same drag helper as `#splitLeft`) and collapsible from a new toolbar
    button. On by default at >=1100px, collapsed below, and the choice persists.
    Track Info carries `#art` at ~298px (up from 268px) plus title/artist/album/genre/year.
  - **New `#bottomBar`** (72px), the global player bar in MusicBee's documented
    left-to-right order: transport, then a centre display panel, then rating, spectrum,
    volume and EQ. The display panel is the Winamp throwback zone: `#lcd` moved intact
    (marquee, kbps/kHz, SHUF/REP/DJ/RADIO/EQ flags) with `#wave` directly beneath it.
  - **Up Next is a view of the queue, not a copy of it.** `Player.q` remains the single
    owner. Every queue mutation already funnels through `paintTransport()`, which now
    fires a `queueChanged()` hook that repaints the rail from `Player.q`/`Player.pos`;
    `moveInQueue()` and `shuffleQueue()` gained the same hook. `showNowPlaying()` (the
    main-view queue) is untouched and still works.
  - **Radio has a transport button** (`#tRadio`) on the same `toggleRadio()` path the `J`
    key uses. It was previously 2 clicks deep and the 8th interactive control down inside
    the Mix Options popover.
  - **The LCD, waveform and LED spectrum are now theme-shared**, driven by new `--lcd-bg`
    / `--lcd` / `--lcd-dim` / `--led-*` tokens that default on `:root` to the historical
    green-on-black. They used to live inside the attune-only block and vanished under the
    other themes.
  - **New `bee` theme, now the default**: three desaturated dark background tiers, two
    text tiers, one disciplined blue accent (`#3d84c6`) for selection/active/progress, and
    warm gold (`#d0a032`) reserved for exactly one control, the Genius button. Segoe UI at
    12px, 23px rows, flat panels, slim scrollbars. The `attune.themeChosen` guard is
    unchanged: an install that ever picked a theme keeps it, and only the un-chosen
    fallback moves from `attune` to `bee`. Attune's structural block is re-pointed at the
    regions the transport now occupies, so its bevels, ridged captions and gold survive on
    the new frame.

  **Bundled fixes** (all from `_scratch-uiaudit/GUI_AUDIT.md` §5):
  - Context menu, column chooser and "Why this pick?" no longer clamp against a hardcoded
    height budget. `#ctx` assumed 430px while the menu had grown to 683px, so right-clicking
    low in an 800px window hung it 253px off-screen with no scroll and no edge flip. A new
    `placeFloating()` measures the real box before placing it, and the CSS adds
    `max-height`/`overflow` so a floater taller than the window scrolls instead of clipping.
  - `.popover` gets `max-height` + `overflow`. Mix options is ~655px tall and simply clipped
    off the bottom of a short window with no way to reach the rest.
  - Favicon: an inline `data:` SVG `<link>`. `GET /favicon.ico` used to 404, and no new file
    ships.
  - Removed the dead `--h: 34px` token (declared, never referenced).

  **Found during verification, both by `elementFromPoint`:** `#eqPanel`'s `bottom:44px` was
  measured against the old layout and sat on top of the new player bar, covering its own EQ
  button; it derives from a `--barh` token now. And the toolbar overflowed its row by 188px
  at 1024px wide, pushing the search box and all three icon buttons off-screen (pre-existing;
  the new rail button made it 31px worse). Every toolbar control is pinned now except the
  search, which shrinks to a 96px floor, backed by a `<=1180px` media query.

  **Observed** (scratch copy of `mixer.db`, 115,511,296 bytes byte-verified, 21,236 tracks,
  port 8785; fresh browser profile, `%APPDATA%\Attune\settings.json` never touched):
  65/65 controls hit-test to themselves via `document.elementFromPoint` at 1280x800 and
  42/42 at 1024x700, with zero console output. The audit's exact context-menu repro
  (right-click at `clientY=498` in an 800px window) now places the menu at top 111 / bottom
  794, fully on screen; at 1024x560 it caps at 544px, scrolls, and both the first and last
  items hit-test. Mix options caps at 630px on a 700px window and its Radio checkbox is
  reachable. Real clicks (Browser pane) confirmed the Radio button lights the button, the
  LCD `RADIO` flag and the Options checkbox together; removing a track from the rail took
  the queue 8 to 7 and every surface followed (rail rows, tab badge, tree count,
  localStorage). Seed to mix is unchanged at 2 clicks (101 tracks, same seed line as the
  audit). Waveform seek at 75% across landed at 202s of a 268s track. All six themes swap
  live with `grid-template-columns` identical in every one. Mini mode, the EQ panel, and
  album/list click-through all verified. A stale pre-redesign `localStorage`
  (`theme=attune` + `themeChosen`, `leftw=270`, none of the new keys) boots attune on the
  new layout with sane defaults for everything new. Regression gate **16/16 byte-identical**
  against `REGRESSION_BASELINE_20260719`.

  **Deliberately out of scope**, listed here as future options: A-Z jump bar, thumbnail
  browser, library-explorer tree, lyrics panel, per-tab layout configuration, and
  drag-from-table-to-queue.
- **A real Windows installer** (`desktop/installer/attune.iss` NEW, `desktop/build_installer.py`
  NEW). Inno Setup 6, per-user (`PrivilegesRequired=lowest`, no UAC, installs under
  `{localappdata}\Programs\Attune`), packages the whole one-dir PyInstaller tree from
  `desktop/build.py` (`Attune.exe` + `_internal\` + the nested `analyzer\AttuneAnalyzer.exe`)
  under lzma2/max solid compression. Start Menu shortcut always; a desktop shortcut and
  "start Attune when Windows starts" (an HKCU `Run` value) are both opt-in, unchecked
  tasks. Uninstall removes the install dir, Start Menu group, desktop icon, and the `Run`
  key; it never touches `%APPDATA%\Attune\settings.json` (`src/config.py`) or a user's
  library DB — no `[UninstallDelete]` section reaches into `{userappdata}`, which is the
  entire preservation mechanism. Fixed `AppId` (a hardcoded GUID) so future versions
  upgrade in place rather than installing side-by-side. `build_installer.py` is a thin
  ISCC driver (locates `ISCC.exe` in the three standard install locations, takes
  `--dist`/`--out`, no new dependencies) — the actual packaging logic all lives in Inno
  Setup itself, not reinvented here. No icon file exists anywhere under `desktop/` yet, so
  `SetupIconFile` is omitted (falls back to Inno's default icon) rather than inventing one.
  **Observed:** compiled clean (169 s, `AttuneSetup-0.1.0.exe`, 496.8 MB from a 1.1 GB / 4,032-file
  source tree) against the real `dist/Attune` build. `/VERYSILENT /NOICONS` install into a
  scratch dir: exit 0, 4,034 files (source count + the two uninstaller artifacts),
  `Attune.exe` and `analyzer\AttuneAnalyzer.exe` both present. Smoke-launched the installed
  copy: window opened, `/api/boot` reported ready, `/api/lib/stats` returned 200 with real
  library stats (21,236 tracks), closed cleanly (`CloseMainWindow`), port released, no
  orphaned processes. Confirmed `%APPDATA%\Attune\settings.json` byte-identical
  (SHA-256 match) and same mtime before and after — the app's own `db_path` write-back only
  fires on a mismatch, and the installed copy resolved the same already-configured DB path,
  so nothing wrote. Silent uninstall: exit 0, install dir gone, `settings.json` hash still
  matching. Reinstall-then-uninstall repeated clean. Separately verified with
  `/TASKS="startupicon"`: the HKCU `Run` value is created pointing at the installed
  `Attune.exe` and is removed by uninstall. Port discovery required reading
  `desktop/app_desktop.py`: the dev-server doc's "likely fixed" port assumption doesn't
  hold for the desktop build — it binds `("127.0.0.1", 0)` and lets the OS assign an
  ephemeral port every launch, so the smoke test found it via
  `Get-NetTCPConnection -OwningProcess` rather than a fixed number.
- **Journey (Radio) mode: an infinite ambient-radio queue** (`src/hybrid.py`
  `HybridEngine.radio_next()` NEW, `src/engine.py` `V2Engine.radio_next()` NEW,
  `web/app.py` `GET /api/radio/next` NEW, `web/static/{studio.html,studio.js,player.js}`).
  Reimplements MusicIP Mixer's actual variety mechanism, measured off the running program
  through its own API and recorded in `TEACHER_MECHANICS.md` B.1/B.7: i.i.d. Bernoulli thinning (`p = 1/(1+variety)`) of a
  single fixed similarity-rank scan — NOT a diversity/packing walk — plus the same
  artist-spacing drop-for-good rule `mix()` already uses. Adds an energy-arc corridor
  MusicIP never had: a second Bernoulli-style accept/reject on the stored librosa
  `rms_mean` (loudness) feature (`features.py` texture-group offset 75), biasing the walk
  toward a flat/rise/fall/wave target over a 20-track period. Off by default —
  `variety<=0` is exactly `mix()`'s own walk (`radio_next(seed, n, exclude=[], variety=0,
  arc=<any>) == mix(seed, size=n)`, verified live). Stateless server (`exclude`/`pos` are
  client-owned); the client refills the queue from `/api/radio/next` when Now Playing has
  fewer than 5 upcoming tracks, seeded from Now Playing (falling back to the last mix
  seed), excluding the last 100 played/queued pool indices. New Studio controls: a Radio
  toggle, arc picker and variety slider in the Mix Options popover, and a `RADIO` LCD flag
  alongside `SHUF`/`REP`/`DJ`/`EQ`. V2-engine only (`radio` capability, gated the same way
  as `refine`/`explain`). Regression gate 16/16 byte-identical against
  `REGRESSION_BASELINE_20260719` — the default `/api/mix` path, including the existing
  boolean `variety=1&flow=1` journey export, is untouched.
- **The library is now alive** (`web/libreload.py` NEW, `web/libverify.py` NEW,
  `web/{app.py,studio.py,userdata.py,smartlists.py,recipes.py,exportjob.py}`,
  `web/static/{studio.html,studio.css,studio.js,prefs.js}`). Three pieces. (1) *Hot pool
  reload*: `POST /api/lib/reload` rebuilds the engine from the DB in a background thread
  and installs it into the running app, so freshly scanned tracks become searchable and
  mixable WITHOUT restarting — the scan toast's "Restart Attune to load them" is now a
  "Load now" button. The expensive build runs off-lock against throwaway instances; the
  install is an in-place swap under a new `engine_lock` that every state-reading route
  shares (`@_locked`), so a request runs entirely pre- or entirely post-reload, never
  torn (`/audio` locks only its path lookup, so streaming can't stall a reload). (2)
  *Missing-file detection*: `POST /api/lib/verify` walks every track path in a background
  job into a new additive `filestate` table (outside the schema guard, usermeta pattern),
  surfacing a `missing` count in `/api/lib/stats`, a "Missing Files" smart view, a
  hide-missing filter (default off — mixes are NOT changed by a missing flag), and a
  context-menu "Locate file…" relink that rekeys `tracks/features/clap/filestate` to the
  new path. (3) *A real "Remove from library…"*: `POST /api/track/delete` transactionally
  removes the track's rows across every per-track table and never touches the audio file
  on disk; the in-RAM pool keeps the track until the next reload, and the UI says so.
  **Observed:** scan of 3 scratch copies → reload → mixable without restart
  (`old_count 21236, new_count 21239`, `/api/mix` real on all 3); 8 concurrent mixes
  during a reload all 200; regression gate 16/16 byte-identical before AND after a no-op
  reload; delete leaves 0 rows across 5 tables; the verify job found 22 genuinely missing
  files already in the production library.

### Fixed
- **Packaged-app-only boot crash, caught before shipping** (`desktop/build.py`): the
  living-library modules `web/libreload.py` and `web/libverify.py` were not in the GUI
  bundle's data list, and `app.py` loads both by file path unconditionally in
  `create_app` — the frozen `Attune.exe` would have died at startup while dev stayed
  green (the same failure class as the S10 unbundled-`embed.py` scan bug). Found by
  reading the PyInstaller command line in the build log against the merged `app.py`;
  both files are now bundled. **Observed after rebuild:** the packaged exe boots,
  `/api/lib/stats` 200, and the new `/api/radio/next` + `/api/lib/reload/status`
  endpoints answer from the shipped bits.
- **Three dead controls found by the S10 GUI audit** (`web/static/{studio.js,studio.css}`):
  (1) *More/Less Like This Artist ignored a multi-row selection* — only the right-clicked
  row's artist voted, while Remove/Block honored the selection; the menu items now act on
  every selected artist with one re-mix. (2) *The main nav tree could be crushed to a
  clipped ~14 px sliver* whenever the playlist folder is large (`.tree.pl` is flex-grow and
  `#tree` was default-shrinkable): with 232 playlist entries, "Now Playing" was invisible
  and a playlist row ate its clicks — invisible to synthetic-event tests, caught by
  elementFromPoint. `#tree` is now `flex:0 0 auto`. (3) *"Save queue as playlist" was dead
  by mouse*: the click that opened the export panel bubbled to the document-level
  outside-click handler, which closed it in the same frame (`#queueTools` buttons were not
  exempt like `#toolbar` buttons). All three re-observed fixed via hit-testing on a live
  server; regression gate 16/16 byte-identical (pool 21,236, k=25).
- **weights_lock bypass** (`web/app.py`): a mix request carrying no weight params ran
  outside the lock and could read `eng.w` mid-mutation while a slider-overridden request
  had its temporary weights applied. All mixes now serialize through the lock.
  Pre-existing at `6fd1072` (MAD MAJOR#1 from the recipes round); single-request behavior
  unchanged, gate 16/16.

### Changed
- Default `theme` settings key is now `bee`, matching the client default since the
  MusicBee-style UI; the key is currently client-inert (prefs.js keeps the theme in
  localStorage) but must stay in DEFAULTS because the client POSTs it on every
  settings save (`src/config.py`). Stale day-1 "no GUI / no export" lines removed
  from Known limitations; `find_env` docstring no longer promises a repo-root
  fallback the code never had (`src/export.py`).
- **The program you launch is 8x smaller: 938 MB → 119 MB** (`desktop/build.py`,
  `desktop/worker_entry.py` NEW, `desktop/analyzer_main.py` NEW, `desktop/app_desktop.py`,
  `web/scanjob.py`). `Attune.exe` was carrying ~800 MB it never used — the 276 MB CLAP
  encoder, ffmpeg + ffprobe (283 MB) and librosa/numba/llvmlite/scipy/sklearn — all of
  it only for analyzing NEW audio, while mixing reads vectors already in `mixer.db`.
  The analyzer is now its own program, `analyzer\AttuneAnalyzer.exe`, inside the same
  install; `scanjob.py` launches it for the frozen + no-ML-venv case and refuses
  honestly, naming the expected path, when the folder is absent. **Nothing was removed:**
  onnxruntime + `metric_head.onnx` stay in the GUI because `engine: learned` is reachable
  from settings, and the analyzer scripts stay bundled because the ML-venv path runs them
  under the user's own Python. The whole install is 1,032 MB, ~94 MB MORE than before —
  the analyzer bundle duplicates the Python runtime — so this buys a small daily program
  and a smaller AV surface, not less disk. Startup is unchanged (1.42 s to a window):
  profiling refuted the earlier hypothesis that the analyzer stack cost import time in
  the GUI process — it was never imported there. **Observed:** routing equivalent on all
  four (ML venv × frozen) cases via `tools/routing_cases.py` (1-3 byte-identical, 4
  replaced with the same tool names and argv tail); scrubbed-PATH (`System32` + `Windows`
  only) analyzer run import/analyze/embed all rc=0 with real tags and durations from the
  bundled ffprobe, features dim 79 + tempo, clap dim 512, 0 errors; the lean GUI mixing
  under the same scrubbed PATH; a full scan driven from the real GUI into the analyzer;
  regression gate 16/16 byte-identical.

### Fixed
- **A packaged scan could not finish for anyone with an ML venv configured**
  (`desktop/build.py`). `embed.py` was never included in the bundle, so the packaged app
  ran import and analyze and then died at the embed stage with rc=2 "can't open file" —
  new tracks got librosa features but no CLAP vector, and so never joined the mixable
  pool. **Observed** rc=2 before, rc=0 ("21456 already embedded, 0 to go") after. Missed
  by earlier verification because a dev run has `embed.py` on disk.
- **Scan progress never reached the UI in the packaged app**
  (`desktop/analyzer_main.py`, `desktop/worker_entry.py`). The frozen worker was the
  *windowed* GUI exe, which has no usable stdout, so every progress line the scan job
  streams was written into nothing. The analyzer is a console build (launched with
  `CREATE_NO_WINDOW`, so no window appears) and reconfigures stdout to UTF-8, so lines
  now stream and accented track names survive the trip. **Observed:** "3/3 ok=3 err=0
  0.60/s", "done: 3 embedded, 0 errors".

### Added
- **Stop button** (`web/static/{studio.html,studio.js}`, `web/static/player.js`):
  transport Stop between Play and Next (V key) — halts playback and rewinds to the track
  start; the queue and position stay, Play resumes from 0:00.
- **Startup: 30.8 s → 3.0 s to a window, 4.7 s to a fully loaded library**
  (`src/hybrid.py`, `desktop/app_desktop.py`, `web/app.py`,
  `web/static/{boot.js,studio.js}`). Four separate causes, each measured before it was
  touched, none of them the music scan (the library was already analyzed):
  1. **Key estimation was 90% of engine load** (`src/hybrid.py`). `HybridEngine.__init__`
     re-derived the musical key of every pool track on EVERY launch by calling
     `np.corrcoef` 24× per track — ~510,000 calls, **23.19 s of a 25.80 s load** — for the
     `key` weight, which ships at 0.0 (it lost the ear test). Replaced with one
     precomputed (24,12) profile matrix and a single matmul + argmax
     (`_keys_from_chroma_batch`), using `corr(roll(c,-rot), prof) == corr(c, roll(prof, rot))`
     and a column order that reproduces the loop's first-max tie-break.
     **Parity-gated: identical `(tonic, is_major)`/None on all 21,236 pool tracks**;
     22.43 s → 0.02 s; whole engine load 25.80 s → 0.51 s.
  2. **A 4.13 s probe for MusicIP that isn't running** (`desktop/app_desktop.py`,
     `web/app.py`). Measured on this machine: with MusicIP down, port 10002 *drops* the
     SYN rather than refusing it, so the connect burns its full timeout — and urllib
     against `localhost` does it twice (`::1`, then `127.0.0.1`). Every launch paid it.
     Now a 0.25 s socket pre-check gates the HTTP call, and on the desktop path the probe
     moved off the window's critical path entirely.
  3. **The window only appeared after everything had loaded** (`desktop/app_desktop.py`).
     `create_app()` ran to completion *before* `create_window()`, so a launch showed
     nothing at all until the whole library was in memory. Added `_BootGate`, a WSGI gate
     (werkzeug `DispatcherMiddleware` shape + a readiness endpoint) that serves a splash
     and `/api/boot` immediately, then delegates every request to the real app once it is
     built on a worker thread started via pywebview's own `webview.start(func)` idiom.
     Window at 0.01 s from source, 3.0 s in the frozen build.
  4. **`/static/*.js` 404'd in the packaged app** (`web/app.py`) — the reason the shipped
     .exe opened with a dead UI. `Flask(__name__)` derives its static folder from the
     import name, but `desktop/app_desktop.py` execs `app.py` via importlib without
     registering it in `sys.modules`, so Flask fell back to the **current working
     directory**. In dev `__name__ == "__main__"` made this accidentally correct; in the
     frozen build `boot.js`, `player.js`, `prefs.js` and `smartlist.js` all 404'd — and
     with `boot.js` missing, nothing initialized. `static_folder` is now anchored to the
     module file, exactly as the existing `/studio`, `/studio.js`, `/studio.css` routes
     already were. Observed 404→200 for all four in `Attune.exe`, same commit.
- **A single failed request no longer kills the rest of the UI**
  (`web/static/boot.js`, `web/static/studio.js`). `boot()` did
  `try { await initCore() } catch { return }`, so one throw — most realistically
  `/api/playlists` when the playlist folder is an unreachable network drive — skipped
  `Player.init()`, `Prefs.init()`, `checkFirstRun()` and `Smart.init()`, leaving a window
  with no transport, no preferences, no auto-playlists and no wizard. Each subsystem now
  initializes independently; `initCore` never throws, retries `/api/lib/stats` with
  backoff (`jgetReady`) in case the server is still coming up, and degrades per-section.
  **Observed:** with `/api/playlists` forced to reject, `initCore` resolves
  `{ok:false, error:'playlist folder unavailable'}`, the library still renders its 200
  rows, and the UI reports the failure honestly instead of going dark.
- Regression gate **16/16 byte-identical** against `REGRESSION_BASELINE_20260719`
  (8 plain-server + 8 journey), run after the engine change and again on the final tree:
  the speedup changes nothing about which tracks a mix contains or their order.

### Added
- **"Take It With You" — copy a mix's actual audio files to a folder / USB**
  (`web/exportjob.py` NEW, `web/app.py`, `desktop/build.py`,
  `web/static/{studio.html,studio.js,studio.css,prefs.js}`): a third export destination,
  folded into the same Export popover beside the playlist-file and Plex paths. Pick a
  folder or USB drive (reusing the wizard's server-side folder picker) and Attune copies
  the ACTUAL audio files of the current on-screen mix — in mix order, with FAT32/exFAT-safe
  names — plus a self-contained relative-path `.m3u8`, so the folder plays in order on a
  dumb car head unit or phone that can't reach the library share. Flat layout
  (`NN Artist - Title.ext`, default) or an `Artist/Album/` tree. A background job (cloned
  from the scan-job pattern) with a progress bar + cancel; a `shutil.disk_usage` preflight
  refuses with numbers if it won't fit; filename collisions get a ` (2)` suffix and never
  overwrite; an unreadable source is skipped-and-reported, never aborting the copy. Sources
  are opened READ-ONLY (`shutil.copy2`, mtime preserved) and the destination is
  realpath-contained to the picked folder; the three copy endpoints are loopback-only like
  `/api/fs/dirs`. Consumes the same `_active_mix_tracks` list every other export uses, so
  it never changes what a mix is. **Observed:** journey mix (variety+flow) of 26 → 26 files
  + ordered relative-path m3u8 (seed first); re-copy → 26 ` (2)` files, zero overwrites;
  cancel mid-job → honest 1/26 partial + partial m3u8; no-space (size-lie) → clear refusal,
  nothing written, dest dir not even created; `Artist/Album/NN` tree layout; a full copy
  driven through the real Studio UI (progress → "Copied 6 tracks"); all 16
  journey-checkpoint exports byte-identical before/after (regression gate 16/16).
  A pre-merge MAD (Codex) round hardened it: write-time realpath containment on *every*
  output path (plus `lexists` so a dangling symlink at a destination name is never copied
  through), collision-safe `.m3u8` naming (a re-copy leaves `Mix.m3u8` and `Mix (2).m3u8`,
  never a silent overwrite), surfaced playlist-write failures, filename truncation that
  can't leave a trailing dot/space, and a lock around the status snapshot — all re-verified
  live (happy/collision/cancel/tree) with the gate still 16/16.
- **Mix recipes + the Genius button** (`web/recipes.py` NEW, `web/app.py`, `src/config.py`,
  `desktop/build.py`, `web/static/{studio.html,studio.js,studio.css}`): named, saved
  bundles of the existing mix parameters (five weight sliders, MMR variety, flow,
  dedup, size) — no engine-math change, no new embedding. Additive `recipes` table
  outside db.py's schema guard (smartlists pattern) with five seeded built-ins
  (Classic Journey, Sound-Alike, Same-Era Deep Cuts, Genre Purist, Wander Far — names
  provisional until the owner's ear pass), CRUD at `/api/recipe/{list,save,delete}`,
  closed param whitelist clamped to the same ranges `/api/mix` enforces. Studio gains a
  toolbar recipe select that writes the chosen bundle into the dial UI (`mixParams()`
  untouched — recipes set dials, they never build requests), Save-as/Update/Rename/
  Delete/Set-default in the Options popover, an active-recipe badge on the mix header,
  and localStorage persistence. `default_recipe` settings key (not restart-keyed).
  **✦ Genius (Ctrl+G)**: one click → `/api/recipe/genius_seed` picks a seed by tier
  (loved-and-rested → rating≥4 → any analyzed, random within tier) → default recipe
  (fallback Classic Journey) → normal `doMix` path → playback starts via the existing
  `Player.playList`. Auto-DJ's queue refill reads the same dials, so it carries the
  active recipe's params with no extra code. Hidden under the musicip engine (recipes
  are v2-param-shaped). **Observed live:** built-ins seeded, CRUD + validation
  round-trips over HTTP, recipe apply/persist across reloads, one real click →
  audio actually playing (seed picked by tier logic), Auto-DJ refill request carrying
  recipe params, and the 16 journey-checkpoint exports byte-identical at every step
  (pre-flight, after each chunk, and after the MAD fixes).
- **Inline More/Less Like This on mix rows** (`web/static/{studio.js,studio.css}`): every
  non-seed row of a mix shows hover-revealed +/− buttons in the title cell, wired to the
  same thumbs → `/api/refine` (Rocchio) path as the right-click menu. Votes toggle (a
  second click withdraws) and More/Less are mutually exclusive per track; the context-menu
  items share the same helper now, so both entry points dedupe. V2-engine-gated like the
  menu; voted tracks leave the refined list by design (`exclude=[seed]+liked+disliked`).
  **Observed:** render (100 buttons, seed excluded), vote → re-rank → undo round-trip,
  library-view isolation, zero console errors; all 16 journey-checkpoint exports
  byte-identical before/after the change.

### Fixed
- **Watcher ignored library roots set to a bare drive root** (`web/autoscan.py`
  `_under_any`, MAD 2026-07-19 review): `C:\` kept its trailing separator through
  `abspath`, so the child-prefix check demanded `c:\\` and never matched — events under
  such a root were silently dropped. Now the separator is normalized before the check.
  **Observed:** harness — drive-root child True, sibling prefix-collision still False,
  UNC child True.
- **Observer teardown never joined the dying thread** (`web/autoscan.py` `_stop_watch`):
  a recreated observer could briefly coexist with its stopping predecessor (duplicate
  events, leaked handles). Teardown now `join(timeout=5)`s and surfaces a wedged emitter
  in `last_error`. **Observed:** fake-observer harness — stop→join(5)→is_alive on the
  clean path; wedged path sets `last_error`.
- **`/api/fs/dirs` was reachable from the LAN when the server is bound to 0.0.0.0**
  (`web/app.py`): the wizard's directory browser now answers only loopback clients; other
  machines get 403 instead of a listing of this machine's folder names. **Observed:** real
  app via test client — 127.0.0.1→200, 192.168.1.50→403, ::1→200.
- **Browse re-click orphaned the first picker promise** (`web/static/prefs.js`
  `pickFolder`): opening the picker while it was already open overwrote the pending
  resolver, so the first `await pickFolder()` never settled. A re-click now resolves the
  earlier call as a cancel before installing the new resolver.
- **Folder picker in the first-run wizard and Preferences** (`web/app.py` `/api/fs/dirs`,
  `web/static/{studio.html,studio.css,prefs.js}`): a "Browse…" button opens a server-side
  directory browser (drive list → folders, with Up-navigation) so you can point Attune at
  your music by clicking instead of typing a path. One code path works identically in the
  browser and the desktop (pywebview) window — the listing comes from the server's own
  filesystem, returning absolute paths the analyzer can use, with no native-dialog bridge.
  Read-only, directories only. **Observed:** in the wizard, Browse → navigate `D:\` →
  `D:\Audio` → Choose lands the absolute path in the folder field; the endpoint returns
  drives at the top level and correct parent links.
- **Attune analyzes new music by itself** (`web/autoscan.py`, NEW): two triggers wired onto
  the existing incremental scan pipeline — the `scan_on_launch` setting (present since the
  config spine but previously read by nothing) now fires an incremental scan ~10 s after
  boot, and a new `watch_folders` setting live-watches `library_folders` via `watchdog`
  6.0.0 so dropped-in audio is imported/analyzed/embedded without a Rescan click. Design:
  per-root observer choice (native ReadDirectoryChangesW for local drives, PollingObserver
  for SMB/UNC roots where the native API silently drops events — watchdog's own documented
  guidance), a supervisor thread that recreates silently-dead observers, a 20 s quiet-period
  debounce that leans on the pipeline's verified safe-to-re-run property instead of
  file-readiness heuristics, and changed-directories-only import (a one-track drop no longer
  ffprobes the whole library; analyze/embed stay DB-wide but incremental). `ScanJob.start`
  gained a module-level start lock so background triggers and the HTTP endpoint can't race.
  New `GET /api/watch/status`; "Live watch" checkbox in Preferences → Library; `watchdog>=6`
  added to the `bridge`/`all` extras (graceful degraded mode without it: launch-scan still
  works, watcher reports unavailable). **Observed end-to-end:** 3 files dropped into a
  watched folder auto-triggered import(rc0)/analyze(rc0)/embed-onnx(rc0) ~25 s later, all 3
  rows written with `features`(dim-79 + tempo) and `clap`(dim-512), 0 errors, UI responsive
  mid-scan (stats 147 ms, 20-track mix 16 ms); a follow-up event-noise trigger and the
  launch scan each completed as sub-second no-ops (incremental skip).
- **Frozen Windows app analyzes with no system Python or ffmpeg** (ROADMAP-standalone Phases
  B/C/E): the PyInstaller build (`desktop/build.py` → `dist/Attune/Attune.exe`) now bundles the
  torch-free analyzer (librosa/numba/scipy/soundfile/onnxruntime + `clap_music.onnx`) and
  ffmpeg/ffprobe binaries, so a first-run scan works on a machine with nothing installed. A
  `--attune-worker` self-reinvocation entry point (`desktop/app_desktop.py`) lets the frozen exe
  re-launch *itself* headless to run the analyze/embed stages — a frozen build has no system
  python to subprocess — and `web/scanjob.py`'s frozen routing drives it; the bundled ffmpeg is
  put ahead of any system copy on PATH for the worker only. **Observed:** frozen import→analyze→embed
  on 3 tracks under a scrubbed PATH wrote 3 `features`(dim-79) + 3 `clap`(dim-512) rows, 0 errors;
  the frozen GUI served a V2 mix over the 21k-track library. Bundled ffmpeg is redistributed as a
  separate program (GPLv3, see `NOTICE.md`), not linked. Measured one-folder install: ~975 MB.
- **Torch-free CLAP embedder** (`src/embed_onnx.py` + `src/models/clap_music.onnx` +
  `src/models/clap_norm.json`, ROADMAP-standalone Phase A): the `laion/larger_clap_music`
  audio tower exported to ONNX (opset 17, dynamic batch; per-clip L2 + 3-window mean-pool +
  final L2 inside the graph) with the log-mel front-end ported to pure numpy from
  transformers' exact numeric path. Same protocol, same `clap` table, same resume/err
  semantics as `embed.py` — but deps are numpy + librosa + onnxruntime only (covered by the
  existing `[learned]` extra; new `attune-embed-onnx` script). **Parity gate: min cosine
  0.999999932 over 500 production tracks** (raw audio → numpy mel → onnxruntime vs the
  stored torch-computed rows); the mel front-end is bit-exact vs `ClapFeatureExtractor`.
  `embed.py` stays as the reference/training path. `clap_music.onnx` is tracked via git-LFS
  (275.9 MB > GitHub's 100 MB blob limit).
- **Self-sufficient analyzer — no second Python environment** (ROADMAP-standalone Phase D):
  with no ML venv configured, the Rescan pipeline now analyzes audio torch-free using the
  built-in ONNX CLAP encoder (`embed_onnx.py`) under Attune's *own* interpreter, instead of
  importing metadata only. The ML-venv path is kept as an optional reference/retrain mode
  (`embed.py`, torch). Observed end-to-end: a no-ML scan under a torch-free interpreter
  imported 3 tracks and wrote both a `features` row (librosa-79 + tempo) and a `clap` row
  (dim-512 ONNX vector, 0 errors) for each, via the real `/api/scan/start` endpoint.
- **First-run "point at your music" wizard** (`web/static/studio.html`, `prefs.js`, `boot.js`):
  on a fresh profile (empty `library_folders`) a one-step modal prompts for music folder(s),
  saves them via `/api/settings`, kicks the scan, and hands off to the existing progress
  poller. Gated purely on server state — it never reappears once a library is configured.
- **Honest scan progress** (`prefs.js` `paintScan`): a live ETA (from stage progress + a
  clearly-labelled rough fallback rate), a "safe to close the lid — the scan resumes where it
  left off" reassurance while running (the pipeline is mtime-skip resumable), and the
  restart-to-load note on completion (the engine loads its pool once at startup).
- **Learned-metric engine** (`--engine learned`, `src/engine.py: LearnedEngine`): the
  distilled MusicIP metric head as a third selectable engine. ONNX inference only
  (`onnxruntime`, new `[learned]` extra) — the runtime stays torch-free. Ships with
  `src/models/metric_head.onnx` (591→4096 GELU→512, opset 17, L2-norm in-graph) and
  `src/models/learned_norm.json` (the training-pool z-score stats; verified against the
  training embeddings at min cosine ≥ 0.9999999 over 500 keys). **Selectable, NOT the
  default**: per LAW 1 it can only become the default after a blind ear test.
- **Blind A/B ear-test harness** (`eval/abtest.py`): the LAW 1 ship gate. N genre-diverse
  seeds × one anonymized `.m3u8` per engine (random letter blinding per seed), sealed
  key file under `eval/`, and an interactive `--score` mode that unseals and appends
  verdicts to `eval/abtest_results.jsonl` (pool size stamped per engine, LAW 3).
  Engine-agnostic via the common `src/engine.py` contract.
- **Attune Studio** (`web/studio.py`, `web/static/studio.*`): a full desktop-style UI at `/`,
  laid out like the original MusicIP Mixer — Filters/Playlists tree, cascading
  Genres | Artists | Albums panes with live counts, a sortable/paged track table
  (Track / Title / Length / Artist / Album / Year / Status), album art + a playback
  transport, a right-click context menu (Create Mix, More/Less Like This, Select
  Artist/Album/Genre, Why this pick?), and a status bar. Dark and light themes.
  The previous single-column page is still served at `/classic`.
- Library browsing API: `/api/lib/stats`, `/api/lib/facets` (cascading), `/api/lib/tracks`
  (sort + page), `/api/lib/rows`, and `/api/art` (folder art, then embedded APIC/FLAC picture).
- Playlist folder support (`--playlists DIR`): browse the `.m3u`/`.m3u8` files already on
  disk, open one as a view (entries resolved back to library tracks; unresolvable entries
  are shown, not silently dropped), and **save a mix straight into that folder** via
  `POST /api/export/m3u_dir`. It is the app's only write path and cannot escape the folder.
- Mix length in **minutes** as well as tracks.

### Changed
- **`web/scanjob.py` heavy-stage interpreter routing** now three-way: ML venv set →
  reference path (`embed.py` under that venv); no ML venv, dev → standalone path
  (`embed_onnx.py` under the app's own interpreter, torch-free); no ML venv, frozen →
  honest refusal (scripts not bundled yet, Phase B). The old "no ML venv = import metadata
  only, skip analyze/embed" behavior is gone. The frozen-never-spawn-the-GUI-exe guard
  (audit finding D) is preserved. Verified: all four routing cases asserted against the
  real module (argv per stage), plus the observed end-to-end no-ML scan above.
- `style` is no longer clamped to 0–100. Measured against the live engine, the eligible pool
  is flat to ~400 while the ordering keeps changing, and only collapses past ~845 (where the
  seed's own artist is all that survives). The dial now runs 0–845; the old cap hid ~88% of it.

### Fixed
- **First-run wizard "+ Add folder" did nothing on an empty list** (`web/static/prefs.js`):
  the add-row handler used `collectFolders()`, which filters out empty entries, so clicking
  it while the single starter row was blank dropped that row and re-added one — a net no-op
  that made the wizard feel broken (no way to enter a folder, no feedback). Add-row now reads
  raw input values with empties preserved (`readFolderInputs()`); the button (renamed
  "+ Add another") reliably appends a row. Same fix applied to Preferences → Library.
  **Observed:** one-empty-row → click → two rows (1→2); browse-choose fills the field.
- **Rescan under a frozen (PyInstaller) build** (`web/scanjob.py`, audit finding D): the
  import stage resolved its interpreter as `ml_venv_python or sys.executable`. In a frozen
  build `sys.executable` is `Attune.exe`, not a Python interpreter (and `scan.py` isn't
  bundled), so with no ML venv configured it would silently relaunch the GUI instead of
  importing. Now frozen-aware: when frozen it uses the configured ML venv and, if none is
  set, refuses with an honest message rather than spawning the app exe as if it were python.
  Non-frozen dev behavior is unchanged.
- **Removing a duplicated track from the queue removed every copy** (`web/static/player.js`,
  audit finding E): `removeFromQueue` dropped all queue positions whose pool id matched, so
  a track queued twice lost both when you deleted one. It now removes only one occurrence
  per requested id and never the currently-playing entry.
- Export from the classic page dropped the engine's style/variety (and V2 weight) controls, so
  the exported playlist could differ from the mix shown on screen.

- Acoustic feature extractor (`features.py`): 79-dim descriptor
  (MFCC / chroma / spectral contrast / texture / tempo) via librosa.
- SQLite store (`db.py`): single-file catalog + feature vectors, WAL mode,
  schema-versioned.
- Scanner (`scan.py`): standalone `import-folder` (tag reading; ffprobe originally,
  mutagen since 2026-09-20, see above) and MusicIP
  `import-catalog`; incremental, parallel, resumable `analyze`.
- Mixing engine (`mixer.py`): seed → ranked playlist with **style** (0–100),
  **variety** (0–9), and artist-spacing knobs mirroring MusicIP; tolerant seed-path
  resolution (absolute/relative, separator- and case-insensitive).
- Validation harness (`validate.py`): overlap@K / recall@K / Spearman vs. captured
  MusicIP mixes (optional).
- MusicIP-interop tools (`tools/`): ground-truth capture + catalog parser via the
  `localhost:10002` API.
- Self-contained synthetic demo (`examples/make_demo_library.py`) — try the full
  pipeline with no copyrighted audio.
- Docs: architecture, validation method, MusicIP heritage; MIT license; legal notice.

### Known limitations
- Brute-force similarity (fine to ~10⁵ tracks; swap in an ANN index beyond that).
