/* NihonJung PWA — Speak (voice), Translate (interpreter), Learn (RAG tutor + reader) */
const { useState: useStateB, useEffect: useEffectB } = React;

/* ============ SPEAKING SESSION (Gemini Live) ============ */
function SpeakScreen({ langBtn }) {
  const [live, setLive] = useStateB(false);
  const bars = [34, 58, 80, 46, 70, 30, 54, 40, 64];
  return (
    <>
      <AppBar title="声 Speak" sub="Conversational practice"
        right={<div style={{ display: "flex", gap: 8, alignItems: "center" }}><span className="pill gold">⚡ 14</span>{langBtn}</div>} />
      <div className="screen" style={{ display: "flex", flexDirection: "column", textAlign: "center" }}>
        <div className="card pad" style={{ marginTop: 4, textAlign: "left" }}>
          <div className="gloss" style={{ marginBottom: 6 }}>店員 · Clerk</div>
          <div className="jp" style={{ fontSize: 19, lineHeight: 1.7 }}>いらっしゃいませ。何かお探しですか？</div>
          <div className="gloss" style={{ marginTop: 6 }}>Welcome. Are you looking for something?</div>
        </div>

        <div style={{ flex: 1 }} />

        {live ? (
          <>
            <div className="wave" style={{ marginBottom: 8 }}>
              {bars.map((h, i) => <div key={i} className="bar" style={{ "--h": h + "px", animationDelay: i * 80 + "ms" }} />)}
            </div>
            <div style={{ color: "var(--voice)", fontWeight: 600, marginBottom: 16 }}>Listening…</div>
            <button className="btn" style={{ background: "transparent", color: "var(--alert)", border: "1px solid rgba(229,62,62,.4)" }}
              onClick={() => setLive(false)}>End &amp; get feedback</button>
          </>
        ) : (
          <>
            <div className="mic-wrap" style={{ marginBottom: 22 }}>
              <span className="pulse" />
              <button onClick={() => setLive(true)}
                style={{ width: 88, height: 88, borderRadius: "50%", background: "var(--voice)",
                  border: "none", cursor: "pointer", color: "#fff", display: "grid", placeItems: "center",
                  boxShadow: "var(--glow-voice)" }}>
                <Icon name="mic" size={34} color="#fff" />
              </button>
            </div>
            <div className="gloss" style={{ marginBottom: 12 }}>Hold to talk — respond to the clerk</div>
          </>
        )}
      </div>
    </>
  );
}

/* ============ TRANSLATOR / INTERPRETER (two-way) ============ */
function TranslateScreen({ langBtn }) {
  const [dir, setDir] = useStateB("id-ja");
  return (
    <>
      <AppBar title="訳 Translate" sub="Two-way interpreter" right={langBtn} />
      <div className="screen">
        <div style={{ display: "flex", gap: 8, marginTop: 6 }}>
          <button className={"btn " + (dir === "id-ja" ? "btn-primary" : "btn-secondary")} onClick={() => setDir("id-ja")} style={{ fontSize: 14 }}>🇮🇩 → 🇯🇵</button>
          <button className={"btn " + (dir === "ja-id" ? "btn-primary" : "btn-secondary")} onClick={() => setDir("ja-id")} style={{ fontSize: 14 }}>🇯🇵 → 🇮🇩</button>
        </div>

        <div className="card pad" style={{ marginTop: 14 }}>
          <div className="gloss">{dir === "id-ja" ? "Indonesian" : "Japanese"}</div>
          <div style={{ fontSize: 17, marginTop: 6 }} className={dir === "ja-id" ? "jp" : ""}>
            {dir === "id-ja" ? "Di mana stasiun terdekat?" : "一番近い駅はどこですか？"}
          </div>
        </div>

        <div style={{ display: "grid", placeItems: "center", margin: "10px 0" }}>
          <Icon name="arrow-down" size={20} color="var(--primary-soft)" />
        </div>

        <div className="card pad source-stripe">
          <div className="gloss">{dir === "id-ja" ? "Japanese" : "Indonesian"}</div>
          <div style={{ fontSize: 20, marginTop: 6 }} className={dir === "id-ja" ? "jp" : ""}>
            {dir === "id-ja" ? "一番近い駅はどこですか？" : "Di mana stasiun terdekat?"}
          </div>
          {dir === "id-ja" && <div className="gloss jp" style={{ marginTop: 6 }}>いちばん ちかい えき は どこ ですか</div>}
        </div>

        <button className="btn btn-voice" style={{ marginTop: 16, display: "flex", gap: 8, justifyContent: "center", alignItems: "center" }}>
          <Icon name="mic" size={20} color="#fff" /> Speak to translate
        </button>
      </div>
    </>
  );
}

/* ============ LEARN — RAG tutor + furigana reader ============ */
function LearnScreen({ lang }) {
  const [mode, setMode] = useStateB("smart");
  const sentence = [
    {t:"日本",r:"にほん"},{t:"に"},{t:"行",r:"い"},{t:"く"},{t:"前",r:"まえ"},{t:"に、お"},
    {t:"土産",r:"みやげ"},{t:"を"},{t:"買",r:"か"},{t:"っておきます。"},
  ];
  return (
    <>
      <AppBar title="文 Learn" sub="Grammar tutor · grounded"
        right={
          <div style={{ display: "flex", gap: 6 }}>
            {["off","smart","all"].map((m) => (
              <button key={m} onClick={() => setMode(m)}
                className="pill" style={{ padding: "5px 9px", fontSize: 11,
                  color: mode === m ? "var(--primary-soft)" : "var(--text-muted)",
                  borderColor: mode === m ? "rgba(80,97,230,.5)" : "var(--border)" }}>{m}</button>
            ))}
          </div>
        } />
      <div className="screen">
        <div className="seclabel">Reader · tap a word</div>
        <div className="card pad">
          <Ruby tokens={sentence} mode={mode} />
        </div>

        <div className="seclabel">Grounded answer</div>
        {/* the signature RAG card */}
        <div className="card" style={{ borderLeft: "4px solid var(--primary)", overflow: "hidden" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center",
            padding: "11px 14px", borderBottom: "1px solid var(--border)" }}>
            <span style={{ fontSize: 12, letterSpacing: ".12em", color: "var(--primary-soft)", fontWeight: 700 }}>📚 GROUNDED CONTEXT</span>
            <span style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--text-muted)",
              background: "var(--bg-main)", padding: "3px 9px", borderRadius: 99 }}>source_id: #023</span>
          </div>
          <div style={{ padding: 14 }}>
            <div className="jp" style={{ fontSize: 17, lineHeight: 1.7 }}>〜ておきます</div>
            <div style={{ fontSize: 14, marginTop: 8, lineHeight: 1.55 }}>
              💡 Indicates preparing something <b style={{ color: "var(--accent-soft)" }}>in advance</b> for a future purpose or utility.
            </div>
            <div className="gloss" style={{ marginTop: 10 }}>📎 From your slides · “Grammar Pack 03”, p.12</div>
          </div>
        </div>

        <div className="card pad" style={{ marginTop: 12, display: "flex", gap: 10, alignItems: "center" }}>
          <Icon name="message-circle-question" size={20} color="var(--text-muted)" />
          <span className="gloss">Ask anything — answers are cited from your own materials.</span>
        </div>
      </div>
    </>
  );
}

Object.assign(window, { SpeakScreen, TranslateScreen, LearnScreen });
