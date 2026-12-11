// Combine the data-set and disease switches (see scope.js) with the sunburst
// selection ("hp:select") before paginating. Applying visibility separately
// would let whichever filter fired last undo the others.
//
// Pagination runs over the rows that pass the filters, not over every row, so
// the page count tracks the current data set rather than the full catalogue.
//
// Wrapped in an IIFE: this is a classic script sharing one global scope with
// sunburst.js, and a bare top-level `function render()` here silently replaced
// the sunburst's own render() - which is called asynchronously, so the only
// symptom was a chart that never appeared.

(() => {
  const PAGE_SIZE = 10;

  let selection = { category: null, observation: null };
  let currentPage = 1;

  const table = document.getElementById("browse-table");
  const statusEl = document.getElementById("pager-status");
  const prevBtn = document.getElementById("pager-prev");
  const nextBtn = document.getElementById("pager-next");

  function allRows() {
    return table ? Array.from(table.querySelectorAll("tbody tr")) : [];
  }

  function matchingRows() {
    const { category, observation } = selection;
    const scope = HPScope.current();
    const disease = HPScope.currentDisease();
    return allRows().filter(row =>
      (scope === HPScope.COMBINED || row.dataset.scope === scope) &&
      (!disease || JSON.parse(row.dataset.diseases || "[]").includes(disease)) &&
      (!category    || row.dataset.category    === category) &&
      (!observation || row.dataset.observation === observation)
    );
  }

  function render() {
    const matching = matchingRows();
    const pageCount = Math.max(1, Math.ceil(matching.length / PAGE_SIZE));
    // clamp rather than reset: paging to the end and then narrowing the filter
    // would otherwise leave us on a page that no longer exists
    if (currentPage > pageCount) currentPage = pageCount;

    const start = (currentPage - 1) * PAGE_SIZE;
    const onPage = new Set(matching.slice(start, start + PAGE_SIZE));
    allRows().forEach(row => { row.style.display = onPage.has(row) ? "" : "none"; });

    if (statusEl) {
      statusEl.textContent = matching.length === 0
        ? statusEl.dataset.empty
        : statusEl.dataset.format
            .replace("{from}", String(start + 1))
            .replace("{to}", String(Math.min(start + PAGE_SIZE, matching.length)))
            .replace("{total}", String(matching.length));
    }
    if (prevBtn) prevBtn.disabled = currentPage <= 1;
    if (nextBtn) nextBtn.disabled = currentPage >= pageCount;
  }

  function goToPage(page) {
    currentPage = page;
    render();
  }

  if (prevBtn) prevBtn.addEventListener("click", () => goToPage(currentPage - 1));
  if (nextBtn) nextBtn.addEventListener("click", () => goToPage(currentPage + 1));

  document.addEventListener("hp:select", event => {
    selection = event.detail;
    currentPage = 1;
    render();
  });

  function filtersChanged() {
    // The sunburst rebuilds from scratch when a filter changes and returns to its
    // root, so the selection it had dispatched no longer applies.
    selection = { category: null, observation: null };
    currentPage = 1;
    render();
  }
  document.addEventListener("hp:scope", filtersChanged);
  document.addEventListener("hp:disease", filtersChanged);

  // Discussion column on/off. Purely presentational (a class on the table, CSS
  // hides the cells), so it doesn't touch row filtering or pagination. The choice
  // is remembered per browser; storage can be unavailable (private mode, blocked
  // site data), in which case the column simply starts visible.
  const DISCUSSION_KEY = "hp:discussion";
  const discussionSwitch = document.getElementById("discussion-switch");

  function setDiscussion(mode) {
    if (table) table.classList.toggle("hide-discussion", mode === "hide");
    if (discussionSwitch) {
      discussionSwitch.querySelectorAll("button[data-discussion]").forEach(b => {
        b.setAttribute("aria-pressed", String(b.dataset.discussion === mode));
      });
    }
  }

  if (discussionSwitch) {
    let stored = null;
    try { stored = localStorage.getItem(DISCUSSION_KEY); } catch (e) { /* storage blocked */ }
    if (stored === "show" || stored === "hide") setDiscussion(stored);

    discussionSwitch.addEventListener("click", event => {
      const button = event.target.closest("button[data-discussion]");
      if (!button) return;
      setDiscussion(button.dataset.discussion);
      try { localStorage.setItem(DISCUSSION_KEY, button.dataset.discussion); } catch (e) { /* storage blocked */ }
    });
  }

  // The table is rendered with every row present, so the starting data set (the
  // default pressed segment, or an incoming ?set=) has to be applied once on
  // load - there is no event to wait for.
  render();
})();
