# Taskey

[Download Taskey for Windows](https://taskey-travel.vercel.app) · [Artwork](docs/ARTWORK.md)

Taskey 1.1.5 runs the React client and FastAPI server together on Windows x64. It uses Microsoft Edge in app mode. Searches and saved lists live on your PC. Windows may warn about the installer because it has no Authenticode certificate.

## Search and booking

Hotel searches show up to three distinct recommendations. With a maximum total, Balanced favors guest reviews and hotel class among eligible stays. Cheapest still emphasizes price. Hotel class is the minimum published star classification, separate from the guest score out of five. A missing classification cannot satisfy a star filter.

Taskey checks Booking.com directly and uses Google Hotels to compare full-stay prices from selected booking sites. A live search takes up to five Olostep requests, including up to three Google property pages. Results depend on the sites and rates available for the dates and guests. Google comparisons require one room and INR. Mandatory breakfast or cancellation terms require direct results.

Taskey checks the provider label against an exact list of HTTPS hosts, skips unknown providers and opens Google Hotels for review. This cannot guarantee the legitimacy of a listing. Always check the final website, price and room terms. Different sites can quote different rooms. For matching property names, the direct listing keeps its own price and conditions. Comparison-only stays cannot trigger automated checkout or wallet payments.

The airport option requires a reported or calculated distance of at most 5 km. Taskey uses provider coordinates when available and can look up up to six missing hotel locations through Nominatim per live search. Calculated distances are straight-line estimates. Unlocated stays without an airport distance are excluded. Airport travel estimates cover one arrival and one departure.

Connect Olostep on first launch. Windows encrypts the saved key for the current user. Use Settings to replace or forget it. The source server can read a private .env file and keeps keys entered through the UI in memory. No shared key ships in the installer.

Max total sets a per-search cap in whole rupees for the full party. Leave it blank for no explicit cap. Hotels count all nights and estimated local travel when available. Rail and air use one-way group fares. Dining uses the group deposit only. The limit applies to the simulated costs, and excludes unpublished provider fees. Offers over the cap cannot debit the wallet.

Auto-book selects a live match and simulates checkout. Each Windows profile starts with ₹1,00,000 of simulated funds. Invoices and balance persist in the local Taskey data directory across upgrades. Offers expire in 30 minutes. Paying the same offer twice returns its original invoice. A new search creates fresh offers. No money moves and no provider receives a reservation.

| Search | Selection | Wallet price |
| --- | --- | --- |
| Hotels | Top pick when it is a direct Booking.com stay with a public INR price | Stay total with known charges, excluding local travel |
| Flights | ixigo calendar fare for the requested day only | Starting price per traveller |
| Trains | Shortest listed ixigo journey for the weekday | Starting route fare when available or simulated ₹750 per traveller |
| Restaurants | Highest rated Google Maps match, using listing order for ties | Simulated ₹500 deposit per guest |

Only Olostep fetches listing pages. The local parsers read its responses. Provider coverage, result counts and formats can change. Prices and schedules require confirmation. Restaurant listings do not establish table availability. Recorded mode only reads previously saved responses. Hotel geocoding uses Nominatim and the map uses CARTO tiles. Playwright handles the user-approved hotel checkout flow.

The structured forms work without a language model. **Ask Taskey** uses a local Ollama server and `qwen3.5:4b` for natural-language hotel requests. Start Ollama and run `ollama pull qwen3.5:4b` before using it.

## Run from source

Use Python 3.12, uv, Node 24 and PowerShell 7. Create a private root `.env` from the example if desired.

```powershell
uv venv --python 3.12 .venv
uv pip install -r backend/requirements.txt
.venv/Scripts/python -m playwright install chromium
npm ci --prefix frontend
.venv/Scripts/python backend/main.py
```

In a second terminal, run `npm run dev --prefix frontend` and open the printed local URL. Restart any pre-existing backend process after updating the source. Vite proxies the API and WebSocket to port 8000. The packaged desktop app has its own port 48732 and profile.

```powershell
.venv/Scripts/python tests/test_checkout_guard.py
.venv/Scripts/python -m unittest discover -s tests
npm run lint --prefix frontend
npm run build --prefix frontend
```

## Desktop lifecycle

Edge opens a versioned URL on the same local origin so an upgrade bypasses cached copies of the old start page and keeps saved data. Both `/` and `/index.html` serve the desktop title and page signal with caching disabled. If the log reports a startup timeout without a window or page signal, check that the loaded page matches the installed version.

The desktop service tracks native Taskey windows, including minimized windows. An independent page signal covers environments where Windows cannot expose the window title. Search sockets and health checks no longer control shutdown. Closing the last window starts a two-second grace period. Brief health failures preserve the current form, and longer outages display a retry action. A bounded local log at `%LOCALAPPDATA%\Taskey\desktop.log` records startup and shutdown events without credentials or search details.

Setup runs a temporary .NET Framework helper before checking for locked files. It requests window closure only in Taskey’s Edge profile and waits for the matching installed executable in the current Windows session. If a legacy backend stays behind after its windows close, the helper stops only that executable. Cancel any stuck older setup and launch the new installer from the download page.

## Release a Windows update

1. Keep the original Ed25519 key at `~/.taskey-release/signing.key` or set `TASKEY_RELEASE_KEY` to its private backup path. Back it up separately from the project. Existing installations only accept manifests signed by the key matching `backend/services/update.pub`. The one-time initialization in `release/sign.py` is only for a new distribution.
2. Increment `VERSION` in `backend/services/updates.py` and update the download link, release number and notes in `download/index.html`. Keep the site origin stable.
3. The Windows build uses the .NET Framework 4.x C# compiler for the setup helper. From the repository root, build with `uv pip install pyinstaller==6.22.3` and `pwsh -File release/build.ps1`. This checks the compiler archive, packages assets and the local server, builds a per-user Inno Setup installer and signs the release metadata. Review the files in `release/public` and remove obsolete builds before publishing.
4. Run `.cache/dist/Taskey/Taskey.exe --self-test release/public/latest.json | Out-Null` and require a zero exit code. Run the tests again. Test normal setup and upgrade on a Windows desktop.
5. Deploy only `release/public` to the linked Vercel project `taskey-travel`. For a fresh checkout use `vercel link --cwd release/public --project taskey-travel --yes` first. Publish with `vercel deploy --cwd release/public --prod --yes`.
6. Verify the production download and signature with `.venv/Scripts/python release/verify.py`. The application checks on launch and from Settings. It prompts before downloading an available update, verifies its signed version, byte length and SHA-256, then opens the installer for user confirmation.

The earlier design and progress notes in this repository describe the hotel prototype. This README covers the Windows release.
