# Failure modes, fixes, and results

Honest engineering notes for this project. Nothing here is invented for polish.

## What can go wrong

- **Two exposure totals that disagree.** On the seeded data the dashboard GBP potential exposure (1,579.00) and the revenue assurance total (1,639.00) differ. They may use different bases; this has not been investigated.
- **Rounding in the browser.** The interface formats money with the browser's currency formatter. The figures themselves are computed in Decimal on the server and in the exports, so those are the ones to trust.
- **Expecting data to be purged.** Retention is a stored policy only; nothing is deleted automatically.
- **Treating it as a regulated system.** It is not a certified regulatory submission, a core banking system or a trading venue.
- **Real volumes.** Performance with real data volumes has not been measured.

## What went wrong

1. **The exposure mismatch above** was found on 1 November 2026 and is still open.

## Results

- 1 November 2026: 44 pytest passed, Alembic migrations and the seed ran on Postgres 16.6, the API health, login, dashboard and revenue assurance views worked, and the frontend built. CI is green, including a Playwright journey.
