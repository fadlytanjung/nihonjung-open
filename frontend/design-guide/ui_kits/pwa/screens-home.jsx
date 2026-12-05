/* NihonJung PWA — Dashboard (You) + Kanji SRS screens */
const { useState: useStateA } = React;

/* ============ DASHBOARD / "You" ============ */
function DashboardScreen({ onStart, controls }) {
  return (
    <>
      <AppBar title="お帰りなさい" sub="Welcome back, Budi" right={controls} />
      <div className="screen">
        {/* daily goal ring + streak + genki row */}
        <div style={{ display: "flex", gap: 12, alignItems: "center" }}>
          <Ring pct={70} label="7/10" />
          <div className="card pad" style={{ flex: 1 }}>
            <div style={{ fontSize: 28, fontWeight: 800, fontFamily: "var(--font-display)", color: "var(--accent)" }}>🔥 12</div>
            <div className="gloss">day streak</div>
          </div>
          <div className="card pad" style={{ flex: 1 }}>
            <div style={{ fontSize: 28, fontWeight: 800, fontFamily: "var(--font-display)", color: "var(--secondary)" }}>⚡ 14</div>
            <div className="gloss">genki · mins left</div>
          </div>
        </div>

        {/* over the pass — progress toward goal */}
        <div className="card pad" style={{ marginTop: 12 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 8 }}>
            <strong style={{ fontSize: 15, whiteSpace: "nowrap" }}>峠 Over the pass</strong>
            <span className="gloss">68%</span>
          </div>
          <div style={{ height: 8, background: "var(--surface-card-2)", borderRadius: 99, marginTop: 10, overflow: "hidden" }}>
            <div style={{ width: "68%", height: "100%", background: "var(--primary)" }} />
          </div>
          <div className="gloss" style={{ marginTop: 8 }}>284 kanji mastered · 1,120 reviews logged</div>
        </div>

        <div className="seclabel">Today</div>
        <button className="btn btn-primary" onClick={() => onStart("kanji")}
          style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <span>Review 24 cards</span><Icon name="arrow-right" size={20} color="#fff" />
        </button>
        <div style={{ display: "flex", gap: 12, marginTop: 12 }}>
          <button className="btn btn-secondary" onClick={() => onStart("speak")}>声 Speak</button>
          <button className="btn btn-secondary" onClick={() => onStart("learn")}>文 Drill</button>
        </div>

        <div className="seclabel">Mastery · 🌸</div>
        <div className="card pad">
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            {["日","本","語","行","前","買","土","産","飲","食","名","申"].map((k, i) => (
              <span key={k} className="jp" style={{
                width: 40, height: 40, display: "grid", placeItems: "center",
                borderRadius: 10, fontSize: 20,
                background: i < 8 ? "var(--accent-tint)" : "var(--surface-card-2)",
                border: i < 8 ? "1px solid rgba(255,107,157,.4)" : "1px solid var(--border)",
                color: i < 8 ? "var(--accent-soft)" : "var(--text-muted)",
              }}>{k}</span>
            ))}
          </div>
          <div className="gloss" style={{ marginTop: 12 }}>8 of 12 in this set are mastered.</div>
        </div>
      </div>
    </>
  );
}

/* ============ KANJI SRS DECK ============ */
const DECK = [
  { k: "土産", read: "みやげ", mean: "souvenir, gift", tokens: [{t:"土産",r:"みやげ"}] },
  { k: "申", read: "もう（す）", mean: "to say (humble)", tokens: [{t:"申",r:"もう"}] },
  { k: "前", read: "まえ", mean: "before, front", tokens: [{t:"前",r:"まえ"}] },
];
function KanjiScreen({ langBtn }) {
  const [i, setI] = useStateA(0);
  const [flipped, setFlipped] = useStateA(false);
  const [done, setDone] = useStateA(false);
  const card = DECK[i];

  function rate() {
    if (i + 1 >= DECK.length) { setDone(true); return; }
    setFlipped(false); setI(i + 1);
  }
  if (done) return (
    <>
      <AppBar title="㊐ Kanji" sub="Daily review" right={langBtn} />
      <div className="screen" style={{ display: "grid", placeItems: "center", textAlign: "center" }}>
        <div>
          <div style={{ fontSize: 56 }}>🌸</div>
          <h2 style={{ margin: "8px 0" }}>Deck cleared</h2>
          <p className="gloss">Nicely done — 24 reviews logged. Come back tomorrow.</p>
          <button className="btn btn-primary" style={{ marginTop: 16 }} onClick={() => { setI(0); setFlipped(false); setDone(false); }}>Review again</button>
        </div>
      </div>
    </>
  );

  return (
    <>
      <AppBar title="㊐ Kanji" sub={`Card ${i + 1} of ${DECK.length} · 24 due`} right={langBtn} />
      <div className="screen" style={{ display: "flex", flexDirection: "column" }}>
        <div className={"flash card" + (flipped ? " flipped" : "")}
          style={{ height: 300, position: "relative", marginTop: 8 }}
          onClick={() => setFlipped(true)}>
          <div className="flash-inner" style={{ height: "100%" }}>
            <div className="flash-face">
              <div className="jp" style={{ fontSize: "var(--text-display)", fontWeight: 500, color: "var(--cream)" }}>{card.k}</div>
            </div>
            <div className="flash-face flash-back" style={{ flexDirection: "column", gap: 6, padding: 20, textAlign: "center" }}>
              <div className="jp" style={{ fontSize: 34, color: "var(--accent-soft)" }}>{card.read}</div>
              <div style={{ fontSize: 17 }}>{card.mean}</div>
            </div>
          </div>
        </div>

        {!flipped ? (
          <button className="btn btn-ghost" style={{ marginTop: 16 }} onClick={() => setFlipped(true)}>Show answer</button>
        ) : (
          <div style={{ display: "flex", gap: 8, marginTop: 16 }}>
            {[["Again","var(--rate-again)"],["Hard","var(--rate-hard)"],["Good","var(--rate-good)"],["Easy","var(--rate-easy)"]].map(([t,c]) => (
              <button key={t} className="btn" onClick={rate}
                style={{ background: "var(--surface-card)", border: `1px solid ${c}`, color: c, padding: "13px 6px", fontSize: 14 }}>{t}</button>
            ))}
          </div>
        )}
      </div>
    </>
  );
}

Object.assign(window, { DashboardScreen, KanjiScreen });
