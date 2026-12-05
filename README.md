# Map scraper

## Google Sheets setup

Google credentials and the destination spreadsheet are supplied by the
operator; this project does not include credentials.

1. Create a Google service account in the company-owned Google Cloud project
   and enable the Google Sheets API.
2. Create or choose a spreadsheet and share it with the service account's
   `client_email`, giving it Editor access.
3. Store the downloaded service-account JSON key outside this repository.
   Do not commit or distribute the key with the source.
4. Set these environment variables before running the script:

   - `GOOGLE_APPLICATION_CREDENTIALS`: path to the service-account JSON file.
   - `GOOGLE_SHEETS_SPREADSHEET_ID`: ID from the spreadsheet URL.

For example, in PowerShell:

```powershell
$env:GOOGLE_APPLICATION_CREDENTIALS = "C:\secure\company-service-account.json"
$env:GOOGLE_SHEETS_SPREADSHEET_ID = "your-spreadsheet-id"
python .\scraper_to_google_sheets.py
```

If Sheets configuration or upload fails, scraped rows are saved to
`Leads_Tracker_Fallback.csv` in the current working directory.

## Credential hygiene

The previously included service-account key was removed from the working tree.
Since it was committed in Git history, removing the file alone does not revoke
it: revoke/delete that key in Google Cloud, then create a replacement under the
company's account. Before transferring the repository, remove the old key from
Git history and verify the cleaned history before sharing it.
