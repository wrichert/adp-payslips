# adp-payslips

Download pay statements from **ADP World ePayslip** as PDFs using Playwright.

The script opens a browser, logs in to ADP World (with optional credential autofill), waits for you to complete MFA/SSO if needed, then downloads all matching documents from the ePayslip table.

## Setup

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run playwright install
```

`uv sync` installs Python dependencies into a local virtualenv. `uv run playwright install` downloads the browser binaries Playwright needs — this is a separate one-time step and is not handled by `uv sync`.

## Usage

### 1. Set credentials (optional)

ADP World uses a **User-ID** in the form `companyId_username`, not an email.

```bash
export ADP_USER_ID="acme_mmustermann"
export ADP_PASSWORD="your-password"
export OUTPUT_DIR="payslips"   # optional, defaults to payslips/
```

Alternatively, split the user ID:

```bash
export ADP_COMPANY_ID="acme"
export ADP_USERNAME="mmustermann"
export ADP_PASSWORD="your-password"
```

Autofill is optional — you can log in manually in the browser instead.

### 2. Run the script

```bash
uv run download-payslips.py
```

When prompted:

1. Complete any MFA or SSO in the browser, then press Enter.
2. Open **ePayslip** (Anwendungen → Services → ePayslip), then press Enter again.

The script reads the ePayslip datatable, paginates through all pages, and downloads PDFs via `/AdpwAdpaWeb/DocDownload` using your browser session. Filenames are taken from the **Betreff** column, e.g. `Entgeltabrechnung-Mustermann, Max-000012345-2026-05.pdf`.

### 3. Filter document types (optional)

By default **all** document types are downloaded (VERD and LOHN).

```bash
export ADP_DOC_TYPE="*"       # all document types (default)
export ADP_DOC_TYPE="VERD"    # Entgeltabrechnung only
export ADP_DOC_TYPE="LOHN"    # Lohnkonto only
```

## Environment variables

| Variable | Default | Description |
|----------|---------|-------------|
| `ADP_LOGIN_URL` | `https://adpworld.adp.com/` | ADP World login URL |
| `ADP_USER_ID` | — | User-ID (`companyId_username`) for autofill |
| `ADP_COMPANY_ID` | — | Company ID (combined with `ADP_USERNAME`) |
| `ADP_USERNAME` | — | Username (combined with `ADP_COMPANY_ID`) |
| `ADP_PASSWORD` | — | Password for autofill |
| `OUTPUT_DIR` | `payslips` | Directory for downloaded PDFs |
| `ADP_DOC_TYPE` | `*` | Document type filter (`VERD`, `LOHN`, or `*` for all) |
| `ADP_ROWS_PER_PAGE` | `50` | Rows per page in ePayslip table (reduces pagination clicks) |

## Notes

- The script runs a headed browser (`headless=False`) because MFA pages often fail in headless mode.
- This tool targets **ADP World ePayslip** only. Other ADP portals (e.g. Workforce Now) use different login systems and are not supported.
- ADP World credentials do not work on other ADP portals, and vice versa.
