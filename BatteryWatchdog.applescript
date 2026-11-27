use framework "AppKit"
use scripting additions

property alertReturnCode : 0

on resolveCLI()
	set candidates to {"/opt/homebrew/bin/battery-watchdog", "/usr/local/bin/battery-watchdog", (POSIX path of (path to home folder)) & ".local/bin/battery-watchdog"}
	repeat with p in candidates
		try
			set ok to (do shell script "test -x " & quoted form of (p as text) & " && echo yes || echo no")
			if ok is "yes" then
				return quoted form of (p as text)
			end if
		end try
	end repeat
	try
		set foundPath to (do shell script "command -v battery-watchdog")
		if foundPath is not "" then
			return quoted form of foundPath
		end if
	end try
	return ""
end resolveCLI

on run
	set cli to my resolveCLI()
	if cli is "" then
		display alert "🔋 Battery Watchdog Not Installed" message "Could not find the battery-watchdog CLI in /opt/homebrew/bin, /usr/local/bin, or ~/.local/bin." & return & return & "Please run ./install.sh from the Battery Watchdog repository first." as critical buttons {"OK"} default button "OK"
		return
	end if
	
	repeat
		try
			set statusRes to (do shell script cli & " status --summary")
		on error errMsg
			set statusRes to "Unable to query status: " & errMsg
		end try
		
		set isPaused to false
		if statusRes contains "Paused" then
			set isPaused to true
		end if
		
		set isRunning to false
		if statusRes contains "Running" then
			set isRunning to true
		end if
		
		set menuList to {}
		if isPaused then
			copy "▶️ Resume Monitoring Now" to end of menuList
		else
			copy "⏸️ Pause Monitoring..." to end of menuList
		end if
		
		copy "🛑 Force Quit High-Usage Process..." to end of menuList
		copy "⚪ Manage Whitelist..." to end of menuList
		copy "📊 Check Status Details" to end of menuList
		copy "🧪 Test Pop-up Alert (5s)" to end of menuList
		
		if isRunning then
			copy "⏹️ Stop Watchdog Daemon" to end of menuList
		else
			copy "▶️ Start Watchdog Daemon" to end of menuList
		end if
		
		copy "📜 View Recent Logs" to end of menuList
		copy "🚪 Exit" to end of menuList
		
		set chosen to (choose from list menuList with title "🔋 Battery Watchdog" with prompt statusRes default items {item 1 of menuList} OK button name "Select" cancel button name "Exit")
		
		if chosen is false then
			exit repeat
		end if
		set userChoice to item 1 of chosen
		
		if userChoice is "🚪 Exit" then
			exit repeat
		else if userChoice starts with "⏸️ Pause" then
			set durList to {"1 Hour", "2 Hours", "4 Hours", "Until Tomorrow (12 Hours)", "Until Manually Resumed"}
			set chosenDur to (choose from list durList with title "Pause Duration" with prompt "How long should monitoring be paused?" default items {"1 Hour"} OK button name "Pause" cancel button name "⬅️ Back")
			if chosenDur is not false then
				set d to item 1 of chosenDur
				if d is "1 Hour" then
					do shell script cli & " pause 1h"
				else if d is "2 Hours" then
					do shell script cli & " pause 2h"
				else if d is "4 Hours" then
					do shell script cli & " pause 4h"
				else if d is "Until Tomorrow (12 Hours)" then
					do shell script cli & " pause 12h"
				else
					do shell script cli & " pause manual"
				end if
			end if
		else if userChoice starts with "🛑 Force Quit" then
			my handleForceQuit(cli)
		else if userChoice starts with "⚪ Manage Whitelist" then
			my handleWhitelist(cli)
		else if userChoice starts with "▶️ Resume" then
			do shell script cli & " resume"
		else if userChoice starts with "📊 Check" then
			my showRefreshableAlert("🔋 Battery Watchdog Status", cli & " status --ui", 0)
		else if userChoice starts with "🧪 Test" then
			do shell script cli & " test > /dev/null 2>&1 &"
		else if userChoice starts with "⏹️ Stop" then
			do shell script cli & " stop"
			delay 0.3
		else if userChoice starts with "▶️ Start" then
			do shell script cli & " start"
		else if userChoice starts with "📜 View" then
			my showRefreshableAlert("📜 Battery Watchdog Logs", cli & " logs 12 --ui", 960)
		end if
	end repeat
end run

on quit
	continue quit
end quit

on showRefreshableAlert(dialogTitle, shellCmd, minWidth)
	repeat
		try
			set outputText to (do shell script shellCmd)
		on error errMsg
			set outputText to "Error running command: " & errMsg
		end try
		
		set clickedBack to true
		if minWidth > 0 then
			set btnCode to my showWideAlert(dialogTitle, outputText, minWidth)
			if btnCode is 1001 then
				set clickedBack to false
			end if
		else
			try
				set alertRes to display alert dialogTitle message outputText as informational buttons {"🔄 Refresh", "⬅️ Back"} default button "⬅️ Back"
				if button returned of alertRes is "🔄 Refresh" then
					set clickedBack to false
				end if
			on error number -128
				set clickedBack to true
			end try
		end if
		
		if clickedBack then
			exit repeat
		end if
	end repeat
end showRefreshableAlert

on showWideAlert(dialogTitle, bodyText, minWidth)
	set my alertReturnCode to 0
	set params to current application's NSArray's arrayWithArray:{dialogTitle, bodyText, minWidth}
	if (current application's NSThread's isMainThread()) as boolean then
		my showWideAlertOnMain_(params)
	else
		my performSelectorOnMainThread:"showWideAlertOnMain:" withObject:params waitUntilDone:true
	end if
	return my alertReturnCode
end showWideAlert

on showWideAlertOnMain_(params)
	set dialogTitle to (params's objectAtIndex:0) as text
	set bodyText to (params's objectAtIndex:1) as text
	set minWidth to (params's objectAtIndex:2) as real
	
	current application's NSApplication's sharedApplication()'s activateIgnoringOtherApps:true
	set theAlert to current application's NSAlert's alloc()'s init()
	theAlert's setMessageText:dialogTitle
	theAlert's setInformativeText:bodyText
	theAlert's setAlertStyle:(current application's NSAlertStyleInformational)
	theAlert's addButtonWithTitle:"⬅️ Back"
	theAlert's addButtonWithTitle:"🔄 Refresh"
	if minWidth > 0 then
		set accView to current application's NSView's alloc()'s initWithFrame:{{0, 0}, {minWidth, 0}}
		theAlert's setAccessoryView:accView
	end if
	set my alertReturnCode to (theAlert's runModal()) as integer
end showWideAlertOnMain_

on promptKillPID(cli, promptMsg)
	try
		set pidDialog to display dialog promptMsg default answer "" with title "Force Quit Process" buttons {"⬅️ Back", "Force Quit"} default button "Force Quit"
		if button returned of pidDialog is "Force Quit" and text returned of pidDialog is not "" then
			set targetPID to text returned of pidDialog
			try
				do shell script cli & " kill " & quoted form of targetPID
			on error errMsg
				try
					display alert "⚠️ Force Quit Failed" message errMsg as warning buttons {"⬅️ Back"} default button "⬅️ Back"
				on error number -128
				end try
			end try
		end if
	on error number -128
		-- User pressed Esc; return to caller
	end try
end promptKillPID

on handleForceQuit(cli)
	repeat
		set vRaw to (do shell script cli & " violators --lines")
		set vLines to paragraphs of vRaw
		set filteredLines to {}
		repeat with aLine in vLines
			if (length of aLine) > 0 then
				copy (contents of aLine) to end of filteredLines
			end if
		end repeat
		
		if (count of filteredLines) is 0 then
			set shouldReturn to false
			try
				set pidDialog to display dialog "No high-consumption processes currently detected exceeding thresholds." & return & return & "Enter PID manually to Force Quit:" default answer "" with title "Force Quit Process" buttons {"⬅️ Back", "Force Quit"} default button "Force Quit"
				if button returned of pidDialog is "Force Quit" then
					if text returned of pidDialog is not "" then
						set targetPID to text returned of pidDialog
						try
							do shell script cli & " kill " & quoted form of targetPID
						on error errMsg
							try
								display alert "⚠️ Force Quit Failed" message errMsg as warning buttons {"⬅️ Back"} default button "⬅️ Back"
							on error number -128
							end try
						end try
					end if
				else
					set shouldReturn to true
				end if
			on error number -128
				set shouldReturn to true
			end try
			
			if shouldReturn then
				exit repeat
			end if
		else
			set killChoices to filteredLines & {"✏️ Enter PID manually...", "⬅️ Back to Main Menu"}
			set picked to (choose from list killChoices with title "🛑 Force Quit Process" with prompt "Select a high-consumption process to immediately Force Quit:" default items {item 1 of killChoices} OK button name "Select" cancel button name "⬅️ Back")
			if picked is false then
				exit repeat
			end if
			
			set selItem to item 1 of picked
			if selItem is "⬅️ Back to Main Menu" then
				exit repeat
			else if selItem starts with "✏️ Enter" then
				my promptKillPID(cli, "Enter PID to Force Quit:")
			else
				try
					set confirmChoice to display alert "⚠️ Confirm Force Quit" message ("Are you sure you want to Force Quit:" & return & selItem) as critical buttons {"⬅️ Back", "Force Quit"} default button "Force Quit"
					if button returned of confirmChoice is "Force Quit" then
						try
							do shell script "pid=$(printf '%s' " & quoted form of selItem & " | sed -n 's/.*PID \\([0-9][0-9]*\\).*/\\1/p'); if [ -n \"$pid\" ]; then " & cli & " kill \"$pid\"; fi"
						on error errMsg
							try
								display alert "⚠️ Force Quit Failed" message errMsg as warning buttons {"⬅️ Back"} default button "⬅️ Back"
							on error number -128
							end try
						end try
					end if
				on error number -128
					-- User pressed Esc; return to Force Quit list
				end try
			end if
		end if
	end repeat
end handleForceQuit

on handleWhitelist(cli)
	repeat
		set wlActionList to {"📋 View Whitelisted Items", "➕ Add App/Process to Whitelist", "🗑️ Remove Item from Whitelist", "⬅️ Back to Main Menu"}
		set chosenWl to (choose from list wlActionList with title "⚪ Whitelist Management" with prompt "Manage processes exempt from resource alerts:" default items {"📋 View Whitelisted Items"} OK button name "Select" cancel button name "⬅️ Back")
		if chosenWl is false then
			exit repeat
		end if
		
		set wlAct to item 1 of chosenWl
		if wlAct starts with "⬅️ Back" then
			exit repeat
		else if wlAct starts with "📋 View" then
			set wlRaw to (do shell script cli & " whitelist --ui")
			try
				display alert "⚪ Battery Watchdog Whitelist" message wlRaw as informational buttons {"⬅️ Back"} default button "⬅️ Back"
			on error number -128
			end try
		else if wlAct starts with "➕ Add" then
			try
				set addDialog to display dialog "Enter application or process name to whitelist:" & return & "(e.g. Photoshop, Xcode, Code, mediaanalysisd)" default answer "" with title "➕ Whitelist Process" buttons {"⬅️ Back", "Add to Whitelist"} default button "Add to Whitelist"
				if button returned of addDialog is "Add to Whitelist" and text returned of addDialog is not "" then
					set addName to text returned of addDialog
					set resMsg to (do shell script cli & " whitelist add " & quoted form of addName)
					display notification resMsg with title "⚪ Battery Watchdog" sound name "Glass"
				end if
			on error number -128
			end try
		else if wlAct starts with "🗑️ Remove" then
			set wlRawLines to (do shell script cli & " whitelist --lines")
			set wlItems to {}
			repeat with wLine in paragraphs of wlRawLines
				if (wLine as text) is not "" then
					copy (wLine as text) to end of wlItems
				end if
			end repeat
			if (count of wlItems) is 0 then
				try
					display alert "⚪ Whitelist Empty" message "There are no whitelisted processes currently configured." buttons {"⬅️ Back"} default button "⬅️ Back"
				on error number -128
				end try
			else
				set pickRemove to (choose from list wlItems with title "🗑️ Remove from Whitelist" with prompt "Select item(s) to remove from whitelist so they are monitored and tracked again:" default items {} OK button name "Remove" cancel button name "⬅️ Back" with multiple selections allowed)
				if pickRemove is not false then
					set remCount to 0
					repeat with anItem in pickRemove
						if (anItem as text) is not "" then
							do shell script cli & " whitelist remove " & quoted form of (anItem as text)
							set remCount to remCount + 1
						end if
					end repeat
					display notification "Removed " & remCount & " item(s) from whitelist. They are now tracked again." with title "⚪ Battery Watchdog" sound name "Glass"
				end if
			end if
		end if
	end repeat
end handleWhitelist


