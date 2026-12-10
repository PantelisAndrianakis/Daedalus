# Dedicated browser

Install the packages in `tools/requirements.txt` and run `python -m playwright install chromium` with the same Python installation as Daedalus.

Each chat opens its own headless Chromium process with an empty profile. Use `browser_open` with an HTTP or HTTPS URL, then `browser_inspect` to see text and CSS selectors. Use a unique selector in `browser_click` or `browser_fill`. A page's alert, confirm and prompt boxes are dismissed and reported with the action that raised them; `browser_dialog` switches to accepting them, with optional text for a prompt, until the next `browser_open`. The tools follow one page. Popups and frames have no separate controls.

`browser_screenshot` saves the visible viewport under `~/.daedalus/screenshots`. `browser_console` and `browser_network` keep every event since the last open. Network entries omit paths, queries, headers and bodies. Console masking covers common secret patterns only. Do not enter secrets. Inspect output, screenshots and console messages can expose private data. Pages can contact local services.

To check isolation, open a local form in two chats. Fill and submit it in one chat and inspect both pages. Only the first page changes.
