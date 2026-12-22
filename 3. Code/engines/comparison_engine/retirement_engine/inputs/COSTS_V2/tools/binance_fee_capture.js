/*
 * binance_fee_capture.js  -  save what is ALREADY ON SCREEN of a public fee page into one JSON file.
 *
 * WHAT IT DOES: reads the page you have open (tables, table-like blocks, and the visible text) and downloads it as a file.
 * WHAT IT DOES NOT DO: no network request, no click, no login, no cookies or storage read, no call to any Binance interface.
 *   It only reads the page text your own browser already loaded (so it respects the AGENTS.md rule: public pages only,
 *   never log in, never call undocumented endpoints). Do NOT be logged in when you capture: use a logged-out window, so the
 *   page shows the public "Regular user" schedule and not your own account's fee level.
 *
 * HOW TO USE (Chrome or Edge):
 *   1. Open a normal logged-out window and go to https://www.binance.com/en/fee/schedule  (the exact link of the page we need).
 *      If the site redirects you to another country site (for example binance.us), use the one the CLIENT data came from and
 *      tell me which; the file records the address it was captured from.
 *   2. Wait until the fee table is visible. Choose the tab you want to record (for example "Spot", then user level "Regular user").
 *   3. Press F12 -> "Console". If the console says to type "allow pasting", type exactly: allow pasting   and press Enter.
 *   4. Paste this whole file, press Enter. Then type:   binanceFeeCapture("spot_regular")   and press Enter.
 *      (the word in quotes is only the file label: use a new label for every tab, e.g. "spot_vip", "convert", "margin").
 *   5. A file  binance_fee_<label>_<date>.json  downloads. Put it in  COSTS_V2\sources\manual\  and ALSO save the page as PDF
 *      (Print -> Save as PDF, headers and footers ON) as the human-readable proof.
 *
 * I read the file with a script and quote each number against it; nothing is typed by hand.
 */
(function () {
  function clean(s) { return (s || "").replace(/ /g, " ").replace(/[ \t]+/g, " ").replace(/\s*\n\s*/g, " ").trim(); }

  function readHtmlTables() {
    return Array.from(document.querySelectorAll("table")).map(function (t, i) {
      var rows = Array.from(t.querySelectorAll("tr")).map(function (tr) {
        return Array.from(tr.querySelectorAll("th,td")).map(function (c) { return clean(c.innerText); });
      }).filter(function (r) { return r.some(function (x) { return x; }); });
      return { kind: "html_table", index: i, caption: clean((t.querySelector("caption") || {}).innerText), rows: rows };
    }).filter(function (t) { return t.rows.length; });
  }

  function readAriaTables() {
    // many sites draw tables with <div role="table|grid"> and <div role="row"> / "cell" | "gridcell" | "columnheader"
    return Array.from(document.querySelectorAll('[role="table"],[role="grid"],[role="treegrid"]')).map(function (t, i) {
      var rows = Array.from(t.querySelectorAll('[role="row"]')).map(function (r) {
        return Array.from(r.querySelectorAll('[role="cell"],[role="gridcell"],[role="columnheader"],[role="rowheader"]')).map(function (c) { return clean(c.innerText); });
      }).filter(function (r) { return r.some(function (x) { return x; }); });
      return { kind: "aria_table", index: i, caption: clean(t.getAttribute("aria-label")), rows: rows };
    }).filter(function (t) { return t.rows.length; });
  }

  function visibleLines() {
    // every non-empty line of the text the person sees; this alone is enough for me to quote the numbers
    return (document.body.innerText || "").split("\n").map(clean).filter(function (x) { return x; });
  }

  function keyLines(lines) {
    var re = /(maker|taker|fee|vip|bnb|volume|tier|level|spot|%|discount|rebate)/i;
    return lines.filter(function (l) { return re.test(l); });
  }

  window.binanceFeeCapture = function (label) {
    label = (label || "page").replace(/[^A-Za-z0-9_-]/g, "_").slice(0, 40);
    var lines = visibleLines();
    var out = {
      captured_by: "binance_fee_capture.js (reads the loaded page only; no network request, no click, no login)",
      label: label,
      page_url: location.href,
      page_title: document.title,
      captured_local_time: new Date().toString(),
      captured_utc: new Date().toISOString(),
      user_agent_family: (navigator.userAgent || "").replace(/\(.*?\)/g, "()").slice(0, 120),
      logged_in_hint: /log out|logout|my account|dashboard|wallet/i.test(document.body.innerText) ? "PAGE TEXT SUGGESTS YOU MAY BE LOGGED IN: capture again in a logged-out window" : "no sign of a logged-in page",
      html_tables: readHtmlTables(),
      aria_tables: readAriaTables(),
      key_lines: keyLines(lines),
      visible_text_lines: lines
    };
    var n = out.html_tables.length + out.aria_tables.length;
    var blob = new Blob([JSON.stringify(out, null, 2)], { type: "application/json" });
    var a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "binance_fee_" + label + "_" + out.captured_utc.slice(0, 10) + ".json";
    document.body.appendChild(a); a.click(); a.remove();
    console.log("Saved " + a.download + ": " + n + " table(s) found, " + lines.length + " text lines, " + out.key_lines.length + " fee-related lines. Logged-in check: " + out.logged_in_hint);
    if (!n) console.log("No table found by structure: that is fine, the visible text lines are in the file.");
    return { label: label, tables: n, lines: lines.length };
  };
  console.log('Ready. Now type: binanceFeeCapture("spot_regular")  (use a new label for each tab you capture)');
})();
