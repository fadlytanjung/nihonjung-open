/* NihonJung PWA — shared primitives. Exposed on window for cross-file use. */
const { useState, useEffect, useRef } = React;

/* ---- Lucide inline icon ---- */
function Icon({ name, size = 22, color = "currentColor", strokeWidth = 1.9, style }) {
  const ref = useRef(null);
  useEffect(() => {
    if (ref.current && window.lucide) {
      ref.current.innerHTML = "";
      const el = document.createElement("i");
      el.setAttribute("data-lucide", name);
      ref.current.appendChild(el);
      window.lucide.createIcons({
        attrs: { width: size, height: size, stroke: color, "stroke-width": strokeWidth },
      });
    }
  }, [name, size, color, strokeWidth]);
  return <span ref={ref} style={{ display: "inline-flex", ...style }} />;
}

/* ---- status bar (faux iOS) ---- */
function StatusBar() {
  return (
    <div className="statusbar">
      <span>9:41</span>
      <span className="ico">
        <Icon name="signal" size={15} />
        <Icon name="wifi" size={15} />
        <Icon name="battery-full" size={17} />
      </span>
    </div>
  );
}

/* ---- bottom tab bar ---- */
const TABS = [
  { id: "speak",     jp: "声", label: "Speak" },
  { id: "translate", jp: "訳", label: "Translate" },
  { id: "kanji",     jp: "㊐", label: "Kanji" },
  { id: "learn",     jp: "文", label: "Learn" },
  { id: "you",       jp: "君", label: "You" },
];
function TabBar({ active, onChange }) {
  return (
    <nav className="tabbar">
      {TABS.map((t) => (
        <button key={t.id}
          className={"tab" + (active === t.id ? " active" : "")}
          onClick={() => onChange(t.id)}>
          <span className="jp-ico">{t.jp}</span>
          <span className="lbl">{t.label}</span>
        </button>
      ))}
    </nav>
  );
}

/* ---- app header ---- */
function AppBar({ title, sub, right }) {
  return (
    <header className="appbar">
      <div>
        <h1>{title}</h1>
        {sub && <div className="sub">{sub}</div>}
      </div>
      {right}
    </header>
  );
}

/* ---- language switcher (ID/EN) pill ---- */
function LangToggle({ lang, onToggle }) {
  return (
    <button className="pill" onClick={onToggle} style={{ cursor: "pointer" }}>
      {lang === "EN" ? "🇬🇧 EN" : "🇮🇩 ID"}
    </button>
  );
}

/* ---- light/dark theme toggle ---- */
function ThemeToggle({ theme, onToggle }) {
  return (
    <button className="pill" onClick={onToggle} aria-label="Toggle theme"
      style={{ cursor: "pointer", padding: "7px 9px" }}>
      <Icon name={theme === "light" ? "moon" : "sun"} size={16} />
    </button>
  );
}

/* ---- reusable round icon button (3D) ---- */
function IconButton({ icon, label, variant = "primary", size = 52, onClick }) {
  return (
    <button className={"icon-btn ib-" + variant} aria-label={label} onClick={onClick}
      style={{ width: size, height: size }}>
      <Icon name={icon} size={Math.round(size * 0.42)} color="currentColor" />
    </button>
  );
}

/* ---- progress ring ---- */
function Ring({ pct, label }) {
  return (
    <div className="ring" style={{ "--p": pct + "%" }}>
      <span className="v">{label}</span>
    </div>
  );
}

/* ---- furigana ruby helper: tokens = [{t, r}] (r optional) ---- */
function Ruby({ tokens, mode }) {
  const [revealed, setRevealed] = useState({});
  return (
    <span className={"jp " + (mode === "smart" ? "furi-smart" : mode === "off" ? "furi-off" : "")}>
      {tokens.map((tk, i) =>
        tk.r ? (
          <ruby key={i}
            className={mode === "smart" && revealed[i] ? "reveal" : ""}
            onClick={() => mode === "smart" && setRevealed((r) => ({ ...r, [i]: true }))}
            style={{ cursor: mode === "smart" ? "pointer" : "default" }}>
            {tk.t}<rt>{tk.r}</rt>
          </ruby>
        ) : (
          <span key={i}>{tk.t}</span>
        )
      )}
    </span>
  );
}

Object.assign(window, { Icon, StatusBar, TabBar, AppBar, LangToggle, ThemeToggle, IconButton, Ring, Ruby, TABS });
