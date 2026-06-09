import os
import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urljoin, urlparse

from playwright.sync_api import Page, sync_playwright

ADP_LOGIN_URL = os.getenv("ADP_LOGIN_URL", "https://adpworld.adp.com/")
ADP_PASSWORD = os.getenv("ADP_PASSWORD")
OUTPUT_DIR = os.getenv("OUTPUT_DIR", "payslips")
ADP_DOC_TYPE = os.getenv("ADP_DOC_TYPE", "*")
ADP_ROWS_PER_PAGE = os.getenv("ADP_ROWS_PER_PAGE", "50")

company_id = os.getenv("ADP_COMPANY_ID")
username = os.getenv("ADP_USERNAME")
ADP_USER_ID = os.getenv("ADP_USER_ID") or (
    f"{company_id}_{username}" if company_id and username else None
)

TABLE_ROWS = 'tbody[id$="ePayslipDocs_data"] tr'
DOWNLOAD_LINK = 'a[href*="/AdpwAdpaWeb/DocDownload"]'

os.makedirs(OUTPUT_DIR, exist_ok=True)


@dataclass
class PayslipDoc:
    row_key: str
    href: str
    doc_type: str
    subject: str
    date: str


def try_autofill_login(page: Page) -> None:
    if not ADP_USER_ID or not ADP_PASSWORD:
        print("Skipping autofill (set ADP_USER_ID and ADP_PASSWORD, or ADP_COMPANY_ID + ADP_USERNAME).")
        return

    user_field = (
        page.get_by_label("User-ID", exact=False)
        .or_(page.get_by_label("User ID", exact=False))
        .or_(page.locator('input[name="Ecom_User_ID"], input[id="Ecom_User_ID"]'))
        .or_(page.locator('input[type="text"], input[name="user"], input[id="username"]'))
        .first
    )
    password_field = (
        page.get_by_label("Password", exact=False)
        .or_(page.locator('input[name="Ecom_Password"], input[id="Ecom_Password"]'))
        .or_(page.locator('input[type="password"], input[name="password"], input[id="password"]'))
        .first
    )
    submit_button = (
        page.get_by_role("button", name="Login", exact=False)
        .or_(page.get_by_role("button", name="Sign in", exact=False))
        .or_(page.locator('button[type="submit"], input[type="submit"]'))
        .first
    )

    user_field.fill(ADP_USER_ID)
    password_field.fill(ADP_PASSWORD)
    submit_button.click()


def safe_filename(text: str) -> str:
    text = re.sub(r'[/\\:*?"<>|]', "_", text.strip())
    return text or "payslip"


def matches_doc_type(doc_type: str) -> bool:
    if not ADP_DOC_TYPE or ADP_DOC_TYPE == "*":
        return True
    return doc_type == ADP_DOC_TYPE


def wait_for_epayslip_table(page: Page) -> None:
    page.locator(TABLE_ROWS).first.wait_for(state="visible", timeout=30000)


def docid_from_href(href: str) -> str | None:
    return parse_qs(urlparse(href).query).get("docid", [None])[0]


def row_key_from_row(row, href: str) -> str | None:
    return row.get_attribute("data-rk") or docid_from_href(href)


def paginator_summary(page: Page) -> str | None:
    locator = page.locator(".ui-paginator-current")
    if locator.count() == 0:
        return None
    return locator.first.inner_text().strip()


def wait_for_paginator_change(page: Page, summary_before: str | None) -> None:
    if not summary_before:
        page.wait_for_load_state("networkidle")
        return
    try:
        page.wait_for_function(
            """(before) => {
                const el = document.querySelector('.ui-paginator-current');
                return el && el.innerText.trim() !== before;
            }""",
            arg=summary_before,
            timeout=15000,
        )
    except Exception:
        page.wait_for_load_state("networkidle")
    page.locator(TABLE_ROWS).first.wait_for(state="visible")


def set_rows_per_page(page: Page) -> None:
    select = page.locator("select.ui-paginator-rpp-options")
    if select.count() == 0:
        return
    if select.input_value() == ADP_ROWS_PER_PAGE:
        return
    summary_before = paginator_summary(page)
    select.select_option(ADP_ROWS_PER_PAGE)
    wait_for_paginator_change(page, summary_before)


def collect_page_documents(page: Page) -> list[PayslipDoc]:
    docs: list[PayslipDoc] = []
    for row in page.locator(TABLE_ROWS).all():
        link = row.locator(DOWNLOAD_LINK)
        if link.count() == 0:
            continue

        cells = row.locator("td")
        doc_type = cells.nth(3).inner_text().strip()
        if not matches_doc_type(doc_type):
            continue

        subject = cells.nth(4).inner_text().strip()
        date = cells.nth(5).inner_text().strip()
        href = link.get_attribute("href")
        row_key = row_key_from_row(row, href or "")
        if not href or not row_key:
            continue

        docs.append(
            PayslipDoc(
                row_key=row_key,
                href=href,
                doc_type=doc_type,
                subject=subject,
                date=date,
            )
        )
    return docs


def collect_all_documents(page: Page) -> list[PayslipDoc]:
    wait_for_epayslip_table(page)
    set_rows_per_page(page)

    all_docs: list[PayslipDoc] = []
    seen_keys: set[str] = set()

    while True:
        for doc in collect_page_documents(page):
            if doc.row_key in seen_keys:
                continue
            seen_keys.add(doc.row_key)
            all_docs.append(doc)

        next_page = page.locator("a.ui-paginator-next:not(.ui-state-disabled)")
        if next_page.count() == 0:
            break

        summary_before = paginator_summary(page)
        next_page.click()
        wait_for_paginator_change(page, summary_before)

    return all_docs


def download_document(page: Page, doc: PayslipDoc, used_names: set[str]) -> str:
    url = urljoin(page.url, doc.href)
    response = page.request.get(url)
    if not response.ok:
        raise RuntimeError(f"HTTP {response.status} for {doc.subject}")

    base = safe_filename(doc.subject) or safe_filename(f"{doc.doc_type}_{doc.date}")
    filename = f"{base}.pdf"
    counter = 2
    while filename in used_names:
        filename = f"{base}_{counter}.pdf"
        counter += 1
    used_names.add(filename)

    path = os.path.join(OUTPUT_DIR, filename)
    with open(path, "wb") as f:
        f.write(response.body())
    return path


with sync_playwright() as p:
    browser = p.chromium.launch(headless=False)
    page = browser.new_page()

    page.goto(ADP_LOGIN_URL)
    page.wait_for_timeout(2000)

    try:
        try_autofill_login(page)
    except Exception as ex:
        print("Could not autofill login — complete it manually in the browser.", ex)

    print("If MFA/SSO is required, finish in the browser window. Press Enter here when done.")
    input()

    print("Open ePayslip (Anwendungen → Services → ePayslip), then press Enter here.")
    input()

    docs = collect_all_documents(page)
    filter_label = ADP_DOC_TYPE if ADP_DOC_TYPE != "*" else "all"
    summary = paginator_summary(page)
    if summary:
        print(f"Table shows: {summary}")
    print(f"Found {len(docs)} documents (filter: {filter_label}).")

    if not docs:
        print(f"No documents matched. Check you are on the ePayslip list and ADP_DOC_TYPE={filter_label!r} is correct.")
    else:
        used_names: set[str] = set()
        for idx, doc in enumerate(docs, start=1):
            try:
                path = download_document(page, doc, used_names)
                print(f"Saved [{idx}/{len(docs)}] {path}")
            except Exception as e:
                print(f"Error saving {doc.subject!r}:", e)

    browser.close()
