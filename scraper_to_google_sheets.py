import asyncio
import os
from datetime import datetime
from urllib.parse import urlparse
import pandas as pd
import gspread
from playwright.async_api import async_playwright

# -------------------------------------------------------------
# 1. Google Sheets API Helper
# -------------------------------------------------------------
def upload_to_google_sheet(data_list, spreadsheet_id=None):
    print("\nConnecting to Google Sheets API...")
    try:
        credentials_file = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
        spreadsheet_id = spreadsheet_id or os.environ.get("GOOGLE_SHEETS_SPREADSHEET_ID")
        if not credentials_file:
            raise ValueError("Set GOOGLE_APPLICATION_CREDENTIALS to your service-account JSON file.")
        if not spreadsheet_id:
            raise ValueError("Set GOOGLE_SHEETS_SPREADSHEET_ID to your spreadsheet ID.")

        client = gspread.service_account(filename=credentials_file)
        spreadsheet = client.open_by_key(spreadsheet_id)
        worksheet = spreadsheet.worksheet("Leads")
        
        df = pd.DataFrame(data_list)
        rows_to_append = df.values.tolist()
        
        worksheet.append_rows(rows_to_append)
        
        print(f"✅ Successfully appended {len(data_list)} new leads to Google Sheets!")
        print(f"Sheet URL: {spreadsheet.url}")
        return spreadsheet.url
    except Exception as e:
        print(f"❌ Google Sheets Upload Error: {e}")
        df = pd.DataFrame(data_list)
        fallback_file = "Leads_Tracker_Fallback.csv"
        df.to_csv(fallback_file, mode='a', index=False, header=False)
        print(f"📁 Saved results locally to '{fallback_file}'.")
        return None

# -------------------------------------------------------------
# 2. Playwright Scraper
# -------------------------------------------------------------
async def scrape_leads_tracker(search_query: str, city_area: str, max_results: int = 10):
    async with async_playwright() as p:
        print(f"\n==================================================")
        print(f"Searching: '{search_query}' in '{city_area}'")
        print(f"==================================================")
        
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )
        page = await context.new_page()

        clean_query = f"{search_query} {city_area}".replace(",", "").replace("  ", " ")
        search_url = f"https://www.google.com/maps/search/{clean_query.replace(' ', '+')}"
        
        await page.goto(search_url, timeout=60000)
        await page.wait_for_timeout(4000)

        # Handle consent
        try:
            consent_btn = page.locator('button:has-text("Accept all"), button:has-text("I agree"), button:has-text("Reject all")')
            if await consent_btn.count() > 0:
                await consent_btn.first.click()
                await page.wait_for_timeout(2000)
        except Exception:
            pass

        feed_selectors = ['div[role="feed"]', 'div.m6QE1c']
        feed = None
        for sel in feed_selectors:
            if await page.locator(sel).count() > 0:
                feed = page.locator(sel).first
                break

        if feed:
            for _ in range(5):
                await feed.evaluate("e => e.scrollBy(0, 1200)")
                await page.wait_for_timeout(1200)

        cards = await page.locator('a[href*="/maps/place/"]').all()

        print(f"Found {len(cards)} listings on page. Processing details...\n")

        leads = []
        today_str = datetime.now().strftime("%d %b %Y")
        processed = 0

        social_domains = [
            "facebook.com", "instagram.com", "twitter.com", "x.com", 
            "linkedin.com", "yelp.com", "yellowpages.com", "google.com", 
            "bing.com", "tiktok.com", "nextdoor.com"
        ]

        for idx, card in enumerate(cards):
            if processed >= max_results:
                break

            try:
                raw_aria = await card.get_attribute("aria-label") or ""
                
                if raw_aria and raw_aria.strip().lower() not in ["results", "results for", "search"]:
                    card_title = raw_aria.strip()
                else:
                    inner_text = await card.inner_text()
                    lines = [line.strip() for line in inner_text.split("\n") if line.strip()]
                    card_title = lines[0] if lines else f"Listing #{idx+1}"

                if card_title.lower() in ["results", "results for"]:
                    continue

                await card.click()
                await page.wait_for_timeout(2500)

                main_pane = page.locator('div[role="main"]')

                h1_elem = main_pane.locator('h1').first
                if await h1_elem.count() > 0:
                    h1_text = await h1_elem.inner_text()
                    if h1_text.strip() and h1_text.strip().lower() not in ["results", "search"]:
                        card_title = h1_text.strip()

                # -------------------------------------------------------------
                # Precise Domain Extraction & Filtering
                # -------------------------------------------------------------
                has_real_website = False
                website_url = ""

                web_btn = main_pane.locator('a[data-item-id="authority"]')
                if await web_btn.count() == 0:
                    web_btn = main_pane.locator('a[aria-label*="website" i]')

                if await web_btn.count() > 0:
                    raw_href = await web_btn.first.get_attribute("href") or ""
                    
                    if "google.com/url?q=" in raw_href:
                        raw_href = raw_href.split("google.com/url?q=")[1].split("&")[0]

                    website_url = raw_href.strip()

                    parsed_domain = urlparse(website_url).netloc.lower()
                    if parsed_domain.startswith("www."):
                        parsed_domain = parsed_domain[4:]

                    is_social = any(parsed_domain == sd or parsed_domain.endswith("." + sd) for sd in social_domains)

                    if parsed_domain and not is_social:
                        has_real_website = True

                if has_real_website:
                    print(f"❌ [SKIPPED] '{card_title}' -> Has Real Website: {website_url}")
                    continue
                elif website_url:
                    print(f"ℹ️ [SOCIAL/DIRECTORY LINK] '{card_title}' -> {website_url} (Qualifies as NO official site)")

                # Extract Details
                maps_url = page.url

                phone_button = main_pane.locator('button[data-item-id*="phone:"]')
                phone = "N/A"
                if await phone_button.count() > 0:
                    aria_phone = await phone_button.first.get_attribute("aria-label")
                    if aria_phone:
                        phone = aria_phone.replace("Phone: ", "").replace("Phone:", "").strip()

                rating = "N/A"
                reviews = "N/A"
                rating_elem = main_pane.locator('div.F72Y0d span[aria-hidden="true"]').first
                if await rating_elem.count() > 0:
                    rating = await rating_elem.inner_text()

                review_elem = main_pane.locator('button[jsaction*="pane.reviewChart.moreReviews"], button[jsaction*="pane.rating.moreReviews"]')
                if await review_elem.count() > 0:
                    review_text = await review_elem.inner_text()
                    reviews = "".join(filter(str.isdigit, review_text))

                leads.append({
                    "Business name": card_title,
                    "Category": search_query.capitalize(),
                    "City / area": city_area,
                    "Google Maps link": maps_url,
                    "Phone": phone,
                    "Email": "",
                    "Contact person": "",
                    "Google rating": rating,
                    "Reviews": reviews,
                    "Website status": "No website" if not website_url else "Social profile only",
                    "Status": "New",
                    "Last contacted": "",
                    "Next follow-up": "",
                    "Deal value": "",
                    "Notes": f"Scraped on {today_str}"
                })

                processed += 1
                print(f"✅ [MATCH FOUND #{processed}] {card_title} | Phone: {phone}")

            except Exception:
                continue

        await browser.close()
        return leads

# -------------------------------------------------------------
# 3. Main Execution
# -------------------------------------------------------------
async def main():
    print("--- Starting Lead Generation Automation ---")
    
    categories = [
        "Tow truck service",
        "Junk removal",
        "Tree service",
        "Locksmith"
    ]
    
    locations = [
        "Tyler, TX",
        "Hattiesburg, MS"
    ]
    
    all_leads = []
    
    for loc in locations:
        for cat in categories:
            leads = await scrape_leads_tracker(cat, loc, max_results=5)
            if leads:
                all_leads.extend(leads)
            await asyncio.sleep(2)
            
    if all_leads:
        print(f"\nTotal verified website-less leads collected: {len(all_leads)}")
        upload_to_google_sheet(all_leads)
    else:
        print("\nNo qualified leads without websites were found across all queries.")

if __name__ == "__main__":
    asyncio.run(main())