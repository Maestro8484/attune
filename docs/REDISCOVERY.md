# Rediscovery: how Attune finds the music you forgot you had

A plain account of the method, what each part does, what is mine, what I borrowed and from whom, and the dates. Written by Joe Schmidt, 2026-12-23.

## What it is

Attune makes a playlist of songs that sound like one you pick, from the music files already on your own PC. The part I care about just as much is what I call rediscovery. Most of us have rated or loved hundreds of songs over the years and then never played them again, and a program that only ever hands back the closest and most familiar matches leaves all of them sitting there.

So Attune has three ways into a library that don't start from a song you already remember, and they are built to be used together:

1. **Rediscover.** The songs you rated 4 stars or more, or loved, and have not played in Attune in the last year, as a list you can browse and as a switch that holds every mix to those songs alone.
2. **Earfeel.** Five sensations measured from the sound itself (never from the genre tag), each with two ends you can ask for: Pulse (still to driving), Glow (somber to bright), Heat (cool to fiery), Voice (wordless to sung) and Grain (circuit to wood).
3. **Describe it.** Type what you want to hear, "calm instrumental piano" for example, and Attune lists the 100 songs in your library that sound most like the words.

Put together, that is a sound-alike mix held to the favorites you haven't played in a year, narrowed by a sensation such as fiery or wordless, and started (if you like) from a description when no title comes to mind. On my own library of about 21,000 songs, Rediscover lists 3,111 of them, and asking for the fiery end of Heat leaves 965 of those.

## How each part works

**The fingerprint.** A listening model (LAION's CLAP music model) turns each song into 512 numbers, and songs that sound alike end up with numbers that sit close together. A mix is the songs nearest your starting song, weighed along with the genre tags, the year, Earfeel and (where the library has it) which artists listeners tend to play together. [ENGINES.md](ENGINES.md) has the recipe and how it was chosen.

**Rediscover** is a plain rule. A song is in if you gave it 4 stars or more or marked it loved, and you have either never played it in Attune or last played it more than 365 days ago. Attune only knows about plays that happened in Attune, so a song you wore out in another player still counts as forgotten here.

**Earfeel.** The listening model was trained on sound and on words together, so a short description has a place in the same space the fingerprints live in. Each sensation has two descriptions, one for each end, and a song's score is how much nearer its fingerprint sits to one end than to the other, ranked against every other song in your own library from 0 to 100. Picking an end in **Only songs where** keeps a mix to the third of your library furthest that way, and in an auto-playlist each sensation is a number you can write a rule about ("Heat is at least 80").

**Describe it** uses the word half of the same model. What you type becomes a place in that space, and the list is the 100 songs nearest to it among whatever you have selected. The words are matched against how the songs sound and never against titles or tags, and nothing leaves the PC.

## What is mine

- The name Earfeel, the five sensation names, and the two words at the ends of each. I wanted these scores treated as sensations of their own, under names of my own, and never as a stand-in for genre. The names were settled on 2026-10-01 (Claude Code suggested the words and I picked them).
- The idea that Attune is about rediscovery as much as it is about songs that sound alike, which I set down on 2026-12-21. The three parts on this page came out of it: I asked what features would earn a new version number, picked these three from what Claude Code proposed, and had them built.
- The Rediscover switch as it stands here, with its line drawn at 4 stars or loved and a year without a play. The rule itself is an old one (see below).
- The combination described above: forgotten favorites, sound-alike mixing, named sensations as filters and a description as a way in, in one program that works on files you own and keeps everything on your PC.
- The listening. The tests that picked how a mix is made were sat with my own ears on my own library. The three parts on this page have not been through a listening test yet, and neither has the recipe a mix uses today ([ENGINES.md](ENGINES.md) says how that one was picked).
- The small trained file that reshapes a fingerprint before songs are compared (`sound_head.npz`). It was trained on my PC over my own library.

## What is borrowed

- **The listening model** is LAION's, with the design published under Apache-2.0 and the trained weights under CC0-1.0. Attune uses it as its makers trained it.
- **The way Earfeel is scored, and the ten descriptions behind it,** come from the Sonic Analysis provider of [Music Assistant](https://github.com/music-assistant/server) (Apache-2.0). Their five scores are danceability, valence, arousal, instrumentalness and acousticness. Mine use their descriptions word for word, under my own names and end words, with Voice turned around so that the sung end is the high one. They run theirs on a different listening model (Microsoft's) with an adjustment of their own, and Attune runs them on LAION's as they are, so the two will not give the same numbers.
- **What taught the small trained file** is which artists ListenBrainz listeners play together, which MetaBrainz publishes under CC0.
- **The idea of a mix that sounds like one song** is MusicIP Mixer's, and [MUSICIP_HERITAGE.md](MUSICIP_HERITAGE.md) says what Attune keeps from it.

[NOTICE.md](../NOTICE.md) is the full record of what is whose.

## Who else does parts of this

This was looked into on 2026-12-23, from each project's own page.

- **Searching a library by a description** is not new. [AudioMuse-AI](https://github.com/NeptuneHub/AudioMuse-AI), Music Assistant's Sonic Similarity plugin, [Familiar](https://github.com/seethroughlab/familiar) and [simil](https://github.com/horacio/simil) all do it.
- **Sound-alike mixes from your own files** are not new either: MusicIP Mixer years ago, and today Plex (with a Plex Pass), AudioMuse-AI, Music Assistant and Familiar.
- **Holding a mix to a rule** is not new. MusicIP Mixer could hold a mix to a saved filter, a rating one included (a bug report from 2010 shows a mix made with a filter named "Not low rating").
- **Bringing back music you used to play** has been done several ways. People have built "rated high and not played in a year" smart playlists by hand in iTunes and its descendants for a long time. Spotify's Repeat Rewind (2019) and YouTube Music's Forgotten favorites shelf (2022) bring back what you used to play, Roon's Daily Picks reaches back for albums you may have forgotten, and AudioMuse-AI describes itself as a tool to "rediscover forgotten songs".
- **Scores for how a song feels** exist in Music Assistant (above). Familiar comes nearest to Attune of anything I found: it runs on your own files, searches by description with the same family of listening model, finds similar tracks, has a mood grid (energy against happy or sad), and can filter by danceability, energy, favorites and play history.

What I did not find is one program that does it the way described here: a sound-alike mix held, with one switch, to your own rated favorites that you haven't played in a year, with named two-ended sensations as filters. I could not tell from Familiar's page whether its filters can be put together to do the same. That is all I'm claiming, along with the Earfeel names. If you know of one that did it earlier, please open an issue on the project page and I'll add it here.

## Dates

| Date | What happened |
|---|---|
| 2026-09-22 | Attune 0.1.0, the first public version |
| 2026-10-01 | Earfeel named, with its five sensations and their ends |
| 2026-10-02 | Attune 0.2.0: the trained listening model, and Earfeel comes with the program as columns you can turn on |
| 2026-12-21 | I set down that Attune is about rediscovery as much as songs that sound alike |
| 2026-12-22 | Attune 0.2.6 |
| 2026-12-22 | Rediscover, Earfeel as filters and Describe it are built. They go public on GitHub with the next update of the code, and come in 0.3.0, the version after 0.2.6 |
| 2026-12-23 | This page |

Version dates are the ones GitHub shows. [CHANGELOG.md](../CHANGELOG.md) has every version in between.

## If you build on it

Please say where it came from. The project page on GitHub has a citation button, which reads [CITATION.cff](../CITATION.cff). The terms the code is offered under are in [LICENSE](../LICENSE).
