-- 3MF to Adventurer 3
-- Drag a Bambu Studio / MakerWorld .3mf onto this app (or double-click it and pick one).
-- It reads the designer's print settings, adapts them for the Flashforge Adventurer 3,
-- and puts .gx + .stl files in iCloud "3D Prints Share/Parts", then opens a report.


on run
	set f to choose file with prompt "Pick a Bambu or MakerWorld 3MF file:" of type {"3mf", "org.3mf.3mf", "public.data"}
	processFile(f)
end run

on open theFiles
	repeat with f in theFiles
		processFile(contents of f)
	end repeat
end open

on valueOf(theKey, theLines)
	repeat with l in paragraphs of theLines
		if l starts with (theKey & "=") then return text ((length of theKey) + 2) thru -1 of l
	end repeat
	return ""
end valueOf

on processFile(f)
	set p to POSIX path of f
	if p does not end with ".3mf" then
		display dialog "That isn't a 3MF file:" & return & p buttons {"OK"} default button 1 with icon caution
		return
	end if
	set res to POSIX path of (path to me) & "Contents/Resources/"
	set py to "/usr/bin/python3"
	set base to "cd " & quoted form of res & " && " & py & " -m a3translate.cli "
	try
		set info to do shell script base & "--inspect-lines " & quoted form of p
	on error errMsg
		display dialog "Couldn't read that 3MF." & return & return & errMsg buttons {"OK"} default button 1 with icon stop
		return
	end try
	set opts to ""
	set modelTitle to valueOf("title", info)
	set fil to valueOf("filament", info)

	-- 1. nozzle (only asked when the filament needs more than 240 C)
	if valueOf("needs_hightemp", info) is "1" then
		set b to button returned of (display dialog modelTitle & " uses " & fil & ", which prints best at 245 C." & return & return & "Which nozzle is in the Adventurer 3?" buttons {"Standard (240 C)", "High-temp (265 C)"} default button 2 with title "3MF to Adventurer 3")
		if b starts with "Standard" then
			set opts to opts & " --nozzle standard"
		else
			set opts to opts & " --nozzle hightemp"
		end if
	end if

	-- 2. too big for the 150 mm bed
	if valueOf("oversize_count", info) is not "0" then
		set b to button returned of (display dialog "Too big for the 150 mm bed:" & return & valueOf("oversize", info) & return & return & "Scale it down to fit, or leave it out?" buttons {"Leave it out", "Scale to fit"} default button 2 with title "3MF to Adventurer 3")
		if b is "Scale to fit" then set opts to opts & " --scale-oversize"
	end if

	-- 3. multi-colour models
	set slots to valueOf("colour_slots", info) as integer
	if slots > 1 then
		set b to button returned of (display dialog modelTitle & " is set up for " & slots & " colours. The Adventurer 3 prints one at a time." & return & return & "Print it all in one filament, or make one file per colour to print and glue?" buttons {"One filament", "One file per colour"} default button 1 with title "3MF to Adventurer 3")
		if b is "One file per colour" then set opts to opts & " --split-colors"
	end if

	-- where files go
	set partsDir to (POSIX path of (path to home folder)) & "Library/Mobile Documents/com~apple~CloudDocs/3D Prints Share/Parts"
	set reportDir to partsDir & "/Translator reports/" & modelTitle
	do shell script "mkdir -p " & quoted form of partsDir & " " & quoted form of reportDir

	try
		set out to do shell script base & quoted form of p & opts & " --print-dir " & quoted form of partsDir & " --out " & quoted form of reportDir & " 2>&1"
	on error errMsg
		display dialog "Something went wrong while translating:" & return & return & errMsg buttons {"OK"} default button 1 with icon stop
		return
	end try
	set lastLine to paragraph -1 of out
	do shell script "open " & quoted form of reportDir & "/*_AD3_report.html"
	display notification lastLine with title "3MF to Adventurer 3" subtitle modelTitle
end processFile
