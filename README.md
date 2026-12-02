# Kerala Cardamom Price Tracker

A public, mobile-friendly cardamom price page. There is no password or login screen.

## Automated data sources

### Official small-cardamom auction data

The scheduled GitHub Actions workflow reads the Spices Board small-cardamom auction archive, calculates quantity-sold-weighted daily averages across auctioneers, stores the latest auction date and recent trend, then rebuilds and deploys the site. It runs twice daily at 12:00 PM and 7:00 PM India time.

Source: https://www.indianspices.com/marketing/price/domestic/daily-price-small.html

### District market prices

The updater now attempts to collect cardamom wholesale observations from the Government of Kerala Department of Economics & Statistics (DES) Market Intelligence dataset. It groups the latest available observations by district and calculates a district summary from the reported market-centre prices. Values are converted to rupees per kilogram where the source unit is identifiable.

Source: https://ecostat.kerala.gov.in/dataset/71

Only districts with a matching, recent cardamom record are shown with a price. The system does not manufacture prices for districts with no reported observation; those districts display **No current cardamom price reported**. The dataset's item list and collection centres vary, so it is not guaranteed that all 14 districts will have a cardamom observation on every working day. The site shows the report date and number of reporting centres for each available district.

**Integration validation note:** the Kerala DES Data Explorer is a dynamic public dataset. The updater tries the portal's common search query formats and parses its published table. The GitHub Actions run log is the source of truth for whether the current portal response was successfully parsed. If DES changes its page structure or serves the table only through a new client-side API, district rows will be marked unavailable rather than replaced with made-up or stale values. Check the Actions run after the first deployment.

## Deployment

1. Upload the contents of this folder to your GitHub repository, including the hidden `.github` folder.
2. Open **Settings → Pages** and choose **GitHub Actions** as the source.
3. Open **Actions → Update prices and deploy → Run workflow** for the first run.
4. When the workflow succeeds, open the Pages URL shown in the deployment step.

No Google Sheet, `SHEET_CSV_URL`, or `SITE_PASSWORD` secret is required. The workflow commits refreshed `prices.json` and deploys the static site.

## Schedule

- 12:00 PM IST
- 7:00 PM IST

You can also run the workflow manually from the GitHub Actions tab.

## Data integrity

- Auction averages are weighted by quantity sold, not a simple average of auctioneer averages.
- District summaries are based only on reported Kerala DES cardamom wholesale observations, not auction prices or calculated district multipliers.
- District observations older than seven days are treated as unavailable.
- The lot calculator is disabled when no current district observation is available.
- Pod-size multipliers remain illustrative and should be checked against actual buying practices before farmers rely on them.
