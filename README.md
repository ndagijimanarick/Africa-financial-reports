# AfricanFinancials country report downloader

Collect company reports from [AfricanFinancials](https://africanfinancials.com) for one country at a time. The script scans company pages and country listings, removes duplicate document URLs, reads report metadata and downloads available files from Google Drive or direct links.

**Check the country before running.** The supplied file is named `download_rwanda_reports.py`, but its active settings select **Zimbabwe** (`zw`) and write to `G:\openzimbabwe\Zimbabwe`. The filename does not select the country. By default, the script downloads all report types marked FY (full fiscal year), with no year range limit.

## 1. Set up in Windows or VS Code

Use Python 3.12 and a terminal running **Command Prompt (cmd.exe)**. Save the Python file in `F:\Open code`. In VS Code, open that folder and select your Python environment.

```bat
cd /d "F:\Open code"
dir /b *.py
python -c "import sys; print(sys.executable)"
```

Check that the listing includes `download_rwanda_reports.py` and that the interpreter belongs to your intended environment. If your existing `opencode` environment works, keep it. Otherwise, create and activate a local environment once:

```bat
python -m venv .venv
.venv\Scripts\activate.bat
```

Install both dependencies in the selected environment:

```bat
python -m pip install requests beautifulsoup4
python -c "import requests, bs4; print('Dependencies ready')"
```

## 2. Choose the country and output folder

Edit the existing assignments in the script's **CONFIG** section. Keep the country settings above the two URL definitions because Python builds those URLs immediately. Save the file before running. The script reads settings from the file and has no command-line options.

For Rwanda, replace the corresponding values with:

```python
COUNTRY_NAME = "Rwanda"
COUNTRY_CODE = "rw"
OUTPUT_DIR = Path(r"F:\Test_links")
```

For Kenya, use `"Kenya"` and `"ke"`. For Zimbabwe, use `"Zimbabwe"` and `"zw"`. The script adds the country folder automatically. Choose a writable drive with enough space.

## 3. Test and run

For a first pass without file downloads, change these existing settings:

```python
OUTPUT_DIR = Path(r"F:\Test_links\Preview")
DOWNLOAD_FILES = False
MAX_COMPANY_PAGES = 1
MAX_LISTING_PAGES = 1
```

These limits apply to pages per company and country listing pages. The script can still visit many companies and document pages. Run:

```bat
python "download_rwanda_reports.py"
```

For the Rwanda example, inspect `F:\Test_links\Preview\Rwanda\reports_metadata.csv`. Check company names, report types and periods. Close the CSV before another run.

For a full run, restore the settings below and repeat the same command. Keeping the preview separate prevents preview rows from appearing again in the main CSV.

```python
OUTPUT_DIR = Path(r"F:\Test_links")
DOWNLOAD_FILES = True
MAX_COMPANY_PAGES = None
MAX_LISTING_PAGES = None
SKIP_EXISTING = True
```

### Optional filters

| Goal | Settings |
|---|---|
| Full fiscal years only | `PERIOD_FILTER = "FY"` |
| Include interim and other periods | `PERIOD_FILTER = None` |
| All report types | `INCLUDE_ALL_REPORT_TYPES = True` |
| Only types containing “annual” | `INCLUDE_ALL_REPORT_TYPES = False` and `REPORT_TYPE_FILTER = "annual"` |

The report type filter matches part of the type label, ignoring case. Check the labels in the preview first. FY alone can include other documents besides annual reports.

## 4. Find and verify the results

For the full Rwanda example, metadata is saved to `F:\Test_links\Rwanda\reports_metadata.csv`. Files are grouped by country, year, report type and company under the output folder.

The UTF-8 CSV contains `country`, `company`, `title`, `report_type`, `year`, `period`, `published`, `source_page`, `document_page_url`, `download_url`, `local_path` and `status`.

| Status | Meaning and next step |
|---|---|
| `found` | Metadata only. Enable downloads to retrieve files. |
| `downloaded` | File saved. Open a sample using `local_path`. |
| `already_downloaded` | A matching file larger than 1,024 bytes was found. This size check does not verify its contents. |
| `no_file_id_found` | No supported download link was detected. Check the document page manually. |
| `detail_fetch_failed: …` | Document page could not be processed. Check the error and URL. |
| `download_failed: …` | File retrieval failed. Inspect the error before retrying. |

### Resume and avoid duplicate counts

Run the same command with the same output folder after an interruption. Discovery runs again. The script reloads existing CSV rows and skips URLs marked `downloaded`, `already_downloaded` or `no_file_id_found`, even if a local file was deleted or `SKIP_EXISTING` is false. Use a fresh output folder to recheck those URLs without disturbing the original data.

Failed and preview rows can remain alongside later successful attempts. The final totals include prior rows. For research counts, group by `document_page_url` and verify successful files before counting unique reports. Check the console for company scans that failed before documents reached the CSV.

## Troubleshooting

- **[Errno 2] No such file or directory** — Run `dir /b *rwanda*` in the project folder. The supplied name has an underscore between `rwanda` and `reports`. Check for a hidden `.txt` extension. To search the drive, run `dir /s /b F:\*rwanda*.py`.
- **ModuleNotFoundError** — Run `where python` and `python -m pip --version`. Reinstall the dependencies with the same interpreter used to run the script.
- **Missing G drive or permission denied** — Change `OUTPUT_DIR` to a writable location and close any open copy of the CSV.
- **403, timeouts or incomplete results** — Check the public document page and your connection. Pause if access is restricted. Respect site terms and request limits. A completed run does not guarantee complete coverage.
- **Literal {COUNTRY_NAME} in a message** — A few console messages print this placeholder. Verify the selected country in CONFIG and the output path.

Use only documents you are authorised to access. The script requires internet access for collection. The supplied source was checked for Python syntax. Live downloads were not tested.
