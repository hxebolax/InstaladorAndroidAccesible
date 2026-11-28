# Accessible Android Installer Manual

## What it is

Accessible Android Installer is a Windows program that lets a blind person install a ROM (an alternative Android system, such as LineageOS) on their phone from scratch, without help from anyone who can see the screen.

The program:

- Identifies the phone connected over USB and checks whether it is supported.
- Searches the official sources for the ROMs, recoveries, and Google packages (GApps) available for that model, with their date, security patch, and checksum.
- Downloads each file and checks its integrity BEFORE touching the phone.
- Tells you at every moment which phone button to press and how many times, and checks over the USB cable that the phone has reached the expected state.
- Controls the recovery from the PC with commands when the recovery allows it.
- Leaves Android in your chosen language, with TalkBack speaking from the very first boot.

It is designed mainly for the OnePlus 6, which has a hand-reviewed profile and has already been tested on a real phone. It also includes a profile for each of the 571 models it can install: LineageOS on hundreds of phones from many brands, and GrapheneOS on Google Pixel 6 to 10. Help, Compatible phones shows the full list.

### Important warning

Installing a ROM erases the phone completely and, if something goes wrong, it may leave the phone unable to boot. The program checks every step, stops at any doubt, and never repeats on its own an operation whose result it does not know, but you use it at your own risk and without any warranty. Read this whole manual before your first installation.

## Requirements

- 64-bit Windows 10 or 11.
- A screen reader: NVDA, JAWS, or Narrator. The program also speaks important messages on its own (you can turn this off).
- An Internet connection to query the sources and download the files (more than 2 GB in total for a ROM and its GApps).
- A USB data cable in good condition. Many cables only charge: if the phone does not appear, try another cable and another port, preferably a USB 2.0 port on the back of the PC.
- The phone with at least 60% battery.
- Free disk space: about 5 GB.

You do not need to install anything in Windows. The program is portable: everything it saves goes into its `data` folder.

## Getting started

1. Unzip the program's ZIP file into a folder you can write to, for example in Documents. Do not put it in Program Files.
2. Open `InstaladorAndroidAccesible.exe`.
3. If the program cannot find adb and fastboot (Google's official tools that talk to the phone), it offers to download them. Accept: they are about 8 MB and their official checksum is verified.
4. Focus starts in the list of connected phones.

## The main window

From top to bottom, the window has:

- **List of connected phones.** Each row has five columns: phone, mode, serial, compatibility, and battery. Use the Up and Down arrows to choose a phone and the Left and Right arrows to read each column. Enter opens the installation wizard. The Applications key opens a menu with the phone's actions.
- **Phone details.** A read-only field with everything known about the chosen phone: model, Android version, whether the bootloader is unlocked, active slot, battery, and whether the program can install a ROM on it. Read it with the arrow keys.
- **Buttons:** Detect (F5), Install a ROM, Recovery panel, and Diagnostics.
- **Status bar** with the latest message.

The program searches for phones again every few seconds without moving the focus or changing the selection. When a phone is connected, disconnected, or changes mode, it announces it.

### What the Mode column means

- **Android running, debugging authorized:** the program can read everything and restart it.
- **USB debugging not yet authorized on the phone:** on the phone, accept the "Allow USB debugging?" prompt and check "Always allow from this computer".
- **Bootloader (fastboot mode):** the mode used to unlock the phone and write partitions.
- **Recovery mode:** the recovery is running and accepts commands over ADB.
- **Recovery waiting for a package (sideload):** the recovery is waiting for the PC to send it a ZIP file.
- **Windows sees the phone but has no working driver:** see the section on drivers.
- **Qualcomm emergency download mode (EDL 9008):** the phone is in a low-level rescue mode that this program does not handle.

### What the Compatibility column means

- **reviewed:** there is a profile written and reviewed by hand for that model (OnePlus 6).
- **documented:** the model is on the official LineageOS wiki and its installation method uses standard fastboot; the recipe is generated from that device page.
- **not supported:** the model needs a tool this program does not handle (for example, Samsung phones with Odin).
- **mismatch:** the phone is not the model the profile says (for example, a OnePlus 6T reporting itself as a 6).
- **no profile** or **unidentified:** the model could not be read; start Android with debugging authorized.

## Preparing the phone

You do this only once, in the Android that came with the phone, using TalkBack:

1. Open Settings, About phone, and tap "Build number" seven times. Android will say that you are now a developer.
2. Go back to Settings, System, Developer options.
3. Turn on "USB debugging".
4. Turn on "OEM unlocking" (that is its name on the OnePlus 6). It may ask for your PIN.
5. Connect the phone to the PC. The phone shows "Allow USB debugging?": check "Always allow from this computer" and tap Allow.
6. In the program, press F5. The Mode column should say "Android running, debugging authorized".

### OnePlus 6: firmware

LineageOS for the OnePlus 6 requires the OxygenOS 11 (Android 11) firmware to be installed first. If your phone has unmodified OxygenOS 11, you are all set. If it has another ROM, the safe choice is to go back to OxygenOS 11 first. The program checks this and, if it cannot confirm it, asks you.

## The installation wizard

Open it with Ctrl+I or with the "Install a ROM" button. It has seven steps (five with GrapheneOS, which uses no recovery or packages). On each one, the program announces "Step N of M" and its title. Use Tab to move around, "Next" (Alt plus its underlined letter) to go forward, and "Back" (Alt plus its underlined letter) to go back. If something prevents you from continuing, the program tells you why.

### Step 1: your phone

The full details of the phone and its compatibility. If the manufacturer requires an unlock code (Motorola, Sony, Lenovo, Fairphone), a field appears for you to type it.

On Motorola phones there is also a "Read the data for the manufacturer's website" button. It reads the unlock data with the phone in fastboot mode (or in Android with debugging authorized, in which case the program reboots it). It joins the data into a single line, as the Motorola website requires, and copies it to the clipboard. Paste it on the website, and when the code arrives by email, type it in the field. On Sony phones, the code is requested on the Sony website with the IMEI; the program sends it as "oem unlock 0x" followed by the code.

### Step 2: choosing the ROM

The program queries the official sources (this may take a minute) and shows a list with project, version, Android version, date, and status. Below it is the full description of the selected ROM: security patch, files, checksums, whether it includes Google services or a screen reader, known issues, and source.

For the OnePlus 6 you will usually find:

- **Official LineageOS** (Android 15, weekly updates). The recommended one.
- **LineageOS for microG** (Android 15, with microG instead of Google services).
- **/e/OS** (Android 14 and 15, with its own recovery).
- **crDroid** (Android 15, community-built).
- **DerpFest 17** (Android 17, the only Android 17 ROM found). It is listed as "discovered": it has no reviewed official guide and its recovery has not been verified.

On supported Google Pixel phones, **GrapheneOS** also appears: a system focused on privacy and security. Read its section below before choosing it.

If a source does not respond, the program says so in the query dialog: "could not be checked", never "none available".

### Step 3: installation path and recovery

There are two paths:

- **Official, with the ROM's own recovery (recommended).** This is the one the official LineageOS guide describes. It needs about 25 button presses over the whole process; the program tells you each one and checks the result of almost all of them over USB.
- **Automated, with TWRP booted from the PC.** TWRP is booted temporarily (nothing is written to the phone) and controlled with commands: it formats, installs, and reboots without touching the screen. You only need to confirm the unlock. However, the OnePlus 6 TWRP version is from 2022 and its compatibility with Android 15 or later ROMs is not guaranteed; if something cannot be verified, the program stops.

Below is the list of recoveries for that path, with their descriptions. If there is no official TWRP or OrangeFox for your phone, the automated path is disabled. The program also never offers the TWRP of a different phone that has the same codename (this happens between some brands).

### Step 4: Google services, screen reader, and voices

A checkbox list with the packages compatible with the chosen ROM. Check or uncheck them with the Spacebar. Below it is a description of what the selected package contains. Further down, a summary tells you whether, with your current selection, there will be a screen reader and a voice on the first boot.

- **MindTheGapps** (recommended by LineageOS): Google Play services, Play Store, Google setup wizard, **TalkBack**, **Google speech services**, and the volume key shortcut already set up. This is the option that leaves the first boot speaking.
- **NikGApps** (core, basic, omni, stock, full, go): packages that are more or less complete. None of them includes TalkBack; stock and full include Google speech services. There are separate add-ons, "GoogleTalkback" and "GoogleTTS".
- **LiteGApps:** a reduced version; it has not been verified whether it includes TalkBack.
- **eSpeak NG** and **RHVoice:** free voices from F-Droid. eSpeak NG works offline and supports many languages; it sounds robotic, but it is a good fallback. They are installed once the first boot finishes.

Do not check two GApps packages at once or mix GApps with microG: the program will not let you continue.

### Step 5: accessible first boot

- **Install the "Accessible first boot" package.** The program generates a small package that is installed after the ROM and sets the chosen language as the phone's language from the first boot.
- **Phone language.** Spanish (Spain) by default; choose the one you want.
- **Authorize USB debugging for this PC only.** This lets the program turn on TalkBack and the voice as soon as Android starts, without you touching the screen. Only this PC is authorized; when it finishes, you are offered the option to turn debugging off.
- **Turn on TalkBack and the voice automatically.**
- **Enable ADB inside the recovery** (official path only). These are nine button presses at the start that let the program confirm that formatting finished correctly and switch to installation mode by itself.

### Step 6: backups

It reminds you of what will be lost and offers to copy your photos, documents, and downloads to the PC. That copy does not include private app data, text messages, or WhatsApp chats: export them first from each app. Also remove the Google accounts from the phone. You must check the confirmation box to continue.

### Step 7: plan and confirmation

The complete plan in a read-only field: summary, blockers (if there are any, you cannot continue), warnings, and the list of steps with their risk and whether they are automatic or need button presses. Read all of it.

If you chose something without an official guide or without a published checksum, a checkbox appears so you can accept it at your own risk.

To confirm, type ERASE in capital letters and press "Download, verify, and install". (In the Spanish interface, the word is BORRAR.)

The program then downloads all the files, verifies their checksums, checks that the ROM declares it is meant for your phone, and generates the accessibility package. If anything fails at this point, the phone has not been touched.

## During the installation

The installation window opens. It has:

- **Step progress** with its percentage.
- **Instructions for you:** what you need to do on the phone, step by step. When you do not need to do anything, it says so.
- **I've done it** (Alt plus its underlined letter): tells the program you have finished an instruction. Usually this is not needed: the program detects the change over USB by itself.
- **Repeat instructions** (Ctrl+R).
- **Cancel this wait** (Alt plus its underlined letter): stops the current wait without doing anything on the phone.
- **Plan steps:** a list with number, step, status, and evidence.
- **History** of everything that has happened.
- **Stop after this step** (Alt plus its underlined letter): finishes the current operation and stops. A write is never cut off halfway.
- **View report** and **Close** (only when finished).

The program announces each step, the percentage every 10%, and each instruction.

### How to press the buttons

The OnePlus 6 has the power button on the right side (with the three-position alert slider above it) and the two volume buttons on the left side: Volume up is the top one.

- Press each button once and release it; wait half a second between presses.
- In the bootloader and recovery menus, Volume down moves down one option, Volume up moves up, and Power selects.
- Each recovery menu starts at its first option.

The button sequences for the menus were worked out from the source code of Lineage Recovery 22.2 and of the bootloader. Until they have been tested on your phone, the instruction says so, and the program checks the result over USB whenever it can. If it does not detect the change, it tells you and you can repeat the instruction.

### Walkthrough of the official path on the OnePlus 6

So you know what to expect. The button presses are given at the moment the program asks you for them:

1. The program checks the phone, the files, the battery, and the firmware.
2. It asks you to turn on OEM unlocking if the phone does not report it as enabled.
3. It reboots the phone into the bootloader by itself.
4. It sends the unlock command. The phone shows the unlock question: Volume up once and Power once. The phone is erased and restarts.
5. If Android starts, the program tells you how to get back to the bootloader with the buttons: turn the phone off by holding Power for about 15 seconds, then hold Volume up and Power together until it vibrates.
6. It verifies the unlock, writes dtbo, reboots the bootloader, and writes the recovery to boot. All by itself.
7. It tries to enter the recovery with a command; if the bootloader does not allow it, it guides you: Volume down twice and Power.
8. Enable ADB in the recovery: Volume down three times, Power, Volume down four times, Power. The program detects that it can now send commands.
9. Format: Volume down twice, Power, Power, Volume down once, Power. The program reads the recovery log and confirms "Data wipe complete".
10. The program puts the recovery into installation mode by itself and sends the ROM. The percentage may stay around 47%: this is normal.
11. When it finishes, the recovery asks whether you want to reboot to recovery to install more packages: Volume down once and Power (Yes).
12. For each package (GApps and the accessibility package): Volume down once, Power, Power (Apply update, Apply from ADB). When the recovery warns that the signature is not LineageOS's (this is normal with add-ons): Volume down once and Power (Yes).
13. After the accessibility package, the recovery trusts the PC: the program reads its log to confirm each installation and reboots into Android by itself.
14. First boot (up to 15 minutes). As soon as Android responds, the program turns on TalkBack and the voice for your language. You can now follow the Android setup wizard with TalkBack.

### If something goes wrong

You do not have to start over an installation that stopped or failed. In Installation, Resume or review an installation, choose the installation and press **Resume from that step**. The program continues from the step where it stopped, with the same already-checked files and without formatting again. Before that, it identifies the phone again. If the pending step writes to the phone and its result is unknown, it does not repeat it on its own: it asks whether to mark it as done (because you checked it) or repeat it. If a file is missing, it tells you so: then open the wizard again.

- **Failed:** the step could not be done and nothing has changed without the program knowing. You can fix the cause (cable, battery) and open the wizard again.
- **Unknown result:** the program could not confirm whether a write or an erase finished (for example, because the cable was disconnected). It stops and does NOT repeat it on its own. Use diagnostics and the Recovery panel to see what state the phone is in before deciding.
- The history and the report (saved in `data/sessions`) explain everything that happened.

## The first boot

If you installed the accessibility package with the PC authorization, the program:

1. Waits for Android to finish starting.
2. Installs the chosen voices (eSpeak NG).
3. Turns on TalkBack and selects the voice and language.
4. Shows you a report: language, TalkBack installed and active, speech engine.
5. Offers to turn off USB debugging. This is the safest choice.

If you did not install it, or if something does not respond: when the welcome wizard appears, hold both volume keys together for about three seconds. The first time, Android reads a notice; release them and hold them again for another three seconds, and TalkBack turns on. This works if the ROM or the GApps include TalkBack (MindTheGapps does).

## The Recovery panel

Ctrl+E. It lets you control the recovery from the PC without looking at the screen. It detects the phone's mode and shows only the actions that are possible, with their descriptions:

- **With TWRP or OrangeFox:** check status (version, encryption, slot, mounts, space), read the log, install a ZIP by sideload, format data, factory reset, wipe Dalvik or cache, mount and unmount /data, decrypt with your PIN (it is never saved in any log), test vibration, reboot to system, recovery, or bootloader, and power off.
- **With Lineage Recovery with ADB enabled:** read the log and the status of the last installation, enter sideload mode by command, and reboot.
- **In sideload mode:** send a ZIP and reboot.
- **Lineage Recovery without ADB:** spoken guides to enable ADB, Apply from ADB, format, and reboot.
- **In the bootloader:** read the variables, boot a temporary recovery (for example TWRP), and reboot.

Actions that write ask for confirmation; actions that erase ask you to type ERASE (BORRAR in the Spanish interface). TWRP results are judged by its log, because TWRP always reports "success" even when it fails.

## The catalog

- **Catalog, ROMs, recoveries, and GApps for the selected phone:** tabs with each list and its full description.
- **Catalog, Browse supported phones:** a search tool with all known models (more than 700), their installation method, and whether this program can install them.
- **Catalog, Update the phone's device page:** downloads the current device page from the LineageOS wiki.

### Qualification levels

- **Discovered:** found at a provider, without a reviewed official guide. It is only installed if you explicitly accept it.
- **Documented:** there is an official guide; the recipe is generated automatically.
- **Reviewed:** recipe written and reviewed by hand (OnePlus 6), not yet tested on a real phone with this program.
- **Tested on hardware** and **Qualified:** levels reserved for combinations that have actually been tested.

## Backups

Phone, Copy photos and documents to the PC. Choose the folders (camera photos, pictures, documents, downloads, music, videos, recordings, and WhatsApp files). They are saved in `data/backups`. Make sure you can open them before erasing the phone.

## Tools

- **Download or update adb and fastboot:** downloads Google's official Platform-Tools and verifies their published checksum.
- **Google USB driver:** downloads it, verifies it, and offers to install it (Windows will ask for administrator permission). You only need it if diagnostics says Windows sees the phone without a driver, usually in fastboot mode. Try another cable and another port first.
- **Full diagnostics** (Ctrl+D): a read-only report covering Windows, tools, USB interfaces, and phones. You can copy and save it; it contains no personal data (serial numbers are shortened).
- **View log** (Ctrl+L).
- **Phone manager** (Ctrl+G): apps and files. It has its own section below.

## Simulation mode

Installation, Simulation mode. It replaces the phone with a simulated one that behaves like a OnePlus 6: you can go through a complete installation, hear all the instructions, and practice with no risk at all. Nothing is sent to a real phone. Choose the option again to turn it off.

## Options

Tools, Options (Ctrl+comma): application language (automatic, Spanish, or English; applied after restarting), spoken messages, percentages, checking for updates at startup, how often to search for phones (in seconds), the adb server port, and the wizard's default values.

### Reading lists

When you move through the columns of any list with the left and right arrows, or with Control plus a number, the program says what you choose in Options for each cell:

- **Say the row number:** “Row 1”.
- **Say the column name:** “Model”, “Status”...
- **Say the cell contents.**

All three are on by default. If you turn off all three, the contents are still read. The change applies immediately to every list, without restarting.

## Program updates

Help, Check for updates. The program checks the GitHub releases. Each version is signed: if the signature or the checksum does not match, it is not installed. The update keeps your `data` folder and, if the new version does not start, it automatically goes back to the previous one.

## Other phones

Each compatible model has a profile (in `data/catalogo/perfiles/generados`) built from the official sources:

- The systems it supports (LineageOS, GrapheneOS, or both).
- The possible paths and which one is the most autonomous.
- The unlock method.
- The button combinations.
- The partitions and firmware it needs.

These profiles are marked as "documented", never as reviewed: they have not been tested on those models, and the program checks every step just as it does on the OnePlus 6.

- **Autonomous:** after you confirm the unlock with the buttons, the PC does everything. This is the case for phones with official TWRP (228) and for GrapheneOS.
- **Guided:** there are button presses in the recovery, all explained by voice and checked over USB whenever possible.
- **Unlock with a manufacturer tool** (Xiaomi, OPPO, realme, Huawei, Amazon): unlock the phone with that tool first, then use the program.

The full list is in Help, Compatible phones.

## GrapheneOS on Google Pixel phones

GrapheneOS is a Pixel system focused on privacy and security, with no Google services (they can be added later in a sandbox from its app store).

How the program installs it:

- Everything is done from the PC over fastboot, following the `script.txt` in the official zip for each model. Before touching the phone, the program checks the zip's signature with the official GrapheneOS key.
- Only commands that the program knows and that are for that model are run: anything else in the script stops the installation.
- There is no recovery and there are no packages, so the wizard skips those pages and shows its own.

The only things done with the buttons are confirming the unlock (Volume down once, then Power) and, if you check "Relock the bootloader when finished", confirming the relock. Relocking is recommended: that way verified boot protects the system. Locking wipes the data again, but the phone is freshly installed.

**Accessibility:** GrapheneOS includes TalkBack. In its setup wizard you turn it on by holding both volume keys for a few seconds, but its voice is US English only. To get a Spanish voice: after the wizard, turn on USB debugging and use Tools, Phone manager, to install eSpeak NG or RHVoice.

## Samsung (experimental)

Samsung phones have no fastboot. Following the official LineageOS guide, the program:

1. Reboots the phone into Download mode with "adb reboot download".
2. Writes Lineage Recovery with samloader-rs.
3. Guides you to force a restart straight into the recovery.

The official guide says to release the buttons exactly when the screen turns off. The program detects that moment over USB and says "Now!", so you do not need to see the screen. From there on, the installation is the same as the official path.

Limitations:

- **It has not yet been tested with any real Samsung phone.** That is why the plan requires checking the responsibility box.
- It needs the Samsung USB driver installed in Windows.
- On recent Exynos Galaxy phones (S10, Note10...), unlock the bootloader first from Download mode ("Device unlock mode") and turn OEM unlocking back on after the Samsung setup wizard.
- Models that need vbmeta written and a factory reset first (recent Qualcomm Galaxy A and M phones) are not supported yet.

## Phone manager

Tools, Phone manager (Ctrl+G). It works with the phone running Android and USB debugging authorized for this PC. It has two tabs; Ctrl+Tab switches between them. Each control has its underlined letter, and the Applications key (or Shift+F10) on a list opens a menu with every action.

### Apps

- **Show** filters the list: all, the ones you installed, system apps, disabled apps, or removed apps. **Search** filters by package name.
- **The list** has four columns: package, type, status, and version. Below it are the **Details** of the focused app.
- **Install from the PC:** accepts .apk, and also the split packages .apks, .xapk and .apkm. For split packages, only the parts for this phone are installed (processor, screen density, and language), and the OBB files in .xapk packages are copied to their place. If it fails, the program explains why.
- **Uninstall or remove** (also Delete): one of your apps is uninstalled. A system app is removed only for your user: the APK stays on the phone and you can put it back with **Restore**.
- **Disable or enable:** the app stops working without being deleted.
- **Force stop**, **Clear data** (asks for confirmation), **Clear cache** (Android 13 or later), **Extract the APK to the PC**, **Open the app on the phone**, and **Refresh** (also F5).

**Protected apps:** the ones the phone needs to work and stay accessible cannot be removed or disabled here:

- The active screen reader, the active voice, and the active keyboard.
- The home screen, dialer, and SMS app in use.
- Settings, the system UI, the phone app, the app installer, the permission controller, and Google services if you have them.

The program builds this list on each phone by reading its settings.

### Files

An explorer for the shared storage, starting at `/sdcard`. **Current folder** says where you are and how much free space is left. These keys work in the **list**, which has the columns name, type, size, and date:

- Enter opens a folder and Backspace goes up to the parent folder.
- F2 renames, Delete deletes (with confirmation), and F5 refreshes.

The buttons are **Upload files from the PC**, **Save to the PC**, and **New folder**. The Applications key opens the menu with every action, including uploading a whole folder and checking free space. Names with spaces, accents, or quotes work without problems.

## Common problems

- **The phone does not appear:** use a data cable, try another USB 2.0 port, and make sure USB debugging is on and authorized. Press F5. Use diagnostics.
- **"USB debugging not yet authorized":** accept the prompt on the phone; if it does not appear, turn USB debugging off and on again.
- **Windows sees the phone without a driver in fastboot:** Tools, Google USB driver.
- **The transfer stays at 47%:** this is normal on A/B phones; wait.
- **The first boot takes a long time:** up to 15 minutes is normal. Do not turn the phone off.
- **No speech at startup:** hold both volume keys for three seconds, twice.
- **Another program is using adb:** close it or change the adb port in the options.
- **The phone shows as "unauthorized" even though the accessibility package was installed:** the adb server may have been started by another program (Android Studio, another console) without this application's key. The program detects this and restarts the server once; if it persists, close the other programs that use adb and press F5.

## Privacy and security

- Everything is saved in the program's `data` folder: settings, logs, downloads, backups, sessions, and its own ADB key.
- The private ADB key never leaves `data/adb`. Only the public key goes to the phone.
- None of your data is sent to any server. Queries to the sources only ask for the phone's codename.
- Logs never store PINs or passwords, and diagnostics shortens serial numbers.
- The partitions with data unique to the phone (persist, modemst, EFS) are never touched, and the bootloader is never relocked.

## Credits

Author: Héctor J. Benítez Corredera. License: GPL v3.

If you like this work, you can buy me a coffee from Help, "Buy me a coffee if you like my work".

Thanks to the LineageOS, TeamWin (TWRP), MindTheGapps, NikGApps, F-Droid, eSpeak NG, and Google (Platform-Tools and TalkBack) projects, whose official sources the program uses.
