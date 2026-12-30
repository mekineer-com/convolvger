async (stop = Date.now()+42000) => {
  const url = location.href;
  const main = document.querySelector('main [data-testid="agent-page"]');
  const history = main?.querySelector('[data-chat-history-scroll-container]');
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  const loading = {error:"Wait for Elicit to finish loading the conversation."};
  if (!history) return loading;

  function markdown(node) {
    if (node.nodeType === 3) return node.data.replace(/[ \t\r\n]+/g," ");
    if (node.nodeType !== 1 || node.matches('svg,script,style,[hidden],[aria-hidden=true]')) return "";
    if (node.matches('[data-citation-button]')) return " (" + node.textContent.trim() + ")";
    if (node.matches("button")) return "";
    if (node.matches(".katex")) {
      const tex = node.querySelector('annotation[encoding="application/x-tex"]')?.textContent;
      if (tex) return node.closest(".katex-display") ? "\n\n$$"+tex+"$$\n\n" : "$"+tex+"$";
    }
    if (node.matches("pre,code")) {
      const text = node.textContent;
      const block = node.tagName === "PRE";
      const mark = "\x60".repeat(Math.max(block ? 3 : 1, ...Array.from(text.matchAll(/\x60+/g), m => m[0].length+1)));
      if (block) return "\n\n"+mark+"\n"+text.trimEnd()+"\n"+mark+"\n\n";
      const pad = /^\x60|\x60$/.test(text) ? " " : "";
      return mark+pad+text+pad+mark;
    }
    if (node.matches("table")) {
      const rows = Array.from(node.rows, row => Array.from(row.cells, cell =>
        markdown(cell).trim().replace(/\|/g,"\\|").replace(/\n+/g,"<br>")));
      const width = Math.max(0, ...rows.map(row => row.length));
      if (!width) return "";
      if (!node.rows[0].querySelector("th")) rows.unshift(Array(width).fill(""));
      rows.splice(1,0,Array(width).fill("---"));
      return "\n\n"+rows.map(row => {
        while (row.length < width) row.push("");
        return "| "+row.join(" | ")+" |";
      }).join("\n")+"\n\n";
    }
    if (node.matches("ol,ul")) {
      const items = Array.from(node.children, (li, i) => {
        const prefix = node.tagName === "OL" ? (node.start + i) + ". " : "- ";
        return prefix + markdown(li).trim().replace(/\n/g, "\n" + " ".repeat(prefix.length));
      });
      return (node.parentElement.tagName === "LI" ? "\n" : "") + items.join("\n") + "\n\n";
    }
    const text = Array.from(node.childNodes, markdown).join("");
    const wrap = mark => {
      const inner = text.trim();
      return inner ? text.replace(inner, () => mark+inner+mark) : text;
    };
    switch (node.tagName) {
      case "BR": return "\n";
      case "HR": return "\n\n---\n\n";
      case "DEL": case "S": return wrap("~~");
      case "IMG": return node.alt || "";
      case "SUP": return "^"+text;
      case "SUB": return "_"+text;
      case "P": return text+"\n\n";
      case "STRONG": case "B": return wrap("**");
      case "EM": case "I": return wrap("*");
      case "A": return /^https?:/.test(node.href) ? "["+text.replace(/[\\[\]]/g,"\\$&")+"](<"+node.href+">)" : text;
      case "BLOCKQUOTE": return text.trim().replace(/^/gm,"> ")+"\n\n";
    }
    if (/^H[1-6]$/.test(node.tagName)) return "#".repeat(Number(node.tagName[1]))+" "+text+"\n\n";
    return text;
  }

  const turns = [], panels = [];
  const title = main.querySelector('[data-testid="chat-session-header"] span.truncate')?.textContent.trim() || "Elicit";
  let turn;
  for (const el of history.querySelectorAll('[data-user-message],.agent-markdown-prose,button')) {
    if (el.matches('[data-user-message]')) {
      if (turn) return loading;
      const question = el.querySelector('.whitespace-pre-wrap')?.innerText.trim();
      if (!question) return loading;
      turn = {question, answer:"", sources:[], expected:0};
    } else if (turn && el.matches('.agent-markdown-prose')) {
      turn.answer += markdown(el).trim()+"\n\n";
    } else if (turn && el.matches('button[aria-label="Download as markdown"]')) {
      if (!turn.answer.trim()) return loading;
      turns.push(turn);
      turn = null;
    } else if (turn && el.tagName === "BUTTON" && !el.closest(".agent-markdown-prose")) {
      const count = el.textContent.trim().match(/^View (\d+) cited sources?$/i);
      if (count) {
        turn.expected = Number(count[1]);
        panels.push([turn,el]);
      } else if (el.querySelector("span")?.textContent.trim() === "Methods") {
        turn.methods = el.lastElementChild.textContent.trim();
      }
    }
  }
  if (turn || !turns.length) return loading;

  /* Read only the cited papers, not the separate search results or artifact previews. */
  const visible = selector => Array.from(main.querySelectorAll(selector)).filter(el => el.getClientRects().length);
  const close = () => visible('button[aria-label="Close artifact panel"]')[0];
  if (panels.length && close()) return {error:"Close the open Elicit panel and try again."};
  // Firefox can stretch a 150 ms timer to a second in a background tab.
  for (const [reply,button] of panels) {
    if (Date.now() >= stop) break;
    button.click();
    const papers = new Map();
    const until = Math.min(stop, Date.now()+4800);
    while (Date.now()<until && papers.size<reply.expected) {
      await wait(150);
      const cells = visible('[role="gridcell"][col-id="name"]');
      for (const cell of cells) {
        const row = cell.closest("[row-index]");
        const paper = cell.querySelector('[data-interrogatable="table_cell"] .line-clamp-2');
        if (!row || !paper?.textContent.trim()) continue;
        const author = paper.nextElementSibling;
        const publication = author?.nextElementSibling?.querySelector(":scope > div > div");
        const details = publication?.textContent.trim().replace(/ · [\d,]+ citations?$/,"");
        papers.set(Number(row.getAttribute("row-index")),
          [paper.textContent.trim(),author?.textContent.trim(),details].filter(Boolean).join(" · "));
      }
      if (papers.size<reply.expected && cells.length) cells[cells.length-1].scrollIntoView();
    }
    reply.sources = [...papers.keys()].sort((a,b)=>a-b).map(k=>papers.get(k));
    close()?.click();
    const closing = Math.min(stop, Date.now()+1000);
    while (close() && Date.now()<closing) await wait(100);
    if (close()) break;
  }
  if (location.href !== url) return loading;
  return {url, content:JSON.stringify({url,title,turns})};
}
