-- Clean Tracks: tags electronic music in Apple Music for browsing on an iPod by producer and label
-- (tags only, no conversion). Part of Clickwheel: https://github.com/EUCTechTopics/clickwheel
--
-- How to use: open this file in Script Editor, select tracks in Music, and press Run (or save it
-- as a script in ~/Library/Music/Scripts to run it from Music's Scripts menu). It changes the
-- tags of the selected tracks; try it on a few tracks first.
-- Assumes "Keep Music Media folder organized" is OFF: tag changes do not move files,
-- so there is no waiting between writes.
--
-- Album:   "Album Name [ABC027]"  (catalog number in brackets behind the album,
--          left off when it is only digits, such as a barcode: "I Wish EP")
-- Genre:   record label, read from the Publisher (TPUB) frame of the file on disk
-- Comments: "ABC027-001" sort key
-- Composer: the first remixer for remixes, otherwise the first artist
-- Album Artist: decided per album, from every library track with the same album name:
--   one track            -> its composer (a single remix release gets the remixer)
--   several tracks       -> the main artist they share (originals first, else the original
--                           artist of the remixes)
--   "Various Artists"    -> kept, and spread to the rest of that album
--   different artists    -> mixedAlbumArtist (left as it was by default) and listed in the report
--
-- With Clickwheel (https://euctechtopics.github.io/clickwheel/): Composers renamed to Producers
-- lists each producer once, Genres renamed to Labels lists the record labels, and a label's albums
-- can be listed by the catalog number behind their name.

-- Settings
property variousArtists : "Various Artists" -- album artist value that is never overwritten
-- Overrides: tracks whose Album tag is in this list keep their Album and Comments exactly as they are,
-- for example {"ABC001 - Some Album"}
property protectedAlbums : {}
-- Catalog prefix renames: {prefix as found, prefix to use}, for example {{"LABEL", "LBL"}}
property prefixMap : {}
-- Artist name spellings, applied to Artist, Composer, Album Artist and Title (e.g. "(Some Artist Remix)").
-- Matching ignores case, so any spelling found is replaced by the second value,
-- for example {{"some artist", "Some Artist"}}
property nameFixes : {}

-- Remix titles: Composer and Album Artist become the first remixer.
-- "(Artist A, Artist B Remix)" -> "Artist A"; "(Artist A & Artist B Remix)" -> "Artist A & Artist B"
property remixWords : {"Remix"} -- add "Rework", "Edit", ... if those should count too
-- words that are not a remixer: "(Extended Remix)" keeps the normal composer
property remixIgnore : {"Extended", "Original", "Club", "Radio", "Dub", "VIP"}
-- Album Artist for albums whose tracks have different main artists (compilations):
-- "" leaves the Album Artist as it was; set to "Various Artists" to fill it in automatically
property mixedAlbumArtist : ""

-- Also remove the Work tag (ID3 CONTENTGROUP / TIT1) from the files themselves, so Music
-- cannot read it back in. Removed values are logged to ~/Library/Logs/Clean Tracks.log.
property stripWorkFromFile : true

-- Genre for tracks whose file has no Publisher (record label)
property noLabelGenre : "Unreleased"

-- ID3 helper, run with the perl that ships with macOS. Works on MP3 (tag at the start)
-- and AIFF/WAV (tag in an "ID3 " chunk, often after the audio).
--   label <file>        prints the Publisher (TPUB; TPB in ID3v2.2), or nothing
--   strip <file> <log>  removes the Work frame (TIT1; TT1 in ID3v2.2) in place: the tag keeps
--                       its size (freed space becomes padding), the audio is not touched.
--                       Prints removed / none / skip: reason / error: reason
property id3Tool : "use Encode;
my ($mode, $file, $log) = @ARGV;
my $strip = $mode eq 'strip';
open(my $h, $strip ? '+<:raw' : '<:raw', $file) or do { if ($strip) { print 'error: cannot open file (' . $! . ')'; exit } die 'cannot open file: ' . $! };
read($h, my $hd, 12) == 12 or exit;
my $kind = substr($hd, 0, 4);
my $off = 0;
if ($kind eq 'FORM' or $kind eq 'RIFF') {
  my $pos = 12; my $found = 0; my $end = -s $h;
  while ($pos + 8 <= $end) {
    seek($h, $pos, 0);
    read($h, my $ch, 8) == 8 or last;
    my $cs = unpack($kind eq 'FORM' ? 'N' : 'V', substr($ch, 4, 4));
    if (lc(substr($ch, 0, 4)) eq 'id3 ') { $found = 1; $off = $pos + 8; last; }
    $pos += 8 + $cs + ($cs % 2);
  }
  exit unless $found;
}
seek($h, $off, 0);
read($h, $hd, 10) == 10 or exit;
my ($id, $v, $r, $fl, @s) = unpack('a3CCCC4', $hd);
exit unless $id eq 'ID3';
read($h, my $t, ($s[0]<<21)|($s[1]<<14)|($s[2]<<7)|$s[3]);
sub txt {
  my $d = shift;
  my $e = ord($d);
  $d = substr($d, 1);
  my $x = eval { $e == 0 ? decode('iso-8859-1', $d) : $e == 1 ? decode('UTF-16', $d) : $e == 2 ? decode('UTF-16BE', $d) : decode('UTF-8', $d) };
  my $first = defined $x ? (split(chr(0), $x))[0] : '';
  return defined $first ? $first : '';
}
my $p = 0;
if ($fl & 64) {
  if ($v == 3) { $p = 4 + unpack('N', substr($t, 0, 4)); }
  elsif ($v == 4) { my @b = unpack('C4', substr($t, 0, 4)); $p = ($b[0]<<21)|($b[1]<<14)|($b[2]<<7)|$b[3]; }
}
my $start = $p;
my ($il, $hl) = $v == 2 ? (3, 6) : (4, 10);
my $label = $v == 2 ? 'TPB' : 'TPUB';
my $work = $v == 2 ? 'TT1' : 'TIT1';
my $kept = '';
my @gone;
while ($p + $hl <= length $t) {
  my $fid = substr($t, $p, $il);
  last unless $fid =~ /^[A-Z0-9]+$/;
  my $fs;
  if ($v == 2) { my @b = unpack('C3', substr($t, $p+3, 3)); $fs = ($b[0]<<16)|($b[1]<<8)|$b[2]; }
  elsif ($v == 3) { $fs = unpack('N', substr($t, $p+4, 4)); }
  else { my @b = unpack('C4', substr($t, $p+4, 4)); $fs = ($b[0]<<21)|($b[1]<<14)|($b[2]<<7)|$b[3]; }
  if ($p + $hl + $fs > length $t) { print 'skip: damaged frame' if $strip; exit; }
  if (!$strip and $fid eq $label) { print encode('UTF-8', txt(substr($t, $p+$hl, $fs))); exit; }
  if ($fid eq $work) { push @gone, txt(substr($t, $p+$hl, $fs)); }
  else { $kept .= substr($t, $p, $hl + $fs); }
  $p += $hl + $fs;
}
exit unless $strip;
if (!@gone) { print 'none'; exit; }
if ($fl & 128) { print 'skip: unsynchronised tag'; exit; }
if ($v == 4 and ($fl & 16)) { print 'skip: tag has a footer'; exit; }
if (substr($t, $p) ne chr(0) x (length($t) - $p)) { print 'skip: unexpected data in tag'; exit; }
my $new = substr($t, 0, $start) . $kept;
$new .= chr(0) x (length($t) - length($new));
seek($h, $off + 10, 0);
print {$h} $new;
close($h) or do { print 'error: write failed'; exit };
if ($log and open(my $lg, '>>', $log)) {
  print {$lg} scalar(localtime), chr(9), $file, chr(9), 'Work removed: ', encode('UTF-8', join(' | ', @gone)), chr(10);
  close($lg);
}
print 'removed';"

tell application "Music"
	set theTracks to (get selection)
	if theTracks is {} then
		display dialog "No tracks selected." buttons {"OK"} default button 1
		return
	end if

	set workTracks to {}
	set changedCount to 0
	set noLabelCount to 0
	set unreadable to {}
	set errorNames to {}
	set todo to {}
	set mixedAlbums to {}

	repeat with aTrack in theTracks
		set t to contents of aTrack
		try
			-- read the label from the file first, before Music rewrites the tag on disk
			set recordLabel to my readLabel(t)

			-- one Apple Event reads every tag; all logic below runs locally
			set props to properties of t
			set oldName to name of props
			set oldArtist to artist of props
			set oldComposer to composer of props
			set oldAlbumArtist to album artist of props
			set oldAlbum to album of props
			set oldComment to comment of props
			set oldGenre to genre of props
			-- Work is read directly: it is not reliably part of the properties record
			set workTag to work of t
			set trackNo to track number of props
			set changed to false

			---------------------------------
			-- TITLE
			---------------------------------
			set newName to my fixNames(my bracketFeat(my cleanMixSuffixes(oldName)))
			considering case
				if newName is not oldName then
					set name of t to newName
					set changed to true
				end if
			end considering

			---------------------------------
			-- ARTIST (featured artists named in the title are removed)
			---------------------------------
			set newArtist to my removeFeatured(my cleanArtist(oldArtist), my featNames(newName))
			considering case
				if newArtist is not oldArtist then
					set artist of t to newArtist
					set changed to true
				end if
			end considering

			---------------------------------
			-- COMPOSER: the first remixer for remixes, otherwise the first artist
			---------------------------------
			set remixers to my remixersOf(newName)
			if remixers is not "" then
				set newComposer to my firstArtist(remixers)
			else if newArtist is not "" then
				set newComposer to my firstArtist(newArtist)
			else
				set newComposer to my cleanArtist(oldComposer)
			end if
			considering case
				if newComposer is not oldComposer then
					set composer of t to newComposer
					set changed to true
				end if
			end considering

			---------------------------------
			-- GENRE: record label; "Unreleased" when the file has no Publisher.
			-- Left alone when the file could not be read at all.
			---------------------------------
			if recordLabel is missing value then
				set end of unreadable to oldName
			else
				if recordLabel is "" then
					set recordLabel to noLabelGenre
					set noLabelCount to noLabelCount + 1
				end if
				considering case
					if recordLabel is not oldGenre then
						set genre of t to recordLabel
						set changed to true
					end if
				end considering
			end if

			---------------------------------
			-- CATALOG NUMBER (Work -> normalized), COMMENTS sort key, ALBUM [catalog]
			---------------------------------
			set albumNow to oldAlbum
			if protectedAlbums does not contain oldAlbum then
				set prevCat to my catFromComment(oldComment, trackNo)
				if workTag is not "" then
					set rawCat to workTag
					set catalogNum to my normalizeCat(rawCat)
				else
					set rawCat to prevCat
					set catalogNum to prevCat
				end if

				if catalogNum is not "" and trackNo > 0 then
					set newComment to catalogNum & "-" & my pad3(trackNo)
				else
					set newComment to catalogNum
				end if
				considering case
					if newComment is not oldComment then
						set comment of t to newComment
						set changed to true
					end if
				end considering

				if catalogNum is not "" then
					set cleanAlbum to my cleanMixSuffixes(my bareAlbum(oldAlbum, {rawCat, catalogNum, prevCat}))
					if my isNumberOnly(catalogNum) then
						-- barcode-style numbers (8721093027775) are not shown behind the album
						set newAlbum to cleanAlbum
						if newAlbum is "" then set newAlbum to oldAlbum
					else if cleanAlbum is "" then
						set newAlbum to catalogNum
					else
						set newAlbum to cleanAlbum & " [" & catalogNum & "]"
					end if
					considering case
						if newAlbum is not oldAlbum then
							set album of t to newAlbum
							set changed to true
						end if
					end considering
					set albumNow to newAlbum
				end if
			end if

			if workTag is not "" then set changed to true
			-- Album Artist is set in a separate pass, once every album name is final
			set end of todo to {trk:t, alb:albumNow, oldAA:oldAlbumArtist, own:newComposer, chg:changed}
		on error errMsg
			try
				set end of errorNames to (name of t) & " (" & errMsg & ")"
			on error
				set end of errorNames to "(unreadable track) " & errMsg
			end try
		end try
	end repeat

	---------------------------------
	-- ALBUM ARTIST: decided per album from all library tracks with that album name,
	-- after every title, artist and album above has been written
	---------------------------------
	set cacheNames to {}
	set cacheValues to {}
	repeat with r in todo
		set t to trk of r
		set changed to chg of r
		try
			if (oldAA of r) is not variousArtists then
				set albumName to alb of r
				set newAA to missing value
				if albumName is not "" then
					set idx to my indexOf(albumName, cacheNames)
					if idx = 0 then
						set end of cacheNames to albumName
						set end of cacheValues to my albumArtistFor(albumName)
						set idx to count of cacheNames
					end if
					set newAA to item idx of cacheValues
				end if
				if newAA is missing value then
					-- single track (or no album name): follows its own composer
					set newAA to own of r
				else if newAA is "" then
					if mixedAlbums does not contain albumName then set end of mixedAlbums to albumName
					set newAA to mixedAlbumArtist
				end if
				if newAA is not "" then
					considering case
						if newAA is not (oldAA of r) then
							set album artist of t to newAA
							set changed to true
						end if
					end considering
				end if
			end if
		on error errMsg
			try
				set end of errorNames to (name of t) & " (Album Artist: " & errMsg & ")"
			end try
		end try
		if changed then set changedCount to changedCount + 1
	end repeat

	---------------------------------
	-- CLEAR WORK: separate pass after all other writes, so Music has finished
	-- writing those tags before Work is cleared; then re-check after a pause and
	-- retry where Music put the old value back.
	---------------------------------
	repeat with aTrack in theTracks
		set t to contents of aTrack
		try
			if work of t is not "" then
				set work of t to ""
				set end of workTracks to t
			end if
		end try
	end repeat

	set stuckWork to {}
	set pending to workTracks
	repeat 5 times
		if pending is {} then exit repeat
		delay 0.5
		set stillPending to {}
		repeat with w in pending
			set t to contents of w
			try
				if work of t is not "" then
					set work of t to ""
					set end of stillPending to t
				end if
			end try
		end repeat
		set pending to stillPending
	end repeat
	repeat with w in pending
		set t to contents of w
		try
			if work of t is not "" then set end of stuckWork to name of t
		end try
	end repeat

	---------------------------------
	-- REMOVE WORK FROM THE FILES: after Music has finished its own writes, so it does not
	-- put the frame back. Each changed file is refreshed in Music so its library re-reads
	-- the tags, and checked again after a pause in case a late write restored the frame.
	---------------------------------
	set fileProblems to {}
	set strippedCount to 0
	set refreshed to {}
	if stripWorkFromFile then
		set pending to theTracks
		repeat 3 times
			if pending is {} then exit repeat
			delay 1.5
			set stillPending to {}
			repeat with aTrack in pending
				set t to contents of aTrack
				set r to my stripWork(t)
				if r is "removed" then
					set strippedCount to strippedCount + 1
					set end of stillPending to t
					set end of refreshed to t
					-- make Music re-read the file, so its library matches what is on disk
					try
						refresh t
					end try
				else if r is not "none" and r is not "" then
					try
						set end of fileProblems to (name of t) & " (" & r & ")"
					end try
				end if
			end repeat
			set pending to stillPending
		end repeat
		-- whatever was removed in the last round: check it stayed gone
		repeat with aTrack in pending
			set t to contents of aTrack
			if my stripWork(t) is "removed" then
				try
					refresh t
					set end of fileProblems to (name of t) & " (Work keeps coming back in the file)"
				end try
			end if
		end repeat
		-- after the refresh, Music should show an empty Work
		if refreshed is not {} then
			delay 1
			repeat with aTrack in refreshed
				set t to contents of aTrack
				try
					if work of t is not "" then
						set work of t to ""
						set end of fileProblems to (name of t) & " (Music still showed Work after refresh)"
					end if
				end try
			end repeat
		end if
	end if

	---------------------------------
	-- REPORT
	---------------------------------
	set problems to ""
	if stuckWork is not {} then set problems to problems & "Work could not be cleared on:" & return & my joinLines(stuckWork) & return & return
	if fileProblems is not {} then set problems to problems & "Work not removed from the file:" & return & my joinLines(fileProblems) & return & return
	if mixedAlbums is not {} then
		if mixedAlbumArtist is "" then
			set problems to problems & "Albums with different artists (Album Artist left as it was):" & return & my joinLines(mixedAlbums) & return & return
		else
			set problems to problems & "Albums with different artists (Album Artist set to " & mixedAlbumArtist & "):" & return & my joinLines(mixedAlbums) & return & return
		end if
	end if
	if unreadable is not {} then set problems to problems & "File could not be read (Genre left as it was):" & return & my joinLines(unreadable) & return & return
	if errorNames is not {} then set problems to problems & "Skipped because of an error:" & return & my joinLines(errorNames) & return

	set summary to (changedCount as text) & " of " & ((count of theTracks) as text) & " track(s) changed."
	if noLabelCount > 0 then set summary to summary & " " & (noLabelCount as text) & " set to " & noLabelGenre & "."
	if strippedCount > 0 then set summary to summary & " Work removed from " & (strippedCount as text) & " file(s)."

	if problems is not "" then
		display dialog summary & return & return & problems buttons {"OK"} default button 1
	else
		display notification summary with title "Clean Tracks"
	end if
end tell


---------------------------------
-- HANDLERS
---------------------------------
on readLabel(t)
	-- record label from the Publisher frame of the file on disk:
	-- "" when the file has no Publisher, missing value when the file could not be read
	try
		tell application "Music" to set loc to location of t
		if loc is missing value then return missing value
		set r to do shell script "/usr/bin/perl -e " & quoted form of id3Tool & " label " & quoted form of (POSIX path of loc)
		return trimText(r)
	on error
		return missing value
	end try
end readLabel

on stripWork(t)
	-- removes the Work frame from the file on disk; see id3Tool for the results
	try
		tell application "Music" to set loc to location of t
		if loc is missing value then return "none"
		set logPath to (POSIX path of (path to library folder from user domain)) & "Logs/Clean Tracks.log"
		return do shell script "/usr/bin/perl -e " & quoted form of id3Tool & " strip " & quoted form of (POSIX path of loc) & " " & quoted form of logPath
	on error e
		return "error: " & e
	end try
end stripWork

on bareAlbum(a, cats)
	-- album name without catalog numbers, in either the old or the new style:
	-- "ABC027 - Album Name" and "Album Name [ABC027]" -> "Album Name"
	-- repeated, so doubled catalog numbers from earlier runs are cleaned up too
	repeat
		set prevA to a
		-- old style: "<catalog> - Album"
		set p to offset of " - " in a
		if p > 1 and (length of a) > p + 2 then
			set tok to text 1 thru (p - 1) of a
			if (cats contains tok) or my looksLikeCat(tok) then set a to text (p + 3) thru -1 of a
		end if
		-- new style: "Album [<catalog>]"
		if (a ends with "]") and (a contains " [") then
			set AppleScript's text item delimiters to " ["
			set tok to last text item of a
			set AppleScript's text item delimiters to ""
			set tok to text 1 thru -2 of tok
			if tok is not "" and (length of a) > (length of tok) + 3 then
				if (cats contains tok) or my looksLikeCat(tok) then set a to text 1 thru -((length of tok) + 4) of a
			end if
		end if
		if a is prevA then return a
	end repeat
end bareAlbum

on joinLines(l)
	set AppleScript's text item delimiters to return
	set r to l as text
	set AppleScript's text item delimiters to ""
	return r
end joinLines

on cleanMixSuffixes(t)
	set t to replaceText(" - Extended Mix", "", t)
	set t to replaceText(" - Extended", "", t)
	set t to replaceText(" (Extended Mix)", "", t)
	set t to replaceText(" (Extended Version)", "", t)
	set t to replaceText(" (Extended)", "", t)
	set t to replaceText(" (Original Mix)", "", t)
	set t to replaceText("  ", " ", t)
	return t
end cleanMixSuffixes

on bracketFeat(t)
	-- "Title feat. X" -> "Title (feat. X)"
	-- "Title feat. X (Y Remix)" -> "Title (feat. X) (Y Remix)"
	-- titles where feat. is already in brackets are left alone
	if (t contains "(feat. ") or (t contains "[feat. ") then return t
	set p to offset of " feat. " in t
	if p < 2 then return t
	if (length of t) < p + 7 then return t
	set head to text 1 thru (p - 1) of t
	set afterFeat to text (p + 7) thru -1 of t
	set cut to (length of afterFeat) + 1
	repeat with d in {" (", " ["}
		set q to offset of (contents of d) in afterFeat
		if q > 0 and q < cut then set cut to q
	end repeat
	if cut = 1 then return t
	set featName to trimText(text 1 thru (cut - 1) of afterFeat)
	if featName is "" then return t
	if cut > (length of afterFeat) then
		set tail to ""
	else
		set tail to text cut thru -1 of afterFeat
	end if
	return head & " (feat. " & featName & ")" & tail
end bracketFeat

on featNames(t)
	-- featured artists named in a title: "X (feat. A & B)" -> {"A & B", "A", "B"}
	set p to offset of "(feat. " in t
	if p = 0 then return {}
	if (length of t) < p + 7 then return {}
	set afterFeat to text (p + 7) thru -1 of t
	set q to offset of ")" in afterFeat
	if q < 2 then return {}
	set whole to trimText(text 1 thru (q - 1) of afterFeat)
	if whole is "" then return {}
	set names to {whole}
	set AppleScript's text item delimiters to ","
	set parts to every text item of replaceText(" & ", ",", whole)
	set AppleScript's text item delimiters to ""
	repeat with x in parts
		set x to trimText(contents of x)
		if x is not "" and names does not contain x then set end of names to x
	end repeat
	return names
end featNames

on remixersOf(t)
	-- remixers named in a title, "" when it is not a remix:
	-- "Title (Artist A, Artist B Remix)" -> "Artist A, Artist B"
	-- also "Title [X Remix]" and "Title - X Remix"; with several remix brackets the last one counts
	set t to replaceText("[", "(", t)
	set t to replaceText("]", ")", t)
	set found to ""
	set AppleScript's text item delimiters to "("
	set parts to text items of t
	set AppleScript's text item delimiters to ""
	if (count of parts) > 1 then
		repeat with i from 2 to count of parts
			set p to item i of parts
			set q to offset of ")" in p
			if q > 1 then
				set r to my remixerFrom(trimText(text 1 thru (q - 1) of p))
				if r is not "" then set found to r
			end if
		end repeat
	end if
	if found is "" and t contains " - " then
		set AppleScript's text item delimiters to " - "
		set tailPart to last text item of t
		set AppleScript's text item delimiters to ""
		set found to my remixerFrom(trimText(tailPart))
	end if
	return found
end remixersOf

on remixerFrom(s)
	-- "Artist A, Artist B Remix" -> "Artist A, Artist B"; "" when s does not end in a remix word
	repeat with w in remixWords
		set suffix to " " & (contents of w)
		if (s ends with suffix) and ((length of s) > (length of suffix)) then
			set who to trimText(text 1 thru -((length of suffix) + 1) of s)
			if who is "" then return ""
			if remixIgnore contains firstArtist(who) then return ""
			return cleanArtist(who)
		end if
	end repeat
	return ""
end remixerFrom

on albumArtistFor(albumName)
	-- Album Artist for an album, from every library track with that album name:
	-- missing value = only one track (it follows its own composer)
	-- "" = the tracks have different main artists, or none could be found
	try
		tell application "Music"
			set lib to library playlist 1
			set ns to name of every track of lib whose album is albumName
			if (count of ns) < 2 then return missing value
			set ars to artist of every track of lib whose album is albumName
			set aas to album artist of every track of lib whose album is albumName
		end tell
	on error
		return missing value
	end try
	if (count of ars) is not (count of ns) then return ""
	if aas contains variousArtists then return variousArtists
	set originals to {}
	set remixMains to {}
	repeat with i from 1 to count of ns
		set n to fixNames(bracketFeat(cleanMixSuffixes(item i of ns)))
		set a to removeFeatured(cleanArtist(item i of ars), featNames(n))
		set rx to remixersOf(n)
		if rx is "" then
			-- original: the first artist
			if a is not "" then
				set m to firstArtist(a)
				if m is not "" then set end of originals to m
			end if
		else
			-- remix: the first artist who is not one of its remixers
			set m to firstOtherArtist(a, rx)
			if m is not "" then set end of remixMains to m
		end if
	end repeat
	if originals is not {} then return sameOrEmpty(originals)
	if remixMains is not {} then return sameOrEmpty(remixMains)
	return ""
end albumArtistFor

on firstOtherArtist(artistText, remixerText)
	-- "Artist A, Artist B" + "Artist B" -> "Artist A"; "" when only remixers are listed
	if artistText is "" then return ""
	set AppleScript's text item delimiters to ","
	set parts to every text item of artistText
	set rxParts to every text item of remixerText
	set AppleScript's text item delimiters to ""
	set rxNames to {}
	repeat with x in rxParts
		set end of rxNames to trimText(contents of x)
	end repeat
	repeat with a in parts
		set a to trimText(contents of a)
		if a is not "" and rxNames does not contain a then return a
	end repeat
	return ""
end firstOtherArtist

on sameOrEmpty(l)
	-- the value when every item is the same (case ignored), otherwise ""
	set v to item 1 of l
	repeat with x in l
		if (contents of x) is not v then return ""
	end repeat
	return v
end sameOrEmpty

on indexOf(x, l)
	repeat with i from 1 to count of l
		if (item i of l) is x then return i
	end repeat
	return 0
end indexOf

on removeFeatured(artistText, names)
	-- drops featured artists from a comma-separated artist list;
	-- "Artist A, Artist B" + {"Artist B"} -> "Artist A"
	-- unchanged if nothing matches, or if no artist would be left
	if names is {} or artistText is "" then return artistText
	set AppleScript's text item delimiters to ","
	set parts to every text item of artistText
	set AppleScript's text item delimiters to ""
	set kept to {}
	repeat with a in parts
		set a to trimText(contents of a)
		if a is not "" and names does not contain a then set end of kept to a
	end repeat
	if kept is {} or (count of kept) = (count of parts) then return artistText
	set AppleScript's text item delimiters to ", "
	set r to kept as text
	set AppleScript's text item delimiters to ""
	return r
end removeFeatured

on cleanArtist(t)
	-- "(OFC)" / "(Official)" behind artist names are removed (text replacement ignores case);
	-- your own spellings go in nameFixes
	set t to replaceText(" (OFC)", "", t)
	set t to replaceText("(OFC)", "", t)
	set t to replaceText(" (Official)", "", t)
	set t to replaceText("  ", " ", t)
	return fixNames(t)
end cleanArtist

on fixNames(t)
	repeat with f in nameFixes
		set t to replaceText(item 1 of f, item 2 of f, t)
	end repeat
	return t
end fixNames

on normalizeCat(s)
	-- letters prefix + number padded to 3 digits, anything after the number dropped
	-- ABC006D -> ABC006, ABC0016B -> ABC016, ABC55 -> ABC055 (prefixes renamed with prefixMap);
	-- anything else is returned unchanged
	set digits to "0123456789"
	set prefix to ""
	set num to ""
	set i to 1
	set n to length of s
	repeat while i ≤ n
		if digits contains (character i of s) then exit repeat
		set prefix to prefix & character i of s
		set i to i + 1
	end repeat
	repeat while i ≤ n
		if digits does not contain (character i of s) then exit repeat
		set num to num & character i of s
		set i to i + 1
	end repeat
	if num is "" or prefix is "" then return s
	repeat with m in prefixMap
		if prefix is (item 1 of m) then
			set prefix to item 2 of m
			exit repeat
		end if
	end repeat
	return prefix & pad3(num as integer)
end normalizeCat

on isNumberOnly(s)
	-- true for catalog numbers made of digits only, such as barcodes: 8721093027775
	if s is "" then return false
	repeat with ch in (characters of s)
		if "0123456789" does not contain (contents of ch) then return false
	end repeat
	return true
end isNumberOnly

on looksLikeCat(tok)
	-- non-digit prefix + 3 or more digits, nothing after, no spaces: ABC001, AB006, ABC-012
	if tok contains " " then return false
	set digits to "0123456789"
	set n to length of tok
	set i to 1
	repeat while (i ≤ n) and (digits does not contain (character i of tok))
		set i to i + 1
	end repeat
	if i = 1 then return false
	set numLen to 0
	repeat while i ≤ n
		if digits does not contain (character i of tok) then return false
		set numLen to numLen + 1
		set i to i + 1
	end repeat
	return numLen ≥ 3
end looksLikeCat

on catFromComment(c, trackNo)
	-- Comments holds "<catalog>-<track no.>" (or just the catalog from older runs).
	-- "ABC027-003" -> "ABC027", "ABC027" -> "ABC027", "ABC-012-003" -> "ABC-012"
	if c is "" then return ""
	if parsesAsCat(c) then return normalizeCat(c)
	if trackNo > 0 then
		set k to "-" & pad3(trackNo)
		if (c ends with k) and ((length of c) > (length of k)) then
			return text 1 thru -((length of k) + 1) of c
		end if
	end if
	return c
end catFromComment

on parsesAsCat(s)
	if s is "" then return false
	set digits to "0123456789"
	if digits contains (character 1 of s) then return false
	repeat with ch in (characters of s)
		if digits contains (contents of ch) then return true
	end repeat
	return false
end parsesAsCat

on pad3(n)
	if n ≥ 1000 then return n as text
	return text -3 thru -1 of ("000" & n)
end pad3

on firstArtist(t)
	set AppleScript's text item delimiters to ","
	set f to text item 1 of t
	set AppleScript's text item delimiters to ""
	return trimText(f)
end firstArtist

on trimText(t)
	repeat while t starts with " "
		if (length of t) = 1 then return ""
		set t to text 2 thru -1 of t
	end repeat
	repeat while t ends with " "
		set t to text 1 thru -2 of t
	end repeat
	return t
end trimText

on replaceText(findText, replacementText, sourceText)
	set AppleScript's text item delimiters to findText
	set textItems to every text item of sourceText
	set AppleScript's text item delimiters to replacementText
	set newText to textItems as text
	set AppleScript's text item delimiters to ""
	return newText
end replaceText
