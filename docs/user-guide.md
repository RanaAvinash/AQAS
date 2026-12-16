# AQAS user guide

AQAS helps you analyse qualitative data: interviews, focus groups, documents, surveys and
recordings. You mark passages with codes, describe the people and places behind your data as
cases, write memos, and then ask questions of your coding with queries, charts and reports.
AQAS runs on your own computer, and your data stays there unless you turn on the optional AI
features.

## Install

### Windows: the installer (easiest)

Download `AQAS-Setup-<version>.exe` from the project's GitHub **Releases** page (or from the
latest run of the **Windows installer** workflow under **Actions**), double-click it and follow
the steps. It needs no administrator rights and nothing else installed first. Windows may say
"Windows protected your PC" because the installer is not signed yet: click **More info → Run
anyway**.

Start AQAS from the Start menu (or the desktop icon). It opens in your browser at
http://localhost:8765; keep the AQAS window open while you work and close it to stop AQAS.
To update, run a newer installer. Uninstall from **Settings → Apps**; your projects are kept.

The installer does not include local transcription. To transcribe recordings on your
computer, use the install scripts below with `--with-transcription`.

### Windows, macOS and Linux: install scripts

You need two free programs first:

- **Python 3.12 or newer**: https://www.python.org/downloads/ (on Windows, tick "Add
  python.exe to PATH" in the installer)
- **Node.js 20 or newer**: https://nodejs.org/ (used once, to build the app)

Then download AQAS (on GitHub, **Code → Download ZIP**, then unzip it) and run the installer
from the AQAS folder:

| System | Install | Start |
| --- | --- | --- |
| Windows | double-click `scripts\install.bat` | double-click `scripts\start.bat` |
| macOS | in Terminal: `bash scripts/install.sh` | double-click `scripts/start.command`, or `bash scripts/start.sh` |
| Linux | `bash scripts/install.sh` | `bash scripts/start.sh` |

Starting AQAS opens it in your browser at http://localhost:8765. Keep the window that opens
with it running while you work; close it (or press Ctrl+C) to stop AQAS.

To update AQAS, download the new version into the same folder and run the installer again.
Your projects are not touched.

### Where your projects are saved

Projects and imported files are saved in an `AQAS` folder in your home folder
(`C:\Users\you\AQAS` on Windows, `~/AQAS` on macOS and Linux). Back up this folder to back up
your work. To keep them elsewhere, start AQAS with `--data-dir`, for example
`scripts/start.sh --data-dir /path/to/folder`, or set the `AQAS_HOME` environment variable.

Other start options: `--port` to use another port, and `--no-browser` to not open the browser.
Run `scripts/start.sh --help` (or `scripts\start.bat --help`) to see them all.

### Optional extras

- **Transcribing recordings on your computer.** Run the installer again with
  `--with-transcription` (`scripts\install.bat --with-transcription` on Windows). The first
  transcription downloads a speech model (about 500 MB for the default "small" model), so it
  needs internet once; after that it works offline and audio never leaves your computer.
- **AI assistance.** Create a file named `.env` in your AQAS data folder containing:

  ```
  AQAS_AI_ENABLED=true
  AQAS_ANTHROPIC_API_KEY=your-key
  ```

  Then restart AQAS. When AI is on, the text you ask it about is sent to Anthropic's API. Every
  AI action is recorded in the AI audit log (Reports page).

## A typical project

### 1. Create a project and import your data

On the **Projects** page, create a project, then open it. On the **Files** page you can import:

- **Documents**: TXT, DOCX and PDF. The text becomes codable.
- **Recordings**: MP3, M4A, WAV, OGG, FLAC, MP4, M4V, WEBM and MOV. Import a transcript for
  them (SRT, WebVTT, or text with `[hh:mm:ss] Speaker: text` lines), or transcribe them on your
  computer. The transcript is linked to the recording: click a time in the timeline to play from
  there, or select text and play just that part.
- **Surveys**: CSV or Excel, one row per respondent. You choose which column identifies
  respondents, which columns are attributes (age, site, group) and which are open questions.
  Each respondent becomes a case and each open question becomes a codable file.
- **Projects from other software**: REFI-QDA `.qdpx` files, on the Projects page.

### 2. Code your data

Open a file, select a passage and apply a code, or create a new one as you go. Coloured
stripes beside the text show what is coded where. Organise codes into a hierarchy on the
**Codes** page, where you can also rename, merge and describe them.

If several people code, set your name with **Coding as** at the top of the page, so each
person's coding is kept apart and can be compared later.

### 3. Describe cases

On the **Cases** page, create cases for the people, organisations or sites in your study, give
them a classification (for example "Participant") and attributes (age, role, region). Link a
whole file or just a passage to a case. Attributes let you compare groups in queries.

### 4. Write memos and links

Use **Memos** for analytic notes, annotations for comments on a single passage, and see-also
links to connect passages across files. **Sets** group files and cases for quick filtering.

### 5. Ask questions of your data

The **Queries** page has:

- **Word frequency**: the most common words, across the project or a set, case or attribute
  value.
- **Coding query**: find text coded at combinations of codes (all of, any of, none of),
  limited to a set, case or attribute value.
- **Matrix**: codes against cases, attribute values or other codes, with counts you can open
  to read the passages, and CSV export.
- **Coding comparison**: agreement between two coders, with Cohen's kappa.

**Charts** show coverage and coding visually, and **Reports** exports the codebook, coded
passages and cases (Word or CSV), plus the whole project as `.qdpx` for other QDA software.

### 6. AI assistance (optional)

When AI is on, AQAS can summarise a file, suggest codes and sentiment for passages, and review
your codebook for overlaps and unclear names. Suggestions are never applied on their own: you
accept or reject each one, and accepted coding is recorded under the coder name "ai".

## Troubleshooting

- **"Python 3.12 or newer is needed" / "Node.js 20 or newer is needed"**: install it from the
  link shown, open a new terminal window, and run the installer again.
- **"Port 8765 is already used by another program"**: start AQAS on another port, such as
  `--port 8800`. (If AQAS itself is already running, starting it again just opens it.)
- **Windows says the script is from an unknown publisher**: choose **More info → Run anyway**.
  The `.bat` files only run the PowerShell scripts next to them.
- **Transcription fails with "Could not download the Whisper model"**: the first transcription
  needs internet access to fetch the model. Try again when online.
