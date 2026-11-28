# What's New in Accessible Android Installer

Each version has its own section, from newest to oldest.

## Version 1.0.5 - 2026-11-28

- Fixed (TWRP path): after installing the ROM, TWRP 3.7.0 closes halfway and, when it comes back, repeats the “sideload” command still in its queue; that command blocked the reboot to the bootloader and the installation stopped at “Go back to the bootloader”. The application now clears that queue after each installation and before rebooting, reboots over adb and, if that does not work, tries two other ways. Verified on a real OnePlus 6.
- New: an installation that stopped or failed can be **resumed from the step where it stopped** (Installation, Resume or review an installation), with the same already-checked files and without formatting again. A step that writes to the phone and ended with an unknown result is never repeated automatically: you decide whether to mark it as done or repeat it.

## Version 1.0.4 - 2026-11-28

- First complete automatic update: from 1.0.3, Help, Check for updates downloads it, verifies its signature, closes adb, installs it while keeping your `data` folder, and reopens the program.
- No other functional changes from 1.0.3.

## Version 1.0.3 - 2026-11-28

- adb is ALWAYS closed when the application closes, and also before updating it. Before, the adb server kept running, locked its own files, and the update could not replace them: it rolled back saying the new version “did not start”. Only this installation's tools are closed (adb, fastboot and samloader); other programs' adb is left alone.
- If the update cannot copy a file, the message says so, that version is not skipped, and the update log says which file failed.
- If you have 1.0.0, 1.0.1 or 1.0.2, download this version manually once and extract it over your folder (it keeps your data). From 1.0.3 on, updates are automatic.

## Version 1.0.2 - 2026-11-28

- Fixed: the compiled version said “The component that verifies signatures is missing; it cannot be updated safely” and could not update. The native part of the signature checker (cryptography) did not load because a wrong Python 3.15 DLL (`python3t.dll`) was included. The right one is now included and, before publishing, the build actually verifies a signature: if it fails, nothing is published.
- If you have 1.0.0 or 1.0.1, download this version manually once (those versions cannot check the signature). From 1.0.2 on, updates are automatic again.

## Version 1.0.1 - 2026-11-28

First version published on GitHub. It also serves to check that the updater works: if you had 1.0.0, Help, Check for updates finds it, verifies its signature, installs it while keeping your `data` folder, and reopens the program.

- Models that the LineageOS wiki splits into variants (for example POCO F3, Redmi K40 and Mi 11X) are now recognized: 571 compatible models instead of 487. If a variant unlocks differently, its profile says so.
- Compatibility statistics in the README.
- Options, Reading lists: choose whether moving through the columns says the row number, the column name, and the cell contents, as in SocialRSS's accessibility preferences.
- Recompiling no longer loses the compiled version's ADB key, settings, sessions, or downloads.
- The message when preparing the binaries shows “data\bin” again.

## Version 1.0.0 - 2026-11-28

### New in the second test

- Complete, autonomous installation verified on a real OnePlus 6 with the TWRP path: LineageOS 22.2, MindTheGapps, eSpeak NG, Spanish language, TalkBack and voice active.
- A profile for each of the 571 compatible phones, with all their systems and paths, and the list in Help, Compatible phones.
- GrapheneOS on Google Pixel 6 to 10: installation over fastboot from the official signed zip, with the signature checked and the option to relock.
- Samsung (experimental, untested): Download mode and samloader-rs, announcing by voice the moment to switch buttons.
- Motorola: reading the unlock data for the manufacturer's website.
- Phone manager (Ctrl+G): install, uninstall, remove and restore system apps, disable, extract the APK, and browse, upload and download files.

### Fixes (after the first test with a real OnePlus 6)

- If the adb server was started by another program without the application's key, the phone stayed "unauthorized" after the first boot. The server is now restarted with the key.
- TWRP went back to sideload mode after restarting by itself; it is now rebooted over adb and the mode it reaches is checked.
- The accessibility package now writes the PC key to the real adb_keys path inside the system.
- The TWRP of a different phone with the same codename is no longer offered.

- The compiled version did not detect any phone: the adb server did not start because of its log path. It starts now and, if it ever cannot, the app says so.
- The automated TWRP route reported a successful installation as failed: TWRP writes MTP server errors that affect nothing. The real installation result is now used.
- The "Preparing the files" window closes by itself once everything is downloaded and checked, announces it and starts the installation.
- The diagnostics no longer count as phones the peripherals of brands that also make phones.
- New `--diagnostico <file>` option to get the diagnostics without opening any window.

### What's new

- First release.
- Phone detection through adb, fastboot, and Windows, showing mode, battery, unlock status, and compatibility, without moving the focus when the list updates.
- Catalog built from the official sources: LineageOS, LineageOS for microG, /e/OS, crDroid, DerpFest 17, TWRP, OrangeFox, MindTheGapps, NikGApps, LiteGApps, and F-Droid voices, with a full description of each option.
- Hand-reviewed profile for the OnePlus 6 and generated recipes for more than 700 phones from the LineageOS wiki.
- Seven-step installation wizard with a detailed plan and typed confirmation.
- Download and verification of every file before touching the phone.
- Two paths: official, with the ROM's recovery (guided button presses checked over USB), and automated, with a temporary TWRP.
- "Accessible first boot" package: Android in your language from the first boot, with TalkBack and the voice turned on from the PC.
- Recovery panel to control the recovery from the PC.
- Backups of photos and documents to the PC.
- Simulation mode to practice without a phone.
- Spanish and English interface, complete manual, and signed updates from GitHub.
