// Ranks languages by number of projects (repos) using them, then by number of files.
// Writes languages.svg (dark), languages-light.svg and phone variants languages-m.svg / languages-m-light.svg. Runs in GitHub Actions with Node 20+ (built-in fetch).
// Typesetting uses scripts/glyphs.json, exported by scripts/build_assets.py, so the chart shares
// the profile's fonts and colours with no dependencies.
//
// Local preview without a token:  DEMO=1 node scripts/languages.mjs
import { readFileSync, writeFileSync } from "node:fs";

const TOKEN = process.env.GH_TOKEN;
const USER = process.env.GH_USER;
const SKIP_REPOS = (process.env.SKIP_REPOS || "").split(",").map(s => s.trim().toLowerCase()).filter(Boolean);
const TOP = 10;

// File extension -> language. Markup/config files are not counted.
const EXT = {
  ts: "TypeScript", tsx: "TypeScript", mts: "TypeScript", cts: "TypeScript",
  js: "JavaScript", jsx: "JavaScript", mjs: "JavaScript", cjs: "JavaScript",
  vue: "Vue", svelte: "Svelte", py: "Python", php: "PHP", java: "Java",
  kt: "Kotlin", dart: "Dart", go: "Go", rs: "Rust", rb: "Ruby", cs: "C#",
  c: "C", h: "C", cpp: "C++", cc: "C++", hpp: "C++", swift: "Swift",
  scss: "SCSS", sass: "SCSS", sql: "SQL", sh: "Shell", ps1: "PowerShell",
};
// Blade templates (*.blade.php) count as Blade, not PHP.
const langOf = path => {
  if (path.endsWith(".blade.php")) return "Blade";
  if (path.endsWith(".d.ts") || path.endsWith(".min.js")) return null;
  return EXT[path.split(".").pop().toLowerCase()] || null;
};
// Folders with third-party or generated code.
const IGNORE_DIR = /(^|\/)(node_modules|vendor|venv|\.venv|env|site-packages|dist|build|\.next|out|coverage|public\/build|storage|bower_components|__pycache__|migrations)\//;

const COLORS = {
  TypeScript: "#3178C6", JavaScript: "#F1E05A", Vue: "#41B883", Python: "#3572A5",
  PHP: "#4F5D95", Blade: "#F7523F", Java: "#B07219", Dart: "#00B4AB", SCSS: "#C6538C",
  "C++": "#F34B7D", C: "#555555", Go: "#00ADD8", Kotlin: "#A97BFF", "C#": "#178600",
  Shell: "#89E051", SQL: "#E38C00", Svelte: "#FF3E00", Rust: "#DEA584",
};

const api = async url => {
  const r = await fetch(url.startsWith("http") ? url : `https://api.github.com${url}`, {
    headers: { Authorization: `Bearer ${TOKEN}`, Accept: "application/vnd.github+json" },
  });
  if (!r.ok) throw new Error(`${r.status} ${url}`);
  return r.json();
};

async function collect() {
  const repos = [];
  for (let page = 1; ; page++) {
    const batch = await api(`/user/repos?affiliation=owner&per_page=100&page=${page}`);
    repos.push(...batch);
    if (batch.length < 100) break;
  }

  const stats = {}; // lang -> { projects, files }
  let counted = 0;
  for (const repo of repos) {
    if (repo.fork || repo.archived || repo.size === 0) continue;
    if (repo.name.toLowerCase() === USER.toLowerCase() || SKIP_REPOS.includes(repo.name.toLowerCase())) continue;
    let tree;
    try {
      tree = await api(`/repos/${repo.full_name}/git/trees/${repo.default_branch}?recursive=1`);
    } catch { continue; }
    const counts = {};
    for (const item of tree.tree) {
      if (item.type !== "blob" || IGNORE_DIR.test(item.path)) continue;
      const lang = langOf(item.path);
      if (lang) counts[lang] = (counts[lang] || 0) + 1;
    }
    if (Object.keys(counts).length) counted++;
    for (const [lang, n] of Object.entries(counts)) {
      stats[lang] ??= { projects: 0, files: 0 };
      stats[lang].projects++;
      stats[lang].files += n;
    }
  }
  return { stats, counted };
}

// Snapshot used by DEMO=1 for local previews.
const DEMO = {
  counted: null, // shown as "demo snapshot"

  stats: {
    JavaScript: { projects: 43, files: 708 }, TypeScript: { projects: 28, files: 2023 },
    SCSS: { projects: 12, files: 88 }, C: { projects: 4, files: 12 }, Java: { projects: 3, files: 401 },
    Python: { projects: 3, files: 34 }, Shell: { projects: 3, files: 3 }, PHP: { projects: 2, files: 25 },
    "C++": { projects: 2, files: 9 }, Swift: { projects: 2, files: 7 },
  },
};

const { stats, counted } = process.env.DEMO ? DEMO : await collect();

const top = Object.entries(stats)
  .sort((a, b) => b[1].projects - a[1].projects || b[1].files - a[1].files)
  .slice(0, TOP);

// ---------------------------------------------------------------- typesetting
const ATLAS = JSON.parse(readFileSync(new URL("./glyphs.json", import.meta.url), "utf8"));
const n2 = v => Math.round(v * 100) / 100;

function typeset(defs, face, text, size, x, y, fill, { anchor = "start", tracking = 0 } = {}) {
  const f = ATLAS[face];
  const k = size / f.upem;
  const chars = [...text].map(ch => (f.glyphs[ch] ? ch : "?"));
  let pen = 0;
  const uses = [];
  chars.forEach((ch, i) => {
    const g = f.glyphs[ch];
    if (g.d) {
      const id = `${face[0]}${ch.codePointAt(0)}`;
      defs.set(id, g.d);
      uses.push(`<use href="#${id}" x="${Math.round(pen)}"/>`);
    }
    pen += g.a + (f.kern[ch + (chars[i + 1] ?? "")] || 0) + (i < chars.length - 1 ? tracking * f.upem : 0);
  });
  const w = pen * k;
  if (anchor === "end") x -= w;
  if (anchor === "middle") x -= w / 2;
  return `<g fill="${fill}" transform="matrix(${k.toFixed(5)} 0 0 ${(-k).toFixed(5)} ${n2(x)} ${n2(y)})">${uses.join("")}</g>`;
}

function render(t, phone = false) {
  const W = phone ? 600 : 1200, rowH = phone ? 62 : 66, head = 40, gap = 60;
  const cols = phone ? 1 : 2;
  const colW = (W - gap * (cols - 1)) / cols;
  const perCol = Math.ceil(top.length / cols);
  const H = head + perCol * rowH + 2;
  const maxProjects = top[0]?.[1].projects || 1;
  const defs = new Map();
  const small = phone ? 13 : 15;
  const mono = (s, x, y, fill, o = {}) => typeset(defs, "mono", s.toUpperCase(), o.size ?? (phone ? 14 : 16), x, y, fill, { tracking: 0.1, ...o });
  const out = [];

  out.push(mono(phone ? `Top ${top.length} languages` : `Top ${top.length} languages · ranked by projects, then files`, 0, 22, t.fg2));
  const scope = counted == null ? "demo snapshot" : phone ? `${counted} repos` : `across ${counted} repositories`;
  out.push(mono(scope, W, 22, t.fg2, { anchor: "end" }));
  out.push(`<path d="M0 ${head + .5}H${W}" stroke="${t.hair}"/>`);

  top.forEach(([lang, s], i) => {
    const col = Math.floor(i / perCol), row = i % perCol;
    const x = col * (colW + gap), y = head + row * rowH;
    const lead = i === 0;
    const nx = x + (phone ? 58 : 66);
    out.push(mono(String(i + 1).padStart(2, "0"), x, y + 38, lead ? t.ink : t.fg3, { size: small }));
    out.push(`<circle cx="${n2(nx - 16)}" cy="${y + 31}" r="6" fill="${COLORS[lang] || t.fg3}"/>`);
    out.push(typeset(defs, "sans", lang, phone ? 22 : 21, nx, y + 38, t.fg, { tracking: -0.005 }));
    out.push(mono(`${s.projects} proj · ${s.files} files`, x + colW, y + 38, t.fg2, { anchor: "end", size: small }));
    const bw = x + colW - nx, fill = Math.max(4, (s.projects / maxProjects) * bw);
    out.push(`<path d="M${nx} ${y + 52}H${n2(nx + bw)}" stroke="${t.track}" stroke-width="2"/>`);
    out.push(`<path d="M${nx + 2} ${y + 52}H${n2(nx + fill - 2)}" stroke="${lead ? t.acc : t.fg2}" stroke-width="4" stroke-linecap="round"/>`);
    out.push(`<path d="M${x} ${y + rowH - .5}H${n2(x + colW)}" stroke="${t.hair}"/>`);
  });

  const defsSvg = [...defs].map(([id, d]) => `<path id="${id}" d="${d}"/>`).join("");
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" fill="none" role="img">`
    + `<title>Top ${top.length} languages by projects and files</title><defs>${defsSvg}</defs>${out.join("")}</svg>`;
}

// languages.svg keeps its original name (dark, desktop) so older READMEs keep working.
writeFileSync("languages.svg", render(ATLAS.themes.dark));
writeFileSync("languages-light.svg", render(ATLAS.themes.light));
writeFileSync("languages-m.svg", render(ATLAS.themes.dark, true));
writeFileSync("languages-m-light.svg", render(ATLAS.themes.light, true));
console.table(Object.fromEntries(top));
