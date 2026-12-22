/* The menu bar across the top of the window: File, Edit, View, Controls, Tools, Help.
   Asked for 2026-12-21, with a picture of MusicBee's top row: "make the Attune app look
   and feel like a standard windows application with the same file, edit, view, controls,
   preferences ... like the musicbee application", then "and help". TODO.md row 95.

   It is a second way to reach what the window already does, never a new thing to do:
   every item calls the function, or presses the button, that its place in the window
   already calls (songAct for a song, the side column's own menu items, the buttons of the
   bars). The two exceptions are in Help and File: the project's two pages on the web and
   Exit, which had no button to press.

   Drawn in the page, not as pywebview's own window menu (which Windows does support):
   in the page it also shows in a browser on the home network, follows the theme, greys an
   item with the reason on hover, and shows each keyboard shortcut.

   One menu system: an item is the {label, fn, off, pc, tip} the side column's menus use,
   tidied by menuShown() and drawn by menuHtml() in studio.js, in the same .ctxmenu box.
   Here an item also has an `id`, `why` (the reason it cannot be used now: it is shown
   greyed and says so on hover), `keys` (its shortcut), `check` (a tick), `items` (a
   submenu), and `routes`: the server routes it needs, by name. A `pc` item is left out
   on a home-network browser by the same menuShown() rule, and tests/test_menu_bar.py
   walks every item against web/lanaccess.py so the two can never disagree.

   Keys, the Windows way (and the W3C menubar pattern): Alt or F10 goes to the bar, Alt
   with a menu's first letter opens it, the arrows move, Enter picks, Escape steps back
   out, a letter jumps to the item that starts with it. */
'use strict';

const MenuBar = (() => {
  const PAGES = {
    project: 'https://github.com/Maestro8484/attune',
    releases: 'https://github.com/Maestro8484/attune/releases',
  };
  let version = '';

  // On this PC the page opens in the PC's own browser (a link inside the program's window
  // can land nowhere); on another computer the browser it is already in opens it.
  function openPage(which) {
    if (REMOTE) { window.open(PAGES[which], '_blank', 'noopener'); return null; }
    return jpost('/api/help/open', { page: which });
  }

  /* ---------------------------------------------------------------- the tree
     Built afresh each time a menu opens, so every tick, name and greyed item is as the
     window stands at that moment. */
  function tree() {
    const sel = firstSelected();
    const ids = selectedIds();
    const row = sel == null ? {} : (S.rows.find(r => r.i === sel) || {});
    const on = { i: sel, row, ids };
    const noSong = sel == null && 'Select a song in the list first';
    const noSteer = noSong || (S.seed == null && 'Make a mix first: this steers the mix you have');
    const noTwo = ids.length < 2 && 'Select two or more songs in the list first';
    const noList = $('listTools').hidden && 'Open a mix, the queue or a playlist first';
    const noFolder = $('lSaveNew').disabled && 'No playlist folder is set: Preferences, Playlists and export';
    const plexOn = !!(S.stats && S.stats.plex);
    const noPlex = !plexOn && 'Plex is not set up: Preferences, Plex';
    const playing = Player.currentPool() >= 0;
    const queued = Player.q.filter(i => i >= 0).length;
    const near = () => { const r = $('tableWrap').getBoundingClientRect(); return [r.left + 60, r.top + 40]; };
    const act = a => () => songAct(a, on, ...near());
    const press = id => () => $(id).click();
    const lit = id => $(id).classList.contains('on');
    const body = c => document.body.classList.contains(c);
    const prefs = tab => () => sidePrefsTab(tab);
    const PREFS = ['post_settings'];

    const rating = row.rating || 0;
    const stars = [0, 1, 2, 3, 4, 5].map(n => ({
      id: 'edit.rate.' + n, keys: String(n), check: sel != null && rating === n,
      label: n ? `${n} star${n === 1 ? '' : 's'}` : 'No stars',
      tip: n ? `Give the selected song ${n} star${n === 1 ? '' : 's'}. It is written into the song file too`
             : 'Take the stars off the selected song',
      fn: () => rateTrack(sel, n), routes: ['userdata.rate'],
    }));

    const cols = COLS.filter(c => c.id !== 'pos' && c.id !== 'fit').map(c => ({
      id: 'view.col.' + c.id, label: c.label, check: visCols.has(c.id),
      why: visCols.has(c.id) && visCols.size <= 2 && 'Two columns always stay',
      tip: `Show or hide the ${c.label} column in the song list`,
      fn: () => toggleCol(c.id), routes: c.id === 'track' ? ['studio.lib_rows'] : [],
    }));

    const smart = Object.keys(SMART_LABELS).map(v => ({
      id: 'view.smart.' + v, label: SMART_LABELS[v], check: S.view === 'library' && S.smart === v,
      tip: `Show the ${SMART_LABELS[v]} songs of your library`,
      fn: () => loadSmart(v), routes: ['studio.lib_tracks'],
    }));
    const failed = $('tree').querySelector('[data-view="failures"]');
    if (failed && !failed.hidden) smart.push({
      id: 'view.smart.failures', label: 'Not Mixable', pc: true, check: S.view === 'failures',
      tip: 'Songs analysis could not finish, so they are in no mix', fn: showFailures,
      routes: ['studio.lib_failures'],
    });

    const [foldAll, openAll] = sideMenuFor(null);     // the side column's own two items
    const noRecipe = ($('recipeControls').hidden && "Recipes belong to Attune's own engine")
      || ($('recipeActions').hidden && 'Choose one of your recipes in the top bar first');
    const repeat = !lit('tRep') ? 'off' : /1/.test($('tRep').textContent) ? 'this song' : 'the whole list';
    const vol = +$('tVol').value;
    const volume = d => () => {
      const v = $('tVol');
      v.value = Math.max(0, Math.min(1, +v.value + d)).toFixed(2);
      v.dispatchEvent(new Event('input'));            // the slider's own handler takes it
      toast(`Volume ${Math.round(v.value * 100)}%`);
    };
    const removeWords = removeHereWords();

    return [
      { id: 'file', label: 'File', items: [
        { id: 'file.mix', label: 'New mix from the selected song', keys: 'Ctrl+M', why: noSong,
          tip: 'Make a mix that sounds like the selected song. The same as Create Mix',
          fn: () => doMix(firstSelected()), routes: ['mix'] },
        { id: 'file.genius', label: 'Genius mix', keys: 'Ctrl+G',
          why: $('btnGenius').disabled && 'Genius is already picking',
          tip: 'Nothing to select: Genius picks the song itself, makes a mix from it and starts playing',
          fn: geniusMix, routes: ['recipes.r_genius_seed', 'mix'] },
        { id: 'file.blend', label: 'Blend the selected songs', why: noTwo,
          tip: 'One mix that sounds like all the selected songs together',
          fn: act('blend'), routes: ['mix_blend'] },
        { id: 'file.adventure', label: 'Adventure between two selected songs',
          why: ids.length !== 2 && 'Select exactly two songs in the list first: the start and the destination',
          tip: 'A list that walks from one selected song to the other, a step at a time',
          fn: act('adventure'), routes: ['mix_adventure'] },
        '-',
        { id: 'file.newauto', label: 'New auto-playlist…',
          tip: 'A playlist made from rules (rating, genre, year) that keeps itself up to date',
          fn: () => Smart.openEditor(null), routes: ['smartlists.sl_save'] },
        { id: 'file.newcoll', label: 'New collection from what is on screen…',
          tip: 'Save the songs on screen, or the selected ones, as a named set a mix can be drawn from',
          fn: saveCollectionFromScreen, routes: ['collections.c_save'] },
        '-',
        { id: 'file.saveas', label: 'Save this list as a new playlist…', why: noList || noFolder,
          tip: 'Save the list on screen, in this order, as a new playlist file',
          fn: () => { if ($('saveNewBox').hidden) openSaveNew(); }, routes: ['studio.export_m3u_dir'] },
        { id: 'file.save', label: 'Save this order',
          why: $('lSave').hidden && 'Nothing to save: an opened playlist saves itself as you change it. This is for after a sort',
          tip: 'Write the order on screen back into the playlist you opened',
          fn: () => saveInPlace(), routes: ['studio.export_m3u_dir', 'plexlists.plex_order'] },
        '-',
        { id: 'file.plex', label: 'Send this list to Plex', why: noList || noPlex,
          tip: 'Make this list, in this order, a playlist on your Plex server',
          fn: sendPlexNow, routes: ['export_plex'] },
        { id: 'file.usb', label: 'Copy this list to a USB stick or folder…', pc: true, why: noList,
          tip: 'Copy the song files themselves, in this order, to a folder or USB stick for the car',
          fn: sendUsbNow, routes: ['exportjob.copy_start'] },
        { id: 'file.export', label: 'Export…',
          tip: 'Download a playlist file, save it to the playlist folder, choose how paths are written. It takes the selected songs, or the whole list',
          fn: () => { if ($('exportPanel').hidden) $('btnExport').click(); }, routes: ['export_m3u'] },
        '-',
        { id: 'file.reveal', label: "Open the selected song's file location", pc: true, why: noSong,
          tip: 'Show the song file in File Explorer', fn: act('reveal'), routes: ['userdata.reveal'] },
        { id: 'file.plfolder', label: 'Open the playlist folder', pc: true, why: noFolder,
          tip: 'Show the folder your playlists are saved in, in File Explorer',
          fn: () => sideOpenLocation('playlists', ''), routes: ['studio.open_location'] },
        '-',
        // only where Attune runs in its own window; a browser tab is closed by the browser
        window.ATTUNE_SHELL && { id: 'file.exit', label: 'Exit', pc: true,
          tip: 'Close Attune. The same as the X at the top right of the window',
          fn: () => jpost('/api/window/close', {}), routes: ['window_close'] },
      ] },

      { id: 'edit', label: 'Edit', items: [
        { id: 'edit.undo', label: History.canUndo ? `Undo: ${History.undoLabel}` : 'Undo', keys: 'Ctrl+Z',
          why: !History.canUndo && 'Nothing to undo',
          tip: 'Take back the last change to a mix, the queue, a rating, a heart or tags',
          fn: () => History.undo() },
        { id: 'edit.redo', label: History.canRedo ? `Redo: ${History.redoLabel}` : 'Redo', keys: 'Ctrl+Y',
          why: !History.canRedo && 'Nothing to redo',
          tip: 'Do again the change Undo just took back', fn: () => History.redo() },
        '-',
        { id: 'edit.selectall', label: 'Select all', keys: 'Ctrl+A',
          why: !S.rows.length && 'There are no songs in the list on screen',
          tip: 'Select every song in the list on screen', fn: selectAllRows },
        { id: 'edit.find', label: 'Find…', keys: '/',
          tip: 'Search the whole library by title, artist, album or genre',
          fn: () => { if (document.body.classList.contains('mini')) Prefs.toggleMini(false); $('q').focus(); $('q').select(); },
          routes: ['studio.lib_tracks'] },
        '-',
        { id: 'edit.tags', label: 'Edit tags…', keys: 'F2', why: noSong,
          tip: "Change the selected song's title, artist, album, cover and the rest, in the file itself",
          fn: act('tags'), routes: ['userdata.get_tags', 'userdata.set_tags'] },
        { id: 'edit.rate', label: 'Rate', why: noSong,
          tip: 'Give the selected song stars. Keys 0 to 5 do the same', items: stars },
        { id: 'edit.love', label: row.loved ? 'Take the heart off' : 'Love', why: noSong,
          tip: 'Mark the selected song with the heart, or take it off. Loved songs are a smart view',
          fn: act('love'), routes: ['userdata.loved'] },
        { id: 'edit.copy', label: 'Copy artist and title', why: noSong,
          tip: 'Copy the artist and title of the selected song, to paste somewhere else', fn: act('copy') },
        '-',
        { id: 'edit.more', label: 'More like this', why: noSteer,
          tip: 'Steer the mix toward the selected song', fn: act('more'), routes: ['refine'] },
        { id: 'edit.less', label: 'Less like this', why: noSteer,
          tip: 'Steer the mix away from the selected song', fn: act('less'), routes: ['refine'] },
        { id: 'edit.moreartist', label: 'More like this artist', why: noSteer,
          tip: "Steer the mix toward the selected song's artist", fn: act('moreartist'), routes: ['refine'] },
        { id: 'edit.lessartist', label: 'Less like this artist', why: noSteer,
          tip: "Steer the mix away from the selected song's artist", fn: act('lessartist'), routes: ['refine'] },
        { id: 'edit.block', label: 'Block this artist', why: noSteer,
          tip: "Keep the selected song's artist out of the mix. The chip over the list undoes it",
          fn: act('dropartist'), routes: ['refine'] },
        { id: 'edit.remove', label: removeWords || 'Remove from this list', keys: 'Del',
          why: (!removeWords && 'Only in a mix, the queue or a Plex playlist you can change') || noSong,
          tip: 'Take the selected songs out of the list on screen. The songs stay in your library',
          fn: removeSelectedHere, routes: ['refine', 'plexlists.plex_remove'] },
        '-',
        { id: 'edit.unlib', label: 'Remove from the library…', pc: true, why: noSong,
          tip: "Take the selected songs out of Attune's library. The song files are not touched",
          fn: act('delete'), routes: ['userdata.delete'] },
        '-',
        { id: 'edit.prefs', label: 'Preferences…', keys: 'Ctrl+,', pc: true,
          tip: 'Every setting: music folders, playlists, Plex, mixing, playback, appearance, home network',
          fn: () => Prefs.open(), routes: PREFS },
      ] },

      { id: 'view', label: 'View', items: [
        { id: 'view.library', label: 'Library', check: S.view === 'library' && !S.smart && S.folder == null,
          tip: 'Every song in your library',
          fn: () => { S.smart = ''; S.folder = null; return loadLibrary(true); }, routes: ['studio.lib_tracks'] },
        { id: 'view.nowplaying', label: 'Now Playing', check: S.view === 'nowplaying',
          tip: 'The queue: what has played, what is playing, what is next',
          fn: showNowPlaying, routes: ['studio.lib_rows'] },
        { id: 'view.mix', label: 'Mix', check: S.view === 'mix',
          tip: 'The last mix you made', fn: showMix, routes: ['studio.lib_rows'] },
        { id: 'view.magic', label: 'Show the magic', keys: 'T', check: S.view === 'magic',
          tip: 'Everything Attune did to make the list on screen, in words and pictures. T opens it from a mix',
          fn: showMagic },
        { id: 'view.smart', label: 'Smart views', tip: 'Ready-made views of your library', items: smart },
        '-',
        { id: 'view.list', label: 'Library as a list', check: S.viewMode !== 'grid',
          tip: 'Show the library as a list of songs', fn: () => setViewMode('list'), routes: ['studio.lib_tracks'] },
        { id: 'view.grid', label: 'Library as album covers', check: S.viewMode === 'grid',
          tip: 'Show the library as album covers', fn: () => setViewMode('grid'), routes: ['studio.lib_albums'] },
        { id: 'view.mixlist', label: 'Mix as a list', check: lit('mixViewList'),
          why: $('mixViewList').hidden && 'Only for a mix that carries its account: open a mix first',
          tip: 'The mix as a table of songs', fn: press('mixViewList') },
        { id: 'view.mixarc', label: 'Mix as an arc', check: lit('mixViewArc'),
          why: $('mixViewArc').hidden && 'Only for a mix that carries its account: open a mix first',
          tip: 'How loud each song is along the mix, and how closely each hands off to the next',
          fn: press('mixViewArc') },
        '-',
        { id: 'view.columns', label: 'Columns', tip: 'Which columns the song list shows. A right-click on the column headers does the same', items: cols },
        { id: 'view.facets', label: 'Genre, artist and album boxes', check: !body('facetsShut'),
          why: S.view !== 'library' && 'Only in the Library',
          tip: 'Show or hide the three boxes over the Library that narrow it by genre, artist and album',
          fn: () => setFacetsOpen(body('facetsShut')), routes: ['studio.lib_facets'] },
        { id: 'view.rail', label: 'Track Info panel', check: !body('norail'),
          tip: "Show or hide the panel on the right with the playing song's cover and details",
          fn: press('btnRail') },
        { id: 'view.folders', label: 'Folders in the side column', check: !$('folderTree').hidden,
          tip: 'Show or hide your music folders as a tree in the side column',
          fn: toggleFolderPane, routes: ['studio.lib_folders'] },
        { id: 'view.smartfold', label: 'Smart views in the side column', check: !body('smartShut'),
          tip: 'Show or hide the smart views in the side column', fn: press('smartHead') },
        { id: 'view.foldall', ...foldAll, why: foldAll && foldAll.off && 'Every list is already folded shut',
          tip: 'Fold shut Auto-Playlists, Collections, Playlists and On Plex in the side column' },
        { id: 'view.openall', ...openAll, why: openAll && openAll.off && 'Every list is already open',
          tip: 'Open every folded list in the side column' },
        { id: 'view.hidemissing', label: 'Hide songs whose file is missing', check: $('hideMissing').checked,
          tip: 'Leave songs whose file cannot be found out of the lists. They stay in the library',
          fn: press('hideMissing') },
        '-',
        { id: 'view.options', label: 'Mix options…',
          tip: 'How a new mix is picked: the dials, Radio, what it may draw from, the filter, recipes',
          fn: () => { if ($('optionsPanel').hidden) $('btnOptions').click(); } },
        { id: 'view.mini', label: 'Mini player', keys: 'Ctrl+Shift+M', check: body('mini'),
          tip: 'Shrink the window to the playing song and its buttons, or bring the full window back',
          fn: () => Prefs.toggleMini() },
      ] },

      { id: 'controls', label: 'Controls', items: [
        { id: 'ctl.play', label: 'Play / Pause', keys: 'Space', tip: 'Play, or pause, the song in the player',
          fn: () => Player.togglePlay(), routes: ['audio'] },
        { id: 'ctl.stop', label: 'Stop', keys: 'V', tip: 'Stop, and go back to the start of the song',
          fn: () => Player.stop() },
        { id: 'ctl.prev', label: 'Previous', keys: 'Z',
          tip: 'Previous song. More than 3 seconds into a song, it starts that song again',
          fn: () => Player.prev(), routes: ['audio'] },
        { id: 'ctl.next', label: 'Next', keys: 'B', tip: 'Go to the next song in the queue', fn: () => Player.next(), routes: ['audio'] },
        '-',
        { id: 'ctl.playsong', label: 'Play the selected song', why: noSong,
          tip: 'Play the selected song now', fn: act('play'), routes: ['audio'] },
        { id: 'ctl.playnext', label: 'Play next', why: noSong,
          tip: 'Put the selected songs straight after the one playing', fn: act('playnext') },
        { id: 'ctl.queue', label: 'Add to queue', keys: 'Q', why: noSong,
          tip: 'Put the selected songs at the end of the queue', fn: act('queue') },
        { id: 'ctl.playlist', label: 'Play this list from the top', why: noList,
          tip: 'Play the list on screen from its first song, in this order', fn: listPlay, routes: ['audio'] },
        { id: 'ctl.mixfrom', label: 'New mix from the playing song', why: !playing && 'Nothing is playing',
          tip: 'Make a mix that sounds like the song playing now', fn: press('tiMixFrom'), routes: ['mix'] },
        '-',
        { id: 'ctl.shuffle', label: 'Shuffle', keys: 'S', check: lit('tShuf'),
          tip: 'Play the list in a random order', fn: () => Player.toggleShuffle() },
        { id: 'ctl.repeat', label: `Repeat: ${repeat}`, keys: 'R', check: lit('tRep'),
          tip: 'Steps through off, the whole list, this one song', fn: () => Player.cycleRepeat() },
        { id: 'ctl.autodj', label: 'Auto-DJ', keys: 'D', check: lit('tDj'),
          tip: 'When the list runs low, add more songs that sound like it, so the music never stops',
          fn: () => Player.toggleAutoDj(), routes: ['radio_next'] },
        { id: 'ctl.radio', label: 'Radio', keys: 'J', check: lit('tRadio'),
          tip: 'An endless mix that keeps growing from the song playing now. Its settings are in Mix options',
          fn: () => Player.toggleRadio(), routes: ['radio_next'] },
        '-',
        { id: 'ctl.volup', label: 'Volume up', why: vol >= 1 && 'Already at full volume',
          tip: `Louder by a tenth. Now ${Math.round(vol * 100)}%`, fn: volume(0.1) },
        { id: 'ctl.voldown', label: 'Volume down', why: vol <= 0 && 'Already silent',
          tip: `Quieter by a tenth. Now ${Math.round(vol * 100)}%`, fn: volume(-0.1) },
        { id: 'ctl.eq', label: 'Equalizer…', keys: 'E', check: !$('eqPanel').hidden,
          tip: 'The equalizer, even volume between songs, and crossfade', fn: () => Player.toggleEqPanel() },
        '-',
        { id: 'ctl.qshuffle', label: 'Shuffle the queue', why: queued < 2 && 'Fewer than two songs are queued',
          tip: 'Put what is still to come in a random order, once', fn: press('qShuffle') },
        { id: 'ctl.qclear', label: 'Clear the queue', why: !queued && 'The queue is empty',
          tip: 'Empty the queue. Undo brings it back', fn: press('qClear') },
      ] },

      { id: 'tools', label: 'Tools', items: [
        { id: 'tools.scan', label: 'Music folders and rescan…', pc: true,
          tip: 'Where Attune looks for your music, and the button that scans for new songs',
          fn: prefs('library'), routes: ['scanjob.scan_start'] },
        { id: 'tools.reload', label: 'Read the library again', pc: true,
          why: $('reloadNow').disabled && 'The library is being read right now',
          tip: 'Load the library afresh, so songs a scan added show up',
          fn: startReload, routes: ['libreload.reload_start'] },
        { id: 'tools.verify', label: "Check every song's file is still there", pc: true,
          why: $('btnVerify').disabled && 'A check is already running',
          tip: 'Look for every song file on disk and list the missing ones. Reads only; nothing is moved or removed',
          fn: () => { loadSmart('missing'); return startVerify(); }, routes: ['libverify.verify_start'] },
        { id: 'tools.locate', label: "Locate the selected song's file…", pc: true, why: noSong,
          tip: 'Point Attune at where a moved or renamed song file is now',
          fn: act('locate'), routes: ['libverify.relink'] },
        { id: 'tools.ratings', label: 'Star ratings and sound fingerprints…', pc: true,
          tip: 'Read the star ratings other players wrote into your files, and renew sound fingerprints when a library needs it',
          fn: prefs('library'), routes: ['userdata.ratings_import', 'scanjob.fingerprints_renew'] },
        '-',
        { id: 'tools.recipe', label: 'Recipes', tip: 'Named settings of the mix dials, chosen from the list in the top bar', items: [
          { id: 'tools.recipe.save', label: 'Save the dials as a recipe…',
            why: $('recipeControls').hidden && "Recipes belong to Attune's own engine",
            tip: 'Save the mix dials as they are now under a name of your choosing',
            fn: press('btnRecipeSave'), routes: ['recipes.r_save'] },
          { id: 'tools.recipe.update', label: 'Update the chosen recipe', why: noRecipe,
            tip: 'Overwrite the chosen recipe with the dials as they are now',
            fn: press('btnRecipeUpdate'), routes: ['recipes.r_save'] },
          { id: 'tools.recipe.rename', label: 'Rename the chosen recipe…', why: noRecipe,
            tip: 'Give the chosen recipe a new name',
            fn: press('btnRecipeRename'), routes: ['recipes.r_save', 'recipes.r_delete'] },
          { id: 'tools.recipe.default', label: 'Make the chosen recipe the default', pc: true, why: noRecipe,
            tip: 'Genius and every new mix start from it',
            fn: press('btnRecipeSetDefault'), routes: PREFS },
          { id: 'tools.recipe.delete', label: 'Delete the chosen recipe…', why: noRecipe,
            tip: 'Delete the chosen recipe. The dials stay as they are',
            fn: press('btnRecipeDelete'), routes: ['recipes.r_delete'] },
        ] },
        { id: 'tools.clearfilter', label: 'Clear the mix filter', why: $('mfClear').hidden && 'No mix filter is set',
          tip: 'Remove the filter, so any song may be picked for a mix again', fn: press('mfClear') },
        { id: 'tools.fullib', label: 'Mix from the full library', why: !curCollection && 'Mixes already draw from the full library',
          tip: 'Stop drawing mixes from one collection only', fn: () => selectCollection('') },
        '-',
        { id: 'tools.plexrefresh', label: 'Refresh the Plex playlists', why: noPlex,
          tip: 'Ask your Plex server for its playlists again', fn: loadPlexLists, routes: ['plexlists.plex_lists'] },
        { id: 'tools.plexmirror', label: 'Mirror a folder to a Plex playlist…', pc: true,
          tip: 'Keep a folder of music files, a car USB stick say, matched onto one Plex playlist. It is at the foot of the Export box',
          fn: () => { if ($('exportPanel').hidden) $('btnExport').click(); const b = $('btnPsCheck'); if (b) b.scrollIntoView({ block: 'center' }); },
          routes: ['plexsyncjob.ps_preview'] },
        { id: 'tools.plexsetup', label: 'Plex setup…', pc: true,
          tip: "Your Plex server's address and key, and the library on it", fn: prefs('plex'), routes: PREFS },
        '-',
        { id: 'tools.playlists', label: 'Playlist folder and export settings…', pc: true,
          tip: 'Where playlists are saved, how they are named, and how song locations are written in them',
          fn: prefs('playlists'), routes: PREFS },
        { id: 'tools.network', label: 'Home network…', pc: true,
          tip: 'Let other computers on your home network open Attune in a browser',
          fn: prefs('network'), routes: PREFS },
        { id: 'tools.places', label: 'Where things are kept…', pc: true,
          tip: 'Every folder and file Attune keeps something in, each with an Open button',
          fn: prefs('places'), routes: ['places.places_list'] },
      ] },

      { id: 'help', label: 'Help', items: [
        { id: 'help.web', label: 'Attune on the web',
          tip: "Attune's page: what it does, with pictures, and how to use it. Opens in your browser",
          fn: () => openPage('project'), routes: REMOTE ? [] : ['help_open'] },
        { id: 'help.new', label: "What's new in each version",
          tip: 'The list of versions, what each one changed, and the newest download. Opens in your browser',
          fn: () => openPage('releases'), routes: REMOTE ? [] : ['help_open'] },
        { id: 'help.plexkey', label: 'Where to find your Plex key', pc: true,
          tip: "Plex's own page on finding the key that Preferences, Plex asks for. Opens in your browser",
          fn: () => jpost('/api/help/plex-key', {}), routes: ['help_plex_key'] },
        '-',
        { id: 'help.logs', label: 'Read the log files', pc: true,
          tip: 'What a scan said while it ran, for when one stops or skips songs',
          fn: showDiagnostics, routes: ['applog.diag_logs'] },
        '-',
        { id: 'help.about', label: version ? `About: Attune ${version}` : 'About Attune',
          why: !version && 'The version is not known yet',
          tip: 'The version of Attune you are running. Click to copy it, for a bug report',
          fn: () => copyText('Attune ' + version) },
      ] },
    ];
  }

  /* One level made ready to draw: the reason an item cannot be used becomes its greyed
     state and its hover text, then what does not apply here is left out. A submenu with
     nothing left in it goes too. */
  function ready(items, remote = REMOTE) {
    const done = items.map(it => {
      if (!it || it === '-') return it;
      const out = { ...it, off: !!it.why, tip: it.why || it.tip };
      if (it.items) { out.items = ready(it.items, remote); if (!out.items.length) return null; }
      return out;
    });
    return menuShown(done, remote);
  }

  /* ---------------------------------------------------------------- drawing and keys */
  let bar = null, tops = [], cur = -1, keysOn = false, back = null, subTimer = 0, altArmed = false;
  const levels = [];                       // the open boxes: the menu, then a submenu

  const deepest = () => levels[levels.length - 1];
  const lis = l => [...l.ul.querySelectorAll(':scope > li[data-k]')];
  const marked = l => l.ul.querySelector(':scope > li.kb');
  const depthOf = li => levels.findIndex(l => l.ul === li.parentNode);
  const itemOf = li => { const l = levels[depthOf(li)]; return l && l.items[+li.dataset.k]; };

  function hideOthers() {
    $('ctx').hidden = true; $('colMenu').hidden = true; $('why').hidden = true;
    closeSideMenu();
  }
  function closeFrom(n) {
    clearTimeout(subTimer);
    while (levels.length > n) {
      const l = levels.pop();
      l.ul.remove();
      if (l.from) { l.from.classList.remove('opened'); l.from.removeAttribute('aria-expanded'); }
    }
  }
  function closeAll() {
    closeFrom(0);
    if (cur >= 0) { tops[cur].classList.remove('open'); tops[cur].setAttribute('aria-expanded', 'false'); }
    cur = -1; bar.classList.remove('menuopen');
  }
  // the bar goes quiet: no menu, no underlined letters, the keys back where they were
  function leave(keepFocus) {
    closeAll();
    keysOn = false; bar.classList.remove('keys');
    const was = back; back = null;
    if (bar.contains(document.activeElement)) {
      document.activeElement.blur();
      if (!keepFocus && was && was.isConnected && was !== document.body) was.focus({ preventScroll: true });
    }
  }
  function mark(l, li) {
    lis(l).forEach(x => x.classList.remove('kb'));
    if (li) { li.classList.add('kb'); li.scrollIntoView({ block: 'nearest' }); }
  }
  function step(d) {
    const l = deepest(); if (!l) return;
    const all = lis(l); if (!all.length) return;
    const at = all.indexOf(marked(l));
    mark(l, all[at < 0 ? (d > 0 ? 0 : all.length - 1) : (at + d + all.length) % all.length]);
  }
  function addLevel(items, x, y, from) {
    const ul = document.createElement('ul');
    ul.className = 'ctxmenu mbmenu'; ul.setAttribute('role', 'menu');
    ul.innerHTML = menuHtml(items, true);
    bar.appendChild(ul);
    placeFloating(ul, x, y, 0);
    levels.push({ ul, items, from });
    return ul;
  }
  function holdFocus(b) {
    if (document.activeElement === b) return;
    if (!bar.contains(document.activeElement)) back = document.activeElement;
    b.focus({ preventScroll: true });
  }
  function openTop(k, pick) {
    closeAll(); hideOthers();
    k = (k + tops.length) % tops.length;
    const b = tops[k];
    const def = tree().find(m => m.id === b.dataset.m);
    const items = def ? ready(def.items) : [];
    cur = k; b.classList.add('open'); b.setAttribute('aria-expanded', 'true');
    bar.classList.add('menuopen');           // tips.js: a menu's name is quiet while one is open
    holdFocus(b);
    if (!items.length) return;
    const r = b.getBoundingClientRect();
    addLevel(items, r.left, r.bottom, null);
    if (pick) step(pick === 'last' ? -1 : 1);
  }
  function openSub(li, pick) {
    const d = depthOf(li); if (d < 0) return;
    const it = levels[d].items[+li.dataset.k];
    if (levels[d + 1] && levels[d + 1].from === li) { if (pick) step(1); return; }
    closeFrom(d + 1);
    if (!it || !it.items || it.off) return;
    const r = li.getBoundingClientRect();
    const ul = addLevel(it.items, r.right - 3, r.top - 5, li);
    // no room on the right: open on the left of the menu it came from
    if (r.right - 3 + ul.offsetWidth > innerWidth)
      ul.style.left = Math.max(0, li.parentNode.getBoundingClientRect().left - ul.offsetWidth + 3) + 'px';
    li.classList.add('opened'); li.setAttribute('aria-expanded', 'true');
    if (pick) step(1);
  }
  function run(li, byKeys) {
    const it = itemOf(li);
    if (!it || it.off) return;
    if (it.items) { openSub(li, byKeys); return; }
    leave();
    // after this click has finished, so the window's own "click elsewhere closes it"
    // handlers do not shut what the item is about to open (as the side menus do)
    setTimeout(async () => {
      try { await it.fn(); } catch (e) { toast(e.message, true); }
    }, 0);
  }
  function toKeys() {
    if (keysOn || cur >= 0) { leave(); return; }
    hideOthers();
    keysOn = true; bar.classList.add('keys');
    holdFocus(tops[0]);
  }
  const modalUp = () => !!document.querySelector('.modalwrap:not([hidden])');
  const letterOf = b => (b.querySelector('u') ? b.querySelector('u').textContent : b.textContent.trim()[0]).toLowerCase();

  function onKey(e) {
    e.stopPropagation();                 // nothing typed in the bar reaches the player's keys
    if (e.altKey || e.ctrlKey || e.metaKey) return;
    const k = e.key, n = tops.length;
    if (!levels.length) {
      const at = Math.max(0, cur >= 0 ? cur : tops.indexOf(document.activeElement));
      if (k === 'ArrowRight') { closeAll(); holdFocus(tops[(at + 1) % n]); }
      else if (k === 'ArrowLeft') { closeAll(); holdFocus(tops[(at - 1 + n) % n]); }
      else if (k === 'ArrowDown' || k === 'Enter' || k === ' ') openTop(at, 'first');
      else if (k === 'ArrowUp') openTop(at, 'last');
      else if (k === 'Escape') leave();
      else if (k === 'Tab') { leave(true); return; }
      else if (k.length === 1) {
        const to = tops.findIndex(b => letterOf(b) === k.toLowerCase());
        if (to < 0) return;
        openTop(to, 'first');
      }
      else return;
      e.preventDefault();
      return;
    }
    const l = deepest(), m = marked(l), all = lis(l);
    if (k === 'ArrowDown') step(1);
    else if (k === 'ArrowUp') step(-1);
    else if (k === 'Home') mark(l, all[0]);
    else if (k === 'End') mark(l, all[all.length - 1]);
    else if (k === 'ArrowRight') {
      if (m && m.classList.contains('sub') && !m.classList.contains('off')) openSub(m, true);
      else openTop(cur + 1, 'first');
    }
    else if (k === 'ArrowLeft') {
      if (levels.length > 1) closeFrom(levels.length - 1);
      else openTop(cur - 1, 'first');
    }
    else if (k === 'Enter' || k === ' ') { if (m) run(m, true); }
    else if (k === 'Escape') {
      if (levels.length > 1) closeFrom(levels.length - 1);
      else { const c = cur; closeAll(); keysOn = true; bar.classList.add('keys'); holdFocus(tops[c]); }
    }
    else if (k === 'Tab') { leave(true); return; }
    else if (k.length === 1) {
      // a letter: the one live item that starts with it is picked; several are stepped through
      const hits = all.filter(li => !li.classList.contains('off')
        && (li.textContent.trim()[0] || '').toLowerCase() === k.toLowerCase());
      if (!hits.length) return;
      if (hits.length === 1) run(hits[0], true);
      else mark(l, hits[(hits.indexOf(m) + 1) % hits.length]);
    }
    else return;
    e.preventDefault();
  }

  function init() {
    bar = $('menubar'); if (!bar) return;
    tops = [...bar.querySelectorAll(':scope > button[data-m]')];

    bar.addEventListener('mousedown', e => {
      e.preventDefault();                // the keys stay with the bar while a menu is open
      if (e.button !== 0) return;
      const b = e.target.closest('button[data-m]'); if (!b) return;
      const k = tops.indexOf(b);
      if (cur === k) leave(); else openTop(k, null);
    });
    bar.addEventListener('mouseover', e => {
      const b = e.target.closest('button[data-m]');
      if (b && cur >= 0 && tops.indexOf(b) !== cur) openTop(tops.indexOf(b), null);
    });
    bar.addEventListener('mousemove', e => {
      const li = e.target.closest('li[data-k]'); if (!li) return;
      const d = depthOf(li); if (d < 0 || li.classList.contains('kb')) return;
      mark(levels[d], li);
      clearTimeout(subTimer);
      // rest on an item with a submenu and it opens; rest on another and the old one shuts
      subTimer = setTimeout(() => {
        if (!li.isConnected) return;
        if (li.classList.contains('sub')) openSub(li, false);
        else closeFrom(d + 1);
      }, 220);
    });
    bar.addEventListener('click', e => {
      const li = e.target.closest('li[data-k]');
      if (li) run(li, false);
    });
    bar.addEventListener('contextmenu', e => e.preventDefault());
    bar.addEventListener('keydown', onKey);
    bar.addEventListener('focusout', e => {
      if (bar.contains(e.relatedTarget)) return;
      // the keys went somewhere else by themselves (a click, Tab): the bar goes quiet
      setTimeout(() => { if (!bar.contains(document.activeElement)) { back = null; leave(true); } }, 0);
    });

    // a click anywhere else, or another window coming forward, closes the menu
    document.addEventListener('mousedown', e => {
      altArmed = false;
      if (!bar.contains(e.target) && (cur >= 0 || keysOn)) { back = null; leave(true); }
    }, true);
    window.addEventListener('blur', () => { altArmed = false; if (cur >= 0 || keysOn) { back = null; leave(true); } });
    window.addEventListener('resize', () => { if (cur >= 0) closeAll(); });

    // Alt alone or F10 goes to the bar and back; Alt and a menu's first letter opens it.
    // Not while a dialog (Preferences, Edit Tags) is up: it has the window, as in Windows.
    document.addEventListener('keydown', e => {
      if (e.key === 'Alt') { if (!e.repeat) altArmed = !e.ctrlKey && !e.shiftKey && !e.metaKey; return; }
      altArmed = false;
      if (modalUp()) return;
      if (e.key === 'F10' && !e.shiftKey && !e.ctrlKey && !e.altKey && !e.metaKey) {
        e.preventDefault(); e.stopPropagation(); toKeys();
      } else if (e.altKey && !e.ctrlKey && !e.metaKey && e.key.length === 1) {
        const to = tops.findIndex(b => letterOf(b) === e.key.toLowerCase());
        if (to < 0) return;
        e.preventDefault(); e.stopPropagation();
        keysOn = true; bar.classList.add('keys');
        openTop(to, 'first');
      }
    }, true);
    document.addEventListener('keyup', e => {
      if (e.key !== 'Alt' || !altArmed) return;
      altArmed = false;
      if (modalUp()) return;
      e.preventDefault();
      toKeys();
    }, true);

    // which version this is, for Help, About: the same answer Preferences shows
    jget('/api/settings').then(j => { version = (j && j.version) || ''; }).catch(() => {});
  }

  return { init, tree, ready, PAGES,
           get open() { return cur >= 0 ? tops[cur].dataset.m : ''; } };
})();
