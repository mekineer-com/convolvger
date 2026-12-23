() => {
  const page = new URL(location.href);
  const key = page.searchParams.get("smstk");
  const last = page.searchParams.get("smstidx");
  if (page.origin !== "https://www.google.com" || page.pathname !== "/search" ||
      page.searchParams.get("udm") !== "50" || !key || !/^[A-Za-z0-9_+/-]+={0,2}$/.test(key) ||
      !last || !/^[0-9]+$/.test(last)) return null;

  const answer = '[data-xid="VpUvz"],.mZJni';
  const turns = '.VndcI,.Ax52xb,.ilZyRc.R7mRQb:not(.hzIy),h3.MheKwc,h3.iMqumd,' + answer;
  const nodes = Array.from(document.querySelectorAll(turns)).filter(e =>
    !e.parentElement.closest(turns) && !e.closest('[hidden],[aria-hidden="true"],aside,nav,footer'));
  const answers = nodes.filter(e => e.matches(answer));
  if (answers.length !== Number(last) + 1 || answers.some(e => !e.textContent.trim()))
    return {error: "Wait for the shared answers to load before capturing."};

  const params = new URLSearchParams({smstk:key, smstidx:last, udm:"50"});
  return {url:page.origin + page.pathname + "?" + params.toString(),
          content:nodes.map(e => e.outerHTML).join("")};
}
